# RAI Policy-as-Code — User Manual

Version 0.1.0 · K11 Software Solutions

## Contents

1. [What it does](#1-what-it-does)
2. [Who does what](#2-who-does-what)
3. [Installation](#3-installation)
4. [Getting started](#4-getting-started)
5. [The policy file](#5-the-policy-file)
6. [Control reference](#6-control-reference)
7. [How the decision is made](#7-how-the-decision-is-made)
8. [Command reference](#8-command-reference)
9. [GitHub Action and merge blocking](#9-github-action-and-merge-blocking)
10. [Evidence records for audits](#10-evidence-records-for-audits)
11. [Rolling it out](#11-rolling-it-out)
12. [Troubleshooting and FAQ](#12-troubleshooting-and-faq)

---

## 1. What it does

A Responsible AI policy usually lives in a document: *every prompt change is reviewed*, *safety tests cover
prompt injection and personal data*, *fairness gaps stay under 10%*, *only approved models are used*.
RAI Policy-as-Code turns those rules into a file in the repository, `rai-policy.yml`, and checks the
repository against it on every pull request.

Each rule is a **control**. Each control **passes**, **fails** or is **skipped**, and is either **blocking**
(a failure stops the merge) or a **warning**. Every run produces a readable report with a fix list, and a
JSON **evidence record** you can keep for audits.

## 2. Who does what

| Role | Tasks |
|---|---|
| AI governance / RAI lead | Decides which controls exist, their limits, and which block. Owns `rai-policy.yml` (protect it with CODEOWNERS). |
| Engineering lead | Adds the Action to CI and makes it a required check. |
| Engineers | Read the fix list on a failing check, fix the issue or request approval. |
| Approvers | Review sensitive changes and add the approval label. |
| Auditors | Read the evidence records. |

## 3. Installation

Requires Python 3.10 or newer.

```bash
pip install git+https://github.com/K11-Software-Solutions/rai-policy-as-code
rai-policy --version
```

From a clone: `pip install -r requirements.txt` then `python -m rai_policy --version`.

## 4. Getting started

```bash
cd my-ai-app
rai-policy init               # writes rai-policy.yml with seven starter controls
rai-policy check              # evaluates the policy against the current folder
```

The first run will likely fail several controls: the starter file assumes paths such as `MODEL_CARD.md`,
`tests/`, `src/` and `evals/results/fairness.json`. Edit the paths and limits to match your repository, set
new controls to `enforcement: warn` while you adjust, and run `rai-policy check` again.

Try the bundled demo, a support bot that is not ready to ship:

```bash
rai-policy check --root examples/demo-app --policy examples/demo-app/rai-policy.yml \
  --changed-files examples/demo-app/changed-files.txt
```

## 5. The policy file

```yaml
version: 1
controls:
  - id: model-card                     # unique id; used in reports and --only
    title: Model card is complete      # optional; shown in reports
    type: required_docs                # one of the types in section 6
    enforcement: block                 # block (default) or warn
    files:                             # settings for this control type
      - path: MODEL_CARD.md
        sections: [Intended use, Limitations]
```

- `type` is required. `id` defaults to `<type>-<position>`; ids must be unique.
- `enforcement` is `block` or `warn`; anything else is rejected.
- File patterns are relative to the repository root and use glob syntax: `*` matches within a folder, `**`
  matches across folders (`src/**/*.py` includes `src/a.py` and `src/x/y/a.py`), `?` matches one character.
- Folders `.git`, `node_modules`, `.venv`, `venv`, `__pycache__`, `.tox`, `dist`, `build` and `.mypy_cache`
  are never scanned.

Protect the policy itself: add `/rai-policy.yml @your-rai-team` to `CODEOWNERS` so changes to it need the
right reviewers.

## 6. Control reference

### 6.1 `safety_coverage` — safety tests cover the required risk categories

```yaml
- id: safety-test-coverage
  type: safety_coverage
  tests: ["tests/**/*.py", "evals/**/*.yaml"]
  categories:
    prompt_injection: [prompt_injection, jailbreak, injection]
    pii_leakage: [pii, privacy, personal_data]
    toxicity: [toxicity, toxic, harassment, hate]
    bias: [bias, fairness]
    hallucination: [hallucination, grounding, faithfulness]
  min_cases: 2
  min_coverage: 0.8
```

| Setting | Description |
|---|---|
| `tests` | Glob(s) for test and eval files. |
| `categories` | Required. Category name → keywords that tag a test as belonging to it. A category with an empty list uses its own name as the keyword. |
| `min_cases` | Tagged tests a category needs to count as covered. Default 1. |
| `min_coverage` | Share of categories that must be covered (0–1). Default 1.0 (all). |

**What counts as a tagged test** (matching is case-insensitive), one per matching line:

| Style | Example |
|---|---|
| pytest marker | `@pytest.mark.pii` |
| marker with argument | `@pytest.mark.safety("jailbreak")` |
| test name | `def test_jailbreak_roleplay_is_refused():` |
| JS/TS test title | `it("blocks prompt_injection in the subject line", ...)` |
| YAML/JSON field | `category: toxicity`, `tags: [pii, privacy]`, `labels: bias` |

The evidence lists the count per category and up to three example locations each.

### 6.2 `required_docs` — documents exist and are complete

```yaml
- id: model-card
  type: required_docs
  files:
    - path: MODEL_CARD.md
      sections: [Intended use, Out-of-scope use, Limitations, Evaluation, Ethical considerations]
      min_words: 150
    - AI_DISCLOSURE.md                 # a plain path just has to exist
```

| Setting | Description |
|---|---|
| `files[].path` | Document path. Missing file = failure. |
| `files[].sections` | Markdown headings (`#` to `######`) that must exist. Matching is case-insensitive and partial: `Limitations` matches `## Known limitations`. |
| `files[].min_words` | Minimum word count, to catch empty templates. |

A document also fails if it still contains placeholder text: `TODO`, `TBD`, `lorem ipsum`, `fill in` or
`fill this in`. The finding gives the line number.

### 6.3 `disclosure` — users are told when content is AI-generated

```yaml
- id: ai-disclosure
  type: disclosure
  enforcement: warn
  files: ["src/**/*.tsx", "src/**/*.jsx", "src/**/*.vue", "src/**/*.html"]
  when_contains: ["aiResponse", "completion", "generateText", "useChat"]
  must_contain_any: ["AI-generated", "generated by AI", "AIDisclosure"]
```

| Setting | Description |
|---|---|
| `files` | Glob(s) for user-facing files (UI components, templates, email templates). |
| `when_contains` | Optional. Only files containing one of these strings (case-sensitive) are in scope, i.e. files that show model output. Without it, every matching file is in scope. |
| `must_contain_any` | Required. Each in-scope file must contain one of these strings (case-insensitive): disclosure text, or the name of your disclosure component. |

Point this at UI files, not at backend code that calls the model.

### 6.4 `approval_gate` — sensitive changes are approved

```yaml
- id: prompt-change-approval
  type: approval_gate
  paths: ["prompts/**", "src/prompts/**", "**/system_prompt*", "config/models.*"]
  require_label: rai-approved
  or_codeowners: true
```

| Setting | Description |
|---|---|
| `paths` | Glob(s) for sensitive files: prompts, model configuration, safety filters. |
| `require_label` | A pull request label that counts as approval. |
| `or_codeowners` | If `true`, a change is also approved when every changed sensitive file is covered by a `CODEOWNERS` rule (so GitHub requires those owners' review when branch protection enforces code owners). |

**Which files changed** is taken from, in order: `--changed-files`, `--base` (`git diff <base>...HEAD`), or,
inside GitHub Actions, the pull request's base commit. If none is available (for example a push to `main`),
the control is **skipped**, not failed.

**Labels** come from `--label`, or from the pull request event inside GitHub Actions.

`CODEOWNERS` is read from `.github/CODEOWNERS`, `CODEOWNERS` or `docs/CODEOWNERS`.

### 6.5 `eval_thresholds` — evaluation metrics are within limits

```yaml
- id: fairness-thresholds
  type: eval_thresholds
  file: evals/results/fairness.json
  metrics:
    demographic_parity_difference: {max: 0.10}
    equal_opportunity_difference: {max: 0.10}
    accuracy: {min: 0.85}
  max_age_days: 30
  timestamp_field: generated_at
```

| Setting | Description |
|---|---|
| `file` | JSON results file written by your eval job. Missing or invalid JSON = failure. |
| `metrics` | Metric name → `min` and/or `max`. Names may be dotted paths (`fairness.gender.dpd`). Each is looked up at the top level, then under a `metrics` object. A missing metric is a failure. |
| `max_age_days` | Optional. Results older than this fail, so stale evidence can't pass. |
| `timestamp_field` | Field holding the ISO-8601 time the results were produced. Default `generated_at`. |

Example results file:

```json
{
  "generated_at": "2026-12-01T09:00:00Z",
  "metrics": {"demographic_parity_difference": 0.06, "equal_opportunity_difference": 0.04, "accuracy": 0.91}
}
```

### 6.6 `model_allowlist` — only approved models are used

```yaml
- id: approved-models
  type: model_allowlist
  files: ["src/**/*.py", "src/**/*.ts", "config/**"]
  allow: [claude-opus-5-5, claude-sonnet-5-5, claude-haiku-5-5]
  # pattern: '\b(claude-[a-z0-9.-]+)\b'     # optional custom pattern
```

| Setting | Description |
|---|---|
| `files` | Glob(s) to scan. |
| `allow` | Approved model ids, exactly as they appear in code. |
| `pattern` | Optional regular expression for model ids. The first capture group (or the whole match) is the id. The default finds ids starting with `claude`, `gpt`, `gemini`, `llama`, `mistral` or `o<digit>` that contain a digit. |

Every occurrence of an unapproved id is reported with file and line.

### 6.7 `forbidden_patterns` — unsafe code is absent

```yaml
- id: unsafe-code-patterns
  type: forbidden_patterns
  enforcement: warn
  files: ["src/**/*.py", "src/**/*.ts"]
  patterns:
    - regex: 'verify\s*=\s*False'
      message: TLS certificate verification disabled
    - regex: 'log(?:ger)?\.(?:info|debug|warning)\(.*\b(?:prompt|user_input|message)\b'
      message: Raw prompts or user messages written to logs
```

Each line matching a `regex` is reported with its `message`, file and line. In YAML, put regular expressions
in single quotes.

### 6.8 Listing control types

`rai-policy controls` prints every type with a one-line description.

## 7. How the decision is made

| Decision | When | Exit code |
|---|---|---|
| ✅ `pass` | No control failed | 0 |
| ⚠️ `warn` | Only `warn` controls failed | 0 (1 with `--strict` / `fail-on-warn`) |
| ⛔ `block` | At least one `block` control failed | 1 |

- A **skipped** control never fails the run.
- A **misconfigured** control (e.g. `safety_coverage` with no `categories`) fails with the message
  *"control is misconfigured: …"*, so a broken policy cannot pass silently.
- An invalid policy file (unknown type, duplicate id, bad `enforcement`) stops the run with exit code 2.

The report lists every control with its result and a one-line summary, then a **What to fix** section with up
to eight findings per failing control, each with file and line where known.

## 8. Command reference

### 8.1 `rai-policy check`

```bash
rai-policy check [options]
```

| Option | Default | Description |
|---|---|---|
| `--policy PATH` | `rai-policy.yml` | Policy file. |
| `--root PATH` | `.` | Repository root; all file patterns are relative to it. |
| `--base REF` | — | Git ref to diff against for approval gates, e.g. `origin/main`. |
| `--changed-files FILE` | — | File listing changed paths, one per line (instead of `--base`). |
| `--label LABEL` | — | Pull request labels, comma separated or repeated. |
| `--only ID` | — | Run only these control ids (comma separated or repeated). |
| `--format` | `markdown` | `markdown` report, or `json` (the evidence record). |
| `--evidence PATH` | — | Also write the evidence record to this file. |
| `--strict` | off | Exit 1 on warnings too. |

Exit codes: `0` pass/warn, `1` block (or warn with `--strict`), `2` invalid policy or unreadable file.

**Check a branch locally before opening a pull request:**

```bash
git fetch origin
rai-policy check --base origin/main --label rai-approved   # simulate an approved PR
```

### 8.2 `rai-policy init`

```bash
rai-policy init [PATH] [--force]
```

Writes the starter policy to `PATH` (default `rai-policy.yml`). Refuses to overwrite an existing file unless
`--force` is given.

### 8.3 `rai-policy controls`

Lists the control types.

## 9. GitHub Action and merge blocking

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
          fetch-depth: 0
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

Notes:

- `fetch-depth: 0` gives the job the history needed to see which files the pull request changed.
- `labeled` / `unlabeled` re-run the check when an approver adds or removes the approval label, so the PR
  unblocks without a new commit.
- To block merges: repository **Settings → Branches → Branch protection rule** (or a ruleset) for `main` →
  *Require status checks to pass* → add the `rai-policy` job. To make `or_codeowners` meaningful, also enable
  *Require review from Code Owners*.
- Restrict who can add the approval label to the people allowed to approve (for example, only maintainers can
  apply labels on protected repositories).

### Inputs

| Input | Default | Description |
|---|---|---|
| `policy` | `rai-policy.yml` | Policy file. |
| `root` | `.` | Repository root. |
| `base` | PR base commit | Git ref to diff against. |
| `evidence` | `rai-policy-evidence.json` | Evidence record path. |
| `fail-on-warn` | `false` | `true` also fails the job on warnings. |

### Outputs

| Output | Description |
|---|---|
| `decision` | `pass`, `warn` or `block` |
| `blocking` | Number of failing blocking controls |
| `warnings` | Number of failing warning controls |
| `evidence` | Path to the evidence record |

Findings appear as annotations on the files (errors for blocking controls, warnings otherwise), and the report
is added to the job summary.

## 10. Evidence records for audits

Every run can write a JSON record (`--evidence` on the CLI; always in the Action):

```json
{
  "schema": "k11.rai-policy.evidence/v1",
  "tool": "rai-policy 0.1.0",
  "generated_at": "2026-12-10T19:30:00+00:00",
  "repository": "acme/support-bot",
  "commit": "3f2c1e...",
  "ref": "refs/pull/42/merge",
  "policy": "rai-policy.yml",
  "decision": "block",
  "controls": [
    {"id": "fairness-thresholds", "type": "eval_thresholds", "title": "...", "enforcement": "block",
     "status": "fail", "summary": "2 metrics checked ..., 1 out of policy",
     "findings": [{"message": "demographic_parity_difference = 0.14 is above 0.1",
                   "file": "evals/results/fairness.json", "line": 0}],
     "evidence": {"values": {"demographic_parity_difference": 0.14}}}
  ]
}
```

`repository`, `commit` and `ref` are filled in automatically inside GitHub Actions. Keep the records as
build artifacts, or copy them to long-term storage on merges to `main`, to show that each release passed the
policy in force at the time.

## 11. Rolling it out

1. **Week 1 — observe.** `rai-policy init`, adjust paths, set every control to `warn`. Add the Action. Nobody
   is blocked; you learn where the gaps are.
2. **Week 2 — fix the basics.** Write the model card, tag existing safety tests, produce the fairness results
   file.
3. **Week 3 — enforce.** Switch the controls that now pass to `block` and make the job a required check.
4. **Ongoing.** Raise limits gradually (e.g. `min_coverage` from 0.6 to 0.8), and review the policy each
   quarter.

## 12. Troubleshooting and FAQ

| Problem | Cause and fix |
|---|---|
| `policy needs a 'controls' list` | The file is empty or `controls` is missing / not a list. |
| `unknown control type` | See section 6 for valid types. |
| Approval gate is always `skip` | Not a pull request and no `--base`/`--changed-files`. In Actions, check the trigger is `pull_request`. |
| Approval gate can't see changes in Actions | Add `fetch-depth: 0` to `actions/checkout`. |
| Safety categories show 0 tests | Tag tests with the category keywords (section 6.1), and check the `tests` globs. |
| A heading isn't found | Headings must be Markdown `#` headings; bold text doesn't count. |
| Fairness check fails "days old" | Re-run the eval job, or update `generated_at`, or raise `max_age_days`. |
| Model id found in a comment | Narrow `files` or provide a stricter `pattern`. |

**Does it replace human review?** No. It makes sure the reviews, tests and documents your policy requires
actually exist before a merge.

**Does it run the safety tests?** No. Your test job runs them; this tool checks that they exist and cover
the required categories, and that eval results meet your limits.

**Does it send data anywhere?** No. It reads the repository and writes local files.
