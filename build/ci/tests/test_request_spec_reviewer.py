"""Tests for build/ci/request_spec_reviewer.py (who is asked to review a spec change).

Each test builds a throwaway git repo that is its own `origin`, makes commits, and runs the real
script with `FakeGitHub` standing in for the GitHub API.

Run: python -m pytest --noconftest build/ci/tests/test_request_spec_reviewer.py
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "build" / "ci"))

import request_spec_reviewer as rsr  # noqa: E402

SPEC = rsr.FEATURES + "library/reading-a-text.feature"
RENAMED = rsr.FEATURES + "reader/reading.feature"
STEPS = "e2e-tests/feature-specs/steps/x.steps.ts"
BODY = "".join(f"  Scenario: number {i}\n    Given something\n" for i in range(20))

EDITOR = "product-editor"
OTHER_EDITOR = "other-editor"
ENGINEER = "some-engineer"
SECOND_ENGINEER = "second-engineer"


class FakeGitHub:
    """The repo plus the few API endpoints the script uses. Commit authors' names are their logins."""

    def __init__(self, root: Path):
        self.root = root
        self.prs = {}
        self.timeline = []
        self.requested = []
        self.refuse_requests = False
        self.clock = 0
        self.git("init", "-q", "-b", "master")
        self.git("config", "commit.gpgsign", "false")
        self.git("remote", "add", "origin", str(root))

    def git(self, *args, login=ENGINEER) -> str:
        self.clock += 1
        date = f"2026-01-01T00:{self.clock // 60:02}:{self.clock % 60:02}Z"
        who = ["-c", f"user.name={login}", "-c", f"user.email={login}@example.com"]
        env = {"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date, "PATH": "/usr/bin:/bin:/usr/local/bin"}
        cmd = ["git", *who, *args]
        return subprocess.run(cmd, cwd=self.root, check=True, stdout=subprocess.PIPE, text=True, env=env).stdout.strip()

    def commit(self, login: str, path: str = SPEC, text: str = "Feature: v2\n") -> str:
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text + BODY)
        self.git("add", path)
        self.git("commit", "-q", "-m", "c", login=login)
        return self.head()

    def rename(self, login: str, old: str, new: str) -> None:
        (self.root / new).parent.mkdir(parents=True, exist_ok=True)
        self.git("mv", old, new)
        self.git("commit", "-q", "-m", "rename", login=login)

    def branch(self, name: str) -> None:
        self.git("checkout", "-q", "-b", name)

    def checkout(self, name: str) -> None:
        self.git("checkout", "-q", name)

    def head(self, ref: str = "HEAD") -> str:
        return self.git("rev-parse", ref)

    def open_pr(self, number: int, author: str, base: str = "master") -> None:
        """Open a PR from the current branch."""
        self.git("update-ref", f"refs/pull/{number}/head", "HEAD")
        self.prs[number] = {
            "number": number,
            "user": {"login": author},
            "state": "open",
            "merged_at": None,
            "merge_commit_sha": None,
            "head": {"ref": self.git("branch", "--show-current")},
            "base": {
                "ref": base,
                "sha": self.head(base),
                "repo": {"default_branch": "master", "owner": {"login": "Sefaria"}},
            },
        }

    def squash_merge(self, number: int) -> None:
        """What GitHub's "Squash and merge" does: one commit on the base, authored by the PR's author."""
        pr = self.prs[number]
        self.checkout(pr["base"]["ref"])
        self.git("merge", "-q", "--squash", f"refs/pull/{number}/head")
        self.git("commit", "-q", "-m", f"squash (#{number})", login=pr["user"]["login"])
        pr.update(state="closed", merged_at="2026-01-01T00:00:00Z", merge_commit_sha=self.head())

    # --- the API ---

    def api(self, *args):
        if "--paginate" in args:
            return [self.get(args[-1].split("?")[0])]
        if "POST" in args:
            assert args[2].endswith("/requested_reviewers")
            if self.refuse_requests:
                raise subprocess.CalledProcessError(1, "gh")
            self.requested.append(args[-1].removeprefix("reviewers[]="))
            return {}
        if "GET" in args:
            branch = args[-1].removeprefix("head=Sefaria:")
            return [p for p in self.prs.values() if p["state"] == "open" and p["head"]["ref"] == branch]
        return self.get(args[0])

    def get(self, path: str):
        kind, key, *rest = path.removeprefix("repos/o/r/").split("/")
        if kind == "issues":
            return self.timeline
        if kind == "commits" and rest == ["pulls"]:
            return [p for p in self.prs.values() if p["merge_commit_sha"] == key]
        if kind == "commits":
            return self.commit_json(key)
        assert kind == "pulls"
        pr = self.prs[int(key)]
        if rest == ["commits"]:
            shas = self.git("rev-list", "--reverse", f"{pr['base']['sha']}..refs/pull/{key}/head").split()
            return [self.commit_json(sha) for sha in shas]
        return pr

    def commit_json(self, sha: str):
        login = self.git("log", "-1", "--format=%an", sha)
        return {"sha": sha, "author": None if login == "no-account" else {"login": login}}


