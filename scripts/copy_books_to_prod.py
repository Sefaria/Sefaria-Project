#!/usr/bin/env python3
"""
Copy new books from a cauldron to prod, then refresh prod's web pods one at a time.

  export SEFARIA_PROD_JUMP=<user>@<jump host>     # prod Mongo's SSH jump host (not in the public repo)
  python scripts/copy_books_to_prod.py --cauldron <name> -f <key file> --titles "A" "B"
  python scripts/copy_books_to_prod.py --cauldron <name> -f <key file> --category "Mishnah/Modern Commentary on Mishnah/Kehati"
  ... --execute                       # without it: a dry run that inserts nothing
  python scripts/copy_books_to_prod.py --undo <run dir> -f <key file>   # remove the books a run copied
  python scripts/copy_books_to_prod.py --resume <run dir>              # finish a run that stopped part way

To rehearse without prod, add --to-cauldron <other cauldron>: the same run (insert, pod-by-pod restart,
TOC check, undo) against that cauldron's Mongo and web pods. No key needed.

Steps:
  1. cauldron scratch pod (ORM): validate the books; list their terms, categories, authors, links,
     versions and segments
  2. laptop (pymongo; cauldron Mongo by Kubernetes port-forward, prod Mongo by SSH through the jump
     host): check prod; drop books that can't move, skip terms and categories prod already has
  3. --execute: insert the raw documents into prod (+ search-queue items), record their ids
  4. prod web pod: drop the shared-cache keys new processes read (nothing is bumped)
  5. restart prod web pods one at a time: wait until Ready, check it serves the books, let it warm
     up 10 minutes (a restarted pod is cold), next
  6. prod web pod: check the rebuilt TOC, re-stamp data.js, ban the titles in Varnish

Copies term, category, index, vstate, texts, links. Not topic links, marked-up chunks, manuscripts,
history. Tasks and name-service pods are not restarted: they learn the books on their next restart.
An executed run is recorded in ~/.sefaria/book_copy/<timestamp>/run.json -- what --undo and
--resume work from. Records of finished runs are deleted automatically after 30 days.
"""

import argparse
import contextlib
import datetime
import json
import os
import select
import shutil
import socket
import sys
import threading
import time

import paramiko
import pymongo
from bson import json_util
from kubernetes import client as k8s_client
from kubernetes import config as k8s_config
from kubernetes.client.rest import ApiException
from kubernetes.stream import portforward, stream

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sefaria.helper import book_copy  # noqa: E402 (plain pymongo; no Django setup)

DEV_CONTEXT = "gke_development-205018_us-east1-b_cluster-1"
PROD_CONTEXT = "gke_production-deployment_us-east1-b_cluster-1"
NAMESPACE = "default"
PROD_WEB_PODS = "production-web-"
PROD_DB = "sefaria"
JUMP_PORT = 2968
JUMP_MONGO_HOST = "mongo"  # prod Mongo as the jump host resolves it
POD_WARMUP_SECONDS = 600  # a restarted pod is cold (empty Ref cache etc.); only one cold pod at a time
RUNS_DIR = os.path.expanduser("~/.sefaria/book_copy")
KEEP_RUNS_DAYS = 30


# --- Kubernetes (the official client; the kubeconfig contexts kubectl uses) ---


def no_ready_pod(prefix):
    return (
        f"no Ready pod starting with {prefix}. If that's a cauldron, it may be asleep (scaled to zero when idle):"
        " open its URL, wait until its web pod is Ready, and run this again."
    )


