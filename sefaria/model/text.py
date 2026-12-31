"""
text.py
"""

import dataclasses
import time
from functools import partial, reduce
from typing import Optional, Union

import structlog

from remote_config.keys import REF_CACHE_LIMIT_KEY
from sefaria.system.progress_context import report_progress

logger = structlog.get_logger(__name__)

import copy
import itertools
import json
import sys
from collections import OrderedDict, defaultdict

import bleach
import re2 as re
import regex
from bs4 import BeautifulSoup
from pymongo.errors import OperationFailure

import sefaria.system.cache as scache
from django_topics.models.topic import Topic as DjangoTopic
from sefaria.helper.skip_tracking import bad_record_guard, build_pathway, log_skip
from sefaria.system.cache import gen_cache
from sefaria.system.database import db
from sefaria.system.exceptions import (
    BookNameError,
    BuildDegradationError,
    ComplexBookLevelRefError,
    DictionaryEntryNotFoundError,
    IndexSchemaError,
    InputError,
    MissingKeyError,
    NoVersionFoundError,
    PartialRefInputError,
)

from . import abstract as abst
from .schema import (
    AddressType,
    AltStructNode,
    DictionaryEntryNode,
    DictionaryNode,
    JaggedArrayNode,
    SheetNode,
    Term,
    TermSet,
    TitledTreeNode,
    TitleGroup,
    VirtualNode,
    deserialize_tree,
)

skip_bad_record = bad_record_guard(logger)
from remote_config import remoteConfigCache
from sefaria.constants import model as constants
from sefaria.datatype.jagged_array import JaggedArray, JaggedTextArray
from sefaria.helper.normalization import NormalizerFactory
from sefaria.settings import DISABLE_AUTOCOMPLETER, DISABLE_INDEX_SAVE, USE_VARNISH
from sefaria.utils.hebrew import has_hebrew, hebrew_term, is_all_hebrew
from sefaria.utils.util import flatten_jagged_array, list_depth, truncate_string

"""
                ----------------------------------
                         Index, IndexSet
                ----------------------------------
"""


class AbstractIndex:
    def contents(self, raw=False, **kwargs):
        pass

    def versionSet(self):
        return VersionSet({"title": self.title})

    def versionState(self):
        from . import version_state

        return version_state.VersionState(self.title)

    def is_new_style(self):
        return bool(getattr(self, "nodes", None))

    def get_title(self, lang="en"):
        if lang == "en":
            return self._title

        return self.nodes.primary_title(lang)

    def set_title(self, title, lang="en"):
        if getattr(self, "nodes", None) is None:
            if lang == "en":
                self._title = title
            return

        if lang == "en":
            self._title = (
                title  # we need to store the title attr in a physical storage, note that .title is a virtual property
            )
            self.nodes.key = title

        old_primary = self.nodes.primary_title(lang)
        self.nodes.add_title(title, lang, True, True)
        if old_primary != title:  # then remove the old title, we don't want it.
            self.nodes.remove_title(old_primary, lang)

    title = property(get_title, set_title)

    def all_section_refs(self):
        refs = []
        vs = self.versionState()
        content_nodes = self.nodes.get_leaf_nodes()
        for c in content_nodes:
            sections = None
            try:
                state_ja = vs.state_node(c).ja("all")
                for indxs in state_ja.non_empty_sections():
                    sections = [a + 1 for a in indxs]
                    refs += [
                        Ref(
                            _obj={
                                "index": vs.index,
                                "book": vs.index.nodes.full_title("en"),
                                "primary_category": vs.index.get_primary_category(),
                                "index_node": c,
                                "sections": sections,
                                "toSections": sections,
                            }
                        )
                    ]
            except Exception as e:
                logger.warning(
                    "Failed to generate references for {}, section {}. {}".format(
                        c.full_title("en"), ".".join([str(s) for s in sections]) if sections else "-", str(e)
                    )
                )
        return refs

    def all_segment_refs(self):
        seg_refs = []
        for sec_ref in self.all_section_refs():
            seg_refs += sec_ref.all_subrefs()
        return seg_refs

    def all_top_section_refs(self):
        """Returns a list of refs one step below root"""
        section_refs = self.all_section_refs()
        tally = {}
        refs = []
        for oref in section_refs:
            top_ref = oref.top_section_ref()
            if top_ref.normal() not in tally:
                tally[top_ref.normal()] = 1
                refs.append(top_ref)
        return refs

    def author_objects(self):
        from . import topic

        return [topic.Topic.init(slug) for slug in getattr(self, "authors", []) if topic.Topic.init(slug)]

    def composition_time_period(self):
        return None

    def composition_place(self):
        return None

    def publication_place(self):
        return None

    def publication_time_period(self):
        return None

    def contents_with_content_counts(self):
        """
        Returns the `contents` dictionary with each node annotated with section lengths info
        from version_state.
        """
        contents = self.contents()
        vstate = self.versionState()

        def simplify_version_state(vstate_node):
            return aggregate_available_texts(vstate_node["_all"]["availableTexts"])

        def aggregate_available_texts(available):
            """Returns a jagged arrary of ints that counts the number of segments in each section,
            (by throwing out the number of versions of each segment)"""
            if len(available) == 0 or type(available[0]) is int:
                return len(available)
            return [aggregate_available_texts(x) for x in available]

        def annotate_schema(schema, vstate):
            if "nodes" in schema:
                for node in schema["nodes"]:
                    if "key" in node:
                        annotate_schema(node, vstate[node["key"]])
            else:
                schema["content_counts"] = simplify_version_state(vstate)

        annotate_schema(contents["schema"], vstate.content)
        return contents


@dataclasses.dataclass(frozen=True)
class TocSerializationOptions:
    include_first_section: bool = False
    include_flags: bool = False
    include_base_texts: bool = True
    include_authors: bool = False


def unreleased_index_titles(titles):
    """
    Which of `titles` (primary titles) belong to unreleased Indexes. Reads db.index directly,
    so it works in public processes, where those Indexes are invisible. Postgres holds no unreleased Index.
    """
    titles = [t for t in titles if t]
    if not titles or Index._on_postgres():
        return set()
    return set(db.index.distinct("title", {"title": {"$in": titles}, "unreleased": True}))


def unreleased_category_path(path):
    """The topmost unreleased Category among `path` and its ancestors, or None. Reads db.category directly
    (Postgres holds no unreleased Category)."""
    paths = [list(path[:i]) for i in range(1, len(path or []) + 1)]
    if not paths or Index._on_postgres():  # Category and Index are one storage domain
        return None
    hidden = [c["path"] for c in db.category.find({"path": {"$in": paths}, "unreleased": True}, {"path": 1})]
    return min(hidden, key=len) if hidden else None


def is_unreleased_version(index, version_title, lang):
    """
    True if the version of `index` called `version_title` in `lang` (the legacy "en"/"he", which with the
    title and versionTitle identifies a version), or the book itself, is unreleased. Reads db.texts
    directly, so it works in public processes, where those versions are invisible. Postgres holds none.
    """
    if index.is_unreleased():
        return True
    if Version._on_postgres():
        return False
    query = {"title": index.title, "versionTitle": version_title, "language": lang, "unreleased": True}
    return db.texts.find_one(query, {"_id": 1}) is not None


def unreleased_full_titles(lang, exclude_id=None):
    """
    Every title in `lang` that an unreleased Index answers to: the full titles of all its nodes, as the library
    would know them. Public processes can't see these books, so the library can't answer for them.
    Builds each unreleased Index from db.index; there are few of them. Postgres holds none.
    """
    if Index._on_postgres():
        return set()
    query = {"unreleased": True}
    if exclude_id is not None:
        query["_id"] = {"$ne": exclude_id}
    titles = set()
    for raw in db.index.find(query):
        try:
            titles.update(Index(raw).all_titles(lang))
        except Exception:  # one broken hidden record must not block every public book save
            logger.exception("Could not build unreleased Index for the title check", title=raw.get("title"))
    return titles


class Index(abst.AbstractMongoRecord, AbstractIndex):
    """
    Index objects define the names and structure of texts stored in the system.
    There is an Index object for every text.

    """

    collection = "index"
    storage_domain = "index"
    history_noun = "index"
    criteria_field = "title"
    criteria_override_field = "oldTitle"  # used when primary attribute changes. field that holds old value.
    track_pkeys = True
    pkeys = ["title", "compPlace", "pubPlace"]

    required_attrs = ["title", "categories"]
    optional_attrs = [
        "schema",  # required for new style
        "alt_structs",  # optional for new style
        "default_struct",  # optional for new style
        "exclude_structs",  # optional, specifies which structs the client should ignore when displaying navigation ToCs
        "order",  # optional for old style and new
        "authors",
        "enDesc",
        "heDesc",
        "enShortDesc",
        "heShortDesc",
        "pubDate",
        "hasErrorMargin",  # (bool) whether or not compDate is exact.  used to be 'errorMargin' which was an integer amount that compDate was off by
        "compDate",
        "compPlace",
        "pubPlace",
        "era",
        "dependence",  # (str) Values: "Commentary" or "Targum" - to denote commentaries and other potential not standalone texts
        "base_text_titles",  # (list) the base book(s) this one is dependant on
        "base_text_mapping",  # (str) string that matches a key in sefaria.helper.link.AutoLinkerFactory._class_map
        "collective_title",  # (str) string value for a group of index records - the former commentator name. Requires a matching term.
        "is_cited",  # (bool) only indexes with this attribute set to True will be picked up as a citation in a text by default
        "lexiconName",  # (str) For dictionaries - the name used in the Lexicon collection
        "dedication",  # (dict) Dedication texts, keyed by language
        "hidden",  # (bool) Default false.  If not present, Index is visible in all TOCs.  True value hides the text in the main TOC, but keeps it in the search toc.
        "corpora",  # (list[str]) List of corpora that this index is included in. Currently these are just strings without validation. First element is used to group texts for determining version preference within a corpus.
        "unreleased",  # (bool) Default false.  True hides the book from every process where SHOW_UNRELEASED_CONTENT is False. Set it on the very first save; it can later be cleared (published), never set again.
    ]
    has_release_flag = True

    def _unreleased_parent(self):
        hidden_bases = unreleased_index_titles(getattr(self, "base_text_titles", None) or [])
        if hidden_bases:
            return f"its base text {sorted(hidden_bases)[0]}"
        hidden_path = unreleased_category_path(getattr(self, "categories", None) or [])
        if hidden_path:
            return "its category {}".format("/".join(hidden_path))
        return None

    def __str__(self):
        return f"Index: {self.title}"

    def __repr__(self):  # Wanted to use orig_tref, but repr can not include Unicode
        return f"{self.__class__.__name__}().load({{'title': '{self.title}'}})"

    def save(self, override_dependencies=False):
        if DISABLE_INDEX_SAVE:
            raise InputError("Index saving has been disabled on this system.")
        return super().save(override_dependencies=override_dependencies)

    # Postgres (domain `index`): the work and its structures are written by the loader's own units on this
    # document, in one unit of work (text_model/repository/write_library.py; complete-model.md Decided 58).
    postgres_writes = True

    def _write_postgres(self, is_new_obj):
        from text_model.repository import write_library
        from text_model.repository.library_docs import synthetic_id

        doc = {k: v for k, v in self._saveable_attrs().items() if k != self.id_field}
        old_title = None if is_new_obj else self.pkeys_orig_values.get("title")
        moves, readdress = write_library.pending_structure_change()
        work_id = write_library.save_index(
            self,
            doc,
            old_title=old_title if old_title != self.title else None,
            content_moves=moves,
            readdress=readdress,
        )
        if is_new_obj:
            self._id = synthetic_id("index", work_id)

    def _delete_postgres(self):
        from text_model.repository import write_library

        write_library.delete_work(self.title)

    def _set_derived_attributes(self):
        if getattr(self, "schema", None):
            self.nodes = deserialize_tree(self.schema, index=self)
            # Our pattern has been to validate on save, not on load
            # self.nodes.validate()
        else:
            self.nodes = None
        self._set_struct_objs()

    def _set_struct_objs(self):
        self.struct_objs = {}
        if getattr(self, "alt_structs", None) and self.nodes:
            for name, struct in list(self.alt_structs.items()):
                self.struct_objs[name] = deserialize_tree(struct, index=self, struct_class=AltStructNode)
                self.struct_objs[name].title_group = self.nodes.title_group

    def is_complex(self):
        return getattr(self, "nodes", None) and self.nodes.has_children()

    def contents(self, raw=False, with_content_counts=False, with_related_topics=False, **kwargs):
        if raw:
            contents = super().contents()
        else:
            # adds a set of legacy fields like 'titleVariants', expands alt structures with preview, etc.
            contents = self.nodes.as_index_contents()
            if with_content_counts:
                contents["schema"] = self.annotate_schema_with_content_counts(contents["schema"])
                contents["firstSectionRef"] = Ref(self.title).first_available_section_ref().normal()

            contents = self.expand_metadata_on_contents(contents)
        return contents

    def annotate_schema_with_content_counts(self, schema):
        """
        Returns the `schema` dictionary with each node annotated with section lengths info
        from version_state.
        """
        vstate = self.versionState()

        def simplify_version_state(vstate_node):
            return aggregate_available_texts(vstate_node["_all"]["availableTexts"])

        def aggregate_available_texts(available):
            """Returns a jagged arrary of ints that counts the number of segments in each section,
            (by throwing out the number of versions of each segment)"""
            if len(available) == 0 or type(available[0]) is int:
                return len(available)
            return [aggregate_available_texts(x) for x in available]

        def annotate_schema(schema, vstate):
            if "nodes" in schema:
                for node in schema["nodes"]:
                    if "key" in node:
                        annotate_schema(node, vstate[node["key"]])
            else:
                schema["content_counts"] = simplify_version_state(vstate)

        annotate_schema(schema, vstate.content)

        return schema

    def expand_metadata_on_contents(self, contents):
        """
        Decorates contents with expanded meta data such as Hebrew author names, human readable date strings etc.
        :param contents: the initial dictionary of contents
        :return: a dictionary of contents with additional fields
        """
        authors = self.author_objects()
        if len(authors):
            contents["authors"] = [
                {"en": author.get_primary_title("en"), "he": author.get_primary_title("he"), "slug": author.slug}
                for author in authors
            ]

        if getattr(self, "collective_title", None):
            contents["collective_title"] = {"en": self.collective_title, "he": hebrew_term(self.collective_title)}

        if getattr(self, "base_text_titles", None):
            contents["base_text_titles"] = [
                {"en": btitle, "he": hebrew_term(btitle)} for btitle in self.base_text_titles
            ]

        contents["heCategories"] = list(map(hebrew_term, self.categories))
        contents = self.time_period_and_place_contents(contents)
        return contents

    def time_period_and_place_contents(self, contents):
        """Used to expand contents for date and time info"""
        for k, f in [("compDateString", self.composition_time_period), ("pubDateString", self.publication_time_period)]:
            time_period = f()
            if time_period:
                contents[k] = {"en": time_period.period_string("en"), "he": time_period.period_string("he")}

        for k, f in [("compPlaceString", self.composition_place), ("pubPlaceString", self.publication_place)]:
            place = f()
            if place:
                contents[k] = {"en": place.primary_name("en"), "he": place.primary_name("he")}
        return contents

    def _saveable_attrs(self):
        d = {k: getattr(self, k) for k in self._saveable_attr_keys() if hasattr(self, k)}
        if getattr(self, "nodes", None):
            d["schema"] = self.nodes.serialize()
        if getattr(self, "struct_objs", None):
            d["alt_structs"] = {}
            for name, obj in list(self.struct_objs.items()):
                c = obj.serialize()
                del c["titles"]
                d["alt_structs"][name] = c
        return d

    def versions_are_sparse(self):
        """
        This function is just a convenience function!
        It's left as legacy code to estimate completion on a sparse text.
        Do not write code that depends on it.
        """
        return getattr(self, "base_text_mapping", None) == "many_to_one"

    def is_dependant_text(self):
        return getattr(self, "dependence", None) is not None

    def all_titles(self, lang):
        if self.nodes:
            return self.nodes.all_tree_titles(lang)
        return None

    """         Alternate Title Structures          """

    def set_alt_structure(self, name, struct_obj):
        """
        :param name: String
        :param struct_obj:  :py.class:`TitledTreeNode`
        :return:
        """
        self.struct_objs[name] = struct_obj
        self.struct_objs[name].title_group = self.nodes.title_group

    def get_alt_structure(self, name):
        """
        :returns: :py.class:`TitledTreeNode`
        """
        return self.struct_objs.get(name)

    def get_alt_structures(self):
        return self.struct_objs

    def has_alt_structures(self):
        return bool(self.struct_objs)

    # These next 3 functions parallel functions on Library, but are simpler.  Refactor?
    def alt_titles_dict(self, lang):
        title_dict = {}
        for key, tree in list(self.get_alt_structures().items()):
            title_dict.update(tree.title_dict(lang))
        return title_dict

    def alt_titles_regex(self, lang):
        full_title_list = list(self.alt_titles_dict(lang).keys())
        alt_titles = list(map(re.escape, full_title_list))
        reg = "(?P<title>" + "|".join(sorted(alt_titles, key=len, reverse=True)) + r")($|[:., ]+)"
        # increase max memory b/c re2 is RAM limited and the titles regex exceeds this limit
        options = re.Options()
        options.max_mem = 384 * 1024 * 1024
        return re.compile(reg, options=options)

    def get_alt_struct_node(self, title, lang=None):
        if not lang:
            lang = "he" if has_hebrew(title) else "en"
        return self.alt_titles_dict(lang).get(title)

    def get_alt_struct_roots(self):
        """
        Return list of the highest alt struct nodes that have real content. Currently, the highest level alt struct node
        has no useful information.
        @return:
        """
        return reduce(lambda a, b: a + b.children, self.get_alt_structures().values(), [])

    def get_alt_struct_leaves(self):

        def alt_struct_nodes_helper(node, nodes):
            if node.is_leaf():
                nodes.append(node)
            else:
                for child in node.children:
                    alt_struct_nodes_helper(child, nodes)

        nodes = []
        for node in self.get_alt_struct_roots():
            alt_struct_nodes_helper(node, nodes)
        return nodes

    def get_trimmed_alt_structs_for_ref(self, oref) -> dict:
        """
        this function takes the index's alt_structs and reduce it to the relevant ref
        """
        # Set up empty Array that mirrors text structure
        alts_ja = JaggedArray()
        for key, struct in self.get_alt_structures().items():
            # Assuming these are in order, continue if it is before ours, break if we see one after
            for n in struct.get_leaf_nodes():
                wholeRef = Ref(n.wholeRef).default_child_ref().as_ranged_segment_ref()
                if wholeRef.ending_ref().precedes(oref):
                    continue
                if wholeRef.starting_ref().follows(oref):
                    break

                # It's in our territory
                wholeRefStart = wholeRef.starting_ref()
                if oref.contains(wholeRefStart) and not wholeRefStart.contains(oref):
                    indxs = [k - 1 for k in wholeRefStart.in_terms_of(oref)]
                    val = {"en": [], "he": []}
                    try:
                        val = alts_ja.get_element(indxs) or val
                    except IndexError:
                        pass
                    val["en"] += [n.primary_title("en")]
                    val["he"] += [n.primary_title("he")]
                    val["whole"] = True
                    alts_ja.set_element(indxs, val)

                if getattr(n, "refs", None):
                    for i, r in enumerate(n.refs):
                        # skip empty refs
                        if not r:
                            continue
                        subRef = Ref(r)
                        subRefStart = subRef.starting_ref()
                        if oref.contains(subRefStart) and not subRefStart.contains(oref):
                            indxs = [k - 1 for k in subRefStart.in_terms_of(oref)]
                            val = {"en": [], "he": []}
                            try:
                                val = alts_ja.get_element(indxs) or val
                            except IndexError:
                                pass
                            # i == 0 is Rishon, the first aliyah, which coincides with the
                            # parasha start. Keep it out of the en/he title lists (that slot
                            # already shows the parasha name), but still record its aliyah
                            # metadata below so the reader can render "Parashat X: First".
                            if i != 0:
                                val["en"] += [n.sectionString([i + 1], "en", title=False)]
                                val["he"] += [n.sectionString([i + 1], "he", title=False)]
                            # Attach the aliyah and its containing parasha to every aliyah
                            # entry, so the reader can show the parasha on each aliyah even in
                            # chapters that begin mid-parasha (where no "whole" marker exists).
                            val["aliyah_en"] = n.sectionString([i + 1], "en", title=False)
                            val["aliyah_he"] = n.sectionString([i + 1], "he", title=False)
                            val["parasha_en"] = n.primary_title("en")
                            val["parasha_he"] = n.primary_title("he")
                            alts_ja.set_element(indxs, val)
                        elif subRefStart.follows(oref):
                            break

        return alts_ja.array()

    def composition_place(self):
        from . import place

        if getattr(self, "compPlace", None) is None:
            return None
        return place.Place().load({"key": self.compPlace})

    def publication_place(self):
        from . import place

        if getattr(self, "pubPlace", None) is None:
            return None
        return place.Place().load({"key": self.pubPlace})

    # This is similar to logic on GardenStop
    def composition_time_period(self):
        return self._get_time_period("compDate", margin_field="hasErrorMargin")

    def publication_time_period(self):
        return self._get_time_period("pubDate")

    def best_time_period(self):
        """
        :return: TimePeriod: First tries to return `compDate`.
        If no compDate or compDate is an empty list, _get_time_period returns None and it then looks at author info
        """
        compDatePeriod = self._get_time_period("compDate", margin_field="hasErrorMargin")
        if compDatePeriod:
            return compDatePeriod
        author = self.author_objects()[0] if len(self.author_objects()) > 0 else None
        tp = author and author.most_accurate_time_period()
        return tp

    def _get_time_period(self, date_field, margin_field=""):
        """
        Assumes that value of `date_field` ('pubDate' or 'compDate') is a list of integers.
        """
        from . import timeperiod

        years = getattr(self, date_field, [])
        if years is None or len(years) == 0:
            return None
        try:
            error_margin = getattr(self, margin_field, False) if margin_field else False
        except ValueError:
            error_margin = False
        startIsApprox = endIsApprox = error_margin
        if len(years) > 1:
            start, end = years
        else:
            start = end = years[0]
        return timeperiod.TimePeriod(
            {"start": start, "startIsApprox": startIsApprox, "end": end, "endIsApprox": endIsApprox}
        )

    # Index changes behavior of load_from_dict, so this circumvents that changed behavior to call load_from_dict on the abstract superclass
    def update_from_dict(self, d):
        return super().load_from_dict(d, is_init=False)

    def load_from_dict(self, d, is_init=False):
        if d:
            if not d.get("categories"):
                raise InputError("Please provide category for Index record: {}.".format(d.get("title")))

            # Data is being loaded from dict in old format, rewrite to new format,
            # Used by GUI Index tools (Index Editor and the /add/new index creation tool) that do not pass a 'schema'
            # Assumption is that d has a complete title collection
            if "schema" not in d:
                node = getattr(self, "nodes", None)
                if node:
                    node._init_title_defaults()
                else:
                    node = JaggedArrayNode()

                node.key = d.get("title")

                if node.is_flat():
                    sn = d.pop("sectionNames", None)
                    if sn:
                        node.sectionNames = sn
                        node.depth = len(node.sectionNames)
                    else:
                        raise InputError("Please specify section names for Index record.")

                    if self.is_new():
                        if d["categories"][0] == "Talmud" and d["categories"][1] == "Bavli":
                            node.addressTypes = ["Talmud", "Integer"]
                        else:
                            node.addressTypes = ["Integer" for _ in range(node.depth)]

                # Build titles
                node.add_title(d["title"], "en", True)

                tv = d.pop("titleVariants", None)
                if tv:
                    for t in tv:
                        lang = "he" if has_hebrew(t) else "en"
                        node.add_title(t, lang)

                ht = d.pop("heTitle", None)
                if ht:
                    node.add_title(ht, "he", True)

                htv = d.pop("heTitleVariants", None)
                if htv:
                    for t in htv:
                        node.add_title(t, "he")

                d["schema"] = node.serialize()

            # TODO: should this functionality be on load()?
            if "oldTitle" in d and "title" in d and d["oldTitle"] != d["title"]:
                self.load({"title": d["oldTitle"]})
                # self.titleVariants.remove(d["oldTitle"])  # let this be determined by user
        return super().load_from_dict(d, is_init)

    @staticmethod
    def get_title_quotations_variants(title):
        """
        If there is a quotation, fancy quotation, or gershayim in title, return two titles also with quotations.
        For example, if title is 'S"A', return a list of 'S”A' and
        'S״A'
        :param title: str
        :return: list
        """
        titles = []
        quotes = ['"', "״", "”"]
        found_quotes = [quote for quote in quotes if quote in title]
        for found_quote_char in found_quotes:
            titles += [
                title.replace(found_quote_char, quote_char) for quote_char in quotes if quote_char != found_quote_char
            ]
        return titles

    def normalize_titles_with_quotations(self):
        # for all Index and node hebrew titles, this function does the following:
        # 1. any title that has regular quotes, gershayim, or fancy quotes will now have two corresponding
        # titles where the characters are exactly the same except for the type of quote
        # 2. all primary titles will not have gershayim or fancy quotes, but only have regular quotes or none at all.
        # 3. all titles have either gershayim or fancy quotes or regular quotes or none at all,
        # so that no title can have two different types of quotes.
        primary_title = self.get_title("he").replace("״", '"').replace("”", '"')
        self.nodes.add_title(primary_title, "he", True, True)
        index_titles = [primary_title]
        for title in self.schema["titles"]:
            if title["lang"] == "he" and title.get("primary", False) is False:
                index_titles.append(title["text"])

        for title in index_titles:
            title = title.replace("״", '"').replace("”", '"')
            new_titles = [title] + self.get_title_quotations_variants(title)
            for new_title in new_titles:
                if new_title not in index_titles:
                    self.nodes.add_title(new_title, "he")

        for node in self.nodes.children:
            if getattr(node, "default", False) is False and getattr(node, "sharedTitle", "") == "":
                primary_title = node.get_primary_title("he")
                primary_title = primary_title.replace("״", '"').replace("”", '"')
                node.add_title(primary_title, "he", True, True)
                node_titles = node.get_titles("he")
                for node_title in node_titles:
                    node_title = node_title.replace("״", '"').replace("”", '"')
                    new_titles = [node_title] + self.get_title_quotations_variants(node_title)
                    for new_title in new_titles:
                        if new_title not in node_titles:
                            node.add_title(new_title, "he")

    def _normalize(self):
        self.title = self.title.strip()
        self.title = self.title[0].upper() + self.title[1:]

        if getattr(self, "is_cited", False):
            self.normalize_titles_with_quotations()

        if isinstance(getattr(self, "authors", None), str):
            self.authors = [self.authors]

        if not self.is_new():
            for t in [self.title, self.nodes.primary_title("en"), self.nodes.key]:  # This sets a precedence order
                if t != self.pkeys_orig_values["title"]:  # One title changed, update all of them.
                    self.title = t
                    self.nodes.key = t
                    self.nodes.add_title(t, "en", True, True)
                    break
            self._update_alt_structs_on_title_change()

        """
        Make sure these fields do not appear:
        "titleVariants",      # required for old style
        "sectionNames",       # required for old style simple texts, sometimes erroneously present for commnetary
        "heTitle",            # optional for old style
        "heTitleVariants",    # optional for old style
        "maps",               # deprecated
        "length",             # optional for old style
        "lengths",            # optional for old style
        "transliteratedTitle",# optional for old style
        """
        deprecated_attrs = [
            "titleVariants",
            "sectionNames",
            "heTitle",
            "heTitleVariants",
            "maps",
            "length",
            "lengths",
            "transliteratedTitle",
        ]
        for attr in deprecated_attrs:
            if getattr(self, attr, None):
                delattr(self, attr)

        # Index Editor can set collective_title and dependence to empty string if admin doesn't fill in a value.
        # likewise, it can set base_text_titles to [] but we don't want empty strings/lists for these fields in the database
        if getattr(self, "base_text_titles", None) == []:  # if base_text_titles is present but is empty list
            delattr(self, "base_text_titles")
        if getattr(self, "dependence", None) == "":
            delattr(self, "dependence")
        if hasattr(self, "collective_title"):
            if self.collective_title == "":
                del self.collective_title

    def _update_alt_structs_on_title_change(self):
        old_title = self.pkeys_orig_values["title"]
        new_title = self.nodes.primary_title("en")

        def change_alt_node_refs(node):
            if "wholeRef" in node:
                node["wholeRef"] = node["wholeRef"].replace(old_title, new_title)
            if "refs" in node:
                node["refs"] = [r.replace(old_title, new_title) for r in node["refs"]]
            if "nodes" in node:
                for n in node["nodes"]:
                    change_alt_node_refs(n)

        alts = getattr(self, "alt_structs", None)
        if alts and old_title != new_title:
            for alt in alts.values():
                change_alt_node_refs(alt)
            self._set_struct_objs()

    def _validate(self):
        assert super()._validate()

        # Keys that should be non empty lists
        non_empty = ["categories"]

        for key in non_empty:
            if not isinstance(getattr(self, key, None), list) or len(getattr(self, key, [])) == 0:
                raise InputError(f"{key} field must be a non empty list of strings.")

        # allow only ASCII in text titles
        if not self.title.isascii():
            raise InputError("Text title may contain only simple English characters.")

        # Disallow special characters in text titles
        if any((c in ":.-\\/") for c in self.title):
            raise InputError("Text title may not contain periods, hyphens or slashes.")

        # Disallow special character in categories
        for cat in self.categories:
            if any((c in ".-") for c in cat):
                raise InputError("Categories may not contain periods or hyphens.")

        for btitle in getattr(self, "base_text_titles", []):
            try:
                library.get_index(btitle)
            except BookNameError:
                raise InputError("Base Text Titles must point to existing texts in the system.")

        if self.is_unreleased():
            for place_key in ["compPlace", "pubPlace"]:  # the Index save hook would write these to public Place records
                if getattr(self, place_key, None):
                    raise InputError(f"Unreleased books may not set {place_key}.")

        from sefaria.model import Category

        if not Category().load({"path": self.categories}):
            raise InputError("You must create category {} before adding texts to it.".format("/".join(self.categories)))

        for date_key in ["compDate", "pubDate"]:
            if hasattr(self, date_key):
                val = getattr(self, date_key)
                if not isinstance(val, list) or not all(isinstance(x, int) for x in val):
                    raise InputError(f"Optional attribute '{date_key}' must be list of integers.")

        """
        for cat in self.categories:
            if not hebrew_term(cat):
                raise InputError("You must add a hebrew translation Term for any new Category title: {}.".format(cat))
        """

        if getattr(self, "collective_title", None) and not hebrew_term(getattr(self, "collective_title", None)):
            raise InputError(
                f"You must add a hebrew translation Term for any new Collective Title: {self.collective_title}."
            )

        # complex style records- all records should now conform to this
        if self.nodes:
            # Make sure that all primary titles match
            if self.title != self.nodes.primary_title("en") or self.title != self.nodes.key:
                raise InputError(
                    "Primary titles mismatched in Index Record: {}, {}, {}".format(
                        self.title, self.nodes.primary_title("en"), self.nodes.key
                    )
                )

            # Make sure all titles are unique
            for lang in ["en", "he"]:
                all_titles = self.all_titles(lang)
                # Unreleased books are invisible to the library in public mode, so check their titles explicitly.
                hidden_titles = (
                    set()
                    if abst.show_unreleased_content()
                    else unreleased_full_titles(lang, exclude_id=getattr(self, "_id", None))
                )
                """
                # Note: Because these titles come from the keys of TitledTreeNode.titleDict(), there's no possibility for name collision.
                # todo: actually test for name collision
                if len(all_titles) != len(set(all_titles)):
                    for title in all_titles:
                        if all_titles.count(title) > 1:
                            raise InputError(u'The title {} occurs twice in this Index record'.format(title))
                """
                for title in all_titles:
                    if title in hidden_titles:
                        raise InputError(f'A text called "{title}" already exists.')
                    existing = library.get_schema_node(title, lang)
                    existing_index = existing.index if existing else Index().load({"title": title})
                    if (
                        existing_index
                        and not self.same_record(existing_index)
                        and existing_index.title != self.pkeys_orig_values.get("title")
                    ):
                        raise InputError(f'A text called "{title}" already exists.')

            self.nodes.validate()
            for key, tree in list(self.get_alt_structures().items()):
                tree.validate()

        else:  # old style commentator record are no longer supported
            raise InputError("All new Index records must have a valid schema.")

        if getattr(self, "authors", None):
            from .topic import AuthorTopic, Topic

            if not isinstance(self.authors, list):
                raise InputError(f"{self.title} authors must be a list.")
            for author_slug in self.authors:
                topic = Topic.init(author_slug)
                assert isinstance(topic, AuthorTopic), (
                    f"Author with slug {author_slug} does not match any valid AuthorTopic instance. Make sure the slug exists in the topics collection and has the subclass 'author'."
                )

        return True

    def get_toc_index_order(self):
        order = getattr(self, "order", None)
        if order:
            return order[0]
        return None

    def get_base_text_order(self):
        if getattr(self, "base_text_titles", None):
            base_orders = list(
                filter(None, [library.get_index(x).get_toc_index_order() for x in self.base_text_titles])
            )
            if len(base_orders) > 0:
                return min(base_orders) or 10000
        return 10000

    def slim_toc_contents(self):
        toc_contents_dict = {
            "title": self.get_title(),
            "heTitle": self.get_title("he"),
        }
        order = self.get_toc_index_order()
        if order:
            toc_contents_dict["order"] = order

        base_text_order = self.get_base_text_order()
        if base_text_order:
            toc_contents_dict["base_text_order"] = base_text_order

        return toc_contents_dict

    def toc_contents(self, serialization_options=None):
        """Returns to a dictionary used to represent this text in the library wide Table of Contents"""
        serialization_options = serialization_options or TocSerializationOptions(
            include_first_section=False,
            include_flags=False,
            include_base_texts=True,
            include_authors=False,
        )
        toc_contents_dict = {
            "title": self.get_title(),
            "heTitle": self.get_title("he"),
            "categories": self.categories[:],
            "enShortDesc": getattr(self, "enShortDesc", ""),
            "heShortDesc": getattr(self, "heShortDesc", ""),
            "primary_category": self.get_primary_category(),
        }

        if getattr(self, "dependence", False):
            toc_contents_dict["dependence"] = self.dependence

        if len(getattr(self, "corpora", [])) > 0:
            # first elem in corpora is the main corpus
            toc_contents_dict["corpus"] = self.corpora[0]

        if serialization_options.include_first_section:
            firstSection = Ref(self.title).first_available_section_ref()
            toc_contents_dict["firstSection"] = firstSection.normal() if firstSection else None

        if serialization_options.include_flags:
            vstate = self.versionState()
            toc_contents_dict["enComplete"] = bool(vstate.get_flag("enComplete"))
            toc_contents_dict["heComplete"] = bool(vstate.get_flag("heComplete"))

        order = self.get_toc_index_order()
        if order:
            toc_contents_dict["order"] = order

        if hasattr(self, "collective_title"):
            toc_contents_dict["commentator"] = self.collective_title  # TODO: deprecate Only used in s1 js code
            toc_contents_dict["heCommentator"] = hebrew_term(
                self.collective_title
            )  # TODO: deprecate Only used in s1 js code
            toc_contents_dict["collectiveTitle"] = self.collective_title
            toc_contents_dict["heCollectiveTitle"] = hebrew_term(self.collective_title)

        if serialization_options.include_authors:
            authors = self.author_objects()
            if authors:
                toc_contents_dict["authors"] = [
                    {"en": author.get_primary_title("en"), "he": author.get_primary_title("he"), "slug": author.slug}
                    for author in authors
                ]

        if serialization_options.include_base_texts and hasattr(self, "base_text_titles"):
            toc_contents_dict["base_text_titles"] = self.base_text_titles
            toc_contents_dict["base_text_order"] = self.get_base_text_order()
            if serialization_options.include_first_section:
                toc_contents_dict["refs_to_base_texts"] = self.get_base_texts_and_first_refs()
            if "collectiveTitle" not in toc_contents_dict:
                toc_contents_dict["collectiveTitle"] = self.title
                toc_contents_dict["heCollectiveTitle"] = self.get_title("he")
        elif hasattr(self, "base_text_titles"):
            toc_contents_dict["base_text_order"] = self.get_base_text_order()

        if serialization_options.include_base_texts and hasattr(self, "base_text_mapping"):
            toc_contents_dict["base_text_mapping"] = self.base_text_mapping

        if hasattr(self, "hidden"):
            toc_contents_dict["hidden"] = self.hidden

        return toc_contents_dict

    # TODO: the next 3 functions seem to come at an unacceptable performance cost. Need to review performance or when they are called.
    def get_base_texts_and_first_refs(self):
        return {btitle: self.get_first_ref_in_base_text(btitle) for btitle in self.base_text_titles}

    def get_first_ref_in_base_text(self, base_text_title):
        from sefaria.model.link import Link

        orig_ref = Ref(self.title)
        base_text_ref = Ref(base_text_title)
        if Link._on_postgres():
            # the `is_first_comment` flags are not migrated: computed for the commentaries the flagging script covered
            # (several base texts), text_model/repository/links.py
            from text_model.repository.links import first_comment_section_ref

            section = None
            if len(getattr(self, "base_text_titles", [])) > 1:
                section = first_comment_section_ref(self.title, base_text_title)
            if section:
                return section
            firstSection = orig_ref.first_available_section_ref()
            return firstSection.section_ref().normal() if firstSection else None
        first_link = Link().load(
            {"$and": [orig_ref.ref_regex_query(), base_text_ref.ref_regex_query()], "is_first_comment": True}
        )
        if first_link:
            if orig_ref.contains(Ref(first_link.refs[0])):
                return Ref(first_link.refs[0]).section_ref().normal()
            return Ref(first_link.refs[1]).section_ref().normal()
        firstSection = orig_ref.first_available_section_ref()
        return firstSection.section_ref().normal() if firstSection else None

    def find_string(self, regex_str, cleaner=lambda x: x, strict=True, lang="he", vtitle=None):
        """
        See TextChunk.find_string
        :param regex_str:
        :param cleaner:
        :param strict:
        :param lang:
        :param vtitle:
        :return:
        """
        return self.nodes.find_string(regex_str, cleaner=cleaner, strict=strict, lang=lang, vtitle=vtitle)

    def text_index_map(self, tokenizer=lambda x: re.split(r"\s+", x), strict=True, lang="he", vtitle=None):
        """
        See TextChunk.text_index_map
        :param tokenizer:
        :param strict:
        :param lang:
        :return:
        """
        return self.nodes.text_index_map(tokenizer=tokenizer, strict=strict, lang=lang, vtitle=vtitle)

    def get_primary_category(self):
        if self.is_dependant_text():
            return self.dependence.capitalize()
        return self.categories[0]

    def get_primary_corpus(self):
        """
        Primary corpus used for setting version preference by
        """
        corpora = getattr(self, "corpora", [])
        if len(corpora) > 0:
            return corpora[0]

    def referenceable_children(self):
        """
        parallel to TreeNodes's `children`. Allows full traversal of an index's nodes

        @return:
        """
        default_struct_children = self.nodes.children
        if len(default_struct_children) == 0:
            # simple text. Use root as only child.
            default_struct_children = [self.nodes]
        return default_struct_children + self.get_alt_struct_roots()

    def get_referenceable_alone_nodes(self):
        """
        Return list of nodes on Index where each node has at least one match template with scope "alone"
        @return: List of TitledTreeNodes
        """
        alone_nodes = []
        for child in self.referenceable_children():
            if child.has_scope_alone_match_template():
                alone_nodes += [child]
            alone_nodes += child.get_referenceable_alone_nodes()
        return alone_nodes


