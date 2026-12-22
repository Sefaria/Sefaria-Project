import re
import unicodedata

from sefaria.model import *
from sefaria.model.abstract import AbstractMongoRecord
from sefaria.model.marked_up_text_chunk import MarkedUpTextChunkSet
from sefaria.model.schema import DictionaryNode
from sefaria.sheets import save_sheet
from sefaria.system.database import db
from sefaria.system.exceptions import InputError
from sefaria.utils.util import list_depth, traverse_dict_tree

"""

To get the existing schema nodes to pass into these functions, easiest is likely:
Ref("...").index_node


Todo: (still?)
    Clean system from old refs:
        links to commentary
        transx reqs
        elastic search
        varnish
"""


def _on_postgres():
    return Version._on_postgres()


def _postgres_unit(label):
    """One unit of work for a whole schema helper on Postgres (its index save and the text that moves with it are
    one transaction: text_model/repository/write_unit.py); a no-op context on MongoDB."""
    import contextlib

    if not _on_postgres():
        return contextlib.nullcontext()
    from text_model.repository.write_unit import write_unit

    return write_unit(label)


def _structure_change(content_moves=None, readdress=None):
    """On Postgres the index save of a helper moves the text with the nodes (write_library.structure_change)."""
    from text_model.repository.write_library import structure_change

    return structure_change(content_moves=content_moves, readdress=readdress)


def handle_dependant_indices(title):
    """
    A generic method for handling dependant commentaries for methods in this package
    :param title: Title of book being changed
    """
    dependant_indices = library.get_dependant_indices(
        title, dependence_type="commentary", structure_match=True, full_records=True
    )
    if len(dependant_indices) == 0:
        return

    print(
        "{}Warning! Commentary linking will be removed for {} texts{}".format(
            "\033[93m", len(dependant_indices), "\033[0m"
        )
    )  # The text prints in yellow

    for record in dependant_indices:
        record.base_text_mapping = None
        record.save()


def insert_last_child(new_node, parent_node):
    return attach_branch(new_node, parent_node, len(parent_node.children))


def insert_first_child(new_node, parent_node):
    return attach_branch(new_node, parent_node, 0)


def attach_branch(new_node, parent_node, place=0):
    """
    :param new_node: A schema node tree to attach
    :param parent_node: The parent to attach it to
    :param place: The index of the child before which to insert, so place=0 inserts at the front of the list, and place=len(parent_node.children) inserts at the end
    :return:
    """
    assert isinstance(new_node, SchemaNode)
    assert isinstance(parent_node, SchemaNode)
    assert place <= len(parent_node.children)

    index = parent_node.index

    with _postgres_unit(f"attach_branch:{index.title}"):
        # Add node to versions & commentary versions (on Postgres an empty node holds no rows: nothing to write)
        vs = [] if _on_postgres() else list(index.versionSet())
        for v in vs:
            pc = v.content_node(parent_node)
            pc[new_node.key] = new_node.create_skeleton()
            v.save(override_dependencies=True)

        # Update Index schema and save
        parent_node.children.insert(place, new_node)
        new_node.parent = parent_node
        new_node.index = parent_node.index

        index.save(override_dependencies=True)
    library.rebuild()
    refresh_version_state(index.title)

    handle_dependant_indices(index.title)


def remove_branch(node, handle_dependencies=True):
    """
    This will delete any text in `node`
    :param node: SchemaNode to remove
    :param handle_dependencies: When True (the default), clears base_text_mapping on every
        structure-matched commentary, which disables their automatic commentary linking.
        That is the right call for a structural change that leaves the base/commentary
        mapping invalid.  Pass False when base text and commentaries are being changed in
        lockstep and the mapping stays correct, so it is not thrown away needlessly.
    :return:
    """
    assert isinstance(node, SchemaNode)
    parent = node.parent
    assert parent
    index = node.index

    node.ref().linkset().delete()
    # TODO: commentary linkset

    with _postgres_unit(f"remove_branch:{index.title}"):
        # on Postgres the index save deletes the text of the removed node with the node (write_library._move_text)
        vs = [] if _on_postgres() else list(index.versionSet())
        for v in vs:
            assert isinstance(v, Version)
            pc = v.content_node(parent)
            del pc[node.key]
            v.save(override_dependencies=True)

        parent.children = [n for n in parent.children if n.key != node.key]

        index.save(override_dependencies=True)
    library.rebuild()
    refresh_version_state(index.title)

    if handle_dependencies:
        handle_dependant_indices(index.title)


def reorder_children(parent_node, new_order):
    """
    :param parent_node:
    :param new_order: List of child keys, in their new order
    :return:
    """
    # With this one, we can get away with just an Index change
    assert isinstance(parent_node, SchemaNode)
    child_dict = {n.key: n for n in parent_node.children}
    assert set(child_dict.keys()) == set(new_order)
    parent_node.children = [child_dict[k] for k in new_order]
    parent_node.index.save()


def merge_default_into_parent(parent_node):
    """
    In a case where a parent has only one child - a default child - this merges the two together into one Jagged Array node.

    Example Usage:
    >>> r = Ref('Mei HaShiloach, Volume II, Prophets, Judges')
    >>> merge_default_into_parent(r.index_node)

    :param parent_node:
    :return:
    """
    assert isinstance(parent_node, SchemaNode)
    assert len(parent_node.children) == 1
    assert parent_node.has_default_child()
    default_node = parent_node.get_default_child()
    # assumption: there's a grandparent.  todo: handle the case where the parent is the root node of the schema
    is_root = True
    if parent_node.parent:
        is_root = False
        grandparent_node = parent_node.parent
    index = parent_node.index
    parent_address = tuple(parent_node.version_address())

    # Repair all versions (on Postgres the text moves with the node at the index save below)
    vs = [] if _on_postgres() else list(index.versionSet())
    for v in vs:
        assert isinstance(v, Version)
        if is_root:
            v.chapter = v.chapter["default"]
        else:
            grandparent_version_dict = v.sub_content(grandparent_node.version_address())
            grandparent_version_dict[parent_node.key] = grandparent_version_dict[parent_node.key]["default"]
        v.save(override_dependencies=True)

    # Rebuild Index
    new_node = JaggedArrayNode()
    new_node.key = parent_node.key
    new_node.title_group = parent_node.title_group
    new_node.sectionNames = default_node.sectionNames
    new_node.addressTypes = default_node.addressTypes
    new_node.depth = default_node.depth
    if is_root:
        index.nodes = new_node
    else:
        grandparent_node.children = [c if c.key != parent_node.key else new_node for c in grandparent_node.children]

    # Save index and rebuild library
    with (
        _postgres_unit(f"merge_default_into_parent:{index.title}"),
        _structure_change(content_moves={(*parent_address, "default"): parent_address}),
    ):
        index.save(override_dependencies=True)
    library.rebuild()
    refresh_version_state(index.title)

    handle_dependant_indices(index.title)


