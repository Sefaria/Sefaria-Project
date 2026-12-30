"""Tests for build/ci/request_spec_reviewer.py (who is asked to review a spec change).

`FakeGitHub` stands in for the GitHub API; nothing here touches the network.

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

EDITOR = "product-editor"
ENGINEER = "some-engineer"
BRANCH = "feature/sc-1/thing"


class FakeGitHub:
    """An engineer's open PR (1) and a spec editor's PR (2) into its branch, like #4132 and #4341."""

    def __init__(self):
        self.prs = {1: self.pr(ENGINEER, BRANCH, "master"), 2: self.pr(EDITOR, "design/sc-1/amend", BRANCH)}
        self.timeline = []
        self.requested = []
        self.refuse_requests = False

    @staticmethod
    def pr(author, head, base):
        repo = {"default_branch": "master", "owner": {"login": "Sefaria"}}
        return {
            "user": {"login": author},
            "state": "open",
            "head": {"ref": head},
            "base": {"ref": base, "repo": repo},
        }

    def api(self, *args):
        if "--paginate" in args:
            assert args[-1].startswith("repos/o/r/issues/2/timeline")
            return [[], self.timeline]  # two pages
        if "POST" in args:
            assert args[2] == "repos/o/r/pulls/2/requested_reviewers"
            if self.refuse_requests:
                raise subprocess.CalledProcessError(1, "gh")
            self.requested.append(args[-1].removeprefix("reviewers[]="))
            return {}
        if "GET" in args:
            assert "state=open" in args
            branch = args[-1].removeprefix("head=Sefaria:")
            return [p for p in self.prs.values() if p["state"] == "open" and p["head"]["ref"] == branch]
        return self.prs[int(args[0].removeprefix("repos/o/r/pulls/"))]


@pytest.fixture
def gh(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(rsr, "gh_api", fake.api)
    return fake


def asked(gh, number=2, editors=f"{EDITOR}, other-editor", dry_run=False):
    rsr.run("o/r", number, editors, dry_run)
    return gh.requested


def test_editor_amending_on_engineers_branch_asks_the_engineer(gh):
    """PR #4341."""
    assert asked(gh) == [ENGINEER]


def test_editor_login_match_is_case_insensitive(gh):
    assert asked(gh, editors=f" {EDITOR.upper()} ") == [ENGINEER]


def test_engineers_own_pr_asks_nobody(gh, capsys):
    """PR #4132: the engineer's PR, with product's spec commit in it."""
    assert asked(gh, 1) == []
    assert "isn't a spec editor" in capsys.readouterr().out


def test_editors_pr_to_master_asks_nobody(gh, capsys):
    gh.prs[2]["base"]["ref"] = "master"
    # A promotion PR has master as its head branch. Its author isn't the project's engineer.
    gh.prs[9] = gh.pr(ENGINEER, "master", "preprod")
    assert asked(gh) == []
    assert "the engineer is unknown" in capsys.readouterr().out


def test_base_branch_without_an_open_pr_asks_nobody(gh, capsys):
    gh.prs[1]["state"] = "closed"
    assert asked(gh) == []
    assert "the engineer is unknown" in capsys.readouterr().out


def test_editor_amending_their_own_branch_asks_nobody(gh, capsys):
    gh.prs[1]["user"]["login"] = EDITOR
    assert asked(gh) == []
    assert "GitHub can't ask them" in capsys.readouterr().out


@pytest.mark.parametrize(
    "event",
    [
        {"event": "review_requested", "requested_reviewer": {"login": ENGINEER.upper()}},
        {"event": "reviewed", "user": {"login": ENGINEER}},
    ],
)
def test_never_asks_the_same_person_twice(gh, event):
    # A team request and a deleted account have no login.
    gh.timeline = [{"event": "review_requested", "requested_team": {}}, {"event": "reviewed", "user": None}, event]
    assert asked(gh) == []


def test_other_peoples_reviews_dont_count(gh):
    gh.timeline = [{"event": "reviewed", "user": {"login": "claude[bot]"}}, {"event": "labeled"}]
    assert asked(gh) == [ENGINEER]


def test_dry_run_requests_nothing(gh, capsys):
    assert asked(gh, dry_run=True) == []
    out = capsys.readouterr().out
    assert f"The engineer is @{ENGINEER}" in out
    assert "would request" in out


def test_refused_request_is_a_warning_not_a_failure(gh, capsys):
    gh.refuse_requests = True
    assert asked(gh) == []
    assert "::warning::GitHub refused" in capsys.readouterr().out


def test_no_editors_configured_asks_nobody(gh, capsys):
    assert asked(gh, editors="") == []
    assert "::warning::The SPEC_EDITORS" in capsys.readouterr().out


def test_workflow_is_safe_to_run_on_a_pr():
    workflow = yaml.safe_load((ROOT / ".github/workflows/request-spec-reviewer.yaml").read_text())
    triggers = workflow[True]  # PyYAML reads the bare key `on` as True.
    assert list(triggers) == ["pull_request"]
    assert triggers["pull_request"]["paths"] == ["e2e-tests/feature-specs/features/**"]
    assert workflow["permissions"] == {"contents": "read", "pull-requests": "write"}
    job = workflow["jobs"]["request-spec-reviewer"]
    assert "head.repo.full_name == github.repository" in job["if"]
    assert "${{" not in json.dumps([step.get("run", "") for step in job["steps"]])