class IndexSet(abst.AbstractMongoSet):
    """
    A set of :class:`Index` objects.
    """

    recordClass = Index

    # Index changes behavior of load_from_dict, so this circumvents that changed behavior to call load_from_dict on the abstract superclass
    def update(self, attrs):
        for rec in self:
            rec.update_from_dict(attrs).save()


"""
                    -------------------
                     Versions & Chunks
                    -------------------
"""


class AbstractSchemaContent:
    content_attr = "content"

    def get_content(self):
        return getattr(self, self.content_attr, None)

    def content_node(self, snode):
        """
        :param snode:
        :type snode SchemaContentNode:
        :return:
        """
        return self.sub_content(snode.version_address())

    def sub_content_with_ref(self, ref=None, value=None):
        assert isinstance(ref, Ref)
        assert not ref.is_range()
        return self.sub_content(ref.index_node.version_address(), [i - 1 for i in ref.sections], value)

    def sub_content(self, key_list=None, indx_list=None, value=None):
        """
        Gets or sets values deep within the content of this version.
        This returns the result by reference, NOT by value.
        http://stackoverflow.com/questions/27339165/slice-nested-list-at-variable-depth
        :param key_list: The node keys to traverse to get to the content node
        :param indx_list: The indexes of the subsection to get/set
        :param value: The value to set.  If present, the method acts as a setter.  If None, it acts as a getter.
        """
        # TODO check that the shape of value matches the shape of the piece being set

        if not key_list:
            key_list = []
        if not indx_list:
            indx_list = []
        node = reduce(lambda d, k: d[k], key_list, self.get_content())
        if indx_list:  # accessing/setting index with jagged array node
            if value is not None:
                # NOTE: JaggedArrays modify their store in place, so this change will affect `self`
                JaggedArray(node).set_element(indx_list, value, "")
            return reduce(lambda a, i: a[i], indx_list, node)
        # accessing/setting index in schema nodes
        if value is not None:
            if isinstance(
                value, list
            ):  # we assume if value is a list, you want to modify the entire contents of the jagged array node
                node[:] = value
            else:  # this change is to a schema node that's not a leaf. need to explicitly set contents on the parent so this change affects `self`
                if len(key_list) == 0:
                    setattr(self, self.content_attr, value)
                elif len(key_list) == 1:
                    self.get_content()[key_list[0]] = value
                else:
                    node_parent = reduce(lambda d, k: d[k], key_list[:-1], self.get_content())
                    node_parent[key_list[-1]] = value
        return node


class AbstractTextRecord:
    """ """

    text_attr = "chapter"
    ALLOWED_TAGS = constants.ALLOWED_TAGS_IN_ABSTRACT_TEXT_RECORD
    ALLOWED_ATTRS = constants.ALLOWED_ATTRS_IN_ABSTRACT_TEXT_RECORD

    def word_count(self):
        """Returns the number of words in this text"""
        try:
            wc = self.ja(remove_html=True).word_count()
        except AttributeError:
            wc = 0
        return wc

    def char_count(self):
        """Returns the number of characters in this text"""
        return self.ja(remove_html=True).char_count()

    def verse_count(self):
        """Returns the number of verses in this text"""
        return self.ja().verse_count()

    def is_empty(self):
        return self.ja().is_empty()

    def ja(
        self, remove_html=False
    ):  # don't cache locally unless change is handled.  Pontential to cache on JA class level
        base_text = getattr(self, self.text_attr, None)
        if base_text and remove_html:
            base_text = AbstractTextRecord.remove_html(base_text)
        return JaggedTextArray(base_text)

    def get_top_level_jas(self) -> tuple:
        """
        Returns tuple with two items
            1) ja_list: list of highest level JaggedArrays
            2) parent_key_list: list of tuples (parent, ja_key) where parent is the SchemaNode parent of the corresponding ja in ja_list and ja_key is the key of that ja in parent
        parent_key_list is helpful if you need to update each jagged array
        """
        return self._get_top_level_jas_helper(getattr(self, self.text_attr, None))

    def get_node_by_key_list(self, key_list: list) -> tuple:
        """
        Given return node at self.text_attr[addr1][addr2]...[addr_n] where addr_i in address_list
        There doesn't seem to be a nice way to do this in Python
        Returns tuple of three items
            1) node at key_list
            2) parent node
            3) key of node in parent node
        Returns (None, None, None) if address_list has a non-existing key
        """
        curr_node = getattr(self, self.text_attr, None)
        parent, node_key = None, None
        for key in key_list:
            parent = curr_node
            node_key = key
            curr_node = curr_node.get(key)
            if curr_node is None:
                return None, None, None
        return curr_node, parent, node_key

    def _get_top_level_jas_helper(self, item: Union[dict, list], parent=None, item_key=None) -> tuple:
        """
        Helper function for get_top_level_jas to help with recursion
        """
        jas = []
        parent_key_list = []
        if isinstance(item, dict):
            for key, child in item.items():
                temp_jas, temp_parent_key_list = self._get_top_level_jas_helper(child, item, key)
                jas += temp_jas
                parent_key_list += temp_parent_key_list
        elif isinstance(item, list):
            jas += [item]
            parent_key_list = [(parent, item_key)]
        return jas, parent_key_list

    def _trim_ending_whitespace(self):
        """
        Trims blank segments from end of every section
        :return:
        """
        jas, parent_key_list = self.get_top_level_jas()
        for ja, (parent_node, ja_key) in zip(jas, parent_key_list):
            new_ja = JaggedTextArray(ja).trim_ending_whitespace().array()
            if parent_node is None:
                setattr(self, self.text_attr, new_ja)
            else:
                parent_node[ja_key] = new_ja

    def as_string(self):
        content = getattr(self, self.text_attr, None)
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return self.ja().flatten_to_string()
        return ""

    def as_sized_string(self, min_char=240, max_char=360):
        """
        Return a starting substring of this text.
        If the entire text is less than min_char, return the entire text.
        If a segment boundary occurs between min_char and max_char, split there.
        Otherwise, attempt to break on a period, semicolon, or comma between min_char and max_char.
        Otherwise, break on a space between min_char and max_char.
        :param min_char:
        :param max_char:
        :return:
        """

        def balance(doc):
            return str(BeautifulSoup(doc, "html.parser"))

        as_array = self.ja().flatten_to_array()

        previous_state = None
        accumulator = ""

        for segment in as_array:
            segment = self.strip_itags(segment)
            joiner = " " if previous_state is not None else ""
            previous_state = accumulator
            accumulator += joiner + segment

            cur_len = len(accumulator)
            prev_len = len(previous_state)
            # If a segment boundary occurs between min_char and max_char, return.
            # Get the longest instance where that's true.
            if cur_len > max_char >= prev_len >= min_char:
                if previous_state[-1] == ".":
                    return previous_state[:-1] + "…"
                return previous_state + "…"

            # We're too big, and the previous chunk was too small.  Break on a signal character.
            if cur_len > max_char and min_char > prev_len:
                # get target lengths
                at_least = min_char - prev_len
                at_most = max_char - prev_len
                return balance(previous_state + joiner + truncate_string(segment, at_least, at_most))

        # We've reached the end, it's not longer than max_char, and it's what we've got.
        return accumulator

    @classmethod
    def sanitize_text(cls, t):
        if isinstance(t, list):
            for i, v in enumerate(t):
                t[i] = AbstractTextRecord.sanitize_text(v)
        elif isinstance(t, str):
            t = bleach.clean(t, tags=cls.ALLOWED_TAGS, attributes=cls.ALLOWED_ATTRS)
        else:
            return False
        return t

    @staticmethod
    def remove_html(t):

        def conditional_replace(match):
            tag = match.group()
            if tag in ["<br/>", "<br>"]:
                return " "
            return ""

        if isinstance(t, list):
            for i, v in enumerate(t):
                if isinstance(v, str):
                    t[i] = re.sub("<[^>]+>", conditional_replace, v)
                else:
                    t[i] = AbstractTextRecord.remove_html(v)
        elif isinstance(t, str):
            t = re.sub("<[^>]+>", conditional_replace, t)
        else:
            return False
        return t

    @staticmethod
    def remove_html_and_make_presentable(t):
        if isinstance(t, list):
            for i, v in enumerate(t):
                if isinstance(v, str):
                    t[i] = re.sub(r"<[^>]+>", " ", v)
                    t[i] = re.sub(r"[ ]{2,}", " ", t[i])
                    t[i] = re.sub(r"(\S) ([.?!,])", r"\1\2", t[i])  # Remove spaces preceding punctuation
                    t[i] = t[i].strip()
                else:
                    t[i] = AbstractTextRecord.remove_html_and_make_presentable(v)
        elif isinstance(t, str):
            t = re.sub(r"<[^>]+>", " ", t)
            t = re.sub(r"[ ]{2,}", " ", t)
            t = re.sub(r"(\S) ([.?!,])", r"\1\2", t)  # Remove spaces preceding punctuation
            t = t.strip()
        else:
            return False
        return t

    @staticmethod
    def find_all_footnotes(s: str) -> list[str]:
        fn_normalizer = NormalizerFactory.get("footnote")
        text_to_remove = fn_normalizer.find_text_to_remove(s)
        footnotes = []
        for (start, end), repl in text_to_remove:
            footnotes.append(s[start:end])
        return footnotes

    @staticmethod
    def strip_imgs(s, sections=None):
        soup = BeautifulSoup(f"<root>{s}</root>", "lxml")
        imgs = soup.find_all("img")
        for img in imgs:
            img.decompose()
        return soup.root.encode_contents().decode()  # remove divs added

    @staticmethod
    def strip_itags(s, sections=None):
        s = NormalizerFactory.get("footnote").normalize(s)
        s = NormalizerFactory.get("other-itag").normalize(s)
        s = NormalizerFactory.get("fn-marker").normalize(s)
        return s

    def _get_text_after_modifications(self, text_modification_funcs, start_sections=None):
        """
        :param text_modification_funcs: list(func). functions to apply in order on each segment in text chunk
        :return ja: Return jagged array after applying text_modification_funcs iteratively on each segment
        """
        if len(text_modification_funcs) == 0:
            return getattr(self, self.text_attr)

        def modifier(string, sections):
            for func in text_modification_funcs:
                string = func(string, sections)
            return string

        start_sections = None if start_sections is None else [s - 1 for s in start_sections]  # zero-indexed for ja
        return self.ja().modify_by_function(modifier, start_sections)

    # Currently assumes that text is JA
    def _sanitize(self):
        setattr(self, self.text_attr, self.sanitize_text(getattr(self, self.text_attr, None)))

    def has_manually_wrapped_refs(self):
        return True


class Version(AbstractTextRecord, abst.AbstractMongoRecord, AbstractSchemaContent):
    """
    A version of a text.
    NOTE: AbstractTextRecord is inherited before AbstractMongoRecord in order to overwrite ALLOWED_TAGS
    Relates to a complete single record from the texts collection.

    A new version is created with a dict of correlating information inside. Two example fields are below:
    new_version = Version({"versionTitle": "ABCD",
                            "versionSource": "EFGHI"
                            ......})

    An existing version is queried for with a slightly different syntax:
    existing_version = Version().load({Mongo-query-for-that-specific-version})

    For basic operations such as loading, saving, and updating existing versions, see abst.AbstractMongoRecord
    in abstract.py - the parent class for the Version class.
    """

    history_noun = "text"
    collection = "texts"
    storage_domain = "version"

    has_release_flag = True

    def _unreleased_parent(self):
        title = getattr(self, "title", None)
        if title and unreleased_index_titles([title]):
            return f"its book {title}"
        return None

    content_attr = "chapter"
    track_pkeys = True
    pkeys = ["title", "direction", "versionTitle"]

    required_attrs = [
        "language",
        "title",  # FK to Index.title
        "versionSource",
        "versionTitle",
        "chapter",  # required.  change to "content"?
        "actualLanguage",  # ISO language code
        "languageFamilyName",  # full name of the language, but without specificity (for Judeo Arabic actualLanguage=jrb, languageFamilyName=arabic
        "isSource",  # bool, True if this version is not a translation
        "isPrimary",  # bool, True if we see it as a primary version (usually equals to isSource, but Hebrew Kuzarif or example is primary but not source)
        "direction",  # 'rtl' or 'ltr'
    ]

    """
    Regarding the strange naming of the parameters versionTitleInHebrew and versionNotesInHebrew: These names were
    chosen to avoid naming conflicts and ambiguity on the TextAPI. See TextFamily for more details.
    """
    optional_attrs = [
        "status",
        "priority",
        "license",
        "versionNotes",
        "formatAsPoetry",
        "digitizedBySefaria",
        "method",
        "heversionSource",  # bad data?
        "versionUrl",  # bad data?
        "versionTitleInHebrew",  # stores the Hebrew translation of the versionTitle
        "versionNotesInHebrew",  # stores VersionNotes in Hebrew
        "shortVersionTitle",
        "shortVersionTitleInHebrew",
        "extendedNotes",
        "extendedNotesHebrew",
        "purchaseInformationImage",
        "purchaseInformationURL",
        "hasManuallyWrappedRefs",  # true for texts where refs were manually wrapped in a-tags. no need to run linker at run-time.
        "unreleased",  # (bool) unreleased version, hidden where SHOW_UNRELEASED_CONTENT is False. Set automatically for versions of unreleased books.
    ]

    def __str__(self):
        return f"Version: {self.title} <{self.versionTitle}>"

    @classmethod
    def metadata_projection(cls):
        """A Mongo projection of every attribute of a Version except its content."""
        projection = dict.fromkeys(cls.required_attrs + cls.optional_attrs, 1)
        del projection[cls.content_attr]
        return projection

    def __repr__(self):  # Wanted to use orig_tref, but repr can not include Unicode
        return f"{self.__class__.__name__}().load({{'title': '{self.title}', 'versionTitle': '{self.versionTitle}'}})"

    def load_from_dict(self, d, is_init=False):
        # A document from the Postgres face (text_model.repository.versions.PgDoc) carries no `chapter`: it is built
        # from the relational tables when it is first read (see __getattr__). Mongo documents have no such attribute.
        lazy = getattr(d, "lazy_chapter", None)
        if lazy is not None and "chapter" not in d:
            self.__dict__["_lazy_chapter"] = lazy
        first = getattr(d, "first_position", None)
        if first is not None:
            self.__dict__["_first_position"] = first
        if getattr(d, "edition_id", None) is not None:
            self.__dict__["_pg_edition_id"], self.__dict__["_pg_work_id"] = d.edition_id, d.work_id
            if "versionSource" not in d:
                # required: MongoDB always holds it (None when a version was created without a source); Postgres
                # stores no blank value, so a missing one is None again (and the version can be saved back)
                self.__dict__["versionSource"] = None
            # what the write path compares a save with: the version's identity as loaded (an identity change moves
            # it to another edition, text_model/repository/write_versions.py)
            self.__dict__["_pg_identity"] = {f: d.get(f) for f in ("versionTitle", "actualLanguage", "direction",
                                                                    "languageFamilyName")}  # fmt: skip
        return super().load_from_dict(d, is_init)

    def __getattr__(self, name):
        # Reached only when normal lookup fails, so it costs nothing for attributes that are set.
        if name == "chapter":
            lazy = self.__dict__.pop("_lazy_chapter", None)
            if lazy is not None:
                value = lazy()
                self.__dict__["chapter"] = value
                # the content as read, so a save writes only the cells that changed (write_text.write_content)
                self.__dict__["_pg_chapter_read"] = copy.deepcopy(value)
                return value
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")

    # Postgres (domains `version` and `text`): EDITION / EDITION_WORK by the loader's identity and value rules, and the
    # content as a diff of cells (text_model/repository/write_versions.py, write_text.py; Decided 58).
    postgres_writes = True

    def _saveable_attrs(self):
        if self._on_postgres() and "chapter" not in self.__dict__:
            # the content is built from Postgres only when read: a metadata save does not read it
            keys = [k for k in self._saveable_attr_keys() if k != "chapter"]
            return {k: getattr(self, k) for k in keys if hasattr(self, k)}
        return super()._saveable_attrs()

    def contents(self, **kwargs):
        if self._on_postgres() and "_lazy_chapter" in self.__dict__:
            self.chapter  # noqa: B018 -- the portable form holds the content, as on MongoDB: read it before building
        return super().contents(**kwargs)

    def _write_postgres(self, is_new_obj):
        from bson import ObjectId

        from text_model.repository import write_library, write_text, write_versions
        from text_model.repository.write_unit import write_unit

        with write_unit(f"version:{self.title}|{self.versionTitle}") as unit:
            work_id = write_library.work_id_for(unit, self.title)
            unit.lock_work(work_id)
            doc = {k: v for k, v in self._saveable_attrs().items() if k not in ("chapter", self.id_field)}
            edition_id, public_id = write_versions.save_version(
                unit,
                work_id,
                self.title,
                doc,
                public_id=None if is_new_obj else str(self._id),
                original=self.__dict__.get("_pg_identity"),
            )
            scope = self.__dict__.pop("_pg_content_scope", None)
            vkey = f"{self.title}|{self.versionTitle}|{self.language}"
            if scope is not None or "chapter" in self.__dict__:
                wt = write_text.WorkText(unit, self.title, work_id)
                if scope is not None:
                    write_text.write_content(unit, wt, edition_id, scope["new"], vkey, old_chapter=scope["old"],
                                             node_ids=[scope["node_id"]], prefix=scope["prefix"])  # fmt: skip
                else:
                    write_text.write_content(unit, wt, edition_id, self.chapter, vkey,
                                             old_chapter=self.__dict__.get("_pg_chapter_read"))  # fmt: skip
        if "chapter" in self.__dict__:
            self.__dict__["_pg_chapter_read"] = copy.deepcopy(self.chapter)
        self._id = ObjectId(public_id)
        self.__dict__["_pg_identity"] = {
            f: getattr(self, f, None) for f in ("versionTitle", "actualLanguage", "direction", "languageFamilyName")
        }

    def _delete_postgres(self):
        from text_model.repository import write_library, write_versions
        from text_model.repository.write_unit import write_unit

        with write_unit(f"version-delete:{self.title}|{self.versionTitle}") as unit:
            work_id = write_library.work_id_for(unit, self.title)
            unit.lock_work(work_id)
            write_versions.delete_version(unit, work_id, self.title, str(self._id))

    def _validate(self):
        assert super()._validate()
        """
        Old style database text record have a field called 'chapter'
        Version records in the wild have a field called 'text', and not always a field called 'chapter'
        """
        if getattr(self, "language", None) not in ["en", "he"]:
            raise InputError("Version language must be either 'en' or 'he'")
        index = self.get_index()
        if index is None:
            raise InputError("Versions cannot be created for non existing Index records")
        assert self._check_node_offsets(self.chapter, index.nodes), (
            "there are more sections than index_offsets_by_depth"
        )
        if getattr(self, "direction", None) not in ["rtl", "ltr"]:
            raise InputError("Version direction must be either 'rtl' or 'ltr'")
        assert isinstance(getattr(self, "isSource", False), bool), "'isSource' must be bool"
        assert isinstance(getattr(self, "isPrimary", False), bool), "'isPrimary' must be bool"
        is_any_other_primary = any(v.isPrimary for v in index.versionSet() if v._id != getattr(self, "_id", None))
        if not self.isPrimary and not is_any_other_primary:  # if all are False, return true
            raise InputError("There must be at least one version that is primary.")
        return True

    def _check_arrays_lengths(self, array1, array2):
        if len(array1) < len(array2):
            return False
        if isinstance(array1[0], list):
            for subarray1, subarray2 in zip(array1, array2):
                if not self._check_arrays_lengths(subarray1, subarray2):
                    return False
        return True

    def _check_node_offsets(self, content, node):
        if isinstance(content, list) and hasattr(node, "index_offsets_by_depth"):
            for depth, nums in node.index_offsets_by_depth.items():
                if int(depth) > 1 and not self._check_arrays_lengths(nums, content):
                    return False
                if depth == "1":
                    if not isinstance(nums, int):
                        return False
            return True
        if isinstance(content, dict):
            for k, v in content.items():
                if not self._check_node_offsets(v, node.get_child_by_key(k)):
                    return False
        return True

    def _normalize(self):
        # add actualLanguage -- TODO: migration to get rid of bracket notation completely
        actualLanguage = getattr(self, "actualLanguage", None)
        versionTitle = getattr(self, "versionTitle", None)
        if not actualLanguage and versionTitle:
            languageCode = re.search(r"\[([a-z]{2,3})\]$", versionTitle)
            if languageCode and languageCode.group(1):
                actualLanguage = languageCode.group(1)
        self.actualLanguage = actualLanguage or self.language

        # Keep versionTitle unique within the legacy en/he `language` bucket for any new non-en/he
        # version -- some legacy systems (db.history, some client version-grouping code) still
        # key on that pair. Only on creation (self.is_new()): _normalize() runs on every save, not
        # just creation, and versionTitle is part of the primary key, so suffixing it on an
        # unrelated resave of an existing, already-unsuffixed version would be a silent rename,
        # firing the full pkey-change cascade (reindex, history rewrite) for a metadata-only edit.
        # No-op if the bracket's already there (e.g. just parsed above), or if versionTitle isn't
        # set yet (missing-required-field errors belong to _validate(), next).
        if (
            self.is_new()
            and self.actualLanguage not in ("en", "he")
            and versionTitle
            and not re.search(rf"\[{re.escape(self.actualLanguage)}\]$", versionTitle)
        ):
            self.versionTitle = f"{versionTitle} [{self.actualLanguage}]"

        if not hasattr(self, "languageFamilyName"):
            self.languageFamilyName = (
                constants.LANGUAGE_CODES.get(self.actualLanguage) or constants.LANGUAGE_CODES[self.language]
            )
        self.isSource = getattr(self, "isSource", self.actualLanguage == "he")
        if not hasattr(self, "isPrimary"):
            self.isPrimary = self.isSource or not VersionSet({"title": self.title})  # first version is primary
        if not hasattr(self, "direction"):
            self.direction = "rtl" if self.language == "he" else "ltr"

        if getattr(self, "priority", None):
            try:
                self.priority = float(self.priority)
            except ValueError:
                self.priority = None
        self._trim_ending_whitespace()

    def _sanitize(self):
        # sanitization happens on TextChunk saving
        pass

    def get_index(self):
        if self._on_postgres():
            # the library's index map, built from Postgres at boot: an Index().load would rebuild the whole index
            # document from the relational tables on every call (19 statements)
            try:
                return library.get_index(self.title)
            except BookNameError:
                return None
        return Index().load({"title": self.title})

    def first_section_ref(self):
        """
        Returns a :class:`Ref` to the first non-empty location in this version.
        """
        if self._on_postgres() and "chapter" not in self.__dict__ and getattr(self, "_id", None):
            from text_model.repository.versions import first_text_position

            first = self.__dict__.get("_first_position")
            found = first() if first is not None else first_text_position(str(self._id))
            if found is not None:  # None: not decidable from placements alone (virtual leaves): read the text
                return self._first_section_ref_from(*found)
        index = self.get_index()
        leafnodes = index.nodes.get_leaf_nodes()
        for leaf in leafnodes:
            try:
                ja = JaggedTextArray(self.content_node(leaf))

            except AttributeError:
                assert leaf.is_virtual
                return leaf.first_child().ref()

            indx_array = ja.next_index()
            if indx_array:
                oref = Ref(
                    _obj={
                        "index": index,
                        "book": leaf.full_title("en"),
                        "primary_category": index.get_primary_category(),
                        "index_node": leaf,
                        "sections": [i + 1 for i in indx_array],
                        "toSections": [i + 1 for i in indx_array],
                    }
                )
                if index.is_complex() or index.nodes.depth != 1:
                    # For depth 1 texts, consider the first segment as the first section
                    oref = oref.section_ref()
                return oref
        return None

    def _first_section_ref_from(self, key_path, sections):
        """first_section_ref from the first placed position of this version (Postgres): the leaf at `key_path` (schema
        keys) and its 1-based array `sections`; `key_path` None means the version has no text."""
        if key_path is None:
            return None
        index = library.get_index(self.title)
        leaf = index.nodes
        for key in key_path:
            leaf = next(c for c in leaf.children if c.key == key)
        oref = Ref(
            _obj={
                "index": index,
                "book": leaf.full_title("en"),
                "primary_category": index.get_primary_category(),
                "index_node": leaf,
                "sections": list(sections),
                "toSections": list(sections),
            }
        )
        if index.is_complex() or index.nodes.depth != 1:
            oref = oref.section_ref()
        return oref

    def ja(self, remove_html=False):
        # the quickest way to check if this is a complex text
        if isinstance(getattr(self, self.text_attr, None), dict):
            nodes = self.get_index().nodes.get_leaf_nodes()
            if remove_html:
                return JaggedTextArray(
                    [AbstractTextRecord.remove_html(self.content_node(node)) for node in nodes if not node.is_virtual]
                )
            return JaggedTextArray([self.content_node(node) for node in nodes])
        return super().ja(remove_html=remove_html)

    def is_copyrighted(self):
        return "Copyright" in getattr(self, "license", "")

    def walk_thru_contents(self, action, heTref=None, schema=None, terms_dict=None):
        """
        Walk through the contents of a version and run `action` for each segment. Only required parameter to call is `action`
        :param func action: (segment_str, tref, he_tref, version) => None

        action() is a callback function that can have any behavior you would like. It should return None.
        A common use case is to define action() to append segments to a nonlocal array, to get an entire text of a
        Version in a list. The 'magic' of walk_thru_contents is that this function will iterate through the segments
        of the given Version, and apply the action() callback to each segment.

        Here's an example:

        .. highlight:: python
        .. code-block:: python

            all_text = []

            def action(segment_str, tref, he_tref, version):
                global all_text
                all_text.append(segment_str)

            talmud_berakhot = Version().load(
                {"title": 'Berakhot', "versionTitle": 'William Davidson Edition - English'})
            if talmud_berakhot:
                talmud_berakhot.walk_thru_contents(action)

        ...

        The result will be all_text populated with all segments from Masekhet Berakhot.

        """
        args = self.__initialize_walk_thru_contents_params(schema, heTref)
        return self.__walk_thru_contents_recursive(action, *args, terms_dict=terms_dict)

    def __initialize_walk_thru_contents_params(self, schema, heTref):
        item = self.chapter
        tref = self.title
        index = None
        if schema is None:
            index = self.get_index()
            schema = index.schema
        if heTref is None:
            heTref = (
                index.get_title("he") if index else ""
            )  # NOTE: heTref initialization is dependent on schema initialization
        addressTypes = None
        index_offsets_by_depth = None
        section_indexes = []

        return item, tref, schema, heTref, addressTypes, index_offsets_by_depth, section_indexes

    def __walk_thru_contents_recursive(self, action, *recursive_args, terms_dict=None):
        item = recursive_args[0]

        if isinstance(item, dict):
            self.__walk_thru_node_tree(action, *recursive_args, terms_dict=terms_dict)
        elif isinstance(item, list):
            self.__walk_thru_jagged_array(action, *recursive_args)
        elif isinstance(item, str):
            self.__apply_action_to_segment(action, *recursive_args)

    def __walk_thru_node_tree(self, action, item, tref, schema, heTref, *walk_thru_contents_args, terms_dict=None):
        def get_primary_title(lang, titles):
            return [t for t in titles if t.get("primary") and t.get("lang", "") == lang][0]["text"]

        for node in schema["nodes"]:
            try:
                is_virtual_node = VirtualNode in globals()[node.get("nodeType", "")].__bases__
            except KeyError:
                is_virtual_node = False
            if node.get("default", False) or is_virtual_node:
                node_title_en = node_title_he = ""
            elif node.get("sharedTitle", False):
                titles = (
                    terms_dict[node["sharedTitle"]]["titles"]
                    if terms_dict is not None
                    else Term().load({"name": node["sharedTitle"]}).titles
                )
                node_title_en = ", " + get_primary_title("en", titles)
                node_title_he = ", " + get_primary_title("he", titles)
            else:
                node_title_en = ", " + get_primary_title("en", node["titles"])
                node_title_he = ", " + get_primary_title("he", node["titles"])

            if is_virtual_node:
                curr_ref = Ref(tref)
                vnode = next(
                    x
                    for x in curr_ref.index_node.children
                    if hasattr(x, "nodeType")
                    and x.nodeType == node.get("nodeType", "")
                    and x.firstWord == node["firstWord"]
                )
                for vchild in vnode.all_children():
                    vstring = " ".join(vchild.get_text())
                    vref = vchild.ref()
                    self.__walk_thru_contents_recursive(
                        action, vstring, vref.normal(), node, vref.he_normal(), *walk_thru_contents_args
                    )
            else:
                self.__walk_thru_contents_recursive(
                    action,
                    item[node["key"]],
                    tref + node_title_en,
                    node,
                    heTref + node_title_he,
                    *walk_thru_contents_args,
                )

    def __walk_thru_jagged_array(
        self, action, item, tref, schema, heTref, addressTypes, index_offsets_by_depth, section_indexes
    ):
        if schema is not None:
            if addressTypes is None:
                addressTypes = schema.get("addressTypes", None)
            if index_offsets_by_depth is None:
                index_offsets_by_depth = schema.get("index_offsets_by_depth", None)

        for section_index, ja in enumerate(item):
            try:
                offset = JaggedArrayNode.get_index_offset(section_indexes, index_offsets_by_depth)
                next_section_indexes = section_indexes + [section_index + offset]
                self.__walk_thru_contents_recursive(
                    action, ja, tref, {}, heTref, addressTypes, index_offsets_by_depth, next_section_indexes
                )
            except IndexError as e:
                print(str(e))
                print(f"index error for addressTypes {addressTypes} ref {tref} - vtitle {self.versionTitle}")

    def __apply_action_to_segment(
        self, action, segment_str, tref, schema, heTref, addressTypes, index_offsets_by_depth, section_indexes
    ):
        segment_tref = self.__add_sections_to_tref(tref, "en", addressTypes, section_indexes)
        segment_heTref = self.__add_sections_to_tref(heTref, "he", addressTypes, section_indexes)
        action(segment_str, segment_tref, segment_heTref, self)

    @staticmethod
    def __add_sections_to_tref(tref, lang, addressTypes, section_indexes):
        for depth, section_index in enumerate(section_indexes):
            section_str = AddressType.to_str_by_address_type(addressTypes[depth], lang, section_index + 1)
            tref += f"{' ' if depth == 0 else ':'}{section_str}"
        return tref


