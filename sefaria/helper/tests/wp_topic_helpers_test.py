"""
Write-path characterization: the topic editing helpers of sefaria/helper/topic.py that the topic APIs of
reader/views.py call (``update_topic``, ``topic_change_category``, ``edit_topic_source``,
``update_order_of_topic_sources``, ``delete_ref_topic_link``, the image helpers), and the cascade of a description
change into links (``process_topic_description_change``).

Records are synthetic (see sefaria/model/tests/write_path_topics.py).
"""

import pytest

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.helper.topic import (
    add_image_to_topic,
    add_secondary_image_to_topic,
    delete_image_from_topic,
    delete_ref_topic_link,
    delete_secondary_image_from_topic,
    edit_topic_source,
    topic_change_category,
    update_order_of_topic_sources,
    update_topic,
)
from sefaria.model.tests.write_path_support import TEST_UID, make_simple_index, vtitle
from sefaria.model.tests.write_path_topics import (
    new_slug,
    topic_sources,
    topics_fixture,  # noqa: F401 -- the fixture `topics`
)
from sefaria.model.topic import AuthorTopic, IntraTopicLink, IntraTopicLinkSet, RefTopicLink, Topic

pytestmark = pytest.mark.django_db

VT = vtitle("TopicHelpers En")
IMAGE = "https://storage.googleapis.com/img.sefaria.org/topics/wpchar.jpg"
IMAGE_TWO = "https://storage.googleapis.com/img.sefaria.org/topics/wpchar-two.jpg"


@pytest.fixture
def book(topics):
    title, he = topics.titles.new("TopicHelpers")
    make_simple_index(title, he)
    tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), VT, "en", ["one", "two", "three"], direction="ltr")
    return title


def _intra(slug):
    links = IntraTopicLinkSet({"$or": [{"fromTopic": slug}, {"toTopic": slug}]})
    return sorted((link.fromTopic, link.toTopic, link.linkType, link.dataSource) for link in links)


def _link(slug, tref, link_type="about"):
    return RefTopicLink().load({"toTopic": slug, "linkType": link_type, "ref": tref, "dataSource": "learning-team"})


class TestEditTopicSource:
    def test_create_sets_primacy_languages_and_description(self, topics, book):
        t = topics.topic("edit")
        r1, r2 = f"{book} 1:1", f"{book} 1:2"
        out = edit_topic_source(t.slug, r1, r1, interface_lang="en", description={"title": "T1", "prompt": "P1"})
        link = _link(t.slug, r1)
        assert link.order == {"availableLangs": ["en"], "curatedPrimacy": {"en": 1}}
        assert link.descriptions == {"en": {"title": "T1", "prompt": "P1"}}
        # what the API returns: the link prepared for the client and annotated with its topic
        assert (out["topic"], out["anchorRef"], out["anchorRefExpanded"]) == (t.slug, r1, [r1])
        assert out["dataSource"]["slug"] == "learning-team"
        assert out["order"]["numSources"] == 1
        assert out["descriptions"] == {"en": {"title": "T1", "prompt": "P1"}}

        # a second source goes to the top of its language; a second language of the first source starts at 1
        edit_topic_source(t.slug, r2, r2, interface_lang="en", description={"title": "T2", "prompt": "P2"})
        out = edit_topic_source(t.slug, r1, r1, interface_lang="he", description={"title": "כ", "prompt": "פ"})
        assert _link(t.slug, r2).order["curatedPrimacy"] == {"en": 2}
        first = _link(t.slug, r1)
        assert first._id == link._id
        assert first.order == {"availableLangs": ["en", "he"], "curatedPrimacy": {"en": 1, "he": 1}}
        assert first.descriptions == {"en": {"title": "T1", "prompt": "P1"}, "he": {"title": "כ", "prompt": "פ"}}
        assert out["order"]["numSources"] == 2
        assert (Topic.init(t.slug).numSources, Topic.init(t.slug).numSourceSheets) == (2, 0)

    def test_edit_changes_the_ref_and_merges_the_description(self, topics, book):
        t = topics.topic("editref")
        r1, r3 = f"{book} 1:1", f"{book} 1:3"
        edit_topic_source(t.slug, r1, r1, description={"title": "T1", "prompt": "P1"})
        link = _link(t.slug, r1)
        edit_topic_source(t.slug, r1, r3, creating_new_link=False, description={"title": "T1 edited"})
        assert _link(t.slug, r1) is None
        moved = _link(t.slug, r3)
        assert moved._id == link._id
        assert moved.descriptions == {"en": {"title": "T1 edited", "prompt": "P1"}}
        assert moved.order == {"availableLangs": ["en"], "curatedPrimacy": {"en": 1}}
        assert topic_sources(t) == [(r3, "about", "learning-team")]

    def test_a_missing_topic_is_an_error(self, topics, book):
        missing = new_slug("missing")
        assert edit_topic_source(missing, f"{book} 1:1", f"{book} 1:1") == {"error": "Topic does not exist."}


