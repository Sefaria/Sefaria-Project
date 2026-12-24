"""
Runs in a web pod, no Django: asks this pod's own gunicorn (127.0.0.1, so no Varnish or load balancer) for
each book, a few times since each request may reach a different worker. After a copy every book must come
back as an index; after an undo, as "No book named". Argument: JSON {"titles", "expect_present", "host"}.
"""

import json
import sys
import urllib.parse
import urllib.request

args = json.loads(sys.argv[1])
wrong = []
for title in args["titles"]:
    url = "http://127.0.0.1:80/api/v2/raw/index/" + urllib.parse.quote(title.replace(" ", "_"))
    for _ in range(args.get("tries", 4)):
        request = urllib.request.Request(url, headers={"Host": args["host"], "X-Forwarded-Proto": "https"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                body = json.loads(response.read() or b"{}")
            present = body.get("title") == title
        except Exception as e:
            wrong.append(f"{title}: {type(e).__name__}: {e}")
            break
        if present != args["expect_present"]:
            wrong.append(f"{title}: " + ("not served" if args["expect_present"] else "still served"))
            break
print("POD_CHECK " + json.dumps({"wrong": wrong}))
