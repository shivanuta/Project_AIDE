
import sqlite3
from pathlib import Path

# Project directory
BASE_DIR = Path(__file__).resolve().parent.parent

# Database directory
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

DB_PATH = DATA_DIR / "vajraa.db"


def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():

    connection = get_connection()

    try:
        cursor = connection.cursor()

        # 1. Product categories
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE
            )
        """)

        # 2. Units
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS units (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                abbreviation TEXT NOT NULL UNIQUE
            )
        """)

        # 3. Suppliers
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS suppliers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT,
                gstin TEXT,
                address TEXT
            )
        """)

        # 4. Customers
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT,
                gstin TEXT,
                address TEXT
            )
        """)

        # Migration: add additional supplier details
        supplier_columns = {
            row["name"]
            for row in cursor.execute(
                "PRAGMA table_info(suppliers)"
            ).fetchall()
        }

        new_supplier_columns = {
            "contact_person": "TEXT",
            "email": "TEXT",
            "pan": "TEXT",
            "state": "TEXT",
            "pincode": "TEXT",
            "is_active": "INTEGER NOT NULL DEFAULT 1"
        }

        for column_name, column_type in new_supplier_columns.items():
            if column_name not in supplier_columns:
                cursor.execute(
                    f"ALTER TABLE suppliers ADD COLUMN {column_name} {column_type}"
                )

        # Migration: add state and pincode to customers
        customer_columns = {
            row["name"]
            for row in cursor.execute(
                "PRAGMA table_info(customers)"
            ).fetchall()
        }

        new_customer_columns = {
            "state": "TEXT",
            "pincode": "TEXT"
        }

        for column_name, column_type in new_customer_columns.items():
            if column_name not in customer_columns:
                cursor.execute(
                    f"ALTER TABLE customers ADD COLUMN {column_name} {column_type}"
                )
        # Migration: enforce unique normalized GSTIN values.
        # Empty and NULL GSTIN values remain allowed.
        cursor.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_customers_gstin_normalized
            ON customers (UPPER(TRIM(gstin)))
            WHERE gstin IS NOT NULL
              AND TRIM(gstin) != ''
        """)
                # Migration: enforce unique normalized supplier GSTIN values.
        # Empty and NULL GSTIN values remain allowed.
        cursor.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_suppliers_gstin_normalized
            ON suppliers (UPPER(TRIM(gstin)))
            WHERE gstin IS NOT NULL
              AND TRIM(gstin) != ''
        """)

        # Migration: enforce unique normalized supplier PAN values.
        # Empty and NULL PAN values remain allowed.
        cursor.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_suppliers_pan_normalized
            ON suppliers (UPPER(TRIM(pan)))
            WHERE pan IS NOT NULL
              AND TRIM(pan) != ''
        """)
        # 5. Products
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT UNIQUE,
                name TEXT NOT NULL,
                brand TEXT,

                category_id INTEGER,
                stock_unit_id INTEGER,

                hsn_code TEXT,

                mrp_paise INTEGER NOT NULL,
                purchase_cost_paise INTEGER NOT NULL DEFAULT 0,

                gst_rate_bps INTEGER NOT NULL,
                target_margin_bps INTEGER NOT NULL,
                minimum_margin_bps INTEGER NOT NULL DEFAULT 0,

                is_active INTEGER DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (category_id)
                    REFERENCES categories(id),

                FOREIGN KEY (stock_unit_id)
                    REFERENCES units(id),

                CHECK (mrp_paise >= 0),
                CHECK (purchase_cost_paise >= 0),
                CHECK (gst_rate_bps >= 0),
                CHECK (target_margin_bps >= 0),
                CHECK (target_margin_bps < 10000),
                CHECK (minimum_margin_bps >= 0),
                CHECK (minimum_margin_bps < 10000)
            )
        """)

        # Migration: add minimum margin to an older products table
        columns = [
            row["name"]
            for row in cursor.execute(
                "PRAGMA table_info(products)"
            ).fetchall()
        ]

        if "minimum_margin_bps" not in columns:
            cursor.execute("""
                ALTER TABLE products
                ADD COLUMN minimum_margin_bps INTEGER NOT NULL DEFAULT 0
            """)

        # Migration: add product selling price fields
        product_columns = {
            row["name"]
            for row in cursor.execute(
                "PRAGMA table_info(products)"
            ).fetchall()
        }

        new_product_columns = {
            "selling_price_paise": "INTEGER NOT NULL DEFAULT 0",
            "selling_price_mode": "TEXT NOT NULL DEFAULT 'AUTO'",
            "selling_price_updated_at": "TEXT"
        }

        for column_name, column_type in new_product_columns.items():
            if column_name not in product_columns:
                cursor.execute(
                    f"ALTER TABLE products ADD COLUMN {column_name} {column_type}"
                )


        # 6. Wire brands
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS brands (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                is_active INTEGER NOT NULL DEFAULT 1
            )
        """)

        # Insert default wire brands
        cursor.executemany(
            """
            INSERT OR IGNORE INTO brands (name)
            VALUES (?)
            """,
            [
                ("Polycab",),
                ("OCI",),
                ("UltraVolt",),
            ]
        )

        # 7. Wire product series
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS wire_series (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                brand_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                description TEXT,

                FOREIGN KEY (brand_id)
                    REFERENCES brands(id),

                UNIQUE (brand_id, name)
            )
        """)

        # 8. Wire technical specifications
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS wire_specifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL UNIQUE,
                wire_series_id INTEGER NOT NULL,

                size_sqmm REAL NOT NULL,
                conductor_class TEXT,
                conductor_material TEXT,
                copper_purity_percent REAL,

                strand_count INTEGER,
                strand_diameter_mm REAL,

                insulation_type TEXT,
                insulation_thickness_mm REAL,

                voltage_rating_v INTEGER,
                max_operating_temp_c INTEGER,
                standard TEXT,

                packing_length_m INTEGER NOT NULL,
                colour TEXT NOT NULL,

                manufacturer_product_code TEXT,
                specification_source TEXT,
                verified_on TEXT,

                FOREIGN KEY (product_id)
                    REFERENCES products(id),

                FOREIGN KEY (wire_series_id)
                    REFERENCES wire_series(id),

                CHECK (size_sqmm > 0),
                CHECK (packing_length_m > 0),
                CHECK (
                    conductor_class IS NULL
                    OR conductor_class IN ('Class 2', 'Class 5')
                )
            )
        """)

        # 9. Product unit conversions
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS product_unit_conversions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                unit_id INTEGER NOT NULL,
                conversion_factor REAL NOT NULL,

                FOREIGN KEY (product_id)
                    REFERENCES products(id),

                FOREIGN KEY (unit_id)
                    REFERENCES units(id),

                UNIQUE (product_id, unit_id),
                CHECK (conversion_factor > 0)
            )
        """)

        # 10. Purchase bills
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS purchases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                supplier_id INTEGER NOT NULL,
                invoice_number TEXT,
                invoice_date TEXT,
                total_amount_paise INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (supplier_id)
                    REFERENCES suppliers(id)
            )
        """)

        # 11. Purchased products
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS purchase_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                purchase_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,

                quantity REAL NOT NULL,
                purchase_unit_id INTEGER NOT NULL,
                stock_quantity REAL NOT NULL,
                conversion_factor REAL NOT NULL,

                unit_cost_paise INTEGER NOT NULL,
                gst_rate_bps INTEGER NOT NULL,
                input_gst_paise INTEGER NOT NULL DEFAULT 0,

                FOREIGN KEY (purchase_id)
                    REFERENCES purchases(id),

                FOREIGN KEY (product_id)
                    REFERENCES products(id),

                FOREIGN KEY (purchase_unit_id)
                    REFERENCES units(id)
            )
        """)

        # 12. Additional purchase expenses
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS purchase_expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                purchase_id INTEGER NOT NULL,

                expense_type TEXT NOT NULL,
                description TEXT,

                amount_paise INTEGER NOT NULL,
                recoverable_gst_paise INTEGER DEFAULT 0,

                FOREIGN KEY (purchase_id)
                    REFERENCES purchases(id),

                CHECK (amount_paise >= 0)
            )
        """)

        # 13. Allocate expenses to purchased products
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS expense_allocations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                expense_id INTEGER NOT NULL,
                purchase_item_id INTEGER NOT NULL,

                allocated_amount_paise INTEGER NOT NULL,

                FOREIGN KEY (expense_id)
                    REFERENCES purchase_expenses(id),

                FOREIGN KEY (purchase_item_id)
                    REFERENCES purchase_items(id),

                UNIQUE (expense_id, purchase_item_id),

                CHECK (allocated_amount_paise >= 0)
            )
        """)

        # 14. Stock movement history
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS stock_movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                product_id INTEGER NOT NULL,
                movement_type TEXT NOT NULL,

                quantity REAL NOT NULL,
                reference_type TEXT,
                reference_id INTEGER,
                reason TEXT,

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (product_id)
                    REFERENCES products(id)
            )
        """)
        # Migration: add reason to stock movements
        stock_columns = {
            row["name"]
            for row in cursor.execute(
                 "PRAGMA table_info(stock_movements)"
            ).fetchall()
        }

        if "reason" not in stock_columns:
            cursor.execute("""
                ALTER TABLE stock_movements
                ADD COLUMN reason TEXT
            """)
        # 15. Product cost history
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS product_cost_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                product_id INTEGER NOT NULL,
                purchase_item_id INTEGER,

                purchase_cost_paise INTEGER NOT NULL,
                allocated_expense_paise INTEGER NOT NULL,
                landed_cost_paise INTEGER NOT NULL,

                recorded_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (product_id)
                    REFERENCES products(id),

                FOREIGN KEY (purchase_item_id)
                    REFERENCES purchase_items(id)
            )
        """)

        # 16. Product selling price history
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS product_price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                product_id INTEGER NOT NULL,

                previous_price_paise INTEGER,
                new_price_paise INTEGER NOT NULL,

                previous_mode TEXT,
                new_mode TEXT NOT NULL,

                change_reason TEXT,
                changed_by TEXT NOT NULL DEFAULT 'SYSTEM',

                changed_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (product_id)
                    REFERENCES products(id),

                CHECK (new_price_paise >= 0),

                CHECK (
                    previous_price_paise IS NULL
                    OR previous_price_paise >= 0
                ),

                CHECK (
                    previous_mode IS NULL
                    OR previous_mode IN ('AUTO', 'MANUAL')
                ),

                CHECK (new_mode IN ('AUTO', 'MANUAL'))
            )
        """)

        # 17. Sales invoices
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                invoice_number TEXT NOT NULL UNIQUE,
                customer_id INTEGER NOT NULL,
                invoice_date TEXT NOT NULL,

                subtotal_paise INTEGER NOT NULL DEFAULT 0,
                discount_paise INTEGER NOT NULL DEFAULT 0,
                taxable_amount_paise INTEGER NOT NULL DEFAULT 0,
                gst_amount_paise INTEGER NOT NULL DEFAULT 0,
                total_amount_paise INTEGER NOT NULL DEFAULT 0,

                status TEXT NOT NULL DEFAULT 'COMPLETED',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (customer_id)
                    REFERENCES customers(id),

                CHECK (subtotal_paise >= 0),
                CHECK (discount_paise >= 0),
                CHECK (taxable_amount_paise >= 0),
                CHECK (gst_amount_paise >= 0),
                CHECK (total_amount_paise >= 0),

                CHECK (status IN ('COMPLETED', 'CANCELLED'))
            )
        """)

        # 18. Sales invoice items
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sales_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                sale_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,

                product_name TEXT NOT NULL,
                sku TEXT,
                hsn_code TEXT,

                quantity REAL NOT NULL,
                unit_price_paise INTEGER NOT NULL,
                discount_bps INTEGER NOT NULL DEFAULT 0,

                subtotal_paise INTEGER NOT NULL,
                discount_paise INTEGER NOT NULL,
                taxable_amount_paise INTEGER NOT NULL,

                gst_rate_bps INTEGER NOT NULL,
                gst_amount_paise INTEGER NOT NULL,
                total_amount_paise INTEGER NOT NULL,

                FOREIGN KEY (sale_id)
                    REFERENCES sales(id),

                FOREIGN KEY (product_id)
                    REFERENCES products(id),

                CHECK (quantity > 0),
                CHECK (unit_price_paise >= 0),
                CHECK (discount_bps BETWEEN 0 AND 10000),
                CHECK (gst_rate_bps BETWEEN 0 AND 10000)
            )
        """)

        # Migration: add GST tax breakup to sales invoices
        sales_columns = {
            row["name"]
            for row in cursor.execute(
                "PRAGMA table_info(sales)"
            ).fetchall()
        }

        new_sales_columns = {
            "place_of_supply_state": "TEXT",
            "supply_type": "TEXT",
            "cgst_paise": "INTEGER NOT NULL DEFAULT 0",
            "sgst_paise": "INTEGER NOT NULL DEFAULT 0",
            "igst_paise": "INTEGER NOT NULL DEFAULT 0"
        }

        for column_name, column_type in new_sales_columns.items():
            if column_name not in sales_columns:
                cursor.execute(
                    f"ALTER TABLE sales ADD COLUMN {column_name} {column_type}"
                )

        # Migration: add GST tax breakup to sales invoice items
        sales_item_columns = {
            row["name"]
            for row in cursor.execute(
                "PRAGMA table_info(sales_items)"
            ).fetchall()
        }

        new_sales_item_columns = {
            "cgst_paise": "INTEGER NOT NULL DEFAULT 0",
            "sgst_paise": "INTEGER NOT NULL DEFAULT 0",
            "igst_paise": "INTEGER NOT NULL DEFAULT 0"
        }

        for column_name, column_type in new_sales_item_columns.items():
            if column_name not in sales_item_columns:
                cursor.execute(
                    f"ALTER TABLE sales_items ADD COLUMN {column_name} {column_type}"
                )

        # 19. Company profile
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS company_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                legal_name TEXT NOT NULL,
                gstin TEXT NOT NULL,
                address TEXT NOT NULL,
                city TEXT,
                state TEXT NOT NULL,
                pincode TEXT NOT NULL,
                logo_path TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Insert Vajraa default company details
        cursor.execute("""
            INSERT OR IGNORE INTO company_profile (
                id,
                legal_name,
                gstin,
                address,
                city,
                state,
                pincode,
                logo_path
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            1,
            "Vajraa Building Solutions",
            "36BEVPV7984N1ZV",
            "804, Pragathi Nagar",
            "Hyderabad",
            "Telangana",
            "500090",
            "static/branding/vajraa-logo.webp"
        ))

        connection.commit()
        print("Vajraa database initialized successfully!")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()
