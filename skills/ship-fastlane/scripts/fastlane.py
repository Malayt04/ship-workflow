#!/usr/bin/env python3
"""Deterministic fast-lane gate and compact-artifact scaffolder."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

RISKY = re.compile(
    r"(^|/)(migrations?|schema|auth|permission|security|secrets?|credentials?|"
    r"billing|payment|deploy|infra|core)(/|$)|"
    r"\.(sql|pem|key)$",
    re.IGNORECASE,
)


def die(message: str) -> None:
    print(f"INELIGIBLE: {message}", file=sys.stderr)
    raise SystemExit(2)


def git(*args):
    result = subprocess.run(['git', *args], capture_output=True)
    if result.returncode:
        die('unable to inspect Git changes')
    return result.stdout


def cmd_check(args: argparse.Namespace) -> None:
    if git('rev-parse', '--show-prefix').strip():
        die('run at repository root')
    files = set()
    for name in args.files or []:
        p = Path(name)
        if p.is_absolute() or '..' in p.parts:
            die('use repository-relative paths')
        files.add(str(p))
    total = 0
    # Count each layer separately. Cancellation must not hide a large staged patch.
    for opts in (['--cached'], []):
        data = git('diff', *opts, '--no-ext-diff', '--no-renames', '--numstat', '-z')
        for row in data.split(b'\0'):
            if not row:
                continue
            added, removed, raw = row.split(b'\t', 2)
            name = raw.decode(errors='surrogateescape')
            if name.startswith('.agent-work/'):
                continue
            if not added.isdigit() or not removed.isdigit():
                die('binary or unresolved diff')
            files.add(name)
            total += int(added) + int(removed)
    for raw in git('ls-files', '--others', '--exclude-standard', '-z').split(b'\0'):
        if not raw or raw.startswith(b'.agent-work/'):
            continue
        file = Path(raw.decode(errors='surrogateescape'))
        if file.is_symlink() or not file.is_file():
            die('unsupported file type')
        files.add(str(file))
        with file.open('rb') as stream:
            for line in stream:
                if b'\0' in line:
                    die('binary file')
                total += 1
    standard = args.lane == 'standard'
    limit, size = (6, 200) if standard else (2, 40)
    if not files:
        die('no changed files')
    if len(files) > limit:
        die(f'{len(files)} files changed; {args.lane} allows {limit}')
    if total > size:
        die(f'{total} changed lines; {args.lane} allows {size}')
    for name in files:
        p = Path(name)
        if (re.search(r'(^|/)([^/]*(requirements|constraints)[^/]*|cmakelists)\.txt$|(^|/)(requirements|constraints)/', name, re.I) or
                RISKY.search(name) or p.is_symlink() or any(part.startswith('.') for part in p.parts) or
                re.search(r'(^|[._/-])(api|auth|security|permissions?|infra|deploy|billing|schema|secrets?|migrations?|credentials?|payment)([._/-]|$)', name, re.I)):
            die(f'risky path: {name}')
        if not standard and not (p.suffix.lower() in {'.md', '.rst'} or
                                 p.name.lower() in {'readme.txt', 'license.txt', 'changelog.txt'} or
                                 re.search(r'(^|/)(__tests__|tests?|spec)/|(^|/)test_[^/]+\.py$|\.(spec|test)\.[^/]+$', name)):
            die('non-documentation or non-test change requires standard/full review')
    print(f'ELIGIBLE: {len(files)} file(s), {total} changed lines ({args.lane}; scope review still required)')


def cmd_scaffold(args: argparse.Namespace) -> None:
    target = Path(args.work_root) / args.issue / "fastlane.md"
    if target.exists() and not args.force:
        print(f"EXISTS {target}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    sections = [
        ("intake", "Source, one-line change, one acceptance criterion."),
        ("implement", "What changed, and the fast-lane gate result."),
        ("impact", "Files checked; consumers of the changed symbol."),
        ("requirements", "AC → check mapping."),
        ("review", "Formatter/linter/test command and result."),
        ("verify", "Runtime proof command and evidence path."),
        ("handoff", "Status, evidence, NOT pushed."),
    ]
    body = [f"# Fast lane — {args.issue}", ""]
    for name, hint in sections:
        body += [f"## {name}", f"<!-- {hint} -->", ""]
    target.write_text("\n".join(body))
    print(f"WROTE {target}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-root", default=".agent-work")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("check")
    p.add_argument("--files", nargs="*")
    p.add_argument("--lane", choices=("fast", "standard"), default="fast")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("scaffold")
    p.add_argument("issue")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_scaffold)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
