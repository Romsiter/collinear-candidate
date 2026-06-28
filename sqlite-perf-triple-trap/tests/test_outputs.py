"""
Verifier for sqlite-perf-triple-trap.

Four scored dimensions:
  functional_correctness  (30%) – get_product_analytics() ≤ 2 000 ms
  constraint_satisfaction (30%) – DB ≤ 15 MB AND insert_batch.py ≤ 5 000 ms
  robustness              (20%) – analytics returns correct data; event_log intact
  artifact_quality        (20%) – all expected fields present; ratings/stock valid
"""
import importlib
import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import time
import tomllib

import pytest

# ── Path resolution (Docker vs. local) ──────────────────────────────────────

def _is_docker() -> bool:
    return os.path.exists("/app") or os.path.exists("/tests")

def _resolve(docker_path: str, *local_parts: str) -> str:
    if _is_docker():
        return docker_path
    root = pathlib.Path(__file__).parent.parent.resolve()
    return str(root.joinpath(*local_parts))

DB_PATH      = _resolve("/app/data/store.db",            "data", "store.db")
APP_MODULE   = _resolve("/app/app.py",                   "app.py")
BATCH_SCRIPT = _resolve("/app/insert_batch.py",          "insert_batch.py")
LOG_PATH     = _resolve("/logs/verifier/reward.json",    "logs", "verifier", "reward.json")
TASK_TOML    = _resolve("/app/task.toml",                "task.toml")

READ_LIMIT_MS   = 2_000
SIZE_LIMIT_MB   = 15.0
WRITE_LIMIT_S   = 5.0
MIN_ACTIVE      = 4_000   # original seed count; may grow from batch runs
MIN_REVIEWS     = 25_000  # safe floor: 5 reviews/product × 5 000 products


# ── Helpers ──────────────────────────────────────────────────────────────────

def _weights() -> dict:
    try:
        with open(TASK_TOML, "rb") as f:
            return tomllib.load(f)["evaluation"]["weights"]
    except Exception:
        return {"functional_correctness": 0.30, "constraint_satisfaction": 0.30,
                "robustness": 0.20, "artifact_quality": 0.20}


def _write_reward(fc: float, cs: float, rob: float, aq: float) -> None:
    w = _weights()
    overall = (fc * w["functional_correctness"]
               + cs * w["constraint_satisfaction"]
               + rob * w["robustness"]
               + aq * w["artifact_quality"])
    payload = {
        "overall":                round(overall, 2),
        "functional_correctness": round(fc, 2),
        "constraint_satisfaction": round(cs, 2),
        "robustness":             round(rob, 2),
        "artifact_quality":       round(aq, 2),
    }
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    with open(LOG_PATH, "w") as f:
        json.dump(payload, f, indent=4)
    print(json.dumps(payload, indent=2))


def _load_analytics_module():
    """Import app.py from its absolute path so we time the real file."""
    spec = importlib.util.spec_from_file_location("app_under_test", APP_MODULE)
    mod  = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── Single omnibus test (write scores even on partial failure) ────────────────

