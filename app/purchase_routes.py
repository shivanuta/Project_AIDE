
from pydantic import BaseModel, ConfigDict, Field
from app.database import get_connection
from fastapi import APIRouter, HTTPException, Depends
from app.auth.dependencies import require_permission

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import math
import logging


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/purchases",
    tags=["Purchases"]
)


# -----------------------------
# REQUEST MODELS
# -----------------------------

class PurchaseItemCreate(BaseModel):
    # Reject NaN and +/-Infinity for all float fields in this request model.
    model_config = ConfigDict(allow_inf_nan=False)

    product_id: int = Field(gt=0)
    quantity: float = Field(gt=0)
    purchase_unit_id: int = Field(gt=0)
    stock_quantity: float = Field(gt=0)
    conversion_factor: float = Field(gt=0)
    unit_cost_paise: int = Field(ge=0)
    gst_rate_bps: int = Field(ge=0, le=10000)
    input_gst_paise: int = Field(ge=0)


class PurchaseCreate(BaseModel):
    supplier_id: int = Field(gt=0)
    invoice_number: str = Field(min_length=1)
    invoice_date: str
    items: list[PurchaseItemCreate] = Field(min_length=1)

# -----------------------------
# PURCHASE EXPENSE MODELS
# -----------------------------

class PurchaseExpenseCreate(BaseModel):
    expense_type: str = Field(min_length=1)
    description: str | None = None
    amount_paise: int = Field(gt=0)
    recoverable_gst_paise: int = Field(default=0, ge=0)


class PurchaseExpensesCreate(BaseModel):
    expenses: list[PurchaseExpenseCreate] = Field(min_length=1)

# -----------------------------
# HELPER
# -----------------------------

def round_paise(value):
    return int(
        Decimal(str(value)).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP
        )
    )


# -----------------------------
# GET ALL PURCHASES
# -----------------------------

