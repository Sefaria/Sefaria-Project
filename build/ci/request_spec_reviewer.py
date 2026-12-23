#!/usr/bin/env python3
"""Ask the one right person to review a PR that changes a behavior spec.

Replaces the CODEOWNERS rule that asked every spec editor every time
(https://app.shortcut.com/sefaria/story/49747). Only files under
e2e-tests/feature-specs/features/ that differ from the base branch count.

1. Someone who is not a spec editor changed a spec: ask whoever first committed that spec.
2. A spec editor changed a spec: ask the engineer working on the project. If the PR's author is not
   a spec editor, they are that engineer and there is nobody to ask. Otherwise it's the author of
   the open PR whose branch this PR targets (an amendment aimed at the engineer's branch).

When nobody can be determined, nobody is asked and the log says why. Nobody is asked twice: anyone
who already reviewed the PR, or whose review was ever requested on it, is skipped, so a request
that someone removed by hand stays removed.

"First committed" looks inside squash merges. An engineer's PR is squashed into a commit authored
by the engineer, even when product wrote the spec in it, so the PR's own commits decide.

Usage (needs git, and `gh` with GH_TOKEN; run it in a full, not shallow, clone):
    SPEC_EDITORS=login1,login2 build/ci/request_spec_reviewer.py --pr 4341 --dry-run
"""

import argparse
import json
import os
import subprocess

FEATURES = "e2e-tests/feature-specs/features/"
MAX_NESTED_SQUASHES = 5


