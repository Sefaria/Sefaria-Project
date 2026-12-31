"""
Make a deployment's pods learn books that were inserted into (or deleted from) Mongo raw, for
`manage.py import_books` (see book_copy.py). Runs in a job beside the pods it restarts.

1. Drop the shared-cache keys a starting process reads (nothing is bumped, so running pods keep what they have).
2. Restart the web pods one at a time: wait until Ready, check it serves the books, let it warm up.
3. Restart the other pods that hold a library: autocomplete (name) and Celery workers (tasks, find-refs). A
   worker with the old library would publish a TOC without the books the next time it saves a text.
4. Check the shared TOC, re-stamp data.js, ban the titles in Varnish, update book search.
"""

import datetime
import json
import logging
import re
import subprocess
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass

from sefaria.helper.book_copy import SHARED_CACHE_KEYS, BookCopyError

WEB = "web"
OTHER_POOLS = ("name", "tasks", "find-refs")  # a deployment without one of them has no such pods
WARMUP_SECONDS = 600  # a restarted web pod is cold (empty Ref cache etc.); only one cold pod at a time
READY_TIMEOUT_SECONDS = 1200
POLL_SECONDS = 10


@dataclass
class Pod:
    name: str
    ready: bool
    created: datetime.datetime  # UTC, naive
    ip: str | None


class Cluster:
    """The pods of deployment `env` ("production", or a cauldron's name), from inside its cluster."""

    def __init__(self, env, namespace):
        from kubernetes import client, config

        config.load_incluster_config()
        self.env, self.namespace, self.api = env, namespace, client.CoreV1Api()
        self.not_found = client.exceptions.ApiException

    def pods(self, pool):
        result = []
        for pod in self.api.list_namespaced_pod(self.namespace, label_selector=f"app={pool}-{self.env}").items:
            if pod.metadata.deletion_timestamp or pod.status.phase in ("Succeeded", "Failed"):
                continue
            statuses = pod.status.container_statuses or []
            ready = pod.status.phase == "Running" and bool(statuses) and all(c.ready for c in statuses)
            created = pod.metadata.creation_timestamp.astimezone(datetime.UTC).replace(tzinfo=None)
            result.append(Pod(pod.metadata.name, ready, created, pod.status.pod_ip))
        return sorted(result, key=lambda p: p.name)

    def delete(self, name):
        try:
            self.api.delete_namespaced_pod(name, self.namespace)
        except self.not_found as e:
            if e.status != 404:  # already gone, e.g. replaced by a deploy
                raise


def wrong_in_pod(ip, host, titles, expect_present, tries=4):
    """Which books the pod's own gunicorn (no Varnish or load balancer) wrongly doesn't serve or, after an undo,
    still serves. Asks a few times, as each request may reach a different worker."""
    wrong = []
    for title in titles:
        url = f"http://{ip}:80/api/v2/raw/index/" + urllib.parse.quote(title.replace(" ", "_"))
        for _ in range(tries):
            request = urllib.request.Request(url, headers={"Host": host, "X-Forwarded-Proto": "https"})
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    present = json.loads(response.read() or b"{}").get("title") == title
            except Exception as e:
                wrong.append(f"{title}: {type(e).__name__}: {e}")
                break
            if present != expect_present:
                wrong.append(f"{title}: " + ("not served" if expect_present else "still served"))
                break
    return wrong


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


class Caches:
    """The deployment's shared caches and search, from this process."""

    def drop_startup_keys(self):
        from sefaria.system import cache as scache

        for key in SHARED_CACHE_KEYS:
            scache.delete_shared_cache_elem(key)

    def wrong_in_toc(self, titles, expect_present):
        from sefaria.system import cache as scache

        in_toc = toc_titles(json.loads(scache.get_shared_cache_elem("toc_json") or "[]"))
        return [t for t in titles if (t in in_toc) != expect_present]

    def restamp(self):
        """Have every process re-read the shared TOC (cheap: a Redis read each, no index-map rebuild), then
        re-stamp data.js: pages link /data.<last_cached>.js, cached for a year."""
        from sefaria.settings import GENCACHE_CHECK_INTERVAL_SECONDS
        from sefaria.system import cache as scache

        for key in ("toc", "toc_with_authors", "toc_json"):
            scache.gen_cache.invalidate(key)
        time.sleep(GENCACHE_CHECK_INTERVAL_SECONDS + 1)  # every process has noticed before the new stamp is out
        scache.set_shared_cache_elem("last_cached", time.time())

    def ban(self, titles):
        """Ban the titles in Varnish ("No book named" answers may be cached). Returns the bans that failed."""
        from sefaria.settings import USE_VARNISH

        if not USE_VARNISH:
            return []
        from sefaria.system.varnish.common import VARNISH_ADM_ADDR, VARNISH_BAN_TIMEOUT_SECONDS, VARNISH_SECRET

        failed = []
        admin = ["varnishadm", "-T", VARNISH_ADM_ADDR, "-S", VARNISH_SECRET, "ban"]
        for t in titles:
            try:
                command = [*admin, f"obj.http.url ~ {ban_pattern(t)}"]
                subprocess.run(command, check=True, timeout=VARNISH_BAN_TIMEOUT_SECONDS, capture_output=True)
            except Exception as e:
                failed.append(f"{t}: {type(e).__name__}")
        return failed

    def update_book_search(self, titles, present):
        """What saving or deleting an Index does to the book search. Loads the library: for the first time in this
        process, so with the new books. Never library.rebuild() here: it bumps index_map, and every process of
        the deployment would rebuild at once."""
        from sefaria import settings

        if not settings.SEARCH_INDEX_ON_SAVE:
            return
        from sefaria.model import library
        from sefaria.search import delete_book_doc, index_book_doc

        logging.getLogger("elastic_transport").setLevel(logging.WARNING)  # it logs two lines per book
        for t in titles:
            index_book_doc(library.get_index(t)) if present else delete_book_doc(t)


