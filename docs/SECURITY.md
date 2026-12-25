# Security model

## Core rules

1. Local execution only; no inbound router ports.
2. No arbitrary code execution from task files, GitHub issues, comments or Actions.
3. Use a private repository for task transport once the executor is enabled.
4. Store GitHub credentials only in the local OS credential store or a protected local config file excluded from version control.
5. Use a fine-grained token scoped to this repository with minimum required permissions.
6. Validate every task against a strict schema and an allow-list of operations.
7. Require explicit confirmation for deletion, overwriting, plugin installation, external downloads and other destructive or irreversible actions.
8. Save a project backup before the first edit in a session and log every change.
9. Never upload project files or audio unless the user explicitly requests it.
10. Keep third-party licenses and notices intact.

## Threat model

A GitHub task queue is a remote input channel. A compromised token, malicious commit or unsafe workflow could otherwise affect the user's PC. The executor must treat all repository content as untrusted data and must never interpret task content as a program.
