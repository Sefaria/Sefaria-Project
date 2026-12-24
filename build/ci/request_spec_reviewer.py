#!/usr/bin/env python3
"""Ask the engineer to review when a spec editor amends a behavior spec on the engineer's branch.

Replaces the CODEOWNERS rule that asked every spec editor every time
(https://app.shortcut.com/sefaria/story/49747). The Request Spec Reviewer workflow runs this only
for PRs that change a file under e2e-tests/feature-specs/features/; the script doesn't check that.

The engineer is the author of the open PR whose branch this PR targets. If this PR's author isn't a
spec editor, or no open PR has that branch, nobody is asked and the log says why. Changes by people
who aren't spec editors are the Feature Spec Lock's job, not this script's.

Nobody is asked twice: anyone who already reviewed the PR, or whose review was ever requested on it,
is skipped, so a request that someone removed by hand stays removed.

Usage (needs `gh` with GH_TOKEN):
    SPEC_EDITORS=login1,login2 build/ci/request_spec_reviewer.py --pr 4341 --dry-run
"""

import argparse
import json
import os
import subprocess


def gh_api(*args: str):
    out = subprocess.run(["gh", "api", *args], check=True, stdout=subprocess.PIPE, text=True).stdout
    return json.loads(out)


def log(message: str) -> None:
    print(message, flush=True)


def login_of(user: dict | None) -> str:
    """Lowercased, because GitHub logins are case-insensitive. Empty for a deleted account or a team."""
    return ((user or {}).get("login") or "").lower()


def find_engineer(repo: str, pr: dict) -> str:
    """Author of the open PR whose branch this PR targets."""
    base = pr["base"]
    # Without this, a promotion PR (head: master) would count as the project's PR.
    if base["ref"] == base["repo"]["default_branch"]:
        return ""
    head = f"{base['repo']['owner']['login']}:{base['ref']}"
    prs = gh_api("-X", "GET", f"repos/{repo}/pulls", "-f", "state=open", "-f", f"head={head}")
    return login_of(prs[0]["user"]) if prs else ""


def already_involved(repo: str, number: int) -> set[str]:
    """Everyone who reviewed this PR or was ever asked to, even if the request was removed."""
    pages = gh_api("--paginate", "--slurp", f"repos/{repo}/issues/{number}/timeline?per_page=100")
    events = [event for page in pages for event in page]
    asked = {login_of(e.get("requested_reviewer")) for e in events if e["event"] == "review_requested"}
    return asked | {login_of(e.get("user")) for e in events if e["event"] == "reviewed"}


def run(repo: str, number: int, spec_editors: str, dry_run: bool) -> None:
    editors = {login.strip().lower() for login in spec_editors.split(",") if login.strip()}
    if not editors:
        log("::warning::The SPEC_EDITORS repo variable is empty, so spec editors can't be recognized. Asking nobody.")
        return
    pr = gh_api(f"repos/{repo}/pulls/{number}")
    author = login_of(pr["user"])
    base_ref = pr["base"]["ref"]
    if author not in editors:
        log(f"This PR's author, @{author}, isn't a spec editor. Nobody to ask.")
        return
    engineer = find_engineer(repo, pr)
    if not engineer:
        log(f"{base_ref} isn't the branch of an engineer's open PR, so the engineer is unknown. Asking nobody.")
        return
    log(f"The engineer is @{engineer}, author of the open PR for {base_ref}, which this PR amends.")
    if engineer == author:
        log("They also wrote this PR, so GitHub can't ask them.")
    elif engineer in already_involved(repo, number):
        log("Already asked, or already reviewed. Not asking again.")
    elif dry_run:
        log("Dry run: would request their review.")
    else:
        log("Requesting their review.")
        try:
            gh_api("-X", "POST", f"repos/{repo}/pulls/{number}/requested_reviewers", "-f", f"reviewers[]={engineer}")
        except subprocess.CalledProcessError:
            # For example, they no longer have access to the repo. gh printed the reason above.
            log(f"::warning::GitHub refused the review request for @{engineer}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "Sefaria/Sefaria-Project"))
    parser.add_argument("--dry-run", action="store_true", help="read only: print who would be asked")
    args = parser.parse_args()
    run(args.repo, args.pr, os.environ.get("SPEC_EDITORS", ""), args.dry_run)


if __name__ == "__main__":
    main()
