
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import List

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.database import get_connection

router = APIRouter(
    prefix="/sales",
    tags=["Sales"]
)


# --------------------------------
# REQUEST MODELS
# --------------------------------

class SaleItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0)
    discount_bps: int = Field(default=0, ge=0, le=10000)


class SaleCreate(BaseModel):
    invoice_number: str = Field(min_length=1, max_length=100)
    customer_id: int = Field(gt=0)
    invoice_date: date = Field(default_factory=date.today)
    place_of_supply_state: str | None = None
    items: List[SaleItemCreate] = Field(min_length=1)


# --------------------------------
# MONEY AND STATE HELPERS
# --------------------------------

def round_paise(value: Decimal) -> int:
    return int(
        value.quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP
        )
    )


def normalize_state(state: str) -> str:
    return " ".join(state.strip().lower().split())


# --------------------------------
# CREATE SALES INVOICE
# --------------------------------

@router.post("/")
def create_sale(data: SaleCreate):

    connection = get_connection()

    try:
        cursor = connection.cursor()

        # Start transaction to protect stock
        cursor.execute("BEGIN IMMEDIATE")

        # Prevent duplicate product entries
        product_ids = [item.product_id for item in data.items]

        if len(product_ids) != len(set(product_ids)):
            raise HTTPException(
                status_code=400,
                detail="Duplicate products are not allowed in one invoice"
            )

        # Get customer details
        customer = cursor.execute("""
            SELECT id, name, state, pincode
            FROM customers
            WHERE id = ?
        """, (data.customer_id,)).fetchone()

        if not customer:
            raise HTTPException(
                status_code=404,
                detail="Customer not found"
            )

        # Get company state
        company = cursor.execute("""
            SELECT state
            FROM company_profile
            WHERE id = 1
        """).fetchone()

        if not company or not company["state"]:
            raise HTTPException(
                status_code=400,
                detail="Company state is not configured"
            )

        # Determine place of supply
        place_of_supply = (
            data.place_of_supply_state.strip()
            if data.place_of_supply_state
            else customer["state"]
        )

        if not place_of_supply:
            raise HTTPException(
                status_code=400,
                detail="Customer state or place of supply is required"
            )

        if not place_of_supply.strip():
            raise HTTPException(
                status_code=400,
                detail="Place of supply cannot be empty"
            )

        # Determine intra-state or inter-state supply
        if normalize_state(company["state"]) == normalize_state(place_of_supply):
            supply_type = "INTRA_STATE"
        else:
            supply_type = "INTER_STATE"

        # Check duplicate invoice number
        existing_invoice = cursor.execute("""
            SELECT id
            FROM sales
            WHERE invoice_number = ?
        """, (data.invoice_number.strip(),)).fetchone()

        if existing_invoice:
            raise HTTPException(
                status_code=400,
                detail="Invoice number already exists"
            )

        # Prepare invoice calculations
        prepared_items = []

        subtotal_paise = 0
        discount_total_paise = 0
        taxable_total_paise = 0
        gst_total_paise = 0
        cgst_total_paise = 0
        sgst_total_paise = 0
        igst_total_paise = 0
        grand_total_paise = 0

        for item in data.items:

            product = cursor.execute("""
                SELECT
                    id,
                    sku,
                    name,
                    hsn_code,
                    selling_price_paise,
                    gst_rate_bps,
                    is_active
                FROM products
                WHERE id = ?
            """, (item.product_id,)).fetchone()

            if not product or not product["is_active"]:
                raise HTTPException(
                    status_code=404,
                    detail=f"Active product not found: {item.product_id}"
                )

            selling_price = product["selling_price_paise"]

            if selling_price <= 0:
                raise HTTPException(
                    status_code=400,
                    detail=f"Selling price not configured for {product['name']}"
                )

            # Check available stock
            stock = cursor.execute("""
                SELECT COALESCE(
                    SUM(
                        CASE
                            WHEN movement_type IN (
                                'SALE',
                                'DAMAGE',
                                'ADJUSTMENT_OUT'
                            )
                            THEN -quantity
                            ELSE quantity
                        END
                    ), 0
                ) AS available_stock
                FROM stock_movements
                WHERE product_id = ?
            """, (item.product_id,)).fetchone()

            available_stock = Decimal(str(stock["available_stock"]))
            quantity = item.quantity

            if quantity > available_stock:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Insufficient stock for {product['name']}. "
                        f"Available: {available_stock}, "
                        f"Requested: {quantity}"
                    )
                )

            # Calculate line amount
            line_subtotal = round_paise(
                Decimal(selling_price) * quantity
            )

            discount = round_paise(
                Decimal(line_subtotal)
                * Decimal(item.discount_bps)
                / Decimal(10000)
            )

            taxable_amount = line_subtotal - discount

            gst_amount = round_paise(
                Decimal(taxable_amount)
                * Decimal(product["gst_rate_bps"])
                / Decimal(10000)
            )

            # Split GST based on place of supply
            if supply_type == "INTRA_STATE":
                cgst_amount = round_paise(
                    Decimal(gst_amount) / Decimal(2)
                )
                sgst_amount = gst_amount - cgst_amount
                igst_amount = 0
            else:
                cgst_amount = 0
                sgst_amount = 0
                igst_amount = gst_amount

            line_total = taxable_amount + gst_amount

            prepared_items.append({
                "product_id": product["id"],
                "product_name": product["name"],
                "sku": product["sku"],
                "hsn_code": product["hsn_code"],
                "quantity": float(quantity),
                "unit_price_paise": selling_price,
                "discount_bps": item.discount_bps,
                "subtotal_paise": line_subtotal,
                "discount_paise": discount,
                "taxable_amount_paise": taxable_amount,
                "gst_rate_bps": product["gst_rate_bps"],
                "gst_amount_paise": gst_amount,
                "cgst_paise": cgst_amount,
                "sgst_paise": sgst_amount,
                "igst_paise": igst_amount,
                "total_amount_paise": line_total
            })

            subtotal_paise += line_subtotal
            discount_total_paise += discount
            taxable_total_paise += taxable_amount
            gst_total_paise += gst_amount
            cgst_total_paise += cgst_amount
            sgst_total_paise += sgst_amount
            igst_total_paise += igst_amount
            grand_total_paise += line_total

        # Create invoice header
        cursor.execute("""
            INSERT INTO sales (
                invoice_number,
                customer_id,
                invoice_date,
                subtotal_paise,
                discount_paise,
                taxable_amount_paise,
                gst_amount_paise,
                total_amount_paise,
                status,
                place_of_supply_state,
                supply_type,
                cgst_paise,
                sgst_paise,
                igst_paise
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            data.invoice_number.strip(),
            data.customer_id,
            data.invoice_date.isoformat(),
            subtotal_paise,
            discount_total_paise,
            taxable_total_paise,
            gst_total_paise,
            grand_total_paise,
            "COMPLETED",
            place_of_supply,
            supply_type,
            cgst_total_paise,
            sgst_total_paise,
            igst_total_paise
        ))

        sale_id = cursor.lastrowid

        # Save invoice items and deduct stock
        for item in prepared_items:

            cursor.execute("""
                INSERT INTO sales_items (
                    sale_id,
                    product_id,
                    product_name,
                    sku,
                    hsn_code,
                    quantity,
                    unit_price_paise,
                    discount_bps,
                    subtotal_paise,
                    discount_paise,
                    taxable_amount_paise,
                    gst_rate_bps,
                    gst_amount_paise,
                    total_amount_paise,
                    cgst_paise,
                    sgst_paise,
                    igst_paise
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                sale_id,
                item["product_id"],
                item["product_name"],
                item["sku"],
                item["hsn_code"],
                item["quantity"],
                item["unit_price_paise"],
                item["discount_bps"],
                item["subtotal_paise"],
                item["discount_paise"],
                item["taxable_amount_paise"],
                item["gst_rate_bps"],
                item["gst_amount_paise"],
                item["total_amount_paise"],
                item["cgst_paise"],
                item["sgst_paise"],
                item["igst_paise"]
            ))

            # Record stock OUT movement
            cursor.execute("""
                INSERT INTO stock_movements (
                    product_id,
                    movement_type,
                    quantity,
                    reference_type,
                    reference_id,
                    reason
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                item["product_id"],
                "SALE",
                item["quantity"],
                "SALE",
                sale_id,
                f"Sales invoice {data.invoice_number}"
            ))

        # Commit invoice and stock movements together
        connection.commit()

        return {
            "message": "Sales invoice created successfully",
            "sale_id": sale_id,
            "invoice_number": data.invoice_number,
            "customer_name": customer["name"],
            "invoice_date": data.invoice_date.isoformat(),
            "place_of_supply_state": place_of_supply,
            "company_state": company["state"],
            "supply_type": supply_type,
            "items": prepared_items,
            "subtotal_paise": subtotal_paise,
            "discount_paise": discount_total_paise,
            "taxable_amount_paise": taxable_total_paise,
            "gst_amount_paise": gst_total_paise,
            "cgst_paise": cgst_total_paise,
            "sgst_paise": sgst_total_paise,
            "igst_paise": igst_total_paise,
            "total_amount_paise": grand_total_paise,
            "total_amount_rupees": grand_total_paise / 100
        }

    except HTTPException:
        connection.rollback()
        raise

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# --------------------------------
# GET ALL SALES INVOICES
# --------------------------------

@router.get("/")
def get_sales():

    connection = get_connection()

    try:
        cursor = connection.cursor()

        sales = cursor.execute("""
            SELECT
                s.id,
                s.invoice_number,
                s.customer_id,
                c.name AS customer_name,
                s.invoice_date,
                s.subtotal_paise,
                s.discount_paise,
                s.taxable_amount_paise,
                s.gst_amount_paise,
                s.cgst_paise,
                s.sgst_paise,
                s.igst_paise,
                s.place_of_supply_state,
                s.supply_type,
                s.total_amount_paise,
                s.status,
                s.created_at
            FROM sales s
            JOIN customers c ON c.id = s.customer_id
            ORDER BY s.id DESC
        """).fetchall()

        return {
            "total_invoices": len(sales),
            "sales": [
                {
                    **dict(sale),
                    "total_amount_rupees": sale["total_amount_paise"] / 100
                }
                for sale in sales
            ]
        }

    finally:
        connection.close()


# --------------------------------
# GET SALES INVOICE BY ID
# --------------------------------

@router.get("/{sale_id}")
def get_sale_by_id(sale_id: int):

    connection = get_connection()

    try:
        cursor = connection.cursor()

        sale = cursor.execute("""
            SELECT
                s.*,
                c.name AS customer_name,
                c.phone AS customer_phone,
                c.gstin AS customer_gstin,
                c.address AS customer_address,
                c.state AS customer_state,
                c.pincode AS customer_pincode
            FROM sales s
            JOIN customers c ON c.id = s.customer_id
            WHERE s.id = ?
        """, (sale_id,)).fetchone()

        if not sale:
            raise HTTPException(
                status_code=404,
                detail="Sales invoice not found"
            )

        items = cursor.execute("""
            SELECT *
            FROM sales_items
            WHERE sale_id = ?
            ORDER BY id
        """, (sale_id,)).fetchall()

        return {
            "invoice": {
                **dict(sale),
                "subtotal_rupees": sale["subtotal_paise"] / 100,
                "discount_rupees": sale["discount_paise"] / 100,
                "taxable_amount_rupees": sale["taxable_amount_paise"] / 100,
                "gst_amount_rupees": sale["gst_amount_paise"] / 100,
                "cgst_rupees": sale["cgst_paise"] / 100,
                "sgst_rupees": sale["sgst_paise"] / 100,
                "igst_rupees": sale["igst_paise"] / 100,
                "total_amount_rupees": sale["total_amount_paise"] / 100
            },
            "items": [
                {
                    **dict(item),
                    "unit_price_rupees": item["unit_price_paise"] / 100,
                    "gst_amount_rupees": item["gst_amount_paise"] / 100,
                    "cgst_rupees": item["cgst_paise"] / 100,
                    "sgst_rupees": item["sgst_paise"] / 100,
                    "igst_rupees": item["igst_paise"] / 100,
                    "total_amount_rupees": item["total_amount_paise"] / 100
                }
                for item in items
            ]
        }

    finally:
        connection.close()