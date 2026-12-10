"""Command line: rai-policy check | init | controls"""

from __future__ import annotations

import argparse
import json
import sys
from importlib import resources
from pathlib import Path

from . import __version__
from .controls import CHECKS
from .engine import evaluate, load_policy, to_markdown
from .repo import Repo


def _split(values: list[str] | None) -> list[str] | None:
    if values is None:
        return None
    return [v.strip() for item in values for v in item.split(",") if v.strip()]


def cmd_check(args: argparse.Namespace) -> int:
    policy = load_policy(args.policy)
    changed = None
    if args.changed_files:
        changed = [line.strip() for line in Path(args.changed_files).read_text().splitlines() if line.strip()]
    repo = Repo(args.root, changed=changed, labels=_split(args.label), base=args.base)
    decision = evaluate(policy, repo, Path(args.policy).name, _split(args.only))
    if args.format == "json":
        print(json.dumps(decision.to_evidence(), indent=2))
    else:
        print(to_markdown(decision))
    if args.evidence:
        Path(args.evidence).parent.mkdir(parents=True, exist_ok=True)
        Path(args.evidence).write_text(json.dumps(decision.to_evidence(), indent=2), encoding="utf-8")
    if decision.status == "block" or (decision.status == "warn" and args.strict):
        return 1
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    target = Path(args.path)
    if target.exists() and not args.force:
        print(f"{target} already exists (use --force to overwrite)", file=sys.stderr)
        return 1
    starter = resources.files("rai_policy").joinpath("starter-policy.yml").read_text(encoding="utf-8")
    target.write_text(starter, encoding="utf-8")
    print(f"wrote {target}; edit the paths to match your repo, then run: rai-policy check")
    return 0


def cmd_controls(_: argparse.Namespace) -> int:
    for name, fn in CHECKS.items():
        print(f"{name:<20} {(fn.__doc__ or '').strip()}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="rai-policy", description="Responsible AI policy checks you can run in CI.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("check", help="evaluate the policy against the repository")
    c.add_argument("--policy", default="rai-policy.yml")
    c.add_argument("--root", default=".", help="repository root")
    c.add_argument("--base", help="git ref to diff against for approval gates (e.g. origin/main)")
    c.add_argument("--changed-files", help="file listing changed paths, one per line (instead of --base)")
    c.add_argument("--label", action="append", help="pull request label(s), comma separated or repeated")
    c.add_argument("--only", action="append", help="run only these control ids")
    c.add_argument("--format", choices=["markdown", "json"], default="markdown")
    c.add_argument("--evidence", help="write the JSON audit record to this path")
    c.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    c.set_defaults(func=cmd_check)

    i = sub.add_parser("init", help="write a starter rai-policy.yml")
    i.add_argument("path", nargs="?", default="rai-policy.yml")
    i.add_argument("--force", action="store_true")
    i.set_defaults(func=cmd_init)

    sub.add_parser("controls", help="list control types").set_defaults(func=cmd_controls)
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError) as exc:
        print(f"rai-policy: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
