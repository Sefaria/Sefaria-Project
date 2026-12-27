from unittest.mock import MagicMock, patch

import requests
from ne_span import NamedEntityType, NEDoc, NESpan

from sefaria.model.linker import named_entity_resolver as ner_module
from sefaria.model.linker.named_entity_disambiguator import DisambiguationRequest, NamedEntityDisambiguator
from sefaria.model.linker.named_entity_resolver import NamedEntityResolver
from sefaria.model.linker.ref_part import RawNamedEntity

TEXT = "When Judah came near, Rabbi Yose said to him"


def _response(results, status=200):
    resp = MagicMock()
    resp.json.return_value = {"results": results}
    resp.raise_for_status.side_effect = None if status == 200 else requests.HTTPError(str(status))
    return resp


def _req():
    return DisambiguationRequest(text=TEXT, start=5, end=10, type="Person", ref="Genesis 44:18")


def test_disambiguate_returns_topic_slugs_only():
    d = NamedEntityDisambiguator("http://gpu", "en")
    with patch(
        "requests.post",
        return_value=_response(
            [{"entity": "topic:judah", "p": 0.9}, {"entity": "gloss:term:x", "p": 0.8}, {"entity": None, "p": 0.1}]
        ),
    ) as post:
        assert d.bulk_disambiguate([_req(), _req(), _req()]) == ["judah", None, None]
    (url,) = post.call_args.args
    assert url == "http://gpu/link-named-entities"
    assert post.call_args.kwargs["json"]["mentions"][0] == {
        "text": TEXT,
        "start": 5,
        "end": 10,
        "type": "Person",
        "ref": "Genesis 44:18",
    }
    assert post.call_args.kwargs["timeout"] > 0


def test_disambiguate_failures_return_none_for_every_mention():
    d = NamedEntityDisambiguator("http://gpu", "en")
    with patch("requests.post", side_effect=requests.Timeout("slow")):
        assert d.bulk_disambiguate([_req(), _req()]) == [None, None]
    with patch("requests.post", return_value=_response([], status=500)):
        assert d.bulk_disambiguate([_req()]) == [None]
    with patch("requests.post", return_value=_response([{"entity": "topic:judah"}])):  # wrong length
        assert d.bulk_disambiguate([_req(), _req()]) == [None, None]


def test_disambiguate_empty_input_makes_no_call():
    with patch("requests.post") as post:
        assert NamedEntityDisambiguator("http://gpu", "en").bulk_disambiguate([]) == []
    post.assert_not_called()


class _Topic:
    def __init__(self, slug):
        self.slug = slug


def _entity(start, end, typ=NamedEntityType.PERSON):
    doc = NEDoc(TEXT)
    return RawNamedEntity(NESpan(doc, start, end, typ.value), typ)


def test_resolver_sends_only_ambiguous_or_unmatched_entities(monkeypatch):
    judah, yose = _entity(5, 10), _entity(22, 32)
    matcher = MagicMock()
    matcher.match.side_effect = lambda ne: (
        [_Topic("judah-son-of-jacob"), _Topic("judah-tribe")] if ne is judah else [_Topic("rabbi-yose")]
    )
    disambiguator = MagicMock()
    disambiguator.bulk_disambiguate.return_value = ["judah-son-of-jacob"]
    monkeypatch.setattr(ner_module.Topic, "init", staticmethod(lambda slug: _Topic(slug)))
    ref = MagicMock()
    ref.normal.return_value = "Genesis 44:18"

    resolved = NamedEntityResolver(matcher, disambiguator).bulk_resolve([judah, yose], ref)

    (sent,) = disambiguator.bulk_disambiguate.call_args.args
    assert sent == [DisambiguationRequest(text=TEXT, start=5, end=10, type="Person", ref="Genesis 44:18")]
    assert [t.slug for t in resolved[0].topics] == ["judah-son-of-jacob"]
    assert [t.slug for t in resolved[1].topics] == ["rabbi-yose"]


def test_resolver_keeps_title_matches_when_model_abstains(monkeypatch):
    judah = _entity(5, 10)
    matcher = MagicMock()
    matcher.match.return_value = [_Topic("a"), _Topic("b")]
    disambiguator = MagicMock()
    disambiguator.bulk_disambiguate.return_value = [None]
    resolved = NamedEntityResolver(matcher, disambiguator).bulk_resolve([judah])
    assert [t.slug for t in resolved[0].topics] == ["a", "b"]
    assert disambiguator.bulk_disambiguate.call_args.args[0][0].ref == ""


def test_resolver_without_disambiguator_is_unchanged():
    judah = _entity(5, 10)
    matcher = MagicMock()
    matcher.match.return_value = [_Topic("a"), _Topic("b")]
    resolved = NamedEntityResolver(matcher).bulk_resolve([judah])
    assert [t.slug for t in resolved[0].topics] == ["a", "b"]
