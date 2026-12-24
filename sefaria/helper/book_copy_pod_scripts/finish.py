"""
Runs in a destination web pod after every web pod restarted, no library. Argument: JSON
{"titles", "expect_present"}.

- Checks the rebuilt shared TOC has the books (after a copy) or doesn't (after an undo), comparing whole
  leaf titles of the parsed TOC.
- If so, has every process re-read the shared TOC (cheap: a Redis read each, no index-map rebuild), since one
  may still hold a stale TOC that an old pod published during the restarts. Then re-stamps data.js: pages
  link /data.<last_cached>.js (cached a year), and an old pod could have rendered it with its old TOC.
- Bans the titles in Varnish, which also clears "No book named" answers cached from old pods during the
  restarts; a ban that fails is reported, not counted.
"""
# ruff: noqa: E402 -- django.setup() must run before the settings and cache imports

import json
import re
import subprocess
import sys
import time

import django

django.setup()
from sefaria.settings import GENCACHE_CHECK_INTERVAL_SECONDS, USE_VARNISH
from sefaria.system import cache as scache


def toc_titles(nodes):
    """Every book title in a serialized TOC (categories have "contents"; books have "title")."""
    found = set()
    for node in nodes or []:
        if "contents" in node:
            found |= toc_titles(node["contents"])
        elif node.get("title"):
            found.add(node["title"])
    return found


def ban_pattern(title):
    """Like sefaria.system.varnish.wrapper.url_regex / invalidate_title: ":" as ".", spaces as "_",
    regex-escaped, backslashes doubled for varnishadm."""
    return re.escape(title.replace(":", ".")).replace(" ", "_").replace("\\", "\\\\")


args = json.loads(sys.argv[1])
titles, expect_present = args["titles"], args["expect_present"]
in_toc = toc_titles(json.loads(scache.get_shared_cache_elem("toc_json") or "[]"))
wrong = [t for t in titles if (t in in_toc) != expect_present]
result = {"toc_wrong": wrong}
if not wrong:
    for key in ("toc", "toc_with_authors", "toc_json"):
        scache.gen_cache.invalidate(key)
    time.sleep(GENCACHE_CHECK_INTERVAL_SECONDS + 1)  # every process has noticed before anyone asks for the new stamp
    scache.set_shared_cache_elem("last_cached", time.time())
    result["data_js_restamped"] = True
if USE_VARNISH:
    from sefaria.system.varnish.common import VARNISH_ADM_ADDR, VARNISH_BAN_TIMEOUT_SECONDS, VARNISH_SECRET

    failed = []
    for t in titles:
        command = [
            "varnishadm",
            "-T",
            VARNISH_ADM_ADDR,
            "-S",
            VARNISH_SECRET,
            "ban",
            f"obj.http.url ~ {ban_pattern(t)}",
        ]
        try:
            subprocess.run(command, check=True, timeout=VARNISH_BAN_TIMEOUT_SECONDS, capture_output=True)
        except Exception as e:
            failed.append(f"{t}: {type(e).__name__}")
    result["varnish_banned"] = len(titles) - len(failed)
    result["varnish_ban_failed"] = failed
print("FINISH_RESULT " + json.dumps(result))
