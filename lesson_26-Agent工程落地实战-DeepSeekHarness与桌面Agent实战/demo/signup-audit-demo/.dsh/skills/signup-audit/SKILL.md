---
name: signup-audit
description: Audit an existing registration-status CSV and summary report without changing source or generated data.
---

# Registration audit workflow

Use this skill when the user asks to verify an existing signup processing result.

1. Read `input/registrations.csv`, `input/event_rules.md`,
   `output/registration-status.csv`, and `reports/audit-summary.md`.
2. Never modify `input/` or `output/`.
3. Recompute the five status counts and the confirmed registration order from
   the input data.
4. Compare the recomputed values with both output files.
5. Write a short pass/fail audit to `reports/skill-audit.md`, including row
   count, status counts, confirmed order, and any mismatch.
6. Report the actual file path and the checks performed.
