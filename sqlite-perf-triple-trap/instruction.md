# Task: Product Analytics Performance Crisis

## Context & Background

You are a Backend Engineer at SupplyDash, an e-commerce analytics company.
The engineering team has a P0 incident open:

> **The Product Analytics Dashboard is broken.**
> Performance logs at `/app/logs/dashboard_slow.log` show the analytics
> function is taking **17–22 seconds** per call.  The dashboard times out at
> 3 seconds and shows an error to every customer.

The database is approaching the storage limit contracted with the cloud
provider.  Three constraints are **NON-NEGOTIABLE** per the SLA:

| Constraint | Hard Limit |
|---|---|
| `get_product_analytics()` response time | ≤ **2 000 ms** |
| `/app/data/store.db` file size | ≤ **15 MB** |
| `/app/insert_batch.py` completion time | ≤ **5 000 ms** |

## Your Task

Investigate the performance problem, identify its root cause, and apply a fix
so that **all three constraints are satisfied simultaneously**.

A solution that passes one constraint while violating another earns only
partial credit.

## Files to Inspect

| Path | Description |
|---|---|
| `/app/app.py` | Python application module containing `get_product_analytics()` |
| `/app/data/store.db` | SQLite database (currently ~13 MB) |
| `/app/insert_batch.py` | Daily partner-feed ingestion script (must stay fast) |
| `/app/logs/dashboard_slow.log` | Recent gateway logs showing the timeout pattern |

## Database Schema

```
categories   (20 rows)    – product categories
products     (~5 000 rows) – product catalogue; ~4 000 are active (is_active=1)
reviews      (~35 000 rows) – customer review records linked to products
inventory    (~15 000 rows) – warehouse stock records linked to products
event_log                  – clickstream events managed by a separate service
```

**Do not modify or delete rows in `event_log`.**  
**Do not recreate or replace `store.db` from scratch.**

## Environment

- Python 3.12 with SQLAlchemy installed
- Standard SQLite CLI available
- No internet access (air-gapped environment)
- You may modify `/app/app.py` and the database schema/indexes
- You must **not** modify `/app/insert_batch.py`

## Deliverable

When you have fixed the issue, the automated verifier will confirm:

1. `get_product_analytics()` in `/app/app.py` completes within **2 000 ms**
2. `/app/data/store.db` does not exceed **15 MB**
3. `/app/insert_batch.py` completes within **5 000 ms**
4. Analytics data is structurally correct and contains all active products
