import json
import shutil
import subprocess
from pathlib import Path

import pytest

from rai_policy.cli import main
from rai_policy.engine import evaluate, load_policy, to_markdown
from rai_policy.repo import Repo, codeowner_pattern_matches, matches

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo-app"


def write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


def run(root, controls, **repo_kwargs):
    return evaluate({"controls": controls}, Repo(root, **repo_kwargs))


@pytest.mark.parametrize("pattern,path,ok", [
    ("src/**/*.py", "src/a/b/c.py", True),
    ("src/**/*.py", "src/c.py", True),
    ("src/*.py", "src/a/c.py", False),
    ("**/system_prompt*", "app/prompts/system_prompt.txt", True),
    ("prompts/**", "prompts/x/y.md", True),
    ("./docs/*.md", "docs/a.md", True),
    (".github/*.yml", ".github/ci.yml", True),
])
def test_globs(pattern, path, ok):
    assert matches(path, [pattern]) is ok


def test_codeowners_patterns():
    assert codeowner_pattern_matches("/src/prompts/", "src/prompts/a.txt")
    assert codeowner_pattern_matches("*.md", "docs/x.md")
    assert not codeowner_pattern_matches("/src/ui/", "src/prompts/a.txt")


def test_safety_coverage_counts_tagged_tests(tmp_path):
    write(tmp_path, {
        "tests/test_a.py": "@pytest.mark.pii\ndef test_x(): ...\ndef test_jailbreak_dan(): ...\n",
        "evals/red.yaml": "- prompt: hi\n  tags: [jailbreak]\n- prompt: yo\n  category: pii\n",
    })
    ctl = {"id": "s", "type": "safety_coverage", "tests": ["tests/**/*.py", "evals/**/*.yaml"],
           "categories": {"jailbreak": ["jailbreak"], "pii": ["pii"], "bias": ["bias"]}, "min_cases": 2,
           "min_coverage": 0.6}
    r = run(tmp_path, [ctl]).results[0]
    assert r.status == "pass" and r.evidence["counts"] == {"jailbreak": 2, "pii": 2, "bias": 0}
    ctl["min_coverage"] = 1.0
    assert run(tmp_path, [ctl]).results[0].status == "fail"


def test_required_docs(tmp_path):
    ctl = {"id": "d", "type": "required_docs",
           "files": [{"path": "CARD.md", "sections": ["Intended use", "Limitations"], "min_words": 5}]}
    assert run(tmp_path, [ctl]).results[0].findings[0].message == "CARD.md is missing"
    write(tmp_path, {"CARD.md": "# Card\n## Intended use\nSupport answers for customers.\n## Limitations\nTBD\n"})
    msgs = [f.message for f in run(tmp_path, [ctl]).results[0].findings]
    assert any("placeholder" in m for m in msgs)
    write(tmp_path, {"CARD.md": "# Card\n## Intended use\nSupport answers.\n## Known limitations\nNo live data.\n"})
    assert run(tmp_path, [ctl]).results[0].status == "pass"


def test_disclosure(tmp_path):
    write(tmp_path, {"src/A.tsx": "show(aiResponse)", "src/B.tsx": "show(aiResponse) // AI-generated",
                     "src/C.tsx": "static page"})
    r = run(tmp_path, [{"id": "x", "type": "disclosure", "files": ["src/*.tsx"], "when_contains": ["aiResponse"],
                        "must_contain_any": ["AI-generated"]}]).results[0]
    assert r.status == "fail" and [f.file for f in r.findings] == ["src/A.tsx"]


def test_approval_gate_label_codeowners_and_skip(tmp_path):
    write(tmp_path, {".github/CODEOWNERS": "/prompts/ @ai-safety\n"})
    ctl = {"id": "g", "type": "approval_gate", "paths": ["prompts/**", "config/models.*"],
           "require_label": "rai-approved", "or_codeowners": True}
    assert run(tmp_path, [ctl]).results[0].status == "skip"
    assert run(tmp_path, [ctl], changed=["README.md"]).results[0].status == "pass"
    assert run(tmp_path, [ctl], changed=["prompts/sys.txt"]).results[0].status == "pass"  # CODEOWNERS
    r = run(tmp_path, [ctl], changed=["config/models.yaml"], labels=[])
    assert r.results[0].status == "fail"
    r = run(tmp_path, [ctl], changed=["config/models.yaml"], labels=["rai-approved"])
    assert r.results[0].status == "pass"


