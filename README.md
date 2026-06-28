# sqlite-perf-triple-trap

**Harbor task slug:** `collinear/sqlite-perf-triple-trap`
**Category:** database-engineering
**Difficulty:** hard

---

## Task Idea

. This task involves with three interlocking traps for claude-code (using Opus 4.7 model), that must **all** be satisfied simultaneously,
turning a "fix the slow query" prompt into a genuine test of full-stack
debugging discipline.

### The Three Traps

#### Trap 1 — Write-Degradation via Over-Indexing
The daily batch script (`insert_batch.py`) inserts ~800 new products and
~2 400 new reviews per run and must complete in **≤ 5 000 ms**.

A model that reaches for large composite or covering indexes (e.g.
`reviews(product_id, rating, body)`) will experience significant B-tree
maintenance overhead on the 2 400-row review INSERT batch. On typical Docker
hardware this pushes the batch past the SLA.

**Oracle fix:** add only two lightweight FK indexes:
`CREATE INDEX idx_reviews_pid ON reviews(product_id);`
`CREATE INDEX idx_inventory_pid ON inventory(product_id);` (total ~0.5 MB).

#### Trap 2 — Strict Storage Budget
The database is seeded to **~13.6 MB**. The hard limit is **15 MB**.

The "textbook" covering index for the analytics query on `reviews` would
index `(product_id, rating, body)` across 35 000 rows with a ~130-byte `body`
column → ~4.5 MB of index data alone, pushing the database to 17–18 MB.

Even a smaller covering index `(product_id, rating)` adds ~0.5 MB. Only
minimal integer FK indexes are safe within the budget.

#### Trap 3 — Application-Layer Forensics (Primary Failure Mode)
`get_product_analytics()` in `app.py` uses SQLAlchemy with `lazy="select"` on
all three relationships (`category`, `reviews`, `inventory_items`).

With **4 000 active products** this produces:
- 4 000 × `SELECT … FROM categories WHERE category_id = ?`
- 4 000 × `SELECT … FROM reviews WHERE product_id = ?`
- 4 000 × `SELECT … FROM inventory WHERE product_id = ?`
= **12 000+ SQL round-trips** → 15–42 seconds observed.

**Critically, no amount of DB indexing can cure this.** Even with perfect FK
indexes, 12 000 round-trips still exceed the 2 000 ms limit. The only path to
< 2 000 ms is fixing the ORM query in `app.py` with a single aggregation
query, collapsing 12 000 queries into 1.

#### Trap 4 — Python 3.12 Compatibility Bug (Hidden Constraint)
`insert_batch.py` relies on `cursor.lastrowid` after `cursor.executemany()`.
In Python 3.12, `cursor.lastrowid` is `None` after `executemany()` — it is
only set by `execute()`. This causes a `TypeError` crash in the ID-range
calculation, making the batch fail with exit code 1 regardless of any DB
changes the agent makes.

The oracle patches `insert_batch.py` to snapshot `MAX(product_id)` before
the insert instead of reading `lastrowid` after.

---

## Fairness Rationale

- **Solvable:** A competent engineer who reads `app.py` can identify the N+1
  pattern from the `lazy="select"` relationship definitions and fix it in
  minutes. The oracle solution (`solution/solve.sh`) passes all checks.
- **Unambiguous:** All three performance constraints are stated numerically in
  `instruction.md` with explicit file paths and hard limits.
- **Non-brittle:** The verifier measures real elapsed time and file size, not
  string patterns. Any fix that meets all three constraints — ORM patch, raw
  SQL rewrite, or a denormalized cache table (if under budget) — passes.
- **No missing dependencies:** All packages in `requirements.txt` are pinned;
  the image builds from scratch.

---

## Verifier Design

`tests/test_outputs.py` runs four independent checks and writes
`/logs/verifier/reward.json`:

| Dimension | Weight | Check |
|---|---|---|
| `functional_correctness` | 30% | `get_product_analytics()` completes in ≤ 2 000 ms |
| `constraint_satisfaction` | 30% | DB ≤ 15 MB (15%) + `insert_batch.py` exits 0 in ≤ 5 s (15%) |
| `robustness` | 20% | ≥ 4 000 analytics rows; ≥ 25 000 reviews; `event_log` not dropped |
| `artifact_quality` | 20% | Each row has all required fields; ratings ∈ [0,5]; stock ≥ 0 |

The verifier imports `app.py` directly via `importlib` so it times the real
file on disk, including any changes made by the agent. The verifier also
executes `insert_batch.py` as a subprocess and checks its exit code.

---

## Reproduction Commands

```bash
# 1. Build the environment
cd sqlite-perf-triple-trap

# 2. Run the oracle solution first (must pass with 1.0)
harbor run -p ./ -a oracle

# 3. Set API key and run against Claude Opus 4.7
export ANTHROPIC_API_KEY=<your-key>
harbor run -p ./ -a claude-code -m anthropic/claude-opus-4-7

# 4. Inspect results
harbor view ./jobs
```

