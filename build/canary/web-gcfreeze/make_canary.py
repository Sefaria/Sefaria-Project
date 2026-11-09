#!/usr/bin/env python3
"""
Build a one-replica "gc-freeze" canary of the live production web Rollout.

The canary is the live production-web pod spec, unchanged except for:
  * gunicorn config: gc.disable() in the master, gc.freeze() in pre_fork,
    gc.enable() in post_fork (keeps preloaded library pages shared across workers)
  * MAX_REQUESTS / MAX_REQUESTS_JITTER (gunicorn recycles workers before they bloat)
  * no `python manage.py migrate` on start (same image as prod; nothing to migrate)

It keeps the labels `app: web-production` and `releaseRevision: <current>`, so the
`web-production-<rev>` Service that Varnish uses sends it ~1/(N+1) of real traffic.

Usage (prod kube context, namespace default):
    ./make_canary.py > canary.yaml                       # reads live objects via kubectl
    ./make_canary.py --rollout r.yaml --configmap c.yaml # offline, from saved YAML
"""

import argparse
import datetime as dt
import re
import subprocess
import sys

import yaml

NAME_SUFFIX = "gcfreeze"
CANARY_LABEL = {"canary": "gc-freeze"}
MAX_REQUESTS = "50000"  # ~2.5h per worker at ~450k req/worker/day (Datadog, Nov 2026)
MAX_REQUESTS_JITTER = "5000"
TTL_HOURS = 24

GC_HEADER = '''
# --- gc-freeze canary -------------------------------------------------------
# Keep the cyclic GC from touching (and so copy-on-write duplicating) the
# preloaded library in every worker. https://docs.python.org/3/library/gc.html#gc.freeze
import gc
gc.disable()  # master: no collections while preloading, so no holes in the heap


def pre_fork(server, worker):
    gc.freeze()  # everything the master holds goes to the permanent generation
# ---------------------------------------------------------------------------
'''

POST_FORK_INJECT = (
    "    gc.enable()\n"
    '    server.log.warning("gc-freeze canary: worker %s frozen=%s", worker.pid, gc.get_freeze_count())\n'
)


def kubectl_yaml(*args):
    out = subprocess.run(["kubectl", *args, "-o", "yaml"], check=True, capture_output=True, text=True).stdout
    return yaml.safe_load(out)


def patch_gunicorn_conf(conf: str) -> str:
    if "def pre_fork" in conf:
        sys.exit("live gunicorn.conf.py already defines pre_fork; patch by hand")
    if "preload_app = True" not in conf:
        sys.exit("live gunicorn.conf.py has no `preload_app = True`; gc.freeze would be pointless")
    conf = conf.replace("preload_app = True", "preload_app = True\n" + GC_HEADER, 1)
    conf, n = re.subn(r"(def post_fork\(server, worker\):\n)", r"\1" + POST_FORK_INJECT.replace("\\", "\\\\"), conf, count=1)
    if n != 1:
        sys.exit("could not find `def post_fork(server, worker):` in live gunicorn.conf.py")
    return conf


def build(rollout: dict, configmap: dict):
    env = rollout["metadata"]["labels"]["deployEnv"]
    base = rollout["metadata"]["name"]  # production-web
    name = f"{base}-{NAME_SUFFIX}"
    ns = rollout["metadata"].get("namespace", "default")
    cm_name = f"{configmap['metadata']['name']}-{NAME_SUFFIX}"
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    annotations = {
        "sefaria.org/purpose": "gc.freeze + MAX_REQUESTS memory experiment (compare vs production-web)",
        "sefaria.org/created-at": now.isoformat(),
        "sefaria.org/delete-after": (now + dt.timedelta(hours=TTL_HOURS)).isoformat(),
        "sefaria.org/cleanup": f"kubectl delete deployment/{name} configmap/{cm_name} -n {ns}",
    }

    cm = {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": cm_name, "namespace": ns, "labels": {"deployEnv": env, **CANARY_LABEL}, "annotations": annotations},
        "data": {"gunicorn.conf.py": patch_gunicorn_conf(configmap["data"]["gunicorn.conf.py"])},
    }

    template = rollout["spec"]["template"]
    labels = template["metadata"]["labels"]
    labels.pop("rollouts-pod-template-hash", None)
    labels.update(CANARY_LABEL)
    if "releaseRevision" not in labels:
        sys.exit("pod template has no releaseRevision label; it would get no traffic")
    template["metadata"].setdefault("annotations", {}).update(annotations)

    spec = template["spec"]
    (c,) = [c for c in spec["containers"] if c["name"] == "web"]
    c["args"] = [re.sub(r"^python manage\.py migrate && ", "", a) for a in c["args"]]
    c["env"] = [e for e in c["env"] if e["name"] not in ("randomstringtoforceredeployments", "MAX_REQUESTS", "MAX_REQUESTS_JITTER")]
    c["env"] += [
        {"name": "MAX_REQUESTS", "value": MAX_REQUESTS},
        {"name": "MAX_REQUESTS_JITTER", "value": MAX_REQUESTS_JITTER},
        {"name": "GC_FREEZE_CANARY", "value": "true"},
    ]
    vols = [v for v in spec["volumes"] if v["name"] == "gunicorn-config"]
    if len(vols) != 1:
        sys.exit("expected exactly one gunicorn-config volume")
    vols[0]["configMap"]["name"] = cm_name

    deploy = {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {
            "name": name,
            "namespace": ns,
            "labels": {"app": labels["app"], "deployEnv": env, **CANARY_LABEL},
            "annotations": annotations,
        },
        "spec": {
            "replicas": 1,
            "revisionHistoryLimit": 1,
            "strategy": {"type": "Recreate"},
            "selector": {"matchLabels": {"app": labels["app"], **CANARY_LABEL}},
            "template": template,
        },
    }
    return [cm, deploy]


class LiteralDumper(yaml.SafeDumper):
    pass


LiteralDumper.add_representer(
    str,
    lambda d, s: d.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None),
)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rollout", help="saved Rollout YAML (default: kubectl get rollout production-web)")
    p.add_argument("--configmap", help="saved gunicorn ConfigMap YAML (default: kubectl get)")
    p.add_argument("--env", default="production")
    p.add_argument("--namespace", default="default")
    a = p.parse_args()

    load = lambda f: yaml.safe_load(open(f))
    rollout = load(a.rollout) if a.rollout else kubectl_yaml("get", "rollout", f"{a.env}-web", "-n", a.namespace)
    configmap = load(a.configmap) if a.configmap else kubectl_yaml("get", "configmap", f"gunicorn-config-{a.env}", "-n", a.namespace)
    if rollout["kind"] != "Rollout" or configmap["kind"] != "ConfigMap":
        sys.exit("inputs must be the web Rollout and the gunicorn ConfigMap")
    rollout["metadata"].setdefault("namespace", a.namespace)
    configmap["metadata"].setdefault("namespace", a.namespace)
    yaml.dump_all(build(rollout, configmap), sys.stdout, Dumper=LiteralDumper, sort_keys=False, width=1000)


if __name__ == "__main__":
    main()
