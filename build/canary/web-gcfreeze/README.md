# gc-freeze canary for production web

One extra `production-web` pod, identical to the live ones except:

| Change | Why |
|---|---|
| `gc.disable()` in the gunicorn master, `gc.freeze()` in `pre_fork`, `gc.enable()` in `post_fork` | GC sweeps stop copy-on-write duplicating the preloaded library into each worker |
| `MAX_REQUESTS=50000`, `MAX_REQUESTS_JITTER=5000` | each worker is replaced about every 2.5h (prod does ~450k req/worker/day), so it never grows to the 18Gi limit |
| no `python manage.py migrate` on start | same image as prod, nothing to migrate |

It keeps `app: web-production` and the current `releaseRevision` label, so the `web-production-<rev>` Service that Varnish
uses sends it about 1/(N+1) of real traffic. The extra `canary: gc-freeze` label lets you select it. Resources are the
same as prod (14Gi request / 18Gi limit), so we see where it levels off rather than where it gets OOM-killed.

## Run it

Needs the production context (`gcloud auth login`, then
`gcloud container clusters get-credentials cluster-1 --zone us-east1-b --project production-deployment`).

```bash
cd build/canary/web-gcfreeze
./make_canary.py > canary.yaml          # reads the live Rollout + gunicorn ConfigMap
diff <(kubectl get rollout production-web -o yaml | yq -P .spec.template) <(yq -P 'select(.kind=="Deployment").spec.template' canary.yaml)
kubectl apply --dry-run=server -f canary.yaml
kubectl apply -f canary.yaml
kubectl get pods -l canary=gc-freeze -o wide -w
```

If the pod sits in `Pending`, it is the required anti-affinity (one web pod per node). Wait for the autoscaler to add
a node, or delete and retry later.

## Check that it works

```bash
kubectl logs -l canary=gc-freeze | grep "gc-freeze canary"      # one line per worker, frozen=<large number>
kubectl logs -l canary=gc-freeze | grep -c "Autorestarting"     # recycling (after ~2.5h)
# per-worker private vs shared memory (Pss/Private_* vs Shared_*):
kubectl exec deploy/production-web-gcfreeze -- sh -c 'for p in $(pgrep -f "gunicorn sefaria"); do echo $p; grep -E "^(Rss|Pss|Shared_Clean|Shared_Dirty|Private_Clean|Private_Dirty)" /proc/$p/smaps_rollup; done'
```

Compare in Datadog (run the same `smaps_rollup` command against a regular web pod of similar age):

- Memory: `max:kubernetes.memory.working_set{kube_namespace:default,pod_name:production-web-*} by {pod_name}`
- Errors: `sum:trace.django.request.errors{env:production,service:web} by {pod_name}.as_count()`
- Latency: `p95:trace.django.request{env:production,service:web} by {pod_name}`

Regular pods start at ~4 GB and gain ~4–5 GB/day. The canary should start lower and level off.

## Clean up (by the `sefaria.org/delete-after` annotation, 24h after generating)

```bash
kubectl delete deployment/production-web-gcfreeze configmap/gunicorn-config-production-gcfreeze -n default
```

**Delete it before the next production deploy, or right after.** A deploy bumps the revision. The canary then stops
getting traffic (it keeps the old `releaseRevision`) and keeps running the old image. Flux does not manage it, so it
will not be cleaned up for you.