def git(*args: str) -> str:
    # quotePath=false keeps non-ASCII file names readable and identical across commands.
    cmd = ["git", "-c", "core.quotePath=false", *args]
    return subprocess.run(cmd, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def gh_api(*args: str):
    out = subprocess.run(["gh", "api", *args], check=True, stdout=subprocess.PIPE, text=True).stdout
    return json.loads(out)


def gh_list(path: str) -> list:
    return [item for page in gh_api("--paginate", "--slurp", f"{path}?per_page=100") for item in page]


def fetch(ref: str) -> str:
    git("fetch", "--quiet", "--no-tags", "origin", ref)
    return git("rev-parse", "FETCH_HEAD")


def log(message: str) -> None:
    print(message, flush=True)


def login_of(user: dict | None) -> str | None:
    return (user or {}).get("login")


def changes(sha: str, path: str) -> bool:
    """Whether this commit itself changed `path`. A merge counts only for what it adds beyond its parents."""
    # Look at the --cc patch, not --name-only: that also lists files a clean merge combined from both sides.
    return bool(git("diff-tree", "--no-commit-id", "-p", "-r", "--cc", sha, "--", path))


def adding_commit(ref: str, path: str) -> tuple[str, str] | None:
    """The oldest commit in ref's history that added `path`, and the path it added, following renames."""
    found = None
    sha = ""
    # Not `git log --follow`: it also follows copies, so a spec started from another spec would be
    # traced to that other spec's author.
    log_args = ("--date-order", "--diff-filter=AR", "-M", "--name-status", "--format=commit %H")
    for line in git("log", *log_args, ref, "--", FEATURES).splitlines():
        if line.startswith("commit "):
            sha = line.split()[1]
            continue
        status, *paths = line.split("\t")
        if found and status.startswith("R") and paths[0] == path:
            break  # an older, different spec had this path and was renamed away from it
        if not paths or paths[-1] != path:
            continue
        if status.startswith("R"):
            path = paths[0]
        else:
            found = sha, path
    return found


class SpecReviewers:
    def __init__(self, repo: str, number: int, editors: list[str]):
        self.repo = f"repos/{repo}"
        self.number = number
        self.editors = {e.strip().lower() for e in editors if e.strip()}
        self.pr = gh_api(f"{self.repo}/pulls/{number}")
        self.author = login_of(self.pr["user"])

    def is_editor(self, login: str | None) -> bool:
        return bool(login) and login.lower() in self.editors

    def squashed_pr(self, sha: str) -> int | None:
        """The PR that was squash-merged as this commit, if any."""
        for pr in gh_api(f"{self.repo}/commits/{sha}/pulls"):
            if pr["merged_at"] and pr["merge_commit_sha"] == sha:
                return pr["number"]
        return None

    def first_committer(self, ref: str, path: str) -> str | None:
        sha = None
        for _ in range(MAX_NESTED_SQUASHES):
            found = adding_commit(ref, path)
            if not found:
                break
            sha, path = found
            squashed = self.squashed_pr(sha)
            if not squashed:
                break
            ref = fetch(f"refs/pull/{squashed}/head")
        return login_of(gh_api(f"{self.repo}/commits/{sha}")["author"]) if sha else None

    def engineer(self) -> str | None:
        """Author of the open PR whose branch this PR targets."""
        base = self.pr["base"]
        if base["ref"] == base["repo"]["default_branch"]:
            return None
        head = f"{base['repo']['owner']['login']}:{base['ref']}"
        prs = gh_api("-X", "GET", f"{self.repo}/pulls", "-f", "state=open", "-f", f"head={head}")
        return login_of(prs[0]["user"]) if prs else None

    def choose(self) -> dict[str, str]:
        """{login: why} for everyone who should review, before skipping people already asked."""
        base = fetch(self.pr["base"]["sha"])
        head = fetch(f"refs/pull/{self.number}/head")
        changed = set(git("diff", "--no-renames", "--name-only", f"{base}...{head}", "--", FEATURES).splitlines())
        default = fetch(f"refs/heads/{self.pr['base']['repo']['default_branch']}")
        not_on_default = set(git("rev-list", head, f"^{default}").splitlines())
        by_editor, by_others, inherited = set(), set(), set()
        for commit in gh_list(f"{self.repo}/pulls/{self.number}/commits"):
            files = {path for path in changed if changes(commit["sha"], path)}
            if commit["sha"] not in not_on_default:
                # A PR into a feature branch that is behind master lists the master commits it merged.
                inherited |= files
            elif self.is_editor(login_of(commit["author"])):
                by_editor |= files
            else:
                by_others |= files

        if not changed:
            log("No spec differs from the base branch. Nobody to ask.")
        elif inherited and not by_editor | by_others:
            log("The spec changes here came from the default branch, not from this PR. Nobody to ask.")
        for path in sorted(changed - by_editor - by_others - inherited):
            # GitHub lists at most 250 of a PR's commits, and a merge that keeps one side's version whole
            # (dropping the other side's change) shows no change of its own.
            log(f"::warning::Can't tell which of this PR's commits changed {path}: it has over 250 commits, or a")
            log("merge dropped the other side's change. Not asking anyone about it.")
        chosen: dict[str, str] = {}
        for path in sorted(by_others):
            who = self.first_committer(head, path)
            if who:
                chosen.setdefault(who, f"first committed {path}, which someone who isn't a spec editor changed")
            else:
                log(f"Can't tell which GitHub user first committed {path}. Not asking anyone about it.")
        if by_editor:
            base_ref = self.pr["base"]["ref"]
            if not self.is_editor(self.author):
                log(f"A spec editor's change in @{self.author}'s PR: the PR's author is the engineer. Nobody to ask.")
            elif who := self.engineer():
                chosen.setdefault(who, f"author of the open PR for {base_ref}, which this PR amends")
            else:
                log(f"A spec editor's change, but {base_ref} is not the branch of an open PR, so the engineer is")
                log("unknown. Not asking anyone.")
        return chosen

    def already_involved(self) -> set[str]:
        """Everyone who reviewed this PR or was ever asked to, even if the request was removed."""
        events = gh_list(f"{self.repo}/issues/{self.number}/timeline")
        users = [login_of(e.get("requested_reviewer")) for e in events if e["event"] == "review_requested"]
        users += [login_of(e.get("user")) for e in events if e["event"] == "reviewed"]
        return {u.lower() for u in users if u}

    def request(self, login: str) -> None:
        path = f"{self.repo}/pulls/{self.number}/requested_reviewers"
        try:
            gh_api("-X", "POST", path, "-f", f"reviewers[]={login}")
        except subprocess.CalledProcessError:
            # For example, they no longer have access to the repo. gh printed the reason above.
            log(f"::warning::GitHub refused the review request for @{login}.")

    def run(self, dry_run: bool) -> None:
        if not self.editors:
            log("::warning::The SPEC_EDITORS repo variable is empty, so nobody can be chosen. Not asking anyone.")
            return
        chosen = self.choose()
        involved = self.already_involved() if chosen else set()
        for login, why in chosen.items():
            log(f"Right reviewer: @{login} ({why}).")
            if login.lower() == (self.author or "").lower():
                log("  They wrote this PR, so GitHub can't ask them.")
            elif login.lower() in involved:
                log("  Already asked, or already reviewed. Not asking again.")
            elif dry_run:
                log("  Dry run: would request their review.")
            else:
                log("  Requesting their review.")
                self.request(login)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "Sefaria/Sefaria-Project"))
    parser.add_argument("--dry-run", action="store_true", help="read only: print who would be asked")
    args = parser.parse_args()
    SpecReviewers(args.repo, args.pr, os.environ.get("SPEC_EDITORS", "").split(",")).run(args.dry_run)


if __name__ == "__main__":
    main()
