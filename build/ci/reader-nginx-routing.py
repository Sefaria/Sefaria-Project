#!/usr/bin/env python3
"""
Who answers which request at nginx, for the new reader's chart modes (reader-next/docs/DEPLOYMENT.md). Local, no cluster:

  python3 build/ci/reader-nginx-routing.py            # every mode below; exit 1 on any unexpected route
  python3 build/ci/reader-nginx-routing.py --table    # also print the routing table per mode

For each mode it renders the chart (helm template), takes the nginx config out of the ConfigMap, substitutes the variables the
container's entrypoint substitutes, points the cluster-only upstreams at two local stubs ("varnish" on :18040, "reader" on :13000),
runs `nginx -t` and then nginx itself on :18080, and asks it for a set of paths with and without the cookie reader_version=next.
Needs helm and nginx on PATH (and nothing but the standard library). Ports are fixed; nothing else may listen on them.
"""

import http.server
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CHART = os.path.join(ROOT, "helm-chart", "sefaria")
NGINX_PORT, VARNISH_PORT, READER_PORT = 18080, 18040, 13000
ENV = "t"
LIBRARY = f"www.{ENV}.cauldron.sefaria.org"
VOICES = f"voices.{ENV}.cauldron.sefaria.org"

# (path, host, who answers without the cookie, who answers with reader_version=next) per mode; "307" = a redirect from nginx itself
OPTIN = [
    ("/Genesis.1", LIBRARY, "varnish", "reader"),
    ("/texts", LIBRARY, "varnish", "reader"),
    ("/topics/light", LIBRARY, "varnish", "reader"),  # LIBRARY_ONLY_PREFIXES: the client's on the Library host
    ("/login", LIBRARY, "varnish", "reader"),
    (
        "/activity/Genesis.1/en/The_Koren_Jerusalem_Bible",
        LIBRARY,
        "varnish",
        "reader",
    ),  # rendered by the client under a Django prefix
    ("/activity", LIBRARY, "varnish", "varnish"),
    ("/settings/account", LIBRARY, "varnish", "varnish"),
    ("/admin/", LIBRARY, "varnish", "varnish"),
    ("/logout", LIBRARY, "varnish", "varnish"),
    ("/sefaria.js", LIBRARY, "varnish", "varnish"),
    ("/data.js", LIBRARY, "varnish", "varnish"),
    ("/healthz", LIBRARY, "varnish", "varnish"),
    ("/favicon.ico", LIBRARY, "varnish", "varnish"),
    ("/site.webmanifest", LIBRARY, "varnish", "varnish"),
    ("/manifest.json", LIBRARY, "varnish", "varnish"),
    ("/llms.txt", LIBRARY, "varnish", "varnish"),
    ("/.well-known/apple-app-site-association", LIBRARY, "varnish", "varnish"),
    ("/api/v3/texts/Genesis.1", LIBRARY, "varnish", "varnish"),
    ("/static/js/x.js", LIBRARY, "static", "static"),
    ("/robots.txt", LIBRARY, "static", "static"),
    ("/sheets/1", LIBRARY, "307", "307"),  # the Voices module redirects stay first
    ("/profile/x", LIBRARY, "307", "307"),
    (
        "/assets/index-x.js",
        LIBRARY,
        "reader",
        "reader",
    ),  # optin: the reader's bundles, cookie or not (an open page's lazy chunks)
    ("/Genesis.1", VOICES, "varnish", "varnish"),  # the Voices server block never sees the reader
    ("/topics/light", VOICES, "varnish", "varnish"),
]
ASSETS = "/assets/index-x.js"
MODES = {
    "legacy": ([], [(p, h, "varnish", "varnish") if p == ASSETS else (p, h, a, a) for p, h, a, _ in OPTIN]),
    "optin": (["--set", "nodejs.mode=optin"], OPTIN),
    # the kill switch: the cookie changes nothing; the reader's bundles still come from it
    "optin-killed": (
        ["--set", "nodejs.mode=optin", "--set", "reader.optin.enabled=false"],
        [(p, h, a, a) for p, h, a, _ in OPTIN],
    ),
    "reader": (["--set", "nodejs.mode=reader"], [(p, h, b, b) for p, h, _, b in OPTIN]),
}


