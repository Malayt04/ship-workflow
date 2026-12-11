---
name: ship-tdd
description: Use on bug fixes. Require a red test then rerun it.
---

# Ship Tdd

Initialize with --bug. At implement, write the smallest regression test before editing production code. Run loopctl.py red ISSUE --run "python3 -m unittest test_case" --expect "assertion text". Use a real assertion specific to the defect, not a generic error. Exit 1 and the expected text must match. Check the captured cause and red.log before implementing. Completing implement repeats the identical command; a nonzero exit blocks advancement. Never weaken the test. Use an adapter for runners with different failure codes. For features use the same red/green sequence per behavior. Re-run affected suites after refactoring.

Use `.agent-work/<issue>/` for evidence. READY is for local review only.