class VersionSet(abst.AbstractMongoSet):
    """
    A collection of :class:`Version` objects

    You can call a VersionSet by running something like the following:
    my_version_set = VersionSet(mongo-query-here)

    Even if it yields only a single result, the results will always be a list of the matching versions
    that came up for the given query.
    """

    recordClass = Version

    def __init__(self, query=None, page=0, limit=0, sort=(("priority", -1), ("_id", 1)), proj=None, raw_records=None):
        super().__init__(query if query is not None else {}, page, limit, sort, proj, raw_records=raw_records)

    def word_count(self):
        return sum([v.word_count() for v in self])

    def char_count(self):
        return sum([v.char_count() for v in self])

    def verse_count(self):
        return sum([v.verse_count() for v in self])

    def merge(self, node=None, prioritized_vtitle=None):
        """
        Returns merged result, but does not change underlying data
        :param prioritized_vtitle: optional vtitle which should have top priority, even if it generally has lower priority
        """
        for v in self:
            if not getattr(v, "versionTitle", None):
                logger.error(f"No version title for Version: {vars(v)}")
        if node is None:
            return merge_texts(
                [getattr(v, "chapter", []) for v in self], [getattr(v, "versionTitle", None) for v in self]
            )
        versions = self.array()
        if prioritized_vtitle:
            vindex = next((i for (i, v) in enumerate(versions) if v.versionTitle == prioritized_vtitle), None)
            if vindex is not None:
                # move versions[vindex] to front of list
                versions.insert(0, versions.pop(vindex))
        return merge_texts(
            [v.content_node(node) for v in versions], [getattr(v, "versionTitle", None) for v in versions]
        )


# used in VersionSet.merge(), merge_text_versions(), and export.export_merged()
# TODO: move this to JaggedTextArray class?
# Doesn't work for complex texts
def merge_texts(text, sources):
    """
    This is a recursive function that merges the text in multiple
    translations to fill any gaps and deliver as much text as
    possible.
    e.g. [["a", ""], ["", "b", "c"]] becomes ["a", "b", "c"]
    """
    if not (len(text) and len(sources)):
        return ["", []]

    depth = list_depth(text)
    if depth > 2:
        results = []
        result_sources = []
        for x in range(max(list(map(len, text)))):  # Let longest text determine how many times to iterate
            translations = list(itertools.zip_longest(*text))[x]  # transpose, and take section x

            def remove_nones(x):
                return x or []

            result, source = merge_texts(list(map(remove_nones, translations)), sources)
            results.append(result)
            result_sources.append(source)
        return [results, result_sources]

    if depth == 1:
        text = [[x] for x in text]

    merged = itertools.zip_longest(*text)  # transpose
    text = []
    text_sources = []
    for verses in merged:
        # Look for the first non empty version (which will be the oldest, or one with highest priority)
        index, value = None, ""
        for i, version in enumerate(verses):
            if version:
                index = i
                value = version
                break
        text.append(value)
        text_sources.append(sources[index] if index is not None else "")

    if depth == 1:
        # strings were earlier wrapped in lists, now unwrap
        text = text[0]
    return [text, text_sources]


class TextChunk(AbstractTextRecord):
    """
    Selects text by real language (lang/actual_lang/direction) rather than the legacy he/en pair.
    Used by the v3 texts api for getting text, and by the save flow for creating/updating versions.
    It's a flexible, low-level version-selecting primitive: it builds the best query it can from
    whatever identifying info (lang/actual_lang/vtitle/direction) it's given, rather than enforcing
    what must be specified -- that policy belongs to callers (the v3 api adapter, the save view).
    The versions param is for better performance when the version(s) were already loaded from mongo
    """

    text_attr = "text"

    # -- construction --

    def __init__(
        self, oref, lang=None, vtitle=None, direction=None, actual_lang=None, merge_versions=False, versions=None
    ):
        self.oref = self.content_ref(oref)
        self.actual_lang = actual_lang
        self.lang = lang or (constants.LANGUAGE_CODES.get(actual_lang) if actual_lang else None)
        self.vtitle = vtitle
        self.direction = direction
        self.merge_versions = merge_versions
        self._text = None
        self._original_text = None
        self.sources = None
        self._ref_depth = len(self.oref.sections)
        self.full_version = None
        self.versionSource = None
        self._saveable = self._compute_saveable()
        self._condition_query = self._build_condition_query()
        self._set_versions(versions)

    @staticmethod
    def content_ref(oref):
        """The ref whose node holds the text: `oref` itself, or its default child. A SchemaNode can't hold text."""
        if isinstance(oref.index_node, JaggedArrayNode) or isinstance(oref.index_node, DictionaryEntryNode):
            return oref
        if oref.has_default_child():
            return oref.default_child_ref()
        raise ComplexBookLevelRefError(book_ref=oref.normal())

    def _compute_saveable(self):
        """
        Saving requires an explicit vtitle plus enough to uniquely identify a version: direction
        and/or lang/actual_lang. Either one alone, together with vtitle, is normally enough to
        find at most one existing version -- and if it somehow isn't (the accepted, currently
        zero-occurrence gap where a language family spans two directions), version() raises
        rather than saving into the wrong one, so this doesn't risk a silent wrong-save. Whichever
        of direction/lang isn't supplied gets backfilled from the found version in save(). A *new*
        version additionally requires actual_lang (asserted separately, in save()), since there's
        nothing to read it from yet.
        """
        return (
            not self.merge_versions
            and self.vtitle is not None
            and (self.direction is not None or self.lang is not None)
            and not self.oref.is_range()
        )

    def _build_condition_query(self):
        condition_query = {"title": self.oref.index.title}
        if self.lang:
            condition_query["languageFamilyName"] = self.lang
        if self.direction:
            condition_query["direction"] = self.direction
        if self.actual_lang:
            condition_query["actualLanguage"] = self.actual_lang
        if not self.merge_versions and self.vtitle:
            condition_query["versionTitle"] = self.vtitle
        if not self.lang and not self.direction and not self.vtitle:
            condition_query["isPrimary"] = True
        return condition_query

    def _set_versions(self, versions):
        if versions is not None:  # an empty set is a valid answer: there are no versions
            self._validate_versions(versions)
            self._version_candidates = versions
        else:
            self._version_candidates = VersionSet(self._condition_query, proj=self.oref.part_projection())

    def _validate_versions(self, versions):
        if not self.merge_versions and len(versions) > 1:
            raise InputError("Got many versions instead of one")
        for version in versions:
            for key, expected in self._condition_query.items():
                if getattr(version, key, None) != expected:
                    raise InputError(f"Given version, {version}, does not match {key}={expected}")

    # -- reading text --

    @property
    def text(self):
        if self._text is None:
            if len(self._version_candidates) == 0:
                computed = self._empty_text()
            elif self.merge_versions and len(self._version_candidates) > 1:
                merged_text, sources = self._version_candidates.merge(
                    self.oref.index_node, prioritized_vtitle=self.vtitle
                )
                computed = self._trim_text(merged_text)
                # flat, one entry per leaf position: existing callers index into sources positionally
                trimmed_sources = self._trim_text(sources)
                self.sources = (
                    flatten_jagged_array(trimmed_sources) if isinstance(trimmed_sources, list) else [trimmed_sources]
                )
            elif self.oref.index_node.is_virtual:
                computed = self.oref.index_node.get_text()
            else:
                computed = self._trim_text(self._version_candidates[0].content_node(self.oref.index_node))
            self._text = computed
            if self._original_text is None:
                self._original_text = computed
        return self._text

    @text.setter
    def text(self, value):
        self._text = value

    def version(self):
        """
        Returns the Version record this TextChunk is pointing to.
        :return Version:
        :raises Exception: if this TextChunk is merged/multi-version
        """
        if not self._version_candidates:
            return None
        if len(self._version_candidates) == 1:
            return self._version_candidates[0]
        raise Exception("Called TextChunk.version() on a merged/multi-version TextChunk.")

    def has_manually_wrapped_refs(self):
        # Overrides AbstractTextRecord's stub (unconditional True) with a real per-version check --
        # needed by tracker.modify_text's skip_links logic, since the base stub would silently
        # disable the auto-linker for every save otherwise.
        if len(self._version_candidates) != 1:
            return False
        return getattr(self._version_candidates[0], "hasManuallyWrappedRefs", False)

    def nonempty_segment_refs(self):
        """
        :return: list of segment refs with content in this TextChunk
        """
        r = self.oref
        ref_list = []
        input_refs = r.range_list() if r.is_range() else [r]
        for temp_ref in input_refs:
            ja = TextChunk(
                temp_ref,
                lang=self.lang,
                actual_lang=self.actual_lang,
                direction=self.direction,
                vtitle=self.vtitle,
                merge_versions=self.merge_versions,
            ).ja()
            jarray = ja.mask().array()
            if temp_ref.is_segment_level():
                if jarray:
                    ref_list.append(temp_ref)
            elif temp_ref.is_section_level():
                ref_list += [temp_ref.subref(i + 1) for i, v in enumerate(jarray) if v]
            else:
                ref_list += [
                    temp_ref.subref([j + 1 for j in ne] + [i + 1])
                    for ne in ja.non_empty_sections()
                    for i, v in enumerate(ja.subarray(ne).mask().array())
                    if v
                ]
        return ref_list

    def find_string(self, regex_str, cleaner=lambda x: x, strict=True):
        """
        Regex search in this TextChunk
        :param regex_str: regex string to search for
        :param cleaner: f(str)->str. function to clean a segment before searching
        :param strict: if True, throws error if len(text_list) != len(ref_list). o/w truncates longer array to length of shorter
        :return: list[(Ref, Match, str)] - list of tuples. each tuple has a segment ref, match object for the match, and text for the segment
        """
        ref_list = self.nonempty_segment_refs()
        text_list = [x for x in self.ja().flatten_to_array() if len(x) > 0]
        if len(text_list) != len(ref_list):
            msg = f"The number of refs doesn't match the number of starting words. len(refs)={len(ref_list)} len(text)={len(text_list)} {self.oref}"
            if strict:
                raise ValueError(msg)
            print("Warning: " + msg)

        matches = []
        for r, t in zip(ref_list, text_list):
            cleaned = cleaner(t)
            for m in re.finditer(regex_str, cleaned):
                matches += [(r, m, cleaned)]

        return matches

    def text_index_map(self, tokenizer=lambda x: re.split(r"\s+", x), strict=True, ret_ja=False):
        """
        Primarily used for depth-2 texts in order to get index/ref pairs relative to the full text string
         indexes are the word index in word_list

        tokenizer: f(str)->list(str) - function to split up text
        strict: if True, throws error if len(ind_list) != len(ref_list). o/w truncates longer array to length of shorter
        :param ret_ja: True if you want to return the flattened ja
        :return: (list,list) - index_list (0 based index of start word of each segment ref as compared with the text chunk ref), ref_list
        """
        ind_list = []
        ref_list = self.nonempty_segment_refs()

        total_len = 0
        text_list = self.ja().flatten_to_array()
        for i, segment in enumerate(text_list):
            if len(segment) > 0:
                ind_list.append(total_len)
                total_len += len(tokenizer(segment))

        if len(ind_list) != len(ref_list):
            msg = f"The number of refs doesn't match the number of starting words. len(refs)={len(ref_list)} len(inds)={len(ind_list)} {self.oref}"
            if strict:
                raise ValueError(msg)
            print("Warning: " + msg)
            if len(ind_list) > len(ref_list):
                ind_list = ind_list[: len(ref_list)]
            else:
                ref_list = ref_list[: len(ind_list)]

        if ret_ja:
            return ind_list, ref_list, total_len, text_list
        return ind_list, ref_list, total_len

    def _trim_text(self, text):
        """
        part_projection trims only the upper level of the jagged array. this function trims its lower levels and get rid of 1 element arrays wrappings
        """
        # TODO can we get the specific text directly from mongo?
        text = copy.deepcopy(text)
        # x[-1]/x[0] if x else [] -- content may run out early (e.g. a merged version, or one
        # about to be created, doesn't reach this ref's position); trims to nothing there instead
        # of crashing, rather than assuming every level is as deep as the ref requests.
        for s, section in enumerate(
            self.oref.toSections[1:], 1
        ):  # start cut from end, for cutting from the start will change the indexes
            subtext = reduce(lambda x, _: x[-1] if x else [], range(s), text)
            del subtext[section:]
        for s, section in enumerate(self.oref.sections[1:], 1):
            subtext = reduce(lambda x, _: x[0] if x else [], range(s), text)
            del subtext[: section - 1]
        matching_sections = itertools.takewhile(
            lambda pair: pair[0] == pair[1], zip(self.oref.sections, self.oref.toSections)
        )
        redundant_depth = len(list(matching_sections))
        return reduce(lambda x, _: x[0] if x else [], range(redundant_depth), text)

    def _empty_value_for_position(self, pos):
        """What an empty placeholder looks like at section-index `pos` within this ref's node."""
        return "" if pos == self.oref.index_node.depth - 1 else []

    def _empty_text(self):
        """
        :return: Either empty array or empty string, depending on depth of Ref
        """
        if not self.oref.is_range() and self.oref.is_segment_level():
            return ""
        return []

    # -- saving --

    def save(self, force_save=False):
        """
        For editing in place (i.e. self.text[3] = "Some text"), it is necessary to set force_save to True. This is
        because by editing in place, both the self.text and the self._original_text fields will get changed,
        causing the save to abort.
        :param force_save: If set to True, will force a save even if no change was detected in the text.
        :return:
        """
        assert self._saveable, (
            f"Tried to save a TextChunk that isn't saveable -- saving requires an explicit vtitle "
            f"and lang/actual_lang, and a non-range ref: {self.oref.normal()}"
        )
        if not force_save:
            if self.text == self._original_text:
                logger.warning(f"Aborted save of {self.oref.normal()}. No change in text.")
                return False

        self._validate()
        self._sanitize()
        self._trim_ending_whitespace()

        if Version._on_postgres():
            return self._save_postgres()

        if not self.version():
            assert self.actual_lang and self.direction, (
                f"actual_lang and direction are required to create a new version: {self.oref.normal()}"
            )
            # pkeys = (title, direction, versionTitle), but that's not DB-enforced -- guard
            # against silently creating a version colliding on that key in another actualLanguage.
            colliding = Version().load(
                {"title": self.oref.index.title, "direction": self.direction, "versionTitle": self.vtitle}
            )
            if colliding:
                raise InputError(
                    f"Cannot create version: {self.oref.index.title} {self.direction} {self.vtitle} "
                    f"already exists with actualLanguage={colliding.actualLanguage}, not {self.actual_lang}"
                )
            self.full_version = Version(
                {
                    "chapter": self.oref.index.nodes.create_skeleton(),
                    "versionTitle": self.vtitle,
                    "versionSource": self.versionSource,
                    "language": constants.get_legacy_lang_from_direction(self.direction),
                    "actualLanguage": self.actual_lang,
                    "title": self.oref.index.title,
                }
            )
        else:
            self.full_version = Version().load(self._condition_query)
            assert self.full_version, f"Failed to load Version record for {self.oref.normal()}, {self.vtitle}"
            # backfill whichever of direction/lang the caller didn't supply -- the query already
            # guarantees a match on anything that was supplied, so this can't overwrite a mismatch
            self.direction = self.full_version.direction
            self.actual_lang = self.full_version.actualLanguage
            self.lang = self.full_version.languageFamilyName
            if self.versionSource:
                # Inherited from LegacyTextChunk, where this line carried an unexplained "# hack"
                # comment (traced to the original 2014 save() commit). Likely intended as the
                # mechanism for updating versionSource, even though it's version metadata, not
                # text content.
                self.full_version.versionSource = self.versionSource

        content = self.full_version.sub_content(self.oref.index_node.version_address())
        self._pad(content)
        self.full_version.sub_content(
            self.oref.index_node.version_address(), [i - 1 for i in self.oref.sections], self.text
        )

        self._snapshot_text_availability_before_save()

        self.full_version.save()
        self.oref.recalibrate_next_prev_refs(len(self.text))
        self._update_link_language_availability()

        # versionTitle may have just been suffixed by Version._normalize()
        self.vtitle = self.full_version.versionTitle
        return self

    def _new_version_for_save(self):
        assert self.actual_lang and self.direction, (
            f"actual_lang and direction are required to create a new version: {self.oref.normal()}"
        )
        # pkeys = (title, direction, versionTitle), but that's not DB-enforced -- guard
        # against silently creating a version colliding on that key in another actualLanguage.
        colliding = Version().load(
            {"title": self.oref.index.title, "direction": self.direction, "versionTitle": self.vtitle}
        )
        if colliding:
            raise InputError(
                f"Cannot create version: {self.oref.index.title} {self.direction} {self.vtitle} "
                f"already exists with actualLanguage={colliding.actualLanguage}, not {self.actual_lang}"
            )
        return Version(
            {
                "chapter": self.oref.index.nodes.create_skeleton(),
                "versionTitle": self.vtitle,
                "versionSource": self.versionSource,
                "language": constants.get_legacy_lang_from_direction(self.direction),
                "actualLanguage": self.actual_lang,
                "title": self.oref.index.title,
            }
        )

    def _save_postgres(self):
        """TextChunk.save on Postgres (complete-model.md Decided 58): the same version handling as on MongoDB, one unit
        of work, and only this ref's section of this node read and written (the content of the rest of the version is
        never loaded). Link `availableLangs` are computed on Postgres, so nothing is updated for them."""
        from text_model.repository.write_unit import write_unit

        node = self.oref.index_node
        address = node.version_address()
        with write_unit(f"chunk:{self.oref.normal()}"):
            if not self.version():
                self.full_version = self._new_version_for_save()
                content = self.full_version.sub_content(address)
                self._pad(content)
                self.full_version.sub_content(address, [i - 1 for i in self.oref.sections], self.text)
                self.full_version.save()
            else:
                self.full_version = Version().load(self._condition_query)
                assert self.full_version, f"Failed to load Version record for {self.oref.normal()}, {self.vtitle}"
                self.direction = self.full_version.direction
                self.actual_lang = self.full_version.actualLanguage
                self.lang = self.full_version.languageFamilyName
                if self.versionSource:
                    self.full_version.versionSource = self.versionSource
                old_node, node_id, prefix = self._postgres_node_content()
                new_node = copy.deepcopy(old_node)
                self._pad(new_node)
                if self.oref.sections:
                    JaggedArray(new_node).set_element([i - 1 for i in self.oref.sections], self.text, "")
                else:
                    new_node[:] = self.text

                def chapter_with(value):
                    for key in reversed(address):
                        value = {key: value}
                    return value

                self.full_version._pg_content_scope = {
                    "node_id": node_id,
                    "prefix": prefix,
                    "old": chapter_with(old_node),
                    "new": chapter_with(new_node),
                }
                self.full_version.save()
        self.oref.recalibrate_next_prev_refs(len(self.text))
        self.vtitle = self.full_version.versionTitle
        return self

    def _postgres_node_content(self):
        """(the edition's content of this ref's node as a Mongo-shaped jagged array holding only the top-level section
        of the ref (all of it for a ref to the whole node), the node id, the displayed top-level prefix)."""
        from text_model.repository import library_docs, text_content

        version = self.full_version
        edition_id, work_id = version.__dict__["_pg_edition_id"], version.__dict__["_pg_work_id"]
        reader = library_docs.Reader()
        layout = text_content.work_layout(reader, work_id)
        lnode = layout.node_for_path(tuple(self.oref.index_node.version_address()))
        prefix = ()
        lo = hi = None
        if self.oref.sections:
            prefix = (text_content.displayed_number((), self.oref.sections[0] - 1, lnode.offsets),)
            lo = list(prefix)
            hi = list(prefix) + [text_content.MAX_INT] * (lnode.depth - 1)
        rows = text_content.node_cells(reader, [lnode.node_id], [edition_id], lo, hi)
        rendered = text_content.render_node_rows(reader, rows, text_content.rules_for(reader, work_id, [edition_id]))
        items = [
            (text_content.raw_indices(a, lnode.offsets), html)
            for a, html in rendered.get((lnode.node_id, edition_id), [])
        ]
        return text_content.build_jagged(items, lnode.depth), lnode.node_id, prefix

    def _pad(self, content):
        """
        Pads the passed content to the dimension of self.oref.
        Acts on the input variable 'content' in place
        Does not yet handle ranges
        """
        for pos, val in enumerate(self.oref.sections):
            # at pos == 0, parent_content == content
            # at pos == 1, parent_content == chapter
            # at pos == 2, parent_content == verse
            # etc
            parent_content = reduce(lambda a, i: a[i - 1], self.oref.sections[:pos], content)

            # Pad out existing content to size of ref
            if len(parent_content) < val:
                for _ in range(len(parent_content), val):
                    parent_content.append(self._empty_value_for_position(pos))

            # check for strings where arrays expected, except for last pass
            if pos < self._ref_depth - 2 and isinstance(parent_content[val - 1], str):
                parent_content[val - 1] = [parent_content[val - 1]]

    def _validate(self):
        """
        Validates that depth/breadth of the posted text matches the ref being saved.
        Arguably belongs on Version._validate() instead, so it applies to any version save.
        self.oref.is_range() is excluded by _saveable, so a spanning/range ref never reaches here.
        """
        posted_depth = 0 if isinstance(self.text, str) else list_depth(self.text)
        implied_depth = self._ref_depth + posted_depth
        if implied_depth != self.oref.index_node.depth:
            raise InputError(
                f"Text Structure Mismatch. The stored depth of {self.oref.index_node.full_title()} is "
                f"{self.oref.index_node.depth}, but the text posted to {self.oref.normal()} implies a depth of {implied_depth}."
            )

    # -- link availability, called from save() --

    def _snapshot_text_availability_before_save(self):
        """
        Captures the availability of text for this ref, merged across every version sharing this
        save's direction, before the save is made -- so `_update_link_language_availability`
        can later tell whether segments were added or removed overall. Must run before
        `full_version.save()` persists the new content, since it reads the live "before" state.
        """
        self._text_availability_snapshot = TextChunk(self.oref, direction=self.direction, merge_versions=True).text

    def _update_link_language_availability(self):
        """
        Check if the current save changed the overall availability of text for refs in this
        direction, and update dependent Links if so.
        """
        changed = self._get_segments_with_changed_availability()
        if len(changed):
            from . import link

            legacy_lang = constants.get_legacy_lang_from_direction(self.direction)  # Link.availableLangs is en/he-keyed
            for change in changed:
                link.update_link_language_availabiliy(change[0], legacy_lang, change[1])

    def _get_segments_with_changed_availability(self):
        """
        Returns a list of [Ref, bool] pairs for each Ref that was either made available or made
        unavailable in this save's direction, by comparing the availability snapshot captured
        before this save (see `_snapshot_text_availability_before_save`) to the text now being saved.
        """
        old_refs_available = self._text_to_ref_available(self._text_availability_snapshot)
        new_refs_available = self._text_to_ref_available(self.text)

        changed = []
        zipped = list(itertools.zip_longest(old_refs_available, new_refs_available))
        for item in zipped:
            old_text, new_text = item[0], item[1]
            had_previously = old_text and old_text[1]
            have_now = new_text and new_text[1]

            if not had_previously and have_now:
                changed.append(new_text)
            elif had_previously and not have_now:
                # Current save is deleting a line of text, but it could still be
                # available in a different version sharing this direction. Check again.
                text_still_available = bool(TextChunk(old_text[0], direction=self.direction, merge_versions=True).text)
                if not text_still_available:
                    changed.append([old_text[0], False])

        return changed

    def _text_to_ref_available(self, text):
        """
        Converts a JaggedArray of text to flat list of [Ref, bool] pairs, one per leaf segment,
        indicating whether that segment has text. `text` may be a bare string (when self.oref is
        itself segment-level) rather than a nested list -- JaggedArray.flatten_to_array_with_indices
        handles that case by returning a single entry with an empty index path ([[[], text]]),
        which below resolves to self.oref itself (unchanged sections), not "no ref".
        """
        flat = JaggedArray(text).flatten_to_array_with_indices()
        refs_available = []
        for item in flat:
            d = self.oref._core_dict()
            d["sections"] = d["sections"] + item[0]
            d["toSections"] = d["sections"]
            ref = Ref(_obj=d)
            available = bool(item[1])
            refs_available += [[ref, available]]
        return refs_available


TOP_SECTIONS_PER_QUERY = 25
# "BSON size limit hit while building Message" and "BufBuilder attempted to grow() ... past the 64MB limit"
MONGO_RESULT_TOO_LARGE_CODES = {10334, 13548}