# TODO: Can we share code with this method and the next?
def convert_jagged_array_to_schema_with_default(ja_node):
    from sefaria.model.schema import TitleGroup

    assert isinstance(ja_node, JaggedArrayNode)
    assert len(ja_node.children) == 0
    parent = ja_node.parent
    assert parent, "Use convert_simple_index_to_complex instead."
    assert isinstance(parent, SchemaNode)
    index = ja_node.index
    ja_address = tuple(ja_node.version_address())

    vs = [] if _on_postgres() else list(index.versionSet())
    for v in vs:
        assert isinstance(v, Version)
        old_parent_content = v.content_node(parent)
        content = old_parent_content.pop(ja_node.key)  # Pop old JA content off
        old_parent_content[ja_node.key] = {"default": content}  # Re-add it as a default node
        v.save(override_dependencies=True)

    # Find place of ja_node in parent's children
    index_of_ja_node = parent.children.index(ja_node)

    # Build new schema
    new_parent = SchemaNode()
    new_parent.title_group = ja_node.title_group
    new_parent.key = ja_node.key
    ja_node.title_group = TitleGroup()
    ja_node.key = "default"
    ja_node.default = True

    # Rework the family tree
    new_parent.append(ja_node)
    parent.children[index_of_ja_node] = new_parent
    new_parent.parent = parent

    with (
        _postgres_unit(f"convert_jagged_array_to_schema_with_default:{index.title}"),
        _structure_change(content_moves={ja_address: (*ja_address, "default")}),
    ):
        index.save(override_dependencies=True)
    library.rebuild()
    refresh_version_state(index.title)
    handle_dependant_indices(index.title)


def convert_simple_index_to_complex(index):
    """
    The target complex text will have a 'default' node.
    All refs to this text should remain good.
    :param index:
    :return:
    """
    from sefaria.model.schema import TitleGroup

    assert isinstance(index, Index)

    ja_node = index.nodes
    assert isinstance(ja_node, JaggedArrayNode)

    # Repair all version (on Postgres the text moves with the node at the index save below)
    vs = [] if _on_postgres() else list(index.versionSet())
    for v in vs:
        assert isinstance(v, Version)
        v.chapter = {"default": v.chapter}
        v.save(override_dependencies=True)

    # Build new schema
    new_parent = SchemaNode()
    new_parent.title_group = ja_node.title_group
    new_parent.key = ja_node.key
    ja_node.title_group = TitleGroup()
    ja_node.key = "default"
    ja_node.default = True

    # attach to index record
    new_parent.append(ja_node)
    index.nodes = new_parent

    with (
        _postgres_unit(f"convert_simple_index_to_complex:{index.title}"),
        _structure_change(content_moves={(): ("default",)}),
    ):
        index.save(override_dependencies=True)
    library.rebuild()
    refresh_version_state(index.title)

    handle_dependant_indices(index.title)


def prepare_ja_for_children(ja):
    """
    JaggedArrayNodes can have children. However, when creating an empty JA and attaching it to a SchemaNode via attach_branch(),
    the content_node corresponding to the JA in each Version will be an empty array. We need this to a dict so we can add children.
    """
    assert isinstance(ja, JaggedArrayNode)
    vs = list(ja.index.versionSet())
    for v in vs:
        assert isinstance(v, Version)
        content_node = v.content_node(ja)
        if isinstance(content_node, dict):
            print("JA is already prepared for children")
            return

        assert isinstance(content_node, list) and len(content_node) == 0, (
            "JA's content node must be a list and be empty in order to prepare for children"
        )
        # convert content node to dict so it can have children (aka, IVF)
        v.sub_content(ja.version_address(), value={})
        v.save()


def change_parent(node, new_parent, place=0, exact_match=False):
    """
    :param node:
    :param new_parent:
    :param place: The index of the child before which to insert, so place=0 inserts at the front of the list, and place=len(parent_node.children) inserts at the end
    :param exact_match: if True, if there are two links, "X" and "Y on X", changing "X" will not also change "Y on X"
    :return:
    """
    assert isinstance(node, SchemaNode)
    assert isinstance(new_parent, SchemaNode)
    assert place <= len(new_parent.children)
    old_parent = node.parent
    index = new_parent.index

    old_normal_form = node.ref().normal()
    linkset = list(node.ref().linkset())

    vs = list(index.versionSet())
    for v in vs:
        assert isinstance(v, Version)
        old_parent_content = v.content_node(old_parent)
        content = old_parent_content.pop(node.key)
        new_parent_content = v.content_node(new_parent)
        new_parent_content[node.key] = content
        v.save(override_dependencies=True)

    old_parent.children = [n for n in old_parent.children if n.key != node.key]
    new_parent.children.insert(place, node)
    node.parent = new_parent
    new_normal_form = node.ref(force_update=True).normal()

    index.save(override_dependencies=True)
    library.rebuild()

    for link in linkset:
        if exact_match:
            link.refs = [
                ref.replace(old_normal_form, new_normal_form) if ref.startswith(old_normal_form) else ref
                for ref in link.refs
            ]
        else:
            link.refs = [ref.replace(old_normal_form, new_normal_form) for ref in link.refs]
        link.save()
    # TODO: commentary linkset

    refresh_version_state(index.title)

    handle_dependant_indices(index.title)


def refresh_version_state(title):
    """
    ** VersionState is *not* altered on Index save.  It is only created on Index creation.
    ^ It now seems that VersionState is referenced on Index save

    VersionState is *not* automatically updated on Version save.
    The VersionState update on version save happens in texts_api().
    VersionState.refresh() assumes the structure of content has not changed.
    To regenerate VersionState, we save the flags, delete the old one, and regenerate a new one.
    """

    vs = VersionState(title)
    flags = vs.flags
    vs.delete()
    VersionState(title, {"flags": flags})


def change_node_title(snode, old_title, lang, new_title, ignore_cascade=False):
    """
    Changes the title of snode specified by old_title and lang, to new_title.
    If the title changing is the primary english title, cascades to all of the impacted objects
    :param snode:
    :param old_title:
    :param lang:
    :param new_title:
    :param ignore_cascade:
    :return:
    """

    def rewriter(string):
        return string.replace(old_title, new_title)

    def needs_rewrite(string, *args):
        return string.find(old_title) >= 0 and snode.index.title in string

    if old_title == snode.primary_title(lang=lang):
        snode.add_title(new_title, lang, replace_primary=True, primary=True)
        snode.index.save()
        library.refresh_index_record_in_cache(snode.index)
        if lang == "en" and not ignore_cascade:
            cascade(snode.index.title, rewriter=rewriter, needs_rewrite=needs_rewrite)
    else:
        snode.add_title(new_title, lang)

    snode.remove_title(old_title, lang)

    snode.index.save(override_dependencies=True)
    library.refresh_index_record_in_cache(snode.index)


