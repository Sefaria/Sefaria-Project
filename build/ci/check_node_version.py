#!/usr/bin/env python3
"""Check that every place Sefaria-Project uses Node takes its version from .nvmrc.

Stdlib only; it reads Dockerfiles, compose files and GitHub workflows line by line.

  check_node_version.py [--root DIR] [--scope docker|workflows] [--list] [--fix]

Exit 0: clean.  Exit 1: findings, printed as `path:line: message`.  Exit 2: .nvmrc is missing
or is not an exact X.Y.Z.  `--list` prints every Node place found and exits 0.  `--fix`
rewrites the `ARG NODE_VERSION=` and compose `${NODE_VERSION:-...}` defaults to .nvmrc, then
re-checks.
"""
import argparse
import re
import sys
from pathlib import Path

# Dockerfiles whose apt `nodejs`/`npm` install is accepted, with the reason.
ALLOWLIST = {
    "build/base-web/Dockerfile": (
        "hand-built base image; its Debian Node is shadowed by the Node that build/web copies in"
    ),
}

SKIP_DIRS = {"node_modules", ".git"}
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
NODE_WORDS = {"node", "npm", "npx"}


def read_nvmrc(root):
    path = root / ".nvmrc"
    if not path.is_file():
        return None
    text = path.read_text().strip()
    return text if VERSION_RE.match(text) else None


def walk(root):
    for path in sorted(root.rglob("*")):
        if path.is_file() and not (SKIP_DIRS & set(path.relative_to(root).parts)):
            yield path


def rel(root, path):
    return path.relative_to(root).as_posix()


def command_words(text):
    """First word of every shell command in `text` (quoted strings and ${{ }} removed)."""
    text = re.sub(r"\$\{\{.*?\}\}", "", text)
    text = re.sub(r"\"[^\"]*\"|'[^']*'", "", text)
    for part in re.split(r"&&|\|\||[;|(){}`]|\$\(", text):
        words = part.split()
        while words and re.match(r"^\w+=\S*$", words[0]):  # leading VAR=value
            words = words[1:]
        if words:
            yield words[0]


# ---- Dockerfiles ------------------------------------------------------------------------

def dockerfile_instructions(path):
    """(first line number, keyword, body) per instruction, joining backslash continuations."""
    out, buf, start = [], [], 0
    for number, line in enumerate(path.read_text().splitlines(), 1):
        stripped = line.strip()
        if not buf:
            if not stripped or stripped.startswith("#"):
                continue
            start = number
        if stripped.startswith("#"):
            continue
        cont = stripped.endswith("\\")
        buf.append(stripped[:-1] if cont else stripped)
        if not cont:
            joined = " ".join(buf)
            keyword, _, body = joined.partition(" ")
            out.append((start, keyword.upper(), body.strip()))
            buf = []
    return out


def is_dockerfile(path):
    return path.name == "Dockerfile" or path.name.endswith(".Dockerfile")


def is_compose(path):
    return path.name.startswith("docker-compose") and path.suffix in (".yml", ".yaml")


def is_workflow(root, path):
    parent = path.relative_to(root).parent.as_posix()
    return parent == ".github/workflows" and path.suffix in (".yml", ".yaml")


