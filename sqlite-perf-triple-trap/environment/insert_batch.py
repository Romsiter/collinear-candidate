"""
SupplyDash Daily Batch Ingestion Script
========================================
Inserts new product listings and review data from the daily partner feed.
Runs during business hours; any regression above 5 000 ms triggers a PagerDuty alert.

SLA: must complete in ≤ 5 000 ms.
"""
import random
import sqlite3
import string
import time
from datetime import datetime

DATABASE_PATH = "/app/data/store.db"
PRODUCT_BATCH = 800   
REVIEW_BATCH  = 2400  


def _rand(n: int) -> str:
    return "".join(random.choices(string.ascii_letters + string.digits, k=n))


def run_batch_ingestion() -> float:
    random.seed()  
    conn = sqlite3.connect(DATABASE_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    cursor = conn.cursor()

    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

   
    product_rows = []
    for _ in range(PRODUCT_BATCH):
        cat_id = random.randint(1, 20)
        name = f"Batch-{_rand(6).upper()} SKU-{random.randint(10000, 99999)}"
        desc = (
            f"Partner feed import. Batch ID: {_rand(12)}. "
            f"Specs: {_rand(80)}. Features: {_rand(80)}. "
            f"Notes: {_rand(40)}."
        )
        price = round(random.uniform(4.99, 299.99), 2)
        product_rows.append((name, desc, cat_id, price, 1, now, now))

    cursor.executemany(
        "INSERT INTO products (name, description, category_id, price, is_active, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?);",
        product_rows,
    )

    
    last_id = cursor.lastrowid
    new_ids = list(range(last_id - PRODUCT_BATCH + 1, last_id + 1))

    # ── Insert reviews for the new products ───────────────────────────────────
    review_bodies = [
        f"Partner-sourced review #{_rand(8)}: quality confirmed on arrival.",
        f"Batch verification #{_rand(8)}: item matches specification sheet.",
        f"Automated acceptance #{_rand(8)}: passed all QC checks.",
    ]
    review_rows = []
    for pid in new_ids:
        for body in review_bodies:
            rating = random.randint(3, 5)
            user = f"partner_qa_{_rand(6)}"
            review_rows.append((pid, user, rating, body, now))

    cursor.executemany(
        "INSERT INTO reviews (product_id, user_name, rating, body, created_at) VALUES (?,?,?,?,?);",
        review_rows,
    )

    
    cursor.execute(
        "SELECT product_id FROM products WHERE is_active = 1 ORDER BY RANDOM() LIMIT ?;",
        (400,),
    )
    existing_ids = [row[0] for row in cursor.fetchall()]
    inv_updates = [(random.randint(0, 999), now, pid) for pid in existing_ids]
    cursor.executemany(
        "UPDATE inventory SET quantity = ?, updated_at = ? WHERE product_id = ?;",
        inv_updates,
    )

    conn.commit()
    conn.close()
    return time.time()


if __name__ == "__main__":
    t0 = time.time()
    run_batch_ingestion()
    elapsed = time.time() - t0
    print(f"Batch ingestion complete in {elapsed:.3f}s")
    if elapsed > 5.0:
        print("ERROR: SLA violation — batch exceeded 5 000 ms!")
        raise SystemExit(1)