class Stub(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.posted = self.rfile.read(int(self.headers.get("content-length") or 0)).decode()
        self.do_GET()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        body = (
            f"{self.server.name} {self.path} body={getattr(self, 'posted', '')} rid={self.headers.get('x-request-id')} "
            f"xfh={self.headers.get('x-forwarded-host')}"
        ).encode()
        self.send_response(200)
        self.send_header("content-type", "text/plain")
        self.send_header("x-stub", self.server.name)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def log_message(self, *a):
        pass


def stub(name, port):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Stub)
    srv.name = name
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def literal_block(manifest, key):
    """The value of `key: |` in the ConfigMap's data (a YAML literal block, indented 4), without a YAML library."""
    lines = manifest.split("\n")
    start = lines.index(f"  {key}: |") + 1
    body = []
    for line in lines[start:]:
        if line.strip() and not line.startswith("    "):
            break
        body.append(line[4:])
    return "\n".join(body).rstrip("\n") + "\n"


def render(args, work):
    out = subprocess.run(
        [
            "helm",
            "template",
            "t",
            CHART,
            "--set",
            f"deployEnv={ENV}",
            "--show-only",
            "templates/configmap/nginx.yaml",
            # optin/reader refuse the default mutable reader image tag (sefaria.readerImage); this check is about nginx
            "--set",
            "reader.allowMutableImage=true",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    conf = literal_block(out, "nginx.template.conf")
    subst = {
        "ENV_NAME": ENV,
        "VARNISH_HOST": "127.0.0.1",
        "SEARCH_HOST": "127.0.0.1",
        "RELEASE_TAG": "1",
        "STRAPI_LOCATION": "https://strapi.example",
        "ELASTIC_AUTH_HEADER": "eDp5",
    }
    for k, v in subst.items():
        conf = conf.replace("${%s}" % k, v)
    conf = conf.replace("server 127.0.0.1:8040;", f"server 127.0.0.1:{VARNISH_PORT};")
    conf = re.sub(r"server (node|reader)-%s:3000;" % ENV, f"server 127.0.0.1:{READER_PORT};", conf)
    conf = conf.replace("user www-data;", "").replace("resolver 8.8.8.8 8.8.4.4;", "")
    conf = conf.replace("/var/log/nginx/error.log", f"{work}/error.log").replace(
        "/var/run/nginx.pid", f"{work}/nginx.pid"
    )
    conf = conf.replace("access_log /dev/stdout structured;", f"access_log {work}/access.log structured;")
    conf = re.sub(r"listen 80;", f"listen {NGINX_PORT};", conf).replace("listen [::]:80;", "")
    conf = conf.replace("alias /app/", f"alias {work}/app/")
    os.makedirs(f"{work}/app/static/js", exist_ok=True)
    open(f"{work}/app/robots.txt", "w").write("static robots")
    open(f"{work}/app/static/js/x.js", "w").write("static x.js")
    open(f"{work}/nginx.conf", "w").write(conf)
    return f"{work}/nginx.conf"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def fetch(path, host, cookie, method="GET", headers=None):
    """`cookie`: False (none), True (reader_version=next), or the Cookie header itself."""
    cookie_header = "reader_version=next" if cookie is True else cookie or None
    req = urllib.request.Request(
        f"http://127.0.0.1:{NGINX_PORT}{path}",
        method=method,
        data=b"x=1" if method == "POST" else None,
        headers={"Host": host, **({"Cookie": cookie_header} if cookie_header else {}), **(headers or {})},
    )
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=15) as r:
            return r.headers.get("x-stub") or "static", r.read().decode()
    except urllib.error.HTTPError as e:
        return str(e.code), ""


def ask(path, host, cookie, method="GET"):
    """Who answered: "varnish" or "reader" (the stubs), "static" (nginx's own files), or nginx's own status code."""
    return fetch(path, host, cookie, method)[0]


def wait_port(port):
    for _ in range(50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.1)
    raise RuntimeError(f"nothing on :{port}")


def main():
    table = "--table" in sys.argv
    stubs = [stub("varnish", VARNISH_PORT), stub("reader", READER_PORT)]
    failures = 0
    try:
        for mode, (args, cases) in MODES.items():
            work = tempfile.mkdtemp(prefix=f"reader-nginx-{mode}-")
            conf = render(args, work)
            t = subprocess.run(
                ["nginx", "-t", "-p", work, "-e", f"{work}/error.log", "-c", conf], capture_output=True, text=True
            )
            print(f"[{mode}] nginx -t: {'ok' if t.returncode == 0 else t.stderr.strip()}")
            if t.returncode:
                failures += 1
                continue
            proc = subprocess.Popen(["nginx", "-p", work, "-e", f"{work}/error.log", "-c", conf, "-g", "daemon off;"])
            try:
                wait_port(NGINX_PORT)
                for path, host, plain, opted in cases:
                    got = (ask(path, host, False), ask(path, host, True))
                    ok = got == (plain, opted)
                    failures += not ok
                    if table or not ok:
                        print(
                            f"  {'ok ' if ok else 'BAD'} {host:32} {path:52} no cookie → {got[0]:8} cookie → {got[1]:8}"
                            + ("" if ok else f" (expected {plain}, {opted})")
                        )
                print(f"[{mode}] {len(cases)} paths checked")
                # follow me: a follow link, or a browser in a follow session (reader_follow=1), reaches the new reader without the
                # opt-in cookie in optin mode; never in legacy or with the kill switch; Django's paths and the Voices host are untouched
                to_reader = mode in ("optin", "reader")
                sid = "A" * 43
                follow_cases = [
                    (f"/Genesis.1?follow={sid}", LIBRARY, False, "reader" if to_reader else "varnish"),
                    (
                        f"/Genesis.1?lang=en&with=Share&follow={sid}",
                        LIBRARY,
                        False,
                        "reader" if to_reader else "varnish",
                    ),
                    ("/Genesis.1", LIBRARY, "reader_follow=1", "reader" if to_reader else "varnish"),
                    (
                        "/Genesis.1",
                        LIBRARY,
                        "sessionid=x; reader_follow=1; csrftoken=y",
                        "reader" if to_reader else "varnish",
                    ),
                    ("/Genesis.1?follow=short", LIBRARY, False, "reader" if mode == "reader" else "varnish"),
                    (f"/Genesis.1?follow={sid}x", LIBRARY, False, "reader" if mode == "reader" else "varnish"),
                    ("/Genesis.1", LIBRARY, "reader_follow=0", "reader" if mode == "reader" else "varnish"),
                    ("/Genesis.1", LIBRARY, "reader_version=classic", "reader" if mode == "reader" else "varnish"),
                    (f"/settings/account?follow={sid}", LIBRARY, "reader_follow=1", "varnish"),
                    (f"/api/v3/texts/Genesis.1?follow={sid}", LIBRARY, "reader_follow=1", "varnish"),
                    (f"/Genesis.1?follow={sid}", VOICES, "reader_follow=1", "varnish"),
                ]
                for path, host, cookie, want in follow_cases:
                    got = ask(path, host, cookie)
                    ok = got == want
                    failures += not ok
                    if table or not ok:
                        print(
                            f"  {'ok ' if ok else 'BAD'} follow {host:32} {path[:60]:60} cookie {cookie or '-'!s:40} → {got}"
                            + ("" if ok else f" (expected {want})")
                        )
                print(f"[{mode}] {len(follow_cases)} follow-me routes checked")
                # Social: /social and everything under it reach the new reader without the opt-in cookie in optin mode, and so does
                # any page once the reader has set reader_social=1; never in legacy or with the kill switch
                social_cases = [
                    ("/social", LIBRARY, False, "reader" if to_reader else "varnish"),
                    ("/social/", LIBRARY, False, "reader" if to_reader else "varnish"),
                    ("/social/rooms/abc?x=1", LIBRARY, False, "reader" if to_reader else "varnish"),
                    ("/Genesis.1", LIBRARY, "reader_social=1", "reader" if to_reader else "varnish"),
                    ("/Genesis.1", LIBRARY, "sessionid=x; reader_social=1", "reader" if to_reader else "varnish"),
                    ("/socialx", LIBRARY, False, "reader" if mode == "reader" else "varnish"),
                    ("/Genesis.1", LIBRARY, "reader_social=0", "reader" if mode == "reader" else "varnish"),
                    ("/api/social/token", LIBRARY, "reader_social=1", "varnish"),
                    ("/settings/account", LIBRARY, "reader_social=1", "varnish"),
                    ("/social", VOICES, "reader_social=1", "varnish"),
                ]
                for path, host, cookie, want in social_cases:
                    got = ask(path, host, cookie)
                    ok = got == want
                    failures += not ok
                    if table or not ok:
                        print(
                            f"  {'ok ' if ok else 'BAD'} social {host:32} {path[:60]:60} cookie {cookie or '-'!s:40} → {got}"
                            + ("" if ok else f" (expected {want})")
                        )
                print(f"[{mode}] {len(social_cases)} Social routes checked")
                # Reader Experiments: an active experiment (reader_exp=<slug>) and a try-link (?exp=<slug>) reach
                # the new reader without the opt-in cookie in optin mode (the Experiments page comes with its route, in phase 1); never in legacy or with the kill switch; Django's paths and
                # the Voices host are untouched. The follow-me cases above still pass with the two fields added after $arg_follow.
                experiments_cases = [
                    ("/Genesis.1", LIBRARY, "reader_exp=sample_reading_time", "reader" if to_reader else "varnish"),
                    (
                        "/Genesis.1",
                        LIBRARY,
                        "sessionid=x; reader_exp=sample_reading_time; csrftoken=y",
                        "reader" if to_reader else "varnish",
                    ),
                    ("/Genesis.1", LIBRARY, "reader_exp=", "reader" if mode == "reader" else "varnish"),
                    ("/experiments", LIBRARY, False, "reader" if mode == "reader" else "varnish"),
                    ("/experiments/", LIBRARY, False, "reader" if mode == "reader" else "varnish"),
                    ("/experiments/foo", LIBRARY, False, "reader" if mode == "reader" else "varnish"),
                    ("/experimentsx", LIBRARY, False, "reader" if mode == "reader" else "varnish"),
                    ("/Genesis.1?exp=sample_reading_time", LIBRARY, False, "reader" if to_reader else "varnish"),
                    (
                        "/Genesis.1?lang=en&exp=sample_reading_time",
                        LIBRARY,
                        False,
                        "reader" if to_reader else "varnish",
                    ),
                    ("/Genesis.1?exp=", LIBRARY, False, "reader" if mode == "reader" else "varnish"),
                    ("/Genesis.1?xexp=a", LIBRARY, False, "reader" if mode == "reader" else "varnish"),
                    (
                        f"/Genesis.1?follow={'A' * 43}&exp=",
                        LIBRARY,
                        "reader_exp=",
                        "reader" if to_reader else "varnish",
                    ),
                    ("/api/experiments", LIBRARY, "reader_exp=sample_reading_time", "varnish"),
                    ("/api/experiments?exp=sample_reading_time", LIBRARY, "reader_exp=sample_reading_time", "varnish"),
                    ("/settings/account", LIBRARY, "reader_exp=sample_reading_time", "varnish"),
                    ("/experiments", VOICES, "reader_exp=sample_reading_time", "varnish"),
                    ("/Genesis.1?exp=sample_reading_time", VOICES, "reader_exp=sample_reading_time", "varnish"),
                ]
                for path, host, cookie, want in experiments_cases:
                    got = ask(path, host, cookie)
                    ok = got == want
                    failures += not ok
                    if table or not ok:
                        print(
                            f"  {'ok ' if ok else 'BAD'} experiments {host:32} {path[:60]:60} cookie {cookie or '-'!s:40} → {got}"
                            + ("" if ok else f" (expected {want})")
                        )
                print(f"[{mode}] {len(experiments_cases)} Experiments routes checked")
                if mode in ("optin", "reader"):
                    # nginx sets X-Forwarded-Host itself: a value the client sends never reaches the reader
                    seen = fetch("/Genesis.1", LIBRARY, True, headers={"X-Forwarded-Host": "evil.example"})[1]
                    ok = seen.endswith(f"xfh={LIBRARY}")
                    failures += not ok
                    print(f"  {'ok ' if ok else 'BAD'} X-Forwarded-Host sent to the reader: {seen!r}")
                    # nginx's own request id ($request_id, 32 hex) reaches the reader and Varnish, never the client's own
                    rids = []
                    for path, cookie in (("/Genesis.1", True), ("/api/v3/texts/Genesis.1", True), ("/admin/", False)):
                        who, seen = fetch(path, LIBRARY, cookie, headers={"X-Request-Id": "client-chosen-id"})
                        rids.append((who, re.search(r" rid=(\S+) ", seen).group(1)))
                    ok = [w for w, _ in rids] == ["reader", "varnish", "varnish"] and all(
                        re.fullmatch(r"[0-9a-f]{32}", r) for _, r in rids
                    )
                    failures += not ok
                    print(f"  {'ok ' if ok else 'BAD'} X-Request-Id to the reader, /api/ and a Django path: {rids}")
                    # a write with the cookie reaches the reader, body and all
                    page = fetch("/Genesis.1", LIBRARY, True, "POST")
                    got = ask("/api/profile/x", LIBRARY, True, "POST"), page[0]
                    ok = got == ("varnish", "reader") and " body=x=1 " in page[1]
                    failures += not ok
                    print(f"  {'ok ' if ok else 'BAD'} POST with the cookie: /api → {got[0]}, a page → {got[1]}")
                    # the reader down (nothing listening): a read falls back to Varnish/Django; a write is never replayed (502)
                    stubs[1].shutdown()
                    stubs[1].server_close()
                    down = [
                        (p, m, ask(p, LIBRARY, True, m))
                        for p, m in (
                            ("/Genesis.1", "GET"),
                            ("/Genesis.1", "HEAD"),
                            (ASSETS, "GET"),
                            ("/Genesis.1", "POST"),
                        )
                    ]
                    want = [
                        ("/Genesis.1", "GET", "varnish"),
                        ("/Genesis.1", "HEAD", "varnish"),
                        (ASSETS, "GET", "varnish"),
                        ("/Genesis.1", "POST", "502"),
                    ]
                    ok = down == want
                    failures += not ok
                    print(
                        f"  {'ok ' if ok else 'BAD'} reader down, with the cookie: {down}"
                        + ("" if ok else f" (expected {want})")
                    )
                    seen = fetch("/Genesis.1", LIBRARY, True, headers={"X-Request-Id": "client-chosen-id"})[1]
                    ok = bool(re.search(r" rid=[0-9a-f]{32} ", seen))
                    failures += not ok
                    print(f"  {'ok ' if ok else 'BAD'} reader down: Varnish still gets nginx's X-Request-Id: {seen!r}")
                    stubs[1] = stub("reader", READER_PORT)
            finally:
                proc.terminate()
                proc.wait()
                shutil.rmtree(work, ignore_errors=True)
    finally:
        for s in stubs:
            s.shutdown()
    print("FAIL" if failures else "PASS", f"({failures} unexpected)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