"""
def change_char_node_titles(index_title, bad_char, good_char, lang):
    '''
     Replaces all instances of bad_char with good_char in all node titles in the book titled index_title.
    If the title changing is the primary english title, cascades to all of the impacted objects
    :param index_title:
    :param bad_char:
    :param good_char:
    :param lang:
    :return:
    '''


    def callback(node, **kwargs):
        titles = node.get_titles_object()
        for each_title in titles:
            if each_title['lang'] == lang and 'primary' in each_title and each_title['primary']:
                title = each_title['text']

        change_node_title(snode, old_title,lang)

    root = library.get_index(index_title).nodes
    root.traverse_tree(callback, False)



    def recurse(node):
        if 'nodes' in node:
            for each_one in node['nodes']:
                recurse(each_one)
        elif 'default' not in node:

            if 'title' in node:
                node['title'] = node['title'].replace(bad_char, good_char)
            if 'titles' in node:
                which_one = -1
                if node['titles'][0]['lang'] == lang:
                    which_one = 0
                elif len(node['titles']) > 1 and node['titles'][1]['lang'] == lang:
                    which_one = 1
                if which_one >= 0:
                    node['titles'][which_one]['text'] = node['titles'][which_one]['text'].replace(bad_char, good_char)

    data = library.get_index(title).nodes.serialize()
    recurse(data)
    return data
"""


def change_node_structure(ja_node, section_names, address_types=None, upsize_in_place=False):
    """
    Updates the structure of a JaggedArrayNode to the depth specified by the length of sectionNames.

    When increasing size, any existing text will become the first segment of the new level
    ["One", "Two", "Three"] -> [["One"], ["Two"], ["Three"]]

    When decreasing size, information is lost as any existing segments are concatenated with " "
    [["One1", "One2"], ["Two1", "Two2"], ["Three1", "Three2"]] - >["One1 One2", "Two1 Two2", "Three1 Three2"]

    A depth 0 text (i.e. a single string or an empty list) will be treated as if upsize_in_place was set to True

    :param ja_node: JaggedArrayNode to be edited. Must be instance of class: JaggedArrayNode

    :param section_names: sectionNames parameter of restructured node. This determines the depth
    :param address_types: address_type parameter of restructured node. Defaults to ['Integer'] * len(sectionNames)

    :param upsize_in_place: If True, existing text will stay in tact, but be wrapped in new depth:
    ["One", "Two", "Three"] -> [["One", "Two", "Three"]]
    """

    assert isinstance(ja_node, JaggedArrayNode)
    assert len(section_names) > 0

    if hasattr(ja_node, "lengths"):
        print("WARNING: This node has predefined lengths!")
        del ja_node.lengths

    # `delta` is difference in depth.  If positive, we're adding depth.
    delta = len(section_names) - len(ja_node.sectionNames)
    if upsize_in_place:
        assert delta > 0

    if address_types is None:
        address_types = ["Integer"] * len(section_names)
    else:
        assert len(address_types) == len(section_names)

    def fix_ref(ref_string):
        """
        Takes a string from link.refs and updates to reflect the new structure.
        Uses the delta parameter from the main function to determine how to update the ref.
        `delta` is difference in depth.  If positive, we're adding depth.
        :param ref_string: A string which can be interpreted as a valid Ref
        :return: string
        """
        if delta == 0:
            return ref_string

        d = Ref(ref_string)._core_dict()

        if delta < 0:  # Making node shallower
            for i in range(-delta):
                if len(d["sections"]) == 0:
                    break
                d["sections"].pop()
                d["toSections"].pop()

                # else, making node deeper
        elif upsize_in_place:
            for i in range(delta):
                d["sections"].insert(0, 1)
                d["toSections"].insert(0, 1)
        else:
            for i in range(delta):
                d["sections"].append(1)
                d["toSections"].append(1)

        return Ref(_obj=d).normal()

    identifier = ja_node.ref().regex(anchored=False)

    def needs_fixing(ref_string, *args):
        if re.search(identifier, ref_string) is None:
            return False
        return True

    # For downsizing, refs will become invalidated in their current state, so changes must be made before the
    # structure change.
    if delta < 0:
        cascade(ja_node.ref(), rewriter=fix_ref, needs_rewrite=needs_fixing)
        # cascade updates the index record, ja_node index gets stale
        ja_node.index = library.get_index(ja_node.index.title)

    ja_node.sectionNames = section_names
    ja_node.addressTypes = address_types
    ja_node.depth = len(section_names)
    ja_node._regexes = {}
    ja_node._init_address_classes()
    index = ja_node.index
    # on Postgres the text is re-addressed (or, made shallower, joined) with the node at the index save, in the
    # same unit (write_library._move_text): no version is read or rewritten below
    with (
        _postgres_unit(f"change_node_structure:{index.title}"),
        _structure_change(readdress={tuple(ja_node.version_address()): (delta, upsize_in_place)}),
    ):
        index.save(override_dependencies=True)
    print("Index Saved")
    library.refresh_index_record_in_cache(index)
    # ensure the index on the ja_node object is updated with the library refresh
    ja_node.index = library.get_index(ja_node.index.title)

    vs = [] if _on_postgres() else list(index.versionSet())
    print("Updating Versions")
    for v in vs:
        assert isinstance(v, Version)

        if v.get_index() == index:
            chunk = TextChunk(ja_node.ref(), lang=v.languageFamilyName, vtitle=v.versionTitle, direction=v.direction)
        else:
            library.refresh_index_record_in_cache(v.get_index())
            ref_name = ja_node.ref().normal()
            ref_name = ref_name.replace(index.title, v.get_index().title)
            chunk = TextChunk(Ref(ref_name), lang=v.languageFamilyName, vtitle=v.versionTitle, direction=v.direction)
        ja = chunk.ja()
        if ja.get_depth() == 0:
            continue

        if upsize_in_place:
            wrapper = chunk.text
            for i in range(delta):
                wrapper = [wrapper]
            chunk.text = wrapper
            chunk.save()

        else:
            # we're going to save directly on the version to avoid weird mid change Ref bugs
            new_text = ja.resize(delta).trim_ending_whitespace().array()
            if isinstance(v.chapter, dict):  # complex text
                version_address = ja_node.version_address()
                parent = traverse_dict_tree(v.chapter, version_address[:-1])
                parent[version_address[-1]] = new_text
            else:
                v.chapter = new_text
            v.save()

    # For upsizing, we are editing refs to a structure that would not be valid till after the change, therefore
    # cascading must be performed here
    if delta > 0:
        cascade(ja_node.ref(), rewriter=fix_ref, needs_rewrite=needs_fixing)

    library.rebuild()
    refresh_version_state(index.title)

    handle_dependant_indices(index.title)


