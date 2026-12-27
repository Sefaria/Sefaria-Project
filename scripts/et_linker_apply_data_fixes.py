"""
Apply the ET linker data fixes (term titles, new terms, index schema/alt-struct edits) to a Sefaria DB.

The patch format is the ET linker lab's patch JSON (e.g. et-lab-data/patches/integrated.json):

  new_terms:          create a NonUniqueTerm. If the slug already exists, missing titles are added to it instead.
                      An en primary title = slug is added when missing, and the first he title is made primary
                      when there is no he primary.
  term_add_titles:    add titles to an existing NonUniqueTerm (titles already present are skipped).
  term_remove_titles: remove non-primary titles from a NonUniqueTerm (runs after the adds).
  index_edits:        on the node at node_path (schema, or alt_struct if given), "set" fields, then "append" to list
                      fields. Appended items already present are skipped, so the script is idempotent.
                      Edits are grouped per index and each index is saved once.

DRY RUN IS THE DEFAULT: it prints a diff of every change and writes nothing. Pass --apply to write.

    ./run scripts/et_linker_apply_data_fixes.py /path/to/integrated.json            # dry run, prints diffs
    ./run scripts/et_linker_apply_data_fixes.py /path/to/integrated.json --apply    # writes

Deploy the matching linker code BEFORE applying (the ET root ref_resolver_citation_conventions attr needs the
new schema attribute; short titles like לח"מ / שמ"ק, which also read as ל + ח"מ / ש + מ"ק, rely on the
resolver preferring the shortest prefix). Conventions the deployed
code doesn't know are logged and ignored. Afterwards restart the workers so the linker (MatchTemplateTrie /
TermMatcher) is rebuilt, then re-link the affected texts.
NOTE: the Rif "Chapters" alt-struct edits "set" whole node lists computed from a DB copy; review their diff first.
"""

import argparse
import copy
import difflib
import json
import sys

import django

django.setup()

from sefaria.model import Index, library  # noqa: E402
from sefaria.model.schema import NonUniqueTerm  # noqa: E402


def lang_of(title):
    return "en" if all(ord(c) < 128 for c in title) else "he"


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True).splitlines()


def print_diff(label, before, after, context):
    diff = list(
        difflib.unified_diff(
            dumps(before),
            dumps(after),
            fromfile=f"{label} (current)",
            tofile=f"{label} (patched)",
            n=context,
            lineterm="",
        )
    )
    if diff:
        print("\n".join(diff))
    return bool(diff)


def get_node(contents, edit):
    node = contents["alt_structs"][edit["alt_struct"]] if edit.get("alt_struct") else contents["schema"]
    for key in edit.get("node_path") or []:
        kids = [k for k in node.get("nodes", []) if k.get("key") == key or (key == "default" and k.get("default"))]
        if not kids:
            raise KeyError(f"node key {key!r} not found (keys: {[k.get('key') for k in node.get('nodes', [])]})")
        node = kids[0]
    return node


