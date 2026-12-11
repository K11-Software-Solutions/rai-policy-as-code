# RAI Policy-as-Code

K11 Software Solutions engine that turns a Responsible AI policy document into checks that run on every pull
request, and can block the merge.

[![Release](https://img.shields.io/github/v/release/K11-Software-Solutions/rai-policy-as-code)](https://github.com/K11-Software-Solutions/rai-policy-as-code/releases)
[![CI](https://github.com/K11-Software-Solutions/rai-policy-as-code/actions/workflows/ci.yml/badge.svg)](https://github.com/K11-Software-Solutions/rai-policy-as-code/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/K11-Software-Solutions/rai-policy-as-code)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

## The problem

Most Responsible AI policies live in a PDF. They say things like *"every model change is reviewed"*,
*"safety tests cover prompt injection and PII"*, *"fairness gaps stay under 10%"*. Nothing checks them,
so they hold until the week before an audit.

RAI Policy-as-Code puts the policy in the repo as `rai-policy.yml`, checks it in CI, and writes a JSON evidence
record for every run. Leadership gets a policy that is actually enforced; engineers get a failing check that
says exactly what to fix.

## What it looks like

The [demo app](examples/demo-app) is a support bot that is not ready to ship:

```text
$ rai-policy check --root examples/demo-app --policy examples/demo-app/rai-policy.yml \
    --changed-files examples/demo-app/changed-files.txt
```

> ## Responsible AI policy: ⛔ BLOCKED
> 2/7 controls pass · 4 blocking · 1 warning

| Control | Enforcement | Result | Summary |
|---|---|---|---|
| Safety tests cover the required risk categories | block | ✅ pass | 4/5 safety categories covered (80%, needs 80%) |
| Model card is complete | block | ❌ fail | 1 document checked, 4 problems |
| Users are told when content is AI-generated | warn | ✅ pass | 1 AI-output file, 0 without disclosure |
| Prompt and model changes are approved | block | ❌ fail | 1 sensitive file changed without approval |
| Fairness metrics are inside policy limits | block | ❌ fail | 2 metrics checked, 1 out of policy |
| Only approved models are used | block | ❌ fail | 1 model id found, 1 not approved |
| No unsafe handling of model traffic | warn | ❌ fail | 1 file scanned, 1 match |

followed by a fix list:

- `MODEL_CARD.md` has no 'Ethical considerations' section; still has placeholder text 'TODO' (line 10)
- `src/prompts/system_prompt.txt` changed without label 'rai-approved' or a CODEOWNERS entry
- `demographic_parity_difference = 0.14` is above 0.1
- model `claude-sonnet-4-6` is not on the approved list (`src/assistant.py:7`)
- raw user messages written to logs (`src/assistant.py:11`)

## Quickstart (30 minutes to your first enforced policy)

```bash
pip install git+https://github.com/K11-Software-Solutions/rai-policy-as-code
rai-policy init               # writes a starter rai-policy.yml
# edit paths, categories and thresholds to match your repo
rai-policy check --base origin/main
rai-policy check --evidence evidence/rai.json --format json
rai-policy controls           # list control types
```

Start new controls at `enforcement: warn`, watch them for a sprint, then switch to `block`.

## GitHub Action

```yaml
name: Responsible AI policy
on:
  pull_request:
    types: [opened, synchronize, reopened, labeled, unlabeled]

permissions:
  contents: read

jobs:
  rai-policy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0              # approval gates diff against the PR base
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - id: rai
        uses: K11-Software-Solutions/rai-policy-as-code@v0
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: rai-policy-evidence
          path: rai-policy-evidence.json
```

Make the job a required status check in branch protection and a `block` failure stops the merge.
Re-running on `labeled` lets an approver add `rai-approved` and unblock the PR without a new commit.
Findings show up as annotations on the files, and the summary table goes to the job summary.

## Controls

| Type | Checks | Main settings |
|---|---|---|
| `safety_coverage` | Each risk category has enough tagged safety tests | `tests`, `categories`, `min_cases`, `min_coverage` |
| `required_docs` | Documents exist, have required sections, no TODO/TBD, minimum length | `files[].path`, `sections`, `min_words` |
| `disclosure` | Files that show AI output carry a disclosure marker | `files`, `when_contains`, `must_contain_any` |
| `approval_gate` | Changes to sensitive paths have a label or CODEOWNERS coverage | `paths`, `require_label`, `or_codeowners` |
| `eval_thresholds` | Metrics in an eval results JSON are within limits and recent | `file`, `metrics.{name}.min/max`, `max_age_days` |
| `model_allowlist` | Model ids in code are on the approved list | `files`, `allow`, `pattern` |
| `forbidden_patterns` | Unsafe code patterns are absent | `files`, `patterns[].regex/message` |

Every control has an `id`, optional `title`, and `enforcement: block | warn`.

**How safety tests are counted.** A test counts toward a category when it is tagged with one of the category's
keywords: a pytest marker (`@pytest.mark.pii`), a test name (`def test_jailbreak_...`, `it("blocks prompt
injection ...")`), or a `category:` / `tags:` field in an eval YAML (promptfoo, DeepEval, your own).

**Evidence record.** `--evidence` (and the Action) writes `k11.rai-policy.evidence/v1` JSON with the commit,
policy, decision, and each control's result, findings and evidence. Keep these as build artifacts for audits.

## Documentation

The full [user manual](artifacts/doc/USER_MANUAL.md) covers every command, setting and rule, with recipes and troubleshooting.

## Development

```bash
make install
make test
make demo
```

## Related K11 tools

- [PR Risk Radar](https://github.com/K11-Software-Solutions/pr-risk-radar-ai): risk scoring for AI pull requests
- [LLM Eval Drift Watcher](https://github.com/K11-Software-Solutions/llm-eval-drift-watcher): quality drift across releases
- [MCP Trust Scanner](https://github.com/K11-Software-Solutions/mcp-trust-scanner): security scoring for MCP server configs
- [Prompt Regression Studio](https://github.com/K11-Software-Solutions/prompt-regression-studio): replay prompt suites across models

See all five working together on one AI app in the [AI Assurance Demo](https://github.com/K11-Software-Solutions/ai-assurance-demo).

## Support

- Questions and bugs: [GitHub issues](https://github.com/K11-Software-Solutions/rai-policy-as-code/issues) · see [SUPPORT.md](SUPPORT.md)
- Security reports: [SECURITY.md](SECURITY.md)
- Commercial support and onboarding: K11 Software Solutions, [k11softwaresolutions.com](https://k11softwaresolutions.com)

Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md) and the [code of conduct](CODE_OF_CONDUCT.md).
Release history is in [CHANGELOG.md](CHANGELOG.md).

## License

Apache-2.0. Copyright 2026 K11 Software Solutions. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

---

**RAI Policy-as-Code** is a product of [K11 Software Solutions](https://k11softwaresolutions.com).
