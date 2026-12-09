"""Idempotent database seeder for catalog products and inventory."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.product import Inventory, Product


SEED_PRODUCTS: list[dict] = [
    {
        "sku": "ELEC-KB-001",
        "name": "Keychron K8 Pro Wireless Mechanical Keyboard",
        "description": "Hot-swappable RGB mechanical keyboard with QMK/VIA support and tactile brown switches.",
        "category": "electronics",
        "price_cents": 9900,
        "stock_quantity": 25,
        "image_url": "/products/keyboard.svg",
        "attributes": {"brand": "Keychron", "connectivity": "Bluetooth / USB-C", "layout": "TKL", "rating": 4.8},
    },
    {
        "sku": "ELEC-MS-002",
        "name": "Logitech MX Master 3S Wireless Mouse",
        "description": "Ergonomic productivity mouse with 8000 DPI darkfield sensor and quiet clicks.",
        "category": "electronics",
        "price_cents": 9999,
        "stock_quantity": 18,
        "image_url": "/products/mouse.svg",
        "attributes": {"brand": "Logitech", "dpi": 8000, "color": "Graphite", "rating": 4.9},
    },
    {
        "sku": "PHONE-SAM-M35",
        "name": "Samsung Galaxy M35 5G (128GB, Moonlight Blue)",
        "description": "6.6-inch 120Hz sAMOLED display, 6000mAh battery, 50MP OIS triple camera, Exynos 1380.",
        "category": "smartphones",
        "price_cents": 21900,
        "stock_quantity": 22,
        "image_url": "/products/phone-blue.svg",
        "attributes": {"brand": "Samsung", "ram": "6GB", "storage": "128GB", "battery": "6000mAh", "5g": True, "rating": 4.6},
    },
    {
        "sku": "PHONE-SAM-A35",
        "name": "Samsung Galaxy A35 5G (256GB, Awesome Navy)",
        "description": "Gorilla Glass Victus+, IP67 water resistance, 120Hz Super AMOLED, 50MP Nightography.",
        "category": "smartphones",
        "price_cents": 24900,
        "stock_quantity": 14,
        "image_url": "/products/phone-navy.svg",
        "attributes": {"brand": "Samsung", "ram": "8GB", "storage": "256GB", "ip_rating": "IP67", "5g": True, "rating": 4.7},
    },
    {
        "sku": "PHONE-SAM-S24",
        "name": "Samsung Galaxy S24 5G Flagship (256GB, Onyx Black)",
        "description": "Dynamic AMOLED 2X display, Galaxy AI suite, 50MP pro-grade camera, aluminum frame.",
        "category": "smartphones",
        "price_cents": 79900,
        "stock_quantity": 8,
        "image_url": "/products/phone-black.svg",
        "attributes": {"brand": "Samsung", "ram": "8GB", "storage": "256GB", "ai": "Galaxy AI", "5g": True, "rating": 4.9},
    },
    {
        "sku": "AUDIO-HP-003",
        "name": "Sony WH-1000XM5 Noise Canceling Headphones",
        "description": "Over-ear wireless headphones with industry-leading ANC and 30-hour battery life.",
        "category": "audio",
        "price_cents": 34900,
        "stock_quantity": 10,
        "image_url": "/products/headphones.svg",
        "attributes": {"brand": "Sony", "anc": True, "battery_hours": 30, "rating": 4.8},
    },
    {
        "sku": "FASH-SHOE-010",
        "name": "Nike Air Zoom Pegasus 41 Running Shoes",
        "description": "Responsive dual Air Zoom units with ReactX foam midsole for daily road running.",
        "category": "fashion",
        "price_cents": 13900,
        "stock_quantity": 30,
        "image_url": "/products/sneakers.svg",
        "attributes": {"brand": "Nike", "sizes": ["UK 7", "UK 8", "UK 9", "UK 10"], "color": "Volt / Obsidian", "rating": 4.7},
    },
    {
        "sku": "FASH-WATCH-011",
        "name": "Fossil Minimalist Chronograph Leather Watch",
        "description": "44mm stainless steel case with genuine tan leather strap and water resistance up to 50m.",
        "category": "fashion",
        "price_cents": 12500,
        "stock_quantity": 16,
        "image_url": "/products/watch.svg",
        "attributes": {"brand": "Fossil", "strap": "Genuine Leather", "case_mm": 44, "rating": 4.5},
    },
    {
        "sku": "OFFICE-NB-004",
        "name": "Leuchtturm1917 Hardcover Dotted Notebook A5",
        "description": "251 numbered ink-proof pages, 80gsm paper, ideal for technical notes and planning.",
        "category": "office",
        "price_cents": 2450,
        "stock_quantity": 60,
        "image_url": "/products/notebook.svg",
        "attributes": {"brand": "Leuchtturm1917", "size": "A5", "ruling": "Dotted", "rating": 4.8},
    },
    {
        "sku": "OFFICE-PEN-005",
        "name": "Pilot G2 Premium Gel Rollerball Pens (12-Pack)",
        "description": "Smooth-writing retractable gel ink pens, 0.7mm fine point, black ink.",
        "category": "office",
        "price_cents": 1699,
        "stock_quantity": 80,
        "image_url": "/products/pens.svg",
        "attributes": {"brand": "Pilot", "tip_size": "0.7mm", "pack_size": 12, "rating": 4.7},
    },
    {
        "sku": "ACC-HUB-006",
        "name": "Anker 7-in-1 USB-C Hub Adapter",
        "description": "4K HDMI, 100W Power Delivery, SD/microSD card reader, and dual USB-A 3.0 ports.",
        "category": "accessories",
        "price_cents": 3599,
        "stock_quantity": 40,
        "image_url": "/products/hub.svg",
        "attributes": {"brand": "Anker", "power_delivery_w": 100, "rating": 4.6},
    },
    {
        "sku": "ACC-STD-007",
        "name": "Rain Design mStand Aluminum Laptop Stand",
        "description": "Single-piece anodized aluminum stand elevating laptops by 5.9 inches for ergonomic posture.",
        "category": "accessories",
        "price_cents": 4990,
        "stock_quantity": 15,
        "image_url": "/products/stand.svg",
        "attributes": {"brand": "Rain Design", "material": "Aluminum", "rating": 4.8},
    },
    {
        "sku": "HOME-MUG-008",
        "name": "Ember Temperature Control Smart Mug 2 (14 oz)",
        "description": "App-controlled heated ceramic mug keeping coffee between 120F and 145F.",
        "category": "home",
        "price_cents": 14995,
        "stock_quantity": 0,  # Intentionally out of stock for availability testing
        "image_url": "/products/mug.svg",
        "attributes": {"brand": "Ember", "capacity_oz": 14, "rating": 4.5},
    },
]


def seed_catalog(db: Session) -> dict[str, int]:
    """Insert missing seed products (or backfill image_url) and inventory records idempotently."""
    created = 0
    skipped = 0

    for item in SEED_PRODUCTS:
        existing = db.execute(
            select(Product).where(Product.sku == item["sku"])
        ).scalar_one_or_none()
        if existing:
            if not existing.image_url and item.get("image_url"):
                existing.image_url = item["image_url"]
            skipped += 1
            continue

        product = Product(
            sku=item["sku"],
            name=item["name"],
            description=item["description"],
            category=item["category"],
            price_cents=item["price_cents"],
            currency="usd",
            image_url=item.get("image_url"),
            attributes=item["attributes"],
            is_active=True,
        )
        db.add(product)
        db.flush()

        inventory = Inventory(
            product_id=product.id,
            stock_quantity=item["stock_quantity"],
            reserved_quantity=0,
        )
        db.add(inventory)
        created += 1

    db.commit()
    return {"created": created, "skipped": skipped}


if __name__ == "__main__":
    with SessionLocal() as session:
        summary = seed_catalog(session)
        print(f"Seed complete: {summary}")