class Cluster:
    def __init__(self, context):
        self.context = context
        self.api = k8s_client.CoreV1Api(api_client=k8s_config.new_client_from_config(context=context))

    def pods(self, prefix, created=False):
        """{name: ready?} -- or {name: (ready?, creation time)} -- for the pods whose name starts with `prefix`."""
        result = {}
        for pod in self.api.list_namespaced_pod(NAMESPACE).items:
            name = pod.metadata.name
            if not name.startswith(prefix) or pod.metadata.deletion_timestamp:
                continue
            statuses = pod.status.container_statuses or []
            ready = pod.status.phase == "Running" and bool(statuses) and all(c.ready for c in statuses)
            result[name] = (ready, pod.metadata.creation_timestamp) if created else ready
        return result

    def ended(self, pod):
        """Why `pod` can no longer run anything (e.g. "DeadlineExceeded", "Evicted"), or None if it still can."""
        try:
            status = self.api.read_namespaced_pod(pod, NAMESPACE).status
        except ApiException as e:
            return "deleted" if e.status == 404 else None
        except Exception:  # the API is unreachable for now; says nothing about the pod
            return None
        return (status.reason or status.phase) if status.phase in ("Succeeded", "Failed") else None

    def ready_pod(self, prefix):
        ready = sorted(p for p, ok in self.pods(prefix).items() if ok)
        if not ready:
            raise SystemExit(no_ready_pod(prefix))
        return ready[0]

    def exec(self, pod, command, timeout=None):
        """Run `command` (a list) in the pod's web container; returns (exit code, stdout, stderr)."""
        response = stream(
            self.api.connect_get_namespaced_pod_exec,
            pod,
            NAMESPACE,
            container="web",
            command=command,
            stdin=False,
            stdout=True,
            stderr=True,
            tty=False,
            _preload_content=False,
        )
        response.run_forever(timeout=timeout)
        out, err = response.read_stdout(), response.read_stderr()
        code = response.returncode
        response.close()
        return code, out or "", err or ""

    def delete_pod(self, name, wait=True, timeout=300):
        try:
            self.api.delete_namespaced_pod(name, NAMESPACE)
        except ApiException as e:
            if e.status != 404:
                raise
        deadline = time.time() + timeout
        while wait and time.time() < deadline:
            try:
                self.api.read_namespaced_pod(name, NAMESPACE)
            except ApiException as e:
                if e.status == 404:
                    return
                raise
            time.sleep(3)

    def pod_for_service(self, service):
        """A pod behind `service` (the client port-forwards to pods, not services)."""
        endpoints = self.api.read_namespaced_endpoints(service, NAMESPACE)
        for subset in endpoints.subsets or []:
            for address in subset.addresses or []:
                if address.target_ref and address.target_ref.kind == "Pod":
                    return address.target_ref.name
        raise SystemExit(f"no Ready pod behind service {service} in {self.context}")

    def port_forward_socket(self, pod, port):
        """One connection to `port` on `pod`, as a socket."""
        forward = portforward(self.api.connect_get_namespaced_pod_portforward, pod, NAMESPACE, ports=str(port))
        return forward.socket(port)


def run_script(cluster, pod, name, args, marker):
    """Run book_copy_pod_scripts/<name>.py in `pod` and return the JSON on its `marker` line.
    Only for scripts that don't load the library: in a live web container that would be a second library
    beside gunicorn's (a cauldron web container was OOM-killed that way). source.py uses a scratch pod."""
    command = ["sh", "-c", 'cd /app && python -c "$0" "$1"', book_copy.pod_script(name), json.dumps(args)]
    code, out, err = cluster.exec(pod, command, timeout=600)
    lines = [line for line in out.splitlines() if line.startswith(marker + " ")]
    if code != 0 or not lines:
        print(out[-3000:], err[-3000:], sep="\n", file=sys.stderr)
        raise SystemExit(f"{name}.py in {pod} failed (exit {code})")
    return json.loads(lines[-1][len(marker) + 1 :])