def patched_terms(patch):
    """Returns {slug: (current_titles or None, new_titles)} for every term the patch touches."""
    terms = {}

    def load(slug):
        if slug not in terms:
            t = NonUniqueTerm().load({"slug": slug})
            terms[slug] = (copy.deepcopy(t.titles) if t else None, copy.deepcopy(t.titles) if t else None)
        return terms[slug][1]

    for item in patch.get("new_terms", []):
        titles = load(item["slug"])
        if titles is None:
            titles = copy.deepcopy(item["titles"])
            if not any(t.get("primary") and t["lang"] == "en" for t in titles):
                titles.append({"text": item["slug"], "lang": "en", "primary": True})
            if not any(t.get("primary") and t["lang"] == "he" for t in titles):
                he = [t for t in titles if t["lang"] == "he"]
                if he:
                    he[0]["primary"] = True
            terms[item["slug"]] = (None, titles)
        else:
            have = {(t["text"], t["lang"]) for t in titles}
            titles += [
                {"text": t["text"], "lang": t["lang"]} for t in item["titles"] if (t["text"], t["lang"]) not in have
            ]
    for item in patch.get("term_add_titles", []):
        titles = load(item["slug"])
        if titles is None:
            print(f"!! term_add_titles: unknown term {item['slug']!r}, skipped", file=sys.stderr)
            del terms[item["slug"]]
            continue
        have = {(t["text"], t["lang"]) for t in titles}
        for text in item["titles"]:
            if (text, lang_of(text)) not in have:
                titles.append({"text": text, "lang": lang_of(text)})
                have.add((text, lang_of(text)))
    for item in patch.get("term_remove_titles", []):
        titles = load(item["slug"])
        if titles is None:
            print(f"!! term_remove_titles: unknown term {item['slug']!r}, skipped", file=sys.stderr)
            del terms[item["slug"]]
            continue
        rm = set(item["titles"])
        titles[:] = [t for t in titles if t["text"] not in rm or t.get("primary")]
    return terms


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("patch", help="path to the patch JSON (e.g. integrated.json)")
    ap.add_argument("--apply", action="store_true", help="write the changes (default is a dry run)")
    ap.add_argument("--context", type=int, default=1, help="diff context lines (default 1)")
    args = ap.parse_args()
    with open(args.patch) as f:
        patch = json.load(f)
    mode = "APPLY" if args.apply else "DRY RUN (nothing is written; pass --apply to write)"
    print(f"# {mode}: {args.patch}")

    stats = {
        "terms_created": 0,
        "terms_changed": 0,
        "terms_unchanged": 0,
        "indexes_changed": 0,
        "indexes_unchanged": 0,
        "index_errors": 0,
    }

    # ---- terms
    for slug, (before, after) in patched_terms(patch).items():
        if before is None:
            print(f"\n## CREATE term {slug}")
            print_diff(f"term {slug}", [], after, args.context)
            stats["terms_created"] += 1
            if args.apply:
                NonUniqueTerm({"slug": slug, "titles": after}).save()
            continue
        print(f"\n## term {slug}")
        if print_diff(f"term {slug}", before, after, args.context):
            stats["terms_changed"] += 1
            if args.apply:
                term = NonUniqueTerm().load({"slug": slug})
                term.titles = after
                term.save()
        else:
            print("(no change)")
            stats["terms_unchanged"] += 1

    # ---- indexes
    by_title = {}
    for e in patch.get("index_edits", []):
        by_title.setdefault(e["title"], []).append(e)
    for title, edits in by_title.items():
        print(f"\n## index {title} ({len(edits)} edit(s))")
        try:
            idx = library.get_index(title)
            before = copy.deepcopy(idx.contents(raw=True))
            after = copy.deepcopy(before)
            for e in edits:
                node = get_node(after, e)
                for k, v in (e.get("set") or {}).items():
                    node[k] = copy.deepcopy(v)
                for k, v in (e.get("append") or {}).items():
                    cur = node.setdefault(k, [])
                    cur += [copy.deepcopy(it) for it in v if it not in cur]
        except Exception as ex:  # report and keep going; nothing has been written for this index
            print(f"!! {title}: {type(ex).__name__}: {ex}")
            stats["index_errors"] += 1
            continue
        changed = print_diff(
            f"index {title}",
            {"schema": before.get("schema"), "alt_structs": before.get("alt_structs")},
            {"schema": after.get("schema"), "alt_structs": after.get("alt_structs")},
            args.context,
        )
        if not changed:
            print("(no change)")
            stats["indexes_unchanged"] += 1
            continue
        stats["indexes_changed"] += 1
        if args.apply:
            Index(after).save()

    print(f"\n# summary ({'applied' if args.apply else 'dry run'}): {json.dumps(stats)}")
    if not args.apply:
        print("# nothing was written. Re-run with --apply to write, then restart workers so the linker is rebuilt.")


if __name__ == "__main__":
    main()
