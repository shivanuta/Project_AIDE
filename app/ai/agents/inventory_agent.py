from typing import Any, Callable

from app.database import get_connection
from app.ai.core.base_agent import BaseAgent


class InventoryAgent(BaseAgent):
    """
    Read-only agent for inventory and stock movement information.
    """

    def __init__(
        self,
        connection_factory: Callable = get_connection,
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

            if (
                isinstance(product_id, bool)
                or not isinstance(product_id, int)
                or product_id <= 0
            ):
                raise ValueError(
                    "product_id must be a positive integer"
                )

            return self.get_stock_movements(product_id)

        raise ValueError(
            f"Unsupported inventory operation: {operation}"
        )

    def get_inventory(self) -> dict[str, Any]:
        """
        Retrieve all active products and their available stock.
        """

        connection = self.connection_factory()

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
                        ), 0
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
                "inventory": [
                    dict(row) for row in inventory
                ],
            }

        finally:
            connection.close()

    def get_stock_movements(
        self,
        product_id: int,
    ) -> dict[str, Any]:
        """
        Retrieve stock movement history for one product.
        """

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
                    dict(row) for row in movements
                ],
            }

        finally:
            connection.close()