class TestOrderAndDeleteSources:
    @pytest.fixture
    def sourced(self, topics, book):
        t = topics.topic("ordered")
        refs = [f"{book} 1:1", f"{book} 1:2", f"{book} 1:3"]
        for r in refs:
            edit_topic_source(t.slug, r, r, interface_lang="en", description={"title": "T", "prompt": "P"})
        return t, refs

    def test_update_order_of_topic_sources(self, sourced):
        t, (r1, r2, r3) = sourced
        out = update_order_of_topic_sources(t.slug, [{"ref": r2}, {"ref": r3}, {"ref": r1}], TEST_UID, lang="en")
        # the first source of the list gets the highest primacy
        assert [(s["ref"], s["order"]["curatedPrimacy"]["en"]) for s in out["sources"]] == [(r1, 0), (r3, 1), (r2, 2)]
        assert [_link(t.slug, r).order["curatedPrimacy"] for r in (r1, r2, r3)] == [{"en": 0}, {"en": 2}, {"en": 1}]
        # another language is ordered on its own; a source without a learning-team link is skipped
        out = update_order_of_topic_sources(t.slug, [{"ref": r1}, {"ref": "Genesis 1:1"}], TEST_UID, lang="he")
        assert [s["ref"] for s in out["sources"]] == [r1]
        assert _link(t.slug, r1).order["curatedPrimacy"] == {"en": 0, "he": 1}

    def test_update_order_errors(self, topics, sourced):
        t, (r1, _r2, _r3) = sourced
        author = topics.topic("orderauthor", cls=AuthorTopic)
        missing = new_slug("missing")
        assert update_order_of_topic_sources(author.slug, [{"ref": r1}], TEST_UID) == {
            "error": "Author topic sources can't be reordered as they have a customized order."
        }
        assert update_order_of_topic_sources(missing, [{"ref": r1}], TEST_UID) == {
            "error": f"Topic {missing} doesn't exist."
        }
        assert update_order_of_topic_sources(t.slug, [{"ref": "WPChar No Such Book 1"}], TEST_UID) == {
            "error": "Invalid ref WPChar No Such Book 1"
        }

    def test_delete_ref_topic_link_by_language(self, sourced):
        t, (r1, r2, r3) = sourced
        edit_topic_source(t.slug, r1, r1, interface_lang="he", description={"title": "כ", "prompt": "פ"})
        link = _link(t.slug, r1)
        # with another language left, the link stays without this one
        assert delete_ref_topic_link(r1, t.slug, "about", "en") == {"status": "ok"}
        left = _link(t.slug, r1)
        assert left._id == link._id
        assert left.order["curatedPrimacy"] == {"he": 1}
        assert left.descriptions == {"he": {"title": "כ", "prompt": "פ"}}
        # the last language deletes the link
        assert delete_ref_topic_link(r1, t.slug, "about", "he") == {"status": "ok"}
        assert _link(t.slug, r1) is None
        assert topic_sources(t) == sorted([(r2, "about", "learning-team"), (r3, "about", "learning-team")])
        assert Topic.init(t.slug).numSources == 2

    def test_delete_ref_topic_link_errors(self, topics, sourced):
        t, (r1, _r2, _r3) = sourced
        missing = new_slug("missing")
        assert delete_ref_topic_link(r1, missing, "about", "en") == {"error": f"Topic {missing} doesn't exist."}
        topics.ref_link(t, "Genesis 1:1")  # not a learning-team link
        out = delete_ref_topic_link("Genesis 1:1", t.slug, "about", "en")
        assert out["error"].startswith(f"A learning-team link between Genesis 1:1 and {t.slug} doesn't exist.")
        assert len(topic_sources(t)) == 4


class TestImages:
    def test_image_helpers(self, topics):
        t = topics.topic("images")
        add_image_to_topic(t.slug, IMAGE, "A caption", "כיתוב")
        assert Topic.init(t.slug).image == {"image_uri": IMAGE, "image_caption": {"en": "A caption", "he": "כיתוב"}}
        # a new image without captions keeps the captions
        add_image_to_topic(t.slug, IMAGE_TWO)
        assert Topic.init(t.slug).image == {
            "image_uri": IMAGE_TWO,
            "image_caption": {"en": "A caption", "he": "כיתוב"},
        }
        add_secondary_image_to_topic(t.slug, IMAGE)
        assert Topic.init(t.slug).secondary_image_uri == IMAGE
        delete_image_from_topic(t.slug)
        delete_secondary_image_from_topic(t.slug)
        loaded = Topic.init(t.slug)
        assert not hasattr(loaded, "image")
        assert not hasattr(loaded, "secondary_image_uri")


