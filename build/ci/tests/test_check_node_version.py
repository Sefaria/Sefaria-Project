"""Tests for build/ci/check_node_version.py. Run with --noconftest (no Django needed)."""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_node_version.py"
spec = importlib.util.spec_from_file_location("check_node_version", SCRIPT)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)

GOOD_DOCKERFILE = """ARG NODE_VERSION=24.23.0
FROM node:${NODE_VERSION}-bookworm
ARG NODE_VERSION
RUN npm install
"""
GOOD_COMPOSE = 'services:\n  node:\n    image: "node:${NODE_VERSION:-24.23.0}"\n'
GOOD_WORKFLOW = """jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version-file: .nvmrc
      - run: npm ci
"""


@pytest.fixture
def tree(tmp_path):
    (tmp_path / ".nvmrc").write_text("24.23.0\n")

    def put(relpath, text):
        path = tmp_path / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    put.root = tmp_path
    return put


def run(tree, *extra):
    return checker.main(["--root", str(tree.root), *extra])


def test_clean_tree_exits_zero(tree, capsys):
    tree("build/web/Dockerfile", GOOD_DOCKERFILE)
    tree("docker-compose.yml", GOOD_COMPOSE)
    tree(".github/workflows/ci.yaml", GOOD_WORKFLOW)
    assert run(tree) == 0
    assert capsys.readouterr().out == ""


def test_setup_node_version_literal(tree, capsys):
    tree(".github/workflows/ci.yaml", GOOD_WORKFLOW.replace("node-version-file: .nvmrc", "node-version: '20'"))
    assert run(tree) == 1
    out = capsys.readouterr().out
    assert "must not set `node-version:`" in out
    assert "needs `node-version-file: .nvmrc`" in out


def test_job_runs_npm_without_setup_node(tree, capsys):
    tree(".github/workflows/ci.yaml", "jobs:\n  t:\n    steps:\n      - uses: actions/checkout@v4\n      - run: |\n          npm install\n")
    assert run(tree) == 1
    assert "ci.yaml:6: job runs node/npm/npx before any actions/setup-node step" in capsys.readouterr().out


def test_node_word_inside_another_word_is_not_a_command(tree):
    tree(".github/workflows/ci.yaml", "jobs:\n  t:\n    steps:\n      - run: echo nodejs-thing; cat npmrc\n")
    assert run(tree) == 0


def test_yml_workflow_is_scanned(tree, capsys):
    tree(".github/workflows/other.yml", "jobs:\n  t:\n    steps:\n      - run: npx eslint .\n")
    assert run(tree) == 1
    assert "other.yml" in capsys.readouterr().out


def test_from_node_without_variable(tree, capsys):
    tree("build/node/Dockerfile", GOOD_DOCKERFILE.replace("node:${NODE_VERSION}-bookworm", "node:22"))
    assert run(tree) == 1
    assert "FROM node:22 must use ${NODE_VERSION}" in capsys.readouterr().out


def test_copy_from_node_stage_is_not_a_tag(tree, capsys):
    tree("build/web/Dockerfile", GOOD_DOCKERFILE + "COPY --from=node /usr/local/bin/node /usr/local/bin/node\n")
    assert run(tree) == 0
    tree("build/web/Dockerfile", GOOD_DOCKERFILE + "COPY --from=node:22 /usr/local/bin/node /usr/local/bin/node\n")
    assert run(tree) == 1
    assert "COPY --from=node:22 must use ${NODE_VERSION}" in capsys.readouterr().out


def test_arg_default_must_match_nvmrc(tree, capsys):
    tree("build/node/Dockerfile", GOOD_DOCKERFILE.replace("24.23.0", "24.0.0"))
    assert run(tree) == 1
    assert "does not match .nvmrc" in capsys.readouterr().out


def test_apt_npm_in_dockerfile_that_runs_npm(tree, capsys):
    tree("build/web/Dockerfile", "ARG NODE_VERSION=24.23.0\nFROM debian\nARG NODE_VERSION\nRUN apt-get update \\\n && apt-get install -y git npm\nRUN npm install\n")
    assert run(tree) == 1
    assert "apt-installed nodejs/npm" in capsys.readouterr().out


def test_dockerfile_running_npm_needs_arg(tree, capsys):
    tree("build/web/Dockerfile", "FROM debian\nRUN npm install\n")
    assert run(tree) == 1
    assert "declares no ARG NODE_VERSION" in capsys.readouterr().out


def test_compose_node_latest(tree, capsys):
    tree("docker-compose.yml", 'services:\n  node:\n    image: "node:latest"\n')
    assert run(tree) == 1
    assert "image node:latest must be node:${NODE_VERSION:-24.23.0}" in capsys.readouterr().out


def test_nodesource_setup_script(tree, capsys):
    tree("dev_docker/Dockerfile", "FROM python:3.9-slim\nRUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash -\n")
    assert run(tree) == 1
    assert "nodesource setup script" in capsys.readouterr().out


@pytest.mark.parametrize("content", [None, "v24\n", "24.23\n", "lts/*\n"])
def test_bad_nvmrc_exits_two(tree, content):
    nvmrc = tree.root / ".nvmrc"
    if content is None:
        nvmrc.unlink()
    else:
        nvmrc.write_text(content)
    assert run(tree) == 2


def test_fix_round_trip(tree):
    tree("build/web/Dockerfile", GOOD_DOCKERFILE)
    tree("docker-compose.yml", GOOD_COMPOSE)
    (tree.root / ".nvmrc").write_text("26.14.0\n")
    assert run(tree) == 1
    assert run(tree, "--fix") == 0
    assert "ARG NODE_VERSION=26.14.0" in (tree.root / "build/web/Dockerfile").read_text()
    assert "${NODE_VERSION:-26.14.0}" in (tree.root / "docker-compose.yml").read_text()
    assert run(tree) == 0


def test_allowlist_skips_only_base_web_apt_line(tree, capsys):
    base = "FROM python:3.12\nRUN apt-get install -y git npm\n"
    tree("build/base-web/Dockerfile", base)
    assert run(tree) == 0
    tree("build/base-web/Dockerfile", base + "FROM node:22\n")
    assert run(tree) == 1
    out = capsys.readouterr().out
    assert "FROM node:22" in out
    assert "apt-installed" not in out
    tree("build/other/Dockerfile", base)
    assert run(tree) == 1
    assert "build/other/Dockerfile:2: apt-installed" in capsys.readouterr().out


def test_list_and_scope(tree, capsys):
    tree("build/web/Dockerfile", GOOD_DOCKERFILE)
    tree(".github/workflows/ci.yaml", GOOD_WORKFLOW)
    assert run(tree, "--list", "--scope", "workflows") == 0
    out = capsys.readouterr().out
    assert "ci.yaml:6: setup-node" in out
    assert "Dockerfile" not in out
