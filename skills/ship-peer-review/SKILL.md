---
name: ship-peer-review
description: Use for independent reviews. Bind verdict to the diff.
---

# Ship Peer-Review

Standard and full lanes require an independent reviewer. Run loopctl.py revision ISSUE from the worktree. Give a fresh reviewer the diff including new files, spec, impact, tests and revision. Do not pass your conclusions. Ask for reproducible defects and a verdict. Save peer.json in the issue directory with reviewer (actual reviewer/session ID), revision (the fingerprint), passed (boolean) and findings (array of unresolved defects). Clean requires true and an empty array. Document nonblocking suggestions in review notes. Never impersonate a reviewer. If unavailable, checkpoint. Identity checks detect label reuse, not forged provenance. Any changed diff needs fresh review.

Use `.agent-work/<issue>/` for evidence. READY is for local review only.