@router.get("/",dependencies=[Depends(require_permission("purchases.read"))],)
def get_purchases():

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                id,
                supplier_id,
                invoice_number,
                invoice_date,
                total_amount_paise,
                created_at
            FROM purchases
            ORDER BY id DESC
        """)

        purchases = cursor.fetchall()

        return {
            "total_purchases": len(purchases),
            "purchases": [dict(row) for row in purchases]
        }

    finally:
        connection.close()


# -----------------------------
# CREATE PURCHASE
# -----------------------------

@router.post("/",dependencies=[Depends(require_permission("purchases.manage"))],)
def create_purchase(purchase: PurchaseCreate):

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("BEGIN IMMEDIATE")

        # Validate invoice number
        invoice_number = purchase.invoice_number.strip()

        if not invoice_number:
            raise HTTPException(
                status_code=422,
                detail="Invoice number cannot be empty"
            )

        try:
            date.fromisoformat(purchase.invoice_date)
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail="Invoice date must be YYYY-MM-DD"
            )

        # Validate supplier
        supplier = cursor.execute("""
            SELECT id
            FROM suppliers
            WHERE id = ?
            AND is_active = 1
        """, (purchase.supplier_id,)).fetchone()

        if not supplier:
            raise HTTPException(
                status_code=404,
                detail="Active supplier not found"
            )

        # Prevent duplicate invoice for same supplier
        duplicate = cursor.execute("""
            SELECT id
            FROM purchases
            WHERE supplier_id = ?
            AND LOWER(invoice_number) = LOWER(?)
        """, (purchase.supplier_id, invoice_number)).fetchone()

        if duplicate:
            raise HTTPException(
                status_code=409,
                detail="This supplier invoice already exists"
            )

        # Prepare validated items
        validated_items = []
        total_amount_paise = 0

        for item in purchase.items:

            product = cursor.execute("""
                SELECT
                    id,
                    stock_unit_id,
                    gst_rate_bps,
                    is_active
                FROM products
                WHERE id = ?
            """, (item.product_id,)).fetchone()

            if not product or product["is_active"] != 1:
                raise HTTPException(
                    status_code=404,
                    detail=f"Active product not found: {item.product_id}"
                )

            stock_unit_id = product["stock_unit_id"]

            if stock_unit_id is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"Stock unit missing for product {item.product_id}"
                )

            # Validate purchase unit
            unit = cursor.execute("""
                SELECT id
                FROM units
                WHERE id = ?
            """, (item.purchase_unit_id,)).fetchone()

            if not unit:
                raise HTTPException(
                    status_code=404,
                    detail=f"Unit not found: {item.purchase_unit_id}"
                )

            # Determine conversion factor
            if item.purchase_unit_id == stock_unit_id:
                expected_factor = 1.0

            else:
                conversion = cursor.execute("""
                    SELECT conversion_factor
                    FROM product_unit_conversions
                    WHERE product_id = ?
                    AND unit_id = ?
                """, (
                    item.product_id,
                    item.purchase_unit_id
                )).fetchone()

                if not conversion:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Unit conversion not configured for "
                            f"product {item.product_id}"
                        )
                    )

                expected_factor = conversion["conversion_factor"]

            if not math.isclose(
                item.conversion_factor,
                expected_factor,
                rel_tol=1e-6,
                abs_tol=1e-6
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Incorrect unit conversion factor"
                )

            expected_stock_quantity = (
                item.quantity * expected_factor
            )

            if not math.isclose(
                item.stock_quantity,
                expected_stock_quantity,
                rel_tol=1e-6,
                abs_tol=1e-6
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Incorrect stock quantity"
                )

            # Validate GST rate against product master
            if item.gst_rate_bps != product["gst_rate_bps"]:
                raise HTTPException(
                    status_code=400,
                    detail=f"GST rate mismatch for product {item.product_id}"
                )

            # Calculate taxable amount
            taxable_paise = round_paise(
                Decimal(str(item.quantity))
                * Decimal(item.unit_cost_paise)
            )

            # Calculate expected input GST
            expected_gst = round_paise(
                Decimal(taxable_paise)
                * Decimal(item.gst_rate_bps)
                / Decimal(10000)
            )

            if item.input_gst_paise != expected_gst:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"GST amount mismatch for product "
                        f"{item.product_id}. Expected {expected_gst} paise"
                    )
                )

            line_total = taxable_paise + expected_gst

            total_amount_paise += line_total

            # Cost per stock unit, excluding recoverable GST
            cost_per_stock_unit = round_paise(
                Decimal(item.unit_cost_paise)
                / Decimal(str(expected_factor))
            )

            validated_items.append({
                "product_id": item.product_id,
                "quantity": item.quantity,
                "purchase_unit_id": item.purchase_unit_id,
                "stock_quantity": expected_stock_quantity,
                "conversion_factor": expected_factor,
                "unit_cost_paise": item.unit_cost_paise,
                "gst_rate_bps": item.gst_rate_bps,
                "input_gst_paise": expected_gst,
                "cost_per_stock_unit": cost_per_stock_unit
            })

        # Create purchase invoice
        cursor.execute("""
            INSERT INTO purchases (
                supplier_id,
                invoice_number,
                invoice_date,
                total_amount_paise
            )
            VALUES (?, ?, ?, ?)
        """, (
            purchase.supplier_id,
            invoice_number,
            purchase.invoice_date,
            total_amount_paise
        ))

        purchase_id = cursor.lastrowid

        # Save purchase items and update stock
        for item in validated_items:

            cursor.execute("""
                INSERT INTO purchase_items (
                    purchase_id,
                    product_id,
                    quantity,
                    purchase_unit_id,
                    stock_quantity,
                    conversion_factor,
                    unit_cost_paise,
                    gst_rate_bps,
                    input_gst_paise
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                purchase_id,
                item["product_id"],
                item["quantity"],
                item["purchase_unit_id"],
                item["stock_quantity"],
                item["conversion_factor"],
                item["unit_cost_paise"],
                item["gst_rate_bps"],
                item["input_gst_paise"]
            ))

            purchase_item_id = cursor.lastrowid

            # Record stock movement
            cursor.execute("""
                INSERT INTO stock_movements (
                    product_id,
                    movement_type,
                    quantity,
                    reference_type,
                    reference_id
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                item["product_id"],
                "PURCHASE",
                item["stock_quantity"],
                "PURCHASE",
                purchase_id
            ))

            # Record product cost history
            cost = item["cost_per_stock_unit"]

            cursor.execute("""
                INSERT INTO product_cost_history (
                    product_id,
                    purchase_item_id,
                    purchase_cost_paise,
                    allocated_expense_paise,
                    landed_cost_paise
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                item["product_id"],
                purchase_item_id,
                cost,
                0,
                cost
            ))

            # Update latest purchase cost in product master
            cursor.execute("""
                UPDATE products
                SET purchase_cost_paise = ?
                WHERE id = ?
            """, (
                cost,
                item["product_id"]
            ))

        connection.commit()

        return {
            "message": "Purchase created successfully",
            "purchase_id": purchase_id,
            "supplier_id": purchase.supplier_id,
            "invoice_number": invoice_number,
            "total_items": len(validated_items),
            "total_amount_paise": total_amount_paise,
            "total_amount_rupees": total_amount_paise / 100
        }

    except HTTPException:
        connection.rollback()
        raise

    except Exception:
        connection.rollback()
        logger.exception("Unexpected error while creating purchase")
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while creating the purchase."
        )

    finally:
        connection.close()

