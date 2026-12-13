# Editor round trip on Postgres (2026-11-28)

Test: `sefaria/model/tests/wp_editor_roundtrip_test.py` (Postgres only). Every editor of
[`step4_surface_inventory.md`](step4_surface_inventory.md) section 2.1 (the legacy textarea editor, the diff page's
`postSegment`, the CSV upload, the Workflowy upload, revert) posts back the HTML it loaded. The test samples real
strings (a repeatable 1% TABLESAMPLE of CHUNK_EDITION, six per markup kind), reads each as the API serves it, saves
it unchanged through the real save path (`tracker.modify_text`) into a fixture work whose node candidacy, dibbur
hamatchil pair and dash-form bucket match the source's, and checks that

- the stored pieces (STRING, STRING_STYLE / FOOTNOTE / MARKER rows, footnote bodies, citation targets) equal the
  pieces the loader stored for the source string, and
- the text read back is the HTML that was posted.

| Kind                                                          | Round-trips | Does not |
| ------------------------------------------------------------- | ----------: | -------: |
| `dh_bold_form` (bold dibbur hamatchil, split)                 |           6 |        0 |
| `dh_dash_form` (dash form, split, rendered bold: Decided 50)  |           6 |        0 |
| `footnote`                                                    |           6 |        0 |
| `footnote_marker_only` (end footnotes, markers without body)  |           6 |        0 |
| `footnote_nested_markup`                                      |           6 |        0 |
| `marker:citation` (inline references; targets resolved again) |           2 |        0 |
| `marker:commentator`                                          |           6 |        0 |
| `marker:page_break`                                           |           6 |        0 |
| `plain`                                                       |           6 |        0 |
| `raw_html` (changed by the sanitiser)                         |           6 |        0 |
| `style:big`                                                   |           6 |        0 |
| `style:bold`                                                  |           6 |        0 |
| `style:css_class`                                             |           6 |        0 |
| `style:direction`                                             |           6 |        0 |
| `style:image`                                                 |           2 |        0 |
| `style:image` (changed by the sanitiser)                      |           4 |        0 |
| `style:instruction`                                           |           6 |        0 |
| `style:italic`                                                |           6 |        0 |
| `style:line_break`                                            |           6 |        0 |
| `style:poetry_indent`                                         |           6 |        0 |
| `style:poetry_indent_double`                                  |           6 |        0 |
| `style:raw_run` (`&nbsp;`, `&lrm;`, raw `&`)                  |           6 |        0 |
| `style:small`                                                 |           6 |        0 |
| `style:superscript`                                           |           6 |        0 |
| `style:underline`                                             |           3 |        0 |

Every kind round-trips byte for byte and piece for piece. Two kinds change on save, and they change the same way on
MongoDB: the save path's sanitiser (`AbstractTextRecord.sanitize_text`, bleach, which runs before any storage)

- drops `data:` image sources (`<img src="data:image/png;base64,...">` becomes `<img>`: 4 of the 6 sampled images,
  Talmud diagrams), and
- repairs the malformed markup that the loader kept as `raw_html` (`</strong/>`, an unclosed quote in a class), so a
  re-saved `raw_html` string is stored structured.

For those the stored pieces equal a fresh loader parse of the sanitised string, and the read-back equals it.

**No client change is needed** for the editors of section 2.1: they post HTML, the server parses it into the same
pieces the loader made, and serves the same HTML. The data-URI image loss is an existing behaviour of the sanitiser
(present on MongoDB today), not of the new storage; if it matters it is a sanitiser allow-list change (`data:` for
`img src`), outside this migration.