@pytest.fixture
def gh(tmp_path, monkeypatch):
    fake = FakeGitHub(tmp_path)
    fake.commit(EDITOR, SPEC, "Feature: v1\n")
    fake.commit(ENGINEER, "other.txt")
    fake.branch("branch")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(rsr, "gh_api", fake.api)
    return fake


def asked(gh, number=1, editors=(EDITOR, OTHER_EDITOR), dry_run=False):
    gh.requested.clear()
    rsr.SpecReviewers("o/r", number, list(editors)).run(dry_run)
    return gh.requested


# --- 1. an engineer changed a spec: ask whoever first committed it --------------------------


def test_engineer_changes_spec_asks_first_committer(gh):
    gh.commit(ENGINEER)
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == [EDITOR]


def test_first_committer_not_the_latest_editor(gh):
    gh.commit(OTHER_EDITOR, text="Feature: amended\n")
    gh.git("branch", "-f", "master")
    gh.commit(ENGINEER)
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == [EDITOR]


def test_first_committer_found_across_renames(gh):
    gh.rename(OTHER_EDITOR, SPEC, RENAMED)
    gh.git("branch", "-f", "master")
    gh.commit(ENGINEER, RENAMED)
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == [EDITOR]


def test_engineer_renaming_a_spec_asks_first_committer_once(gh):
    gh.rename(ENGINEER, SPEC, RENAMED)
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == [EDITOR]


def test_engineer_deleting_a_spec_asks_first_committer(gh):
    gh.git("rm", "-q", SPEC)
    gh.git("commit", "-q", "-m", "delete", login=ENGINEER)
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == [EDITOR]


def test_spec_copied_from_another_is_not_traced_to_the_original(gh):
    """`git log --follow` would follow the copy and name the wrong person."""
    gh.commit(OTHER_EDITOR, RENAMED, "Feature: v1\n")
    gh.git("branch", "-f", "master")
    gh.commit(ENGINEER, RENAMED, "Feature: v3\n")
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == [OTHER_EDITOR]


def test_path_reused_after_a_rename_is_not_traced_to_the_old_spec(gh):
    """Review finding: the oldest commit that added the path belonged to a different spec."""
    gh.rename(EDITOR, SPEC, RENAMED)
    gh.commit(OTHER_EDITOR, SPEC, "Feature: unrelated\n")
    gh.git("branch", "-f", "master")
    gh.commit(ENGINEER, SPEC, "Feature: v3\n")
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == [OTHER_EDITOR]


def test_restored_spec_is_traced_to_its_original_author(gh):
    gh.git("rm", "-q", SPEC)
    gh.git("commit", "-q", "-m", "delete", login=ENGINEER)
    gh.commit(ENGINEER, SPEC, "Feature: v1\n")
    gh.git("branch", "-f", "master")
    gh.commit(ENGINEER, SPEC, "Feature: v3\n")
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == [EDITOR]


def test_first_committer_inside_a_squashed_engineer_pr(gh):
    """On master the squash commit names the engineer, but product wrote the spec."""
    gh.commit(OTHER_EDITOR, RENAMED)
    gh.commit(ENGINEER, STEPS)
    gh.open_pr(1, ENGINEER)
    gh.squash_merge(1)
    gh.branch("later")
    gh.commit(SECOND_ENGINEER, RENAMED, "Feature: v3\n")
    gh.open_pr(2, SECOND_ENGINEER)
    assert asked(gh, 2) == [OTHER_EDITOR]


