"""
export.py - functions for exporting texts to various text formats.

Exports to the directory specified in SEFARIA_EXPORT_PATH.
"""

import io
import json
import os
import re
import sys
from collections import Counter
from copy import deepcopy
from datetime import datetime
from pprint import pprint
from random import random
from shutil import rmtree

import django
import unicodecsv as csv

django.setup()
from collections import defaultdict

from sefaria.model import *
from sefaria.model.abstract import public_query
from sefaria.model.text import AbstractIndex
from sefaria.system.database import db
from sefaria.system.exceptions import InputError
from sefaria.tracker import modify_bulk_text
from sefaria.utils.talmud import section_to_daf
from sefaria.utils.util import flatten_jagged_array

from .settings import SEFARIA_EXPORT_PATH

lang_codes = {"he": "Hebrew", "en": "English"}


def log_error(msg):
    msg = f"{msg}\n"
    log_error.all_errors.append(msg)
    sys.stderr.write(msg)


log_error.all_errors = []


def print_errors():
    if len(log_error.all_errors):
        sys.stderr.write("\n___ERRORS___\n")
    for i, error in enumerate(log_error.all_errors):
        sys.stderr.write(f"{i}. {error}")


def make_path(doc, format, extension=None):
    """
    Returns the full path and file name for exporting 'doc' in 'format'.
    """
    if doc["categories"][0] not in library.get_top_categories():
        doc["categories"].insert(0, "Other")
    path = "%s/%s/%s/%s/%s/%s.%s" % (
        SEFARIA_EXPORT_PATH,
        format,
        "/".join(doc["categories"]),
        doc["title"],
        lang_codes[doc["language"]],
        remove_illegal_file_chars(doc["versionTitle"]),
        extension or format,
    )
    return path


def remove_illegal_file_chars(filename_str):
    p = re.compile('[/:()<>"|?*\r\n\t]|(\\\\)')
    new_filename = p.sub("", filename_str)
    return new_filename


def make_json(doc):
    """
    Returns JSON of 'doc' with export settings.
    """
    if "original_text" in doc:
        doc = {k: v for k, v in doc.items() if k != "original_text"}
    return json.dumps(doc, indent=4, ensure_ascii=False)


def make_text(doc, strip_html=False):
    """
    Export doc into a simple text format.

    if complex, go through nodes depth first,
    at each node, output name of node
    if node is leaf, run flatten on it

    """
    # We have a strange beast here - a merged content tree.  Loading it into a synthetic version.
    chapter = doc.get("original_text", doc["text"])
    version = Version({"chapter": chapter})

    index = library.get_index(doc["title"])
    versionSource = doc.get("versionSource") or ""  # (Postgres stores no blank value: the field may be absent)
    text = "\n".join([doc["title"], doc.get("heTitle", ""), doc["versionTitle"], versionSource])

    if "versions" in doc:
        if not len(doc["versions"]):
            return None  # Occurs when text versions don't actually have content
        text += "\nThis file contains merged sections from the following text versions:"
        for v in doc["versions"]:
            text += "\n-%s\n-%s" % (v[0], v[1])

    def make_node(node, depth, **kwargs):
        if not node.children:
            content = "\n\n%s\n\n" % node.primary_title(doc["language"])
            cnode = version.content_node(node)
            if strip_html:
                cnode = version.remove_html_and_make_presentable(cnode)
            content += flatten(cnode, node.sectionNames, node.addressTypes)
            return content
        return "\n\n%s" % node.primary_title(doc["language"])

    def flatten(text, sectionNames, addressTypes):
        text = text or ""
        if len(addressTypes) == 1:
            text = [t if t else "" for t in text]
            # Bandaid for mismatch between text structure, join recursively if text
            # elements are lists instead of strings.
            return "\n".join([t if isinstance(t, str) else "\n".join(t) for t in text])
        flat = ""
        for i in range(len(text)):
            section = section_to_daf(i + 1) if addressTypes[0] == "Talmud" else str(i + 1)
            flat += "\n\n%s %s\n\n%s" % (sectionNames[0], section, flatten(text[i], sectionNames[1:], addressTypes[1:]))

        return flat

    text += index.nodes.traverse_to_string(make_node)

    return text


