"""GitHub Action entry point. Reads INPUT_* env vars set by action.yml."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .engine import evaluate, load_policy, to_markdown
from .repo import Repo


def _env(name: str, default: str = "") -> str:
    return os.environ.get(f"INPUT_{name}", default).strip()


def _set_output(name: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{name}={value}\n")


def main() -> int:
    policy_path = _env("POLICY", "rai-policy.yml")
    root = _env("ROOT", ".")
    decision = evaluate(load_policy(policy_path), Repo(root, base=_env("BASE") or None), Path(policy_path).name)
    md = to_markdown(decision)
    evidence_path = Path(_env("EVIDENCE", "rai-policy-evidence.json"))
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps(decision.to_evidence(), indent=2), encoding="utf-8")

    for r in decision.results:
        if r.status != "fail":
            continue
        kind = "error" if r.enforcement == "block" else "warning"
        for f in r.findings[:20]:
            props = []
            if f.file:
                props.append(f"file={Path(root, f.file).as_posix()}")
                if f.line:
                    props.append(f"line={f.line}")
            props.append(f"title={r.title}")
            print(f"::{kind} {','.join(props)}::{f.message}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(md)
    print(md)
    _set_output("decision", decision.status)
    _set_output("blocking", str(len(decision.blocking)))
    _set_output("warnings", str(len(decision.warnings)))
    _set_output("evidence", str(evidence_path))
    if decision.status == "block":
        return 1
    if decision.status == "warn" and _env("FAIL_ON_WARN", "false").lower() == "true":
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as exc:
        print(f"::error::rai-policy: {exc}")
        sys.exit(2)
