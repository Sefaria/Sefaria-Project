"""
Runs in a destination web pod before the restarts, no library: drops the shared-cache keys a starting process
reads. Running processes keep what they have; a process that starts afterwards finds these keys empty and
builds them from Mongo, new books included. Argument: JSON {"keys": [...]}.
"""
# ruff: noqa: E402 -- django.setup() must run before the cache import

import json
import sys

import django

django.setup()
from sefaria.system import cache as scache

for key in json.loads(sys.argv[1])["keys"]:
    scache.delete_shared_cache_elem(key)
print("PREPARE_RESULT " + json.dumps({"deleted_keys": True}))