def load_merged_top_sections(orefs, directions):
    """
    Load the merged text of many top-level sections of one book.
    Equivalent to `oref.text(direction=direction)` for every ref and direction, but with one query per
    TOP_SECTIONS_PER_QUERY sections, instead of a query (which reads every version of the book) for each.

    :param orefs: list of refs from a single Index, each one top-level section or a whole node
    :param directions: list of "rtl"/"ltr"
    :return: list parallel to `orefs`, of dicts from direction to :class:`TextChunk`
    """
    if Version._on_postgres():
        # the query below is MongoDB's. On Postgres the reads are batched by the caller's
        # text_model.repository.versions.prefetched_sections, which `Ref.text` reads from
        return [{direction: oref.text(direction=direction) for direction in directions} for oref in orefs]

    content_orefs = [TextChunk.content_ref(oref) for oref in orefs]
    stored = [oref for oref in content_orefs if not oref.index_node.is_virtual]
    raws_by_ref = {}
    for start in range(0, len(stored), TOP_SECTIONS_PER_QUERY):
        batch = stored[start : start + TOP_SECTIONS_PER_QUERY]
        raws_by_ref.update(zip([oref.normal() for oref in batch], _find_top_sections(batch)))

    # Entries of a lexicon have no address of their own in the version, so they all share the same versions
    virtual_versions = {}
    chunks = []
    for oref in content_orefs:
        by_direction = {}
        for direction in directions:
            if oref.index_node.is_virtual:
                query = {"title": oref.index.title, "direction": direction}
                versions = virtual_versions.setdefault(direction, VersionSet(query, proj=oref.part_projection()))
            else:
                raws = [raw for raw in raws_by_ref[oref.normal()] if raw.get("direction") == direction]
                versions = VersionSet(raw_records=raws)
            by_direction[direction] = TextChunk(oref, direction=direction, merge_versions=True, versions=versions)
        chunks.append(by_direction)
    return chunks


def _find_top_sections(orefs):
    """
    :return: list parallel to `orefs`. Each element lists the book's versions by priority, as raw documents whose
        "chapter" holds only the content of that ref, in the shape that :meth:`Ref.part_projection` would return it.
    """
    projection = Version.metadata_projection()
    for i, oref in enumerate(orefs):
        content = f"${oref.storage_address()}"
        if oref.sections:
            content = {"$cond": [{"$isArray": content}, {"$slice": [content, *oref.top_level_slice()]}, content]}
        projection[f"section_{i}"] = content
    pipeline = [
        # A raw aggregation skips VersionSet, so it must apply the same filter for unreleased versions
        {"$match": abst.merge_queries({"title": orefs[0].index.title}, Version.visibility_filter())},
        {"$project": projection},
        {"$sort": {"priority": -1, "_id": 1}},
    ]
    try:
        docs = list(db.texts.aggregate(pipeline))
    except OperationFailure as e:
        if e.code not in MONGO_RESULT_TOO_LARGE_CODES or len(orefs) == 1:
            raise
        middle = len(orefs) // 2
        return _find_top_sections(orefs[:middle]) + _find_top_sections(orefs[middle:])

    results = [[] for _ in orefs]
    for doc in docs:
        del doc["_id"]
        contents = {i: doc.pop(f"section_{i}") for i in range(len(orefs)) if f"section_{i}" in doc}
        for i, oref in enumerate(orefs):
            raw = dict(doc)
            keys = oref.storage_address(format="list")
            if i in contents:
                content = contents[i]
                for key in reversed(keys[1:]):
                    content = {key: content}
                raw[keys[0]] = content
            results[i].append(raw)
    return results


"""
                    -------------------
                           Refs
                    -------------------

"""


class RefCacheType(type):
    """
    Metaclass for Ref class.
    Caches all Ref instances according to the string they were instantiated with and their normal form.
    Returns cached instance on instantiation if either instantiation string or normal form are matched.
    """

    def __init__(cls, name, parents, dct):
        super().__init__(name, parents, dct)
        cls.__tref_oref_map = OrderedDict()
        cls.__index_tref_map = {}
        cls._tref_oref_cache_limit = remoteConfigCache.get(REF_CACHE_LIMIT_KEY, 60000)

    def _touch_cache_key(cls, key):
        try:
            cls.__tref_oref_map.move_to_end(key)
        except KeyError:
            pass

    def _set_cache_key(cls, key, value):
        cls.__tref_oref_map[key] = value
        cls._enforce_cache_limit()

    def _enforce_cache_limit(cls):
        limit = getattr(cls, "_tref_oref_cache_limit", None)
        if not limit:
            return
        while len(cls.__tref_oref_map) > limit:
            cls.__tref_oref_map.popitem(last=False)

    def cache_size(cls):
        return len(cls.__tref_oref_map)

    def cache_size_bytes(cls):
        from sefaria.utils.util import get_size

        return get_size(cls.__tref_oref_map)

    def cache_dump(cls):
        return [(a, repr(b)) for (a, b) in cls.__tref_oref_map.items()]

    def _raw_cache(cls):
        return cls.__tref_oref_map

    def clear_cache(cls):
        cls.__tref_oref_map = OrderedDict()
        cls.__index_tref_map = {}

    def remove_index_from_cache(cls, index_title):
        """
        Removes all refs to Index with title `index_title` from the Ref cache
        :param cls:
        :param index_title:
        :return:
        """
        try:
            for tref in cls.__index_tref_map[index_title]:
                try:
                    del cls.__tref_oref_map[tref]
                except KeyError:
                    continue
        except KeyError:
            pass

    def remove_ref_from_cache(cls, index_title, tref):
        """
        Removes only the cached trefs/uids for one specific entry within Index `index_title`
        (the entry named by `tref`, e.g. a dictionary headword) from the Ref cache, leaving
        every other entry's cached refs in that same Index untouched. Every string this Index
        has ever been constructed with is grouped under __index_tref_map[index_title]
        regardless of which specific entry it names, so this filters that list down to the
        ones naming this entry rather than dropping the whole Index's cache
        (remove_index_from_cache) for what's usually a single-entry edit.

        Takes a plain tref string, not a Ref, so callers can pass it across processes as JSON
        and each process reconstructs its own Ref to derive normal()/url() from -- Ref objects
        themselves are per-process and can't be shared that way.
        """
        try:
            trefs = cls.__index_tref_map[index_title]
        except KeyError:
            return
        oref = cls(tref)
        # A request's raw tref reaches Ref() as-is and gets cached under that literal string.
        # For a URL-decoded request that literal string is oref.url() (spaces as "_"), not
        # oref.normal() -- both forms must be matched to reach every real cache entry. A tref
        # naming this entry either is one of these two forms exactly (no section) or continues
        # with a separator -- ". "/" "/":" from DictionaryEntryNode's own parsing regex or
        # other stored ref strings (e.g. links.refs), "_" from the url() form -- before a
        # section number.
        prefixes = "|".join(regex.escape(p) for p in {oref.normal(), oref.url()})
        pattern = regex.compile(rf"^(?:{prefixes})(?:[. :_]|$)")
        remaining = []
        for tref in trefs:
            if pattern.match(tref):
                cls.__tref_oref_map.pop(tref, None)
            else:
                remaining.append(tref)
        cls.__index_tref_map[index_title] = remaining

    def __call__(cls, *args, **kwargs):
        if len(args) == 1:
            tref = args[0]
        else:
            tref = kwargs.get("tref")

        obj_arg = kwargs.get("_obj")

        if tref:
            if tref in cls.__tref_oref_map:
                result = cls.__tref_oref_map[tref]
                cls._touch_cache_key(tref)
                return result
            result = super().__call__(*args, **kwargs)
            uid = result.uid()
            title = result.index.title
            if uid in cls.__tref_oref_map:
                # del result  #  Do we need this to keep memory clean?
                cached = cls.__tref_oref_map[uid]
                cls._touch_cache_key(uid)
                cls._set_cache_key(tref, cached)
                try:
                    cls.__index_tref_map[title] += [tref]
                except KeyError:
                    cls.__index_tref_map[title] = [tref]
                return cached
            cls._set_cache_key(uid, result)
            cls._set_cache_key(tref, result)
            try:
                cls.__index_tref_map[title] += [tref]
            except KeyError:
                cls.__index_tref_map[title] = [tref]
            cls.__index_tref_map[title] += [uid]

            return result
        if obj_arg:
            result = super().__call__(*args, **kwargs)
            uid = result.uid()
            title = result.index.title
            if uid in cls.__tref_oref_map:
                # del result  #  Do we need this to keep memory clean?
                cached = cls.__tref_oref_map[uid]
                cls._touch_cache_key(uid)
                return cached
            cls._set_cache_key(uid, result)
            try:
                cls.__index_tref_map[title] += [uid]
            except KeyError:
                cls.__index_tref_map[title] = [uid]
            return result
        # Default.  Shouldn't be used.
        return super().__call__(*args, **kwargs)