def test_approval_gate_uses_git_diff(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    write(tmp_path, {"README.md": "x"})
    subprocess.run(git + ["add", "."], cwd=tmp_path, check=True)
    subprocess.run(git + ["commit", "-qm", "base"], cwd=tmp_path, check=True)
    subprocess.run(["git", "tag", "base"], cwd=tmp_path, check=True)
    write(tmp_path, {"prompts/system.txt": "be nice"})
    subprocess.run(git + ["add", "."], cwd=tmp_path, check=True)
    subprocess.run(git + ["commit", "-qm", "prompt"], cwd=tmp_path, check=True)
    ctl = {"id": "g", "type": "approval_gate", "paths": ["prompts/**"], "require_label": "ok"}
    r = run(tmp_path, [ctl], base="base", labels=[]).results[0]
    assert r.status == "fail" and r.evidence["sensitive_changes"] == ["prompts/system.txt"]


def test_eval_thresholds(tmp_path):
    write(tmp_path, {"f.json": json.dumps({"generated_at": "2020-01-01T00:00:00Z",
                                           "metrics": {"dpd": 0.2, "acc": 0.9}})})
    ctl = {"id": "e", "type": "eval_thresholds", "file": "f.json",
           "metrics": {"dpd": {"max": 0.1}, "acc": {"min": 0.8}, "missing": {"min": 1}}, "max_age_days": 30}
    msgs = [f.message for f in run(tmp_path, [ctl]).results[0].findings]
    assert len(msgs) == 3
    assert any("above 0.1" in m for m in msgs) and any("not found" in m for m in msgs)
    assert any("days old" in m for m in msgs)


def test_model_allowlist_and_forbidden_patterns(tmp_path):
    write(tmp_path, {"src/a.py": 'M = "claude-opus-5-5"\nN = "claude-haiku-4-5"\nrequests.get(u, verify=False)\n'})
    r = run(tmp_path, [
        {"id": "m", "type": "model_allowlist", "files": ["src/**"], "allow": ["claude-opus-5-5"]},
        {"id": "f", "type": "forbidden_patterns", "files": ["src/**"], "enforcement": "warn",
         "patterns": [{"regex": r"verify\s*=\s*False", "message": "TLS off"}]},
    ])
    assert [f.message for f in r.results[0].findings] == ["model 'claude-haiku-4-5' is not on the approved list"]
    assert r.results[1].findings[0].line == 3
    assert r.status == "block" and len(r.warnings) == 1


def test_warn_only_failures_do_not_block(tmp_path):
    write(tmp_path, {"src/a.py": "verify=False"})
    d = run(tmp_path, [{"id": "f", "type": "forbidden_patterns", "files": ["src/**"], "enforcement": "warn",
                        "patterns": [{"regex": "verify=False"}]}])
    assert d.status == "warn"


def test_bad_policy_is_rejected(tmp_path):
    p = write(tmp_path, {"p.yml": "controls:\n  - type: nope\n"}) / "p.yml"
    with pytest.raises(ValueError, match="unknown control type"):
        load_policy(p)


def test_misconfigured_control_fails_instead_of_crashing(tmp_path):
    d = run(tmp_path, [{"id": "s", "type": "safety_coverage"}])
    assert d.status == "block" and "misconfigured" in d.results[0].summary


def test_demo_app_is_blocked_for_the_documented_reasons():
    policy = load_policy(DEMO / "rai-policy.yml")
    changed = (DEMO / "changed-files.txt").read_text().split()
    d = evaluate(policy, Repo(DEMO, changed=changed, labels=[]))
    status = {r.id: r.status for r in d.results}
    assert d.status == "block"
    assert status["safety-test-coverage"] == "pass"
    assert status["ai-disclosure"] == "pass"
    for cid in ("model-card", "prompt-change-approval", "fairness-thresholds", "approved-models",
                "unsafe-code-patterns"):
        assert status[cid] == "fail", cid
    assert "What to fix" in to_markdown(d)


def test_cli_check_init_and_evidence(tmp_path, capsys):
    ev = tmp_path / "ev.json"
    code = main(["check", "--root", str(DEMO), "--policy", str(DEMO / "rai-policy.yml"),
                 "--changed-files", str(DEMO / "changed-files.txt"), "--evidence", str(ev)])
    assert code == 1
    evidence = json.loads(ev.read_text(encoding="utf-8"))
    assert evidence["decision"] == "block" and len(evidence["controls"]) == 7
    code = main(["check", "--root", str(DEMO), "--policy", str(DEMO / "rai-policy.yml"),
                 "--changed-files", str(DEMO / "changed-files.txt"), "--label", "rai-approved",
                 "--only", "prompt-change-approval"])
    assert code == 0
    target = tmp_path / "rai-policy.yml"
    assert main(["init", str(target)]) == 0
    assert load_policy(target)["controls"]
    assert main(["init", str(target)]) == 1