class TestCategoryChange:
    def test_move_between_the_root_and_categories(self, topics, book):
        t = topics.topic("moved", isTopLevelDisplay=True)
        cat, cat2 = topics.topic("category"), topics.topic("categorytwo")
        topics.ref_link(t, f"{book} 1:1")

        # from the root into a category: a displays-under link, and the topic is no longer top-level
        assert topic_change_category(Topic.init(t.slug), cat.slug) is not None
        assert _intra(t.slug) == [(t.slug, cat.slug, "displays-under", "sefaria")]
        assert Topic.init(t.slug).isTopLevelDisplay is False
        link = IntraTopicLink().load({"fromTopic": t.slug, "linkType": "displays-under"})

        # to another category: the same link, pointed at the new category
        topic_change_category(Topic.init(t.slug), cat2.slug)
        assert _intra(t.slug) == [(t.slug, cat2.slug, "displays-under", "sefaria")]
        assert IntraTopicLink().load({"fromTopic": t.slug, "linkType": "displays-under"})._id == link._id

        # the same category again: nothing
        assert topic_change_category(Topic.init(t.slug), cat2.slug) is None

        # back to the root: the link goes, and a topic with sources and no children displays under itself
        topic_change_category(Topic.init(t.slug), Topic.ROOT)
        assert _intra(t.slug) == [(t.slug, t.slug, "displays-under", "sefaria")]
        assert Topic.init(t.slug).isTopLevelDisplay is True

        # into a category again: the self-link is no longer needed
        topic_change_category(Topic.init(t.slug), cat.slug)
        assert _intra(t.slug) == [(t.slug, cat.slug, "displays-under", "sefaria")]

    def test_a_topic_is_not_its_own_category(self, topics):
        t = topics.topic("selfcat")
        with pytest.raises(AssertionError):
            topic_change_category(t, t.slug)


class TestUpdateTopic:
    def test_update_topic_fields(self, topics):
        t = topics.topic("updated", isTopLevelDisplay=True)
        titles = [
            {"text": f"WPChar Updated {t.slug}", "lang": "en", "primary": True},
            {"text": "מעודכן", "lang": "he", "primary": True},
        ]
        out = update_topic(
            Topic.init(t.slug),
            titles=titles,
            description={"en": "A description", "he": "תיאור"},
            categoryDescritpion={"en": "A category description", "he": "תיאור קטגוריה"},
            image={"image_uri": IMAGE, "image_caption": {"en": "A caption", "he": "כיתוב"}},
            manual=True,
            rebuild_toc=False,
        )
        assert out.slug == t.slug
        loaded = Topic.init(t.slug)
        assert loaded.titles == titles
        assert loaded.description == {"en": "A description", "he": "תיאור"}
        assert loaded.categoryDescription == {"en": "A category description", "he": "תיאור קטגוריה"}
        assert (loaded.data_source, loaded.description_published) == ("sefaria", True)
        assert loaded.image["image_uri"] == IMAGE
        # an empty image uri removes the image and its captions
        update_topic(
            Topic.init(t.slug), image={"image_uri": "", "image_caption": {"en": "", "he": ""}}, rebuild_toc=False
        )
        assert not hasattr(Topic.init(t.slug), "image")

    def test_update_topic_changes_the_category(self, topics):
        t = topics.topic("recategorized", isTopLevelDisplay=True)
        cat = topics.topic("newcategory")
        update_topic(Topic.init(t.slug), category=cat.slug, origCategory=Topic.ROOT, rebuild_toc=False)
        assert _intra(t.slug) == [(t.slug, cat.slug, "displays-under", "sefaria")]
        assert Topic.init(t.slug).isTopLevelDisplay is False

    def test_links_written_in_a_description_become_links(self, topics, book):
        t, other = topics.topic("markdown"), topics.topic("markdownother")
        url = model.Ref(f"{book} 1:1").url()
        description = {"en": f"See [the other](/topics/{other.slug}) and [a source](/{url}).", "he": ""}
        update_topic(Topic.init(t.slug), description=description, rebuild_toc=False)
        tool = "learning-team-editing-tool"
        assert _intra(t.slug) == [(other.slug, t.slug, "related-to", tool)]
        assert topic_sources(t) == [(f"{book} 1:1", "about", tool)]
        assert Topic.init(t.slug).numSources == 1
        # the links of a description are replaced with it
        update_topic(Topic.init(t.slug), description={"en": "Nothing linked.", "he": ""}, rebuild_toc=False)
        assert _intra(t.slug) == []
        assert topic_sources(t) == []
        assert Topic.init(t.slug).numSources == 0
