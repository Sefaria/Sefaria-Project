#!/usr/bin/env python3
"""
Fails when the mobile app's offline library is older than MAX_AGE_DAYS.

The weekly export runs in the background on the mobile content server, so neither its CronJob nor
the server's health check notices when it fails. This looks at the published files instead.
"""

import os
import sys
import time
import urllib.request
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

BASE_URL = "https://readonly.sefaria.org/static/ios-export/7"
# The export writes last_updated.json after the books, then rebuilds the bundles.
FILES = ("last_updated.json", "bundles/COMPLETE%20LIBRARY/1.zip")


def published_at(path):
    # The query string skips Cloudflare's cached copy.
    request = urllib.request.Request(
        f"{BASE_URL}/{path}?check={int(time.time())}",
        method="HEAD",
        headers={"User-Agent": "offline-library-check"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return parsedate_to_datetime(response.headers["Last-Modified"])


def find_problems(max_age_days):
    problems = []
    for path in FILES:
        try:
            published = published_at(path)
        except Exception as e:
            problems.append(f"{path} could not be checked: {e}")
            continue
        age_days = (datetime.now(UTC) - published).total_seconds() / 86400
        print(f"{path}: published {published:%Y-%m-%d %H:%M} UTC, {age_days:.1f} days ago")
        if age_days > max_age_days:
            problems.append(f"{path} is {age_days:.1f} days old (limit {max_age_days:g})")
    return problems


if __name__ == "__main__":
    problems = find_problems(float(os.environ.get("MAX_AGE_DAYS") or 8))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"problems={'; '.join(problems)}\n".replace("\r", " "))
    for problem in problems:
        print(f"PROBLEM: {problem}")
    sys.exit(1 if problems else 0)
