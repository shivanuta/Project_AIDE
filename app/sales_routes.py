import logging
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Path as ApiPath
from pydantic import BaseModel, Field

from app.auth.dependencies import require_permission
from app.database import get_connection


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/sales",
    tags=["Sales"],
)


# --------------------------------
# REQUEST MODELS
# --------------------------------

class SaleItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, allow_inf_nan=False)
    discount_bps: int = Field(default=0, ge=0, le=10000)


class SaleCreate(BaseModel):
    invoice_number: str = Field(min_length=1, max_length=100)
    customer_id: int = Field(gt=0)
    invoice_date: date = Field(default_factory=date.today)
    place_of_supply_state: str | None = Field(default=None, max_length=100)
    items: List[SaleItemCreate] = Field(min_length=1, max_length=500)


# --------------------------------
# MONEY AND STATE HELPERS
# --------------------------------

def round_paise(value: Decimal) -> int:
    return int(
        value.quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )


def normalize_state(state: str) -> str:
    return " ".join(state.strip().lower().split())


# --------------------------------
# CREATE SALES INVOICE
# --------------------------------

@router.post(
    "/",
    dependencies=[Depends(require_permission("sales.create"))],
)
def create_sale(data: SaleCreate):
    connection = get_connection()

    try:
        cursor = connection.cursor()

        # Serialize invoice creation and stock checks.
        cursor.execute("BEGIN IMMEDIATE")

        invoice_number = data.invoice_number.strip()

        if not invoice_number:
            raise HTTPException(
                status_code=422,
                detail="Invoice number cannot be empty",
            )

        if len(invoice_number) > 100:
            raise HTTPException(
                status_code=422,
                detail="Invoice number cannot exceed 100 characters",
            )

        # Prevent duplicate product rows in one invoice.
        product_ids = [item.product_id for item in data.items]

        if len(product_ids) != len(set(product_ids)):
            raise HTTPException(
                status_code=400,
                detail="Duplicate products are not allowed in one invoice",
            )

        # Validate customer.
        customer = cursor.execute("""
            SELECT id, name, state, pincode
            FROM customers
            WHERE id = ?
        """, (data.customer_id,)).fetchone()

        if not customer:
            raise HTTPException(
                status_code=404,
                detail="Customer not found",
            )

        # Read the configured company state.
        company = cursor.execute("""
            SELECT state
            FROM company_profile
            WHERE id = 1
        """).fetchone()

        if not company or not company["state"] or not company["state"].strip():
            raise HTTPException(
                status_code=400,
                detail="Company state is not configured",
            )

        # Determine place of supply.
        supplied_state = (
            data.place_of_supply_state.strip()
            if data.place_of_supply_state is not None
            else (customer["state"] or "").strip()
        )

        if not supplied_state:
            raise HTTPException(
                status_code=400,
                detail="Customer state or place of supply is required",
            )

        if len(supplied_state) > 100:
            raise HTTPException(
                status_code=422,
                detail="Place of supply cannot exceed 100 characters",
            )

        company_state = company["state"].strip()

        # Determine intra-state or inter-state supply.
        if normalize_state(company_state) == normalize_state(supplied_state):
            supply_type = "INTRA_STATE"
        else:
            supply_type = "INTER_STATE"

        # Check invoice uniqueness case-insensitively.
        existing_invoice = cursor.execute("""
            SELECT id
            FROM sales
            WHERE LOWER(invoice_number) = LOWER(?)
        """, (invoice_number,)).fetchone()

        if existing_invoice:
            raise HTTPException(
                status_code=409,
                detail="Invoice number already exists",
            )

        # Prepare invoice calculations.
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

            if not product or product["is_active"] != 1:
                raise HTTPException(
                    status_code=404,
                    detail=f"Active product not found: {item.product_id}",
                )

            selling_price = product["selling_price_paise"]

            if selling_price is None or selling_price <= 0:
                raise HTTPException(
                    status_code=400,
                    detail=f"Selling price not configured for {product['name']}",
                )

            quantity = item.quantity

            if not quantity.is_finite() or quantity <= 0:
                raise HTTPException(
                    status_code=422,
                    detail="Quantity must be a finite positive number",
                )

            # Check available stock while holding the write transaction.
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
                    ),
                    0
                ) AS available_stock
                FROM stock_movements
                WHERE product_id = ?
            """, (item.product_id,)).fetchone()

            available_stock = Decimal(str(stock["available_stock"] or 0))

            if quantity > available_stock:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Insufficient stock for {product['name']}. "
                        f"Available: {available_stock}, "
                        f"Requested: {quantity}"
                    ),
                )

            # Calculate line amount in paise.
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

            # Split GST based on place of supply.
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
                "total_amount_paise": line_total,
            })

            subtotal_paise += line_subtotal
            discount_total_paise += discount
            taxable_total_paise += taxable_amount
            gst_total_paise += gst_amount
            cgst_total_paise += cgst_amount
            sgst_total_paise += sgst_amount
            igst_total_paise += igst_amount
            grand_total_paise += line_total

        # Create invoice header.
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
            invoice_number,
            data.customer_id,
            data.invoice_date.isoformat(),
            subtotal_paise,
            discount_total_paise,
            taxable_total_paise,
            gst_total_paise,
            grand_total_paise,
            "COMPLETED",
            supplied_state,
            supply_type,
            cgst_total_paise,
            sgst_total_paise,
            igst_total_paise,
        ))

        sale_id = cursor.lastrowid

        # Save invoice items and deduct stock through stock movements.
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
                item["igst_paise"],
            ))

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
                f"Sales invoice {invoice_number}",
            ))

        # Commit invoice and stock movements together.
        connection.commit()

        return {
            "message": "Sales invoice created successfully",
            "sale_id": sale_id,
            "invoice_number": invoice_number,
            "customer_name": customer["name"],
            "invoice_date": data.invoice_date.isoformat(),
            "place_of_supply_state": supplied_state,
            "company_state": company_state,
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
            "total_amount_rupees": grand_total_paise / 100,
        }

    except HTTPException:
        connection.rollback()
        raise

    except Exception:
        connection.rollback()
        logger.exception("Unexpected error while creating sales invoice")
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while creating the sales invoice.",
        )

    finally:
        connection.close()


# --------------------------------
# GET ALL SALES INVOICES
# --------------------------------

@router.get(
    "/",
    dependencies=[Depends(require_permission("sales.read"))],
)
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
                    "total_amount_rupees": sale["total_amount_paise"] / 100,
                }
                for sale in sales
            ],
        }

    except Exception:
        logger.exception("Unexpected error while retrieving sales invoices")
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while retrieving sales invoices.",
        )

    finally:
        connection.close()


# --------------------------------
# GET SALES INVOICE BY ID
# --------------------------------

@router.get(
    "/{sale_id}",
    dependencies=[Depends(require_permission("sales.read"))],
)
def get_sale_by_id(sale_id: int = ApiPath(gt=0)):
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
                detail="Sales invoice not found",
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
                "total_amount_rupees": sale["total_amount_paise"] / 100,
            },
            "items": [
                {
                    **dict(item),
                    "unit_price_rupees": item["unit_price_paise"] / 100,
                    "gst_amount_rupees": item["gst_amount_paise"] / 100,
                    "cgst_rupees": item["cgst_paise"] / 100,
                    "sgst_rupees": item["sgst_paise"] / 100,
                    "igst_rupees": item["igst_paise"] / 100,
                    "total_amount_rupees": item["total_amount_paise"] / 100,
                }
                for item in items
            ],
        }

    except HTTPException:
        raise

    except Exception:
        logger.exception(
            "Unexpected error while retrieving sales invoice sale_id=%s",
            sale_id,
        )
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while retrieving the sales invoice.",
        )

    finally:
        connection.close()