def cascade(
    ref_identifier, rewriter=lambda x: x, needs_rewrite=lambda *args: True, skip_history=False, ref_patterns=None
):
    """
    Changes to indexes requires updating any and all data that reference that index. This routine will take a rewriter
     function and run it on every location that references the updated index.
    :param ref_identifier: Ref or String that can be used to implement a ref (an Index level Ref?  Or Deeper?)
    :param rewriter: f(String)->String. callback function used to update the field.
    :param needs_rewrite: f(String, Object)->Boolean. Criteria for which a save will be triggered. If not set, routine will trigger a save for
    every item within the set
    :param skip_history: Set to True to skip history updates
    :param ref_patterns: The patterns the records are found by, when they are not those of `ref_identifier` as it is
    now (a conversion that has already replaced the structure the stored refs were written in)
    """

    def generic_rewrite(
        model_set,
        attr_name="ref",
        sub_attr_name=None,
    ):
        """
        Generic routine to take any derivative of AbstractMongoSet and update the fields outlined by attr_name using
        the callback function rewriter.

        This routine is heavily inspired by SegmentSplicer._generic_set_rewrite
        :param model_set: Derivative of AbstractMongoSet
        :param attr_name: name of attribute to update
        :param sub_attr_name: Use to update nested attributes
        :return:
        """

        for record in model_set:
            assert isinstance(record, AbstractMongoRecord)
            if sub_attr_name is None:
                refs = getattr(record, attr_name)
            else:
                intermediate_obj = getattr(record, attr_name)
                refs = intermediate_obj[sub_attr_name]

            if isinstance(refs, list):
                needs_save = False
                for ref_num, ref in enumerate(refs):
                    if needs_rewrite(ref, record):
                        needs_save = True
                        refs[ref_num] = rewriter(ref)
                if needs_save:
                    try:
                        record.save()
                    except InputError as e:
                        print(f"Bad Data Found: {refs}")
                        print(e)
            else:
                if needs_rewrite(refs, record):
                    if sub_attr_name is None:
                        setattr(record, attr_name, rewriter(refs))
                    else:
                        intermediate_obj[sub_attr_name] = rewriter(refs)

                    try:
                        record.save()
                    except InputError as e:
                        print(f"Bad Data Found: {refs}")
                        print(e)

    def clean_sheets(sheets_to_update):

        def rewrite_source(source):
            requires_save = False
            if "ref" in source:
                original_tref = source["ref"]
                try:
                    rewrite = needs_rewrite(source["ref"])
                except (InputError, ValueError) as e:
                    print("needs_rewrite method threw exception:", source["ref"], e)
                    rewrite = False
                if rewrite:
                    requires_save = True
                    try:
                        source["ref"] = rewriter(source["ref"])
                    except (InputError, ValueError) as e:
                        print("rewriter threw exception:", source["ref"], e)
                    if source["ref"] != original_tref and not Ref.is_ref(source["ref"]):
                        print("rewiter created an invalid Ref:", source["ref"])
            if "subsources" in source:
                for subsource in source["subsources"]:
                    requires_save = rewrite_source(subsource) or requires_save
            return requires_save

        for sid in sheets_to_update:
            needs_save = False
            sheet = db.sheets.find_one({"id": sid})
            if not sheet:
                print(f"Likely error - can't load sheet {sid}")
            for source in sheet["sources"]:
                if rewrite_source(source):
                    needs_save = True
            if needs_save:
                sheet["lastModified"] = sheet["dateModified"]
                save_sheet(sheet, sheet["owner"], search_override=True)

    def update_alt_structs(index):

        assert isinstance(index, Index)
        if not index.has_alt_structures():
            return
        needs_save = False

        for name, struct in index.get_alt_structures().items():
            for map_node in struct.get_leaf_nodes():
                assert map_node.depth <= 1, "Need to write some code to handle alt structs with depth > 1!"
                wr = map_node.wholeRef
                if needs_rewrite(wr):
                    needs_save = True
                    map_node.wholeRef = rewriter(wr)
                if hasattr(map_node, "refs"):
                    for ref_num, ref in enumerate(map_node.refs):
                        if needs_rewrite(ref):
                            needs_save = True
                            map_node.refs[ref_num] = rewriter(ref)
        if needs_save:
            index.save()

    if isinstance(ref_identifier, str):
        ref_identifier = Ref(ref_identifier)
    assert isinstance(ref_identifier, Ref)

    identifier = ref_patterns or ref_identifier.regex(anchored=False, as_list=True)

    # titles = re.compile(identifier)

    def construct_query(attribute, queries):

        query_list = [{attribute: {"$regex": "^" + query}} for query in queries]
        return {"$or": query_list}

    # On Postgres the records of the text model point at chunks, anchors and nodes, not at ref strings: a title or
    # structure change carries them along by key (complete-model.md Decided 58), so only the records that stay in
    # MongoDB (notes, user history, ref data, garden stops, sheets, linker spans) are rewritten here.
    print("Updating Links")
    if not Link._on_postgres():
        generic_rewrite(LinkSet(construct_query("refs", identifier)), attr_name="refs")
    print("Updating Notes")
    generic_rewrite(NoteSet(construct_query("ref", identifier)))
    print("Updating User History")
    generic_rewrite(UserHistorySet(construct_query("ref", identifier)))
    print("Updating User Last Places")
    generic_rewrite(UserLastPlaceSet(construct_query("ref", identifier)))
    print("Updating Ref Data")
    generic_rewrite(RefDataSet(construct_query("ref", identifier)))
    print("Updating Topic Links")
    # The second pass QUERIES on expandedRefs but REWRITES 'ref' (generic_rewrite's
    # default attr_name) — a second net for records the first query missed.  Rewriting
    # the primary ref is the point: RefTopicLink._normalize() regenerates expandedRefs
    # from it on every save, so writing the expansion directly would be overwritten.
    if not RefTopicLink._on_postgres():
        generic_rewrite(RefTopicLinkSet(construct_query("ref", identifier)))
        generic_rewrite(RefTopicLinkSet(construct_query("expandedRefs", identifier)))
    print("Updating Garden Stops")
    generic_rewrite(GardenStopSet(construct_query("ref", identifier)))
    print("Updating Sheets")
    clean_sheets([s["id"] for s in db.sheets.find(construct_query("sources.ref", identifier), {"id": 1})])
    print("Updating Alternate Structs")
    update_alt_structs(ref_identifier.index)
    print("Updating Marked Up Text Chunks")
    generic_rewrite(MarkedUpTextChunkSet(construct_query("ref", identifier)))
    print("Updating Manuscripts")
    if not ManuscriptPage._on_postgres():
        generic_rewrite(ManuscriptPageSet(construct_query("contained_refs", identifier)), attr_name="contained_refs")
        generic_rewrite(ManuscriptPageSet(construct_query("expanded_refs", identifier)), attr_name="expanded_refs")
    print("Updating WebPages")
    # Same shape as the Topic Links pair above: query on expandedRefs, but rewrite the
    # primary 'refs', because WebPage._normalize() recomputes expandedRefs from refs.
    # (_normalize runs inside every save() — see AbstractMongoRecord.save — so it is not
    # something a caller can sequence around; every save here recomputes the expansion.)
    #
    # CAVEAT FOR DOWNSIZING CALLERS.  A downsize has to cascade BEFORE the structure
    # changes, because the old refs stop resolving once it does — change_node_structure()
    # does exactly this in its `delta < 0` branch.  That ordering means the expansions
    # recomputed here are built from the OLD text.
    #
    # For a segment-level primary ref that is harmless: the rewriter changed the ref, so
    # the fresh expansion is correct.  It is NOT harmless for a section-level or ranged
    # primary ref ('Seder Olam Rabbah 9'), which no segment rewriter matches — the ref
    # keeps its value, the expansion is regenerated unchanged from the pre-resize text,
    # and it will still list a segment that the resize is about to delete.  Nothing here
    # revisits it, so a downsizing caller must re-save the affected records afterwards.
    #
    # ManuscriptPage above is the exception: nothing recomputes its expanded_refs on save,
    # so rewriting that field directly is both necessary and effective.
    if not WebPage._on_postgres():
        generic_rewrite(WebPageSet(construct_query("refs", identifier)), attr_name="refs")
        generic_rewrite(WebPageSet(construct_query("expandedRefs", identifier)), attr_name="refs")
    if not skip_history and not History._on_postgres():
        print("Updating History")
        generic_rewrite(HistorySet(construct_query("ref", identifier), sort=[("ref", 1)]))
        generic_rewrite(
            HistorySet(construct_query("new.ref", identifier), sort=[("new.ref", 1)]),
            attr_name="new",
            sub_attr_name="ref",
        )
        generic_rewrite(
            HistorySet(construct_query("new.refs", identifier), sort=[("new.refs", 1)]),
            attr_name="new",
            sub_attr_name="refs",
        )
        generic_rewrite(
            HistorySet(construct_query("old.ref", identifier), sort=[("old.ref", 1)]),
            attr_name="old",
            sub_attr_name="ref",
        )
        generic_rewrite(
            HistorySet(construct_query("old.refs", identifier), sort=[("old.refs", 1)]),
            attr_name="old",
            sub_attr_name="refs",
        )


