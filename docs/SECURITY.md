# Security model

## Core rules

1. Local execution only; no inbound router ports.
2. No arbitrary code execution from task files, GitHub issues, comments or Actions.
3. Use a private repository for task transport once the executor is enabled.
4. Store GitHub credentials only in the local OS credential store or a protected local config file excluded from version control.
5. Use a fine-grained token scoped to this repository with minimum required permissions.
6. Validate every task against a strict schema and an allow-list of operations.
7. Keep edits in FL-MCP draft mode; never allow GitHub tasks to invoke Apply directly.
8. Require a one-time local approval marker, created on the Windows PC, for each draft_apply task. Markers are bound to one task ID and expire after 30 minutes.
9. Use FL-MCP's built-in apply checkpoint and rollback. Make a disposable copy of the user's project before the first live write test.
10. Require explicit confirmation for deletion, overwriting, plugin installation, external downloads and other destructive or irreversible actions.
11. Log every change and never upload project files or audio unless the user explicitly requests it.
12. Keep third-party licenses and notices intact.
13. The per-user bootstrap installer explicitly disables Inno Setup RedirectionGuard because uv creates user-owned Python junctions. It must remain non-elevated and must not write to shared or privileged system locations.

## Threat model

A GitHub task queue is a remote input channel. A compromised token, malicious commit or unsafe workflow could otherwise affect the user's PC. The executor must treat all repository content as untrusted data and must never interpret task content as a program.