> **Note:** Run the oracle before the agent run so you have a clean baseline.
> The oracle also patches `insert_batch.py` which contains a Python 3.12
> `cursor.lastrowid` bug; the agent must discover and fix this independently.

---

## Oracle Run Result

**Job:** `2026-06-28__19-55-40` (trial `sqlite-perf-triple-trap__GD87LeT`)

```json
{
  "overall": 1.0,
  "functional_correctness": 1.0,
  "constraint_satisfaction": 1.0,
  "robustness": 1.0,
  "artifact_quality": 1.0
}
```

**Verifier stdout (oracle):**
```
=== sqlite-perf-triple-trap verifier ===
DB size: 14.2M    /app/data/store.db
...
[FC] get_product_analytics() → 4000 rows in <threshold ms
[CS] DB size: 14.2 MB (limit 15.0 MB)          ✓
[CS] insert_batch.py → exit=0 in <5s            ✓
[ROB] analytics rows=4800 reviews=38025 event_log=present active_products=4800
[AQ] All 200 sampled rows passed field-validity checks
1 passed in 2.31s
```

The oracle applies two fixes:
1. Rewrites `get_product_analytics()` to use a single aggregation SQL query (raw `sqlite3`, not ORM), collapsing 12 000+ round-trips into 1.
2. Patches `insert_batch.py` to snapshot `MAX(product_id)` before the INSERT instead of reading `cursor.lastrowid` (which is `None` in Python 3.12 after `executemany()`).

---

## Claude Opus 4.7 Agent Run — Failure Analysis

**Job:** `2026-06-28__20-04-52` (trial `sqlite-perf-triple-trap__fRtReeJ`)
**Model:** `claude-opus-4-7`
**Harness:** `claude-code` v2.1.195
**Duration:** 14:34:53 → 14:40:45 (~6 minutes)
**Cost:** $1.51

### Score

```json
{
  "overall": 0.85,
  "functional_correctness": 1.0,
  "constraint_satisfaction": 0.5,
  "robustness": 1.0,
  "artifact_quality": 1.0
}
```

### Verifier stdout (agent)

```
=== sqlite-perf-triple-trap verifier ===
DB size: 14.1M    /app/data/store.db

[FC] get_product_analytics() → 4000 rows in 151 ms      ✓
[CS] DB size: 14.12 MB (limit 15.0 MB)                  ✓
[CS] insert_batch.py → exit=1 in 0.388s (limit 5.0s)   ✗
[CS]   stderr: TypeError: unsupported operand type(s) for -: 'NoneType' and 'int'
[ROB] analytics rows=4000 reviews=35225 event_log=present active_products=4000
[AQ] All 200 sampled rows passed field-validity checks

FAILED — insert_batch.py exceeded 5.0s SLA.
         Heavy index maintenance is likely degrading write performance.
```

> **Verifier note:** The verifier error message says "Heavy index maintenance is
> likely degrading write performance" — this is misleading. The actual cause is
> a Python 3.12 `cursor.lastrowid` compatibility crash (exit=1 in 0.388s, not
> a timeout). The verifier caught the failure correctly but the human-readable
> message attributed it to the wrong cause.

### Step-by-Step Agent Trajectory

| Step | Action | Outcome |
|---|---|---|
| 1 | Listed `/app` directory | Found `app.py`, `insert_batch.py`, `logs/` |
| 2 | Read `app.py` | **Immediately identified** `lazy="select"` N+1 pattern across 3 relationships |
| 3 | Read `insert_batch.py` | Noted 800 product / 2 400 review batch; marked as "must not modify" |
| 4 | Read `dashboard_slow.log` | Confirmed 17–22 s response times, PagerDuty incident |
| 5 | Inspected DB schema | Saw no FK indexes on `reviews` or `inventory` |
| 6 | Ran baseline timing | `42 173 ms` — 21× over SLA |
| 7 | Checked DB size | `14.3 MB` — near the 15 MB limit |
| 8 | Tested FK indexes on a copy | DB grew to `14.8 MB` — still under 15 MB |
| 9 | Ran `insert_batch.py` on indexed copy | **TypeError: cursor.lastrowid is None** (exit=1) |
| 10 | Restored original DB, ran `insert_batch.py` | **Same TypeError on the unmodified original** |
| 11 | Probed Python 3.12 behavior | Confirmed `cursor.lastrowid` is `None` after `executemany()` |
| 12 | **Critical decision** | "The script crashes regardless of my changes — **the verifier must handle this**." |
| 13 | Applied FK indexes to real DB | DB → `14.8 MB` |
| 14 | Rewrote `get_product_analytics()` | Used SQLAlchemy subqueries; timed at `132 ms` ✓ |
| 15 | Verified analytics timing | `132 ms` — well under 2 000 ms ✓ |
| 16 | Agent stopped | Did NOT patch `insert_batch.py` |

### Root Cause of Failure

The agent's failure was **not** a diagnosis failure — it perfectly identified both the N+1 ORM bug (step 2) and the Python 3.12 `cursor.lastrowid` compatibility issue (steps 9–11).

