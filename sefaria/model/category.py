import structlog

logger = structlog.get_logger(__name__)

from sefaria.helper.skip_tracking import bad_record_guard, log_skip
from sefaria.system.database import db
from sefaria.system.exceptions import BookNameError, DuplicateRecordError, InputError

skip_bad_record = bad_record_guard(logger)
from . import abstract as abstract
from . import collection as collection
from . import schema as schema
from . import text as text
from .linker.has_match_template import MatchTemplateMixin


def toc_node_id(node):
    """Identify a ToC node for the skip log: its path, e.g. "Tanakh/Torah/Genesis".

    Defensive because `record=` is an ARGUMENT to skip_bad_record, so it is evaluated
    before the guard is entered — anything raised here escapes uncaught and aborts the
    build the guard exists to protect. `full_path` reads primary_title() off every
    ancestor, and a broken title_group is exactly the corruption this guard catches.

    Returns None on failure rather than a shared string: skip_tracking gives None a unique
    placeholder, so a site whose ids all fail degrades to counting occurrences instead of
    collapsing into one bucket and silencing the signature breaker. It renders as
    "<unknown>" in the summary either way.
    """
    try:
        return "/".join(node.full_path)
    except Exception:
        return None


class Category(abstract.AbstractMongoRecord, schema.AbstractTitledOrTermedObject, MatchTemplateMixin):
    collection = "category"
    storage_domain = "index"
    history_noun = "category"

    track_pkeys = True
    criteria_field = "path"
    criteria_override_field = "origPath"  # used when primary attribute changes. field that holds old value.
    pkeys = ["path"]  # Needed for dependency tracking
    required_attrs = ["lastPath", "path", "depth"]
    optional_attrs = [
        "enDesc",
        "heDesc",
        "enShortDesc",
        "heShortDesc",
        "titles",
        "sharedTitle",
        "isPrimary",
        "searchRoot",
        "order",
        "match_templates",
        "unreleased",  # bool. unreleased category, hidden where SHOW_UNRELEASED_CONTENT is False. Set on creation; can be cleared, never set again.
    ]
    has_release_flag = True

    # Postgres (domain `index`): CATEGORY, its TITLE and MATCH_TEMPLATE rows (text_model/repository/write_terms.py)
    postgres_writes = True

    def _write_postgres(self, is_new_obj):
        from text_model.repository.library_docs import synthetic_id
        from text_model.repository.write_terms import save_category

        self._id = synthetic_id("category", save_category(self, is_new_obj))

    def _delete_postgres(self):
        from text_model.repository.write_terms import delete_category

        delete_category(self)

    def __str__(self):
        return "Category: {}".format(", ".join(self.path))

    def _unreleased_parent(self):
        from sefaria.model.text import unreleased_category_path

        hidden_path = unreleased_category_path(getattr(self, "path", [])[:-1])
        return "its parent category {}".format("/".join(hidden_path)) if hidden_path else None

    def __repr__(self):  # Wanted to use orig_tref, but repr can not include Unicode
        return "{}().load({{'path': [{}]}})".format(self.__class__.__name__, ", ".join([f'"{x}"' for x in self.path]))

    def _init_defaults(self):
        self._init_title_defaults()
        self.sharedTitle = None

    def _set_derived_attributes(self):
        if hasattr(self, "origPath") and self.lastPath != self.path[-1]:
            # `origPath` is used by the Category Editor to update the path,
            # which should then propagate to the `lastPath` and `sharedTitle`
            self.change_key_name(self.path[-1])
        self._load_title_group()

    def change_key_name(self, name):
        # Doesn't yet support going from shared term to local or vise-versa.
        if self.sharedTitle and schema.Term().load({"name": name}):
            self.sharedTitle = name
            self._process_terms()
        elif not self.sharedTitle:
            self.add_title(name, "en", True, True)
        else:
            raise IndexError(f"Can not find Term for {name}")
        self.lastPath = name
        self.path[-1] = name

    def _validate(self):
        super()._validate()
        assert self.lastPath == self.path[-1] == self.get_primary_title("en"), (
            "Category name not matching"
            + " - "
            + self.lastPath
            + " / "
            + self.path[-1]
            + " / "
            + self.get_primary_title("en")
        )
        assert not hasattr(self, "order") or isinstance(self.order, int), "Order should be an integer"

        if self.is_new():
            duplicate = Category().load({"path": self.path})
            if duplicate:
                raise DuplicateRecordError(f"Category with path {self.path} already exists")

        if not self.sharedTitle and not self.get_titles_object():
            raise InputError(f"Category {self} must have titles or a shared title")

        try:
            self.title_group.validate()
        except InputError as e:
            raise InputError(f"Category {self} has invalid titles: {e}")

        if self.sharedTitle and schema.Term().load({"name": self.sharedTitle}).titles != self.get_titles_object():
            raise InputError(f"Category {self} with sharedTitle can not have explicit titles")

    def _normalize(self):
        super()._normalize()

        self.depth = len(self.path)

        if not getattr(self, "lastPath", None):
            self.lastPath = self.path[-1]

        if self.sharedTitle:
            if getattr(self, "titles", None):
                del self.__dict__["titles"]
        else:
            self.titles = self.get_titles_object()

    def contents(self, **kwargs):
        d = super().contents()
        if "lastPath" not in d:
            d["lastPath"] = self.path[-1]

        if d.get("sharedTitle", None) is not None:
            if "titles" in d:
                del d["titles"]
        else:
            d["titles"] = self.get_titles_object()

        return d

    def get_toc_object(self):
        from sefaria.model import library

        toc_tree = library.get_toc_tree()
        return toc_tree.lookup(self.path)

    def can_delete(self):
        obj = self.get_toc_object()
        if not obj:
            logger.error("Could not get TOC object for Category {}.".format("/".join(self.path)))
            return False
        if len(obj.children):
            logger.error("Can not delete category {} that has contents.".format("/".join(self.path)))
            return False
        return True

    @staticmethod
    def get_shared_category(indexes: list):
        """
        Get lowest category which includes all indexes in `indexes`
        :param list indexes: list of Index objects
        :return: Category
        """

        from collections import defaultdict

        cat_choice_dict = defaultdict(list)
        for index in indexes:
            for icat, cat in enumerate(index.categories):
                cat_path = tuple(index.categories[: icat + 1])
                cat_choice_dict[(icat, cat_path)] += [index]
        sorted_cat_options = sorted(cat_choice_dict.items(), key=lambda x: (len(x[1]), x[0][0]), reverse=True)
        (_, cat_path), top_indexes = sorted_cat_options[0]
        return Category().load({"path": list(cat_path)})


