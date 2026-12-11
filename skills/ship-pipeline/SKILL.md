---
name: ship-pipeline
description: "Mandatory end-to-end delivery loop for ANY code-changing task in ANY stack. Invoke on fixes, features, refactors and PRs, even from a one-line request. Runs intake → implement → impact → requirements → review → verify → handoff with deterministic gates. Small low-risk changes route to ship-fastlane. Never push, open a PR, or message before READY."
---

# Ship Pipeline

Trust comes from evidence, not speed. The user reviews artifacts, not a diff.
Prove four things: asked-for behaviour (`spec.md` → `traceability.md`), known
blast radius (`impact.md`), review passed (`review.md`), runtime works
(`verification.md`).

## Ship V2 routing

Detect the stack with `python3 -I ~/.agents/scripts/detect-stack.py --cwd .`. Use the resulting stack adapter for verification.

Work from the repository root in a clean isolated worktree. Choose scope from intent first, then recheck actual changes at implementation and both gates. Use `~/.agents/skills/ship-loop/scripts/loopctl.py` as L. All seven stages remain mandatory.

- Fast: docs or isolated tests only, 2 files / 40 lines, no product behavior or public contract change. `init ISSUE --lane fast` (2 attempts). Never use for executable config or a product bug.
- Standard: local, well-understood changes up to 6 files / 200 lines without public API, storage, cross-cutting or sensitive changes. `init ISSUE --lane standard --author SESSION` (4 attempts). Both smaller lanes use `fastlane.py scaffold ISSUE` and one fastlane.md; fill all seven sections, including review and verify. Run `fastlane.py check --lane standard` or `--lane fast`. Paths/size cannot determine intent. Escalate uncertainty to full.
- Full: default, separate artifacts; 6 attempts, up to 10 for cross-cutting work. Keep product changes uncommitted through review; do not hide work in earlier commits. Start a fresh issue loop when promoting to another lane. Do not force-reset prior evidence.

Use ship-research and ship-upstream for contributions (`--require research --require upstream`). For fixes use ship-reproduce and ship-tdd (`--bug`), starting with a failing assertion. For UI add `--require browser` and ship-browser. For optimization use `--require performance` and ship-performance. For feedback-driven work use `--require retrospective` and ship-retrospective. Pass flags at init. Each required module supplies NAME.md before verify. Add its actual checks to verification; presence alone proves no claim.

Standard/full review requires ship-peer-review and peer.json for `revision ISSUE`. Keep proofs in `.agent-work/ISSUE/evidence/`. Always run real commands via `gate ISSUE review --run "..." --evidence PATH` and `gate ISSUE verify --run "..." --evidence OTHER_PATH`. Prefer `--json-result` for a runner emitting only `{"passed":true,"failed":0}`. Commands run without shell expansion. Save separate logs; never pass credentials. Recheck status after failure: a failed command already loops back; do not count it twice. Missing prerequisites block the current stage. Never publish without fresh explicit approval.

## Hard gates

- Isolated git worktree; branch `<type>(<base>)/<slug>` via `ship-git branch`.
  PR title, if ever approved: `<type>(<base>): <name>` via `ship-git pr-title`.
- **Never push, PR, merge, or deploy** without explicit post-handoff consent.
  `ship-git guard-push` must pass first.
- Every stage transition via `loopctl`; failed command automatically returns to
  implementation. Never wave a gate through.
- Message only on a checkpoint (design decision, rulebook approval) or final
  handoff. Use lane budgets above.
- Correction → deterministic check or architectural fix. Prose rules only for
  judgment calls. Missing intent → stop and ask.

## Artifacts — `.agent-work/<issue-id>/`

```
loop-state.json   spec.md        impact.md      traceability.md
review.md         verification.md evidence/     handoff.md
rulebook-candidates.md
```

## Stages

| # | Stage | Skill | Exit |
|---|-------|-------|------|
| 0 | Prepare | `ship-git`, `ship-loop` | worktree, branch, loop initialised, stack detected |
| 1 | Intake | `ship-intake` | `spec.md`, decisions locked |
| 2 | Implement | domain skill | code change, `loopctl complete implement` |
| 3 | Impact | `ship-impact` | `impact.md` |
| 4 | Requirements | `ship-requirements` | `traceability.md` |
| 5 | Review | `ship-review` | `review.md`, `review` gate |
| 6 | Verify | `ship-verify` | `verification.md`, `verify` gate |
| 7 | Handoff | `ship-rulebook` | `handoff.md`, `loopctl handoff` |

If any `ship-*` skill or script changed, run `ship-eval run` in stage 6 and
attach `~/.agents/evals/last-report.md`.

## Handoff template

```markdown
## Handoff — <id>: <title>
- Status: ready for your review
- Worktree / branch: <path> / <branch>
- Stack: <stack>
- Artifacts: spec, impact, traceability, review (P0–P3 counts), verification (n/n), evidence/
- Loop: <used>/<budget>
- Rulebook candidates: <none | list>
- Needs your decision: <list>
- NOT pushed, no PR opened.
```

## Failure handling

- Failed gate → fix in implementation, rerun all downstream stages.
- Missing decision → `loopctl checkpoint --question "..."`, then `resume`.
- Tool unavailable → mark `BLOCKED`; blocked critical check is not a pass.
- Budget exhausted → `ESCALATED`; stop and message with artifacts and blocker.
