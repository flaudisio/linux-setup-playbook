#!/usr/bin/env python3
"""
Fail when a markdown doc references a repository path that does not exist.

Documentation rots silently when files are renamed or deleted. This check makes
the rot loud: it extracts path-like inline code spans (`` `some/path.yml` ``)
from every tracked markdown file and asserts each one resolves on disk.

Resolution order for each span:

  1. relative to the repository root   (``playbooks/oci/fleet.yml``)
  2. relative to the document's own directory  (``oci/fleet.yml`` inside
     ``playbooks/README.md`` resolves to ``playbooks/oci/fleet.yml``)
  3. role shorthand  -- ``roles/<role>`` also tries ``roles/local/`` and
     ``roles/public/``

Placeholders and globs are supported and matched as patterns, so a doc can
describe a shape rather than a single file:

    `roles/local/<component>/defaults/main.yml`   -> must match some role
    `roles/local/*/defaults/main.yml`             -> must match something

Usage:
    scripts/check-doc-paths.py            # exit 1 if any reference is unresolved
    scripts/check-doc-paths.py --list     # also print the spans that resolved
"""

from __future__ import annotations

import argparse
import glob
import os
import pathlib
import re
import subprocess
import sys

TOP_LEVEL = (
    ".agents",
    ".github",
    "collections",
    "config",
    "docs",
    "inventories",
    "playbooks",
    "roles",
    "scripts",
)

# Extensions that mark a span as a file reference rather than prose.
FILE_EXTENSIONS = (
    ".cfg",
    ".hcl",
    ".ini",
    ".j2",
    ".json",
    ".md",
    ".py",
    ".sh",
    ".tmpl",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
)

SPAN = re.compile(r"`([^`\n]+)`")


def repo_root() -> pathlib.Path:
    out = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=True,
    )
    return pathlib.Path(out.stdout.strip())


def markdown_files(root: pathlib.Path) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "*.md"],
        capture_output=True,
        text=True,
        check=True,
        cwd=root,
    )
    seen: set[str] = set()
    files: list[str] = []
    for rel in sorted(out.stdout.split()):
        if not (root / rel).exists():
            continue
        # Deduplicate symlinks so AGENTS.md / CLAUDE.md are not reported twice.
        real = os.path.realpath(root / rel)
        if real in seen:
            continue
        seen.add(real)
        files.append(rel)
    return files


def strip_trailing(token: str) -> str:
    token = token.rstrip("/").rstrip(".,;:")
    return token.removeprefix("./")


def looks_like_path(token: str, doc_dir: pathlib.Path) -> bool:
    """A span is checked only when it looks like a path, not a bare filename.

    Bare filenames (``main.yml``, ``ping.yml``) are deliberately ignored: they are
    ambiguous out of context and appear in prose and command output. Requiring a
    ``/`` keeps this check precise and free of false positives.
    """
    token = token.strip()
    if not token or " " in token or "://" in token or "=" in token:
        return False
    bare = strip_trailing(token)
    if bare.startswith(("~", "/")):
        return False
    if "/" not in bare:
        return False
    if bare.startswith(TOP_LEVEL):
        return True
    # Path relative to the document, e.g. `oci/fleet.yml` in playbooks/README.md.
    head = bare.split("/", 1)[0]
    return (doc_dir / head).is_dir() or (doc_dir / bare).exists()


def candidates(token: str, doc_dir: pathlib.Path) -> list[str]:
    bare = strip_trailing(token)
    paths = [bare, str(doc_dir / bare)]
    # roles/<role> shorthand -> roles/local/<role>, roles/public/<role>
    m = re.match(r"^roles/([^/*<>]+)$", bare)
    if m:
        paths += [f"roles/local/{m.group(1)}", f"roles/public/{m.group(1)}"]
    return paths


def resolve(token: str, doc_dir: pathlib.Path) -> tuple[bool, bool]:
    """Return (resolved, is_pattern)."""
    bare = strip_trailing(token)
    if "*" in bare or "<" in bare:
        wildcard = re.sub(r"<[^>]*>", "*", bare)
        wildcard = re.sub(r"\*+", "*", wildcard)
        patterns = [wildcard, str(doc_dir / wildcard)]
        if wildcard.startswith("roles/"):
            patterns.append(wildcard.replace("roles/", "roles/local/", 1))
        return any(glob.glob(p, recursive=True) for p in patterns), True
    return any(pathlib.Path(p).exists() for p in candidates(token, doc_dir)), False


def is_ignored(token: str, doc_dir: pathlib.Path) -> bool:
    """Treat gitignored user-created paths as valid absent references in CI."""
    bare = strip_trailing(token)
    for path in (bare, str(doc_dir / bare)):
        check = subprocess.run(
            ["git", "check-ignore", "-q", "--no-index", "--", path],
            capture_output=True,
        )
        if check.returncode == 0:
            return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Check doc path references resolve.")
    parser.add_argument("--list", action="store_true", help="print resolved spans too")
    args = parser.parse_args()

    root = repo_root()
    os.chdir(root)

    unresolved: list[tuple[str, int, str, str]] = []
    scanned = 0

    for rel in markdown_files(root):
        doc_dir = pathlib.Path(rel).parent
        text = (root / rel).read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), 1):
            for match in SPAN.finditer(line):
                token = match.group(1)
                if not looks_like_path(token, doc_dir):
                    continue
                scanned += 1
                ok, is_pattern = resolve(token, doc_dir)
                if ok:
                    if args.list:
                        print(f"  ok   {rel}:{lineno}  {token}")
                    continue
                if is_ignored(token, doc_dir):
                    continue
                kind = "pattern matches nothing" if is_pattern else "no such path"
                unresolved.append((rel, lineno, token, kind))

    if unresolved:
        print(f"error: {len(unresolved)} unresolved path reference(s) in docs:\n")
        for rel, lineno, token, kind in unresolved:
            print(f"  {rel}:{lineno}  {token}  ({kind})")
        print("\nFix the reference, or update the doc if the file was renamed or removed.")
        return 1

    print(f"ok: {scanned} path reference(s) across docs all resolve")
    return 0


if __name__ == "__main__":
    sys.exit(main())