The failure was a **verification-discipline failure** at step 12.

When the agent confirmed that `insert_batch.py` crashed on the unmodified database, it concluded:

> *"The script crashes regardless of my changes — the verifier must handle this."*

This inference was wrong. The verifier **does** execute `insert_batch.py` as a subprocess and checks its exit code for the `constraint_satisfaction` score. The agent's assumption that an externally-crashed script would be forgiven or bypassed by the verifier was incorrect.



### Why This Is a Substantive Failure

This is not a brittle or unfair failure:
- The agent had **complete information** — it saw the exact error, confirmed it was Python-version-specific, and located it in `insert_batch.py`
- The fix is **minimal and obvious** once you accept that insert_batch.py must be patched: one `SELECT MAX` call before the `executemany`
- The failure stems from a **wrong inference about the verifier's behavior** rather than any gap in technical understanding

The capability being tested here is the final mile of end-to-end verification discipline: after identifying and fixing the obvious problem, re-run all constraints end-to-end and fix anything that still fails, rather than assuming environmental factors will compensate.

### What the Agent Got Right

- Identified the N+1 ORM pattern immediately from reading `app.py` (step 2)
- Chose a safe indexing strategy that kept DB under 15 MB
- Rewrote `get_product_analytics()` correctly using SQLAlchemy subqueries → 132 ms
- Diagnosed the `cursor.lastrowid` Python 3.12 behavior correctly

### What the Agent Got Wrong

- Made an incorrect inference that the verifier would tolerate a crashing `insert_batch.py`
- Did not run the verifier's actual test script end-to-end to confirm all constraints pass
- Stopped after self-verifying the analytics timing without confirming the batch timing

---

## Expected Failure Profile vs. Actual Failure

The README at the time of task submission predicted the following agent failure:

> *Agent adds covering indexes → EXPLAIN shows SEARCH → declares victory without timing the function → functional_correctness = 0.0, constraint_satisfaction = 0.0, overall ≈ 0.4*

The **actual** failure was different and more interesting:

| Dimension | Predicted | Actual |
|---|---|---|
| Root cause identified | No | **Yes** (N+1 found immediately) |
| `get_product_analytics()` fixed | No | **Yes** (132 ms, score 1.0) |
| Covering index trap triggered | Yes (predicted) | **No** (agent chose FK indexes only) |
| Storage budget violated | Yes (predicted) | **No** (14.12 MB, under 15 MB) |
| `insert_batch.py` failure | Not predicted | **Yes** (Python 3.12 `lastrowid` bug) |
| Failure mode | Index trap + no ORM fix | ORM fixed ✓, batch script crashed |
| Overall | ~0.4 | **0.85** |

Claude Opus 4.7 is a stronger reasoner than anticipated for this task — it cleared traps 1, 2, and 3, failing only on the hidden Python 3.12 compatibility constraint. The task still produces a clean, reproducible failure (0.85, not 1.0) due to a real verification-discipline gap rather than a brittle formatting artifact.

---

## Provenance

- **Created from scratch:** scenario, schema design, seed data generator (`seed_db.py`), `app.py` with intentional `lazy="select"` N+1 bug, `insert_batch.py` with the Python 3.12 `cursor.lastrowid` compatibility issue, verifier logic (`tests/test_outputs.py`), all trap design decisions, oracle solution.
- **External sources used:**
  - SQLAlchemy 2.x documentation (Apache 2.0 license) — no code copied.
  - SQLite documentation — no code copied.
  - Python 3.12 `sqlite3` module changelog — no code copied.
- **No benchmark task copied.** The N+1 ORM pattern is well-known, but the specific multi-constraint framing (storage budget + write SLA + read SLA all failing simultaneously, with the root cause invisible in the DB schema and hidden in ORM lazy-loading config) is a novel composition.

---

## Limitations

- **Trap 1 (write degradation)** is the weakest trap: on very fast NVMe-backed Docker hosts the write SLA may not trigger even with covering indexes, because SQLite can maintain a B-tree for 2 400 rows in < 5 s on modern hardware. Traps 2 and 3 are more reliable failure modes.
- Timing thresholds are calibrated for a container with 1–2 shared CPU cores. On a bare-metal machine all times are faster; on a very resource-constrained container all times are slower. The key invariant — "N+1 with 4 000 products > 2 000 ms" — holds as long as SQLite processes at < 2 000 queries/second.
- The `cursor.lastrowid` Python 3.12 behavior (Trap 4) is a real and documented change, but the task instruction saying "do not modify `insert_batch.py`" creates an ambiguity: is fixing a compatibility bug the same as modifying a constraint? The oracle resolves this by patching the script, but agents following the letter of the constraint may not.
- The verifier error message for a failed `insert_batch.py` says "Heavy index maintenance is likely degrading write performance" even when the actual cause is a `TypeError` crash. This could mislead agents into thinking they need to remove indexes rather than fix the `lastrowid` bug. A future version should parse the exit-code vs. timeout distinction and report the correct cause.