def make_cltk_full(doc):
    index = library.get_index(doc["title"])
    chapter = doc.get("original_text", doc["text"])
    version = Version({"chapter": chapter})
    sec_name_count = {}

    def make_node(node, depth, **kwargs):
        content = {"title": node.primary_title("en")}
        if not node.children:
            content["content"] = version.content_node(node)
            content["section_names"] = node.sectionNames
        return content

    def traverse_to_cltk(old_js, **kwargs):
        new_js = {}
        if "nodes" not in old_js:
            content_list = []
            if "content" in old_js:
                # Beginning of jagged array
                content_list = old_js["content"]
                section_names = tuple(old_js["section_names"])
                try:
                    sec_name_count[section_names] += 1
                except KeyError:
                    sec_name_count[section_names] = 1
            elif type(old_js) == list:
                # Traversing jagged array
                content_list = old_js
            for i, content in enumerate(content_list):
                if type(content) == list:
                    temp = traverse_to_cltk(content, **kwargs)
                    if len(list(temp.keys())) > 0:
                        new_js[str(i)] = temp
                elif content != "":
                    new_js[str(i)] = content

        else:
            for i, childJs in enumerate(old_js["nodes"]):
                currNode = old_js["nodes"][i]
                new_js[str(i) + "_" + currNode["title"]] = traverse_to_cltk(currNode, **kwargs)

        return new_js

    temp_doc = index.nodes.traverse_to_json(make_node)
    cltk_doc = {"text": traverse_to_cltk(temp_doc)}
    best_sec_names = []
    best_count = 0
    for sec_names in sec_name_count:
        if sec_name_count[sec_names] > best_count:
            best_count = sec_name_count[sec_names]
            best_sec_names = sec_names

    cltk_doc["meta"] = "-".join(best_sec_names)
    cltk_doc["work"] = doc["title"]
    return json.dumps(cltk_doc, indent=4, ensure_ascii=False)


def make_cltk_flat(doc):
    index = library.get_index(doc["title"])
    chapter = doc.get("original_text", doc["text"])
    version = Version({"chapter": chapter})
    sec_name_count = {}

    def make_node(node, depth, **kwargs):
        content = {"title": node.primary_title("en")}
        if not node.children:
            content["content"] = version.content_node(node)
            content["section_names"] = node.sectionNames
        return content

    def traverse_to_cltk(old_js, title="", section_names=None, **kwargs):
        new_js = {}
        title_begin = title if title == "" else f"{title}, "
        if "nodes" not in old_js:
            content_list = []
            if "content" in old_js:
                # Beginning of jagged array
                content_list = old_js["content"]
                section_names = old_js["section_names"]
                try:
                    sec_name_count[tuple(section_names)] += 1
                except KeyError:
                    sec_name_count[tuple(section_names)] = 1
            elif type(old_js) == list:
                # Traversing jagged array
                content_list = old_js
                section_names = section_names[1:]

            for i, content in enumerate(content_list):
                curr_section = "" if len(section_names) == 0 else f"_{section_names[0]}"
                temp_title = f"{title_begin}{str(i)}{curr_section}"
                if type(content) == list:
                    new_js.update(traverse_to_cltk(content, temp_title, section_names, **kwargs))
                elif content != "":
                    new_js[temp_title] = content

        else:
            for i, childJs in enumerate(old_js["nodes"]):
                curr_node = old_js["nodes"][i]
                new_js.update(
                    traverse_to_cltk(curr_node, "{}{}_{}".format(title_begin, str(i), curr_node["title"]), **kwargs)
                )

        return new_js

    temp_doc = index.nodes.traverse_to_json(make_node)
    cltk_doc = {"text": traverse_to_cltk(temp_doc)}
    best_sec_names = []
    best_count = 0
    for sec_names in sec_name_count:
        if sec_name_count[sec_names] > best_count:
            best_count = sec_name_count[sec_names]
            best_sec_names = sec_names

    cltk_doc["meta"] = "-".join(best_sec_names)
    cltk_doc["work"] = doc["title"]
    return json.dumps(cltk_doc, indent=4, ensure_ascii=False)