def run_detached(cluster, pod, name, args, poll_seconds=15):
    """Run book_copy_pod_scripts/<name>.py in `pod` in the background and poll for it, instead of holding one
    exec stream open for the whole run (a long silent exec can be cut, and then the result is lost). Prints
    progress from its TOTAL/BOOK lines; returns its stdout. Only for a scratch pod we own."""
    cluster.exec(pod, ["sh", "-c", 'printf %s "$0" > /tmp/job.py', book_copy.pod_script(name)], timeout=60)
    start = (
        'cd /app && (python /tmp/job.py "$0" > /tmp/job.out 2> /tmp/job.err; echo $? > /tmp/job.rc) > /dev/null 2>&1 &'
    )
    cluster.exec(pod, ["sh", "-c", start, json.dumps(args)], timeout=60)
    poll = "cat /tmp/job.rc 2>/dev/null; echo; grep -m1 '^TOTAL ' /tmp/job.out 2>/dev/null; grep -c '^BOOK ' /tmp/job.out 2>/dev/null; true"
    last = None
    while True:
        time.sleep(poll_seconds)
        try:
            code, out, _ = cluster.exec(pod, ["sh", "-c", poll], timeout=60)
        except Exception:
            code = None
        if code != 0:  # one dropped exec costs nothing, try again next round -- unless the pod itself is gone
            ended = cluster.ended(pod)
            if ended:
                raise SystemExit(f"validation lost: scratch pod {pod} ended ({ended}) before it finished")
            continue
        rc, *rest = out.split("\n")
        total = next((r[6:] for r in rest if r.startswith("TOTAL ")), "?")
        done = next((r for r in rest if r.strip().isdigit()), "0")
        if (done, total) != last:
            print(f"  validated {done}/{total} books")
            last = (done, total)
        if rc.strip():
            break
    _, out, _ = cluster.exec(pod, ["cat", "/tmp/job.out"], timeout=300)
    if rc.strip() != "0":
        _, err, _ = cluster.exec(pod, ["tail", "-c", "3000", "/tmp/job.err"], timeout=60)
        killed = " (killed -- out of memory?)" if rc.strip() == "137" else ""
        raise SystemExit(f"validation in {pod} exited with {rc.strip()}{killed}:\n{err}")
    return out