def generate_segment_mapping(title, mapping, output_file=None, mapped_title=lambda x: f"Complex {x}"):
    """
    :param title: title of Index record
    :param mapping: mapping is a dict where each key is a reference in the original simple Index and each value is a reference in the new complex Index
    such as mapping['Zohar 1:2a'] = 'Zohar, Genesis'
    :param output_file:
    :return segment_map: segment_map is the dict based on mapping

    The function takes each key/value pair in mapping and adds this key/value pair to the segment_map,
    and it also adds every possible key/value pair that are descendants of the key/value pairs in mapping to the segment_map.
    In the above example,
    segment_map['Zohar 1:2a'] = 'Zohar, Genesis'
    segment_map['Zohar 1:2a:1'] = 'Zohar, Genesis 1'
    segment_map['Zohar 1:2a:2'] = 'Zohar, Genesis 2'
    etc.

    :return segment_map:
    """

    segment_map = {}
    for orig_ref in mapping:
        orig_ref_str = orig_ref
        orig_ref = Ref(orig_ref)
        refs = []

        # now create an array, refs that holds the orig_ref in addition to all of its children
        if orig_ref.is_range():
            depth = orig_ref.range_depth()
            if depth == 1:
                refs = orig_ref.range_list()
            elif depth == 2:
                top_level_refs = orig_ref.split_spanning_ref()
                segment_refs = orig_ref.range_list()
                refs = top_level_refs + segment_refs
            elif depth == 3:
                top_level_refs = orig_ref.split_spanning_ref()
                section_refs = orig_ref.range_list()
                segment_refs = orig_ref.as_ranged_segment_ref().range_list()
                refs = top_level_refs + section_refs + segment_refs
        else:
            refs = orig_ref.all_subrefs()
            if len(refs) > 0 and not refs[0].is_segment_level():
                len_refs = len(refs)
                segment_refs = []
                for i in range(len_refs):
                    segment_refs += refs[i].all_subrefs()
                assert segment_refs[0].is_segment_level()
                refs += segment_refs
            refs += [orig_ref]

        # segment_value is the value of the mapping that the user inputted
        segment_value = mapped_title(mapping[orig_ref_str])

        # now iterate over the refs and create the key/value pairs to put into segment_map
        for each_ref in refs:
            assert each_ref not in segment_map, f"Invalid map ranges: Two overlap at reference {each_ref}"
            if each_ref == orig_ref:
                segment_map[each_ref.normal()] = segment_value
            else:
                """
                get in_terms_of() info to construct a string that represents the complex index's new reference.
                construct the new reference by appending the results of in_terms_of() onto
                segment_value -- where segment_value is the value that the parameter, mapping, returns for the key of orig_ref
                """
                append_arr = each_ref.in_terms_of(orig_ref)
                assert append_arr, f"{each_ref} cannot be computed to be in_terms_of() {orig_ref}"
                segment_ref = Ref(segment_value)
                core_dict = segment_ref._core_dict()
                core_dict["sections"] += append_arr
                core_dict["toSections"] += append_arr

                segment_map[each_ref.normal()] = Ref(_obj=core_dict).normal()

    # output results so that this map can be used again for other purposes
    if output_file:
        with open(output_file, "w") as output_file:
            for key in segment_map:
                output_file.write(f"KEY: {key}, VALUE: {segment_map[key]}" + "\n")
    return segment_map