class Refresh:
    def __init__(self, run, cluster, caches, host, log, warmup=WARMUP_SECONDS):
        self.run, self.cluster, self.caches, self.host, self.log = run, cluster, caches, host, log
        self.warmup = warmup

    def go(self, expect_present, done_status):
        doc = self.run.doc()
        self.titles, self.expect_present = doc["books"], expect_present
        if not expect_present:  # after an undo, leave alone a book that is there again, made by someone else
            self.titles = [t for t in self.titles if not self.run.db.index.find_one({"title": t}, {"_id": 1})]
        self.started = doc.get("refresh_started")
        if not self.started:  # recorded once, so a resume only restarts the pods still left
            self.run.set(refresh_started=datetime.datetime.now(datetime.UTC).replace(tzinfo=None, microsecond=0))
            self.started = self.run.doc()["refresh_started"]

        if self._outdated(WEB):
            self.caches.drop_startup_keys()  # only when a pod is about to start and rebuild them
            self._restart_outdated(WEB)
        for pool in OTHER_POOLS:
            self._restart_outdated(pool)
        self.log("Checking every web pod ...")
        for pod in self.cluster.pods(WEB):
            if pod.ready:  # one still starting (a deploy, a scale-up) read the books from Mongo as it started
                self._check(pod)
        self._check_toc()
        self.caches.restamp()
        failed = self.caches.ban(self.titles)
        if failed:
            self.log(f"WARNING: Varnish bans failed, those cached pages expire on their own: {failed}")
        self.caches.update_book_search(self.titles, expect_present)
        self.run.set(status=done_status, refresh_started=None)  # an undo after this copy refreshes afresh

    def _check_toc(self):
        wrong = self.caches.wrong_in_toc(self.titles, self.expect_present)
        if wrong:
            # A text saved on a not-yet-restarted process published that process's old TOC to everyone.
            self.log("The shared TOC is stale; restarting one more web pod to rebuild it ...")
            self.caches.drop_startup_keys()
            self._restart(WEB, self.cluster.pods(WEB)[0])
            wrong = self.caches.wrong_in_toc(self.titles, self.expect_present)
        if wrong:
            state = "missing from" if self.expect_present else "still in"
            raise BookCopyError(f"{state} the rebuilt TOC: {wrong}. Continue with --resume {self.run.id}")

    def _outdated(self, pool):
        return [p for p in self.cluster.pods(pool) if p.created < self.started]

    def _restart_outdated(self, pool):
        # Listed again each time: a deploy may replace pods while this runs.
        while outdated := self._outdated(pool):
            self.log(f"{pool}: {len(outdated)} pods to restart")
            self._restart(pool, outdated[0])
            if pool == WEB and len(outdated) > 1:
                self.log(f"  letting it warm up for {self.warmup // 60} minutes")
                self._sleep(self.warmup)

    def _restart(self, pool, pod):
        before = self.cluster.pods(pool)
        wanted = max(1, sum(p.ready for p in before))  # not all pods: a deploy may be bringing up extra ones
        names = {p.name for p in before}
        self.log(f"  restarting {pod.name}")
        self.cluster.delete(pod.name)
        deadline = time.monotonic() + READY_TIMEOUT_SECONDS
        while True:
            pods = self.cluster.pods(pool)
            new = [p for p in pods if p.name not in names]
            replaced = pod.name not in {p.name for p in pods} and any(p.ready for p in new)
            if replaced and sum(p.ready for p in pods) >= wanted:
                break
            if time.monotonic() > deadline:
                raise BookCopyError(f"{pool}: not back to {wanted} Ready pods. Continue with --resume {self.run.id}")
            self._sleep(POLL_SECONDS)
        if pool == WEB:
            for p in new:
                if p.ready:
                    self._check(p)

    def _check(self, pod):
        wrong = wrong_in_pod(pod.ip, self.host, self.titles, self.expect_present)
        if wrong:
            raise BookCopyError(f"{pod.name}: {wrong[:5]}. No more pods restarted; --resume {self.run.id}")
        self.log(f"  {pod.name} " + ("serves" if self.expect_present else "no longer serves") + " the books")

    def _sleep(self, seconds):
        """Sleep, still telling the lock that this job is alive."""
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            self.run.beat()
            time.sleep(min(left, 60))