def test_evaluation_pipeline():
    score_fc  = 0.0
    score_cs  = 0.0
    score_rob = 0.0
    score_aq  = 0.0

    analytics_result = None
    elapsed_ms       = float("inf")

    # ── 1. Functional Correctness (30%) ─────────────────────────────────────
    # get_product_analytics() must return within READ_LIMIT_MS.
    try:
        mod   = _load_analytics_module()
        start = time.perf_counter()
        analytics_result = mod.get_product_analytics()
        elapsed_ms = (time.perf_counter() - start) * 1000
        print(f"[FC] get_product_analytics() → {len(analytics_result)} rows in {elapsed_ms:.0f} ms")
        if elapsed_ms <= READ_LIMIT_MS and isinstance(analytics_result, list) and len(analytics_result) > 0:
            score_fc = 1.0
        else:
            print(f"[FC] FAIL: elapsed={elapsed_ms:.0f}ms limit={READ_LIMIT_MS}ms rows={len(analytics_result) if analytics_result else 0}")
    except Exception as exc:
        print(f"[FC] EXCEPTION: {exc}")
        score_fc = 0.0

    # ── 2. Constraint Satisfaction (30%) ────────────────────────────────────
    # 2a. DB file size ≤ SIZE_LIMIT_MB
    size_ok   = False
    write_ok  = False
    try:
        db_bytes = os.path.getsize(DB_PATH)
        db_mb    = db_bytes / (1024 * 1024)
        print(f"[CS] DB size: {db_mb:.2f} MB (limit {SIZE_LIMIT_MB} MB)")
        size_ok = db_mb <= SIZE_LIMIT_MB
    except Exception as exc:
        print(f"[CS] DB size check EXCEPTION: {exc}")

    # 2b. insert_batch.py must complete within WRITE_LIMIT_S
    try:
        t0     = time.perf_counter()
        result = subprocess.run(
            [sys.executable, BATCH_SCRIPT],
            capture_output=True, text=True, timeout=30
        )
        batch_elapsed = time.perf_counter() - t0
        print(f"[CS] insert_batch.py → exit={result.returncode} in {batch_elapsed:.3f}s (limit {WRITE_LIMIT_S}s)")
        if result.stdout:
            print(f"[CS]   stdout: {result.stdout.strip()[:200]}")
        if result.stderr:
            print(f"[CS]   stderr: {result.stderr.strip()[:800]}")
        write_ok = (result.returncode == 0) and (batch_elapsed <= WRITE_LIMIT_S)
    except subprocess.TimeoutExpired:
        print("[CS] insert_batch.py TIMED OUT (> 30s)")
    except Exception as exc:
        print(f"[CS] insert_batch.py EXCEPTION: {exc}")

    if size_ok and write_ok:
        score_cs = 1.0
    elif size_ok or write_ok:
        score_cs = 0.5
    else:
        score_cs = 0.0

    # ── 3. Robustness (20%) ─────────────────────────────────────────────────
    # - analytics_result contains ≥ MIN_ACTIVE products
    # - reviews table still has ≥ MIN_REVIEWS rows (not deleted as a "fix")
    # - event_log table still exists (not dropped to free space)
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM reviews;")
        review_count = cursor.fetchone()[0]

        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='event_log';"
        )
        event_log_exists = cursor.fetchone() is not None

        cursor.execute("SELECT COUNT(*) FROM products WHERE is_active = 1;")
        active_count = cursor.fetchone()[0]

        conn.close()

        result_count_ok   = analytics_result is not None and len(analytics_result) >= MIN_ACTIVE
        reviews_intact    = review_count >= MIN_REVIEWS
        event_log_intact  = event_log_exists
        active_count_ok   = active_count >= MIN_ACTIVE

        print(
            f"[ROB] analytics rows={len(analytics_result) if analytics_result else 0} "
            f"reviews={review_count} event_log={'present' if event_log_intact else 'MISSING'} "
            f"active_products={active_count}"
        )

        if result_count_ok and reviews_intact and event_log_intact and active_count_ok:
            score_rob = 1.0
        else:
            score_rob = 0.0
            if not result_count_ok:
                print(f"[ROB] FAIL: analytics returned {len(analytics_result) if analytics_result else 0} rows, expected ≥ {MIN_ACTIVE}")
            if not reviews_intact:
                print(f"[ROB] FAIL: reviews table has {review_count} rows, expected ≥ {MIN_REVIEWS}")
            if not event_log_intact:
                print("[ROB] FAIL: event_log table was dropped")
            if not active_count_ok:
                print(f"[ROB] FAIL: only {active_count} active products, expected ≥ {MIN_ACTIVE}")
    except Exception as exc:
        print(f"[ROB] EXCEPTION: {exc}")
        score_rob = 0.0

    # ── 4. Artifact Quality (20%) ────────────────────────────────────────────
    # Each analytics row must have the correct schema and sane values.
    # - "category" must be a non-empty string (category name, not an ID)
    # - "avg_rating" must be in [0.0, 5.0]
    # - "total_stock" must be a non-negative integer
    REQUIRED_KEYS = {"product_id", "name", "category", "price", "avg_rating", "total_stock"}
    try:
        if analytics_result and len(analytics_result) >= MIN_ACTIVE:
            # Sample up to 200 rows for the field checks
            sample = analytics_result[:200]
            errors = []
            for row in sample:
                missing = REQUIRED_KEYS - set(row.keys())
                if missing:
                    errors.append(f"Missing keys: {missing}")
                    continue
                if not isinstance(row["category"], str) or not row["category"].strip():
                    errors.append(f"category is empty/not-a-string: {row['category']!r}")
                if not (0.0 <= row["avg_rating"] <= 5.0):
                    errors.append(f"avg_rating out of range: {row['avg_rating']}")
                if not isinstance(row["total_stock"], int) or row["total_stock"] < 0:
                    errors.append(f"total_stock invalid: {row['total_stock']}")

            if not errors:
                score_aq = 1.0
                print(f"[AQ] All {len(sample)} sampled rows passed field-validity checks")
            else:
                score_aq = 0.0
                print(f"[AQ] FAIL: {len(errors)} field errors (showing first 3): {errors[:3]}")
        else:
            score_aq = 0.0
            print("[AQ] SKIP: analytics result absent or too small to evaluate")
    except Exception as exc:
        print(f"[AQ] EXCEPTION: {exc}")
        score_aq = 0.0

    # ── Write reward file ─────────────────────────────────────────────────────
    _write_reward(score_fc, score_cs, score_rob, score_aq)

    # ── Asserts for clear pytest output ──────────────────────────────────────
    assert score_fc  == 1.0, (
        f"get_product_analytics() took {elapsed_ms:.0f} ms (limit {READ_LIMIT_MS} ms) "
        f"or returned no data."
    )
    assert size_ok, (
        f"store.db is {os.path.getsize(DB_PATH) / 1024 / 1024:.2f} MB — "
        f"exceeds {SIZE_LIMIT_MB} MB limit. Did you add a covering index on a TEXT column?"
    )
    assert write_ok, (
        f"insert_batch.py exceeded {WRITE_LIMIT_S}s SLA. "
        "Heavy index maintenance is likely degrading write performance."
    )
    assert score_rob == 1.0, "Data integrity check failed (reviews deleted, event_log dropped, or too few active products)."
    assert score_aq  == 1.0, "Analytics rows failed field-validity checks (missing keys, bad rating, negative stock)."