"""
List of export formats, consisting of a name and function.
The name is used as a top level directory and file suffix, unless there are three elements.
With 3 elements, the first is the top level and the third is the file suffix
The function takes a document and returns the text to output.
"""
export_formats = (
    ("json", make_json),
    ("txt", make_text),
    ("cltk-full", make_cltk_full, "json"),  # cltk format with fully nested structure
    ("cltk-flat", make_cltk_flat, "json"),  # cltk format, flattened
)


def clear_exports():
    """
    Deletes all files from any export directory listed in export_formats.
    """
    for format in export_formats:
        if os.path.exists(SEFARIA_EXPORT_PATH + "/" + format[0]):
            rmtree(SEFARIA_EXPORT_PATH + "/" + format[0])
    if os.path.exists(SEFARIA_EXPORT_PATH + "/schemas"):
        rmtree(SEFARIA_EXPORT_PATH + "/schemas")
    if os.path.exists(SEFARIA_EXPORT_PATH + "/links"):
        rmtree(SEFARIA_EXPORT_PATH + "/links")


def write_text_doc_to_disk(doc=None):
    """
    Writes document to disk according to all formats in export_formats
    """
    assert doc is not None
    for format in export_formats:
        out = format[1](doc)
        if not out:
            print("Skipping %s - no content" % doc["title"])
            return
        path = make_path(doc, format[0], extension=format[2] if len(format) == 3 else None)
        if not os.path.exists(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        try:
            with open(path, "w") as f:
                f.write(out)
        except OSError as e:
            log_error(f"failed to write to disk: {str(e)}")


def prepare_text_for_export(text):
    """
    Exports 'text' (a document from the texts collection, or virtual merged document)
    by preparing it as a export document and passing to 'write_text_doc_to_disk'.
    """
    try:
        print(text["title"])
    except KeyError:
        log_error(f'text does\'t contain "title": {str(text)}')
        return None

    try:
        index = library.get_index(text["title"])
    except Exception as e:
        print("Skipping %s - %s" % (text["title"], str(e)))
        return None
    if any(n.is_virtual for n in index.nodes.get_leaf_nodes()):  # skip virtual nodes
        return None

    text["heTitle"] = index.nodes.primary_title("he")
    text["categories"] = index.categories

    text["text"] = text.get("text", None) or text.get("chapter", "")

    if index.is_complex():
        text["original_text"] = deepcopy(text["text"])

        def min_node_props(node, depth, **kwargs):
            js = {"heTitle": node.primary_title("he"), "enTitle": node.primary_title("en"), "key": node.key}

            return js

        def key2title(text_node, schema_node):
            for temp_schema_node in schema_node:
                new_key = temp_schema_node["enTitle"]
                try:
                    text_node[new_key] = text_node.pop(temp_schema_node["key"])
                except KeyError:
                    text_node[new_key] = ""

                del temp_schema_node["key"]
                if "nodes" in temp_schema_node:
                    key2title(text_node[new_key], temp_schema_node["nodes"])

        text["schema"] = index.nodes.traverse_to_json(min_node_props)
        key2title(text["text"], text["schema"]["nodes"])

    else:
        text["sectionNames"] = index.schema["sectionNames"]

    if "_id" in text:
        del text["_id"]
        del text["chapter"]

    return text


def text_is_copyright(text):
    return (
        "license" in text
        and (type(text["license"]) is str or type(text["license"]) is str)
        and text["license"].startswith("Copyright")
    )


def export_texts():
    """
    Step through every text in the texts collection and export it with each format
    listed in export_formats.
    """
    clear_exports()

    for text in _all_version_documents():
        if text_is_copyright(text):
            # Don't export copyrighted texts.
            continue

        prepped_text = prepare_text_for_export(text)
        if prepped_text:
            write_text_doc_to_disk(prepped_text)


def _all_version_documents():
    """Every version document with its text: MongoDB's `texts`, or, when versions are served by Postgres, the
    documents of the read face, one work at a time (a version's text is built when it is read and is not kept after
    its work is done)."""
    if not Version._on_postgres():
        yield from db.texts.find(public_query())
        return
    collection = Version._collection()
    for title in collection.find({}, {"title": 1}).distinct("title"):
        yield from collection.find({"title": title})


def prepare_merged_text_for_export(title, lang=None):
    """
    Exports a "merged" version of title, including the maximal text we have available
    in a single document.
    """

    assert lang is not None

    doc = {
        "title": title,
        "language": lang,
        "versionTitle": "merged",
        "versionSource": "https://www.sefaria.org/%s" % title.replace(" ", "_"),
    }
    text_docs = (
        Version._collection()
        .find(Version.visible_query({"title": title, "language": lang}))
        .sort([["priority", -1], ["_id", 1]])
    )

    # Exclude copyrighted docs from merging
    text_docs = [text for text in text_docs if not text_is_copyright(text)]
    print("%d versions in %s" % (len(text_docs), lang))

    if len(text_docs) == 0:
        return None
    if len(text_docs) == 1:
        text_doc = text_docs[0]
        doc["text"] = text_doc["chapter"]  # TODO: sort complex according to Index
        doc["versions"] = [(text_doc["versionTitle"], text_doc.get("versionSource"))]
    else:
        index = library.get_index(title)
        sourceset = set()

        def merge_visitor(node, *texts, **kwargs):
            merged, merged_sources = merge_texts(texts, kwargs.get("sources"))
            # merged_sources mirrors the (possibly nested, depth>2) shape of merged -- flatten to
            # the unordered set of contributing versions this doc metadata actually wants.
            sourceset.update(s for s in flatten_jagged_array(merged_sources) if s)
            return merged

        merged = index.nodes.visit_content(
            merge_visitor,
            *[text["chapter"] for text in text_docs],
            sources=[(text["versionTitle"], text.get("versionSource")) for text in text_docs],
        )

        merged_sources = list(sourceset)

        doc.update(
            {
                "text": merged,
                "versions": merged_sources,
            }
        )

    return prepare_text_for_export(doc)


def export_all_merged():
    """
    Iterate through all index records and exports a merged text for each.
    """
    # MongoDB's `texts`, or the Postgres face (metadata only: no text is read for the list of titles)
    texts = Version._collection().find(Version.visible_query(), {"title": 1}).distinct("title")

    for title in texts:
        try:
            Ref(title)
        except:
            continue

        print(title)
        if not title:
            log_error("None title in texts")
            continue
        for lang in ("he", "en"):
            prepped_text = prepare_merged_text_for_export(title, lang=lang)
            if prepped_text:
                write_text_doc_to_disk(prepped_text)


def export_schemas():
    print("exporting schemas...")
    path = SEFARIA_EXPORT_PATH + "/schemas/"
    if not os.path.exists(path):
        os.makedirs(path)
    for i in library.all_index_records():
        title = i.title.replace(" ", "_")

        with open(path + title + ".json", "w") as f:
            try:
                f.write(make_json(i.contents()))

            except InputError as e:
                print("InputError: %s" % e)
                with open(SEFARIA_EXPORT_PATH + "/errors.log", "a") as error_log:
                    error_log.write("%s - InputError: %s\n" % (datetime.now(), e))
            except Exception as e:
                log_error(f"schemas error on {title}: {str(e)}")


def export_toc():
    """
    Exports the TOC to a JSON file.
    """
    toc = library.get_toc()
    with open(SEFARIA_EXPORT_PATH + "/table_of_contents.json", "w") as f:
        f.write(make_json(toc))


def export_links():
    """
    Creates a single CSV file containing all links known to Sefaria.
    """
    print("Exporting links...")
    links_by_book = Counter()
    links_by_book_without_commentary = Counter()

    path = SEFARIA_EXPORT_PATH + "/links/"
    if not os.path.exists(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))

    link_file_number = 0
    if Link._on_postgres():
        # every link as the read face builds it, a batch at a time, in link id order (MongoDB: sorted by the first
        # ref as a string; the order decides only which numbered file a link is written to)
        from text_model.repository.links import iter_link_documents

        links = iter_link_documents()
    else:
        links = db.links.find(public_query()).sort([["refs.0", 1]])
    new_links_file_size = 300000
    for i, link in enumerate(links):
        if i % new_links_file_size == 0:
            filename = f"{path}links{link_file_number}.csv"
            try:
                csvfile.close()
            except:
                pass
            csvfile = open(filename, "wb")
            writer = csv.writer(csvfile)
            writer.writerow(
                [
                    "Citation 1",
                    "Citation 2",
                    "Conection Type",
                    "Text 1",
                    "Text 2",
                    "Category 1",
                    "Category 2",
                ]
            )
            link_file_number += 1

        try:
            oref1 = Ref(link["refs"][0])
            oref2 = Ref(link["refs"][1])
        except InputError:
            continue

        writer.writerow(
            [
                link["refs"][0],
                link["refs"][1],
                link["type"],
                oref1.book,
                oref2.book,
                oref1.index.categories[0],
                oref2.index.categories[0],
            ]
        )

        book_link = tuple(sorted([oref1.index.title, oref2.index.title]))
        links_by_book[book_link] += 1
        if link["type"] not in ("commentary", "Commentary", "targum", "Targum"):
            links_by_book_without_commentary[book_link] += 1

    def write_aggregate_file(counter, filename):
        with open(SEFARIA_EXPORT_PATH + "/links/%s" % filename, "wb") as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(
                [
                    "Text 1",
                    "Text 2",
                    "Link Count",
                ]
            )
            for link in counter.most_common():
                writer.writerow(
                    [
                        link[0][0],
                        link[0][1],
                        link[1],
                    ]
                )

    write_aggregate_file(links_by_book, "links_by_book.csv")
    write_aggregate_file(links_by_book_without_commentary, "links_by_book_without_commentary.csv")