# -----------------------------
# ADD PURCHASE EXPENSES
# -----------------------------

@router.post("/{purchase_id}/expenses", dependencies=[Depends(require_permission("purchases.expenses.manage"))],)
def add_purchase_expenses(
    purchase_id: int,
    payload: PurchaseExpensesCreate
):
    connection = get_connection()

    try:
        cursor = connection.cursor()
        cursor.execute("BEGIN IMMEDIATE")

        # 1. Validate purchase invoice
        purchase = cursor.execute("""
            SELECT id
            FROM purchases
            WHERE id = ?
        """, (purchase_id,)).fetchone()

        if not purchase:
            raise HTTPException(
                status_code=404,
                detail="Purchase invoice not found"
            )
        # Prevent duplicate expense submissions

        existing_expenses = cursor.execute("""
            SELECT COUNT(*) AS total
            FROM purchase_expenses
            WHERE purchase_id = ?
        """, (purchase_id,)).fetchone()["total"]

        if existing_expenses > 0:
            raise HTTPException(
               status_code=409,
               detail=(
                   "Expenses already recorded for this purchase. "
                   "Submit all expense entries in one request."
                )
            )
        # 2. Retrieve purchase items and cost history
        items = cursor.execute("""
            SELECT
                pi.id AS purchase_item_id,
                pi.product_id,
                pi.quantity,
                pi.stock_quantity,
                pi.unit_cost_paise,
                pch.id AS cost_history_id,
                pch.purchase_cost_paise
            FROM purchase_items pi
            LEFT JOIN product_cost_history pch
                ON pch.id = (
                    SELECT id
                    FROM product_cost_history
                    WHERE purchase_item_id = pi.id
                    ORDER BY id DESC
                    LIMIT 1
                )
            WHERE pi.purchase_id = ?
            ORDER BY pi.id
        """, (purchase_id,)).fetchall()

        if not items:
            raise HTTPException(
                status_code=400,
                detail="No purchase items found"
            )

        for item in items:
            if item["cost_history_id"] is None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Cost history missing for purchase item "
                        f"{item['purchase_item_id']}"
                    )
                )

        # 3. Calculate purchase item values
        weights = []

        for item in items:
            weight = round_paise(
                Decimal(str(item["quantity"]))
                * Decimal(item["unit_cost_paise"])
            )
            weights.append(max(weight, 0))

        total_weight = sum(weights)

        created_expenses = []
        total_expense_paise = 0
        total_recoverable_gst = 0
        total_allocated_paise = 0

        # 4. Process each expense
        for expense in payload.expenses:

            expense_type = expense.expense_type.strip()

            if not expense_type:
                raise HTTPException(
                    status_code=422,
                    detail="Expense type cannot be empty"
                )

            if expense.recoverable_gst_paise > expense.amount_paise:
                raise HTTPException(
                    status_code=422,
                    detail="Recoverable GST cannot exceed expense amount"
                )

            # Expense amount includes GST
            # Recoverable GST is excluded from landed cost
            allocatable_amount = (
                expense.amount_paise
                - expense.recoverable_gst_paise
            )

            # 5. Allocate expenses proportionally
            allocations = [0] * len(items)

            if allocatable_amount > 0:

                if total_weight <= 0:
                    raise HTTPException(
                        status_code=400,
                        detail="Cannot allocate expenses because purchase value is zero"
                    )

                exact_shares = [
                    Decimal(allocatable_amount)
                    * Decimal(weight)
                    / Decimal(total_weight)
                    for weight in weights
                ]

                # Round down first
                allocations = [
                    int(share)
                    for share in exact_shares
                ]

                # Distribute remaining paise
                remaining = (
                    allocatable_amount - sum(allocations)
                )

                fractions = [
                    share - int(share)
                    for share in exact_shares
                ]

                distribution_order = sorted(
                    range(len(items)),
                    key=lambda i: (-fractions[i], i)
                )

                for i in distribution_order[:remaining]:
                    allocations[i] += 1

            # 6. Save expense
            cursor.execute("""
                INSERT INTO purchase_expenses (
                    purchase_id,
                    expense_type,
                    description,
                    amount_paise,
                    recoverable_gst_paise
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                purchase_id,
                expense_type,
                expense.description,
                expense.amount_paise,
                expense.recoverable_gst_paise
            ))

            expense_id = cursor.lastrowid

            # 7. Save allocations
            for index, item in enumerate(items):

                allocated = allocations[index]

                if allocated > 0:
                    cursor.execute("""
                        INSERT INTO expense_allocations (
                            expense_id,
                            purchase_item_id,
                            allocated_amount_paise
                        )
                        VALUES (?, ?, ?)
                    """, (
                        expense_id,
                        item["purchase_item_id"],
                        allocated
                    ))

                total_allocated_paise += allocated

            total_expense_paise += expense.amount_paise
            total_recoverable_gst += expense.recoverable_gst_paise

            created_expenses.append({
                "expense_id": expense_id,
                "expense_type": expense_type,
                "amount_paise": expense.amount_paise,
                "recoverable_gst_paise": expense.recoverable_gst_paise,
                "allocated_paise": allocatable_amount
            })

        # 8. Recalculate landed cost for every purchase item
        updated_items = []

        for item in items:

            allocation_result = cursor.execute("""
                SELECT COALESCE(
                    SUM(ea.allocated_amount_paise), 0
                ) AS total_allocated
                FROM expense_allocations ea
                JOIN purchase_expenses pe
                    ON pe.id = ea.expense_id
                WHERE pe.purchase_id = ?
                AND ea.purchase_item_id = ?
            """, (
                purchase_id,
                item["purchase_item_id"]
            )).fetchone()

            total_allocated = allocation_result["total_allocated"]

            allocated_per_unit = round_paise(
                Decimal(total_allocated)
                / Decimal(str(item["stock_quantity"]))
            )

            base_cost = item["purchase_cost_paise"]

            landed_cost = base_cost + allocated_per_unit

            # Update cost history
            cursor.execute("""
                UPDATE product_cost_history
                SET
                    allocated_expense_paise = ?,
                    landed_cost_paise = ?
                WHERE id = ?
            """, (
                allocated_per_unit,
                landed_cost,
                item["cost_history_id"]
            ))

            updated_items.append({
                "purchase_item_id": item["purchase_item_id"],
                "product_id": item["product_id"],
                "base_cost_per_unit_paise": base_cost,
                "allocated_expense_per_unit_paise": allocated_per_unit,
                "landed_cost_per_unit_paise": landed_cost
            })

        # 9. Update latest purchase cost in product master
        product_ids = list(set(
            item["product_id"] for item in items
        ))

        for product_id in product_ids:

            latest_cost = cursor.execute("""
                SELECT landed_cost_paise
                FROM product_cost_history
                WHERE product_id = ?
                ORDER BY recorded_at DESC, id DESC
                LIMIT 1
            """, (product_id,)).fetchone()

            if latest_cost:
                cursor.execute("""
                    UPDATE products
                    SET purchase_cost_paise = ?
                    WHERE id = ?
                """, (
                    latest_cost["landed_cost_paise"],
                    product_id
                ))

        # 10. Commit transaction
        connection.commit()

        return {
            "message": "Purchase expenses added successfully",
            "purchase_id": purchase_id,
            "total_expenses_paise": total_expense_paise,
            "recoverable_gst_paise": total_recoverable_gst,
            "allocated_expense_paise": total_allocated_paise,
            "expenses": created_expenses,
            "updated_items": updated_items
        }

    except HTTPException:
        connection.rollback()
        raise

    except Exception:
        connection.rollback()
        logger.exception("Unexpected error while allocating purchase expenses")
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while allocating purchase expenses."
        )

    finally:
        connection.close()