class Ref(metaclass=RefCacheType):
    """
    A Ref is a reference to a location. A location could be to a *book*, to a specific *segment* (e.g. verse or mishnah), to a *section* (e.g chapter), or to a *range*.

    Instantiated with a string representation of the reference, e.g.:

    ::

        >>> Ref("Genesis 1:3")
        >>> Ref("Rashi on Genesis 1:3")
        >>> Ref("Genesis 1:3-2:4")
        >>> Ref("Shabbat 4b")
        >>> Ref("Rashi on Shabbat 4b-5a")
    """

    __slots__ = (
        "index",
        "book",
        "primary_category",
        "sections",
        "toSections",
        "index_node",
        "_lang",
        "tref",
        "orig_tref",
        "_normal",
        "_he_normal",
        "_url",
        "_next",
        "_prev",
        "_padded",
        "_context",
        "_first_spanned_ref",
        "_spanned_refs",
        "_ranged_refs",
        "_range_depth",
        "_range_index",
        "legacy_tref",
    )

    # Upper bound on positions expanded by range_list() within one parent section.
    MAX_RANGE_LIST_SIZE = 5000

    def __init__(self, tref=None, _obj=None):
        """
        Object is generally initialized with a textual reference - ``tref``

        Internally, the _obj argument can be used to instantiate a ref with a complete dict composing the Ref data
        """
        self.index = None
        self.book = None
        self.primary_category = None  # used to be named 'type' but that was very confusing
        self.sections = []
        self.toSections = []
        self.index_node = None
        self.__init_ref_pointer_vars()

        if tref:
            self.orig_tref = tref
            self._lang = "he" if is_all_hebrew(tref) else "en"
            self.tref = self.__clean_tref(tref, self._lang)
            self.__init_tref()
            self._validate()
        elif _obj:
            for key, value in list(_obj.items()):
                setattr(self, key, value)
            self.tref = self.normal()
            self._validate()

    def __init_ref_pointer_vars(self):
        self._normal = None
        self._he_normal = None
        self._url = None
        self._next = None
        self._prev = None
        self._padded = None
        self._context = None
        self._first_spanned_ref = None
        self._spanned_refs = None
        self._ranged_refs = None
        self._range_depth = None
        self._range_index = None

    def _validate(self):
        self.__validate_sections_in_range()
        self.__validate_toSections()

    def __validate_sections_in_range(self):
        checks = [self.sections, self.toSections]
        for check in checks:
            for c, che in enumerate(check):
                if che < 1:
                    raise InputError(
                        f"{self.book} {''.join([str(x) for x in check[:c]])} starts at {1 + self._get_offset([x - 1 for x in check[:c]])}"
                    )
            if getattr(self.index_node, "lengths", None) and len(check):
                if check[0] > self.index_node.lengths[0]:
                    display_size = self.index_node.address_class(0).toStr("en", self.index_node.lengths[0])
                    raise InputError(f"{self.book} ends at {self.index_node.sectionNames[0]} {display_size}.")

    def __validate_toSections(self):
        if len(self.sections) != len(self.toSections):
            raise InputError("{} is an invalid range. depth of beginning of range must equal depth of end of range")

        for i in range(len(self.sections)):
            if self.toSections[i] > self.sections[i]:
                break
            if self.toSections[i] < self.sections[i]:
                raise InputError(f"{self.normal()} is an invalid range.  Ranges must end later than they begin.")

    @staticmethod
    def __clean_tref(tref, lang):
        tref = tref.strip().replace("–", "-").replace("\u2011", "-").replace("_", " ")

        # don't replace : in Hebrew, where it can indicate amud
        if lang == "he":
            return tref

        tref = tref.replace(":", ".")

        try:
            # capitalize first letter (don't title case all to avoid e.g., "Song Of Songs")
            tref = tref[0].upper() + tref[1:]
        except IndexError:
            pass

        return tref

    def __reinit_tref(self, new_tref, parts):
        self.__raise_if_range_end_ignored(parts, new_tref)
        logger.debug(f"__reinit_tref from {self.tref} to {new_tref}")
        self.tref = self.__clean_tref(new_tref, self._lang)
        self._lang = "en"
        self.__init_tref()

    def __raise_if_range_end_ignored(self, parts, matched):
        """
        Raises when `self.tref` has a range end but is parsed without it: a whole node, or a ref it is reinitialized to.
        E.g. "Genesis-Exodus" would otherwise be parsed as "Genesis".
        `matched` is a ref string for what was matched, for callers that fall back to the partial match.
        """
        if len(parts) == 2:
            raise PartialRefInputError(
                f"Couldn't understand ref '{self.tref}': a range end can't follow a whole node.", matched, None
            )

    def __init_tref(self):
        """
        Parse self.tref
        Populate self.index, self.index_node, self.type, self.book, self.sections, self.toSections, ...
        :return:
        """
        # Split ranges based on all '-' symbol, store in `parts` variable
        parts = [s.strip() for s in re.split("[-\u2010-\u2015]", self.tref)]
        if len(parts) > 2:
            raise InputError(f"Couldn't understand ref '{self.tref}' (too many -'s).")
        if any(not p for p in parts):
            raise InputError(f"Couldn't understand ref '{self.tref}' (beginning or ending -)")

        base = parts[0]
        title = None

        tndict = library.get_title_node_dict(self._lang)
        termdict = library.get_term_dict(self._lang)

        self.index_node = tndict.get(base)  # Match index node before term
        if not self.index_node:
            new_tref = termdict.get(base)  # Check if there's a term match, reinit w/ term
            if new_tref:
                self.__reinit_tref(new_tref, parts)
                return

        # Remove letter from end of base reference until TitleNode matched, set `title` variable with matched title
        for l in range(len(base), 0, -1):
            if l != len(base) and base[l] not in " ,.:_":
                continue  # do not stop in the middle of a word

            self.index_node = tndict.get(base[0:l])

            if self.index_node:
                title = base[0:l]
                if base[l - 1] == "." and l < len(
                    base
                ):  # Take care of Refs like "Exo.14.15", where the period shouldn't get swallowed in the name.
                    title = base[0 : l - 1]
                break

        # At this point, `title` is something like "Exodus" or "Rashi on Exodus" or "Pesach Haggadah, Magid, Four Sons"
        if title:
            assert isinstance(self.index_node, TitledTreeNode)
            self.index = self.index_node.index
            self.book = self.index_node.full_title("en")

            # checkFirst is used on Bavli records to check for a Mishnah pattern match first
            if getattr(self.index_node, "checkFirst", None) and self.index_node.checkFirst.get(self._lang):
                try:
                    check_node = library.get_schema_node(self.index_node.checkFirst[self._lang], self._lang)
                    assert isinstance(
                        check_node, JaggedArrayNode
                    )  # Initially used with Mishnah records.  Assumes JaggedArray.
                    reg = check_node.after_title_regex(self._lang, strict=True)
                    self.sections = self.__get_sections(reg, base, title, use_node=check_node)
                except InputError:  # Regex doesn't work
                    pass
                except AttributeError:  # Can't find node for check_node
                    pass
                else:
                    old_index_node = self.index_node

                    self.index_node = check_node
                    self.index = self.index_node.index
                    self.book = self.index_node.full_title("en")
                    self.toSections = self.sections[:]

                    try:
                        self._validate()
                    except InputError:  # created Ref doesn't validate, back it out
                        self.index_node = old_index_node
                        self.sections = []

            # Don't accept references like "Rashi" (deleted in commentary refactor)

        else:  # This may be a new version, try to build a schema node.
            raise InputError(f"Could not find title in reference: {self.tref}")

        self.primary_category = self.index.get_primary_category()
        if title == base:  # Bare book, like "Genesis" or "Rashi on Genesis".
            self.__raise_if_range_end_ignored(parts, title)
            if (
                self.index_node.is_default()
            ):  # Without any further specification, match the parent of the fall-through node
                self.index_node = self.index_node.parent
                self.book = self.index_node.full_title("en")
            return

        reg = None
        try:
            reg = self.index_node.after_title_regex(self._lang, terminated=True)  # Try to treat this as a JaggedArray
        except AttributeError:
            if self.index_node.is_virtual:
                # The line below will raise InputError (or DictionaryEntryNotFoundError) if no match
                self.index_node = self.index_node.create_dynamic_node(title, base)
                self.book = self.index_node.full_title("en")
                self.sections = self.index_node.get_sections()
                self.toSections = self.sections[:]
                return

            if self.index.has_alt_structures():
                # Give an opportunity for alt structure parsing, below
                pass

            else:
                # We matched a schema node followed by an illegal number. (Are there other cases here?)
                matched = self.index_node.full_title(self._lang)
                msg = f"Partial reference match for '{self.tref}' - failed to find continuation for '{matched}'.\nValid continuations are:\n"
                continuations = []
                for child in self.index_node.children:
                    continuations += child.all_node_titles(self._lang)
                msg += ",\n".join(continuations)
                raise PartialRefInputError(msg, matched, continuations)

        # Numbered Structure node - try numbered structure parsing
        if reg and self.index_node.children and getattr(self.index_node, "_addressTypes", None):
            try:
                loose_reg = self.index_node.after_title_regex(self._lang)
                struct_indexes = self.__get_sections(loose_reg, base, title)
                self.index_node = reduce(lambda a, i: a.children[i], [s - 1 for s in struct_indexes], self.index_node)
                address_end = loose_reg.match(base, len(title)).end()
                title = self.book = self.index_node.full_title("en")
                base = title + base[address_end:]
                reg = self.index_node.after_title_regex(self._lang, terminated=True)
            except InputError:
                pass
            # TODO: ranges that cross structures

        # Numbered Structure node parsed - return. (Verify this comment.  Should this be indented?)
        if title == base:
            self.__raise_if_range_end_ignored(parts, title)
            return

        # Content node -  Match primary structure address (may be stage two of numbered structure parsing)
        if reg and not self.index_node.children and getattr(self.index_node, "_addressTypes", None):
            try:
                self.sections = self.__get_sections(reg, base, title)
            except InputError:
                pass

        # Look for alternate structure
        # TODO: handle commentator on alt structure
        if not self.sections:
            alt_struct_regex = self.index.alt_titles_regex(self._lang)
            if alt_struct_regex:
                match = alt_struct_regex.match(base)
                if match:
                    title = match.group("title")
                    alt_struct_node = self.index.get_alt_struct_node(title, self._lang)

                    # Exact match alt structure node
                    if title == base:
                        new_tref = alt_struct_node.get_ref_from_sections([])
                        if new_tref:
                            self.__reinit_tref(new_tref, parts)
                            return

                    try:  # Some structure nodes don't have .regex() methods.
                        # Not strict, since the array map portion will go beyond
                        reg = alt_struct_node.after_title_regex(self._lang)
                    except AttributeError:
                        pass
                    else:
                        # Alternate numbered structure
                        if alt_struct_node.children and getattr(alt_struct_node, "_addressTypes", None):
                            try:
                                struct_indexes = self.__get_sections(reg, base, title)
                                alt_struct_node = reduce(
                                    lambda a, i: a.children[i], [s - 1 for s in struct_indexes], alt_struct_node
                                )
                                address_end = reg.match(base, len(title)).end()
                                title = alt_struct_node.full_title("en")
                                base = title + base[address_end:]
                                reg = alt_struct_node.after_title_regex(self._lang, terminated=True)
                            except InputError:
                                pass

                        # Alt struct map node -  (may be stage two of numbered structure parsing)
                        if (
                            title == base
                        ):  # not a repetition of similar test above - title may have changed in numbered structure parsing
                            alt_struct_indexes = []
                        else:
                            alt_struct_indexes = self.__get_sections(reg, base, title, use_node=alt_struct_node)
                        try:
                            new_tref = alt_struct_node.get_ref_from_sections(alt_struct_indexes)
                        except IndexError:
                            raise InputError(
                                f"Sections {alt_struct_indexes} not found in {alt_struct_node.full_title()}"
                            )
                        if new_tref:
                            self.__reinit_tref(new_tref, parts)
                            return

        if not self.sections:
            msg = f"Failed to parse sections for ref {self.orig_tref}"
            raise PartialRefInputError(msg, title, None)

        self.toSections = self.sections[:]

        # retrieve the address class of the last section in the ref
        address_class = AddressType.to_class_by_address_type(self.index_node.addressTypes[len(self.sections) - 1])

        if hasattr(address_class, "parse_range_end"):
            base_wout_title = base.replace(title + " ", "")
            address_class.parse_range_end(self, parts, base_wout_title)
        elif len(parts) == 2:  # Parse range end portion, if it exists
            try:
                second_part = Ref(parts[1])
                assert second_part.book == self.book, "the two sides of the range have different books"
                self.toSections = Ref(parts[1]).sections
            except InputError:
                self._parse_range_end(re.split("[.:, ]+", parts[1]))
            except AssertionError:
                raise InputError(f"the two sides of the range have different books: '{self.tref}'.")

    def _parse_range_end(self, range_parts):
        self.__init_ref_pointer_vars()  # clear out any mistaken partial representations
        delta = len(self.sections) - len(range_parts)
        for i in range(delta, len(self.sections)):
            offset = self._get_offset([x - 1 for x in self.toSections[:i]])
            try:
                self.toSections[i] = (
                    self.index_node._addressTypes[i].toNumber(
                        self._lang, range_parts[i - delta], sections=self.sections[i]
                    )
                    - offset
                )
            except (ValueError, IndexError):
                raise InputError(f"Couldn't understand text sections: '{self.tref}'.")

    def _get_offset(self, section_indexes, use_node=None):
        use_node = use_node if use_node else self.index_node
        index_offsets_by_depth = getattr(use_node, "index_offsets_by_depth", None)
        return JaggedArrayNode.get_index_offset(section_indexes, index_offsets_by_depth)

    def __get_sections(self, reg, tref, title, use_node=None):
        """reg is an after_title_regex() of use_node, matched after `title`, which tref starts with."""
        if not tref.startswith(title):
            raise InputError(f"Can not parse sections from ref: {tref} does not start with {title}")
        use_node = use_node or self.index_node
        sections = []
        ref_match = reg.match(tref, len(title))
        if not ref_match:
            raise InputError(f"Can not parse sections from ref: {tref}")

        gs = ref_match.groupdict()
        indexes = []
        for i in range(use_node.depth):
            gname = f"a{i}"
            if gs.get(gname) is not None:
                try:
                    offset = self._get_offset(indexes, use_node)
                except IndexError:
                    raise InputError(f"Can not parse sections from ref: {tref}")
                sections.append(use_node._addressTypes[i].toNumber(self._lang, gs.get(gname)) - offset)
            indexes.append(sections[-1] - 1)
        return sections

    def __eq__(self, other):
        return isinstance(other, Ref) and self.uid() == other.uid()

    def __hash__(self):
        return hash(self.uid())

    def __ne__(self, other):
        return not self.__eq__(other)

    @staticmethod
    def is_ref(tref):
        """
        Static method for testing if a string is valid for instantiating a Ref object.

        :param string tref: the string to test
        :return bool:
        """
        try:
            Ref(tref)
            return True
        except InputError:
            return False

    def is_talmud(self):
        """
        Is this a Talmud reference?

        :return bool:
        """
        return (
            getattr(self.index_node, "addressTypes", None)
            and len(self.index_node.addressTypes)
            and self.index_node.addressTypes[0] == "Talmud"
        )

    def is_bavli(self):
        """
        Is this a Talmud Bavli or related text reference?
        :return bool:
        """
        return "Bavli" in self.index.categories

    def is_commentary(self):
        """
        Is this a commentary reference?

        :return bool:
        """
        # TODO: -deprecate
        return getattr(self.index, "dependence", "").capitalize() == "Commentary"

    def is_dependant(self):
        return self.index.is_dependant_text()

    def is_range(self):
        """
        Is this reference a range?

        A Ref is range if it's starting point and ending point are different, i.e. it has a dash in its text form.
        References can cover large areas of text without being a range - in the case where they are references to chapters.

        ::

            >>> Ref("Genesis 3").is_range()
            False
            >>> Ref("Genesis 3-5").is_range()
            True

        :return bool:
        """
        return self.sections != self.toSections

    def range_size(self):
        """
        How large is the range?

        :return int:
        """
        # TODO: rewrite with range_index to handle ranges across higher level sections
        return self.toSections[-1] - self.sections[-1] + 1

    def range_index(self):
        """
        At what section index does the range begin?

        ::

            >>> Ref("Leviticus 15:3 - 17:12").range_index()
            0
            >>> Ref("Leviticus 15-17").range_index()
            0
            >>> Ref("Leviticus 15:17-21").range_index()
            1
            >>> Ref("Leviticus 15:17").range_index()
            2

        :return int:
        """
        if not self._range_index:
            self._set_range_data()
        return self._range_index

    def range_depth(self):
        """
        How deep is the range?

        ::

            >>> Ref("Leviticus 15:3 - 17:12").range_depth()
            2
            >>> Ref("Leviticus 15-17").range_depth()
            2
            >>> Ref("Leviticus 15:17-21").range_depth()
            1
            >>> Ref("Leviticus 15:17").range_depth()
            0

        :return int:
        """
        if not self._range_depth:
            self._set_range_data()
        return self._range_depth

    def _set_range_data(self):
        if not self.is_range():
            self._range_depth = 0
            self._range_index = self.index_node.depth

        else:
            for i in range(self.index_node.depth):
                if self.sections[i] != self.toSections[i]:
                    self._range_depth = self.index_node.depth - i
                    self._range_index = i
                    break

    def all_segment_refs(self):
        """
        A function that returns all lowest level refs under this ref.
        TODO: This function was never adapted to serve for complex refs and only works for Refs that are themselves "section level". More specifically it only works for
        `supported_classes` and fails otherwise

        Note: There is a similar function present on class sefaria.model.text.AbstractIndex
        :return: list of all segment level refs under this Ref.
        """
        supported_classes = (JaggedArrayNode, DictionaryEntryNode, SheetNode)
        if self.index_node is None:
            raise InputError(f"all_segment_refs() failed for {self}: no index_node")
        if not isinstance(self.index_node, supported_classes):
            # search for default node child
            for child in self.index_node.children:
                if child.is_default():
                    return child.ref().all_segment_refs()
            raise InputError(
                f"all_segment_refs() doesn't support {self}: its node ({type(self.index_node).__name__}) "
                f"is not one of {[c.__name__ for c in supported_classes]} and has no default child."
            )

        if self.is_range():
            input_refs = self.range_list()
        else:
            input_refs = [self]

        ref_list = []
        for temp_ref in input_refs:
            if temp_ref.is_segment_level():
                ref_list.append(temp_ref)
            elif temp_ref.is_section_level():
                ref_list += temp_ref.all_subrefs()
            else:  # you're higher than section level
                if self.index_node.is_virtual:
                    sub_refs = temp_ref.all_subrefs()
                    ref_list_list = [sub_ref.all_segment_refs() for sub_ref in sub_refs]
                    ref_list += list(ref_list_list)
                else:
                    state_ja = self.get_state_ja("all")
                    sub_ja = state_ja.subarray_with_ref(temp_ref)
                    ref_list_sections = [temp_ref.subref([i + 1 for i in k]) for k in sub_ja.non_empty_sections()]
                    ref_list += [
                        ref_seg for ref_sec in ref_list_sections for ref_seg in ref_sec.all_subrefs(state_ja=state_ja)
                    ]

        return ref_list

    def is_spanning(self):
        """
        :return bool: True if the Ref spans across text sections.

        ::

            >>> Ref("Shabbat 13a-b").is_spanning()
            True
            >>> Ref("Shabbat 13a:3-14").is_spanning()
            False
            >>> Ref("Job 4:3-5:3").is_spanning()
            True
            >>> Ref("Job 4:5-18").is_spanning()
            False

        """
        return self.span_size() > 1

    def span_size(self):
        """
        How many sections does the span cover?

        ::

            >>> Ref("Leviticus 15:3 - 17:12").span_size()
            3
            >>> Ref("Leviticus 15-17").span_size()
            3
            >>> Ref("Leviticus 15:17-21").span_size()
            1
            >>> Ref("Leviticus 15:17").span_size()
            1

        :return int:
        """
        if not getattr(self.index_node, "depth", None) or self.index_node.depth == 1:
            # text with no depth or depth 1 can't be spanning
            return 0

        if len(self.sections) == 0:
            # can't be spanning if no sections set
            return 0

        if len(self.sections) <= self.index_node.depth - 2:
            point = len(self.sections) - 1
        else:
            point = self.index_node.depth - 2

        for i in range(point + 1):
            size = self.toSections[i] - self.sections[i] + 1
            if size > 1:
                return size

        return 1

    def is_book_level(self):
        """
        Is this a Ref to the whole book level?

        ::

            >>> Ref("Leviticus").is_book_level()
            True
            >>> Ref("Leviticus 15").is_book_level()
            False
            >>> Ref("Rashi on Leviticus").is_book_level()
            True
            >>> Ref("Rashi on Leviticus 15").is_book_level()
            False

        :return bool:
        """
        return len(self.sections) == 0 and not self.index_node.parent

    def is_section_level(self):
        """
        Is this Ref section (e.g. Chapter) level?

        ::

            >>> Ref("Leviticus 15:3").is_section_level()
            False
            >>> Ref("Leviticus 15").is_section_level()
            True
            >>> Ref("Rashi on Leviticus 15:3").is_section_level()
            True
            >>> Ref("Rashi on Leviticus 15:3:1").is_section_level()
            False
            >>> Ref("Leviticus 15-17").is_section_level()
            True


        :return bool:
        """
        if getattr(self.index_node, "depth", None) is None:
            return False
        return len(self.sections) == self.index_node.depth - 1

    def is_segment_level(self):
        """
        Is this Ref segment (e.g. Verse) level?

        ::

            >>> Ref("Leviticus 15:3").is_segment_level()
            True
            >>> Ref("Leviticus 15").is_segment_level()
            False
            >>> Ref("Rashi on Leviticus 15:3").is_segment_level()
            False
            >>> Ref("Rashi on Leviticus 15:3:1").is_segment_level()
            True

        :return bool:
        """
        if getattr(self.index_node, "depth", None) is None:
            return False
        return len(self.sections) == self.index_node.depth

    def is_sheet(self):
        """
        Is this Ref a Sheet Ref?
        ::
            >>> Ref("Leviticus 15:3").is_sheet()
            False
            >>> Ref("Sheet 15").is_sheet()
            True
        :return bool:
        """
        return self.index.title == "Sheet"

    """ Methods to generate new Refs based on this Ref """

    def _core_dict(self):
        return {
            "index": self.index,
            "book": self.book,
            "primary_category": self.primary_category,
            "index_node": self.index_node,
            "sections": self.sections[:],
            "toSections": self.toSections[:],
        }

    def has_default_child(self):
        return self.index_node.has_default_child()

    def default_child_ref(self):
        """
        Return ref to the default node underneath this node
        If there is no default node, return self
        :return:
        """
        if not self.has_default_child():
            return self
        d = self._core_dict()
        d["index_node"] = self.index_node.get_default_child()
        return Ref(_obj=d)

    def surrounding_ref(self, size=1):
        """
        Return a reference with 'size' additional segments added to each side.

        Currently does not extend to sections beyond the original ref's span.

        :param int size:
        :return: :class:`Ref`
        """

        if self.starting_ref().sections[-1] > size:
            start = self.starting_ref().sections[-1] - size
        else:
            start = 1

        ending_sections = self.ending_ref().sections
        ending_section_length = self.get_state_ja().sub_array_length([s - 1 for s in ending_sections[:-1]])

        if ending_sections[-1] + size < ending_section_length:
            end = ending_sections[-1] + size
        else:
            end = ending_section_length

        d = self._core_dict()
        d["sections"] = d["sections"][:-1] + [start]
        d["toSections"] = d["toSections"][:-1] + [end]
        return Ref(_obj=d)

    def get_subrefs_count(self, state_ja=None):
        """Number of subrefs in the ref."""
        if self.index_node.is_virtual:
            return len(self.text().text)
        ja = state_ja or self.get_state_ja()
        return ja.sub_array_length([i - 1 for i in self.sections])

    def as_ranged_segment_ref(self):
        """
        Expresses a section level (or higher) Ref as a ranged ref at segment level.

        :param depth: Desired depth of the range. If not specified will drop to segment level
        :return: Ref
        """
        # Only for section level or higher.
        # If segment level, return self
        # Only works for text that span a single jaggedArray

        if self.is_segment_level():
            return self

        d = self._core_dict()

        # create a temporary helper ref for finding the end of the range
        if self.is_range():
            current_ending_ref = self.ending_ref()
        else:
            current_ending_ref = self

        max_depth = self.index_node.depth - len(
            self.sections
        )  # calculate the number of "paddings" required to get down to segment level

        if len(d["sections"]) == 0:
            segment_refs = self.all_segment_refs()
            if segment_refs == []:
                return self
            d["sections"] = segment_refs[0].sections
        else:
            d["sections"] += [1] * max_depth

        state_ja = current_ending_ref.get_state_ja()

        for _ in range(max_depth):
            size = state_ja.sub_array_length([i - 1 for i in current_ending_ref.sections])
            if size and size > 0:
                d["toSections"].append(size)
            else:
                d["toSections"].append(1)

            # get the next level ending ref
            temp_d = current_ending_ref._core_dict()
            temp_d["sections"] = temp_d["toSections"][:] = d["toSections"][:]
            current_ending_ref = Ref(_obj=temp_d)

        return Ref(_obj=d)

    def starting_ref(self):
        """
        For ranged Refs, return the starting Ref

        :return: :class:`Ref`
        """
        if not self.is_range():
            return self
        d = self._core_dict()
        d["toSections"] = self.sections[:]
        return Ref(_obj=d)

    def ending_ref(self):
        """
        For ranged Refs, return the ending Ref

        :return: :class:`Ref`
        """
        if not self.is_range():
            return self
        d = self._core_dict()
        d["sections"] = self.toSections[:]
        return Ref(_obj=d)

    def section_ref(self):
        """
        Return the section level Ref

        For texts of depth 2, this has the same behavior as :meth:`top_section_ref`

        ::

            >>> Ref("Rashi on Genesis 2:3:1").section_ref()
            Ref("Rashi on Genesis 2:3")
            >>> Ref("Genesis 2:3").section_ref()
            Ref("Genesis 2")

        :return: :class:`Ref`
        """
        if not self.is_segment_level():
            return self
        return self.padded_ref().context_ref()

    def top_section_ref(self):
        """
        Return the highest level section Ref.

        For texts of depth 2, this has the same behavior as :meth:`section_ref`

        ::

            >>> Ref("Rashi on Genesis 2:3:1").top_section_ref()
            Ref("Rashi on Genesis 2")
            >>> Ref("Genesis 2:3").top_section_ref()
            Ref("Genesis 2")

        :return: :class:`Ref`
        """
        return self.padded_ref().context_ref(self.index_node.depth - 1)

    def next_section_ref(self, vstate=None):
        """
        Returns a Ref to the next section (e.g. Chapter).

        If this is the last section, returns ``None``

        :return: :class:`Ref`
        """
        if not self._next:
            if self.index_node.is_virtual:
                nl = self.index_node.next_leaf()
                self._next = nl.ref() if nl else None
                return self._next
            self._next = self._iter_text_section(vstate=vstate)
            if self._next is None and not self.index_node.children:
                current_leaf = self.index_node
                # we now need to iterate over the next leaves, finding the first available section
                while True:
                    next_leaf = current_leaf.next_leaf()  # next schema/JANode
                    if next_leaf and next_leaf.is_virtual:
                        if next_leaf.first_child():
                            return next_leaf.first_child().ref()
                        return None
                    if next_leaf:
                        next_node_ref = next_leaf.ref()  # get a ref so we can do the next lines
                        potential_next = next_node_ref._iter_text_section(
                            depth_up=0 if next_leaf.depth == 1 else 1, vstate=vstate
                        )
                        if potential_next:
                            self._next = potential_next
                            break
                        current_leaf = next_leaf
                    else:
                        self._next = None
                        break
        return self._next

    def prev_section_ref(self, vstate=None):
        """
        Returns a Ref to the previous section (e.g. Chapter).

        If this is the first section, returns ``None``

        :return: :class:`Ref`
        """
        if not self._prev:
            if self.index_node.is_virtual:
                pl = self.index_node.prev_leaf()
                self._prev = pl.ref() if pl else None
                return self._prev
            self._prev = self._iter_text_section(False, vstate=vstate)
            if self._prev is None and not self.index_node.children:
                current_leaf = self.index_node
                # we now need to iterate over the prev leaves, finding the first available section
                while True:
                    prev_leaf = current_leaf.prev_leaf()  # prev schema/JANode
                    if prev_leaf and prev_leaf.is_virtual:
                        if prev_leaf.last_child():
                            return prev_leaf.last_child().ref()
                        return None
                    if prev_leaf:
                        prev_node_ref = prev_leaf.ref()  # get a ref so we can do the next lines
                        potential_prev = prev_node_ref._iter_text_section(
                            forward=False, depth_up=0 if prev_leaf.depth == 1 else 1, vstate=vstate
                        )
                        if potential_prev:
                            self._prev = potential_prev
                            break
                        current_leaf = prev_leaf
                    else:
                        self._prev = None
                        break
        return self._prev

    def recalibrate_next_prev_refs(self, add_self=True):
        """
        Internal. Called when a section is inserted or deleted.

        :param add_self:
        :return: None
        """
        next_ref = self.next_section_ref()
        prev_ref = self.prev_section_ref()
        if next_ref:
            next_ref._prev = self if add_self else prev_ref
        if prev_ref:
            prev_ref._next = self if add_self else next_ref

    def prev_segment_ref(self, vstate=None):
        """
        Returns a :class:`Ref` to the next previous populated segment.

        If this ref is not segment level, will return ``self```

        :param vstate: optional pre-fetched VersionState to avoid DB calls
        :return: :class:`Ref`
        """
        r = self.starting_ref()
        if not r.is_segment_level():
            return r
        if r.sections[-1] > 1:
            d = r._core_dict()
            d["sections"] = d["toSections"] = r.sections[:-1] + [r.sections[-1] - 1]
            return Ref(_obj=d)
        r = r.prev_section_ref(vstate=vstate)
        if not r:
            return None
        last_index = r.get_subrefs_count(self.get_state_ja(vstate=vstate))
        d = r._core_dict()
        d["sections"] = d["toSections"] = r.sections + [last_index]
        return Ref(_obj=d)

    def next_segment_ref(self, vstate=None):
        """
        Returns a :class:`Ref` to the next populated segment.

        If this ref is not segment level, will return ``self```

        :param vstate: optional pre-fetched VersionState to avoid DB calls
        :return: :class:`Ref`
        """
        r = self.ending_ref()
        if not r.is_segment_level():
            return r
        section_ref = r.section_ref()
        section_length = section_ref.get_subrefs_count(self.get_state_ja(vstate=vstate))
        if r.sections[-1] < section_length:
            d = r._core_dict()
            d["sections"] = d["toSections"] = r.sections[:-1] + [r.sections[-1] + 1]
            return Ref(_obj=d)
        try:
            return r.next_section_ref(vstate=vstate).subref(1)
        except AttributeError:
            # No next section
            return None

    def last_segment_ref(self):
        """
        Returns :class:`Ref` to the last segment in the current book (or complex book part).

        Not to be confused with :meth:`ending_ref`

        :return:
        """
        o = self._core_dict()
        o["sections"] = o["toSections"] = [i + 1 for i in self.get_state_ja().last_index(self.index_node.depth)]
        return Ref(_obj=o)

    def first_segment_ref(self):
        """
        The first segment of this section-level :class:`Ref` (of its first section, for a range of sections), by address
        alone: it doesn't check which segments have text, so it costs no database access, and the segment may be empty.

        ::

            >>> Ref("Genesis 1").first_segment_ref()
            Ref("Genesis 1:1")
            >>> Ref("Berakhot 2a-3b").first_segment_ref()
            Ref("Berakhot 2a:1")

        :return: :class:`Ref`
        """
        assert self.is_section_level(), f"first_segment_ref() expects a section-level Ref, got {self.normal()}"
        return self.starting_ref().subref(1)

    def first_available_section_ref(self, vstate=None):
        """
        Returns a :class:`Ref` to the first section inside of or following this :class:`Ref` that has some content.
        Return first available segment ref is `self` is depth 1

        Returns ``None`` if self is empty and no following :class:`Ref` has content.

        :param vstate: optional pre-fetched VersionState to avoid DB calls
        :return: :class:`Ref`
        """
        if isinstance(self.index_node, JaggedArrayNode):
            r = self.padded_ref()
        elif isinstance(self.index_node, TitledTreeNode):
            if self.is_segment_level():  # dont need to use first_leaf if we're already at segment level
                r = self
            else:
                first_leaf = self.index_node.first_leaf()
                if not first_leaf:
                    return None
                try:
                    r = first_leaf.ref().padded_ref()
                except Exception:  # VirtualNodes dont have a .ref() function so fall back to VersionState
                    if self.is_book_level():
                        return self.index.versionSet().array()[0].first_section_ref()
        else:
            return None

        if r.is_book_level():
            # r is depth 1. return first segment
            r = r.subref([1])
            return r.next_segment_ref(vstate=vstate) if r.is_empty(vstate=vstate) else r
        return r.next_section_ref(vstate=vstate) if r.is_empty(vstate=vstate) else r

    # Don't store results on Ref cache - state objects change, and don't yet propogate to this Cache
    def get_state_node(self, meta=None, hint=None):
        """
        :return: :class:`sefaria.model.version_state.StateNode`
        """
        from . import version_state

        return version_state.StateNode(snode=self.index_node, meta=meta, hint=hint)

    def get_state_ja(self, lang="all", vstate=None):
        """
        :param lang: "all", "he", or "en"
        :param vstate: optional pre-fetched VersionState to avoid DB calls
        :return: :class:`sefaria.datatype.jagged_array`
        """
        if self.index_node.is_virtual:
            return None
        if vstate:
            return vstate.state_node(self.index_node).ja(lang)
        # TODO: also does not work with complex texts...
        return self.get_state_node(hint=[(lang, "availableTexts")]).ja(lang)

    def is_text_fully_available(self, lang):
        """
        :param lang: "he" or "en" -- legacy direction bucket, matching how Link.availableLangs is
            keyed elsewhere (see TextChunk._update_link_language_availability). Checked by
            direction, not real language, to stay consistent with that other write path.
        :return: True if at least one complete version of ref is available in this direction.
        """
        if self.is_section_level() or self.is_segment_level():
            # Using mongo queries to slice and merge versions
            # is much faster than actually using the Version State doc
            direction = constants.get_direction_from_legacy_lang(lang)
            text = self.text(direction=direction).text
            return bool(len(text) and all(text))
        if isinstance(self.index_node, JaggedArrayNode):
            # VersionState's availableTexts is a separate, legacy en/he-only subsystem
            sja = self.get_state_ja(lang)
            subarray = sja.subarray_with_ref(self)
            return subarray.is_full()
        # A ref to a whole branching/structural node (e.g. a named, directly
        # referenceable node covering several JaggedArrayNode leaves, like a Sifra
        # parsha) has no availableTexts JaggedArray of its own in VersionState -
        # only the rolled-up per-language completeness _aggregate_structure_state
        # computes from its leaves.
        return bool(self.get_state_node(hint=[(lang, "textComplete")]).var(lang, "textComplete"))

    def is_text_translated(self):
        """
        :return: True if at least one complete version of this :class:`Ref` is available in English.
        """
        return self.is_text_fully_available("en")

    def is_empty(self, lang=None, vstate=None):
        """
        Checks if :class:`Ref` has any corresponding data in :class:`Version` records.

        :param vstate: optional pre-fetched VersionState to avoid DB calls
        :return: Bool True is there is not text at this ref in any language
        """
        if vstate and not self.index_node.is_virtual:
            state_ja = self.get_state_ja(vstate=vstate)
            return state_ja.subarray_with_ref(self).is_empty()

        return Version._collection().count_documents(self.condition_query(lang)) == 0

    def word_count(self, lang="he"):
        try:
            return self.text(lang=lang).word_count()
        except InputError:
            lns = self.index_node.get_leaf_nodes()
            return sum([n.ref().text(lang=lang).word_count() for n in lns])

    def _iter_text_section(self, forward=True, depth_up=1, vstate=None):
        """
        Iterate forwards or backwards to the next available :class:`Ref` in a text

        :param forward: Boolean indicating direction to iterate
        :depth_up: if we want to traverse the text at a higher level than most granular. Defaults to one level above
        :param vstate: VersionState for this index. Pass this down to avoid calling expensive database lookups
        :return: :class:`Ref`
        """
        if self.index_node.depth <= depth_up:  # if there is only one level of text, don't even waste time iterating.
            return None

        # arrays are 0 based. text sections are 1 based. so shift the numbers back.
        if not forward:
            # Going backward, start from begginning of Ref
            starting_points = [s - 1 for s in self.sections[: self.index_node.depth - depth_up]]
        else:
            # Going forward start form end of Ref
            starting_points = [s - 1 for s in self.toSections[: self.index_node.depth - depth_up]]

        # start from the next one
        if len(starting_points) > 0:
            starting_points[-1] += 1 if forward else -1

        # let the counts obj calculate the correct place to go.
        if vstate:
            c = vstate.state_node(self.index_node).ja("all", "availableTexts")
        else:
            c = self.get_state_node(hint=[("all", "availableTexts")]).ja("all", "availableTexts")
        new_section = c.next_index(starting_points) if forward else c.prev_index(starting_points)

        # we are also scaling back the sections to the level ABOVE the lowest section type (eg, for bible we want chapter, not verse)
        if new_section:
            d = self._core_dict()
            d["toSections"] = d["sections"] = [(s + 1) for s in new_section[:-depth_up]]
            return Ref(_obj=d)
        return None

    def pad_to_last_segment_ref(self):
        """
        From current position in jagged array, pad :class:`Ref` so that it reaches the last segment ref
        ``self`` remains unchanged.
        E.g. for input:
            - segment ref -> unchanged
            - section ref -> last segment ref in section
            - book ref -> last segment ref in book (equivalent to :meth:`last_segment_ref`)
        :return:
        """

        ja = self.get_state_ja()

        r = self
        while not r.is_segment_level():
            sublen = ja.sub_array_length([s - 1 for s in r.toSections], until_last_nonempty=True)
            r = r.subref([sublen])

        return r

    def to(self, toref):
        """
        Return a reference that begins at this :class:`Ref`, and ends at toref

        :param toref: :class:`Ref` that denotes the end of the new ranged :class:`Ref`
        :return: :class:`Ref`
        """
        assert self.book == toref.book
        d = self._core_dict()
        d["toSections"] = toref.toSections[:]

        # pad sections and toSections so they're the same length. easier to just make them both segment level
        if len(d["sections"]) != len(d["toSections"]):
            if not self.is_segment_level():
                d["sections"] = self.first_available_section_ref().sections + [1]
            d["toSections"] = toref.pad_to_last_segment_ref().toSections

        return Ref(_obj=d)

    def subref(self, subsections):
        """
        Returns a more specific reference than the current Ref

        :param subsections: int or list - the subsections of the current Ref.
        If a section in subsections is negative, will calculate the last section for that depth. NOTE: this requires access to state_ja so this is a bit slower.
        :return: :class:`Ref`
        """
        if isinstance(subsections, int):
            subsections = [subsections]
        new_depth = len(self.sections) + len(subsections)
        assert self.index_node.depth >= new_depth, f"Tried to get subref of bottom level ref: {self.normal()}"
        assert not self.is_range(), "Tried to get subref of ranged ref"

        d = self._core_dict()

        if any(sec < 0 for sec in subsections):
            # only load state_ja when a negative index exists
            ja = self.get_state_ja()
            ja_inds = [sec - 1 for sec in self.sections + subsections]
            for i, sec in enumerate(subsections):
                if sec >= 0:
                    continue
                subsections[i] = ja.sub_array_length(ja_inds[: len(self.sections) + i]) + sec + 1
        d["sections"] += subsections
        d["toSections"] += subsections
        return Ref(_obj=d)

    def subrefs(self, length: int):
        """
        Return a list of :class:`Ref` objects one level deeper than this :class:`Ref`, from 1 to `length`.

        :param length: Number of subrefs to return

        ::

            >>> Ref("Genesis").subrefs(4)
            [Ref('Genesis 1'),
             Ref('Genesis 2'),
             Ref('Genesis 3'),
             Ref('Genesis 4')]

        :return: List of :class:`Ref`
        """
        l = []
        for i in range(length):
            l.append(self.subref(i + 1))
        return l

    def all_subrefs(self, lang="all", state_ja=None):
        """
        Return a list of all the valid :class:`Ref` objects one level deeper than this :class:`Ref`.

        ::

            >>> Ref("Genesis").all_subrefs()
            [Ref('Genesis 1'),
             Ref('Genesis 2'),
             Ref('Genesis 3'),
             Ref('Genesis 4'),
             ...]

        :return: List of :class:`Ref`
        """
        # TODO this function should take Version as optional parameter to limit the refs it returns to ones existing in that Version
        assert not self.is_range(), "Ref.all_subrefs() is not intended for use on Ranges"

        size = self.get_subrefs_count(state_ja or self.get_state_ja(lang))
        if size is None:
            size = 0
        return self.subrefs(size)

    def all_context_refs(self, include_self=True, include_book=False):
        """
        :return: a list of more general refs that contain this one - out too, and including, the book level
        """

        refs = [self] if include_self else []
        try:
            current_level = self.index_node.depth - len(self.sections)
            refs += [self.context_ref(n) for n in range(current_level + 1, self.index_node.depth + 1)]
        except AttributeError:  # If self is a Schema Node
            pass

        n = self.index_node.parent

        while n is not None:
            try:
                refs += [n.ref()]
            except AttributeError:  # Jump over VirtualNodes
                pass
            n = n.parent
        if not include_book:
            refs = refs[:-1]
        return refs

    def context_ref(self, level=1):
        """
        :param level: how many levels to 'zoom out' from the most specific possible :class:`Ref`
        :return: :class:`Ref` that is more general than this :class:`Ref`.

        ::

            >>> Ref("Genesis 4:5").context_ref(level = 1)
            Ref("Genesis 4")
            >>> Ref("Genesis 4:5").context_ref(level = 2)
            Ref("Genesis")

        If this :class:`Ref` is less specific than or equally specific to the level given, it is returned as-is.
        """
        if level == 0:
            return self

        if not self.sections and self.index_node.has_children():
            if self.index_node.has_default_child():
                return self.default_child_ref()
            return self

        if self._context is None:
            self._context = {}

        if not self._context.get(level) or not self._context[level]:
            if len(self.sections) <= self.index_node.depth - level:
                return self

            if level > self.index_node.depth:
                raise InputError(f"Call to Ref.context_ref of {level} exceeds Ref depth of {self.index_node.depth}.")
            d = self._core_dict()
            d["sections"] = d["sections"][: self.index_node.depth - level]
            d["toSections"] = d["toSections"][: self.index_node.depth - level]
            self._context[level] = Ref(_obj=d)
        return self._context[level]

    def padded_ref(self):
        """
        :return: :class:`Ref` with 1s inserted to make the :class:`Ref` specific to the section level

        ::

            >>> Ref("Genesis").padded_ref()
            Ref("Genesis 1")

        If this :class:`Ref` is already specific to the section or segment level, it is returned unchanged.

        ::

            >>> Ref("Genesis 1").padded_ref()
            Ref("Genesis 1")

        """
        if not self._padded:
            if not getattr(self, "index_node", None):
                raise Exception(f"No index_node found {vars(self)}")
            try:
                if len(self.sections) >= self.index_node.depth - 1:
                    return self
            except AttributeError:  # This is a schema node, try to get a default child
                if self.has_default_child():
                    return self.default_child_ref().padded_ref()
                if self.is_book_level():
                    raise ComplexBookLevelRefError(book_ref=self.normal())
                raise InputError("Cannot pad a schema node ref.")

            d = self._core_dict()
            if self.is_talmud():
                if len(self.sections) == 0:  # No daf specified
                    section = 3 if "Bavli" in self.index.categories and "Rif" not in self.index.categories else 1
                    d["sections"].append(section)
                    d["toSections"].append(section)
            for i in range(self.index_node.depth - len(d["sections"]) - 1):
                d["sections"].append(1)
                d["toSections"].append(1)  # TODO: is this valid in all cases?
            self._padded = Ref(_obj=d)
        return self._padded

    def first_spanned_ref(self):
        """
        Returns the first section portion of a spanning :class:`Ref`.
        Designed to cut the wasted cost of running :meth:`split_spanning_ref`

        >>> Ref("Shabbat 6b-9a").first_spanned_ref()
        Ref('Shabbat 6b')
        >>> Ref("Shabbat 6b.12-9a.7").first_spanned_ref()
        Ref('Shabbat 6b:12-47')

        :return: :py:class:`Ref`
        """
        if not self._first_spanned_ref:
            if self._spanned_refs:
                self._first_spanned_ref = self._spanned_refs[0]

            elif self.index_node.depth == 1 or not self.is_spanning():
                self._first_spanned_ref = self

            else:
                ref_depth = len(self.sections)

                d = self._core_dict()
                d["toSections"] = self.sections[0 : self.range_index() + 1]
                for i in range(self.range_index() + 1, ref_depth):
                    d["toSections"] += [self.get_state_ja().sub_array_length([s - 1 for s in d["toSections"][0:i]])]

                r = Ref(_obj=d)
                if self.range_depth() > 2:
                    self._first_spanned_ref = r.first_spanned_ref()
                else:
                    self._first_spanned_ref = r

        return self._first_spanned_ref

    def starting_refs_of_span(self, deep_range=False):
        """
            >>> Ref("Zohar 1:3b:12-3:12b:1").starting_refs_of_span()
            [Ref("Zohar 1:3b:12"),Ref("Zohar 2"),Ref("Zohar 3")]
            >>> Ref("Zohar 1:3b:12-1:4b:12").starting_refs_of_span(True)
            [Ref("Zohar 1:3b:12"),Ref("Zohar 1:4a"),Ref("Zohar 1:4b")]
            >>> Ref("Zohar 1:3b:12-1:4b:12").starting_refs_of_span(False)
            [Ref("Zohar 1:3b:12")]
            >>> Ref("Genesis 12:1-14:3").starting_refs_of_span()
            [Ref("Genesis 12:1"), Ref("Genesis 13"), Ref("Genesis 14")]

        :param deep_range: Default: False.  If True, returns list of refs at whatever level the range is.  If False, only returns refs for the 0th index, whether ranged or not.
        :return:
        """
        if not self.is_spanning():
            return self
        level = 0 if not deep_range else self.range_index()

        results = []

        start = self.sections[level]
        end = self.toSections[level] + 1
        for i, n in enumerate(range(start, end)):
            d = self._core_dict()
            if i != 0:
                d["sections"] = self.sections[0:level] + [self.sections[level] + i]
            d["toSections"] = d["sections"][:]
            results += [Ref(_obj=d)]

        return results

    def split_spanning_ref(self):
        """
        Return list of non-spanning :class:`Ref` objects which completely cover the area of this Ref

            >>> Ref("Shabbat 13b-14b").split_spanning_ref()
            [Ref("Shabbat 13b"), Ref("Shabbat 14a"), Ref("Shabbat 14b")]
            >>> Ref("Shabbat 13b:3 - 14b:3").split_spanning_ref()
            [Ref('Shabbat 13b:3-50'), Ref('Shabbat 14a'), Ref('Shabbat 14b:1-3')]

        """
        if self.index_node.depth == 1 or not self.is_spanning():
            self._spanned_refs = [self]

        else:
            start, end = self.sections[self.range_index()], self.toSections[self.range_index()]
            ref_depth = len(self.sections)
            to_ref_depth = len(self.toSections)

            refs = []
            for n in range(start, end + 1):
                d = self._core_dict()
                if n == start:
                    d["toSections"] = self.sections[0 : self.range_index() + 1]

                    for i in range(self.range_index() + 1, ref_depth):
                        d["toSections"] += [
                            self.get_state_ja().sub_array_length(
                                [s - 1 for s in d["toSections"][0:i]], until_last_nonempty=True
                            )
                        ]
                elif n == end:
                    d["sections"] = self.toSections[0 : self.range_index() + 1]
                    for _ in range(self.range_index() + 1, to_ref_depth):
                        d["sections"] += [1]
                else:
                    d["sections"] = self.sections[0 : self.range_index()] + [n]
                    d["toSections"] = self.sections[0 : self.range_index()] + [n]

                    """  If we find that we need to expand inner refs, add this arg.
                    # It will require handling on cached ref and passing on the recursive call below.
                    if expand_middle:
                        for i in range(self.range_index() + 1, ref_depth):
                            d["sections"] += [1]
                            d["toSections"] += [self.get_state_ja().sub_array_length([s - 1 for s in d["toSections"][0:i]])]
                    """

                if d["toSections"][-1]:  # to filter out, e.g. non-existant Rashi's, where the last index is 0
                    try:
                        refs.append(Ref(_obj=d))
                    except InputError:
                        pass

            if self.range_depth() == 2:
                self._spanned_refs = refs
            if self.range_depth() > 2:  # recurse
                expanded_refs = []
                for ref in refs:
                    expanded_refs.extend(ref.split_spanning_ref())
                self._spanned_refs = expanded_refs

        return self._spanned_refs

    def range_list(self):
        """
        :return: list of :class:`Ref` objects corresponding to each point in the range of this :class:`Ref`
        """
        if self._ranged_refs is None:
            if not self.is_range():
                return [self]
            results = []
            if self.is_spanning():
                for oref in self.split_spanning_ref():
                    results += (
                        oref.range_list()
                        if oref.is_range()
                        else [oref]
                        if oref.is_segment_level()
                        else oref.all_subrefs()
                    )
            else:
                # A same-parent range expands to one Ref per position. Ends beyond the cap are not real
                # text, so refuse before building any Ref objects.
                if self.toSections[-1] - self.sections[-1] + 1 > self.MAX_RANGE_LIST_SIZE:
                    raise InputError(f"{self.tref} is too large to expand into individual references.")
                for s in range(self.sections[-1], self.toSections[-1] + 1):
                    d = self._core_dict()
                    d["sections"][-1] = s
                    d["toSections"][-1] = s
                    results.append(Ref(_obj=d))

            self._ranged_refs = results
        return self._ranged_refs

    def regex(self, as_list=False, anchored=True):
        """
        :return string: for a Regular Expression which will find any refs that match this Ref exactly, or more specifically.

        E.g., "Genesis 1" yields an RE that match "Genesis 1" and "Genesis 1:3"
        """
        # TODO: move over to the regex methods of the index nodes
        patterns = []

        if self.is_range():
            if self.is_spanning():
                s_refs = self.split_spanning_ref()
                normals = []
                for s_ref in s_refs:
                    normals += [r.normal() for r in s_ref.range_list()]
            else:
                normals = [r.normal() for r in self.range_list()]

            for r in normals:
                sections = re.sub(r"^%s" % re.escape(self.book), "", r)
                patterns.append(r"%s$" % sections)  # exact match
                patterns.append(r"%s:" % sections)  # more granular, exact match followed by :
                patterns.append(r"%s \d" % sections)  # extra granularity following space
        else:
            sections = re.sub(r"^%s" % re.escape(self.book), "", self.normal())
            patterns.append(r"%s$" % sections)  # exact match
            if self.index_node.has_titled_continuation():
                patterns.append(r"{}({}).".format(sections, "|".join(self.index_node.title_separators)))
            if self.index_node.has_numeric_continuation():
                patterns.append(r"%s:" % sections)  # more granualar, exact match followed by :
                patterns.append(r"%s \d" % sections)  # extra granularity following space

        escaped_book = re.escape(self.book)
        if anchored:
            if as_list:
                return [rf"^{escaped_book}{p}" for p in patterns]
            return r"^%s(%s)" % (escaped_book, "|".join(patterns))
        if as_list:
            return [rf"{escaped_book}{p}" for p in patterns]
        return r"%s(%s)" % (escaped_book, "|".join(patterns))

    def ref_regex_query(self):
        """
        Convenience method to wrap the lines of logic used to generate a broken out list of ref queries from one regex.
        The regex in the list will naturally all be anchored.
        :return: dict of the form {"$or" [{"refs": {"$regex": r1}},{"refs": {"$regex": r2}}...]}
        """
        reg_list = self.regex(as_list=True)
        ref_clauses = [{"refs": {"$regex": r}} for r in reg_list]
        from text_model.backend import uses_postgres

        if uses_postgres("links"):
            # the same clause, carrying this Ref: Postgres finds the links through its chunks and anchors
            from text_model.repository.links import RefClause

            return RefClause({"$or": ref_clauses}, self)
        return {"$or": ref_clauses}

    def get_padded_sections(self, section_end=None):
        """
        pad sections and toSections to index_node.depth.
        In the case of toSections, pad with section_end, a placeholder for the end of the section
        """
        sections, toSections = self.sections[:], self.toSections[:]
        for _ in range(self.index_node.depth - len(sections)):
            sections += [1]
        for _ in range(self.index_node.depth - len(toSections)):
            toSections += [section_end]
        return sections, toSections

    """ Comparisons """

    def contains(self, other):
        """
        Does this Ref completely contain ``other`` Ref?
        In the case where other is less specific than self, a database lookup is required

        :param other:
        :return bool:
        """
        assert isinstance(other, Ref)
        if self.index_node != other.index_node:
            return self.index_node.is_ancestor_of(other.index_node)

        if len(self.sections) > len(other.sections):  # other is less specific than self
            if len(other.sections) == 0:  # other is a whole book
                if any(x != 1 for x in self.sections):  # self is not a whole book
                    return False  # performance optimization to avoid call to as_ranged_segment_ref
            # we need to get the true extent of other
            other = other.as_ranged_segment_ref()

        smallest_section_len = min([len(self.sections), len(other.sections)])

        # at each level of shared specificity
        for i in range(smallest_section_len):
            # If other's end is after my end, I don't contain it
            if other.toSections[i] > self.toSections[i]:
                return False

            # if other's end is before my end, I don't need to keep checking
            if other.toSections[i] < self.toSections[i]:
                break

        # at each level of shared specificity
        for i in range(smallest_section_len):
            # If other's start is before my start, I don't contain it
            if other.sections[i] < self.sections[i]:
                return False

            # If other's start is after my start, I don't need to keep checking
            if other.sections[i] > self.sections[i]:
                break

        return True

    def overlaps(self, other):
        """
        Does this Ref overlap ``other`` Ref?

        :param other: Ref
        :return bool:
        """
        assert isinstance(other, Ref)
        if self.index_node != other.index_node:
            return self.index_node.is_ancestor_of(other.index_node)

        smallest_section_len = min([len(self.sections), len(other.sections)])

        # at each level of shared specificity
        for i in range(smallest_section_len):
            # If I start after your end, we don't overlap
            if self.sections[i] > other.toSections[i]:
                return False
            # If I start before your end, we don't need to keep checking
            if self.sections[i] < other.toSections[i]:
                break

        # at each level of shared specificity
        for i in range(smallest_section_len):
            # If I end before your start, we don't overlap
            if self.toSections[i] < other.sections[i]:
                return False

            # If I end after your start, we don't need to keep checking
            if self.toSections[i] > other.sections[i]:
                break

        return True

    def precedes(self, other) -> bool:
        """
        Does this Ref completely precede ``other`` Ref?

        :param other:
        :return bool:
        """
        assert isinstance(other, Ref)
        if self.index_node != other.index_node:
            return False

        my_end = self.ending_ref()
        other_start = other.starting_ref()

        smallest_section_len = min([len(my_end.sections), len(other_start.sections)])

        # Bare book references never precede or follow
        if smallest_section_len == 0:
            return False

        # Compare all but last section
        for i in range(smallest_section_len - 1):
            if my_end.sections[i] < other_start.sections[i]:
                return True
            if my_end.sections[i] > other_start.sections[i]:
                return False

        # Compare last significant section
        if my_end.sections[smallest_section_len - 1] < other_start.sections[smallest_section_len - 1]:
            return True

        return False

    def follows(self, other) -> bool:
        """
        Does this Ref completely follow ``other`` Ref?

        :param other:
        :return bool:
        """
        assert isinstance(other, Ref)
        if self.index_node != other.index_node:
            return False

        my_start = self.starting_ref()
        other_end = other.ending_ref()

        smallest_section_len = min([len(my_start.sections), len(other_end.sections)])

        # Bare book references never precede or follow
        if smallest_section_len == 0:
            return False

        # Compare all but last section
        for i in range(smallest_section_len - 1):
            if my_start.sections[i] > other_end.sections[i]:
                return True
            if my_start.sections[i] < other_end.sections[i]:
                return False

        # Compare last significant section
        if my_start.sections[smallest_section_len - 1] > other_end.sections[smallest_section_len - 1]:
            return True

        return False

    def in_terms_of(self, other):
        """
        Returns the current reference sections in terms of another, containing reference.

        Returns an array of ordinal references, not array indexes.  (Meaning first is 1)

        Must be called on a point Reference, not a range

        ""

            >>> Ref("Genesis 6:3").in_terms_of("Genesis 6")
            [3]
            >>> Ref("Genesis 6:3").in_terms_of("Genesis")
            [6,3]
            >>> Ref("Genesis 6:3").in_terms_of("Genesis 6-7")
            [1,3]
            >>> Ref("Genesis 6:8").in_terms_of("Genesis 6:3-7:3")
            [1, 6]

        :param other: :class:`Ref`
        :return: array of indexes

        """

        # What's best behavior for these cases?
        assert isinstance(other, Ref)
        if self.index_node != other.index_node:
            return None

        if self.is_range():
            raise Exception(f"Ref.in_terms_of() called on ranged Ref: {self}")

        if not other.contains(self):
            return None

        ret = []

        if not other.is_range():
            ret = self.sections[len(other.sections) :]
        else:
            for i in range(other.range_index(), self.index_node.depth):
                ret.append(self.sections[i] + 1 - other.sections[i])
                if other.sections[i] != self.sections[i] or len(other.sections) <= i + 1:
                    ret += self.sections[i + 1 :]
                    break
        return ret

    def order_id(self):
        """
        Returns a unique id for this reference that establishes an ordering of references across the whole catalog.
        This id will change as the ordering of the categories changes, and may begin to overlap with other numbers because of those changes.
        However, at any point in time these ids will be unique across the catalog.
        Used to sort results from ElasticSearch queries

        :return string:
        """

        cats = self.index.categories[:]

        key = "/".join(cats + [self.index.title])
        try:
            base = library.category_id_dict()[key]
            if self.index.is_complex() and self.index_node.parent:
                child_order = self.index.nodes.get_child_order(self.index_node)
                base += str(format(child_order, "03")) if isinstance(child_order, int) else child_order

            res = reduce(lambda x, y: x + str(format(y, "04")), self.sections, base)
            if self.is_range():
                res = reduce(lambda x, y: x + str(format(y, "04")), self.toSections, res + "-")
            return res
        except Exception as e:
            logger.warning(f"Failed to execute order_id for {self} : {e}")
            return "Z"

    """ Methods for working with Versions and VersionSets """

    def storage_address(self, format="string"):
        """
        Return the storage location within a Version for this Ref.

        :return string or list: if format == 'string' return string where each address is separated by period else return list of addresses
        """
        address_list = ["chapter"] + self.index_node.address()[1:]
        if format == "list":
            return address_list
        return ".".join(address_list)

    def part_projection(self):
        """
        Returns the slice and storage address to return top-level sections for Versions of this ref

        Used as:

        ::

            Version().load({...},oref.part_projection())

        **Regarding projecting complex texts:**
        By specifying a projection that includes a non-existing element of our dictionary at the level of our selection,
        we cause all other elements of the dictionary to be unselected.
        A bit non-intuitive, but a huge savings of document size and time on the data transfer.
        http://stackoverflow.com/a/15798087/213042
        """
        # TODO: reimplement w/ aggregation pipeline (see above)
        # TODO: special case string 0?

        if self.index_node.is_virtual:
            return None

        projection = Version.metadata_projection()
        projection["_id"] = 0

        if not self.sections:
            # For simple texts, self.store_address() == "chapter".
            # For complex texts, it can be a deeper branch of the dictionary: "chapter.Bereshit.Torah" or similar
            projection[self.storage_address()] = 1
        else:
            projection[self.storage_address()] = {"$slice": list(self.top_level_slice())}
            if len(self.index_node.address()) > 1:
                # create dummy key at level of our selection - see above.
                dummy_limiter = ".".join(["chapter"] + self.index_node.address()[1:-1] + ["hacky_dummy_key"])
                projection[dummy_limiter] = 1

        return projection

    def top_level_slice(self):
        """
        The top-level elements of its node's content that this ref covers, as Mongo's $slice takes them.
        Only for a ref with sections.

        :return: (offset, count)
        """
        offset = self.sections[0] - 1
        count = 1 if self.range_index() > 0 else self.toSections[0] - self.sections[0] + 1
        return offset, count

    def condition_query(self, lang=None, actual_lang=None):
        """
        Return condition to select only versions with content at the location of this Ref.
        `actual_lang` is a 2 letter ISO lang code that represents the actual language of the version
        this is as opposed to `lang` which can currently only be "he" or "en"
        Usage:

        ::

            VersionSet(oref.condition_query(lang))

        Can be combined with :meth:`part_projection` to only return the content indicated by this ref:

        ::

            VersionSet(oref.condition_query(lang), proj=oref.part_projection())

        :return: dict containing a query in the format expected by VersionSet
        """
        d = {
            "title": self.index.title,
        }
        if actual_lang:
            import re as pyre  # pymongo can only encode re.compile objects, not regex or re2.

            pattern = r"^(?!.*\[[a-z]{2}\]$).*" if actual_lang in {"en", "he"} else rf"\[{actual_lang}\]$"
            d.update({"versionTitle": pyre.compile(pattern)})
        if lang:
            d.update({"language": lang})

        if self.index_node.is_virtual:
            try:
                d.update({"versionTitle": self.index_node.parent.lexicon.version_title})
            except:
                pass
            return d

        condition_addr = self.storage_address()
        if not isinstance(self.index_node, JaggedArrayNode):
            # This will also return versions with no content in this Ref location - since on the version, there is a dictionary present.
            # We could enter the dictionary and check each array, but it's not clear that it's necessary.
            d.update({condition_addr: {"$exists": True}})
        elif not self.sections:
            d.update(
                {
                    condition_addr: {
                        "$exists": True,
                        "$elemMatch": {"$nin": ["", [], 0]},
                    }  # any non-empty element will do
                }
            )
        elif not self.is_spanning():
            for s in range(len(self.sections) if not self.is_range() else len(self.sections) - 1):
                condition_addr += f".{self.sections[s] - 1}"
            if len(self.sections) == self.index_node.depth and not self.is_range():
                d.update({condition_addr: {"$exists": True, "$nin": ["", [], 0]}})
            else:
                d.update({condition_addr: {"$exists": True, "$elemMatch": {"$nin": ["", [], 0]}}})
        else:
            # TODO: If this method gets cached, then copies need to be made before the del below.
            parts = []
            refs = self.split_spanning_ref()
            for r in refs:
                q = r.condition_query()
                del q["title"]
                parts.append(q)
                d.update({"$or": parts})

        return d

    def versionset(self, lang=None):
        """
        :class:`VersionsSet` of :class:`Version` objects that have content for this Ref in lang, projected

        :param lang: "he", "en", or None
        :return: :class:`VersionSet`
        """
        return VersionSet(self.condition_query(lang), proj=self.part_projection())

    def version_list(self):
        """
        A list of available text versions metadata matching this ref.
        If this ref is book level, decorate with the first available section of content per version.

        :return list: each list element is an object with keys 'versionTitle' and 'language'
        """
        fields = Version.optional_attrs + Version.required_attrs
        fields.remove("chapter")  # not metadata
        versions = VersionSet(self.condition_query())
        version_list = []
        if self.is_book_level():
            for v in versions:
                version = {f: getattr(v, f, "") for f in fields}
                oref = v.first_section_ref() or v.get_index().nodes.first_leaf().first_section_ref()
                version["firstSectionRef"] = oref.normal()
                version_list.append(version)
            return version_list
        return [
            {f: getattr(v, f, "") for f in fields}
            for v in VersionSet(self.condition_query(), proj=dict.fromkeys(fields, 1))
        ]

    """ String Representations """

    def __str__(self):
        return self.uid()

    def __repr__(self):  # Wanted to use orig_tref, but repr can not include Unicode
        return self.__class__.__name__ + "('" + str(self.uid()) + "')"

    def he_book(self):
        return self.index_node.full_title("he")

    def _get_normal(self, lang):
        normal = self.index_node.full_title(lang)
        if not normal:
            if lang != "en":
                return self.normal()
            raise InputError("Failed to get English normal form for ref")

        if len(self.sections) == 0:
            return normal

        normal += " "

        normal += ":".join([self.normal_section(i, lang) for i in range(len(self.sections))])

        for i in range(len(self.sections)):
            if self.sections[i] != self.toSections[i]:
                normal += "-{}".format(
                    ":".join([self.normal_section(i + j, lang, "toSections") for j in range(len(self.toSections[i:]))])
                )
                break

        return normal

    def normal_sections(self, lang="en"):
        return [self.normal_section(i, lang) for i in range(len(self.sections))]

    def normal_toSections(self, lang="en"):
        return [self.normal_section(i, lang, "toSections") for i in range(len(self.toSections))]

    def normal_section(self, section_index, lang="en", attr="sections", **kwargs):
        sections = getattr(self, attr)
        assert len(sections) > section_index
        offset = self._get_offset([x - 1 for x in sections[:section_index]])
        return self.index_node.address_class(section_index).toStr(lang, sections[section_index] + offset, **kwargs)

    def normal_last_section(self, lang="en", **kwargs):
        """
        Return the display form of the last section
        Does not support ranges
        :param lang:
        :param kwargs:
            dotted=<bool> - Use dotted form for Hebrew talmud?,
            punctuation=<bool> - Use geresh for Hebrew numbers?
        :return:
        """
        assert not self.is_range()
        length = len(self.sections)
        if length == 0:
            return ""
        return self.normal_section(length - 1, lang, **kwargs)

    def he_normal(self):
        """
        :return string: Normal Hebrew string form
        """
        """
            18 June 2015: Removed the special casing for Hebrew Talmud sub daf numerals
            Previously, Talmud lines had been normalised as Arabic numerals
        """
        return self.normal("he")

    def uid(self):
        """
        To handle the fact that default nodes have the same name as their parents
        :return:
        """
        return self.normal() + ("<d>" if self.index_node.is_default() else "")

    def normal(self, lang="en") -> str:
        """
        :return string: Normal English or Hebrew string form
        """
        normal_attr = "_normal" if lang == "en" else "_he_normal"
        if not getattr(self, normal_attr, None):
            # check if the second last section has function normal_range and the ref is a range. if true, parse
            # using address_class's normal_range function.  this is necessary to return Shabbat 7a-8b as Shabbat 7-8
            if (
                len(self.sections) > 0
                and hasattr(
                    AddressType.to_class_by_address_type(self.index_node.addressTypes[len(self.sections) - 1]),
                    "normal_range",
                )
                and self.is_range()
            ):
                address_class = AddressType.to_class_by_address_type(
                    self.index_node.addressTypes[len(self.sections) - 1]
                )
                normal_form = address_class.normal_range(self, lang)
            else:
                normal_form = self._get_normal(lang)
            setattr(self, normal_attr, normal_form)
        return getattr(self, normal_attr)

    def text(self, lang=None, vtitle=None, lang_family=None, direction=None, merge_versions=None):
        """
        :param lang: real ISO language code (e.g. "en", "he", "fr") -- passed straight through to
            TextChunk as actual_lang. "en"/"he" are themselves valid ISO codes, so no legacy
            translation is needed here. If nothing at all is given (lang/vtitle/lang_family/
            direction), falls back to this ref's primary version.
        :param vtitle: optional. versionTitle to select a single version.
        :param lang_family: optional languageFamilyName, passed straight through to TextChunk.
            Rarely needed -- TextChunk derives it from `lang` automatically.
        :param direction: optional "rtl"/"ltr", passed straight through. Only required to create
            a brand-new version; existing versions resolve it automatically.
        :param merge_versions: optional. Defaults to merging across all matching versions when no
            vtitle is given, single version otherwise.
        :return: :class:`TextChunk` corresponding to this Ref
        """
        if merge_versions is None:
            merge_versions = vtitle is None
        return TextChunk(
            self, lang=lang_family, vtitle=vtitle, direction=direction, actual_lang=lang, merge_versions=merge_versions
        )

    def url(self, encode_html=True):
        """
        :param encode_html: boolean - True for encoding also HTML chars, or only our own things (like space to underscore)
        :return string: normal url form
        """
        if not self._url or not encode_html:
            url = self.normal()

            html_encoding_map = {"%": "%25", "?": "%3F", "/": "%2F", "\\": "%5C"}
            pretty_url_map = {" ": "_", ":": "."}
            replace_map = pretty_url_map if not encode_html else pretty_url_map | html_encoding_map
            for key, value in replace_map.items():
                url = url.replace(key, value)

            # Change "Mishna_Brachot_2:3" to "Mishna_Brachot.2.3", but don't run on "Mishna_Brachot"
            if len(self.sections) > 0:
                url = ".".join(url.rsplit("_", 1))

            if not encode_html:
                return url
            self._url = url
        return self._url

    def noteset(self, public=True, uid=None):
        """
        :return: :class:`NoteSet` for this Ref
        """
        from . import NoteSet

        if public and uid:
            query = {"ref": {"$regex": self.regex()}, "$or": [{"public": True}, {"owner": uid}]}
        elif public:
            query = {"ref": {"$regex": self.regex()}, "public": True}
        elif uid:
            query = {"ref": {"$regex": self.regex()}, "owner": uid}
        else:
            raise InputError("Can not get anonymous private notes")

        return NoteSet(query, sort=[("_id", -1)])

    def linkset(self):
        """
        :return: :class:`LinkSet` for this Ref
        """
        from . import LinkSet

        return LinkSet(self)

    def topiclinkset(self, with_char_level_links=False):
        from . import RefTopicLinkSet

        regex_list = self.regex(as_list=True)
        query = {"$or": [{"expandedRefs": {"$regex": r}} for r in regex_list]}
        if not with_char_level_links:
            query["charLevelData"] = {"$exists": False}
        from .topic import RefTopicLink

        if RefTopicLink._on_postgres():
            # Postgres finds the links through the Ref's chunks and anchors (text_model/repository/topics.py)
            from text_model.repository.topics import RefTopicQuery

            query = RefTopicQuery(query, self, with_char_level_links)
        return RefTopicLinkSet(query)

    def autolinker(self, **kwargs):
        """
        Returns the class best suited to perform auto linking,
        according to the "base_text_mapping" attr on the Index record.
        :return:
        """
        from sefaria.helper.link import AutoLinkerFactory

        if self.is_dependant() and getattr(self.index, "base_text_mapping", None):
            return AutoLinkerFactory.instance_factory(self.index.base_text_mapping, self, **kwargs)
        return None

    def distance(self, ref, max_dist=None):
        """

        :param ref: ref which you want to compare distance with
        :param max_dist: maximum distance beyond which the function will return -1. it's suggested you set this param b/c alternative is very slow
        :return: int: num refs between self and ref. -1 if self and ref aren't in the same index
        """
        if self.index_node != ref.index_node:
            return -1

        # convert to base 0
        sec1 = self.sections[:]
        sec2 = ref.sections[:]
        for i in range(len(sec1)):
            sec1[i] -= 1
        for i in range(len(sec2)):
            sec2[i] -= 1

        distance = self.get_state_ja().distance(sec1, sec2)
        if max_dist and distance > max_dist:
            return -1
        return distance

    def get_all_anchor_refs(self, expanded_self, document_tref_list, document_tref_expanded):
        """
        Return all refs in document_ref_list that overlap with self. These are your anchor_refs. Useful for related API.
        :param list(str): expanded_self. precalculated list of segment trefs for self
        :param list(str): document_tref_list. list of trefs to from document in which you want to find archor refs
        :param list(Ref): document_tref_expanded. unique list of trefs that results from running Ref.expand_refs(document_tref_list)
        Returns tuple(list(Ref), list(list(Ref))). returns two lists. First are the anchor_refs for self. The second is a 2D list, where the inner list represents the expanded anchor refs for the corresponding position in anchor_ref_list
        """

        # narrow down search space to avoid excissive Ref instantiation
        unique_anchor_ref_expanded_set = set(expanded_self) & set(document_tref_expanded)
        document_tref_list = [tref for tref in document_tref_list if tref.startswith(self.index.title)]

        unique_anchor_ref_expanded_list = []
        for tref in unique_anchor_ref_expanded_set:
            try:
                oref = Ref(tref)
                unique_anchor_ref_expanded_list += [oref]
            except InputError:
                continue
        document_oref_list = []
        for tref in document_tref_list:
            try:
                oref = Ref(tref)
                document_oref_list += [oref]
            except InputError:
                continue
        anchor_ref_list = list(filter(lambda document_ref: self.overlaps(document_ref), document_oref_list))
        anchor_ref_expanded_list = [
            list(
                filter(
                    lambda document_segment_ref: anchor_ref.overlaps(document_segment_ref),
                    unique_anchor_ref_expanded_list,
                )
            )
            for anchor_ref in anchor_ref_list
        ]
        return anchor_ref_list, anchor_ref_expanded_list

    @staticmethod
    def expand_refs(refs):
        """
        Expands `refs` into list of unique segment refs. Usually used to preprocess database objects that reference refs
        :param refs: list of trefs to expand
        :return: list(trefs). unique segment refs derived from `refs`
        """

        expanded_set = set()
        for tref in refs:
            try:
                oref = Ref(tref)
            except (InputError, IndexError):
                continue
            try:
                expanded_set |= {r.normal() for r in oref.all_segment_refs()}
            except InputError:
                continue
        return list(expanded_set)

    @staticmethod
    def instantiate_ref_with_legacy_parse_fallback(tref: str, fallback_to_partial_match: bool = True) -> "Ref":
        """
        Tries the following in order and returns the first that works
        - Instantiate `tref` as is
        - Use appropriate `LegacyRefParser` to parse `tref`
        - If ref has partial match and `fallback_to_partial_match`, return partially matched ref
        Can raise an `InputError`
        @param tref: textual ref to parse
        @param fallback_to_partial_match: if False, a partial match raises the `PartialRefInputError` instead
        @return: best `Ref` according to rules above
        """
        from sefaria.helper.legacy_ref import LegacyRefParserError, legacy_ref_parser_handler

        try:
            oref = Ref(tref)
            try:
                # this field can be set if a legacy parsed ref is pulled from cache
                delattr(oref, "legacy_tref")
            except AttributeError:
                pass
            return oref
        except PartialRefInputError as e:
            matched_ref = Ref(e.matched_part)
            try:
                tref = Ref.__clean_tref(tref, "he" if is_all_hebrew(tref) else "en")
                # replace input title with normalized title in case input was an alt title
                tref = tref.replace(e.matched_part, matched_ref.normal())
                legacy_ref_parser = legacy_ref_parser_handler[matched_ref.index.title]
                return legacy_ref_parser.parse(tref)
            except LegacyRefParserError:
                if not fallback_to_partial_match:
                    raise e
                return matched_ref


