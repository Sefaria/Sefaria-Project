import structlog

from sefaria.model.linker.has_match_template import MatchTemplateMixin

from . import abstract as abst
from . import text

logger = structlog.get_logger(__name__)


class Passage(abst.AbstractMongoRecord, MatchTemplateMixin):
    """
    Sugyot
    """

    collection = "passage"
    storage_domain = "topics"  # external resources are part of slice 6 (text_model/repository/resources.py)

    required_attrs = [
        "full_ref",  # ""
        "type",  # "Mishnah" or "Sugya"
        "ref_list",  # []
    ]
    optional_attrs = [
        "same_as",  # []
        "source",
        "match_templates",
    ]

    possible_types = ["Mishnah", "Sugya", "passage", "biblical-story"]

    # Postgres (domain `topics`): PASSAGE, ANCHOR, MATCH_TEMPLATE (text_model/repository/write_resources.py); `ref_list`
    # is computed from the anchor on read, `same_as` is not stored
    postgres_writes = True

    def _write_postgres(self, is_new_obj):
        from text_model.repository.write_resources import save_passage

        self._id = save_passage(self, is_new_obj)

    def _delete_postgres(self):
        from text_model.repository.write_resources import delete_passage

        delete_passage(self._id)

    @classmethod
    def containing_segment(cls, ref):
        # get shortest passage containing this segment ref
        assert isinstance(ref, text.Ref)
        assert ref.is_segment_level()
        passages = PassageSet({"ref_list": ref.starting_ref().normal()})
        return min(passages, key=lambda passage: len(passage.ref_list)) if passages else None

    def _normalize(self):
        super()._normalize()
        self.ref_list = [r.normal() for r in self.ref().range_list()]
        if type == "Mishnah":
            pass
            # Look up mishnah-in-talmud links for this mishnah, get the Mishnah location and put in sameAs

    def _validate(self):
        super()._validate()
        assert self.type in self.possible_types

    def ref(self):
        return text.Ref(self.full_ref)


class PassageSet(abst.AbstractMongoSet):
    recordClass = Passage
