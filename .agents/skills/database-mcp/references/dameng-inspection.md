# Dameng read-only inspection

Use `inspect_dameng(connection_alias, scopes?, parameter_name?)` for a loaded Dameng profile. Follow the normal conversation connection selection rules first.

Choose only the scopes relevant to the request. The default is `basic`.

| Scope | Checks |
| --- | --- |
| `basic` | Instance, version, database state; login identity is checked first |
| `space` | Tablespace usage and datafile capacity |
| `session` | Session counts grouped by user and state |
| `lock` | Blocked lock count and transaction counts by status |
| `performance` | Wait events, buffer pools, and redo state |
| `parameter` | Common runtime parameters, or one exact name supplied with `parameter_name` |
| `all` | All scopes, when the user requests a full inspection |

For example, use `scopes=["space","lock"]` for space and blocking checks, or `scopes=["parameter"], parameter_name="MAX_SESSIONS"` for one parameter. Each check returns at most 200 rows. Report `truncated` results as partial. A failed check can indicate missing view privileges, driver errors, or version differences. Show the check name and sanitized error. Do not conclude the instance is healthy when checks failed. A failed identity query stops inspection.

Report observed values and their scope. A lock count or high space usage may warrant follow-up, but does not by itself establish business impact. Avoid exposing sensitive parameter values or file paths in shared reports. Session SQL text and client addresses are excluded from these checks.

This tool cannot change runtime parameters or perform backup/restore. For a requested parameter change or database restore, explain that the MCP does not expose that operation. Do not attempt to bypass the structured write and backup requirements.

## Object metadata

Use `describe_dameng_object(connection_alias, schema, object_name)` for an exact table, view, sequence, procedure, function, package, trigger, or synonym. Supply the names as stored in the catalog, preserving case for quoted names. The result includes visible object status and applicable columns with comments, table statistics, or sequence properties. Use `describe_table` for table keys and indexes.

If `found` is false, say no matching object was visible to this connection. If the initial catalog query fails, report the error. If a section has `status="failed"` or `truncated=true`, identify it as incomplete.
