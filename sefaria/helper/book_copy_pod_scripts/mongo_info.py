"""Runs in any web pod, no library: the Mongo this deployment uses (to reach a cauldron's Mongo by port-forward)."""
# ruff: noqa: E402 -- django.setup() must run before the settings import

import json

import django

django.setup()
from sefaria import settings

print("MONGO_INFO " + json.dumps({"host": settings.MONGO_HOST, "port": settings.MONGO_PORT, "db": settings.SEFARIA_DB}))
