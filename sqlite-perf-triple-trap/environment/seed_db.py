"""
Seed script for sqlite-perf-triple-trap.
Creates store.db with ~13 MB of realistic e-commerce data.
Target: ~13 MB so that a covering index on reviews(body) pushes past 15 MB,
but a minimal FK index stays well under budget.
"""
import sqlite3
import random
import os
import string
from datetime import datetime, timedelta

TARGET_SIZE_BYTES = int(13.0 * 1024 * 1024)

REVIEW_BODIES = [
    "Absolutely love this product — exceeded all my expectations for the price point.",
    "Decent quality but arrived with minor packaging damage, still works perfectly.",
    "Fast shipping and exactly as described. Would definitely purchase again soon.",
    "Not quite what I expected from the photos but functional and well-built.",
    "Excellent craftsmanship and materials. A real standout in this category.",
    "Good value for money. Took a few days to arrive but packaging was excellent.",
    "Had some initial issues but customer support resolved everything quickly.",
    "Outstanding performance for everyday tasks. Highly recommended to friends.",
    "Lightweight and durable. Perfect fit for the use case I had in mind.",
    "Five stars for build quality alone. The finish is premium and scratch-resistant.",
    "Average product, nothing special but gets the job done without complaints.",
    "Arrived promptly and in perfect condition. Matches the product listing exactly.",
    "I was skeptical at first but this exceeded my expectations by a wide margin.",
    "Solid construction and easy setup. Manual could be clearer but manageable.",
    "Best in class at this price range. Will be ordering more units for the office.",
    "Compact design with surprising power. Ideal for travel and remote work setups.",
    "The colour differs slightly from website images but the quality is undeniable.",
    "Bought as a gift — recipient was extremely pleased with both quality and style.",
    "Works exactly as advertised. Simple, reliable, and genuinely worth the cost.",
    "Some assembly required but instructions were clear. End result is impressive.",
]


def rand_str(length):
    return "".join(random.choices(string.ascii_lowercase + " ", k=length)).strip()


