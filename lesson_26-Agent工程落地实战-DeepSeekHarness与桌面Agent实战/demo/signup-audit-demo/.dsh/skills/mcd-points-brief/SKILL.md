---
name: mcd-points-brief
description: Create a read-only McDonald's points and expiry summary from the connected mcd-mcp account tool.
---

# McDonald's points brief

Use this skill when the user asks for a McDonald's points snapshot or weekly brief.

1. Use only the read-only `mcd-mcp` account query tool.
2. Never place an order, cancel an order, or start a payment.
3. Extract the available points, points expiring this month, and expiry reminder.
4. Remove account IDs, internal identifiers, tokens, and other personal data.
5. Write the result to `reports/mcd-points-weekly.md`.
6. Read the report back and report the MCP tool name, summary, and file path.

If the MCP server is unavailable or the read-only tool is missing, stop and report
the problem. Do not substitute made-up account data.