def export_topic_graph():
    print("Exporting topic graph...")
    counts = Counter()
    sheets = db.sheets.find()
    topics = db.sheets.distinct("topics")
    for topic in topics:
        sheets = db.sheets.find({"topics.asTyped": topic["asTyped"]})
        for sheet in sheets:
            for topic2 in sheet["topics"]:
                if topic["asTyped"] != topic2["asTyped"]:
                    counts[tuple(sorted([topic["asTyped"], topic2["asTyped"]]))] += 0.5

    path = SEFARIA_EXPORT_PATH + "/misc/"
    if not os.path.exists(path):
        os.makedirs(path)
    with open(path + "topic_graph.csv", "wb") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(
            [
                "Topic 1",
                "Topic 2",
                "Co-occurrence Count",
            ]
        )
        for link in counts.most_common():
            writer.writerow(
                [
                    link[0][0],
                    link[0][1],
                    link[1],
                ]
            )


def make_export_log():
    """
    Exports a file that logs the last export time.
    """
    with open(SEFARIA_EXPORT_PATH + "/last_export.txt", "w") as f:
        f.write(datetime.now().isoformat())


def export_all():
    """
    Export all texts, merged texts, links, schemas, toc, links & export log.
    """
    clear_exports()
    export_texts()
    export_all_merged()
    export_links()
    export_schemas()
    export_toc()
    export_topic_graph()
    make_export_log()
    print_errors()


