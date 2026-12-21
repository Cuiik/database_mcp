# Database MCP Project Instructions

## OpenSpec Is Required

- Every code, tool, security, supported-client, or configuration change starts as an OpenSpec change under `openspec/changes/`.
- Follow the `spec-driven` workflow: proposal → delta specs → design when warranted → task checklist → implementation → verification → archive.
- Update the change spec and tasks when implementation details or behavior change. Keep `openspec/specs/` as the current implemented behavior; use the CLI archive operation to merge approved deltas.
- Before completion, run `openspec validate --all`. After all tasks are verified, archive the change and validate again. Do not leave completed behavior only in an active change or in chat.
- For a new change, use `openspec new change <kebab-case-name>`, then complete all required artifacts before changing production code.

## Safety Contract

- The server is a local Python STDIO MCP for Windows and macOS, connecting to user-configured Oracle, Dameng, MySQL, SQL Server, or PostgreSQL databases.
- Never expose DELETE. Reject DROP, TRUNCATE, rename, column deletion, raw UPDATE/INSERT SQL, and raw DDL SQL.
- Universal SQL accepts only a single validated read query. Use the dedicated schema/table tools for simple inspection.
- UPDATE, INSERT, and DDL use structured inputs. UPDATE conditions are structured and non-empty.
- Before every write, ask for or explicitly reuse a backup path, query the affected/preflight data, write the required JSONL backup, and show a preview. Backup failure blocks the write.
- Require user confirmation for each prepared change group. A confirmation does not carry over when the target, condition, values, or DDL changes.
- Never log credentials, bound parameter values, or query result rows. Preserve inline SQL literals in the statement log as specified by the product requirements.
- User data backups belong in a user-selected project or directory and are never automatically cleaned. MCP execution logs belong under the MCP project and expire after six months.
- Use least-privilege named database profiles. Never ask users to paste passwords into prompts or SQL arguments.

## Engineering Discipline

- Use test-first RED → GREEN → REFACTOR for production behavior. Verify each new test fails for the intended reason before implementing it.
- Keep changes focused and match the approved OpenSpec design. Do not add adjacent features without a new requirement.
- After implementation, review the change against the specs, safety contract, cross-platform behavior, and setup instructions.
- Before claiming completion, run the full test suite and applicable static checks, validate OpenSpec, and report any database/client combinations that were not live-tested.
- Tests must use isolated fakes or local disposable databases. Never point tests at user or production databases.

## Client Guidance

- This repository intentionally packages the distributable database Skill at `.agents/skills/database-mcp/`, including every file in `references/`. Treat this package as the repository source and keep it synchronized with tool behavior, safety rules, and client setup documentation.
- Only `.agents/skills/database-mcp/` is distributable under `.agents/`; do not add other personal or project agent data there. Keep the root `AGENTS.md` suitable for sharing and free of credentials, workstation paths, and local configuration.
- Codex and Cursor users can copy the full packaged Skill directory to their user-level `~/.agents/skills/database-mcp/` directory. Claude Code users can copy it to `~/.claude/skills/database-mcp/` or the current project's `.claude/skills/database-mcp/`. WorkBuddy uses its Connector package flow; follow the packaged Skill's `references/clients.md` instead of assuming the same discovery path.
- Installing the Skill does not register, install, or start the MCP server. Recipients must configure the MCP in their chosen client and configure database access separately on the computer that runs the local server.
- Read-only connection reuse is scoped to the current conversation only. Never persist a selected alias in a user-level AGENTS file or inherit it into a new conversation; allow the user to choose a session default, a one-task profile, or an explicit one-task override.
- Maintain setup instructions for Codex, Cursor, WorkBuddy, and Claude Code. Client setup differences belong in `docs/clients/` and must not fork the safety rules.
- Changes to connection setup, tool behavior, prompts, logs, backups, or supported clients must update the packaged Skill and relevant project docs/OpenSpec. Keep the maintainer's global Skill installation synchronized when those shared instructions change.
- The reusable recipient installation prompt is in `docs/agent-install-prompt.md`. Keep it and the README entry in sync with client setup instructions. Guide agents to preserve existing configuration and local changes, install the complete Skill, register the local MCP, and verify each setup stage.
- For Dameng operational inspection use `inspect_dameng` with the relevant scopes. Report failed or truncated checks and never infer a healthy instance from missing results. Runtime parameter changes and instance backup/restore are outside the tool's scope.
- Use `describe_dameng_object` for exact Dameng catalog objects and `describe_table` for table keys and indexes. Treat missing visible objects and failed catalog queries separately.