def scan_dockerfile(root, path, nvmrc, places, findings):
    name = rel(root, path)
    declares_arg, runs_node, first_run = False, False, 0
    for line, keyword, body in dockerfile_instructions(path):
        if keyword == "FROM":
            m = re.match(r"(?:--\S+\s+)*node(?::(\S+))?(?:\s|$)", body, re.I)
            if m:
                places.append((name, line, "docker-from"))
                if not (m.group(1) or "").startswith("${NODE_VERSION}"):
                    findings.append((name, line, f"FROM node:{m.group(1) or '(no tag)'} must use ${{NODE_VERSION}}"))
        elif keyword == "COPY":
            m = re.search(r"--from=node:(\S+)", body)  # `--from=node` alone is a stage name
            if m:
                places.append((name, line, "docker-copy-from"))
                if not (m.group(1) or "").startswith("${NODE_VERSION}"):
                    findings.append((name, line, f"COPY --from=node:{m.group(1)} must use ${{NODE_VERSION}}"))
        elif keyword == "ARG":
            m = re.match(r"NODE_VERSION(?:=(\S+))?$", body)
            if m:
                declares_arg = True
                if m.group(1) is not None:
                    places.append((name, line, "docker-arg"))
                    if m.group(1).strip("\"'") != nvmrc:
                        findings.append((name, line, f"ARG NODE_VERSION={m.group(1)} does not match .nvmrc ({nvmrc})"))
        elif keyword in ("RUN", "CMD", "ENTRYPOINT"):
            if keyword == "RUN":
                for m in re.finditer(r"apt(?:-get)?\s+install\b([^&;|]*)", body):
                    if {"nodejs", "npm"} & set(m.group(1).split()):
                        places.append((name, line, "docker-apt-node"))
                        if name not in ALLOWLIST:
                            findings.append((name, line, "apt-installed nodejs/npm; copy Node from node:${NODE_VERSION} instead"))
                if re.search(r"setup_\d+\.x", body):
                    places.append((name, line, "docker-nodesource"))
                    findings.append((name, line, "nodesource setup script pins its own Node; use node:${NODE_VERSION}"))
            shell = body
            if body.startswith("["):  # exec form: first element is the command
                m = re.match(r"\[\s*\"([^\"]*)\"", body)
                shell = m.group(1) if m else ""
            if NODE_WORDS & set(command_words(shell)):
                runs_node = True
                first_run = first_run or line
    if runs_node and not declares_arg:
        findings.append((name, first_run, "runs node/npm but declares no ARG NODE_VERSION"))


# ---- compose ----------------------------------------------------------------------------

def scan_compose(root, path, nvmrc, places, findings):
    name = rel(root, path)
    for number, line in enumerate(path.read_text().splitlines(), 1):
        m = re.match(r"\s*image:\s*[\"']?node:([^\"'\s]+)[\"']?\s*$", line)
        if m:
            places.append((name, number, "compose-image"))
            want = "${NODE_VERSION:-%s}" % nvmrc
            if m.group(1) != want:
                findings.append((name, number, f"image node:{m.group(1)} must be node:{want}"))


# ---- workflows --------------------------------------------------------------------------

def indent_of(line):
    return len(line) - len(line.lstrip(" "))


def workflow_jobs(lines):
    """Yield (first line index, last line index exclusive) per job under `jobs:`."""
    start = next((i for i, l in enumerate(lines) if re.match(r"jobs:\s*$", l)), None)
    if start is None:
        return
    keys = []
    for i in range(start + 1, len(lines)):
        if lines[i].strip() and not lines[i].lstrip().startswith("#") and indent_of(lines[i]) == 0:
            keys.append(i)
            break
        if re.match(r"  [\w-]+:\s*$", lines[i]):
            keys.append(i)
    end_of_jobs = next((i for i in range(start + 1, len(lines))
                        if lines[i].strip() and not lines[i].lstrip().startswith("#") and indent_of(lines[i]) == 0),
                       len(lines))
    keys = [k for k in keys if k < end_of_jobs] + [end_of_jobs]
    for a, b in zip(keys, keys[1:]):
        yield a, b


def job_steps(lines, a, b):
    """(first, last exclusive) line index per step of the job in lines[a:b]."""
    steps_at = next((i for i in range(a, b) if re.match(r"\s*steps:\s*$", lines[i])), None)
    if steps_at is None:
        return []
    item = next((i for i in range(steps_at + 1, b) if lines[i].lstrip().startswith("- ")), None)
    if item is None:
        return []
    col = indent_of(lines[item])
    starts = [i for i in range(steps_at + 1, b) if indent_of(lines[i]) == col and lines[i].lstrip().startswith("- ")]
    return list(zip(starts, starts[1:] + [b]))


