#!/usr/bin/env python3
"""Deterministic state controller for the ship-loop skill.

The agent does the thinking and the editing; this script owns the loop state and
refuses to advance stages or declare readiness unless the evidence exists.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

STAGES = ["intake", "implement", "impact", "requirements", "review", "verify", "handoff"]
REQUIRED_ARTIFACT = {
    "intake": "spec.md",
    "impact": "impact.md",
    "requirements": "traceability.md",
    "review": "review.md",
    "verify": "verification.md",
    "handoff": "handoff.md",
}
GATES = ("review", "verify")
COMPACT_ARTIFACT = "fastlane.md"
COMPACT_SECTIONS = ("intake", "implement", "impact", "requirements", "review", "verify", "handoff")


def stage_artifact(state: dict, work_root: str, issue: str, stage: str) -> Path:
    """Return the artifact that proves a stage is complete."""
    base = Path(work_root) / issue
    if state.get("compact"):
        return base / COMPACT_ARTIFACT
    return base / REQUIRED_ARTIFACT[stage]


def check_artifact(path: Path, stage: str, compact: bool) -> bytes:
    if not path.is_file() or not path.read_text().strip():
        die(f"stage {stage} requires a non-empty artifact: {path}")
    if compact:
        pattern = rf"^##\s+{re.escape(stage)}\b"
        text = re.sub(r'<!--.*?-->', '', path.read_text(), flags=re.S)
        section = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if not section:
            die(f"{path} is missing the '## {stage}' section")
        body = re.split(r'^##\s+', text[section.end():], flags=re.M)[0].strip()
        if not body:
            die(f'empty {stage} section')
        return body.encode()
    return path.read_bytes()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def die(message: str, code: int = 2) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(code)


def state_path(issue: str, root: Path) -> Path:
    return root / issue / "loop-state.json"


def load(state_file: Path) -> dict:
    if not state_file.exists():
        die(f"no loop state at {state_file}; run 'init <issue>' first")
    return json.loads(state_file.read_text())


def save(state_file: Path, state: dict) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(state, indent=2) + "\n")


def record(state: dict, event: str, detail: str = "") -> None:
    state["history"].append({"at": now(), "event": event, "detail": detail})


def mark_timing(state: dict, stage: str) -> None:
    """Record when a stage finished; old states without timings stay readable."""
    state.setdefault("timings", {})[stage] = now()


def has_code_changes(cwd: Path) -> bool:
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=cwd, capture_output=True, text=True, check=False,
        )
    except OSError:
        return False
    if result.returncode != 0:
        return False
    lines = [line for line in result.stdout.splitlines() if ".agent-work/" not in line]
    return bool(lines)


def cmd_init(args: argparse.Namespace) -> None:
    path = state_path(args.issue, Path(args.work_root))
    if path.exists() and not args.force:
        die(f"loop already initialised at {path}; use --force to reset")
    lane = 'fast' if args.compact else args.lane
    if lane == 'fast' and (args.bug or args.require):
        die('use standard or full for behavioral work')
    cap = {'fast': 2, 'standard': 4, 'full': 10}[lane]
    if args.max_iterations is None:
        args.max_iterations = min(cap, 6)
    if not 1 <= args.max_iterations <= cap:
        die('iteration budget outside lane bounds')
    state = {
        'version': 2, 'lane': lane, 'author': args.author, 'bug': args.bug,
        'required': args.require, 'issue': args.issue,
        "created": now(),
        "max_iterations": args.max_iterations,
        "iteration": 1,
        "stage": "intake",
        "status": "RUNNING",
        "compact": lane != "full",
        "gates": {gate: {"passed": False, "detail": ""} for gate in GATES},
        "timings": {},
        "history": [],
    }
    record(state, "init", f"max_iterations={args.max_iterations} compact={args.compact}")
    save(path, state)
    print(f"INIT {args.issue}: stage=intake iteration=1/{args.max_iterations}")


def cmd_status(args: argparse.Namespace) -> None:
    state = load(state_path(args.issue, Path(args.work_root)))
    missing = []
    if state.get("compact"):
        compact_file = Path(args.work_root) / args.issue / COMPACT_ARTIFACT
        text = compact_file.read_text() if compact_file.is_file() else ""
        for section in COMPACT_SECTIONS:
            if not re.search(rf"^##\s+{section}\b", text, re.IGNORECASE | re.MULTILINE):
                missing.append(f"{COMPACT_ARTIFACT}#{section}")
    else:
        for stage, artifact in REQUIRED_ARTIFACT.items():
            if not (Path(args.work_root) / args.issue / artifact).is_file():
                missing.append(artifact)
    print(json.dumps({
        "issue": state["issue"],
        "status": state["status"],
        "stage": state["stage"],
        "iteration": f'{state["iteration"]}/{state["max_iterations"]}',
        "gates": {g: v["passed"] for g, v in state["gates"].items()},
        "missing_artifacts": missing,
        "history_tail": state["history"][-5:],
    }, indent=2))


def cmd_complete(args: argparse.Namespace) -> None:
    path = state_path(args.issue, Path(args.work_root))
    state = load(path)
    if state["status"] != "RUNNING":
        die(f'loop status is {state["status"]}; run resume or escalate to the user')
    stage = args.stage
    if stage != state["stage"]:
        die(f'current stage is {state["stage"]}, not {stage}')
    if stage in GATES:
        die('review and verify require gate, not complete')
    if state.get('version') == 2:
        if stage == 'implement':
            if not has_code_changes(Path.cwd()):
                die('no implementation diff')
            check_lane(state)
            if state['bug']:
                if not state.get('red'):
                    die('record a failing regression with red first')
                proof = execute(state['red'], path.parent / 'evidence/green.log')
                if not proof['passed']:
                    die('regression still failing')
                green = (path.parent / 'evidence/green.log').resolve()
                state['regression_files'][str(green)] = proof['sha256']
                state['regression_files'][str(green)+'.json'] = hashlib.sha256(Path(str(green)+'.json').read_bytes()).hexdigest()
                state['green'] = revision()
        if stage == 'handoff':
            check_current(state)
    artifact = REQUIRED_ARTIFACT.get(stage) if not state.get("compact") else COMPACT_ARTIFACT
    if artifact:
        target = Path(args.artifact) if args.artifact else stage_artifact(state, args.work_root, args.issue, stage)
        check_artifact(target, stage, bool(state.get("compact")))
    elif stage == "implement" and not has_code_changes(Path.cwd()):
        die("stage implement requires at least one code change in the worktree")
    mark_timing(state, stage)
    record(state, f"complete:{stage}", args.note or "")
    if stage == "handoff":
        failed = [g for g in GATES if not state["gates"][g]["passed"]]
        if failed:
            die(f"cannot mark handoff complete with failed gates: {', '.join(failed)}")
        state["status"] = "READY"
        print("READY: all stages complete and gates passed. Run 'handoff' to get the final message.")
    else:
        state["stage"] = STAGES[STAGES.index(stage) + 1]
        print(f'ADVANCE: {stage} complete → {state["stage"]}')
    save(path, state)


def revision():
    """Bind the review to HEAD, both diff layers and non-ignored new files."""
    def git(*args):
        r = subprocess.run(['git', *args], capture_output=True)
        if r.returncode:
            die('Git inspection failed; use the worktree root')
        return r.stdout

    if git('rev-parse', '--show-prefix').strip():
        die('run at repository root')
    digest = hashlib.sha256()
    head = subprocess.run(['git', 'rev-parse', '--verify', 'HEAD'], capture_output=True)
    digest.update(head.stdout)
    for opts in (['--cached'], []):
        digest.update(git('diff', *opts, '--no-ext-diff', '--binary', '--', '.', ':(exclude).agent-work'))
        digest.update(b'\0')
    for raw in git('ls-files', '--others', '--exclude-standard', '-z').split(b'\0'):
        if not raw or raw.startswith(b'.agent-work/'):
            continue
        f = Path(raw.decode(errors='surrogateescape'))
        digest.update(raw + b'\0' + str(f.lstat().st_mode).encode() + b'\0')
        if f.is_symlink():
            digest.update(str(f.readlink()).encode())
        elif f.is_file():
            with f.open('rb') as stream:
                digest.update(hashlib.file_digest(stream, 'sha256').digest())
        else:
            die('unsupported untracked entry')
    return digest.hexdigest()


def check_lane(state):
    if state['lane'] != 'full':
        script = Path(__file__).resolve().parents[2] / 'ship-fastlane/scripts/fastlane.py'
        if subprocess.run([sys.executable, str(script), 'check', '--lane', state['lane']]).returncode:
            die('scope grew; restart in a larger lane')


def execute(command, evidence, structured=False, marker=None):
    argv = shlex.split(command)
    if not argv or Path(argv[0]).name in {'echo','printf','true'}:
        die('use a real check command')
    evidence.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, errors='replace', timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        die(f'check blocked: {exc}')
    text = proc.stdout + '\n' + proc.stderr
    evidence.write_text(text)
    passed = proc.returncode == 0 and (not marker or marker in text)
    if structured:
        try:
            payload = json.loads(proc.stdout)
        except ValueError:
            payload = None
        passed = (passed and isinstance(payload, dict) and payload.get('passed') is True
                  and type(payload.get('failed')) is int and payload['failed'] == 0)
    else:
        clean = re.sub(r'\b0\s+(?:failed|errors?|failures?)\b', '', text, flags=re.I)
        if re.search(r'\b(?:[1-9]\d*\s+(?:failed|errors?|failures?)|traceback|not passed)\b|^\s*(?:FAILED|FAIL|ERROR)\b', clean, re.I | re.M):
            passed = False
    report = dict(argv=argv, exit_code=proc.returncode, passed=passed, at=now(),
                  sha256=hashlib.sha256(evidence.read_bytes()).hexdigest())
    Path(str(evidence)+'.json').write_text(json.dumps(report, indent=2))
    return report


def cmd_red(args):
    path = state_path(args.issue, Path(args.work_root))
    state = load(path)
    if not state.get('bug') or state['stage'] != 'implement' or state['status'] != 'RUNNING':
        die('red requires a running bug at implement')
    output = path.parent / 'evidence/red.log'
    if state.get('red'):
        die('baseline already recorded')
    result = execute(args.run, output)
    if result['exit_code'] != 1 or not args.expect.strip() or args.expect not in output.read_text():
        die('expected regression not demonstrated (require exit 1 and assertion text)')
    state['regression_files'] = {str(output.resolve()): result['sha256'],
                                 str(output.resolve()) + '.json': hashlib.sha256(Path(str(output)+'.json').read_bytes()).hexdigest()}
    state['red'] = args.run
    record(state, 'red', result['sha256'])
    save(path, state)


def check_current(state):
    current = revision()
    for gate in GATES:
        result = state['gates'][gate]
        if not result['passed'] or result.get('revision') != current:
            die('missing or stale proof; fail and rerun')
        if not result.get('note'):
            die('missing gate notes; fail and rerun')
        body = check_artifact(Path(result['note']), gate, state['compact'])
        if hashlib.sha256(body).hexdigest() != result['note_hash']:
            die('gate notes changed; fail and rerun')
        for name, expected in (result['files'] | state.get('regression_files', {})).items():
            f = Path(name)
            if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != expected:
                die('evidence changed; fail and rerun')


def cmd_gate(args):
    path = state_path(args.issue, Path(args.work_root))
    state = load(path)
    gate = args.gate
    if state['status'] != 'RUNNING' or gate != state['stage']:
        die('gate needs a running loop at the matching stage')
    result = dict(passed=False, detail=args.detail or '')
    if args.passed:
        if not args.evidence or not args.run:
            die('--evidence and --run required for a passing gate')
        evidence = Path(args.evidence).expanduser().resolve()
        files = []
        if state.get('version') == 2:
            if not evidence.is_relative_to((path.parent/'evidence').resolve()) and evidence.parent != path.parent.resolve():
                die('save logs under the issue evidence directory')
            receipt = Path(str(evidence) + '.json')
            reserved = {path.resolve(), (path.parent / 'peer.json').resolve()}
            for item in state['gates'].values():
                reserved.update(map(Path, item.get('files', {})))
            reserved.update(map(Path, state.get('regression_files', {})))
            if receipt.is_symlink() or {evidence, receipt} & reserved or evidence.suffix == '.md':
                die('reserved artifact name')
            check_lane(state)
            note = stage_artifact(state, args.work_root, args.issue, gate).absolute()
            body = check_artifact(note, gate, state['compact'])
            result.update(note=str(note), note_hash=hashlib.sha256(body).hexdigest())
            rev = revision()
            if not has_code_changes(Path.cwd()):
                die('missing implementation diff')
            if state.get('bug') and state.get('green') != rev:
                die('regression proof is stale')
            if gate == 'review' and state['lane'] != 'fast':
                peer = path.parent / 'peer.json'
                if not peer.is_file():
                    die('independent peer.json required')
                data = json.loads(peer.read_text())
                name = data.get('reviewer') if isinstance(data, dict) else None
                if (not isinstance(name, str) or not name.strip() or name.strip().casefold() == state['author'].strip().casefold()
                        or data.get('revision') != rev or data.get('passed') is not True or data.get('findings') != []):
                    die('need distinct reviewer and clean verdict for this revision')
                files.append(peer)
            if gate == 'verify':
                if state['gates']['review'].get('revision') != rev:
                    die('review is stale')
                for key in state['required']:
                    f = path.parent / (key+'.md')
                    check_artifact(f, key, False)
                    files.append(f)
            result['revision'] = rev
        proof = execute(args.run, evidence, args.json_result, args.pass_pattern)
        files.extend([evidence, Path(str(evidence)+'.json')])
        result.update(passed=proof['passed'], detail=f"exit={proof['exit_code']} evidence={evidence}",
                      files={str(f.resolve()):hashlib.sha256(f.read_bytes()).hexdigest() for f in files})
        if 'revision' in result and revision() != result['revision']:
            result.update(passed=False, detail='check changed revision')
    state['gates'][gate] = result
    mark_timing(state, gate)
    record(state, f"gate:{gate}=" + ('pass' if result['passed'] else 'fail'), result['detail'])
    if not result['passed']:
        _loop_back(state, f"{gate} gate failed: {result['detail']}")
        save(path, state)
        die(f"GATE FAIL: {gate}: {result['detail']}", 1)
    state['stage'] = STAGES[STAGES.index(gate) + 1]
    save(path, state)
    print(f'GATE PASS: {gate} → {state["stage"]} (evidence: {evidence})')


def _loop_back(state: dict, reason: str) -> None:
    record(state, "loop-back", reason)
    if state["iteration"] >= state["max_iterations"]:
        state["status"] = "ESCALATED"
        record(state, "escalate", "iteration budget exhausted")
    else:
        state["iteration"] += 1
        state["stage"] = "implement"
        for gate in GATES:
            state["gates"][gate] = {"passed": False, "detail": ""}


def cmd_fail(args: argparse.Namespace) -> None:
    path = state_path(args.issue, Path(args.work_root))
    state = load(path)
    if state["status"] not in {"RUNNING", "READY"}:
        die("loop is paused or escalated")
    _loop_back(state, args.reason)
    record(state, "fail", args.reason)
    print(
        f'FAIL recorded: {args.reason}\n'
        f'status={state["status"]} stage={state["stage"]} '
        f'iteration={state["iteration"]}/{state["max_iterations"]}'
    )
    save(path, state)


def cmd_checkpoint(args: argparse.Namespace) -> None:
    path = state_path(args.issue, Path(args.work_root))
    state = load(path)
    if state["status"] != "RUNNING":
        die("only running loops may pause")
    state["status"] = "WAITING_HUMAN"
    record(state, "checkpoint", args.question)
    save(path, state)
    print(f"WAITING_HUMAN: {args.question}")


def cmd_resume(args: argparse.Namespace) -> None:
    path = state_path(args.issue, Path(args.work_root))
    state = load(path)
    if state["status"] != "WAITING_HUMAN":
        die(f'status is {state["status"]}, not WAITING_HUMAN')
    state["status"] = "RUNNING"
    record(state, "resume", args.note or "")
    save(path, state)
    print("RESUMED")


def stage_duration_seconds(state: dict) -> dict[str, float]:
    timings = state.get("timings") or {}
    ordered = [s for s in STAGES if s in timings]
    result: dict[str, float] = {}
    for previous, current in zip(ordered, ordered[1:]):
        try:
            start = datetime.fromisoformat(timings[previous])
            end = datetime.fromisoformat(timings[current])
        except (TypeError, ValueError):
            continue
        result[current] = max(0.0, (end - start).total_seconds())
    return result


def cmd_telemetry(args: argparse.Namespace) -> None:
    roots = [Path(r).expanduser() for r in args.root]
    if not roots:
        roots = [Path.cwd() / ".agent-work", Path.home() / ".agents" / ".agent-work"]
    found: dict[Path, Path] = {}
    for root in roots:
        if root.is_dir():
            for path in root.rglob("loop-state.json"):
                found[path.resolve()] = path
    states = []
    for path in found.values():
        try:
            data = json.loads(path.read_text())
        except (ValueError, OSError):
            continue
        data["_path"] = str(path)
        states.append(data)

    statuses = Counter(d.get("status", "UNKNOWN") for d in states)
    stages = Counter(d.get("stage", "unknown") for d in states)
    gates = Counter(
        f"{name}:{'pass' if value.get('passed') else 'fail'}"
        for d in states for name, value in d.get("gates", {}).items()
    )
    reasons = Counter(
        item.get("detail", "") for d in states for item in d.get("history", [])
        if item.get("event") in ("loop-back", "fail") and item.get("detail")
    )
    utilisation = [
        d.get("iteration", 1) / d.get("max_iterations", 6)
        for d in states if d.get("max_iterations")
    ]
    average = sum(utilisation) / len(utilisation) if utilisation else 0.0
    timing_samples: dict[str, list[float]] = {}
    for data in states:
        for stage, seconds in stage_duration_seconds(data).items():
            timing_samples.setdefault(stage, []).append(seconds)
    timing_avg = {
        stage: sum(values) / len(values) for stage, values in timing_samples.items()
    }
    timing_text = ", ".join(
        f"{stage}: {seconds:.0f}s" for stage, seconds in sorted(timing_avg.items())
    ) or "none"

    if args.format == "json":
        text = json.dumps({
            "generated": now(), "loops": len(states),
            "statuses": dict(statuses), "stages": dict(stages),
            "gates": dict(gates), "failure_reasons": dict(reasons.most_common(10)),
            "average_iteration_utilisation": round(average, 2),
            "average_stage_seconds": {k: round(v, 1) for k, v in timing_avg.items()},
            "details": [{k: d.get(k) for k in ("issue", "status", "stage", "iteration", "max_iterations")} for d in states],
        }, indent=2)
    else:
        lines = [
            f"# Loop telemetry — {now()[:10]}",
            "",
            f"- Loops found: **{len(states)}**",
            f"- By status: {', '.join(f'{k}: {v}' for k, v in sorted(statuses.items())) or 'none'}",
            f"- By stage: {', '.join(f'{k}: {v}' for k, v in sorted(stages.items())) or 'none'}",
            f"- Gates: {', '.join(f'{k}: {v}' for k, v in sorted(gates.items())) or 'none'}",
            f"- Loop-backs recorded: {sum(reasons.values())}",
            f"- Average iteration utilisation: {average:.0%}",
            f"- Stage timing: {timing_text}",
        ]
        if reasons:
            lines += ["", "## Top loop-back reasons", ""]
            lines += [f"- {reason} ({count}x)" for reason, count in reasons.most_common(10)]
        lines += ["", "## Loops", "", "| Issue | Status | Stage | Iteration |", "|---|---|---|---|"]
        for d in states:
            lines.append(
                f'| {d.get("issue", "?")} | {d.get("status", "?")} | '
                f'{d.get("stage", "?")} | {d.get("iteration", "?")}/{d.get("max_iterations", "?")} |'
            )
        text = "\n".join(lines)
    if args.out:
        target = Path(args.out).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text + "\n")
        print(f"WROTE {target}")
    else:
        print(text)


def cmd_handoff(args: argparse.Namespace) -> None:
    path = state_path(args.issue, Path(args.work_root))
    state = load(path)
    if state["status"] != "READY":
        die(f'status is {state["status"]}; only READY loops may hand off')
    if state.get('version') == 2:
        check_current(state)
    artifact = stage_artifact(state, args.work_root, args.issue, "handoff")
    if not artifact.is_file():
        die(f"missing {artifact}")
    print(artifact.read_text())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-root", default=".agent-work", help="work artifact root (default: .agent-work)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init")
    p.add_argument("issue")
    p.add_argument('--max-iterations', type=int)
    p.add_argument('--lane', choices=['fast','standard','full'], default='full')
    p.add_argument('--bug', action='store_true')
    p.add_argument('--author', default='implementer')
    p.add_argument('--require', action='append', choices=['browser','performance','upstream','research','retrospective'], default=[])
    p.add_argument("--compact", action="store_true", help="fast lane: one fastlane.md with ## <stage> sections")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser('red')
    p.add_argument('issue')
    p.add_argument('--run', required=True)
    p.add_argument('--expect', required=True)
    p.set_defaults(func=cmd_red)
    for name, func in (("status", cmd_status), ('revision', lambda args: print(revision()))):
        p = sub.add_parser(name)
        p.add_argument("issue")
        p.set_defaults(func=func)

    p = sub.add_parser("complete")
    p.add_argument("issue")
    p.add_argument("stage", choices=STAGES)
    p.add_argument("--artifact")
    p.add_argument("--note")
    p.set_defaults(func=cmd_complete)

    p = sub.add_parser("gate")
    p.add_argument("issue")
    p.add_argument("gate")
    p.add_argument("--passed", dest="passed", action="store_true")
    p.add_argument("--failed", dest="passed", action="store_false")
    p.set_defaults(passed=True)
    p.add_argument("--detail")
    p.add_argument("--evidence", help="required with --passed: file containing pass output")
    p.add_argument("--run", help="execute this command and write its output to --evidence")
    p.add_argument('--pass-pattern', help='optional extra output assertion')
    p.add_argument('--json-result', action='store_true', help='expect JSON with passed=true and failed=0')
    p.set_defaults(func=cmd_gate)

    p = sub.add_parser("fail")
    p.add_argument("issue")
    p.add_argument("--reason", required=True)
    p.set_defaults(func=cmd_fail)

    p = sub.add_parser("checkpoint")
    p.add_argument("issue")
    p.add_argument("--question", required=True)
    p.set_defaults(func=cmd_checkpoint)

    p = sub.add_parser("resume")
    p.add_argument("issue")
    p.add_argument("--note")
    p.set_defaults(func=cmd_resume)

    p = sub.add_parser("telemetry")
    p.add_argument("--root", action="append", default=[], help="folder containing <issue>/loop-state.json; repeatable")
    p.add_argument("--format", choices=("md", "json"), default="md")
    p.add_argument("--out", help="write report here")
    p.set_defaults(func=cmd_telemetry)

    p = sub.add_parser("handoff")
    p.add_argument("issue")
    p.set_defaults(func=cmd_handoff)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