def _count_toc_leaves(nodes):
    """Number of text (non-category) nodes in a serialized TOC."""
    return sum(_count_toc_leaves(n["contents"]) if "contents" in n else 1 for n in nodes or [])


class Library:
    """
    Operates as a singleton, through the instance called ``library``.

    Stewards the in-memory and in-cache objects that cover the entire collection of texts.

    Exposes methods to add, remove, or register change of an index record.
    These are primarily called by the dependencies mechanism on Index Create/Update/Destroy.


    Dependencies

    Initialization of the library happens in stages
    1. On load of this file, library instance is created.
        - Terms maps created
    2. On load of full model with `from sefaria.model import *`
        - Indexes are built
    3. On load of reader/views
        - toc tree is built (categories loaded)
        - autocompleters are created


    """

    def __init__(self):
        # Timestamp when library last stored shared cache items (toc, terms, etc)
        self.last_cached = None

        self.langs = ["en", "he"]

        # Search auto-correction tables; populated by init_library_cache() where the
        # autocompleters are (the name service), empty elsewhere.
        self._top_n_grams_for_search_autocorrect = {}
        self._entity_alt_index = {}
        self._entity_owners = {}

        # Maps, keyed by language, from index key to array of titles
        self._index_title_maps = {lang: {} for lang in self.langs}

        # Maps, keyed by language, from titles to schema nodes
        self._title_node_maps = {lang: {} for lang in self.langs}

        # Lists of full titles, keys are string generated from a combination of language code and "terms".  See method `full_title_list()`
        # Contains a list of only those titles from which citations are recognized in the auto-linker. Keyed by "citing-<lang>"
        self._full_title_lists = {}

        # Lists of full titles, including simple and commentary texts, keyed by language
        self._full_title_list_jsons = {}

        # Title regex strings & objects, keys are strings generated from a combination of arguments to `all_titles_regex` and `all_titles_regex_string`
        self._title_regex_strings = {}
        self._title_regexes = {}

        # Maps, keyed by language, from term names to text refs
        self._term_ref_maps = {lang: {} for lang in self.langs}

        # Map from index title to index object
        self._index_map = {}

        # Table of Contents
        self._toc = None
        self._toc_with_authors = None
        self._toc_json = None
        self._toc_tree = None
        self._topic_toc = None
        self._topic_toc_json = None
        self._topic_toc_category_mapping = None
        self._topic_link_types = None
        self._topic_data_sources = None
        self._category_id_dict = None
        self._toc_size = 16

        # Spell Checking and Autocompleting
        self._full_auto_completer = {}
        self._lexicon_auto_completer = {}
        self._cross_lexicon_auto_completer = None

        # Term Mapping
        self._simple_term_mapping = {}
        self._full_term_mapping = {}
        self._simple_term_mapping_json = None
        self._linker_by_lang = {}

        # Topics
        self._topic_mapping = {}

        # Virtual books
        self._virtual_books = []

        # Initialization Checks
        # These values are set to True once their initialization is complete
        self._toc_tree_is_ready = False
        self._full_auto_completer_is_ready = False
        self._lexicon_auto_completer_is_ready = False
        self._cross_lexicon_auto_completer_is_ready = False

        if not hasattr(sys, "_doc_build"):  # Can't build cache without DB
            self._register_gen_cache()  # must run before any getter below, since they read through it
            self.get_simple_term_mapping()  # this will implicitly call self.build_term_mappings() but also make sure its cached.

    def _register_gen_cache(self):
        """
        One GenCache registration per tracked object. Shared-cache-backed objects refresh from
        the shared cache first and rebuild only if it's empty; the rest rebuild from Mongo.
        """
        self._shared_cache_objects = {
            # GenCache key: (instance attribute, shared cache key, build function)
            "toc": ("_toc", "toc", lambda: self.get_toc_tree().get_serialized_toc()),
            "toc_with_authors": (
                "_toc_with_authors",
                "toc_with_authors",
                lambda: self.get_toc_tree().get_serialized_toc_with_authors(),
            ),
            "toc_json": ("_toc_json", "toc_json", lambda: json.dumps(self.get_toc(), ensure_ascii=False)),
            "topic_toc": ("_topic_toc", "topic_toc", self._build_topic_toc),
            "topic_toc_json": (
                "_topic_toc_json",
                "topic_toc_json",
                lambda: json.dumps(self.get_topic_toc(), ensure_ascii=False),
            ),
            "topic_toc_category_mapping": (
                "_topic_toc_category_mapping",
                "topic_toc_category_mapping",
                self._build_topic_toc_category_mapping,
            ),
            "term_mapping": ("_simple_term_mapping", "term_mapping", self._build_simple_term_mapping),
            "term_mapping_json": (
                "_simple_term_mapping_json",
                "term_mapping_json",
                lambda: json.dumps(self.get_simple_term_mapping(), ensure_ascii=False),
            ),
            "virtual_books": ("_virtual_books", "virtualBooks", self.build_virtual_books),
        }
        # Checks run on a freshly built value before it is stored; one that raises keeps the old value.
        self._shared_cache_validators = {
            "toc": self._check_toc_plausible,
            "toc_with_authors": self._check_toc_plausible,
        }
        for key in self._shared_cache_objects:
            gen_cache.register(key, lambda key=key: self._refresh_shared_cache_object(key))
        gen_cache.register("toc_tree", self._refresh_toc_tree)
        gen_cache.register("topic_mapping", self._build_topic_mapping)
        gen_cache.register("index_map", self._refresh_index_maps)
        gen_cache.register("full_auto_completer", self.build_full_auto_completer)
        gen_cache.register("lexicon_auto_completer", self.build_lexicon_auto_completers)
        gen_cache.register("cross_lexicon_auto_completer", self.build_cross_lexicon_auto_completer)
        for lang in self.langs:
            gen_cache.register(f"books_{lang}", lambda lang=lang: self._refresh_text_titles_json(lang))
            gen_cache.register(f"linker_resolver:{lang}", lambda lang=lang: self.rebuild_linker_resolvers((lang,)))

    def _build_shared_cache_object(self, key, fail_open=False):
        """Builds a shared-cache-backed object from Mongo and stores it locally and in the shared cache."""
        attr, scache_key, build_fn = self._shared_cache_objects[key]
        value = build_fn()
        validate = self._shared_cache_validators.get(key)
        if validate:
            validate(key, value)
        setattr(self, attr, value)
        self._store_in_shared_cache({scache_key: value}, fail_open)
        return value

    # Backstop: a TOC with fewer leaves than this fraction of Mongo's Index count is not published.
    TOC_MIN_FRACTION_OF_INDEXES = 0.8

    def _check_toc_plausible(self, key, toc):
        """
        Raises BuildDegradationError rather than let a truncated TOC replace the shared one (every
        peer, and the data.<last_cached>.js bundle Cloudflare caches for a year, would inherit it).
        Compares against Mongo, not process memory, which is what may be half-built.
        """
        leaves = _count_toc_leaves(toc)
        index_count = db.index.estimated_document_count()
        if index_count and leaves < self.TOC_MIN_FRACTION_OF_INDEXES * index_count:
            logger.error(
                "Refusing to publish truncated %s: %d leaves for %d Index records in Mongo", key, leaves, index_count
            )
            raise BuildDegradationError(f"{key} has {leaves} leaves but Mongo has {index_count} Index records")

    def _store_in_shared_cache(self, items, fail_open):
        """
        fail_open logs a failed write instead of raising. Only refreshes may pass it: on a write
        path, peers would read the stale shared value once the bump reaches them.
        """
        try:
            for scache_key, value in items.items():
                scache.set_shared_cache_elem(scache_key, value)
            self.set_last_cached_time()
        except Exception:
            if not fail_open:
                raise
            logger.error("Shared cache unreachable writing %s; serving the local build only", list(items))

    def _refresh_shared_cache_object(self, key):
        """refresh_fn for a shared-cache-backed object: use the shared cache if a peer already filled it."""
        attr, scache_key, _ = self._shared_cache_objects[key]
        value = scache.get_shared_cache_elem_or_none(scache_key)
        if not value:
            return self._build_shared_cache_object(key, fail_open=True)
        setattr(self, attr, value)
        return value

    def _rebuild_shared_cache_object(self, key):
        """rebuild=True path: rebuild from Mongo and publish to peers. Raises if the shared cache is unreachable."""
        return gen_cache.publish(key, self._build_shared_cache_object(key))

    def _refresh_index_maps(self):
        """refresh_fn for "index_map": rebuild the maps and everything derived from them."""
        self._build_index_maps()
        self._reset_index_derivative_objects()
        Ref.clear_cache()

    def _build_index_maps(self):
        """
        Build index and title node dicts in an efficient way
        """

        # On the method rather than its callers because the most important caller is the
        # import of sefaria/model/__init__.py, which runs while reader/startup.py is still
        # executing its own imports — before it can open the "startup" pathway. Unwrapped,
        # these error-level skips are recorded and then cleared by that pathway's reset.
        with build_pathway("_build_index_maps"):
            # self._index_title_commentary_maps if index_object.is_commentary() else self._index_title_maps
            # simple texts
            # Build the map record-by-record so one corrupt Index logs and is skipped rather than
            # aborting the whole rebuild. TWO guards, covering two different failures: the
            # with_skip_guard() call guards CONSTRUCTING each Index (a bad `schema` or missing
            # `categories` raises inside IndexSet's own materialization, before this loop body ever
            # runs), and the inner `with` guards USING it (.title/.nodes raising).
            # Build into locals and swap at the end: other threads read these maps without a lock
            # (e.g. TocTree via all_index_records), so they must never see them emptied or half-filled.
            index_map = {}
            for i in IndexSet().with_skip_guard(
                skip_bad_record, "reset_cache,startup", "_build_index_maps index record", level="error"
            ):
                with skip_bad_record(
                    "reset_cache,startup",
                    "_build_index_maps index record",
                    record=getattr(i, "_id", None),
                    level="error",
                ):
                    if i.nodes:
                        index_map[i.title] = i
            forest = [i.nodes for i in list(index_map.values())]
            title_node_maps = {lang: {} for lang in self.langs}
            index_title_maps = {lang: {} for lang in self.langs}

            for tree in forest:
                # IndexSchemaError is a subclass of InputError, so the guard's BAD_RECORD_EXCEPTIONS
                # catches it too; isolate a corrupt node to this tree instead of aborting the rebuild.
                with skip_bad_record(
                    "reset_cache,startup",
                    "_build_index_maps title dict",
                    record=getattr(tree, "key", None),
                    level="error",
                ):
                    for lang in self.langs:
                        tree_titles = tree.title_dict(lang)
                        index_title_maps[lang][tree.key] = list(tree_titles.keys())
                        title_node_maps[lang].update(tree_titles)

            self._index_map = index_map
            self._title_node_maps = title_node_maps
            self._index_title_maps = index_title_maps

    def autocorrect_query(self, query):
        """See sefaria.helper.top_n_grams_for_search_autocorrect.autocorrect_query."""
        from sefaria.helper.top_n_grams_for_search_autocorrect import autocorrect_query

        return autocorrect_query(
            query, self._top_n_grams_for_search_autocorrect, self._entity_alt_index, self._entity_owners
        )

    def _reset_index_derivative_objects(self, include_auto_complete=False):
        """
        Resets the objects which are derivatives of the index
        """
        self._full_title_lists = {}
        self._full_title_list_jsons = {}
        self._title_regex_strings = {}
        self._title_regexes = {}
        # TOC is handled separately since it can be edited in place

    def rebuild(self, include_toc=False, include_auto_complete=False):
        with build_pathway("rebuild"):
            self.get_simple_term_mapping_json(rebuild=True)
            self.get_topic_mapping(rebuild=True)
            self._build_index_maps()
            gen_cache.mark_fresh("index_map")
            self._full_title_lists = {}
            self._full_title_list_jsons = {}
            self.reset_text_titles_cache()
            self._title_regex_strings = {}
            self._title_regexes = {}
            Ref.clear_cache()
            gen_cache.invalidate("websites_data")
            if include_toc:
                self.rebuild_toc()

    def rebuild_toc(self, skip_toc_tree=False):
        """
        Rebuilds the TocTree representation at startup time upon load of the Library class singleton.
        The ToC is a tree of nodes that represents the ToC as seen on the Sefaria homepage.
        This function also builds other critical data structures, such as the topics ToC.
        While building these ToC data structures, this function also builds the equivalent JSON structures
        as an API optimization.

        :param skip_toc_tree: Boolean
        """
        with build_pathway("rebuild_toc"):
            if not skip_toc_tree:
                self._toc_tree = self.get_toc_tree(rebuild=True)
            # Each rebuild below overwrites its shared value only once the new one is built and
            # validated, so nothing is deleted up front: a refused TOC must leave the old copies in place.
            self._toc = self.get_toc(rebuild=True)
            self._toc_with_authors = self.get_toc_with_authors(rebuild=True)
            self._toc_json = self.get_toc_json(rebuild=True)
            self._topic_toc = self.get_topic_toc(rebuild=True)
            self._topic_toc_json = self.get_topic_toc_json(rebuild=True)
            self._topic_toc_category_mapping = self.get_topic_toc_category_mapping(rebuild=True)
            self._category_id_dict = None
            scache.delete_template_cache("texts_list")
            scache.delete_template_cache("texts_dashboard")
            self._full_title_list_jsons = {}

    def init_shared_cache(self, rebuild=False):
        # Wrapped whole, not per getter: one logical build, so one summary.
        with build_pathway("init_shared_cache"):
            self._init_shared_cache(rebuild=rebuild)

    def _init_shared_cache(self, rebuild=False):
        from sefaria.helper.text import get_parasha_ref_set, get_talmud_perek_ref_set

        self.get_toc(rebuild=rebuild)
        self.get_toc_with_authors(rebuild=rebuild)
        self.get_toc_json(rebuild=rebuild)
        self.get_topic_mapping(rebuild=rebuild)
        self.get_topic_toc(rebuild=rebuild)
        self.get_topic_toc_json(rebuild=rebuild)
        self.get_topic_toc_category_mapping(rebuild=rebuild)
        self.get_text_titles_json(rebuild=rebuild)
        self.get_simple_term_mapping(rebuild=rebuild)
        self.get_simple_term_mapping_json(rebuild=rebuild)
        self.get_virtual_books(rebuild=rebuild)

        # functions backed by lru cache
        if rebuild:
            get_talmud_perek_ref_set.cache_clear()
            get_parasha_ref_set.cache_clear()
        get_talmud_perek_ref_set()
        get_parasha_ref_set()

        if rebuild:
            scache.delete_shared_cache_elem("regenerating")

    def get_last_cached_time(self):
        if not self.last_cached:
            self.last_cached = scache.get_shared_cache_elem("last_cached")
        if not self.last_cached:
            self.set_last_cached_time()
        return self.last_cached

    def set_last_cached_time(self):
        self.last_cached = (
            time.time()
        )  # just use the unix timestamp, we dont need any fancy timezone faffing, just objective point in time.
        scache.set_shared_cache_elem("last_cached", self.last_cached)

    def get_toc(self, rebuild=False, serialization_options=None):
        """
        Returns the ToC Tree from the cache, DB or by generating it, as needed.
        """
        default_serialization_options = TocSerializationOptions(
            include_first_section=False,
            include_flags=False,
            include_base_texts=True,
            include_authors=False,
        )
        serialization_options = serialization_options or default_serialization_options
        if serialization_options != default_serialization_options:
            if rebuild:
                self.get_toc_tree(rebuild=True)
            return self.get_toc_tree().get_serialized_toc(serialization_options=serialization_options)
        if rebuild:
            return self._rebuild_shared_cache_object("toc")
        return gen_cache.get("toc")

    def get_toc_with_authors(self, rebuild=False):
        if rebuild:
            return self._rebuild_shared_cache_object("toc_with_authors")
        return gen_cache.get("toc_with_authors")

    def get_toc_json(self, rebuild=False):
        """
        Returns as JSON representation of the ToC. This is generated on Library start up as an
        optimization for the API, to allow retrieval of the data with a single call.
        """
        if rebuild:
            return self._rebuild_shared_cache_object("toc_json")
        return gen_cache.get("toc_json")

    def _refresh_toc_tree(self, mobile=False):
        from sefaria.model.category import TocTree

        with build_pathway("get_toc_tree"):
            self._toc_tree = TocTree(self, mobile=mobile)
        self._toc_tree_is_ready = True
        return self._toc_tree

    def get_toc_tree(self, rebuild=False, mobile=False):
        """
        :param mobile: (Aug 30, 2021) Added as a patch after navigation redesign launch. Currently only adds
        'firstSection' to toc for mobile export. This field is no longer required on prod but is still required
        on mobile until the navigation redesign happens there.
        """
        if rebuild:
            return gen_cache.publish("toc_tree", self._refresh_toc_tree(mobile=mobile))
        return gen_cache.get("toc_tree")

    def _build_topic_toc(self):
        with build_pathway("get_topic_toc"):
            return self.get_topic_toc_json_recursive()

    def get_topic_toc(self, rebuild=False):
        """
        Returns dictionary representation of Topics ToC.
        """
        if rebuild:
            return self._rebuild_shared_cache_object("topic_toc")
        return gen_cache.get("topic_toc")

    def get_topic_toc_json(self, rebuild=False):
        """
        Returns JSON representation of Topics ToC.
        :param rebuild: Boolean
        """
        if rebuild:
            return self._rebuild_shared_cache_object("topic_toc_json")
        return gen_cache.get("topic_toc_json")

    def get_topic_toc_json_recursive(self, topic=None, explored=None, with_descriptions=False):
        """
        Returns JSON representation of Topics ToC
        :param topic: Topic
        :param explored: Set
        :param with_descriptions: Boolean
        """
        from .topic import IntraTopicLinkSet, Topic, TopicSet

        explored = explored or set()
        unexplored_top_level = False  # example would be the first case of 'Holidays' encountered as it is top level,
        # this variable will allow us to force all top level categories to have children
        if topic is None:
            ts = TopicSet({"isTopLevelDisplay": True}).with_skip_guard(
                skip_bad_record, "reset_toc,startup", "get_topic_toc_json_recursive top-level topic"
            )
            children = []
            for t in ts:
                with skip_bad_record(
                    "reset_toc,startup", "get_topic_toc_json_recursive top-level topic", record=getattr(t, "_id", None)
                ):
                    children.append(t.slug)
            topic_json = {}
        else:
            children = (
                []
                if topic.slug in explored
                else [l.fromTopic for l in IntraTopicLinkSet({"linkType": "displays-under", "toTopic": topic.slug})]
            )
            topic_json = topic.contents(
                minify=True,
                children=children,
                with_html=True,
                min_sources_for_display=constants.MIN_SOURCES_FOR_TOPIC_DISPLAY,
                textual_only_for_display=True,
            )
            unexplored_top_level = (
                getattr(topic, "isTopLevelDisplay", False) and getattr(topic, "slug", None) not in explored
            )
            explored.add(topic.slug)
        if len(children) > 0 or topic is None or unexplored_top_level:
            # make sure root gets children no matter what and make sure that unexplored top-level topics get children no matter what
            topic_json["children"] = []
        for child in children:
            child_topic = Topic().load({"slug": child})
            if child_topic is None:
                logger.warning(f"While building topic TOC, encountered non-existant topic slug: {child}")
                continue
            # One corrupt child topic (e.g. missing title_group) must not abort the whole TOC build.
            with skip_bad_record("reset_toc,startup", "topic TOC child", record=child):
                topic_json["children"] += [self.get_topic_toc_json_recursive(child_topic, explored, with_descriptions)]
        if len(children) > 0:
            # A child topic missing 'displayOrder' must not abort startup; treat it as 0.
            topic_json["children"].sort(key=lambda x: x.get("displayOrder", 0))
        if topic is None:
            return topic_json["children"]
        return topic_json

    def build_topic_toc_category_mapping(self) -> dict:
        """
        Maps every slug in topic toc to its parent slug. This is usually the top level category, but in
        the case of laws it is the second-level category
        """
        topic_toc_category_mapping = {}
        topic_toc = self.get_topic_toc()
        discovered_slugs = set()
        topic_stack = list(topic_toc)
        while len(topic_stack) > 0:
            curr_topic = topic_stack.pop()
            # A topic-toc node missing 'slug' must not abort the mapping build.
            curr_slug = curr_topic.get("slug")
            if curr_slug is None:
                log_skip(
                    logger,
                    "reset_toc,startup",
                    "build_topic_toc_category_mapping",
                    "skipping topic-toc node with no slug.",
                )
                continue
            if curr_slug in discovered_slugs:
                continue
            discovered_slugs.add(curr_slug)
            for child_topic in curr_topic.get("children", []):
                topic_stack += [child_topic]
                child_slug = child_topic.get("slug")
                if child_slug is None:
                    log_skip(
                        logger,
                        "reset_toc,startup",
                        "build_topic_toc_category_mapping",
                        f"child of '{curr_slug}' has no slug; skipping mapping entry.",
                    )
                    continue
                topic_toc_category_mapping[child_slug] = curr_slug
        return topic_toc_category_mapping

    def _build_topic_toc_category_mapping(self):
        with build_pathway("get_topic_toc_category_mapping"):
            return self.build_topic_toc_category_mapping()

    def get_topic_toc_category_mapping(self, rebuild=False) -> dict:
        """
        Returns the category mapping as a dictionary for the topics ToC. Loads on Library startup.
        :param rebuild: Boolean
        """
        if rebuild:
            return self._rebuild_shared_cache_object("topic_toc_category_mapping")
        return gen_cache.get("topic_toc_category_mapping")

    def get_search_filter_toc(self):
        """
        Returns TOC, modified  according to `Category.searchRoot` flags to correspond to the filters
        """
        from sefaria.model.category import CategorySet, TocCategory, TocTree

        toctree = TocTree(self)  # Don't use the cached one.  We're going to rejigger it.
        root = toctree.get_root()
        toc_roots = [x.lastPath for x in sorted(library.get_top_categories(full_records=True), key=lambda x: x.order)]
        reroots = CategorySet({"searchRoot": {"$exists": True}})

        # Get all the unique new roots, create nodes for them, and attach them to the tree
        new_root_titles = list({c.searchRoot for c in reroots})

        def root_title_sorter(t):
            # .split() to remove " Commentary"
            sort_key = t.split()[0]
            try:
                return toc_roots.index(sort_key)
            except ValueError:
                return 10000

        new_root_titles.sort(key=root_title_sorter)
        new_roots = {}
        for t in new_root_titles:
            tc = TocCategory()
            tc.add_title(t, "en", primary=True)
            tc.add_title(Term.normalize(t, "he"), "he", primary=True)
            tc.append_to(root)
            new_roots[t] = tc

        # Re-parent all of the nodes with "searchRoot"
        for cat in reroots:
            tocnode = toctree.lookup(cat.path)
            tocnode.detach()
            tocnode.append_to(new_roots[cat.searchRoot])

        # TODO: return 'thin' param when search toc is retired.
        return [c.serialize(thin=True) for c in root.children]

    def get_topic_link_type(self, link_type):
        """
        Returns a TopicLinkType with a slug of link_type (parameter) if not already present
        :param link_type: String
        """
        from .topic import TopicLinkTypeSet

        if not self._topic_link_types:
            # pre-populate topic link types
            self._topic_link_types = {link_type.slug: link_type for link_type in TopicLinkTypeSet()}
        return self._topic_link_types.get(link_type, None)

    def get_topic_data_source(self, data_source):
        """
        Returns a TopicDataSource with the data_source (parameter) slug if not already present
        :param data_source: String
        """
        from .topic import TopicDataSourceSet

        if not self._topic_data_sources:
            # pre-populate topic data sources
            self._topic_data_sources = {data_source.slug: data_source for data_source in TopicDataSourceSet()}
        return self._topic_data_sources.get(data_source, None)

    def get_collections_in_library(self):
        """
        Calls itself on the _toc_tree attribute to get all the collections in the Library upon
        loading.
        """
        return self._toc_tree.get_collections_in_library()

    def build_full_auto_completer(self):
        """
        Builds full auto completer across people, topics, categories, parasha, users, and collections
        for each of the languages in the library.
        Sets internal boolean to True upon successful completion to indicate auto completer is ready.
        No-op when DISABLE_AUTOCOMPLETER is set: this process neither builds nor serves
        completers; the name service owns completion traffic when deployed.
        """
        if DISABLE_AUTOCOMPLETER:
            logger.warning("DISABLE_AUTOCOMPLETER is set; skipping full auto completer build.")
            return
        from .autospell import AutoCompleter

        with build_pathway("build_full_auto_completer"):
            self._full_auto_completer = {
                lang: AutoCompleter(
                    lang,
                    library,
                    include_topics=True,
                    include_categories=True,
                    include_parasha=False,
                    include_users=True,
                    include_collections=True,
                )
                for lang in self.langs
            }

            for lang in self.langs:
                self._full_auto_completer[lang].set_other_lang_ac(
                    self._full_auto_completer["he" if lang == "en" else "en"]
                )
            self._full_auto_completer_is_ready = True

    def build_lexicon_auto_completers(self):
        """
        Sets lexicon autocompleter for each lexicon in LexiconSet using a LexiconTrie
        Sets internal boolean to True upon successful completion to indicate auto completer is ready.
        No-op when DISABLE_AUTOCOMPLETER is set: this process neither builds nor serves
        completers; the name service owns completion traffic when deployed.
        """
        if DISABLE_AUTOCOMPLETER:
            logger.warning("DISABLE_AUTOCOMPLETER is set; skipping lexicon auto completer build.")
            return
        from .autospell import LexiconTrie
        from .lexicon import LexiconSet

        with build_pathway("build_lexicon_auto_completers"):
            self._lexicon_auto_completer = {
                lexicon.name: LexiconTrie(lexicon.name) for lexicon in LexiconSet({"should_autocomplete": True})
            }
            self._lexicon_auto_completer_is_ready = True

    def build_cross_lexicon_auto_completer(self):
        """
        Builds the cross lexicon auto completer excluding titles
        Sets internal boolean to True upon successful completion to indicate auto completer is ready.
        No-op when DISABLE_AUTOCOMPLETER is set: this process neither builds nor serves
        completers; the name service owns completion traffic when deployed.
        """
        if DISABLE_AUTOCOMPLETER:
            logger.warning("DISABLE_AUTOCOMPLETER is set; skipping cross lexicon auto completer build.")
            return
        from .autospell import AutoCompleter

        with build_pathway("build_cross_lexicon_auto_completer"):
            self._cross_lexicon_auto_completer = AutoCompleter(
                "he", library, include_titles=False, include_lexicons=True
            )
            self._cross_lexicon_auto_completer_is_ready = True

    def build_search_autocorrect_tables(self):
        """Downloads the corpus table the CronJob built and builds the entity title index."""
        if DISABLE_AUTOCOMPLETER:
            logger.warning("DISABLE_AUTOCOMPLETER is set; skipping search autocorrect tables.")
            return
        from sefaria.helper.entity_alt_index import build_entity_alt_trie
        from sefaria.helper.top_n_grams_for_search_autocorrect import load_top_n_grams

        with build_pathway("build_search_autocorrect_tables"):
            self._top_n_grams_for_search_autocorrect = load_top_n_grams()
            self._entity_alt_index, self._entity_owners = build_entity_alt_trie()

    def cross_lexicon_auto_completer(self):
        """
        Returns the cross lexicon auto completer. If the auto completer was not initially loaded,
        it rebuilds before returning, emitting warnings to the logger.
        """
        gen_cache.get("cross_lexicon_auto_completer")
        if self._cross_lexicon_auto_completer is None:
            if DISABLE_AUTOCOMPLETER:
                raise RuntimeError(
                    "The autocompleter is disabled on this server (DISABLE_AUTOCOMPLETER). Completion endpoints are served by the name service when deployed (helm nameService.enabled / create-cauldron.sh -N)."
                )
            logger.warning("Failed to load cross lexicon auto completer, rebuilding.")
            self.build_cross_lexicon_auto_completer()  # I worry that these could pile up.
            logger.warning("Built cross lexicon auto completer.")
        return self._cross_lexicon_auto_completer

    def lexicon_auto_completer(self, lexicon):
        """
        Returns the value of the lexicon auto completer map given a lexicon key. If the key
        is not present, it assumes the need to rebuild the lexicon_auto_completer and calls the build
        function with appropriate logger warnings before returning the desired result

        :param lexicon: String
        """
        gen_cache.get("lexicon_auto_completer")
        try:
            return self._lexicon_auto_completer[lexicon]
        except KeyError:
            if self._lexicon_auto_completer_is_ready:
                # The tries are built; this key is simply not a lexicon.  Rebuilding
                # would let any request with a bogus lexicon name trigger a
                # multi-minute build.
                raise InputError(f"There is no lexicon autocompleter for {lexicon}.")
            if DISABLE_AUTOCOMPLETER:
                raise RuntimeError(
                    "The autocompleter is disabled on this server (DISABLE_AUTOCOMPLETER). Completion endpoints are served by the name service when deployed (helm nameService.enabled / create-cauldron.sh -N)."
                )
            logger.warning(f"Failed to load {lexicon} auto completer, rebuilding.")
            self.build_lexicon_auto_completers()  # I worry that these could pile up.
            logger.warning(f"Built {lexicon} auto completer.")
            return self._lexicon_auto_completer[lexicon]

    def full_auto_completer(self, lang):
        gen_cache.get("full_auto_completer")
        try:
            return self._full_auto_completer[lang]
        except KeyError:
            if DISABLE_AUTOCOMPLETER:
                raise RuntimeError(
                    "The autocompleter is disabled on this server (DISABLE_AUTOCOMPLETER). Completion endpoints are served by the name service when deployed (helm nameService.enabled / create-cauldron.sh -N)."
                )
            logger.warning(f"Failed to load full {lang} auto completer, rebuilding.")
            self.build_full_auto_completer()  # I worry that these could pile up.
            logger.warning(f"Built full {lang} auto completer.")
            return self._full_auto_completer[lang]

    def recount_index_in_toc(self, indx, skip_toc_refresh=False):
        self.get_toc_tree().update_title(indx, recount=True)

        if not skip_toc_refresh:
            # `rebuild_toc(skip_toc_tree=True)` re-serializes the full ToC and rebuilds
            # the topic ToC from MongoDB. Callers doing a batch of edits can pass
            # skip_toc_refresh=True and trigger a single `library.rebuild_toc()` at the
            # end of the batch instead of paying that cost per index. That rebuild also
            # publishes the ToC tree, so peers aren't told to rebuild theirs per index either.
            gen_cache.mark_fresh("toc_tree")
            self.rebuild_toc(skip_toc_tree=True)

    def delete_category_from_toc(self, category):
        toc_node = self.get_toc_tree().lookup(category.path)
        if toc_node:
            self.get_toc_tree().remove_category(toc_node)
            gen_cache.mark_fresh("toc_tree")

    def delete_index_from_toc(self, indx):
        """
        :param indx: The Index object.
        """
        toc_node = self.get_toc_tree().lookup(indx.categories, indx.title)
        if toc_node:
            self.get_toc_tree().remove_index(toc_node)
            gen_cache.mark_fresh("toc_tree")

        self.rebuild_toc(skip_toc_tree=True)

    def update_index_in_toc(self, indx, old_ref=None):
        """
        :param indx: The Index object.
        :param old_ref:
        :return:
        """
        if self.get_toc_tree().update_title(indx, old_ref=old_ref, recount=False) is False:
            # This process's tree is missing the index's category: rebuild the tree from Mongo
            # (which picks up the category and this index) and publish it, instead of crashing
            # after the index was already saved.
            self.rebuild_toc()
            return
        gen_cache.mark_fresh("toc_tree")

        self.rebuild_toc(skip_toc_tree=True)

    def get_index(self, bookname):
        """
        Factory - returns a :class:`Index` object that has the given bookname

        :param string bookname: Name of the book.
        :return:
        """
        # look for result in indices cache
        if not bookname:
            raise BookNameError("No book provided.")

        gen_cache.get("index_map")
        indx = self._index_map.get(bookname)
        if not indx:
            bookname = (bookname[0].upper() + bookname[1:]).replace("_", " ")  # TODO: factor out method

            # TODO: cache
            lang = "he" if has_hebrew(bookname) else "en"
            node = self._title_node_maps[lang].get(bookname)
            if node:
                indx = node.index

            if not indx:
                raise BookNameError(f"No book named '{bookname}'.")

            self._index_map[bookname] = indx

        return indx

    def add_index_record_to_cache(self, index_object=None, rebuild=True):
        """
        Update library title dictionaries and caches with information from provided index.
        :param index_object: Index record
        :param rebuild: Perform a rebuild of derivative objects afterwards?  False only in cases of batch update.
        :return:
        """
        assert index_object, "Library.add_index_record_to_cache called without index"

        self._index_map[index_object.title] = index_object
        try:
            for lang in self.langs:
                title_dict = index_object.nodes.title_dict(lang)
                self._index_title_maps[lang][index_object.title] = list(title_dict.keys())
                self._title_node_maps[lang].update(title_dict)
        except IndexSchemaError as e:
            logger.error(f"Error in generating title node dictionary: {e}")

        if rebuild:
            self._reset_index_derivative_objects()
            gen_cache.mark_fresh("index_map")

    def remove_index_record_from_cache(self, index_object=None, old_title=None, rebuild=True):
        """
        Update provided index from library title dictionaries and caches
        :param index_object: The Index object to remove, or its title.
        :param old_title: In the case of a title change - the old title of the Index record
        :param rebuild: Perform a rebuild of derivative objects afterwards?
        :return:
        """

        index_object_title = (
            old_title if old_title else (index_object.title if isinstance(index_object, Index) else index_object)
        )
        Ref.remove_index_from_cache(index_object_title)

        for lang in self.langs:
            simple_titles = self._index_title_maps[lang].get(index_object_title)
            if simple_titles:
                for key in simple_titles:
                    try:
                        del self._title_node_maps[lang][key]
                    except KeyError:
                        logger.warning(
                            f"Tried to delete non-existent title '{key}' of index record '{index_object_title}' from title-node map"
                        )
                    try:
                        del self._index_map[key]
                    except KeyError:
                        pass
                del self._index_title_maps[lang][index_object_title]
            else:
                logger.warning(
                    f"Failed to remove '{index_object_title}' from {lang} index-title and title-node cache: nothing to remove"
                )
                return

        if rebuild:
            self._reset_index_derivative_objects()
            gen_cache.mark_fresh("index_map")

    def refresh_index_record_in_cache(self, index_object, old_title=None):
        """
        Update library title dictionaries and caches for provided index
        :param index_object: The Index object to refresh, or its title.
        :param old_title: In the case of a title change - the old title of the Index record
        :return:
        """
        index_object_title = index_object.title if isinstance(index_object, Index) else index_object
        self.remove_index_record_from_cache(index_object, old_title=old_title, rebuild=False)
        new_index = Index().load({"title": index_object_title})
        assert new_index, f"No Index record found for {index_object.__class__.__name__}: {index_object_title}"
        self.add_index_record_to_cache(new_index, rebuild=True)

    def refresh_non_unique_term_in_cache(self, slug: str):
        """
        Drop `slug` from NonUniqueTerm's process-level `.init()` cache so the next lookup
        re-reads it from Mongo -- otherwise an edit (e.g. via the linker editor) stays
        invisible to this process, including on a RefResolver rebuild.
        """
        from sefaria.model.schema import NonUniqueTerm

        NonUniqueTerm._init_cache.pop(slug, None)
        gen_cache.invalidate(NonUniqueTerm.gen_cache_key(slug))

    # TODO: the for_js path here does not appear to be in use.
    # TODO: Rename, as method not gauraunteed to return all titles
    def all_titles_regex_string(self, lang="en", with_terms=False, citing_only=False):  # , for_js=False):
        """
        :param lang: "en" or "he"
        :param with_terms: Include terms in regex.  (Will have no effect if citing_only is True)
        :param citing_only: Match only those texts which have is_cited set to True
        :param for_js:
        :return:
        """
        key = lang
        if citing_only:
            key += "_citations"
        elif with_terms:
            key += "_terms"
        re_string = self._title_regex_strings.get(key)
        if not re_string:
            re_string = ""
            if citing_only:
                simple_books = list(map(re.escape, self.citing_title_list(lang)))
            else:
                simple_books = list(map(re.escape, self.full_title_list(lang, with_terms=with_terms)))
            simple_book_part = r"|".join(sorted(simple_books, key=len, reverse=True))  # Match longer titles first

            # re_string += ur'(?:^|[ ([{>,-]+)' if for_js else u''  # Why don't we check for word boundaries internally as well?
            # re_string += ur'(?:\u05d5?(?:\u05d1|\u05de|\u05dc|\u05e9|\u05d8|\u05d8\u05e9)?)' if for_js and lang == "he" else u'' # likewise leading characters in Hebrew?
            # re_string += ur'(' if for_js else
            re_string = r"(?P<title>"
            re_string += simple_book_part
            re_string += r")"
            re_string += r"($|[:., <]+)"
            self._title_regex_strings[key] = re_string

        return re_string

    # WARNING: Do NOT put the compiled re2 object into redis.  It gets corrupted.
    def all_titles_regex(self, lang="en", with_terms=False, citing_only=False):
        """
        :return: A regular expression object that will match any known title in the library in the provided language
        :param lang: "en" or "he"
        :param bool with_terms: Default False.  If True, include shared titles ('terms'). (Will have no effect if citing_only is True)
        :param citing_only: Match only those texts which have is_cited set to True
        :raise: InputError: if lang == "he" and commentary == True

        Uses re2 if available.  See https://github.com/Sefaria/Sefaria-Project/wiki/Regular-Expression-Engines
        """
        if citing_only:
            key = "citing_titles_regex_" + lang
        else:
            key = "all_titles_regex_" + lang
            key += "_terms" if with_terms else ""
        reg = self._title_regexes.get(key)
        if not reg:
            re_string = self.all_titles_regex_string(lang, with_terms, citing_only)
            # increase max memory b/c re2 is RAM limited and the titles regex exceeds this limit
            options = re.Options()
            options.max_mem = 512 * 1024 * 1024
            reg = re.compile(re_string, options=options)
            self._title_regexes[key] = reg
        return reg

    def ref_list(self):
        """
        :return: list of all section-level Refs in the library
        """
        section_refs = []
        for indx in self.all_index_records():
            try:
                section_refs += indx.all_section_refs()
            except Exception as e:
                logger.warning(
                    "Failed to get section refs for {}: {}".format(getattr(indx, "title", "unknown index"), e)
                )
        return section_refs

    def get_term_dict(self, lang="en"):
        """
        :return: dict of shared titles that have an explicit ref
        :param lang: "he" or "en"
        """
        # key = "term_dict_" + lang
        # term_dict = self.local_cache.get(key)
        term_dict = self._term_ref_maps.get(lang)
        if not term_dict:
            self.build_term_mappings()
            term_dict = self._term_ref_maps.get(lang)

        return term_dict

    def build_term_mappings(self):
        """
        Build simple and full term mappings
        A full term mapping has the term name as the key, and the term as the value.
        A simple term mapping has the term name as the key, and a dictionary containing the English and Hebrew
        primary titles for the terms as the value.
        """
        # On the method, not its callers: Library.__init__ reaches this through
        # get_simple_term_mapping(), and the lazy accessors (get_term, get_term_dict) reach
        # it from request paths. None of those are builds, so none of them open a pathway.
        with build_pathway("build_term_mappings"):
            self._simple_term_mapping = {}
            self._full_term_mapping = {}
            for term in TermSet().with_skip_guard(skip_bad_record, "reset_cache,startup", "build_term_mappings term"):
                # One term with a missing/corrupt title_group must not abort startup.
                with skip_bad_record(
                    "reset_cache,startup", "build_term_mappings term", record=getattr(term, "name", None)
                ):
                    self._full_term_mapping[term.name] = term
                    self._simple_term_mapping[term.name] = {
                        "en": term.get_primary_title("en"),
                        "he": term.get_primary_title("he"),
                    }
                    if hasattr(term, "ref"):
                        for lang in self.langs:
                            for title in term.get_titles(lang):
                                self._term_ref_maps[lang][title] = term.ref

    def _build_simple_term_mapping(self):
        self.build_term_mappings()
        return self._simple_term_mapping

    def get_simple_term_mapping(self, rebuild=False):
        if rebuild:
            return self._rebuild_shared_cache_object("term_mapping")
        return gen_cache.get("term_mapping")

    def get_simple_term_mapping_json(self, rebuild=False):
        """
        Returns JSON representation of terms.
        """
        if rebuild:
            self.get_simple_term_mapping(rebuild=True)
            return self._rebuild_shared_cache_object("term_mapping_json")
        return gen_cache.get("term_mapping_json")

    def get_term(self, term_name):
        """
        Returns the full term, if mapping not present, builds the full term mapping.
        :param term_name: String
        :returns: full Term (Mongo Record)
        """
        if not self._full_term_mapping:
            self.build_term_mappings()
        return (
            self._full_term_mapping.get(term_name)
            if term_name in self._full_term_mapping
            else Term().load({"name": term_name})
        )

    def get_topic(self, slug):
        """
        Returns a dictionary containing the keys "en" and "he".
        The "en" field has a value of the topic's English primary title, and the "he" field has a
        value of the topic's Hebrew primary title.
        :param slug: String
        :returns: topic map for the given slug Dictionary
        """
        return self.get_topic_mapping()[slug]

    def get_topic_mapping(self, rebuild=False):
        """
        Returns the topic mapping if it exists, if not rebuilds it and returns
        :param rebuild: Boolean (optional, default set to False)
        """
        if rebuild:
            return gen_cache.publish("topic_mapping", self._build_topic_mapping())
        return gen_cache.get("topic_mapping")

    def _build_topic_mapping(self):
        """
        Builds the topic mapping. The topic mapping is a dictionary with keys, where each key
        is a slug of a topic.
        That key contains the value of another dictionary, with the keys "en" and "he".
        The "en" field has a value of the topic's English primary title, and the "he" field has a
        value of the topic's Hebrew primary title.
        :returns: topic map for the given slug Dictionary
        """
        # On the method, not its callers: get_topic_mapping() reaches this from request paths
        # (sefaria/sheets.py) that open no pathway. The call from rebuild() nests harmlessly.
        with build_pathway("_build_topic_mapping"):
            from .topic import Topic, TopicSet

            # One topic with a missing/corrupt title_group must not abort startup.
            self._topic_mapping = {}
            for t in TopicSet().with_skip_guard(skip_bad_record, "reset_cache,startup", "_build_topic_mapping topic"):
                with skip_bad_record(
                    "reset_cache,startup", "_build_topic_mapping topic", record=getattr(t, "slug", None)
                ):
                    self._topic_mapping[t.slug] = {"en": t.get_primary_title("en"), "he": t.get_primary_title("he")}
        return self._topic_mapping

    def get_linker(self, lang: str, rebuild=False):
        if not rebuild:
            gen_cache.get(f"linker_resolver:{lang}")
        linker = self._linker_by_lang.get(lang)
        if not linker or rebuild:
            linker = self.build_linker(lang)
        return linker

    def rebuild_linker_resolvers(self, langs=("en", "he")):
        """
        Rebuild only the linker components affected by linker-editor metadata:
        RefResolver and CategoryResolver. If a linker for a language has not been
        initialized in this process, build the full linker once.
        """
        # Wrapped for the same reason as build_linker() below, which this partly duplicates:
        # _build_category_resolver() guards its records, and the Celery task that calls this
        # (sefaria/helper/linker/tasks.py) opens no pathway. build_linker's own block nests.
        with build_pathway("rebuild_linker_resolvers"):
            for lang in langs:
                linker = self._linker_by_lang.get(lang)
                if not linker:
                    self.build_linker(lang)
                    continue
                linker._ref_resolver = self._build_ref_resolver(lang)
                linker._cat_resolver = self._build_category_resolver(lang)

    def build_linker(self, lang: str):
        from sefaria.model.linker.linker import Linker

        logger.info("Loading Spacy Model")

        with build_pathway("build_linker"):
            named_entity_resolver = self._build_named_entity_resolver(lang)
            ref_resolver = self._build_ref_resolver(lang)
            named_entity_recognizer = self._build_named_entity_recognizer(lang)
            cat_resolver = self._build_category_resolver(lang)
            self._linker_by_lang[lang] = Linker(
                named_entity_recognizer, ref_resolver, named_entity_resolver, cat_resolver
            )
        return self._linker_by_lang[lang]

    @staticmethod
    def _build_named_entity_resolver(lang: str):
        from .linker.named_entity_resolver import NamedEntityResolver, TopicMatcher

        named_entity_types_to_topics = {
            "PERSON": {"ontology_roots": ["people", "group-of-people"], "single_slugs": ["god", "the-tetragrammaton"]},
        }
        return NamedEntityResolver(TopicMatcher(lang, named_entity_types_to_topics))

    @staticmethod
    def _build_named_entity_recognizer(lang: str):
        from .linker.linker_entity_recognizer import LinkerEntityRecognizer

        return LinkerEntityRecognizer(lang)

    def _build_category_resolver(self, lang: str):
        from sefaria.model.category import Category, CategorySet

        from .linker.category_resolver import CategoryMatcher, CategoryResolver

        categories: list[Category] = CategorySet({"match_templates": {"$exists": True}}).array()
        return CategoryResolver(CategoryMatcher(lang, categories))

    def _build_ref_resolver(self, lang: str):
        from sefaria.model.schema import NonUniqueTermSet

        from .linker.match_template import MatchTemplateTrie
        from .linker.ref_resolver import RefResolver, TermMatcher

        root_nodes = list(filter(lambda n: getattr(n, "match_templates", None) is not None, self.get_index_forest()))
        alone_nodes = reduce(lambda a, b: a + b.index.get_referenceable_alone_nodes(), root_nodes, [])
        non_unique_terms = NonUniqueTermSet()

        return RefResolver(
            lang,
            MatchTemplateTrie(lang, nodes=(root_nodes + alone_nodes), scope="alone"),
            TermMatcher(lang, non_unique_terms),
        )

    def get_index_forest(self):
        """
        :return: list of root Index nodes.
        """
        root_nodes = [i.nodes for i in self.all_index_records()]
        return root_nodes

    def all_index_records(self):
        """
        Returns an array of all index records.

        `_index_title_maps` is keyed by each index's root node key (`nodes.key`), while
        `_index_map` is keyed by index title. These normally coincide, but a single bad
        record where `title != nodes.key` would otherwise raise KeyError here and abort
        server startup. Skip-and-log instead so one corrupt index can't take down the boot.
        """
        records = []
        for k in list(self._index_title_maps["en"].keys()):
            # Deliberately narrow to KeyError (the title/nodes.key mismatch), not the full
            # bad-record family — per the BAD_RECORD_EXCEPTIONS decision for this site.
            with skip_bad_record(
                "reset_toc,startup",
                "all_index_records key (title/nodes.key mismatch)",
                record=k,
                level="error",
                exceptions=KeyError,
            ):
                records.append(self._index_map[k])
        return records

    def get_title_node_dict(self, lang="en"):
        """
        :param lang: "he" or "en"
        :return:  dictionary of string titles and the nodes that they point to.

        Does not include bare commentator names, like *Rashi*.
        """
        gen_cache.get("index_map")
        return self._title_node_maps[lang]

    # TODO: handle terms
    def get_schema_node(self, title, lang=None):
        """
        :param string title:
        :param lang: "en" or "he"
        :return: a particular SchemaNode that matches the provided title and language
        :rtype: :class:`sefaria.model.schema.SchemaNode`
        """
        if not lang:
            lang = "he" if has_hebrew(title) else "en"
        title = title.replace("_", " ")
        return self.get_title_node_dict(lang).get(title)

    def citing_title_list(self, lang="en"):
        """
        :param lang: "he" or "en"
        :return: list of all titles that can be recognized as an inline citation
        """
        key = f"citing-{lang}"
        titles = self._full_title_lists.get(key)
        if not titles:
            titles = []
            for i in IndexSet({"is_cited": True}):
                titles.extend(self._index_title_maps[lang][i.title])
            self._full_title_lists[key] = titles
        return titles

    def full_title_list(self, lang="en", with_terms=False):
        """
        :param lang: "he" or "en"
        :param with_terms: if True, includes shared titles ('terms')
        :return: list of strings of all possible titles
        """
        key = lang
        key += "_terms" if with_terms else ""
        titles = self._full_title_lists.get(key)
        if not titles:
            titles = list(self.get_title_node_dict(lang).keys())
            if with_terms:
                titles += list(self.get_term_dict(lang).keys())
            self._full_title_lists[key] = titles
        return titles

    def build_text_titles_json(self, lang="en"):
        """
        :return: JSON of full texts list, (cached)
        """
        title_list = self.full_title_list(lang=lang)
        if lang == "en":
            toc_titles = self.get_toc_tree().flatten()
            secondary_list = list(set(title_list) - set(toc_titles))
            title_list = toc_titles + secondary_list
        return title_list

    def _build_text_titles_json(self, lang, fail_open=False):
        title_list = self.build_text_titles_json(lang=lang)
        title_list_json = json.dumps(title_list, ensure_ascii=False)
        self._full_title_list_jsons[lang] = title_list_json
        self._store_in_shared_cache(
            {"books_" + lang: title_list, "books_" + lang + "_json": title_list_json}, fail_open
        )
        return title_list_json

    def _refresh_text_titles_json(self, lang):
        self._full_title_list_jsons[lang] = scache.get_shared_cache_elem_or_none("books_" + lang + "_json")
        if not self._full_title_list_jsons.get(lang):
            return self._build_text_titles_json(lang, fail_open=True)
        return self._full_title_list_jsons[lang]

    def get_text_titles_json(self, lang="en", rebuild=False):
        """
        Returns the json text title list
        :param lang: String (optional, default set to 'en')
        :param rebuild: Boolean (optional, default set to False)
        """
        if rebuild:
            return gen_cache.publish(f"books_{lang}", self._build_text_titles_json(lang))
        return gen_cache.get(f"books_{lang}")

    def reset_text_titles_cache(self):
        """
        Resets the text titles for all languages by clearing the existing titles from the cache.
        Raises if the shared cache is unreachable: failing open would leave the stale titles there
        for peers to read once the retried bump reaches them.
        """
        for lang in self.langs:
            scache.delete_shared_cache_elem("books_" + lang)
            scache.delete_shared_cache_elem("books_" + lang + "_json")
            gen_cache.invalidate(f"books_{lang}")

    def get_text_categories(self):
        """
        :return: List of all known text categories.
        """
        return IndexSet().distinct("categories")

    def get_indexes_in_category(self, category, include_dependant=False, full_records=False):
        """
        :param string category: Name of category
        :param bool include_dependant: If true includes records of Commentary and Targum
        :param bool full_records: If True will return the actual :class: 'IndexSet' otherwise just the titles
        :return: :class:`IndexSet` of :class:`Index` records in the specified category
        """

        if not include_dependant:
            q = {"categories": category, "dependence": {"$in": [False, None]}}
        else:
            q = {"categories": category}

        return IndexSet(q) if full_records else IndexSet(q).distinct("title")

    def get_indexes_in_category_path(
        self, path: list, include_dependant=False, full_records=False
    ) -> Union[IndexSet, list]:
        """
        :param list path: list of category names, starting from root.
        :param bool include_dependant: If true includes records of Commentary and Targum
        :param bool full_records: If True will return the actual :class: 'IndexSet' otherwise just the titles
        :return: :class:`IndexSet` of :class:`Index` records in the specified category path
        """
        q = {} if include_dependant else {"dependence": {"$in": [False, None]}}
        for icat, cat in enumerate(path):
            q[f"categories.{icat}"] = cat

        return IndexSet(q) if full_records else IndexSet(q).distinct("title")

    def get_indexes_in_corpus(self, corpus: str, include_dependant=False, full_records=False) -> Union[IndexSet, list]:
        q = {"corpora": corpus}
        if not include_dependant:
            q["dependence"] = {"$in": [False, None]}
        return IndexSet(q, sort="order.0") if full_records else IndexSet(q, sort="order.0").distinct("title")

    def get_indices_by_collective_title(self, collective_title, full_records=False):
        q = {"collective_title": collective_title}
        return IndexSet(q) if full_records else IndexSet(q).distinct("title")

    # TODO: add category filtering here or in another method?
    def get_dependant_indices(self, book_title=None, dependence_type=None, structure_match=False, full_records=False):
        """
        Replacement for all get commentary title methods
        :param book_title: Title of the base text. If book_title is None, returns all matching dependent texts
        :param dependence_type: none, "Commentary" or "Targum" - generally used to get Commentary and leave out Targum.  If none, returns all indexes.
        :param structure_match: If True, returns records that follow the base text structure
        :param full_records: If True, returns an IndexSet, if False returns list of titles.
        :return: IndexSet or List of titles.
        """
        if dependence_type:
            q = {"dependence": dependence_type}
        else:
            q = {"dependence": {"$exists": True}}
        if book_title:
            q["base_text_titles"] = book_title
        if structure_match:  # get only indices who's "base_text_mapping" is one that indicates it has the similar underlying schema as the base
            from sefaria.helper.link import AbstractStructureAutoLinker
            from sefaria.utils.util import get_all_subclass_attribute

            q["base_text_mapping"] = {"$in": get_all_subclass_attribute(AbstractStructureAutoLinker, "class_key")}
        return IndexSet(q) if full_records else IndexSet(q).distinct("title")

    def get_virtual_books(self, rebuild=False):
        if rebuild:
            return self._rebuild_shared_cache_object("virtual_books")
        return gen_cache.get("virtual_books")

    def build_virtual_books(self):
        # On the method, not its callers: get_virtual_books() is reached from the context
        # processor on any request that finds the shared cache cold, which opens no pathway.
        with build_pathway("build_virtual_books"):
            # Build record-by-record so one malformed dictionary index (e.g. accessing
            # .title raises) is logged-and-skipped rather than aborting startup.
            self._virtual_books = []
            for index in IndexSet({"lexiconName": {"$exists": True}}).with_skip_guard(
                skip_bad_record, "startup", "build_virtual_books index"
            ):
                with skip_bad_record("startup", "build_virtual_books index", record=getattr(index, "_id", None)):
                    self._virtual_books.append(index.title)
        return self._virtual_books

    def get_titles_in_string(self, s, lang=None, citing_only=False):
        """
        Returns the titles found in the string.

        :param s: The string to search
        :param lang: "en" or "he"
        :return list: titles found in the string
        """
        if not lang:
            lang = "he" if has_hebrew(s) else "en"
        return [m.group("title") for m in self.all_titles_regex(lang, citing_only=citing_only).finditer(s)]

    def get_refs_in_string(self, st, lang=None, citing_only=False):
        """
        Returns a list of Ref objects derived from string

        :param string st: the input string
        :param lang: "he" or "en"
        :param citing_only: boolean whether to use only records explicitly marked as being referenced in text.
        :return: list of :class:`Ref` objects
            Order is not guaranteed
        """
        # TODO: only match titles of content nodes

        refs = []
        if lang is None:
            lang = "he" if has_hebrew(st) else "en"
        if lang == "he":
            from sefaria.utils.hebrew import strip_nikkud

            st = strip_nikkud(st)
            unique_titles = set(self.get_titles_in_string(st, lang, citing_only))
            for title in unique_titles:
                try:
                    res = self._build_all_refs_from_string(title, st)
                    refs += res
                except AssertionError:
                    logger.info(f"Skipping Schema Node: {title}")
                except TypeError:
                    logger.info(f"Error finding ref for {title} in: {st}")

        else:  # lang == "en"
            for match in self.all_titles_regex(lang, citing_only=citing_only).finditer(st):
                title = match.group("title")
                if not title:
                    continue
                try:
                    res = self._build_ref_from_string(title, st[match.start() :])  # Slice string from title start
                    refs += res
                except AssertionError:
                    logger.info(f"Skipping Schema Node: {title}")
                except InputError as e:
                    logger.info(f"Input Error searching for refs in string: {e}")
                except TypeError:
                    logger.info(f"Error finding ref for {title} in: {st}")

        return refs

    def get_regex_and_titles_for_ref_wrapping(self, st, lang, citing_only=False):
        """
        Returns a compiled regex and dictionary of title:node correspondences to match the references in this string

        :param string st: the input string
        :param lang: "he" or "en"
        :param citing_only: boolean whether to use only records explicitly marked as being referenced in text
        :return: Compiled regex, dict of title:node correspondences

        """
        unique_titles = set(self.get_titles_in_string(st, lang, citing_only))
        title_nodes = {title: self.get_schema_node(title, lang) for title in unique_titles}
        all_reg = self.get_multi_title_regex_string(unique_titles, lang)
        reg = regex.compile(all_reg, regex.VERBOSE) if all_reg else None
        return reg, title_nodes

    def get_wrapped_refs_string(self, st, lang=None, citing_only=False, reg=None, title_nodes=None):
        """
        Returns a string with the list of Ref objects derived from string wrapped in <a> tags,
        excluding refs that are already wrapped in the data

        :param string st: the input string
        :param lang: "he" or "en"
        :param citing_only: boolean whether to use only records explicitly marked as being referenced in text
        :return: string:
        """
        if "<a " not in st:  # This is 30 times faster than re.split, and applies for most cases
            substrings = [st]
        else:
            html_a_tag_reg = "(<a [^<>]*>.*?</a>)"  # Assuming no nested <a> within <a>
            substrings = re.split(html_a_tag_reg, st)
        new_string = ""
        for i, substring in enumerate(substrings):
            if i % 2 == 1:  # An <a> tag
                new_string += substring
            elif i % 2 == 0 and substring:
                new_string += self.apply_action_for_all_refs_in_string(
                    substring, self._wrap_ref_match, lang, citing_only, reg, title_nodes
                )
        return new_string

    def apply_action_for_all_refs_in_string(self, st, action, lang=None, citing_only=None, reg=None, title_nodes=None):
        """

        @param st:
        @param action: function of the form `(ref, regex_match) -> Optional[str]`. return value will be used to replace regex_match in `st` if returned.
        @param lang:
        @param citing_only:
        @param reg:
        @param title_nodes:
        @return:
        """
        # TODO: only match titles of content nodes
        if lang is None:
            lang = "he" if has_hebrew(st) else "en"

        if reg is None or title_nodes is None:
            reg, title_nodes = self.get_regex_and_titles_for_ref_wrapping(st, lang, citing_only)

        if reg is not None:
            sub_action = partial(self._apply_action_for_ref_match, title_nodes, lang, action)
            if lang == "en":
                return reg.sub(sub_action, st)
            outer_regex_str = r"[({\[].+?[)}\]]"
            outer_regex = regex.compile(outer_regex_str, regex.VERBOSE)
            return outer_regex.sub(lambda match: reg.sub(sub_action, match.group(0)), st)
        return st

    def get_multi_title_regex_string(self, titles, lang, for_js=False, anchored=False):
        """
        Capture title has to be true.
        :param titles:
        :param lang:
        :param for_js:
        :param anchored:
        :return:
        """
        nodes_by_address_type = defaultdict(list)
        regex_components = []

        for title in titles:
            try:
                node = self.get_schema_node(title, lang)
                nodes_by_address_type[tuple(node.addressTypes)] += [(title, node)]
            except AttributeError:
                # This chatter fills up the logs:
                # logger.warning(u"Library._wrap_all_refs_in_string() failed to create regex for: {}.  {}".format(title, e))
                continue

        if lang == "en" or for_js:  # Javascript doesn't support look behinds.
            for address_tuple, title_node_tuples in list(nodes_by_address_type.items()):
                node = title_node_tuples[0][1]
                titles = "|".join([regex.escape(tup[0]) for tup in title_node_tuples])
                regex_components += [
                    node.full_regex(
                        titles,
                        lang,
                        for_js=for_js,
                        match_range=True,
                        compiled=False,
                        anchored=anchored,
                        capture_title=True,
                        escape_titles=False,
                    )
                ]
            return "|".join(regex_components)

        if lang == "he":
            full_regex = ""
            for address_tuple, title_node_tuples in list(nodes_by_address_type.items()):
                node = title_node_tuples[0][1]
                titles = "|".join([regex.escape(tup[0]) for tup in title_node_tuples])

                regex_components += [
                    r"(?:{}".format(rf"(?P<title>{titles})")
                    + node.after_title_delimiter_re
                    + node.address_regex(lang, for_js=for_js, match_range=True)
                    + ")"
                ]

            all_interal = "|".join(regex_components)
            if all_interal:
                full_regex = (
                    r"""(?:
                    """
                    + all_interal
                    + r"""
                    )
                    (?=\W|$)                                        # look ahead for non-word char
                    """
                )
            return full_regex

    # do we want to move this to the schema node? We'd still have to pass the title...
    def get_regex_string(self, title, lang, for_js=False, anchored=False, capture_title=False, parentheses=False):
        """
        Given a book title, this function returns a regex for a Ref.
        This works for references not in Sefaria format (i.e. "See Genesis 2 3" as opposed to "Genesis 2:3",
        as well as for references in Sefaria format.
        If the language is 'en', it calls the full_regex() function which returns the regex, whereas for 'he' we
        limit the regex creation to content inside parenthesis to limit false positives (i.e. the phrase שבת לא תעשה
        could be caught by mistake as Shabbat 31)
        :param title: String
        :param lang: 'en' or 'he'
        :param for_js: Boolean (default set to False, optional)
        :param anchored: Boolean (default set to False, optional)
        :param capture_title: Boolean (default set to False, optional)
        :param parentheses: Boolean (default set to False, optional)
        """
        node = self.get_schema_node(title, lang)
        assert isinstance(node, JaggedArrayNode)  # Assumes that node is a JaggedArrayNode

        if lang == "en" or for_js:
            return node.full_regex(
                title,
                lang,
                for_js=for_js,
                match_range=True,
                compiled=False,
                anchored=anchored,
                capture_title=capture_title,
                parentheses=parentheses,
            )
        if lang == "he":
            return (
                r"""(?<=							# look behind for opening brace
                    [({]										# literal '(', brace,
                    [^})]*										# anything but a closing ) or brace
                )
                """
                + r"{}".format(rf"(?P<title>{regex.escape(title)})" if capture_title else regex.escape(title))
                + node.after_title_delimiter_re
                + node.address_regex(lang, for_js=for_js, match_range=True)
                + r"""
                (?=\W|$)                                        # look ahead for non-word char
                (?=												# look ahead for closing brace
                    [^({]*										# match of anything but an opening '(' or brace
                    [)}]										# zero-width: literal ')' or brace
                )"""
            )

    def _get_ref_from_match(self, ref_match, node, lang):
        sections = []
        toSections = []
        gs = ref_match.groupdict()
        for i in range(node.depth):
            gname = f"a{i}"
            if gs.get(gname) is not None:
                sections.append(node._addressTypes[i].toNumber(lang, gs.get(gname)))

        curr_address_index = len(sections) - 1  # start from the lowest depth matched in `sections` and go backwards
        for i in range(node.depth - 1, -1, -1):
            toGname = f"ar{i}"
            if gs.get(toGname):
                toSections.append(
                    node._addressTypes[curr_address_index].toNumber(
                        lang, gs.get(toGname), sections=sections[curr_address_index]
                    )
                )
                curr_address_index -= 1

        if len(toSections) == 0:
            toSections = sections
        elif len(toSections) > len(sections):
            raise InputError(
                f"Match {ref_match.group(0)} invalid. Length of toSections is greater than length of sections: {len(toSections)} > {len(sections)}"
            )
        else:
            # pad toSections until it reaches the length of sections.
            while len(toSections) < len(sections):
                toSections.append(sections[len(sections) - len(toSections) - 1])
            toSections.reverse()
        # return seems to ignore all previous logic...
        # leaving this function in case errors that were thrown in above logic act as validation?
        return Ref(ref_match.group())

    def _build_ref_from_string(self, title=None, st=None, lang="en"):
        """
        Build a Ref object given a title and a string.  The title is assumed to be at position 0 in the string.
        This is used primarily for English matching.  Hebrew matching is done with _build_all_refs_from_string()
        :param title: The title used in the text to refer to this Index node
        :param st: The source text for this reference
        :return: Ref
        """
        return self._internal_ref_from_string(title, st, lang, stIsAnchored=True)

    def _build_all_refs_from_string(self, title=None, st=None, lang="he"):
        """
        Build all Ref objects for title found in string.  By default, only match what is found between braces (as in Hebrew).
        This is used primarily for Hebrew matching.  English matching uses _build_ref_from_string()
        :param title: The title used in the text to refer to this Index node
        :param st: The source text for this reference
        :return: list of Refs
        """
        return self._internal_ref_from_string(title, st, lang)

    def _internal_ref_from_string(self, title=None, st=None, lang=None, stIsAnchored=False, return_locations=False):
        node = self.get_schema_node(title, lang)
        if not isinstance(node, JaggedArrayNode):
            # TODO fix when not JaggedArrayNode
            # Assumes that node is a JaggedArrayNode
            return None

        refs = []
        try:
            re_string = self.get_regex_string(title, lang, anchored=stIsAnchored)
        except AttributeError as e:
            logger.warning(f"Library._internal_ref_from_string() failed to create regex for: {title}.  {e}")
            return refs

        reg = regex.compile(re_string, regex.VERBOSE)
        if stIsAnchored:
            m = reg.match(st)
            matches = [m] if m else []
        else:
            matches = reg.finditer(st)
        for ref_match in matches:
            try:
                res = (
                    (self._get_ref_from_match(ref_match, node, lang), ref_match.span())
                    if return_locations
                    else self._get_ref_from_match(ref_match, node, lang)
                )
                refs.append(res)
            except (InputError, ValueError):
                continue
        return refs

    @staticmethod
    def _wrap_ref_match(ref, match):
        data_target_module = constants.VOICES_MODULE if ref.is_sheet() else constants.LIBRARY_MODULE
        return f'<a class ="refLink" href="/{ref.url()}" data-ref="{ref.normal()}" data-target-module="{data_target_module}">{match.group(0)}</a>'

    def _apply_action_for_ref_match(self, title_node_dict, lang, action, match):
        try:
            gs = match.groupdict()
            assert gs.get("title") is not None
            node = title_node_dict[gs.get("title")]
            ref = self._get_ref_from_match(match, node, lang)
            replacement = action(ref, match)
            if replacement is None:
                return match.group(0)
            return replacement
        except (InputError, KeyError) as e:
            logger.warning(f"Wrap Ref Warning: Ref:({match.group(0)}) {str(e)}")
            return match.group(0)

    def category_id_dict(self, toc=None, cat_head="", code_head=""):
        """Returns a dict of unique category ids based on the ToC, with the
        values being the category IDs.
         :param toc: ToC object (optional, default is None)
         :param cat_head: String, (optional, default is "" - an empty string)
         :param code_head: String, (optional, default is "" - an empty string)
        """
        if toc is None:
            if not self._category_id_dict:
                self._category_id_dict = self.category_id_dict(self.get_toc())
            return self._category_id_dict

        d = {}

        for i, c in enumerate(toc):
            name = c["category"] if "category" in c else c["title"]
            if cat_head:
                key = "/".join([cat_head, name])
                val = code_head + format(i, "03")
            else:
                key = name
                val = "A" + format(i, "03")

            d[key] = val
            if "contents" in c:
                d.update(self.category_id_dict(c["contents"], key, val))

        return d

    def simplify_toc(self, lang=None, toc_node=None, path=None):
        """
        Simplifies the table of contents (ToC)
        :param lang: 'en' or 'he', default is None (optional)
        :param toc_node: ToC Node, default is None (optional)
        :param path: Node Path, default is None (optional)
        """
        is_root = toc_node is None and path is None
        toc_node = toc_node if toc_node else self.get_toc()
        path = path if path else []
        simple_nodes = []
        for x in toc_node:
            node_name = x.get("category", None) or x.get("title", None)
            node_path = path + [node_name]
            simple_node = {"name": node_name, "path": node_path}
            if "category" in x:
                if "contents" not in x:
                    continue
                simple_node["type"] = "category"
                simple_node["children"] = self.simplify_toc(lang, x["contents"], node_path)
            elif "title" in x:
                query = {"title": x["title"]}
                if lang:
                    query["language"] = lang
                simple_node["type"] = "index"
                simple_node["children"] = [
                    {
                        "name": f"{v.versionTitle} ({v.language})",
                        "path": node_path + [f"{v.versionTitle} ({v.language})"],
                        "size": v.word_count(),
                        "type": "version",
                    }
                    for v in VersionSet(query)
                ]
            simple_nodes.append(simple_node)

        if is_root:
            return {
                "name": "Whole Library" + " ({})".format(lang if lang else ""),
                "path": [],
                "children": simple_nodes,
            }
        return simple_nodes

    def word_count(self, ref_or_cat, lang="he", dependents_regex=None):
        """
        :param ref_or_cat:
        :param lang:
        :param dependents_regex: string - filter dependents by those that have this string (treat this as a category)
        :return:
        """
        if isinstance(ref_or_cat, Ref):
            return ref_or_cat.word_count(lang)
        try:
            return Ref(ref_or_cat).word_count(lang)
        except InputError:
            if dependents_regex:
                raw_ins = library.get_indexes_in_category(ref_or_cat, True)
                ins = filter(lambda s: re.search(dependents_regex, s), raw_ins)
            else:
                ins = library.get_indexes_in_category(ref_or_cat)
            return sum([Ref(r).word_count(lang) for r in ins])

    def is_initialized(self):
        """
        Returns True if the following fields are initialized
            * self._toc_tree
            * self._full_auto_completer
            * self._lexicon_auto_completer
            * self._cross_lexicon_auto_completer
        """

        # Given how the object is initialized and will always be non-null,
        # I will likely have to add fields to the object to be changed once

        # Avoid allocation here since it will be called very frequently
        are_autocompleters_ready = (
            self._full_auto_completer_is_ready
            and self._lexicon_auto_completer_is_ready
            and self._cross_lexicon_auto_completer_is_ready
        )
        is_initialized = self._toc_tree_is_ready and (DISABLE_AUTOCOMPLETER or are_autocompleters_ready)
        if not is_initialized:
            logger.warning(
                {
                    "message": "Application not fully initialized",
                    "Current State": {
                        "toc_tree_is_ready": self._toc_tree_is_ready,
                        "full_auto_completer_is_ready": self._full_auto_completer_is_ready,
                        "lexicon_auto_completer_is_ready": self._lexicon_auto_completer_is_ready,
                        "cross_lexicon_auto_completer_is_ready": self._cross_lexicon_auto_completer_is_ready,
                    },
                }
            )
        return is_initialized

    @staticmethod
    def get_top_categories(full_records=False):
        from sefaria.model.category import CategorySet

        return CategorySet({"depth": 1}) if full_records else CategorySet({"depth": 1}).distinct("path")