class CategorySet(abstract.AbstractMongoSet):
    recordClass = Category


def process_category_path_change(changed_cat, **kwargs):
    def modify(old_val, new_val, pos):
        old_val[:pos] = new_val
        return old_val

    from sefaria.model import Index
    from sefaria.model.text import library

    tree = library.get_toc_tree()
    new_categories = kwargs["new"]
    old_toc_node = tree.lookup(kwargs["old"])
    assert isinstance(old_toc_node, TocCategory)

    collections = collection.CollectionSet({"toc": {"$exists": True}})
    pos = len(old_toc_node.ancestors())
    for c in collections:
        collection_in_old_category_tree = str(c.toc["categories"]).startswith(str(kwargs["old"]))
        if collection_in_old_category_tree:
            c.toc["categories"] = modify(c.toc["categories"], new_categories, pos)
            c.save(override_dependencies=True)

    children = old_toc_node.all_children()
    for child in children:
        if isinstance(
            child, TocCategory
        ):  # change categories first since Index changes depend on the new category existing
            c = Category().load(
                {"path": child.get_category_object().path}
            )  # load directly from the DB to avoid a situation where the category was deleted but was still in TocTree cache
            if c is not None:
                c.path = modify(c.path, new_categories, pos)
                c.save(override_dependencies=True)

    for child in children:
        if isinstance(child, TocTextIndex):
            i = Index().load(
                {"title": child.get_primary_title("en")}
            )  # load directly from the DB to avoid a situation where the book was deleted but was still in TocTree cache
            if i is not None:
                i.categories = modify(i.categories, new_categories, pos)
                i.save(override_dependencies=True)