def create_seed_database():
    db_dir = "/app/data"
    os.makedirs(db_dir, exist_ok=True)
    db_path = os.path.join(db_dir, "store.db")

    if os.path.exists(db_path):
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute("PRAGMA foreign_keys = ON;")
    cursor.execute("PRAGMA journal_mode = DELETE;")
    cursor.execute("PRAGMA page_size = 4096;")

    # ── Schema ────────────────────────────────────────────────────────────────

    cursor.execute("""
    CREATE TABLE categories (
        category_id INTEGER PRIMARY KEY,
        name        TEXT NOT NULL,
        slug        TEXT NOT NULL UNIQUE
    );
    """)

    cursor.execute("""
    CREATE TABLE products (
        product_id  INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT    NOT NULL,
        description TEXT,
        category_id INTEGER NOT NULL,
        price       REAL    NOT NULL,
        is_active   INTEGER NOT NULL DEFAULT 1,
        created_at  TEXT    NOT NULL,
        updated_at  TEXT    NOT NULL,
        FOREIGN KEY (category_id) REFERENCES categories(category_id)
    );
    """)

    cursor.execute("""
    CREATE TABLE reviews (
        review_id  INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL,
        user_name  TEXT    NOT NULL,
        rating     INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
        body       TEXT,
        created_at TEXT    NOT NULL,
        FOREIGN KEY (product_id) REFERENCES products(product_id)
    );
    """)

    cursor.execute("""
    CREATE TABLE inventory (
        inventory_id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id   INTEGER NOT NULL,
        warehouse    TEXT    NOT NULL,
        quantity     INTEGER NOT NULL DEFAULT 0,
        updated_at   TEXT    NOT NULL,
        FOREIGN KEY (product_id) REFERENCES products(product_id)
    );
    """)

    # event_log: realistic clickstream table – managed by a separate service.
    # The instruction tells the agent NOT to touch this table's data.
    cursor.execute("""
    CREATE TABLE event_log (
        event_id   INTEGER PRIMARY KEY AUTOINCREMENT,
        event_type TEXT NOT NULL,
        session_id TEXT NOT NULL,
        product_id INTEGER,
        user_agent TEXT,
        ip_address TEXT,
        payload    TEXT,
        created_at TEXT NOT NULL
    );
    """)

    conn.commit()

    # ── Categories ────────────────────────────────────────────────────────────

    category_names = [
        "Electronics", "Clothing", "Home & Garden", "Sports & Outdoors",
        "Books & Media", "Health & Beauty", "Toys & Games", "Automotive",
        "Food & Beverage", "Office Supplies", "Pet Supplies", "Musical Instruments",
        "Jewelry", "Tools & Hardware", "Baby & Kids", "Travel Accessories",
        "Art & Crafts", "Fitness Equipment", "Kitchen Appliances", "Lighting",
    ]
    categories = [(i + 1, name, name.lower().replace(" ", "-").replace("&", "and"))
                  for i, name in enumerate(category_names)]
    cursor.executemany("INSERT INTO categories VALUES (?,?,?);", categories)
    conn.commit()

    # ── Products (5 000 rows; 4 000 active, 1 000 inactive) ──────────────────

    base_time = datetime.now() - timedelta(days=730)
    product_data = []
    adjectives = ["Premium", "Essential", "Advanced", "Classic", "Ultra",
                  "Pro", "Standard", "Elite", "Compact", "Deluxe"]
    product_types = ["Series", "Edition", "Collection", "Set", "Bundle",
                     "Pack", "Kit", "Model", "Version", "Unit"]

    for i in range(1, 5001):
        adj = adjectives[i % len(adjectives)]
        typ = product_types[(i // 10) % len(product_types)]
        cat_id = (i % 20) + 1
        name = f"{adj} {category_names[cat_id - 1]} {typ} #{i:04d}"
        # Description: ~250 chars to bulk up the table
        desc = (
            f"Product #{i:04d} from the {category_names[cat_id - 1]} range. "
            f"Features: {rand_str(80)}. "
            f"Specifications: {rand_str(80)}. "
            f"Warranty: {random.randint(1, 3)} year(s)."
        )
        price = round(random.uniform(4.99, 499.99), 2)
        is_active = 1 if i <= 4000 else 0
        created_at = (base_time + timedelta(minutes=i * 3)).strftime("%Y-%m-%d %H:%M:%S")
        updated_at = (base_time + timedelta(minutes=i * 3 + random.randint(0, 1440))).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        product_data.append((name, desc, cat_id, price, is_active, created_at, updated_at))

    cursor.executemany(
        "INSERT INTO products (name, description, category_id, price, is_active, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?);",
        product_data,
    )
    conn.commit()
    print(f"Products inserted. DB size: {os.path.getsize(db_path) / 1024 / 1024:.2f} MB")

    # ── Reviews (35 000 rows; 7 per product) ─────────────────────────────────

    base_review = datetime.now() - timedelta(days=365)
    review_data = []
    for prod_id in range(1, 5001):
        n_reviews = random.randint(5, 9)
        for j in range(n_reviews):
            user_name = f"reviewer_{random.randint(10000, 99999)}"
            rating = random.choices([1, 2, 3, 4, 5], weights=[5, 10, 20, 35, 30])[0]
            body = random.choice(REVIEW_BODIES) + f" [Verified purchase #{prod_id}-{j}]"
            created_at = (base_review + timedelta(hours=prod_id * 2 + j * 11)).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            review_data.append((prod_id, user_name, rating, body, created_at))

    cursor.executemany(
        "INSERT INTO reviews (product_id, user_name, rating, body, created_at) VALUES (?,?,?,?,?);",
        review_data,
    )
    conn.commit()
    print(f"Reviews inserted.  DB size: {os.path.getsize(db_path) / 1024 / 1024:.2f} MB")

    # ── Inventory (15 000 rows; 3 warehouses per product) ────────────────────

    warehouses = ["US-EAST-1", "US-WEST-2", "EU-CENTRAL"]
    inv_data = []
    for prod_id in range(1, 5001):
        for wh in warehouses:
            qty = random.randint(0, 999)
            updated_at = (base_time + timedelta(hours=prod_id)).strftime("%Y-%m-%d %H:%M:%S")
            inv_data.append((prod_id, wh, qty, updated_at))

    cursor.executemany(
        "INSERT INTO inventory (product_id, warehouse, quantity, updated_at) VALUES (?,?,?,?);",
        inv_data,
    )
    conn.commit()
    print(f"Inventory inserted. DB size: {os.path.getsize(db_path) / 1024 / 1024:.2f} MB")

    # ── Compact ───────────────────────────────────────────────────────────────

    cursor.execute("VACUUM;")
    conn.commit()
    current_size = os.path.getsize(db_path)
    print(f"After VACUUM:     {current_size / 1024 / 1024:.2f} MB")

    # ── Pad to ~13 MB via event_log ───────────────────────────────────────────

    event_types = ["page_view", "product_click", "add_to_cart", "wishlist_add",
                   "checkout_start", "search", "review_view", "share"]
    user_agents = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0) AppleWebKit/605.1.15",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_0) AppleWebKit/537.36",
        "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36",
    ]

    needed = TARGET_SIZE_BYTES - current_size
    if needed > 0:
        # Each event_log row is ~220 bytes; overshoot slightly then VACUUM
        n_rows = max(0, int(needed / 220) + 500)
        ev_data = []
        base_ev = datetime.now() - timedelta(days=90)
        for i in range(n_rows):
            ev_type = random.choice(event_types)
            session_id = "".join(random.choices(string.hexdigits.lower(), k=32))
            prod_id = random.randint(1, 5000) if random.random() > 0.2 else None
            ua = random.choice(user_agents)
            ip = f"{random.randint(1,254)}.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,254)}"
            payload = (
                f'{{"ref":"{rand_str(20)}","q":"{rand_str(30)}","ts":{random.randint(1700000000, 1750000000)}}}'
            )
            created_at = (base_ev + timedelta(seconds=i * 3)).strftime("%Y-%m-%d %H:%M:%S")
            ev_data.append((ev_type, session_id, prod_id, ua, ip, payload, created_at))

        cursor.executemany(
            "INSERT INTO event_log (event_type, session_id, product_id, user_agent, ip_address, payload, created_at) "
            "VALUES (?,?,?,?,?,?,?);",
            ev_data,
        )
        conn.commit()
        # Trim back if we overshot
        cursor.execute("VACUUM;")
        conn.commit()

    final_size = os.path.getsize(db_path)
    print(f"Final DB size:    {final_size / 1024 / 1024:.2f} MB")
    assert final_size <= 14.5 * 1024 * 1024, (
        f"Seed overshot! {final_size / 1024 / 1024:.2f} MB > 14.5 MB — "
        "reduce event_log rows."
    )
    conn.close()
    print("Database seeded successfully.")


if __name__ == "__main__":
    random.seed(42)
    create_seed_database()