@contextlib.contextmanager
def scratch_pod(cluster, prefix, name):
    """A short-lived copy of a web pod -- same image, env, secrets and volumes -- that serves nothing:
    no labels (so no Service routes to it and its rollout doesn't adopt it), no probes, sleeping until
    we exec into it, gone within an hour even if this script dies. Deleted on exit."""
    source = cluster.api.read_namespaced_pod(cluster.ready_pod(prefix), NAMESPACE)
    spec = cluster.api.api_client.sanitize_for_serialization(source.spec)
    web = next(c for c in spec["containers"] if c["name"] == "web")
    web["command"] = ["sleep", "3600"]
    web.pop("args", None)
    for key in ("livenessProbe", "readinessProbe", "startupProbe", "lifecycle"):
        web.pop(key, None)
    spec["containers"] = [web]
    for key in ("nodeName", "hostname", "subdomain"):
        spec.pop(key, None)
    spec["restartPolicy"] = "Never"
    spec["activeDeadlineSeconds"] = 3600
    cluster.api.create_namespaced_pod(
        NAMESPACE, {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": name}, "spec": spec}
    )
    try:
        deadline = time.time() + 300
        while not cluster.pods(name).get(name):
            if time.time() > deadline:
                raise SystemExit(f"scratch pod {name} didn't become Ready within 5 minutes")
            time.sleep(3)
        yield name
    finally:
        cluster.delete_pod(name, wait=False)


def pods_older_than(cluster, prefix, moment):
    return sorted(name for name, (_, created) in cluster.pods(prefix, created=True).items() if created < moment)


def restart_one_by_one(cluster, prefix, todo, check, timeout=900):
    """Restart the pods in `todo`, one at a time. After each: wait until all are Ready, `check(new pod)`
    (stops the run if it fails), then let it warm up before the next."""
    current = cluster.pods(prefix, created=True)
    total = sum(ready for ready, _ in current.values())  # not all pods: a deploy may be bringing up extra ones
    for i, name in enumerate(todo, 1):
        print(f"  [{i}/{len(todo)}] restarting {name}")
        before = set(current)
        cluster.delete_pod(name)
        deadline = time.time() + timeout
        while True:
            current = cluster.pods(prefix, created=True)
            if name not in current and sum(ready for ready, _ in current.values()) >= total:
                break
            if time.time() > deadline:
                raise SystemExit(
                    f"{prefix}*: not back to {total} Ready pods after {timeout}s; stopping here (--resume continues)"
                )
            time.sleep(5)
        for new in sorted(set(current) - before):
            check(new)
        if i < len(todo):
            print(f"  letting it warm up for {POD_WARMUP_SECONDS // 60} minutes before the next pod")
            time.sleep(POD_WARMUP_SECONDS)


# --- Mongo connections ---


class LocalForward:
    """A local port for pymongo. Each connection to it gets its own remote stream from `connect()` -- a
    Kubernetes port-forward socket or an SSH channel -- since pymongo opens several connections and both
    libraries give one stream per call."""

    def __init__(self, connect, what):
        self.connect, self.what = connect, what
        self.closed = False
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(32)
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                local, _ = self.server.accept()
            except OSError:  # closed
                return
            threading.Thread(target=self._pipe, args=(local,), daemon=True).start()

    def _pipe(self, local):
        try:
            remote = self.connect()
        except Exception as e:
            if not self.closed:  # at exit pymongo may still reconnect after the client's temp files are gone
                print(f"{self.what}: {type(e).__name__}: {e}", file=sys.stderr)
            local.close()
            return
        try:
            while True:
                readable, _, _ = select.select([local, remote], [], [], 300)
                for source in readable:
                    data = source.recv(65536)
                    if not data:
                        return
                    (remote if source is local else local).sendall(data)
        except OSError:
            return
        finally:
            local.close()
            remote.close()

    def uri(self):
        return f"mongodb://127.0.0.1:{self.port}/?directConnection=true"

    def close(self):
        self.closed = True
        self.server.close()


class Connections:
    """The tunnels a run opens; all closed on exit."""

    def __init__(self):
        self.forwards, self.ssh_clients = [], []

    def forward(self, connect, what):
        self.forwards.append(LocalForward(connect, what))
        return self.forwards[-1].uri()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        for f in self.forwards:
            f.close()
        for c in self.ssh_clients:
            c.close()


def target_for(name):
    """Where books go: prod, or (to rehearse) another cauldron. Saved in the run record."""
    if name in (None, "prod"):
        return {"name": "prod", "context": PROD_CONTEXT, "web_pods": PROD_WEB_PODS, "host": "www.sefaria.org"}
    return {"name": name, "context": DEV_CONTEXT, "web_pods": f"{name}-web-", "host": f"{name}.cauldron.sefaria.org"}


def cauldron_db(connections, mongo):
    """A cauldron's Mongo, from the settings its own web pod reports. MONGO_HOST may be a full
    in-cluster name (x.default.svc.cluster.local); the service is its first label."""
    cluster = Cluster(DEV_CONTEXT)
    pod = cluster.pod_for_service(mongo["host"].split(".")[0])
    uri = connections.forward(lambda: cluster.port_forward_socket(pod, int(mongo["port"])), "cauldron Mongo forward")
    client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=20000)
    return client, client[mongo["db"]]


def target_db(target, args, connections):
    if target["name"] == "prod":
        return prod_db(args, connections)
    cluster = Cluster(DEV_CONTEXT)
    mongo = run_script(cluster, cluster.ready_pod(target["web_pods"]), "mongo_info", {}, "MONGO_INFO")
    return cauldron_db(connections, mongo)