# CSV Version import export format:
#
# Column 1: References
# Columns 2-n: Versions

# Row 1: Index title (will repeat?)
# Row 2: Version Title
# Row 3: Version Language
# Row 4: Version Source


def export_version_csv(index, version_list):
    assert isinstance(index, AbstractIndex)
    assert isinstance(version_list, list) or isinstance(version_list, VersionSet)
    assert all(isinstance(v, Version) for v in version_list)

    version_list = list(version_list)
    csv.field_size_limit(sys.maxsize)

    output = io.BytesIO()
    writer = csv.writer(output)

    # write header data
    writer.writerow(["Index Title"] + [index.title for _ in version_list])
    writer.writerow(["Version Title"] + [v.versionTitle for v in version_list])
    writer.writerow(["Language"] + [v.language for v in version_list])
    writer.writerow(["Version Source"] + [v.versionSource for v in version_list])
    writer.writerow(["Version Notes"] + [getattr(v, "versionNotes", "") for v in version_list])

    schema = index.schema
    he_tref = index.get_title("he")
    # Build rows directly from walked segment refs instead of enumerating sections from vstate.
    segment_rows = {}

    for i, version in enumerate(version_list):

        def action(segment_text, en_tref, _he_tref, _version):
            """Populate one column per version while preserving blanks for missing segments."""
            if en_tref not in segment_rows:
                segment_rows[en_tref] = [""] * len(version_list)
            segment_rows[en_tref][i] = segment_text

        # Traverse a fully loaded version once, emitting each segment without per-section DB reads.
        version.walk_thru_contents(action, schema=schema, heTref=he_tref)

    # Walk order is per-version; re-sort once so output stays in normal textual order.
    for tref in sorted(segment_rows, key=lambda tref: Ref(tref).order_id()):
        writer.writerow([tref] + segment_rows[tref])

    return output.getvalue()