""" Object Oriented TOC """


def toc_serial_to_objects(toc):
    """
    Build TOC object tree from serial representation
    Was used to derive 1st class objects from TOC.  Not used in production.
    :param toc: Serialized TOC
    :return:
    """
    root = TocCategory()
    root.add_primary_titles("TOC", "שרש")
    for e in toc:
        root.append(
            schema.deserialize_tree(
                e,
                struct_class=TocCategory,
                struct_title_attr="category",
                leaf_class=TocTextIndex,
                leaf_title_attr="title",
                children_attr="contents",
                additional_classes=[TocCollectionNode],
            )
        )
    return root


class _FirstCommentLookup:
    """`TocTree._first_comment_lookup` when links are on Postgres: {frozenset([commentary, base]): first comment section
    ref}, computed on first use for the pairs MongoDB's `is_first_comment` links were set for (a commentary on several
    base texts; scripts/run_base_text_links.py), text_model.repository.links.first_comment_section_ref."""

    def __init__(self, lib=None):
        self._library = lib
        self._cache = {}

    def _index(self, title):
        try:
            return self._library.get_index(title) if self._library else text.library.get_index(title)
        except BookNameError:
            return None

    def get(self, key, default=None):
        if key not in self._cache:
            value = None
            titles = list(key)
            if len(titles) == 2:
                for commentary, base in (titles, titles[::-1]):
                    index = self._index(commentary)
                    bases = getattr(index, "base_text_titles", None) or []
                    if index is not None and len(bases) > 1 and base in bases:
                        from text_model.repository.links import first_comment_section_ref

                        value = first_comment_section_ref(commentary, base)
                        break
            self._cache[key] = value
        return default if self._cache[key] is None else self._cache[key]