def prod_db(args, connections):
    jump = os.environ.get("SEFARIA_PROD_JUMP")
    if not jump or "@" not in jump or not args.key_file:
        raise SystemExit("set SEFARIA_PROD_JUMP=<user>@<jump host> and pass -f <key file>")
    if not os.path.isfile(args.key_file):
        raise SystemExit(f"no key file at {args.key_file}")
    if os.stat(args.key_file).st_mode & 0o077:
        raise SystemExit(f"the key file is readable by others; keep it private. Run: chmod 600 {args.key_file}")
    user, host = jump.split("@", 1)
    ssh = paramiko.SSHClient()
    ssh.load_system_host_keys()  # read-only: ~/.ssh/known_hosts is never written
    ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
    try:
        ssh.connect(
            host,
            port=JUMP_PORT,
            username=user,
            key_filename=args.key_file,
            look_for_keys=False,
            allow_agent=False,
            timeout=20,
        )
    except paramiko.SSHException as e:
        hint = ""
        if "not found in known_hosts" in str(e):
            hint = f" Accept the jump host's key once: ssh -i {args.key_file} -p {JUMP_PORT} {jump} exit"
        raise SystemExit(f"SSH to {host}:{JUMP_PORT}: {e}.{hint}")
    connections.ssh_clients.append(ssh)
    transport = ssh.get_transport()
    transport.set_keepalive(30)
    uri = connections.forward(
        lambda: transport.open_channel("direct-tcpip", (JUMP_MONGO_HOST, 27017), ("127.0.0.1", 0)),
        "SSH tunnel to prod Mongo",
    )
    client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=20000)
    return client, client[PROD_DB]


# --- run record ---


def save_run(run_dir, run):
    with open(os.path.join(run_dir, "run.json"), "w") as f:
        f.write(json_util.dumps(run, indent=1, ensure_ascii=False))


def load_run(run_dir):
    with open(os.path.join(run_dir, "run.json")) as f:
        return json_util.loads(f.read())


def prune_old_runs():
    """Delete records of finished runs (done or undone) older than KEEP_RUNS_DAYS.
    Unfinished ones are kept: --undo and --resume need them."""
    if not os.path.isdir(RUNS_DIR):
        return
    cutoff = time.time() - KEEP_RUNS_DAYS * 86400
    for name in os.listdir(RUNS_DIR):
        run_dir = os.path.join(RUNS_DIR, name)
        try:
            if os.path.getmtime(run_dir) < cutoff and load_run(run_dir).get("status") in ("done", "undone"):
                shutil.rmtree(run_dir)
        except (OSError, ValueError):
            continue


# --- steps ---


def check_pod(target, run_dir, run, expect_present, pod):
    """Does this pod's own gunicorn serve the books (or, after an undo, not)?"""
    args = {"titles": run["books"], "expect_present": expect_present, "host": target["host"]}
    result = run_script(Cluster(target["context"]), pod, "pod_check", args, "POD_CHECK")
    if result["wrong"]:
        raise SystemExit(f"{pod}: {result['wrong'][:5]}. Stopped before restarting more pods; --resume {run_dir}")
    print(f"  {pod}: " + ("serves" if expect_present else "no longer serves") + f" all {len(run['books'])} books")


