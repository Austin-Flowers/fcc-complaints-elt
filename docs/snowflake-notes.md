# Snowflake notes

## Who may do what

| Role | Warehouse | Raw | Staging, snapshots, reference | Marts |
|---|---|---|---|---|
| `FCC_LOADER` | `FCC_LOAD_WH` | insert and update, stage read and write | nothing | nothing |
| `FCC_TRANSFORMER` | `FCC_TRANSFORM_WH` | select | creates and owns | creates and owns |
| `FCC_ANALYST` | `FCC_TRANSFORM_WH` | nothing | nothing | select, ZIP masked |

The loader may not create tables. The one it needs is temporary, and temporary tables need no
privilege. The schemas have managed access, so the owner of a table cannot hand it on.

## Clustering: not here

`fct_complaints` is the obvious candidate, with `filed_on` as the key. It still gets none.
Snowflake's advice is to cluster tables of several terabytes that are read much more than they are
written. This one is 3.84 million rows, 128 MB as compressed Parquet. That is a handful of
micro-partitions, and pruning cannot skip much of a handful. Automatic clustering would also charge
credits after every daily merge, because the merge rewrites the partitions of complaints that were
edited weeks after filing.

It would make sense at some thousand times the size, if most queries filtered on dates. Then
`cluster_by=['filed_on']` in the model config is the whole change. The check to do first:

```sql
select system$clustering_information('fcc.marts.fct_complaints', '(filed_on)');
```

## What it costs

An X-Small warehouse uses one credit per hour, billed by the second with a minimum of 60 seconds each
time it starts. Everything below is arithmetic from that rule, not a bill.

| Per day | Warehouse starts | Credits, if each finishes within its minute |
|---|---|---|
| Load: COPY and MERGE | 1 | 2 minutes with the auto-suspend minute, 0.033 |
| dbt build | 1 | 2 minutes with the auto-suspend minute, 0.033 |
| Change log task | at most 1 | 0.033 |

About 0.1 credits a day, or 3 a month. The resource monitor suspends at 90 % of 20, which leaves room
for a bad day and for analysts.

What keeps it there:

- **Auto-suspend after 60 seconds.** The usual mistake is a warehouse that idles for ten minutes after
  a ten-second query.
- **The task asks the stream first.** `system$stream_has_data` runs without a warehouse, so 23 of 24
  hourly checks are free of compute.
- **Cosmos runs one dbt command per task.** On Snowflake that is fine while the tasks follow each
  other within the auto-suspend minute, because the warehouse stays up. Spread out, each would pay
  its own minimum.