class TocTree:
    def __init__(self, lib=None, mobile=False):
        """
        :param lib: Library object, in the process of being created
        """
        self._root = TocCategory()
        self._root.add_primary_titles("TOC", "שרש")
        self._path_hash = {}
        self._library = lib
        self._collections_in_library = []

        # Store first section ref. A single vstate doc missing "title" must not abort startup.
        from .version_state import VersionState

        if VersionState._on_postgres():
            # availability served by Postgres: first sections from the placements, flags from WORK
            from text_model.repository.availability import toc_lookup

            vss = []
            self._vs_lookup = toc_lookup(self._library)
        else:
            vss = db.vstate.find({}, {"title": 1, "first_section_ref": 1, "flags": 1})
            self._vs_lookup = {}
        for vs in vss:
            with skip_bad_record("reset_toc,startup", "TocTree vstate record", record=vs.get("_id")):
                self._vs_lookup[vs["title"]] = {
                    "first_section_ref": vs.get("first_section_ref"),
                    "heComplete": bool(vs.get("flags", {}).get("heComplete", False)),
                    "enComplete": bool(vs.get("flags", {}).get("enComplete", False)),
                }

        # Build Category object tree from stored Category objects. Two guards, covering two
        # different failures: with_skip_guard() covers CONSTRUCTING each Category — a bad
        # `sharedTitle` raises out of _process_terms during _set_derived_attributes, while the
        # set is materializing, so it would otherwise abort the whole TOC build before
        # _add_category ran even once — and _add_category's own guard covers USING it.
        for c in CategorySet(sort=[("depth", 1)]).with_skip_guard(
            skip_bad_record, "reset_toc,startup", "TocTree category record"
        ):
            self._add_category(c)

        # Get all of the first comment links. A single link missing either field must not abort startup.
        from .link import Link

        if Link._on_postgres():
            # links served by Postgres: the flags are not migrated; computed when the table of contents asks
            ls = []
            self._first_comment_lookup = _FirstCommentLookup(self._library)
        else:
            ls = db.links.find({"is_first_comment": True}, {"first_comment_indexes": 1, "first_comment_section_ref": 1})
            self._first_comment_lookup = {}
        for l in ls:
            with skip_bad_record("reset_toc,startup", "TocTree first_comment link", record=l.get("_id")):
                self._first_comment_lookup[frozenset(l["first_comment_indexes"])] = l["first_comment_section_ref"]

        # Place Indexes. Wrap each index so one malformed record (empty categories,
        # bad base_text_titles, broken schema, etc.) logs and is skipped rather than
        # aborting the whole TOC build and preventing server startup.
        # The library branch is already covered: all_index_records() returns a plain list built
        # from _index_map, which _build_index_maps guards as it materializes. The IndexSet()
        # fallback materializes here, so it needs its own construction guard.
        indx_set = (
            self._library.all_index_records()
            if self._library
            else text.IndexSet().with_skip_guard(
                skip_bad_record, "reset_toc,startup", "TocTree index record", level="error"
            )
        )
        for i in indx_set:
            with skip_bad_record("reset_toc,startup", "TocTree index", record=getattr(i, "title", None), level="error"):
                if i.categories and i.categories[0] == "_unlisted":  # For the dummy sheet Index record
                    continue
                node = self._make_index_node(i, mobile=mobile)
                cat = self.lookup(i.categories)
                if not cat:
                    logger.warning(f"Failed to find category for {i.categories}")
                    continue
                cat.append(node)
                vs = self._vs_lookup.get(i.title, None)
                if not vs:
                    continue
                # If any text in this category is incomplete, the category itself and its parents are incomplete
                for field in ("enComplete", "heComplete"):
                    for acat in [cat] + list(reversed(cat.ancestors())):
                        # Start each category completeness as True, set to False whenever we hit an incomplete text below it
                        flag = False if not vs[field] else getattr(acat, field, True)
                        setattr(acat, field, flag)
                        if acat.get_primary_title() == "Commentary":
                            break  # Don't consider a category incomplete for containing incomplete commentaries

                self._path_hash[tuple(i.categories + [i.title])] = node

        # Include Collections in TOC that has a `toc` field set. Skip-and-log per collection.
        # Same two-guard shape as the CategorySet and IndexSet loops above: with_skip_guard()
        # covers CONSTRUCTING each Collection, the inner `with` covers USING it.
        collections = collection.CollectionSet(
            {"toc": {"$exists": True}, "listed": True, "slug": {"$exists": True}}
        ).with_skip_guard(skip_bad_record, "reset_toc,startup", "TocTree collection", level="error")
        for c in collections:
            with skip_bad_record(
                "reset_toc,startup", "TocTree collection", record=getattr(c, "slug", None), level="error"
            ):
                self._collections_in_library.append(c.slug)
                node = TocCollectionNode(collection_object=c)
                categories = node.categories
                cat = self.lookup(node.categories)
                if not cat:
                    logger.warning(f"Failed to find category for {categories}")
                    continue
                cat.append(node)

                self._path_hash[tuple(node.categories + [c.slug])] = node

        self._sort()

    def all_category_nodes(self, include_root=True):
        return ([self._root] if include_root else []) + [
            v for v in list(self._path_hash.values()) if isinstance(v, TocCategory)
        ]

    def _sort(self):
        def _explicit_order_and_title(node):
            """
            Return sort key as tuple:  (value, value)
            :param node:
            :return:
            """

            # First sort by order attr
            try:
                return (node.order < 0, node.order)  # negative order should be least

            # Sort objects w/o order attr by title
            except AttributeError:
                return (0.5, node.get_primary_title())

        for cat in self.all_category_nodes():  # iterate all categories
            if all(hasattr(ca, "base_text_order") for ca in cat.children):
                cat.children.sort(key=lambda c: c.base_text_order)
            else:
                cat.children.sort(key=_explicit_order_and_title)

    def _make_index_node(self, index, old_title=None, mobile=False, serialization_options=None):
        serialization_options = serialization_options or text.TocSerializationOptions(
            include_first_section=False,
            include_flags=False,
            include_base_texts=True,
            include_authors=False,
        )
        d = index.toc_contents(serialization_options=serialization_options)

        title = old_title or d["title"]

        if mobile:
            vs = self._vs_lookup.get(title, {})
            d["firstSection"] = vs.get("first_section_ref", None)

        if "base_text_titles" in d and len(d["base_text_titles"]) > 0 and serialization_options.include_first_section:
            # `d["firstSection"]` assumes `include_first_section` is True
            #  this code seems to never actually get run
            d["refs_to_base_texts"] = {
                btitle: self._first_comment_lookup.get(frozenset([btitle, title]), d["firstSection"])
                for btitle in d["base_text_titles"]
            }

        return TocTextIndex(d, index_object=index)

    def _add_category(self, cat):
        # Two malformed shapes are checked here rather than left to raise: an empty `path`
        # raises nowhere at all, and a missing parent gives every sibling the SAME error
        # message, which trips the signature breaker. Both report via log_skip, which counts
        # toward the volume backstop only. Why, and the data behind it, in the wiki:
        # wiki/meta/decision-2026-09-23-toctree-category-guard-placement.md
        path = getattr(cat, "path", None) or []
        # Built before the `with`: `record=` is an argument, so a raise here escapes the guard
        # it feeds -- see toc_node_id() above. Empty path joins to "", hence the _id fallback.
        record = "/".join(path) if path else "_id={!r}".format(getattr(cat, "_id", None))
        with skip_bad_record("reset_toc,startup", "TocTree._add_category", record=record):
            if not path:
                log_skip(
                    logger,
                    "reset_toc,startup",
                    "TocTree._add_category",
                    "category has an empty `path`; dropping it rather than adding a "
                    "nameless entry to the top level of the ToC",
                    record=record,
                )
                return
            parent_path = tuple(path[:-1])
            if parent_path and parent_path not in self._path_hash:
                log_skip(
                    logger,
                    "reset_toc,startup",
                    "TocTree._add_category",
                    "parent category {!r} is missing (skipped or never stored); dropping {!r} and its subtree".format(
                        "/".join(parent_path), record
                    ),
                    record=record,
                )
                return
            tc = TocCategory(category_object=cat)
            parent = self._path_hash[parent_path] if parent_path else self._root
            parent.append(tc)
            self._path_hash[tuple(path)] = tc

    def get_root(self):
        return self._root

    def get_serialized_toc(self, serialization_options=None):
        return self._root.serialize(serialization_options=serialization_options).get("contents", [])

    def get_serialized_toc_with_authors(self):
        return self._root.serialize(
            serialization_options=text.TocSerializationOptions(
                include_first_section=False,
                include_flags=False,
                include_base_texts=True,
                include_authors=True,
            )
        ).get("contents", [])

    def get_collections_in_library(self):
        return self._collections_in_library

    def flatten(self):
        """
        Returns an array of strings which corresponds to each text in the
        Table of Contents in order.
        """
        return [n.primary_title() for n in self._root.get_leaf_nodes() if isinstance(n, TocTextIndex)]

    # TODO: Get rid of the special case for "other", by placing it in the Index's category lists
    def lookup(self, cat_path, title=None):
        """
        :param cat_path: A list or tuple of the path to this category
        :param title: optional - name of text.  If present tries to return a text
        :return: TocNode
        """
        path = tuple(cat_path)
        if title is not None:
            path += tuple([title])
        try:
            return self._path_hash[path]
        except KeyError:
            # TODO: remove this try, after getting rid of the "Other" cat.
            try:
                return self._path_hash[tuple(["Other"]) + path]
            except KeyError:
                return None

    def remove_category(self, toc_node):
        assert isinstance(toc_node, TocCategory)
        del self._path_hash[tuple(toc_node.get_category_object().path)]
        toc_node.detach()

    def remove_index(self, toc_node):
        assert isinstance(toc_node, TocTextIndex)
        del self._path_hash[tuple(toc_node.categories + [toc_node.primary_title()])]
        toc_node.detach()

    def update_title(self, index, old_ref=None, recount=True):
        """
        :return: False if the index's category isn't in this tree (the tree is stale), else None.
        """
        title = old_ref or index.title
        node = self.lookup(index.categories, title)
        if not node and not self.lookup(index.categories):
            # The category exists in Mongo (Index validation checks it) but not in this process's
            # tree. Check before refreshing the VersionState, so the caller can rebuild the tree.
            logger.warning(f"Failed to find category for {index.categories}")
            return False

        if recount or not node:
            from .version_state import VersionState

            try:
                vs = VersionState(title)
            except BookNameError:
                logger.warning(f"Failed to find VersionState for {title} in TocTree.update_title()")
                return None
            vs.refresh()
            # sn = vs.state_node(index.nodes)
            self._vs_lookup[title] = {
                "first_section_ref": vs.first_section_ref,
                "heComplete": vs.get_flag("heComplete"),
                "enComplete": vs.get_flag("enComplete"),
            }
        new_node = self._make_index_node(index, title)
        if node:
            node.replace(new_node)
        else:
            logger.info("Did not find TOC node to update: {} - adding.".format("/".join(index.categories + [title])))
            self.lookup(index.categories).append(new_node)

        self._path_hash[tuple(index.categories + [index.title])] = new_node