def migrate_to_complex_structure(title, schema, mappings, validate_mapping=False):
    """
    Converts book that is simple structure to complex.
    :param title: title of book
    :param schema: the new complex structure schema, must be JSON
    :param mappings: a dictionary mapping references from simple structure to references in complex structure
                    For example:
        mappings = {"Midrash Tanchuma 1:1": "Midrash Tanchuma, Bereshit",
                    "Midrash Tanchuma 1:2": "Midrash Tanchuma, Noach",
                    ...
                    "Midrash Tanchuma 2:1": "Midrash Tanchuma, Shemot"}
    :return:
    """

    if _on_postgres():
        return _migrate_to_complex_structure_postgres(title, schema, mappings)

    def needs_rewrite(ref, *args):
        try:
            return Ref(ref).index.title == title
        except InputError:
            return False

    def rewriter(ref):
        ref = Ref(ref)
        if ref.is_range():
            start = ref.starting_ref().normal()
            end = ref.ending_ref().normal()
            if start in segment_map and end in segment_map:
                return Ref(segment_map[start]).to(Ref(segment_map[end])).normal()
            if start in segment_map:
                return segment_map[start]
            if end in segment_map:
                return segment_map[end]
            return f"Complex {ref.normal()}"
        if ref.normal() not in segment_map:
            return f"Complex {ref.normal()}"
        return segment_map[ref.normal()]

    print("begin conversion")
    # TODO: add method on model.Index to change all 3 (title, nodes.key and nodes.primary title)

    # create a new index with a temp file #make sure to later add all the alternate titles
    old_index = Index().load({"title": title})
    new_index_contents = {"title": title, "categories": old_index.categories, "schema": schema}
    for attr in Index.optional_attrs:
        if attr == "schema":
            continue
        if hasattr(old_index, attr):
            new_index_contents[attr] = getattr(old_index, attr)

    # TODO: these are ugly hacks to create a temp index
    temp_index = Index(new_index_contents)
    en_title = temp_index.get_title("en")
    temp_index.title = f"Complex {en_title}"
    he_title = temp_index.get_title("he")
    temp_index.set_title(f"{he_title} זמני", "he")
    temp_index.save()
    # the rest of the title variants need to be copied as well but it will create conflicts while the orig index exists, so we do it after removing the old index in completely_delete_index_and_related.py

    # create versions for the main text
    versions = VersionSet({"title": title})
    try:
        migrate_versions_of_text(versions, mappings, title, temp_index.title, temp_index)
    except InputError as e:
        temp_index.delete()
        print(str(e))
        raise e

    # are there commentaries? Need to move the text for them to conform to the new structure
    # basically a repeat process of the above, sans creating the index record
    # duplicate versionstate
    # TODO: untested
    vstate_old = VersionState().load({"title": title})
    vstate_new = VersionState(temp_index)
    vstate_new.flags = vstate_old.flags
    vstate_new.save()

    segment_map = generate_segment_mapping(title, mappings, "output_" + title + "_.txt")
    cascade(title, rewriter, needs_rewrite)

    handle_dependant_indices(title)

    Index().load({"title": title}).delete()

    # re-name the temporary index, "Complex ..." to the original title
    i = library.get_index(f"Complex {en_title}")
    i.set_title(title)
    i.set_title(he_title, lang="he")
    i.save()


def _migrate_to_complex_structure_postgres(title, schema, mappings):
    """`migrate_to_complex_structure` on Postgres (complex-model.md Decided 64). MongoDB builds a second index, copies
    the text into it section by section, rewrites every ref from the old index to the new one, deletes the old index
    and renames the new one. Here the work stays the work it is: its index is saved with the new schema, and each
    placement of the old node moves to the node and address its section is mapped to, in one unit of work. The
    chunks keep their identity, so versions (with all their fields), text, text history, version-state flags, links,
    topic links and resources follow by key; only the records that stay in MongoDB (notes, user history, sheets,
    linker spans) have their ref strings rewritten, from the old ref of each chunk to its new one.

    What differs from MongoDB:
    * a mapped ref is a section or segment, or a range of segments inside one section (MongoDB also copies wider
      ranges); a wider range is refused;
    * an index with alternative structures is refused (their refs name the old structure; MongoDB leaves them
      pointing at refs that no longer parse);
    * text no mapping names is removed with its history archived by ref (MongoDB does not copy it either), and a
      record in MongoDB pointing at it keeps its old ref (MongoDB writes a ref of the temporary index into it)."""
    from sefaria.system.exceptions import BookNameError
    from text_model.repository import write_history, write_library
    from text_model.repository.addresses import AddressResolver
    from text_model.repository.write_unit import clear_repository_caches

    index = Index().load({"title": title})
    if index is None:
        raise BookNameError(f"No index titled {title}")
    old_root = index.nodes
    if not isinstance(old_root, JaggedArrayNode):
        raise InputError(f"{title} is not a simple text: migrate_to_complex_structure converts a simple structure")
    if index.has_alt_structures():
        raise InputError(
            f"{title} has alternative structures, whose refs name the structure that is being replaced: remove them "
            "before the conversion and add them again with refs of the new structure"
        )
    if getattr(old_root, "index_offsets_by_depth", None):
        raise InputError(f"{title} has index offsets: migrate_to_complex_structure does not convert them")

    sources = []  # (address prefix, (first, last) of a range of segments or None, the mapped ref, the ref it maps to)
    for orig, dest in mappings.items():
        oref = Ref(orig)
        if oref.index.title != title:
            raise InputError(f"{orig} is not a ref of {title}")
        if oref.is_range():
            if oref.range_index() != len(oref.sections) - 1 or len(oref.sections) != old_root.depth:
                raise InputError(f"{orig}: on Postgres a mapped range must be a range of segments inside one section")
            sources.append((tuple(oref.sections[:-1]), (oref.sections[-1], oref.toSections[-1]), oref.normal(), dest))
        else:
            sources.append((tuple(oref.sections), None, oref.normal(), dest))

    def ancestors(tref):
        """The normal refs of a segment ref and of the sections above it, nearest first."""
        oref = Ref(tref)
        out = [oref.normal()]
        d = oref._core_dict()
        while len(d["sections"]) > 1:
            d["sections"], d["toSections"] = d["sections"][:-1], d["toSections"][:-1]
            out.append(Ref(_obj=dict(d)).normal())
        return out

    old_patterns = Ref(title).regex(anchored=False, as_list=True)  # how the stored refs of the old structure look
    alias = _register_structure_alias(index)  # the old structure, to read the refs MongoDB's records still hold
    try:
        with _postgres_unit(f"migrate_to_complex_structure:{title}") as unit:
            work_id = write_library.work_id_for(unit, title)
            unit.lock_work(work_id)
            chunk_ids = [r[0] for r in unit.execute(
                "SELECT p.chunk_id FROM placement p JOIN chunk c USING (chunk_id) WHERE c.work_id = %s", (work_id,))]  # fmt: skip
            old_refs = {c: ancestors(r) for c, r in AddressResolver(unit.conn).chunk_refs(chunk_ids).items() if r}
            refs_before = write_history.history_chunk_refs(unit, work_id)

            index.schema = schema
            index._set_derived_attributes()  # the node tree of the new schema
            with write_library.parked_text() as parked:
                index.save(override_dependencies=True)
            moves = []
            for prefix, span, _orig, dest in sources:
                dref = Ref(dest)
                if dref.index.title != title or dref.is_range() or not isinstance(dref.index_node, JaggedArrayNode):
                    raise InputError(f"{dest} is not a place for text in the new structure of {title}")
                moves.append(((), prefix, span, tuple(dref.index_node.version_address()), tuple(dref.sections)))
            placed = write_library.place_parked_text(title, parked, moves, refs_before)
            clear_repository_caches()

            # old ref -> new ref, by chunk: the segments, and the sections above them down to the mapped ref
            segment_map = {}
            new_refs = AddressResolver(unit.conn).chunk_refs(list(old_refs))
            for chunk_id, old in old_refs.items():
                if not new_refs.get(chunk_id):
                    continue
                new = ancestors(new_refs[chunk_id])
                for old_ref, new_ref in zip(old, new):
                    segment_map.setdefault(old_ref, new_ref)
            for _prefix, _span, orig, dest in sources:
                segment_map[orig] = Ref(dest).normal()

            def old_ref_of(tref):
                """`tref` read in the old structure (through its alias), or None when it is no ref of it."""
                if not isinstance(tref, str) or not (tref == title or tref.startswith((title + " ", title + ","))):
                    return None
                try:
                    return Ref(alias + tref[len(title) :])
                except (InputError, IndexError, AssertionError, ValueError):
                    return None

            def key(oref):
                return title + oref.normal()[len(alias) :]

            def needs_rewrite(tref, *args):
                oref = old_ref_of(tref)
                if oref is None:
                    return False
                if oref.is_range():
                    return key(oref.starting_ref()) in segment_map or key(oref.ending_ref()) in segment_map
                return key(oref) in segment_map

            def rewriter(tref):
                oref = old_ref_of(tref)
                if oref is None:
                    return tref
                if oref.is_range():
                    start, end = segment_map.get(key(oref.starting_ref())), segment_map.get(key(oref.ending_ref()))
                    if start and end:
                        return Ref(start).to(Ref(end)).normal()
                    return start or end or tref
                return segment_map.get(key(oref), tref)

            cascade(title, rewriter, needs_rewrite, ref_patterns=old_patterns)
    finally:
        _unregister_structure_alias(alias)

    handle_dependant_indices(title)
    library.rebuild()
    return placed


