"""Load a policy, run its controls, and render the decision."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from . import __version__
from .controls import CHECKS, ControlResult, Finding
from .repo import Repo

ICON = {"pass": "✅", "fail": "❌", "skip": "⏭️"}


@dataclass
class Decision:
    policy: str
    status: str  # pass | warn | block
    results: list[ControlResult]

    @property
    def blocking(self) -> list[ControlResult]:
        return [r for r in self.results if r.status == "fail" and r.enforcement == "block"]

    @property
    def warnings(self) -> list[ControlResult]:
        return [r for r in self.results if r.status == "fail" and r.enforcement != "block"]

    def to_evidence(self) -> dict[str, Any]:
        """Audit record: what was checked, against which commit, and what was found."""
        return {
            "schema": "k11.rai-policy.evidence/v1",
            "tool": f"rai-policy {__version__}",
            "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "repository": os.environ.get("GITHUB_REPOSITORY", ""),
            "commit": os.environ.get("GITHUB_SHA", ""),
            "ref": os.environ.get("GITHUB_REF", ""),
            "policy": self.policy,
            "decision": self.status,
            "controls": [r.to_dict() for r in self.results],
        }


def load_policy(path: str | Path) -> dict[str, Any]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict) or not isinstance(data.get("controls"), list):
        raise ValueError(f"{path}: policy needs a 'controls' list")
    ids: set[str] = set()
    for i, c in enumerate(data["controls"]):
        if not isinstance(c, dict) or "type" not in c:
            raise ValueError(f"{path}: control #{i + 1} needs a 'type'")
        if c["type"] not in CHECKS:
            raise ValueError(f"{path}: unknown control type '{c['type']}' (known: {', '.join(sorted(CHECKS))})")
        c.setdefault("id", f"{c['type']}-{i + 1}")
        if c["id"] in ids:
            raise ValueError(f"{path}: duplicate control id '{c['id']}'")
        ids.add(c["id"])
        if c.get("enforcement", "block") not in ("block", "warn"):
            raise ValueError(f"{path}: control '{c['id']}': enforcement must be block or warn")
    return data


def evaluate(policy: dict[str, Any], repo: Repo, policy_name: str = "rai-policy.yml",
             only: list[str] | None = None) -> Decision:
    results = []
    for c in policy["controls"]:
        if only and c["id"] not in only:
            continue
        enforcement = c.get("enforcement", "block")
        title = c.get("title") or c["id"].replace("-", " ").replace("_", " ").capitalize()
        try:
            status, summary, findings, evidence = CHECKS[c["type"]](c, repo)
        except (ValueError, KeyError, TypeError) as exc:
            status, summary, findings, evidence = "fail", f"control is misconfigured: {exc}", \
                [Finding(str(exc))], {}
        results.append(ControlResult(c["id"], c["type"], title, enforcement, status, summary, findings, evidence))
    decision = "block" if any(r.status == "fail" and r.enforcement == "block" for r in results) else \
        "warn" if any(r.status == "fail" for r in results) else "pass"
    return Decision(policy_name, decision, results)


def to_markdown(d: Decision, max_findings: int = 8) -> str:
    head = {"pass": "✅ PASS", "warn": "⚠️ PASS WITH WARNINGS", "block": "⛔ BLOCKED"}[d.status]
    passed = sum(1 for r in d.results if r.status == "pass")
    lines = [
        f"## Responsible AI policy: {head}",
        "",
        f"{passed}/{len(d.results)} controls pass · {len(d.blocking)} blocking · {len(d.warnings)} warning{'' if len(d.warnings) == 1 else 's'} "
        f"· policy `{d.policy}`",
        "",
        "| Control | Enforcement | Result | Summary |",
        "|---|---|---|---|",
    ]
    for r in d.results:
        lines.append(f"| **{r.title}** <sub>`{r.id}`</sub> | {r.enforcement} | {ICON[r.status]} {r.status} "
                     f"| {r.summary} |")
    failing = [r for r in d.results if r.status == "fail" and r.findings]
    if failing:
        lines += ["", "### What to fix", ""]
        for r in failing:
            lines.append(f"**{r.title}** ({r.enforcement})")
            for f in r.findings[:max_findings]:
                loc = f" — `{f.file}{':' + str(f.line) if f.line else ''}`" if f.file else ""
                lines.append(f"- {f.message}{loc}")
            if len(r.findings) > max_findings:
                lines.append(f"- …and {len(r.findings) - max_findings} more")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"