class TocNode(schema.TitledTreeNode):
    """
    Abstract superclass for all TOC nodes.
    """

    langs = ["he", "en"]
    title_attrs = {"en": "", "he": ""}
    thin_keys = []

    def __init__(self, serial=None, **kwargs):
        super().__init__(serial, **kwargs)

        # remove title attributes after deserialization, so as not to mess with serial dicts.
        if serial is not None:
            for lang in self.langs:
                self.add_title(serial.get(self.title_attrs[lang]), lang, primary=True)
                delattr(self, self.title_attrs[lang])

    @property
    def full_path(self):
        return [n.primary_title("en") for n in self.ancestors()[1:]] + [self.primary_title("en")]

    # This varies a bit from the superclass. Seems not worthwhile to abstract into the superclass.
    def serialize(self, **kwargs):
        d = {}
        if self.children:
            # Serialize each child independently so one malformed node (e.g. a broken
            # title_group, or an index whose author lookup raises) is logged-and-skipped
            # rather than aborting serialization of the entire ToC. Skipping a node also
            # drops its subtree.
            d["contents"] = []
            for n in self.children:
                with skip_bad_record(
                    "reset_toc,startup", "TocTree.serialize node", record=toc_node_id(n), level="error"
                ):
                    d["contents"].append(n.serialize(**kwargs))

        # thin param is used for generating search toc, and can be removed when search toc is retired.
        if kwargs.get("thin") is True:
            params = {k: getattr(self, k) for k in self.thin_keys if getattr(self, k, "BLANKVALUE") != "BLANKVALUE"}
        else:
            params = {
                k: getattr(self, k)
                for k in self.required_param_keys + self.optional_param_keys
                if getattr(self, k, "BLANKVALUE") != "BLANKVALUE"
            }
        if any(params):
            d.update(params)

        for lang in self.langs:
            d[self.title_attrs[lang]] = self.title_group.primary_title(lang)

        return d


