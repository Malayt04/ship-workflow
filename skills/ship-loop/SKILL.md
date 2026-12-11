---
name: ship-loop
description: "Run agentic work as a closed feedback loop: act → artifact → deterministic gate → advance or loop back. Use with ship-pipeline, on 'run in a loop' or 'don't message until done'. loopctl owns state; READY is the only handoff condition."
---

# Ship Loop

Failure is normal and cheap. The agent observes state, does work, writes an
artifact, and lets a deterministic evaluator decide: pass → next stage, fail →
record reason, return to implementation.

Four properties make this trustworthy:

1. `loop-state.json` on disk, not agent memory — any agent can resume.
2. Deterministic gates: artifacts must exist, be non-empty, and have pass
   evidence. The controller refuses to fake READY.
3. Bounded budget (`max_iterations`); exhaustion escalates to the user.
4. Checkpoints only for design decisions, rulebook approval, or escalation.

Termination: `status == READY`. Until then, keep working and stay quiet.

## Ship V2 routing

Work from the repository root in a clean isolated worktree. Choose scope from intent first, then recheck actual changes at implementation and both gates. Use `~/.agents/skills/ship-loop/scripts/loopctl.py` as L. All seven stages remain mandatory.

- Fast: docs or isolated tests only, 2 files / 40 lines, no product behavior or public contract change. `init ISSUE --lane fast` (2 attempts). Never use for executable config or a product bug.
- Standard: local, well-understood changes up to 6 files / 200 lines without public API, storage, cross-cutting or sensitive changes. `init ISSUE --lane standard --author SESSION` (4 attempts). Both smaller lanes use `fastlane.py scaffold ISSUE` and one fastlane.md; fill all seven sections, including review and verify. Run `fastlane.py check --lane standard` or `--lane fast`. Paths/size cannot determine intent. Escalate uncertainty to full.
- Full: default, separate artifacts; 6 attempts, up to 10 for cross-cutting work. Keep product changes uncommitted through review; do not hide work in earlier commits. Start a fresh issue loop when promoting to another lane. Do not force-reset prior evidence.

Use ship-research and ship-upstream for contributions (`--require research --require upstream`). For fixes use ship-reproduce and ship-tdd (`--bug`), starting with a failing assertion. For UI add `--require browser` and ship-browser. For optimization use `--require performance` and ship-performance. For feedback-driven work use `--require retrospective` and ship-retrospective. Pass flags at init. Each required module supplies NAME.md before verify. Add its actual checks to verification; presence alone proves no claim.

Standard/full review requires ship-peer-review and peer.json for `revision ISSUE`. Keep proofs in `.agent-work/ISSUE/evidence/`. Always run real commands via `gate ISSUE review --run "..." --evidence PATH` and `gate ISSUE verify --run "..." --evidence OTHER_PATH`. Prefer `--json-result` for a runner emitting only `{"passed":true,"failed":0}`. Commands run without shell expansion. Save separate logs; never pass credentials. Recheck status after failure: a failed command already loops back; do not count it twice. Missing prerequisites block the current stage. Never publish without fresh explicit approval.

## CLI notes

Use `complete ISSUE STAGE` for intake, implement, impact, requirements and handoff. Only `gate` advances review or verify. `handoff ISSUE` rechecks receipts and the Git fingerprint before printing. Use `status ISSUE`, `fail ISSUE --reason TEXT`, `checkpoint ISSUE --question TEXT` and `resume ISSUE` as needed. Old loops retain their original schema; start a new loop for V2 guarantees. For a bug, use `red ISSUE --run COMMAND --expect ASSERTION` at implement before the fix. Successful checks generate a sidecar PATH.json with command, timestamp, digest, exit code and verdict. Exit code alone is not meaningful without a real check; ensure the suite ran. Peer identifiers are not authenticated signatures.

## Telemetry

```bash
python $L telemetry --root /path/to/repo/.agent-work --out ~/.agents/learning/telemetry-$(date +%F).md
```

Reports loops by status/stage, gate results, loop-back reasons, iteration
utilisation and average seconds per stage. Feed it to `ship-teach`. Use
`--format json` for scripting.