library = Library()


def prepare_index_regex_for_dependency_process(index_object, as_list=False):
    """
    :return string: Regular Expression which will find any titles that match this index title exactly, or more specifically.

    Simplified version of Ref.regex()
    """
    patterns = []
    patterns.append(r"$")  # exact match
    if index_object.nodes.has_titled_continuation():
        patterns.append(r"({}).".format(r"|".join(index_object.nodes.title_separators)))
    if index_object.nodes.has_numeric_continuation():
        patterns.append(r":")  # more granualar, exact match followed by :
        patterns.append(r" \d")  # extra granularity following space

    escaped_book = re.escape(index_object.title)
    if as_list:
        return [rf"^{escaped_book}{p}" for p in patterns]
    return r"^%s(%s)" % (escaped_book, "|".join(patterns))


def process_index_title_change_in_versions(indx, **kwargs):
    # Direct update to bypass Version._validate() — during a rename the Index title changes first,
    # so saving versions one-by-one would fail the "at least one primary version" check until the
    # first primary is saved. No Version dependencies are registered on the `title` field, so nothing is lost.
    if Version._on_postgres():
        return  # editions point at the work by id: the versions follow the new title by key (Decided 58)
    db.texts.update_many({"title": kwargs["old"]}, {"$set": {"title": kwargs["new"]}})