def step_run_lines(lines, a, b):
    """(line index, text) of every shell line in the step's `run:` value."""
    out = []
    i = a
    while i < b:
        m = re.match(r"(\s*)(?:- )?run:\s*(.*)$", lines[i])
        if m:
            key_col = len(m.group(1)) + (2 if lines[i].lstrip().startswith("- ") else 0)
            rest = m.group(2).strip()
            if rest and rest[0] not in "|>":
                out.append((i, rest))
            else:
                j = i + 1
                while j < b and (not lines[j].strip() or indent_of(lines[j]) > key_col):
                    if lines[j].strip() and not lines[j].strip().startswith("#"):
                        out.append((j, lines[j].strip()))
                    j += 1
                i = j - 1
        i += 1
    return out


def scan_workflow(root, path, places, findings):
    name = rel(root, path)
    lines = path.read_text().splitlines()
    for a, b in workflow_jobs(lines):
        setup_at, first_use = None, None
        for sa, sb in job_steps(lines, a, b):
            block = lines[sa:sb]
            uses = next((k for k, l in enumerate(block) if re.search(r"uses:\s*actions/setup-node@", l)), None)
            if uses is not None:
                places.append((name, sa + uses + 1, "setup-node"))
                if setup_at is None:
                    setup_at = sa
                text = "\n".join(block)
                if not re.search(r"^\s*(?:- )?node-version-file:\s*\.nvmrc\s*$", text, re.M):
                    findings.append((name, sa + uses + 1, "setup-node needs `node-version-file: .nvmrc`"))
                m = re.search(r"^\s*(?:- )?node-version:", text, re.M)
                if m:
                    ln = sa + text[:m.start()].count("\n") + 1
                    findings.append((name, ln, "setup-node must not set `node-version:`; use node-version-file"))
                continue
            for idx, text in step_run_lines(lines, sa, sb):
                if NODE_WORDS & set(command_words(text)):
                    places.append((name, idx + 1, "workflow-node-command"))
                    if first_use is None:
                        first_use = (sa, idx)
        if first_use is not None and (setup_at is None or setup_at > first_use[0]):
            findings.append((name, first_use[1] + 1, "job runs node/npm/npx before any actions/setup-node step"))


# ---- fix --------------------------------------------------------------------------------

def fix(root, nvmrc):
    for path in walk(root):
        if is_dockerfile(path):
            pattern, repl = r"^(\s*ARG\s+NODE_VERSION=)\S+", r"\g<1>" + nvmrc
        elif is_compose(path):
            pattern, repl = r"\$\{NODE_VERSION:-[^}]*\}", "${NODE_VERSION:-%s}" % nvmrc
        else:
            continue
        old = path.read_text()
        new = re.sub(pattern, repl, old, flags=re.M)
        if new != old:
            path.write_text(new)


def scan(root, nvmrc, scope):
    places, findings = [], []
    for path in walk(root):
        if scope in (None, "docker") and is_dockerfile(path):
            scan_dockerfile(root, path, nvmrc, places, findings)
        elif scope in (None, "docker") and is_compose(path):
            scan_compose(root, path, nvmrc, places, findings)
        elif scope in (None, "workflows") and is_workflow(root, path):
            scan_workflow(root, path, places, findings)
    return places, findings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--scope", choices=["docker", "workflows"])
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--fix", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()

    nvmrc = read_nvmrc(root)
    if nvmrc is None:
        print(".nvmrc: missing or not an exact X.Y.Z version", file=sys.stderr)
        return 2
    if args.fix:
        fix(root, nvmrc)
    places, findings = scan(root, nvmrc, args.scope)
    if args.list:
        for name, line, kind in sorted(places):
            print(f"{name}:{line}: {kind}")
        return 0
    for name, line, message in sorted(findings):
        print(f"{name}:{line}: {message}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