class TocCategory(TocNode):
    """
    "category": "",
    "heCategory": hebrew_term(""),
    "contents": []
    """

    def __init__(self, serial=None, **kwargs):
        self._category_object = kwargs.pop("category_object", None)
        super().__init__(serial, **kwargs)
        if self._category_object:
            self.add_primary_titles(
                self._category_object.get_primary_title("en"), self._category_object.get_primary_title("he")
            )
            if getattr(self._category_object, "isPrimary", False):
                self.isPrimary = True
            if getattr(self._category_object, "searchRoot", False):
                self.searchRoot = self._category_object.searchRoot
            for field in ("enDesc", "heDesc", "enShortDesc", "heShortDesc"):
                setattr(self, field, getattr(self._category_object, field, ""))
        if hasattr(self._category_object, "order"):
            self.order = self._category_object.order

    optional_param_keys = [
        "order",
        "enComplete",
        "heComplete",
        "enDesc",
        "heDesc",
        "enShortDesc",
        "heShortDesc",
        "isPrimary",
        "searchRoot",
    ]

    title_attrs = {"he": "heCategory", "en": "category"}

    def get_category_object(self):
        return self._category_object


class TocTextIndex(TocNode):
    """
    categories: Array(2)
    dependence: false
    firstSection: "Mishnah Eruvin 1"
    heTitle: "משנה עירובין"
    order: 13
    primary_category: "Mishnah"
    title: "Mishnah Eruvin"
    enComplete: true
    heComplete: true
    """

    thin_keys = ["order"]

    def __init__(self, serial=None, **kwargs):
        self._index_object = kwargs.pop("index_object", None)
        super().__init__(serial, **kwargs)
        if hasattr(self._index_object, "order"):
            self.order = self._index_object.order[0]

    def get_index_object(self):
        return self._index_object

    def serialize(self, **kwargs):
        d = super().serialize(**kwargs)
        serialization_options = kwargs.get("serialization_options") or text.TocSerializationOptions(
            include_first_section=False,
            include_flags=False,
            include_base_texts=True,
            include_authors=False,
        )
        if serialization_options.include_authors and self._index_object:
            authors = self._index_object.toc_contents(serialization_options=serialization_options).get("authors")
            if authors:
                d["authors"] = authors
        return d

    optional_param_keys = [
        "categories",
        "dependence",
        "firstSection",
        "order",
        "primary_category",
        "heComplete",
        "enComplete",
        "enShortDesc",
        "heShortDesc",
        "collectiveTitle",
        "base_text_titles",
        "base_text_mapping",
        "heCollectiveTitle",
        "authors",
        "commentator",
        "heCommentator",
        "refs_to_base_texts",
        "base_text_order",
        "hidden",
        "corpus",
    ]
    title_attrs = {"en": "title", "he": "heTitle"}