def _register_structure_alias(index):
    """The structure `index` has now, known to the library under another title for the length of a conversion (in
    this process only; nothing is stored): the refs that records in MongoDB hold are refs of it, and stop parsing
    under the index's own title once the new structure is saved. Returns the alias title."""
    import copy

    doc = copy.deepcopy(index.contents(raw=True))
    alias = f"Simple {index.title}"
    he = next((t["text"] for t in doc["schema"].get("titles", []) if t.get("lang") == "he" and t.get("primary")), "")
    doc["title"] = alias
    doc["schema"]["key"] = alias
    doc["schema"]["titles"] = [
        {"lang": "en", "text": alias, "primary": True},
        {"lang": "he", "text": f"{he} פשוט", "primary": True},
    ]
    for attr in ("alt_structs", "base_text_titles", "base_text_mapping", "dependence", "collective_title"):
        doc.pop(attr, None)
    doc.pop("_id", None)
    library.add_index_record_to_cache(Index(doc), rebuild=False)
    return alias


def _unregister_structure_alias(alias):
    try:
        library.remove_index_record_from_cache(library.get_index(alias), rebuild=False)
    except Exception:  # noqa: BLE001 -- the alias lives in this process only; a failed removal must not hide an error
        pass
    Ref.clear_cache()


def migrate_versions_of_text(versions, mappings, orig_title, new_title, base_index):
    for i, version in enumerate(versions):
        print(version.versionTitle.encode("utf-8"))
        new_version_title = version.title.replace(orig_title, new_title)
        print(new_version_title)
        new_version = Version(
            {
                "chapter": base_index.nodes.create_skeleton(),
                "versionTitle": version.versionTitle,
                "versionSource": version.versionSource,
                "language": version.language,
                "title": new_version_title,
            }
        )
        for attr in [
            "status",
            "license",
            "method",
            "versionNotes",
            "priority",
            "digitizedBySefaria",
            "heversionSource",
        ]:
            value = getattr(version, attr, None)
            if value:
                setattr(new_version, attr, value)
        new_version.save()
        for orig_ref in mappings:
            # this makes the mapping contain the correct text/commentary title
            orig_ref = orig_ref.replace(orig_title, version.title)
            print(orig_ref)
            orRef = Ref(orig_ref)
            tc = orRef.text(direction=version.direction, vtitle=version.versionTitle)
            ref_text = tc.text

            # this makes the destination mapping contain both the correct text/commentary title
            # and have it changed to the temp index title
            dest_ref = mappings[orig_ref].replace(orig_title, version.title)
            dest_ref = dest_ref.replace(orig_title, new_title)
            print(dest_ref)

            dRef = Ref(dest_ref)
            ref_depth = dRef.range_index() if dRef.is_range() else len(dRef.sections)
            text_depth = 0 if isinstance(ref_text, str) else list_depth(ref_text)  # length hack to fit the correct JA
            implied_depth = ref_depth + text_depth
            desired_depth = dRef.index_node.depth
            for i in range(implied_depth, desired_depth):
                ref_text = [ref_text]

            new_tc = dRef.text(direction=version.direction, vtitle=version.versionTitle)
            new_tc.versionSource = version.versionSource
            new_tc.text = ref_text
            new_tc.save()
            VersionState(dRef.index.title).refresh()


def toc_opml():
    """Prints a simple representation of the TOC in OPML"""
    toc = library.get_toc()

    def opml_node(node):
        if "category" in node:
            opml = '<outline text="%s">\n' % node["category"]
            for node in node["contents"]:
                opml += "    " + opml_node(node) + "\n"
            opml += "</outline>"
        else:
            opml = '<outline text="%s"></outline>\n' % node["title"]
        return opml

    opml = """
            <?xml version="1.0"?>
            <opml version="2.0">
              <body>
              %s
              </body>
            </opml>
            """ % "\n".join([opml_node(node) for node in toc])

    print(opml)


def toc_plaintext():
    """Prints a simple representation of the TOC in indented plaintext"""
    toc = library.get_toc()

    def text_node(node, depth):
        if "category" in node:
            text = ("    " * depth) + node["category"] + "\n"
            for node in node["contents"]:
                text += text_node(node, depth + 1)
        else:
            text = ("    " * depth) + node["title"] + "\n"
        return text

    text = "".join([text_node(node, 0) for node in toc])

    print(text)


def change_term_hebrew(en_primary, new_he):
    t = Term().load({"name": en_primary})
    assert t
    old_primary = t.get_primary_title("he")
    t.add_title(new_he, "he", True, True)
    t.remove_title(old_primary, "he")
    t.save()


