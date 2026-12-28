import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth.dependencies import require_permission
from app.database import get_connection


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/inventory",
    tags=["Inventory"],
)


class StockAdjustmentCreate(BaseModel):
    product_id: int = Field(gt=0)

    movement_type: Literal[
        "ADJUSTMENT_IN",
        "ADJUSTMENT_OUT",
    ]

    quantity: float = Field(gt=0, allow_inf_nan=False)

    reason: str = Field(min_length=3, max_length=250)


# --------------------------------
# GET INVENTORY SUMMARY
# --------------------------------

@router.get(
    "/",
    dependencies=[Depends(require_permission("inventory.read"))],
)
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
                            WHEN sm.movement_type IN (
                                'SALE',
                                'DAMAGE',
                                'ADJUSTMENT_OUT'
                            )
                            THEN -sm.quantity
                            ELSE sm.quantity
                        END
                    ),
                    0
                ) AS available_stock,

                p.purchase_cost_paise,

                ROUND(
                    COALESCE(
                        SUM(
                            CASE
                                WHEN sm.movement_type IN (
                                    'SALE',
                                    'DAMAGE',
                                    'ADJUSTMENT_OUT'
                                )
                                THEN -sm.quantity
                                ELSE sm.quantity
                            END
                        ),
                        0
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
            "inventory": [dict(row) for row in inventory],
        }

    except Exception:
        logger.exception("Unexpected error while retrieving inventory summary")
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while retrieving inventory.",
        )

    finally:
        connection.close()


# --------------------------------
# GET PRODUCT STOCK HISTORY
# --------------------------------

@router.get(
    "/{product_id}/movements",
    dependencies=[Depends(require_permission("inventory.read"))],
)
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
                detail="Product not found",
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
            "movements": [dict(row) for row in movements],
        }

    except HTTPException:
        raise

    except Exception:
        logger.exception(
            "Unexpected error while retrieving stock movements for product_id=%s",
            product_id,
        )
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while retrieving stock movements.",
        )

    finally:
        connection.close()


# --------------------------------
# STOCK ADJUSTMENT
# --------------------------------

@router.post(
    "/adjustments",
    dependencies=[Depends(require_permission("inventory.adjust"))],
)
def adjust_stock(data: StockAdjustmentCreate):
    connection = get_connection()

    try:
        cursor = connection.cursor()

        # Serialize stock adjustments and prevent concurrent overselling.
        cursor.execute("BEGIN IMMEDIATE")

        # Check that the product exists and is active.
        product = cursor.execute("""
            SELECT id, name
            FROM products
            WHERE id = ?
              AND is_active = 1
        """, (data.product_id,)).fetchone()

        if not product:
            raise HTTPException(
                status_code=404,
                detail="Active product not found",
            )

        # Normalize and validate the reason after trimming whitespace.
        reason = data.reason.strip()

        if len(reason) < 3:
            raise HTTPException(
                status_code=422,
                detail="Reason must contain at least 3 non-whitespace characters",
            )

        if len(reason) > 250:
            raise HTTPException(
                status_code=422,
                detail="Reason cannot exceed 250 characters",
            )

        # Calculate current stock using the project's movement convention:
        # PURCHASE / ADJUSTMENT_IN add stock.
        # SALE / DAMAGE / ADJUSTMENT_OUT subtract stock.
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
        """, (data.product_id,)).fetchone()

        current_stock = float(stock["available_stock"] or 0)
        adjustment_quantity = float(data.quantity)

        if data.movement_type == "ADJUSTMENT_OUT":
            # Small tolerance handles floating-point representation only.
            if adjustment_quantity > current_stock + 1e-9:
                raise HTTPException(
                    status_code=400,
                    detail=f"Insufficient stock. Available stock: {current_stock}",
                )

            new_stock = current_stock - adjustment_quantity

        else:
            new_stock = current_stock + adjustment_quantity

        # Record the adjustment. The stock movement is the source of truth;
        # no separate product stock field is modified here.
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
            adjustment_quantity,
            "ADJUSTMENT",
            None,
            reason,
        ))

        movement_id = cursor.lastrowid

        connection.commit()

        return {
            "message": "Stock adjusted successfully",
            "movement_id": movement_id,
            "product_id": data.product_id,
            "product_name": product["name"],
            "movement_type": data.movement_type,
            "quantity": adjustment_quantity,
            "reason": reason,
            "previous_stock": current_stock,
            "available_stock": new_stock,
        }

    except HTTPException:
        connection.rollback()
        raise

    except Exception:
        connection.rollback()
        logger.exception(
            "Unexpected error while adjusting stock for product_id=%s",
            data.product_id,
        )
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while adjusting stock.",
        )

    finally:
        connection.close()