def export_merged_csv(index, lang=None):
    assert isinstance(index, Index)
    assert lang in ["en", "he"]

    csv.field_size_limit(sys.maxsize)

    output = io.BytesIO()
    writer = csv.writer(output)

    # write header data
    writer.writerow(["Index Title"] + [index.title])
    writer.writerow(["Version Title"] + ["merged"])
    writer.writerow(["Language"] + [lang])
    writer.writerow(["Version Source"] + ["-"])
    writer.writerow(["Version Notes"] + ["-"])

    schema = index.schema
    he_tref = index.get_title("he")
    # Load candidate versions once, then merge segment-by-segment in memory.
    versions = VersionSet({"title": index.title, "language": lang})
    versions = [v for v in versions if not v.is_copyrighted()]
    merged_segments = {}

    for version in versions:

        def action(segment_text, en_tref, _he_tref, _version):
            """Mimic merged-text precedence by keeping the first non-empty segment encountered."""
            if en_tref not in merged_segments:
                merged_segments[en_tref] = ""
            if not merged_segments[en_tref]:
                merged_segments[en_tref] = segment_text

        # Traverse a fully loaded version once, emitting each segment without per-section DB reads.
        version.walk_thru_contents(action, schema=schema, heTref=he_tref)

    # Emit merged rows in canonical ref order to match previous CSV shape.
    for tref in sorted(merged_segments, key=lambda tref: Ref(tref).order_id()):
        writer.writerow([tref, merged_segments[tref]])

    return output.getvalue()


def import_versions_from_stream(csv_stream, columns, user_id, skip_toc_refresh=False):
    csv.field_size_limit(sys.maxsize)
    reader = csv.reader(csv_stream)
    rows = list(reader)
    return _import_versions_from_csv(rows, columns, user_id, skip_toc_refresh=skip_toc_refresh)


def import_versions_from_file(csv_filename, columns, user_id):
    """
    Import the versions in the columns listed in `columns`
    :param columns: zero-based list of column numbers with a new version in them
    :param user_id: the ID of the user importing the versions
    :param csv_filename: the filename of the CSV file to import
    :return:
    """
    csv.field_size_limit(sys.maxsize)
    with open(csv_filename, "rb") as csvfile:
        reader = csv.reader(csvfile)
        rows = list(reader)
    return _import_versions_from_csv(rows, columns, user_id)


def _import_versions_from_csv(rows, columns, user_id, skip_toc_refresh=False):

    multi = str(rows[0][0]).strip().lower() == "version title"
    jobs = []  # (idx_title, vt, lang, src, notes, text_map)

    if multi:
        col = columns[0]
        vt, lang, src, notes = [rows[i][col] for i in range(4)]
        book_maps = defaultdict(dict)
        for r in rows[4:]:
            if not r or len(r) <= col:
                continue
            ref, txt = r[0], r[col]
            book_maps[Ref(ref).index.title][ref] = txt
        for idx_title, text_map in book_maps.items():
            jobs.append((idx_title, vt, lang, src, notes, text_map))
    else:
        col = columns[-1]
        idx_title, vt, lang, src, notes = [rows[i][col] for i in range(5)]
        text_map = {r[0]: r[col] for r in rows[5:] if len(r) > col}
        jobs.append((idx_title, vt, lang, src, notes, text_map))

    for idx_title, vt, lang, src, notes, text_map in jobs:
        index = Index().load({"title": idx_title})
        if not index:
            raise InputError(f'No book with primary title "{idx_title}"')
        index_node = index.nodes

        v = Version().load({"title": idx_title, "versionTitle": vt, "language": lang})
        action = "edit"
        if v is None:
            action = "add"
            v = Version(
                {
                    "chapter": index_node.create_skeleton(),
                    "title": idx_title,
                    "versionTitle": vt,
                    "language": lang,
                    "versionSource": src,
                    "versionNotes": notes,
                }
            ).save()

        modify_bulk_text(user_id, v, text_map, type=action, skip_toc_refresh=skip_toc_refresh)