def refresh(target, run_dir, run, expect_present, done_status):
    cluster = Cluster(target["context"])
    # Recorded once, so --resume only restarts the pods this refresh hasn't restarted yet.
    if not run.get("refresh_started"):
        run["refresh_started"] = datetime.datetime.now(datetime.UTC).isoformat()
        save_run(run_dir, run)
    started = datetime.datetime.fromisoformat(run["refresh_started"])

    def drop_keys_and_restart(pods):
        # Always together: only a starting process rebuilds the dropped keys.
        print("Dropping the shared-cache keys new processes read ...")
        prepare_args = {"keys": book_copy.SHARED_CACHE_KEYS}
        run_script(cluster, cluster.ready_pod(target["web_pods"]), "prepare", prepare_args, "PREPARE_RESULT")
        restart_one_by_one(
            cluster, target["web_pods"], pods, lambda pod: check_pod(target, run_dir, run, expect_present, pod)
        )

    def finish():
        finish_args = {"titles": run["books"], "expect_present": expect_present}
        result = run_script(cluster, cluster.ready_pod(target["web_pods"]), "finish", finish_args, "FINISH_RESULT")
        print("Finished:", result)
        return result

    todo = pods_older_than(cluster, target["web_pods"], started)
    if todo:
        print(f"Restarting {target['web_pods']}* one at a time, {POD_WARMUP_SECONDS // 60} minutes apart ...")
        drop_keys_and_restart(todo)
    else:
        print("Every web pod was already restarted.")
    print("Checking every web pod ...")
    for pod in sorted(cluster.pods(target["web_pods"])):
        check_pod(target, run_dir, run, expect_present, pod)
    result = finish()
    if result["toc_wrong"]:
        # A text saved on a not-yet-restarted process publishes that process's old TOC to everyone.
        print("The shared TOC is stale; one more pod restart to rebuild it ...")
        drop_keys_and_restart([cluster.ready_pod(target["web_pods"])])
        result = finish()
    if result.get("varnish_ban_failed"):
        print(
            f"WARNING: Varnish ban failed for {result['varnish_ban_failed']}; their cached pages expire on their own TTL."
        )
    if result["toc_wrong"]:
        state = "missing from" if expect_present else "still in"
        raise SystemExit(f"{state} the rebuilt TOC: {result['toc_wrong']}. Run again: --resume {run_dir}")
    run["status"] = done_status
    run.pop("refresh_started", None)  # an undo after this copy refreshes afresh
    save_run(run_dir, run)


