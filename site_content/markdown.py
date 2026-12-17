"""Plain-text conversion for the mobile message, matching npm `remove-markdown` 0.5.2 with default options.

The patterns below are the package's JavaScript regular expressions translated to Python with JS
semantics kept: `.` excludes all four JS line terminators, `\\s` is the JS whitespace set, `\\W` and
`\\d` are ASCII-only, `^`/`$` without the `m` flag anchor to the whole string, and with it they
anchor at any JS line terminator.
"""

import re

_TERM = "\n\r  "
_WS_CHARS = "\t\n\u000b\u000c\r    -     　﻿"

DOT = f"[^{_TERM}]"
S = f"[{_WS_CHARS}]"
NS = f"[^{_WS_CHARS}]"
NW = "[^A-Za-z0-9_]"
BOL = f"(?<![^{_TERM}])"  # JS `^` with the m flag
EOL = f"(?![^{_TERM}])"  # JS `$` with the m flag


def _js(pattern):
    return re.compile(
        pattern.replace("{DOT}", DOT)
        .replace("{S}", S)
        .replace("{NS}", NS)
        .replace("{NW}", NW)
        .replace("{BOL}", BOL)
        .replace("{EOL}", EOL)
    )


def _group(index):
    return lambda m: m.group(index) or ""


def _groups(*indexes):
    return lambda m: "".join(m.group(i) or "" for i in indexes)


_HORIZONTAL_RULE = _js(r"{BOL}(-{S}*?|\*{S}*?|_{S}*?){3,}{S}*")
_LIST_LEADER = _js(r"{BOL}({S}*)([\*\-\+]|[0-9]+\.){S}+")  # JS: [\s\t]*
_GFM_STEPS = (
    (_js(r"\n={2,}"), "\n"),
    (_js(r"~{3}{DOT}*\n"), ""),
    (_js(r"~~"), ""),
    (_js(r"`{3}{DOT}*\n"), ""),
)
_STEPS = (
    (_js(r"<[^>]*>"), ""),
    (_js(r"<[^>]*>"), ""),
    (_js(r"\A[=\-]{2,}{S}*\Z"), ""),
    (_js(r"\[\^{DOT}+?\](\: {DOT}*?\Z)?"), ""),
    (_js(r"{S}{0,2}\[{DOT}*?\]: {DOT}*?\Z"), ""),
    (_js(r"\!\[({DOT}*?)\][\[\(]{DOT}*?[\]\)]"), _group(1)),
    (_js(r"\[([^\]]*?)\][\[\(]{DOT}*?[\]\)]"), _group(1)),
    (_js(r"{BOL}(\n)?{S}{0,3}>{S}?"), _group(1)),
    (_js(r"\A{S}{1,2}\[({DOT}*?)\]: ({NS}+)( \"{DOT}*?\")?{S}*\Z"), ""),
    (
        _js(r"{BOL}(\n)?{S}{0,}#{1,6}{S}*( ({DOT}+))? +#+{EOL}|{BOL}(\n)?{S}{0,}#{1,6}{S}*( ({DOT}+))?{EOL}"),
        _groups(1, 3, 4, 6),
    ),
    (_js(r"([\*]+)({NS})({DOT}*?{NS})??\1"), _groups(2, 3)),
    (_js(r"(\A|{NW})([_]+)({NS})({DOT}*?{NS})??\2(\Z|{NW})"), _groups(1, 3, 4, 5)),
    (_js(r"(`{3,})({DOT}*?)\1"), _group(2)),
    (_js(r"`({DOT}+?)`"), _group(1)),
    (_js(r"~({DOT}*?)~"), _group(1)),
)


def remove_markdown(md):
    """Strip markdown the way `removeMarkdown(md)` does in remove-markdown 0.5.2."""
    output = md or ""
    output = _HORIZONTAL_RULE.sub("", output)
    output = _LIST_LEADER.sub(_group(1), output)
    for pattern, replacement in _GFM_STEPS:
        output = pattern.sub(replacement, output)
    for pattern, replacement in _STEPS:
        output = pattern.sub(replacement, output)
    return output


_TRIM = re.compile(f"\\A[{_WS_CHARS}]+|[{_WS_CHARS}]+\\Z")


def _js_trim(value):
    return _TRIM.sub("", value)


def mobile_text_lines(text):
    """The mobile message body: `&nbsp;` removed, markdown stripped, one array item per non-blank line."""
    plain = remove_markdown((text or "").replace("&nbsp;", ""))
    return [line for line in (_js_trim(part) for part in plain.split("\n")) if line]
