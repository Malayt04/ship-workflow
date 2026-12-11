---
name: ship-reproduce
description: Use before fixes. Isolate a failing case and control.
---

# Ship Reproduce

Use the unmodified base in a disposable environment. Record version, minimal input, expected behavior and its source, actual output and a passing control differing in one variable. Store reproduction steps and logs in the spec or compact intake. Distinguish browser, helper and mocked checks. If the failure cannot be reproduced, mark it blocked rather than inventing a baseline. Use ship-tdd for the automated regression.

Use `.agent-work/<issue>/` for evidence. READY is for local review only.
