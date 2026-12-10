"""Repository access: file globbing, changed files and pull request labels."""

from __future__ import annotations

import json
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".tox", "dist", "build", ".mypy_cache"}


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Gitignore-style globs: ** crosses folders, * and ? stay inside one."""
    pattern = pattern.strip()
    if pattern.startswith("./"):
        pattern = pattern[2:]
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def matches(path: str, patterns: list[str]) -> bool:
    path = path.replace("\\", "/")
    return any(glob_to_regex(p).match(path) for p in patterns)


class Repo:
    def __init__(self, root: str | Path = ".", changed: list[str] | None = None, labels: list[str] | None = None,
                 base: str | None = None):
        self.root = Path(root).resolve()
        self._changed = changed
        self._labels = labels
        self.base = base

    @lru_cache(maxsize=1)
    def files(self) -> tuple[str, ...]:
        found = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for name in filenames:
                found.append((Path(dirpath) / name).relative_to(self.root).as_posix())
        return tuple(sorted(found))

    def glob(self, patterns: list[str] | str) -> list[str]:
        if isinstance(patterns, str):
            patterns = [patterns]
        return [f for f in self.files() if matches(f, patterns)]

    def read(self, rel: str) -> str:
        try:
            return (self.root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def exists(self, rel: str) -> bool:
        return (self.root / rel).is_file()

    def changed_files(self) -> list[str] | None:
        """Files changed in this PR. None means unknown (not a PR and no --base given)."""
        if self._changed is not None:
            return self._changed
        base = self.base
        if not base:
            event = _event()
            base_ref = (event.get("pull_request") or {}).get("base", {}).get("sha")
            base = base_ref or None
        if not base:
            return None
        try:
            out = subprocess.run(["git", "diff", "--name-only", f"{base}...HEAD"], cwd=self.root,
                                 capture_output=True, text=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            return None
        self._changed = [line.strip() for line in out.splitlines() if line.strip()]
        return self._changed

    def labels(self) -> list[str]:
        if self._labels is not None:
            return self._labels
        pr = _event().get("pull_request") or {}
        self._labels = [str(lbl.get("name")) for lbl in pr.get("labels") or [] if isinstance(lbl, dict)]
        return self._labels

    def codeowners(self) -> list[tuple[str, list[str]]]:
        for rel in (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS"):
            if self.exists(rel):
                rules = []
                for line in self.read(rel).splitlines():
                    line = line.split("#", 1)[0].strip()
                    if line:
                        parts = line.split()
                        rules.append((parts[0], parts[1:]))
                return rules
        return []


def _event() -> dict:
    path = os.environ.get("GITHUB_EVENT_PATH")
    if not path:
        return {}
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def codeowner_pattern_matches(pattern: str, path: str) -> bool:
    """CODEOWNERS uses gitignore rules: a leading / anchors, a trailing / means a folder."""
    p = pattern
    anchored = p.startswith("/")
    p = p.lstrip("/")
    if p.endswith("/"):
        p += "**"
    if not anchored and "/" not in p.rstrip("*"):
        p = "**/" + p
    return matches(path, [p]) or matches(path, [p.rstrip("/") + "/**"])