def test_first_committer_inside_nested_squashes(gh):
    gh.commit(ENGINEER, STEPS)
    gh.branch("spec")
    gh.commit(OTHER_EDITOR, RENAMED)
    gh.open_pr(1, SECOND_ENGINEER, base="branch")
    gh.squash_merge(1)
    gh.open_pr(2, ENGINEER)
    gh.squash_merge(2)
    gh.branch("later")
    gh.commit(ENGINEER, RENAMED, "Feature: v3\n")
    gh.open_pr(3, ENGINEER)
    assert asked(gh, 3) == [OTHER_EDITOR]


def test_engineer_changing_two_editors_specs_asks_both(gh):
    gh.commit(OTHER_EDITOR, RENAMED)
    gh.git("branch", "-f", "master")
    gh.commit(ENGINEER, SPEC)
    gh.commit(ENGINEER, RENAMED, "Feature: v3\n")
    gh.open_pr(1, ENGINEER)
    assert sorted(asked(gh)) == sorted([EDITOR, OTHER_EDITOR])


def test_author_without_github_account_counts_as_not_an_editor(gh):
    gh.commit("no-account")
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == [EDITOR]


def test_first_committer_without_github_account_asks_nobody(gh, capsys):
    gh.commit("no-account", RENAMED)
    gh.git("branch", "-f", "master")
    gh.commit(ENGINEER, RENAMED, "Feature: v3\n")
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == []
    assert "Can't tell which GitHub user" in capsys.readouterr().out


def test_engineers_own_new_spec_asks_nobody(gh, capsys):
    gh.commit(ENGINEER, RENAMED)
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == []
    assert "They wrote this PR" in capsys.readouterr().out


# --- 2. a spec editor changed a spec: ask the engineer -----------------------------------------


def test_editor_amending_on_engineers_branch_asks_the_engineer(gh):
    """PR #4341: an amendment that targets the branch of the engineer's open PR."""
    gh.commit(ENGINEER, STEPS)
    gh.open_pr(1, ENGINEER)
    gh.branch("amendment")
    gh.commit(EDITOR)
    gh.open_pr(2, EDITOR, base="branch")
    assert asked(gh, 2) == [ENGINEER]


def test_editor_login_match_is_case_insensitive(gh):
    gh.commit(ENGINEER, STEPS)
    gh.open_pr(1, ENGINEER)
    gh.branch("amendment")
    gh.commit(EDITOR)
    gh.open_pr(2, EDITOR, base="branch")
    assert asked(gh, 2, editors=[f" {EDITOR.upper()} "]) == [ENGINEER]


def test_editors_commit_in_engineers_pr_asks_nobody(gh):
    """PR #4132: the engineer's own PR, with product's spec commit in it."""
    gh.commit(EDITOR)
    gh.commit(ENGINEER, STEPS)
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == []


def test_editors_pr_to_master_asks_nobody(gh, capsys):
    gh.commit(EDITOR)
    gh.open_pr(1, EDITOR)
    # A promotion PR has master as its head branch. Its author isn't the project's engineer.
    gh.prs[9] = {"state": "open", "head": {"ref": "master"}, "merge_commit_sha": None, "user": {"login": ENGINEER}}
    assert asked(gh) == []
    assert "the engineer is" in capsys.readouterr().out


def test_base_branch_without_an_open_pr_asks_nobody(gh):
    gh.commit(ENGINEER, STEPS)
    gh.open_pr(1, ENGINEER)
    gh.prs[1]["state"] = "closed"
    gh.branch("amendment")
    gh.commit(EDITOR)
    gh.open_pr(2, EDITOR, base="branch")
    assert asked(gh, 2) == []


# --- what doesn't count as this PR's change ----------------------------------------------------


def test_clean_merge_of_master_with_a_spec_change_asks_nobody(gh):
    gh.commit(ENGINEER, STEPS)
    gh.checkout("master")
    gh.commit(OTHER_EDITOR)
    gh.checkout("branch")
    gh.git("merge", "-q", "--no-edit", "master")
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == []


def test_clean_merge_of_two_edits_to_one_spec_asks_nobody(gh):
    """Review finding: `diff-tree --cc --name-only` names the file, though the merge added nothing."""
    gh.commit(EDITOR, text="Feature: new title\n")
    gh.checkout("master")
    file = gh.root / SPEC
    file.write_text(file.read_text() + "  Scenario: last\n")
    gh.git("commit", "-q", "-am", "add a scenario", login=OTHER_EDITOR)
    gh.checkout("branch")
    gh.git("merge", "-q", "--no-edit", "master")
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == []


def test_spec_from_master_merged_into_a_stacked_pr_asks_nobody(gh, capsys):
    """PR #4183: its base branch is behind master, so master's spec commits are listed as the PR's."""
    gh.branch("stacked")
    gh.commit(ENGINEER, STEPS)
    gh.checkout("master")
    gh.commit(SECOND_ENGINEER, RENAMED)
    gh.checkout("stacked")
    gh.git("merge", "-q", "--no-edit", "master")
    gh.open_pr(1, ENGINEER, base="branch")
    assert asked(gh) == []
    out = capsys.readouterr().out
    assert "came from the default branch" in out
    assert "::warning::" not in out


def test_change_missing_from_the_commit_list_is_a_warning(gh, capsys, monkeypatch):
    """GitHub lists at most 250 of a PR's commits."""
    gh.commit(ENGINEER)
    gh.open_pr(1, ENGINEER)
    monkeypatch.setattr(rsr, "gh_list", lambda path: [])
    assert asked(gh) == []
    assert f"::warning::Can't tell which of this PR's commits changed {SPEC}" in capsys.readouterr().out


def test_spec_edited_inside_a_merge_counts(gh):
    gh.checkout("master")
    gh.commit(ENGINEER, "other.txt", "moved on\n")
    gh.checkout("branch")
    gh.git("merge", "-q", "--no-ff", "--no-commit", "master")
    gh.commit(ENGINEER)
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == [EDITOR]


def test_reverted_spec_change_asks_nobody(gh):
    gh.commit(ENGINEER)
    gh.git("revert", "--no-edit", "HEAD")
    gh.open_pr(1, ENGINEER)
    assert asked(gh) == []


# --- asking ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "event",
    [
        {"event": "review_requested", "requested_reviewer": {"login": EDITOR.upper()}},
        {"event": "reviewed", "user": {"login": EDITOR}},
    ],
)
def test_never_asks_the_same_person_twice(gh, event):
    gh.commit(ENGINEER)
    gh.open_pr(1, ENGINEER)
    # A team request and a deleted account have no login.
    gh.timeline = [{"event": "review_requested", "requested_team": {}}, {"event": "reviewed", "user": None}, event]
    assert asked(gh) == []


def test_dry_run_requests_nothing(gh, capsys):
    gh.commit(ENGINEER)
    gh.open_pr(1, ENGINEER)
    assert asked(gh, dry_run=True) == []
    out = capsys.readouterr().out
    assert f"Right reviewer: @{EDITOR}" in out
    assert "would request" in out


def test_refused_request_is_a_warning_not_a_failure(gh, capsys):
    gh.commit(ENGINEER)
    gh.open_pr(1, ENGINEER)
    gh.refuse_requests = True
    assert asked(gh) == []
    assert "::warning::GitHub refused" in capsys.readouterr().out


def test_no_editors_configured_asks_nobody(gh, capsys):
    gh.commit(ENGINEER)
    gh.open_pr(1, ENGINEER)
    assert asked(gh, editors=[""]) == []
    assert "SPEC_EDITORS" in capsys.readouterr().out


# --- the workflow ------------------------------------------------------------------------------


def test_workflow_is_safe_to_run_on_a_pr():
    text = (ROOT / ".github/workflows/request-spec-reviewer.yaml").read_text()
    workflow = yaml.safe_load(text)
    triggers = workflow[True]  # PyYAML reads the bare key `on` as True.
    assert list(triggers) == ["pull_request"]
    assert triggers["pull_request"]["paths"] == [rsr.FEATURES + "**"]
    assert workflow["permissions"] == {"contents": "read", "pull-requests": "write"}
    job = workflow["jobs"]["request-spec-reviewer"]
    assert "head.repo.full_name == github.repository" in job["if"]
    assert "${{" not in json.dumps([step.get("run", "") for step in job["steps"]])