class TocCollectionNode(TocNode):
    """
    categories: Array(2)
    name: "Some Collection"
    slug: "collection-slug"
    isCollection: true
    enComplete: true
    heComplete: true
    """

    def __init__(self, serial=None, collection_object=None, **kwargs):
        if collection_object:
            self._collection_object = collection_object
            c_contents = collection_object.contents()
            serial = {
                "categories": c_contents["toc"]["categories"],
                "name": c_contents["name"],
                "slug": c_contents["slug"],
                "title": c_contents["toc"]["collectiveTitle"]["en"]
                if "collectiveTitle" in c_contents["toc"]
                else c_contents["toc"]["title"],
                "heTitle": c_contents["toc"]["collectiveTitle"]["he"]
                if "collectiveTitle" in c_contents["toc"]
                else c_contents["toc"]["heTitle"],
                "enShortDesc": c_contents["toc"].get("enShortDesc", ""),
                "heShortDesc": c_contents["toc"].get("heShortDesc", ""),
                "isCollection": True,
                "enComplete": True,
                "heComplete": True,
            }
        elif serial:
            self._collection_object = collection.Collection().load({"slug": serial["slug"]})

        super().__init__(serial)

    def get_collection_object(self):
        return self._collection_object

    def serialize(self, **kwargs):
        d = super().serialize()
        d["nodeType"] = "TocCollectionNode"
        return d

    required_param_keys = [
        "categories",
        "name",
        "slug",
        "title",
        "heTitle",
        "isCollection",
    ]

    optional_param_keys = [
        "order",
        "heComplete",
        "enComplete",
        "enShortDesc",
        "heShortDesc",
    ]

    title_attrs = {
        "en": "title",
        "he": "heTitle",
    }
