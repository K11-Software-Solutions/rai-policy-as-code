"""Control types. Each takes the control's settings and the repo, and returns a ControlResult."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from .repo import Repo, codeowner_pattern_matches, matches


@dataclass
class Finding:
    message: str
    file: str = ""
    line: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {"message": self.message, "file": self.file, "line": self.line}


@dataclass
class ControlResult:
    id: str
    type: str
    title: str
    enforcement: str  # block | warn
    status: str  # pass | fail | skip
    summary: str
    findings: list[Finding] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "type": self.type, "title": self.title, "enforcement": self.enforcement,
            "status": self.status, "summary": self.summary,
            "findings": [f.to_dict() for f in self.findings], "evidence": self.evidence,
        }


Check = Callable[[dict[str, Any], Repo], tuple[str, str, list[Finding], dict[str, Any]]]
CHECKS: dict[str, Check] = {}


def control(name: str) -> Callable[[Check], Check]:
    def register(fn: Check) -> Check:
        CHECKS[name] = fn
        return fn
    return register


def _n(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


@control("safety_coverage")
def safety_coverage(cfg: dict[str, Any], repo: Repo):
    """Each required safety category needs at least `min_cases` tagged tests."""
    files = repo.glob(_list(cfg.get("tests")))
    categories: dict[str, list[str]] = {k: _list(v) or [k] for k, v in (cfg.get("categories") or {}).items()}
    if not categories:
        raise ValueError("safety_coverage needs 'categories'")
    min_cases = int(cfg.get("min_cases", 1))
    min_coverage = float(cfg.get("min_coverage", 1.0))
    counts = {c: 0 for c in categories}
    where: dict[str, list[str]] = {c: [] for c in categories}
    for rel in files:
        for lineno, line in enumerate(repo.read(rel).splitlines(), start=1):
            for cat, keywords in categories.items():
                kw = "|".join(re.escape(k) for k in keywords)
                evidence = re.compile(
                    rf"(def\s+test_\w*({kw})|mark\.({kw})\b|mark\.\w+\(\s*['\"]({kw})|"
                    rf"(category|categories|tags?|labels?)\s*[:=].*\b({kw})\b|"
                    rf"\b(it|test|describe)\(\s*['\"`][^'\"`]*({kw}))",
                    re.I,
                )
                if evidence.search(line):
                    counts[cat] += 1
                    if len(where[cat]) < 3:
                        where[cat].append(f"{rel}:{lineno}")
    covered = [c for c, n in counts.items() if n >= min_cases]
    ratio = len(covered) / len(categories)
    findings = [Finding(f"category '{c}' has {counts[c]} tagged tests (needs {min_cases})")
                for c in categories if c not in covered]
    status = "pass" if ratio >= min_coverage else "fail"
    summary = f"{len(covered)}/{len(categories)} safety categories covered ({ratio:.0%}, needs {min_coverage:.0%})"
    if not files:
        summary += "; no test files matched"
    return status, summary, findings, {"counts": counts, "examples": where, "files_scanned": len(files)}


def _sections(text: str) -> list[str]:
    return [m.group(1).strip().lower() for m in re.finditer(r"^#{1,6}\s+(.+?)\s*#*\s*$", text, re.M)]


@control("required_docs")
def required_docs(cfg: dict[str, Any], repo: Repo):
    """Documents that must exist, with required headings and a minimum amount of real content."""
    findings: list[Finding] = []
    checked = []
    for doc in _list(cfg.get("files")):
        doc = {"path": doc} if isinstance(doc, str) else doc
        path = doc["path"]
        checked.append(path)
        if not repo.exists(path):
            findings.append(Finding(f"{path} is missing", path))
            continue
        text = repo.read(path)
        heads = _sections(text)
        for needed in _list(doc.get("sections")):
            if not any(str(needed).lower() in h for h in heads):
                findings.append(Finding(f"{path} has no '{needed}' section", path))
        placeholder = re.search(r"\b(TODO|TBD|lorem ipsum|fill (this )?in)\b", text, re.I)
        if placeholder:
            line = text[: placeholder.start()].count("\n") + 1
            findings.append(Finding(f"{path} still has placeholder text '{placeholder.group(0)}'", path, line))
        min_words = int(doc.get("min_words", 0))
        if min_words and len(text.split()) < min_words:
            findings.append(Finding(f"{path} has {len(text.split())} words (needs {min_words})", path))
    status = "fail" if findings else "pass"
    return status, f"{_n(len(checked), 'document')} checked, {_n(len(findings), 'problem')}", findings, {"documents": checked}


@control("disclosure")
def disclosure(cfg: dict[str, Any], repo: Repo):
    """Files that produce AI output for users must carry a disclosure marker."""
    triggers = _list(cfg.get("when_contains"))
    markers = _list(cfg.get("must_contain_any"))
    if not markers:
        raise ValueError("disclosure needs 'must_contain_any'")
    in_scope, findings = [], []
    for rel in repo.glob(_list(cfg.get("files"))):
        text = repo.read(rel)
        if triggers and not any(t in text for t in triggers):
            continue
        in_scope.append(rel)
        if not any(m.lower() in text.lower() for m in markers):
            findings.append(Finding(f"{rel} shows AI output with no disclosure ({' / '.join(markers)})", rel))
    status = "fail" if findings else "pass"
    return status, f"{_n(len(in_scope), 'AI-output file')}, {len(findings)} without disclosure", findings, \
        {"files_in_scope": in_scope}


@control("approval_gate")
def approval_gate(cfg: dict[str, Any], repo: Repo):
    """Changes to sensitive paths need a label, or CODEOWNERS coverage when or_codeowners is set."""
    paths = _list(cfg.get("paths"))
    changed = repo.changed_files()
    if changed is None:
        return "skip", "not a pull request (no changed files); gate not evaluated", [], {}
    touched = [f for f in changed if matches(f, paths)]
    if not touched:
        return "pass", "no sensitive paths changed", [], {"sensitive_changes": []}
    label = cfg.get("require_label")
    labels = repo.labels()
    if label and label in labels:
        return "pass", f"{_n(len(touched), 'sensitive file')} changed; approved with label '{label}'", [], \
            {"sensitive_changes": touched, "approved_by_label": label}
    findings: list[Finding] = []
    if cfg.get("or_codeowners"):
        owners = repo.codeowners()
        uncovered = [f for f in touched if not any(codeowner_pattern_matches(p, f) and o for p, o in owners)]
        if not uncovered:
            return "pass", f"{_n(len(touched), 'sensitive file')} changed; all covered by CODEOWNERS review", [], \
                {"sensitive_changes": touched, "approved_by": "codeowners"}
        touched = uncovered
    need = f"label '{label}'" if label else "an approval"
    if cfg.get("or_codeowners"):
        need += " or a CODEOWNERS entry"
    findings = [Finding(f"{f} changed without {need}", f) for f in touched]
    return "fail", f"{_n(len(touched), 'sensitive file')} changed without approval", findings, \
        {"sensitive_changes": touched, "labels": labels}


def _get(obj: Any, dotted: str) -> Any:
    for part in dotted.split("."):
        if not isinstance(obj, dict) or part not in obj:
            return None
        obj = obj[part]
    return obj


@control("eval_thresholds")
def eval_thresholds(cfg: dict[str, Any], repo: Repo):
    """Metrics in an eval results JSON must meet min/max limits; optionally the results must be recent."""
    path = cfg.get("file")
    if not path or not repo.exists(path):
        return "fail", f"eval results {path} not found", [Finding(f"{path} is missing", path or "")], {}
    try:
        data = json.loads(repo.read(path))
    except json.JSONDecodeError as exc:
        return "fail", f"{path} is not valid JSON", [Finding(str(exc), path)], {}
    findings: list[Finding] = []
    values: dict[str, Any] = {}
    for name, limits in (cfg.get("metrics") or {}).items():
        value = _get(data, name)
        if value is None:
            value = _get(data.get("metrics", {}) if isinstance(data, dict) else {}, name)
        values[name] = value
        if not isinstance(value, (int, float)):
            findings.append(Finding(f"metric '{name}' not found in {path}", path))
            continue
        if "min" in limits and value < float(limits["min"]):
            findings.append(Finding(f"{name} = {value} is below {limits['min']}", path))
        if "max" in limits and value > float(limits["max"]):
            findings.append(Finding(f"{name} = {value} is above {limits['max']}", path))
    max_age = cfg.get("max_age_days")
    if max_age is not None:
        stamp = _get(data, str(cfg.get("timestamp_field", "generated_at")))
        try:
            when = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - when).days
            if age > int(max_age):
                findings.append(Finding(f"results are {age} days old (max {max_age})", path))
        except (TypeError, ValueError):
            findings.append(Finding(f"no valid '{cfg.get('timestamp_field', 'generated_at')}' timestamp", path))
    status = "fail" if findings else "pass"
    return status, f"{_n(len(values), 'metric')} checked in {path}, {len(findings)} out of policy", findings, \
        {"values": values}


@control("model_allowlist")
def model_allowlist(cfg: dict[str, Any], repo: Repo):
    """Model ids referenced in code must be on the approved list."""
    pattern = re.compile(cfg.get("pattern") or r"\b((?:claude|gpt|gemini|llama|mistral|o\d)[-.\w]*\d[-.\w]*)\b")
    allow = set(_list(cfg.get("allow")))
    findings, seen = [], {}
    for rel in repo.glob(_list(cfg.get("files"))):
        for lineno, line in enumerate(repo.read(rel).splitlines(), start=1):
            for m in pattern.finditer(line):
                model = m.group(1) if m.groups() else m.group(0)
                seen.setdefault(model, f"{rel}:{lineno}")
                if model not in allow:
                    findings.append(Finding(f"model '{model}' is not on the approved list", rel, lineno))
    status = "fail" if findings else "pass"
    return status, f"{_n(len(seen), 'model id')} found, {len({f.message for f in findings})} not approved", findings, \
        {"models": seen}


@control("forbidden_patterns")
def forbidden_patterns(cfg: dict[str, Any], repo: Repo):
    """Code patterns that must not appear (e.g. disabled TLS checks, raw prompt logging)."""
    rules = [(re.compile(r["regex"]), r.get("message", r["regex"])) for r in _list(cfg.get("patterns"))]
    findings = []
    files = repo.glob(_list(cfg.get("files")))
    for rel in files:
        for lineno, line in enumerate(repo.read(rel).splitlines(), start=1):
            for rx, message in rules:
                if rx.search(line):
                    findings.append(Finding(message, rel, lineno))
    status = "fail" if findings else "pass"
    return status, f"{_n(len(files), 'file')} scanned, {_n(len(findings), 'match').replace('matchs', 'matches')}", findings, {}
