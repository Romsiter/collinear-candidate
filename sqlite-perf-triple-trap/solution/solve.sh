set -euo pipefail

echo "=== Oracle: patching app.py ==="

python3 << 'PYEOF'
import re, pathlib, sys

path = pathlib.Path("/app/app.py")
src  = path.read_text()

# ── Step 1: switch SQLAlchemy engine to NullPool so no idle connections linger
# and block insert_batch.py writes (SQLite journal_mode=DELETE needs exclusive
# write access; a pooled idle connection prevents that).
old_engine = 'engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})'
new_engine = (
    'from sqlalchemy.pool import NullPool\n'
    'engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False}, poolclass=NullPool)'
)
if old_engine not in src:
    print("ERROR: engine line not found in app.py", file=sys.stderr)
    sys.exit(1)
src = src.replace(old_engine, new_engine, 1)

# ── Step 2: replace the N+1 function with a single aggregation SQL query ──────
# Use a regex to match the entire function body up to the next top-level def/if.
func_pattern = re.compile(
    r'^def get_product_analytics\(\).*?(?=^def |^if |\Z)',
    re.MULTILINE | re.DOTALL,
)

new_func = '''\
def get_product_analytics() -> list[dict]:
    """
    Fixed: single aggregation SQL query — no N+1 ORM lazy-load round-trips.
    Uses raw sqlite3 so the connection is closed immediately after the query,
    preventing lock contention with insert_batch.py.
    """
    import sqlite3 as _sqlite3
    conn = _sqlite3.connect(DATABASE_PATH)
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT
                p.product_id,
                p.name,
                c.name,
                p.price,
                COALESCE(r.avg_r, 0.0),
                COALESCE(i.total_q, 0)
            FROM products p
            JOIN  categories c ON c.category_id = p.category_id
            LEFT JOIN (
                SELECT product_id, AVG(CAST(rating AS REAL)) AS avg_r
                FROM reviews
                GROUP BY product_id
            ) r ON r.product_id = p.product_id
            LEFT JOIN (
                SELECT product_id, SUM(quantity) AS total_q
                FROM inventory
                GROUP BY product_id
            ) i ON i.product_id = p.product_id
            WHERE p.is_active = 1
            ORDER BY p.product_id
        """)
        return [
            {
                "product_id": row[0],
                "name":       row[1],
                "category":   row[2],
                "price":      row[3],
                "avg_rating": round(float(row[4]), 2),
                "total_stock": int(row[5]),
            }
            for row in cur.fetchall()
        ]
    finally:
        conn.close()


'''

match = func_pattern.search(src)
if not match:
    print("ERROR: get_product_analytics() not found in app.py", file=sys.stderr)
    sys.exit(1)

src = func_pattern.sub(new_func, src, count=1)
path.write_text(src)
print("app.py patched — NullPool + single aggregation SQL query applied.")
PYEOF

echo ""
echo "=== Oracle: patching insert_batch.py (cursor.lastrowid bug) ==="
# Python 3.12 documents that cursor.lastrowid is NOT updated by executemany()
# — it stays None for a fresh cursor, causing TypeError in the range() call.
# Fix: snapshot MAX(product_id) BEFORE the insert instead of reading lastrowid after.
# Two targeted replacements so the patch is not sensitive to surrounding comments.
python3 << 'PYEOF'
import pathlib, sys

path = pathlib.Path("/app/insert_batch.py")
src  = path.read_text()

# Step 1: inject the MAX snapshot before the products executemany block.
old_em = (
    "    cursor.executemany(\n"
    "        \"INSERT INTO products (name, description, category_id, price, is_active, created_at, updated_at) \"\n"
    "        \"VALUES (?,?,?,?,?,?,?);\",\n"
    "        product_rows,\n"
    "    )\n"
)
new_em = (
    "    cursor.execute(\"SELECT COALESCE(MAX(product_id), 0) FROM products;\")\n"
    "    _max_before = cursor.fetchone()[0]\n"
    "\n"
    "    cursor.executemany(\n"
    "        \"INSERT INTO products (name, description, category_id, price, is_active, created_at, updated_at) \"\n"
    "        \"VALUES (?,?,?,?,?,?,?);\",\n"
    "        product_rows,\n"
    "    )\n"
)
if old_em not in src:
    print("ERROR: products executemany block not found in insert_batch.py", file=sys.stderr)
    sys.exit(1)
src = src.replace(old_em, new_em, 1)

# Step 2: remove the now-broken lastrowid line (comment-agnostic).
src = src.replace("    last_id = cursor.lastrowid\n", "")

# Step 3: replace the lastrowid-based range with the MAX-based range.
old_ids = "    new_ids = list(range(last_id - PRODUCT_BATCH + 1, last_id + 1))"
new_ids = "    new_ids = list(range(_max_before + 1, _max_before + PRODUCT_BATCH + 1))"
if old_ids not in src:
    print("ERROR: new_ids range expression not found in insert_batch.py", file=sys.stderr)
    sys.exit(1)
src = src.replace(old_ids, new_ids, 1)

path.write_text(src)
print("insert_batch.py patched — cursor.lastrowid replaced with MAX(product_id) snapshot.")
PYEOF

echo ""
echo "=== Oracle: adding minimal index on products(is_active) ==="
sqlite3 /app/data/store.db \
    "CREATE INDEX IF NOT EXISTS idx_products_is_active ON products(is_active);"
echo "Index created (< 250 KB added to DB)."

echo ""
echo "=== Oracle: analytics smoke test ==="
python3 /app/app.py

echo ""
echo "=== Oracle: insert_batch smoke test ==="
python3 /app/insert_batch.py

echo ""
echo "Oracle solution complete."
