import time

from sqlalchemy import Column, Float, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
    sessionmaker,
)

DATABASE_PATH = "/app/data/store.db"
DATABASE_URL = f"sqlite:///{DATABASE_PATH}"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
Session = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    pass


class Category(Base):
    __tablename__ = "categories"

    category_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)

    products: Mapped[list["Product"]] = relationship("Product", back_populates="category")


class Product(Base):
    __tablename__ = "products"

    product_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=True)
    category_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("categories.category_id"), nullable=False
    )
    price: Mapped[float] = mapped_column(Float, nullable=False)
    is_active: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[str] = mapped_column(String(30), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(30), nullable=False)

    category: Mapped["Category"] = relationship(
        "Category", back_populates="products", lazy="select"
    )
    reviews: Mapped[list["Review"]] = relationship(
        "Review", back_populates="product", lazy="select"
    )
    inventory_items: Mapped[list["InventoryItem"]] = relationship(
        "InventoryItem", back_populates="product", lazy="select"
    )


class Review(Base):
    __tablename__ = "reviews"

    review_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.product_id"), nullable=False
    )
    user_name: Mapped[str] = mapped_column(String(100), nullable=False)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(30), nullable=False)

    product: Mapped["Product"] = relationship("Product", back_populates="reviews")


class InventoryItem(Base):
    __tablename__ = "inventory"

    inventory_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.product_id"), nullable=False
    )
    warehouse: Mapped[str] = mapped_column(String(50), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(30), nullable=False)

    product: Mapped["Product"] = relationship("Product", back_populates="inventory_items")


def get_product_analytics() -> list[dict]:
    """
    Returns analytics for all active products.

    For each active product the result includes:
      - product_id, name, category (name string), price
      - avg_rating  (float, average of all review ratings)
      - total_stock (int, sum of inventory quantities across all warehouses)

    Performance target: ≤ 2 000 ms end-to-end.
    """
    session = Session()
    try:
        # Load all active products.
        products = session.query(Product).filter(Product.is_active == 1).all()

        analytics = []
        for product in products:
            # Each attribute access below triggers a separate SQL round-trip.
            avg_rating = (
                sum(r.rating for r in product.reviews) / len(product.reviews)
                if product.reviews
                else 0.0
            )
            total_stock = sum(inv.quantity for inv in product.inventory_items)

            analytics.append(
                {
                    "product_id": product.product_id,
                    "name": product.name,
                    "category": product.category.name,
                    "price": product.price,
                    "avg_rating": round(avg_rating, 2),
                    "total_stock": total_stock,
                }
            )

        return analytics
    finally:
        session.close()


if __name__ == "__main__":
    start = time.time()
    data = get_product_analytics()
    elapsed_ms = (time.time() - start) * 1000
    print(f"get_product_analytics() → {len(data)} products in {elapsed_ms:.0f} ms")
    if elapsed_ms > 2000:
        print("WARNING: Response time exceeds 2 000 ms SLA!")