def process_index_title_change_in_dependant_records(indx, **kwargs):
    if Index._on_postgres():
        # dependants point at the base work by id; only the title they wrote for it is text
        from text_model.repository.write_library import rename_written_base_title

        for title in rename_written_base_title(kwargs["old"], kwargs["new"]):
            library.refresh_index_record_in_cache(Index().load({"title": title}))
        return
    dependent_indices = library.get_dependant_indices(kwargs["old"], full_records=True)
    for didx in dependent_indices:
        pos = didx.base_text_titles.index(kwargs["old"])
        didx.base_text_titles.pop(pos)
        didx.base_text_titles.insert(pos, kwargs["new"])
        didx.save()


def process_index_title_change_in_sheets(indx, **kwargs):
    report_progress("Cascading refs in sheets {} to {}".format(kwargs["old"], kwargs["new"]))

    regex_list = [
        pattern.replace(re.escape(kwargs["new"]), re.escape(kwargs["old"]))
        for pattern in Ref(kwargs["new"]).regex(as_list=True)
    ]
    ref_clauses = [{"includedRefs": {"$regex": r}} for r in regex_list]
    query = {"$or": ref_clauses}
    sheets = db.sheets.find(query)
    for sheet in sheets:
        sheet["includedRefs"] = [
            r.replace(kwargs["old"], kwargs["new"], 1) if re.search("|".join(regex_list), r) else r
            for r in sheet.get("includedRefs", [])
        ]
        sheet["expandedRefs"] = Ref.expand_refs(sheet["includedRefs"])
        for source in sheet.get("sources", []):
            if "ref" in source:
                source["ref"] = (
                    source["ref"].replace(kwargs["old"], kwargs["new"], 1)
                    if re.search("|".join(regex_list), source["ref"])
                    else source["ref"]
                )
        db.sheets.replace_one({"_id": sheet["_id"]}, sheet, upsert=True)


def process_index_delete_in_versions(indx, **kwargs):
    VersionSet({"title": indx.title}).delete()


def process_index_title_change_in_core_cache(indx, **kwargs):
    old_title = kwargs["old"]

    library.refresh_index_record_in_cache(indx, old_title=old_title)
    library.reset_text_titles_cache()

    if USE_VARNISH:
        from sefaria.system.varnish.wrapper import invalidate_title

        invalidate_title(old_title)


def process_index_change_in_core_cache(indx, **kwargs):
    if kwargs.get("is_new"):
        library.add_index_record_to_cache(indx)
    else:
        library.refresh_index_record_in_cache(indx)
    library.reset_text_titles_cache()

    if USE_VARNISH:
        # Also for a new index: any request for the title before it existed (a reader, or a
        # script checking whether it exists) cached a "No book named ..." answer, served as 200.
        from sefaria.system.varnish.wrapper import invalidate_title

        invalidate_title(indx.title)


def process_index_change_in_toc(indx, **kwargs):
    old_ref = kwargs.get("orig_vals").get("title") if kwargs.get("orig_vals") else None
    library.update_index_in_toc(indx, old_ref=old_ref)


def process_index_delete_in_toc(indx, **kwargs):
    library.delete_index_from_toc(indx)


def process_index_delete_in_core_cache(indx, **kwargs):
    library.remove_index_record_from_cache(indx)
    library.reset_text_titles_cache()

    if USE_VARNISH:
        from sefaria.system.varnish.wrapper import invalidate_title

        invalidate_title(indx.title)


def reset_simple_term_mapping(o, **kwargs):
    library.get_simple_term_mapping(rebuild=True)


def rebuild_library_after_category_change(*args, **kwargs):
    library.rebuild(include_toc=True)