def copy(args, connections):
    target = target_for(args.to_cauldron)
    print(f"Validating on {args.cauldron}, in a scratch pod (the ORM loads a whole library) ...")
    dev = Cluster(DEV_CONTEXT)
    scratch = f"{args.cauldron}-book-copy-{datetime.datetime.now().strftime('%H%M%S')}"
    source_args = {"titles": args.titles, "category": args.category.split("/") if args.category else None}
    with scratch_pod(dev, f"{args.cauldron}-web-", scratch) as pod:
        output = run_detached(dev, pod, "source", source_args)
    report = book_copy.parse_source_output(output)
    print(f"Validated {len(report['books'])} books (peak memory {report.get('peak_memory_mb')} MB).")
    _, src = cauldron_db(connections, report["mongo"])
    client, dst = target_db(target, args, connections)
    plan = book_copy.build_plan(report, src, dst, dest=target["name"])
    print(plan.summary())

    if plan.errors:
        raise SystemExit("Fix the errors above first; nothing was inserted.")
    if not args.execute:
        print("Dry run: nothing was inserted. Rerun with --execute.")
        return
    if not plan.books:
        raise SystemExit("Nothing to copy.")
    if not client.admin.command("hello").get("isWritablePrimary"):
        raise SystemExit(f"{target['name']} Mongo is not a writable primary here; nothing was inserted.")
    if input(f"Insert {len(plan.books)} books into {target['name']}? type '{target['name']}': ") != target["name"]:
        raise SystemExit("aborted")

    # The record of an executed run is what --undo and --resume work from.
    run_dir = os.path.join(RUNS_DIR, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    os.makedirs(run_dir)
    run = {
        "status": "copying",
        "cauldron": args.cauldron,
        "target": target["name"],
        "books": plan.books,
        "dropped": plan.dropped,
        "skipped_links": plan.skipped_links[:50],
        "inserted": {},
    }
    save_run(run_dir, run)
    print(f"Run record: {run_dir}")

    def record(coll, ids):
        run["inserted"][coll] = ids
        save_run(run_dir, run)

    try:
        book_copy.execute(plan, dst, record)
    except Exception as e:
        raise SystemExit(f"Insert failed: {e}\nRemove what was inserted: --undo {run_dir}")
    run["status"] = "copied, refreshing"
    save_run(run_dir, run)
    print("Inserted:", {c: len(ids) for c, ids in run["inserted"].items()})
    refresh(target, run_dir, run, expect_present=True, done_status="done")
    print(f"Done. If the books look wrong on the site: --undo {run_dir} (kept {KEEP_RUNS_DAYS} days)")


def undo(args, connections):
    run = load_run(args.undo)
    if run["status"] == "undone":
        raise SystemExit("this run was already undone")
    target = target_for(run.get("target"))
    _, dst = target_db(target, args, connections)
    print("Checking what else came to depend on this run's documents ...")
    plan = book_copy.plan_undo(dst, run["inserted"])
    if plan.blockers:
        raise SystemExit(
            "Nothing was deleted; undoing would break books outside this run (remove those first):\n  "
            + "\n  ".join(plan.blockers)
        )
    for warning in plan.warnings:
        print(f"  WARNING {warning}")
    if plan.kept_names:
        print(f"  keeping, used outside this run: {', '.join(plan.kept_names)}")
    n = sum(len(ids) for ids in run["inserted"].values()) - sum(len(ids) for ids in plan.keep.values())
    if input(f"Delete the {n} documents this run inserted into {target['name']}? type 'undo': ") != "undo":
        raise SystemExit("aborted")
    run["status"] = "undoing"
    save_run(args.undo, run)
    print("Deleted:", book_copy.undo(dst, run["inserted"], plan.keep))
    run["status"] = "undone, refreshing"
    # A copy whose refresh stopped part way left its own start time; pods it restarted hold the books
    # too, so the undo's refresh must restart every pod, not resume the copy's.
    run.pop("refresh_started", None)
    save_run(args.undo, run)
    refresh(target, args.undo, run, expect_present=False, done_status="undone")
    print(
        "Search: segments the copy queued may already be in the search index; they drop out at the next full"
        " search rebuild (undo removes only the Mongo documents and any queue items still waiting)."
    )


def resume(run_dir):
    """Finish a run that stopped part way: whatever its status says is left (today: the refresh)."""
    run = load_run(run_dir)
    status, target = run["status"], target_for(run.get("target"))
    if status == "copied, refreshing":
        refresh(target, run_dir, run, expect_present=True, done_status="done")
    elif status == "undone, refreshing":
        refresh(target, run_dir, run, expect_present=False, done_status="undone")
    elif status in ("copying", "undoing"):
        # Part of the inserts/deletes may not have happened; undo is exact either way (deletes by id).
        raise SystemExit(f"stopped while {status}; run --undo {run_dir}")
    else:
        raise SystemExit(f"nothing to resume: the run is {status}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--titles", nargs="*", default=[])
    p.add_argument("--category", help="slash-separated path: every index under it on the cauldron")
    p.add_argument("--cauldron", help="cauldron name (its web pods are <name>-web-*)")
    p.add_argument("-f", "--key-file", help="private key for prod's SSH jump host")
    p.add_argument("--to-cauldron", metavar="NAME", help="rehearse: copy into this cauldron instead of prod")
    p.add_argument("--execute", action="store_true", help="insert and refresh (default: dry run)")
    p.add_argument("--undo", metavar="RUN_DIR", help="remove the books that run copied (deletes what it inserted)")
    p.add_argument("--resume", metavar="RUN_DIR", help="finish a run that stopped part way")
    args = p.parse_args()

    prune_old_runs()

    if args.resume:
        resume(args.resume)

    elif args.undo:
        with Connections() as connections:
            undo(args, connections)

    else:  # the normal case: copy books
        if not (args.cauldron and (args.titles or args.category)):
            p.error("give --cauldron and --titles or --category")
        if args.to_cauldron == args.cauldron:
            p.error("--to-cauldron must be a different cauldron")
        with Connections() as connections:
            copy(args, connections)


if __name__ == "__main__":
    main()
