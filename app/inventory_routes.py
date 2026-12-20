
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.database import get_connection

router = APIRouter(
    prefix="/inventory",
    tags=["Inventory"]
)

class StockAdjustmentCreate(BaseModel):
    product_id: int = Field(gt=0)

    movement_type: Literal[
        "ADJUSTMENT_IN",
        "ADJUSTMENT_OUT"
    ]

    quantity: float = Field(gt=0)

    reason: str = Field(min_length=3, max_length=250)

# --------------------------------
# GET INVENTORY SUMMARY
# --------------------------------

@router.get("/")
def get_inventory():

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                p.id AS product_id,
                p.sku,
                p.name AS product_name,
                u.name AS stock_unit,
                u.abbreviation AS unit_abbreviation,

                COALESCE(
                    SUM(
                        CASE
                            WHEN sm.movement_type IN ('SALE', 'DAMAGE','ADJUSTMENT_OUT')
                                THEN -sm.quantity
                            ELSE sm.quantity
                        END
                    ), 0
                ) AS available_stock,

                p.purchase_cost_paise,

                ROUND(
                    COALESCE(
                        SUM(
                            CASE
                                WHEN sm.movement_type IN ('SALE', 'DAMAGE','ADJUSTMENT_OUT')
                                    THEN -sm.quantity
                                ELSE sm.quantity
                            END
                        ), 0
                    ) * p.purchase_cost_paise
                ) AS stock_value_paise

            FROM products p

            LEFT JOIN units u
                ON u.id = p.stock_unit_id

            LEFT JOIN stock_movements sm
                ON sm.product_id = p.id

            WHERE p.is_active = 1

            GROUP BY
                p.id,
                p.sku,
                p.name,
                u.name,
                u.abbreviation,
                p.purchase_cost_paise

            ORDER BY p.name
        """)

        inventory = cursor.fetchall()

        return {
            "total_products": len(inventory),
            "inventory": [dict(row) for row in inventory]
        }

    finally:
        connection.close()


# --------------------------------
# GET PRODUCT STOCK HISTORY
# --------------------------------

@router.get("/{product_id}/movements")
def get_stock_movements(product_id: int):

    connection = get_connection()

    try:
        cursor = connection.cursor()

        product = cursor.execute("""
            SELECT id, name
            FROM products
            WHERE id = ?
        """, (product_id,)).fetchone()

        if not product:
            raise HTTPException(
                status_code=404,
                detail="Product not found"
            )

        movements = cursor.execute("""
            SELECT
                id,
                product_id,
                movement_type,
                quantity,
                reference_type,
                reference_id,
                reason,
                created_at

            FROM stock_movements

            WHERE product_id = ?

            ORDER BY id DESC
        """, (product_id,)).fetchall()

        return {
            "product_id": product_id,
            "product_name": product["name"],
            "total_movements": len(movements),
            "movements": [dict(row) for row in movements]
        }

    finally:
        connection.close()

# --------------------------------
# STOCK ADJUSTMENT
# --------------------------------

@router.post("/adjustments")
def adjust_stock(data: StockAdjustmentCreate):

    connection = get_connection()

    try:
        cursor = connection.cursor()

        # Start transaction
        cursor.execute("BEGIN IMMEDIATE")

        # Check product
        product = cursor.execute("""
            SELECT id, name
            FROM products
            WHERE id = ? AND is_active = 1
        """, (data.product_id,)).fetchone()

        if not product:
            raise HTTPException(
                status_code=404,
                detail="Active product not found"
            )

        # Get current stock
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
        """, (data.product_id,)).fetchone()

        current_stock = stock["available_stock"]

        # Prevent negative stock
        if data.movement_type == "ADJUSTMENT_OUT":

            if data.quantity > current_stock:
                raise HTTPException(
                    status_code=400,
                    detail=f"Insufficient stock. Available stock: {current_stock}"
                )

            new_stock = current_stock - data.quantity

        else:
            new_stock = current_stock + data.quantity

        reason = data.reason.strip()

        if not reason:
            raise HTTPException(
                status_code=400,
                detail="Reason is required"
            )

        # Record stock movement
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
            data.product_id,
            data.movement_type,
            data.quantity,
            "ADJUSTMENT",
            None,
            reason
        ))

        movement_id = cursor.lastrowid

        connection.commit()

        return {
            "message": "Stock adjusted successfully",
            "movement_id": movement_id,
            "product_id": data.product_id,
            "product_name": product["name"],
            "movement_type": data.movement_type,
            "quantity": data.quantity,
            "reason": reason,
            "previous_stock": current_stock,
            "available_stock": new_stock
        }

    except HTTPException:
        connection.rollback()
        raise

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()