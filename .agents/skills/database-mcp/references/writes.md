# Structured writes, backups, and confirmations

Read this reference before every mutation. The MCP supports only structured `UPDATE`, `INSERT`, and a limited set of DDL operations. Their `prepare_*` calls must query/preflight the target and write the required backup to a user-selected project workspace or other user-designated directory outside the MCP project before any execution. Never invent raw write or DDL SQL or pass a raw `WHERE` fragment.

## Structured WHERE conditions

Conditions may be nested `AND`/`OR` groups. Supported leaf operators:

- Comparisons: `=`, `!=`, `<>`, `>`, `>=`, `<`, `<=`
- `IN` and `NOT IN` with a non-empty list
- `BETWEEN` with exactly two values
- `LIKE` and `NOT LIKE`
- `IS NULL` and `IS NOT NULL` without a value

Example:

```json
{
  "op": "and",
  "conditions": [
    {"column": "status", "operator": "=", "value": "NEW"},
    {"column": "amount", "operator": "between", "value": [100, 500]}
  ]
}
```

UPDATE requires a non-empty structured `where`. Raw conditions cannot be safely bound, summarized, or used to establish a reliable preflight/backup scope across database dialects.

## UPDATE

- Call `prepare_update(connection_alias, table, changes, backup_directory, schema?)` for a single or batch update.
- Each `changes` entry has its own `assignments` object and structured `where` condition.
- The MCP queries complete matching rows, writes the backup, and then returns a preview. A batch is executed in one transaction and rolls back as a whole on failure where supported.

## INSERT

- Call `prepare_insert(connection_alias, table, rows, backup_directory, schema?, backup_entire_table=false)`.
- A batch's rows must use the same columns. The MCP checks known primary/unique keys and backs up existing matches plus all proposed rows.
- If there is no usable key for every proposed row, stop and ask whether the user agrees to back up the entire destination table. If agreed, prepare again with `backup_entire_table=true`.
- Any detected conflict blocks the entire batch. Never turn an insert into an update or upsert.

## DDL

Call `prepare_ddl(connection_alias, table, operation, definition, backup_directory, schema?)`, one operation at a time. The only supported operations are:

- `create_table`
- `add_column`
- `modify_column`
- `create_index`

Common types: `integer`, `bigint`, `decimal`, `varchar`, `text`, `date`, `datetime`, `boolean`, and `binary`. PostgreSQL maps `binary` to `BYTEA`: omit `length`, because PostgreSQL does not support a BYTEA column length constraint; an explicit `length` is rejected instead of silently ignored. Other engines require `binary` length 1–2,000. `varchar` length is 1–2,000 for every engine. PostgreSQL `modify_column` uses `ALTER COLUMN` clauses, while other engines use their own syntax. `decimal` precision is 1–38 and scale is 0 through precision. Table creation supports primary keys and unique constraints, but not foreign keys. Defaults must be scalar literals; raw SQL expressions such as `CURRENT_TIMESTAMP` are not accepted. SQL Server `modify_column` cannot change a default in the same operation.

Unique index creation is blocked when duplicate key values exist. Adding/modifying a column backs up all current table rows and structure. Creating an index backs up table/index metadata. Creating a table checks that the name is unused and backs up the proposed definition and preflight result.

There is no `DELETE`, `DROP`, `TRUNCATE`, table rename, or column deletion operation. Do not work around these limits with raw SQL.

## Backup and confirmation sequence

For each write:

1. Ask where to store the backup, offering `<current-project>/database-backups` or another path. By default, ask again for the next write. Reuse a path only if the user explicitly opts in during this conversation. Backups must be outside the MCP project and are never automatically cleaned.
2. Call the matching `prepare_*` tool. It must complete preflight and write the backup before returning a preview. A backup failure stops the write; there is no bypass.
3. Show the selected connection, schema/table, operation, conditions and values or DDL definition, matched/proposed counts, a small sample when available, and the exact backup path.
4. Ask for explicit confirmation of that exact prepared group and wait for the user's affirmative response. Only then call `execute_prepared_change(ticket_id, confirmation)` with the returned values.

The returned confirmation phrase is a tool parameter, not user approval. A general request to “do the changes” or approval of an earlier group is not sufficient. If the connection, target, conditions, values, or DDL changes, prepare and back up again and request confirmation again. If the ticket is stale or lost after an MCP restart, prepare again.

## Examples

Update group:

```json
[
  {
    "assignments": {"status": "PAID"},
    "where": {"column": "order_id", "operator": "=", "value": 1001}
  }
]
```

Insert rows:

```json
[{"order_id": 1002, "status": "NEW"}]
```

Create table definition:

```json
{"columns": [{"name": "id", "type": "integer", "nullable": false}], "primary_key": ["id"]}
```

Add or modify column definition:

```json
{"column": {"name": "description", "type": "varchar", "length": 120}}
```

Index definition:

```json
{"name": "ix_orders_status", "columns": ["status"], "unique": false}
```