def change_lexicon_headword(parent_lexicon, old_headword, new_headword, rebuild_library=True):
    """
    Changes the headword of an entry.
    NOTICE: many lexicon has internal references, wrapped with an a tag within the data. This function won't change this.
    :param parent_lexicon: string
    :param old_headword: string
    :param new_headword: string
    :param rebuild_library: set False to skip the library.rebuild() call (e.g. when renaming many entries in a
        batch and rebuilding once afterward instead of once per rename)
    :return: the actually-persisted headword -- callers should use this, not their own
        new_headword argument, since entry.save() can still transform it (NFC-normalize)

    Example: change_lexicon_headword('Jastrow Dictionary', 'אַפּוּכִי.1', 'אַפּוּכִי 1')
    """

    def get_dictionary_node(node):
        if isinstance(node, DictionaryNode):
            return node
        for snode in node.children:
            result = get_dictionary_node(snode)
            if result:
                return result

    def update_dictionary_node(index_node):
        dictionary_node = get_dictionary_node(index_node)
        parent = dictionary_node.parent
        dictionary_node_index = parent.children.index(dictionary_node)
        for attr in ("firstWord", "lastWord"):
            if getattr(dictionary_node, attr) == old_headword:
                setattr(dictionary_node, attr, new_headword)
        parent.children[dictionary_node_index] = update_headwords_map(dictionary_node)
        return index_node

    def update_headwords_map(dictionary_node):
        hw_map = getattr(dictionary_node, "headwordMap", None)
        node_ref = dictionary_node.ref().normal()
        if hw_map:
            for n, node in enumerate(hw_map):
                if node[1] == f"{node_ref}, {old_headword}":
                    node[1] = f"{node_ref}, {new_headword}"
            dictionary_node.headwordMap = hw_map
        return dictionary_node

    if LexiconEntry().load({"parent_lexicon": parent_lexicon, "headword": new_headword}):
        raise ValueError(f"Entry of {parent_lexicon} with headword {new_headword} already exists")

    entry = LexiconEntry().load({"parent_lexicon": parent_lexicon, "headword": old_headword})

    # Captured before entry.save(): entry._normalize() NFC-normalizes prev_hw/next_hw as a
    # side effect of that save, which can change their value out from under us if the
    # neighbor's own headword isn't NFC yet. Re-reading them from entry afterward would
    # then look up a headword the neighbor doesn't actually have.
    old_prev_hw = getattr(entry, "prev_hw", None)
    old_next_hw = getattr(entry, "next_hw", None)

    # Fail before any writes, not partway through: prev_hw/next_hw pointing at a headword
    # with no matching entry is bad pre-existing data, not something to paper over here.
    for attr, adj_hw in (("prev_hw", old_prev_hw), ("next_hw", old_next_hw)):
        if adj_hw and not LexiconEntry().load({"parent_lexicon": parent_lexicon, "headword": adj_hw}):
            raise ValueError(
                f'{attr} "{adj_hw}" on entry "{old_headword}" does not match any entry in {parent_lexicon}'
            )

    # change entry itself
    print("Updating entry")
    entry.headword = new_headword
    entry.save()
    new_headword = entry.headword  # save() may have NFC-normalized it in place

    # change prev and next
    print("Updating previous and next entries")
    for adj_hw, neighbor_attr in ((old_prev_hw, "next_hw"), (old_next_hw, "prev_hw")):
        if adj_hw:
            adj_entry = LexiconEntry().load({"parent_lexicon": parent_lexicon, "headword": adj_hw})
            setattr(adj_entry, neighbor_attr, new_headword)
            adj_entry.save()

    # change index
    index = Index().load({"lexiconName": parent_lexicon})
    if index:
        print("Updating index")
        index.nodes = update_dictionary_node(index.nodes)
        index.save()

        # cascade
        print("Cascading")
        node_ref = get_dictionary_node(index.nodes).ref().normal()
        ref = f"{node_ref}, {old_headword}"
        old_ref_reg = rf"^{re.escape(ref)} ?\d*$"

        def rewriter(x):
            return x.replace(old_headword, new_headword)

        def needs_rewrite(x, *args):
            return bool(re.search(old_ref_reg, x))

        cascade(index.title, rewriter, needs_rewrite)

    # word forms
    print("Updating word forms")
    db.word_form.update_many(
        {"lookups": {"$elemMatch": {"parent_lexicon": parent_lexicon, "headword": old_headword}}},
        {"$set": {"lookups.$[elem].headword": new_headword}},
        array_filters=[{"elem.parent_lexicon": parent_lexicon, "elem.headword": old_headword}],
    )

    if rebuild_library:
        library.rebuild()

    # other entries in the same dictionary that includes wrapped ref for the old headword
    # changing another entry is too complicated, for any lexicon has different entries structure, so it will be only printed
    if index:
        quoted = []
        for entry in LexiconEntrySet({"parent_lexicon": parent_lexicon}):
            oref = Ref(f"{index.title}, {entry.headword}")
            entry_text = " ".join(oref.index_node.get_text())
            if ref in entry_text:
                quoted.append(f'"{entry.headword}"')
        if quoted:
            print(f"Other entries in this lexicon with this old headword as ref: {', '.join(quoted)}")
        print("Warning: old ref can appear as wrapped ref in other places in the library.")

    return new_headword


_SUPERSCRIPT_TRANS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_SUPERSCRIPT_STRIP_RE = re.compile(r"[⁰¹²³⁴-⁹]+$")


def get_available_lexicon_headword(parent_lexicon, headword, exclude_headword=None):
    """
    Returns `headword` stripped, NFC-normalized, and guaranteed free in `parent_lexicon`.
    Strips any trailing superscript-digit suffix first (so a resubmitted already-numbered
    headword doesn't stack, e.g. "b²²"), then appends a fresh superscript digit starting at
    2 if the base collides -- matching the existing Jastrow/BDB superscript-homograph
    convention. Numbering doesn't need to be contiguous or sorted relative to other
    numbered homographs: if "b²" is taken but "b³" isn't, this returns "b³" as-is.

    :param exclude_headword: the CURRENT headword of the entry being renamed, if any --
        excluded from the collision check so resubmitting that same word in a different (but
        NFC-equivalent) byte encoding resolves back to itself instead of being treated as a
        collision against its own entry and bumped to a needless superscript.
    :raises ValueError: if headword is empty after stripping whitespace and its superscript
        suffix (covers both an empty/whitespace-only input and one that's nothing but a
        superscript, e.g. a bare "²" -- stripping a superscript out of an already-empty
        string is still empty, so checking once here after both steps covers either case).
        Checked here, not left for a caller to catch on the final result, so this stays safe
        even against a future change to the stripping logic introducing a new way to reach
        empty.
    """
    headword = unicodedata.normalize("NFC", headword.strip())
    base = _SUPERSCRIPT_STRIP_RE.sub("", headword)
    if not base:
        raise ValueError("headword must not be empty")
    n = 1
    candidate = base
    while candidate != exclude_headword and LexiconEntry().load(
        {"parent_lexicon": parent_lexicon, "headword": candidate}
    ):
        n += 1
        candidate = f"{base}{str(n).translate(_SUPERSCRIPT_TRANS)}"
    return candidate
