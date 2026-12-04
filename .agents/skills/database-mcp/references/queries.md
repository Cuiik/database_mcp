# Read queries

Read this reference when choosing a read tool or composing a non-trivial query.

## Prefer the focused tool

| User task | Tool |
| --- | --- |
| List visible schemas | `list_schemas(connection_alias, page=1, page_size=50)` |
| List base tables | `list_tables(connection_alias, schema?)` |
| Inspect columns, types, nullability, defaults, keys, and indexes | `describe_table(connection_alias, table, schema?)` |
| Read a simple table page using `SELECT *` | `select_table(connection_alias, table, schema?, page=1, page_size=100)` |
| Joins, subqueries, aggregation, or UNION | `query_readonly(connection_alias, sql, parameters?)` |

## Exact targets and result completeness

`list_schemas` returns `columns`, `rows`, `truncated`, `total_count`, `page`, `page_size`, `returned_count`, and `has_more`. It defaults to 50 names per page and accepts at most 1,000. Report the total count and the page scope. `has_more` comes from a one-row probe after the requested page; because the count and page are separate queries, concurrent schema changes can make their observations differ. If `has_more` is true, offer to retrieve later pages; do not fetch every page unless the user asks for the full list. `truncated` describes rows dropped at the fetch safety cap. `list_tables` returns `columns`, `rows`, and `truncated`, with no more than 1,000 rows. `describe_table` keeps its existing section arrays and adds a `truncated` map keyed by section. If a relevant `truncated` value is true, describe that list or metadata section as partial. Never claim an omitted schema or table does not exist based only on a discovery-list response.

For Dameng, schema discovery reads `SYS.SYSOBJECTS` with `TYPE$ = 'SCH'`. If the catalog query fails, report the sanitized error returned by the MCP. It includes the driver exception class but omits raw driver text; do not guess the cause or silently fall back to a narrower source.

For PostgreSQL, schema discovery uses `information_schema.schemata`, which only includes schemas visible to the connected role. Report the returned total as that role's visible schema count; an omitted schema may exist but be hidden by permissions. Foreign-key column pairs and unique-index key columns are read from PostgreSQL catalogs, with composite key columns matched by ordinal position.

When the user supplies an exact schema and table, use those names directly. For a simple `SELECT *` read, call `select_table` with the supplied schema and table; for structure, call `describe_table`. Do not call `list_schemas` as a prerequisite. If discovery omits a schema the user identifies, say it was absent from the returned list, then check the target directly with `list_tables`, `describe_table`, or the requested read on the same connection. If `describe_table` explicitly says not found/not visible or `list_tables` returns no matching table, report that no matching object was returned for this connection; do not claim database-wide absence. A successful `select_table` with columns but zero rows is an empty data page, not a missing table. Report connection, authentication, permission, and other tool errors as errors rather than as absence.

Table reads default to 100 rows per page and return no more than 1,000 rows per call. A `select_table` result is one page, not a total row count; report only the rows returned and the page used unless a separate count was requested and obtained. Use the profile's default schema when one exists; otherwise ask the user for a schema. Use exact metadata names when available.

## Universal query limits

`query_readonly` accepts one raw SQL statement only when the parser classifies it as `SELECT` or `WITH ... SELECT`. It rejects multiple statements, DML, DDL, procedure calls, `SELECT INTO`, and locking clauses such as `FOR UPDATE`. A parser may reject valid vendor-specific query syntax; explain the limitation and do not bypass validation or use a write tool to execute it.

Bind values separately; never interpolate values into SQL:

| Database | Bind format |
| --- | --- |
| Oracle | `:name` with an object, for example `{"status": "OPEN"}` |
| Dameng | `?` with an ordered list |
| MySQL | `%s` with an ordered list, or `%(name)s` with an object |
| SQL Server | `?` with an ordered list |
| PostgreSQL | `%s` with an ordered list |

The result is capped at 1,000 rows and reports whether it was truncated. Inline literals remain in the project-local SQL log, so never put secrets directly in the query; use bind parameters.
