
import sqlite3
from typing import Any, Callable

from app.database import get_connection
from app.ai.core.base_agent import BaseAgent


class InventoryAgent(BaseAgent):
    """
    Read-only agent for inventory and stock movement information.
    """

    def __init__(
        self,
        connection_factory: Callable[
            [], sqlite3.Connection
        ] = get_connection,
    ):
        super().__init__(
            agent_id="inventory_agent",
            name="Inventory Agent",
            department="Inventory",
            description=(
                "Retrieves current inventory levels and "
                "product stock movement history."
            ),
            capabilities=[
                "get_inventory",
                "get_stock_movements",
            ],
        )

        self.connection_factory = connection_factory

    @staticmethod
    def _validate_product_id(product_id: Any) -> None:
        """
        Validate product ID before database operations.
        """

        if (
            isinstance(product_id, bool)
            or not isinstance(product_id, int)
            or product_id <= 0
        ):
            raise ValueError(
                "product_id must be a positive integer"
            )

    def process(self, task: dict[str, Any]) -> dict[str, Any]:
        """
        Execute a supported inventory operation.
        """

        if not isinstance(task, dict):
            raise ValueError("Task must be a dictionary")

        operation = task.get("operation")

        if operation == "get_inventory":
            return self.get_inventory()

        if operation == "get_stock_movements":
            product_id = task.get("product_id")
            self._validate_product_id(product_id)

            return self.get_stock_movements(product_id)

        raise ValueError(
            f"Unsupported inventory operation: {operation}"
        )

    def get_inventory(self) -> dict[str, Any]:
        """
        Retrieve all active products and their available stock.

        Reject unsupported stock movement types associated with
        active products and flag negative stock balances.
        """

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            # Validate movement types before calculating inventory.
            unknown_movement = cursor.execute("""
                SELECT DISTINCT sm.movement_type
                FROM stock_movements sm
                INNER JOIN products p
                    ON p.id = sm.product_id
                WHERE p.is_active = 1
                  AND sm.movement_type NOT IN (
                      'PURCHASE',
                      'SALE',
                      'DAMAGE',
                      'ADJUSTMENT_IN',
                      'ADJUSTMENT_OUT'
                  )
                LIMIT 1
            """).fetchone()

            if unknown_movement:
                raise RuntimeError(
                    "Unsupported stock movement type: "
                    f"{unknown_movement['movement_type']}"
                )

            # Calculate stock once per product.
            cursor.execute("""
                WITH stock_summary AS (
                    SELECT
                        sm.product_id,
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
                        ) AS available_stock
                    FROM stock_movements sm
                    GROUP BY sm.product_id
                )

                SELECT
                    p.id AS product_id,
                    p.sku,
                    p.name AS product_name,
                    u.name AS stock_unit,
                    u.abbreviation AS unit_abbreviation,
                    COALESCE(
                        ss.available_stock,
                        0
                    ) AS available_stock,
                    p.purchase_cost_paise,
                    ROUND(
                        COALESCE(
                            ss.available_stock,
                            0
                        ) * p.purchase_cost_paise
                    ) AS stock_value_paise,
                    CASE
                        WHEN COALESCE(
                            ss.available_stock,
                            0
                        ) < 0
                        THEN 1
                        ELSE 0
                    END AS is_negative_stock
                FROM products p
                LEFT JOIN units u
                    ON u.id = p.stock_unit_id
                LEFT JOIN stock_summary ss
                    ON ss.product_id = p.id
                WHERE p.is_active = 1
                ORDER BY p.name
            """)

            inventory = [
                dict(row)
                for row in cursor.fetchall()
            ]

            return {
                "total_products": len(inventory),
                "negative_stock_products": sum(
                    1
                    for item in inventory
                    if item["is_negative_stock"]
                ),
                "inventory": inventory,
            }

        finally:
            connection.close()

    def get_stock_movements(
        self,
        product_id: int,
    ) -> dict[str, Any]:
        """
        Retrieve stock movement history for one product.

        Historical movements remain accessible for inactive products.
        """

        self._validate_product_id(product_id)

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            product = cursor.execute("""
                SELECT id, name
                FROM products
                WHERE id = ?
            """, (product_id,)).fetchone()

            if not product:
                raise ValueError("Product not found")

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
                "movements": [
                    dict(row)
                    for row in movements
                ],
            }

        finally:
            connection.close()