
import sqlite3
from typing import Any, Callable

from app.database import get_connection
from app.ai.core.base_agent import BaseAgent


class PurchaseAgent(BaseAgent):
    """
    Read-only agent for purchase and supplier information.

    Capabilities:
    1. get_purchases
    2. get_purchase_details
    3. get_supplier_purchases
    4. get_purchase_expenses
    5. get_purchase_cost_history
    6. get_supplier_summary
    """

    def __init__(
        self,
        connection_factory: Callable[
            [], sqlite3.Connection
        ] = get_connection,
    ):
        super().__init__(
            agent_id="purchase_agent",
            name="Purchase Agent",
            department="Purchase",
            description=(
                "Retrieves purchase records, supplier information, "
                "purchase expenses and product cost history."
            ),
            capabilities=[
                "get_purchases",
                "get_purchase_details",
                "get_supplier_purchases",
                "get_purchase_expenses",
                "get_purchase_cost_history",
                "get_supplier_summary",
            ],
        )

        self.connection_factory = connection_factory

    # --------------------------------------------------
    # INPUT VALIDATION
    # --------------------------------------------------

    @staticmethod
    def _validate_id(
        value: Any,
        field_name: str,
    ) -> None:
        """Validate positive integer identifiers."""

        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or value <= 0
        ):
            raise ValueError(
                f"{field_name} must be a positive integer"
            )

    @staticmethod
    def _validate_pagination(
        limit: Any,
        offset: Any,
    ) -> None:
        """Validate pagination parameters."""

        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 200
        ):
            raise ValueError(
                "limit must be an integer between 1 and 200"
            )

        if (
            isinstance(offset, bool)
            or not isinstance(offset, int)
            or offset < 0
        ):
            raise ValueError(
                "offset must be a non-negative integer"
            )

    # --------------------------------------------------
    # PURCHASE RETRIEVAL
    # --------------------------------------------------

    def get_purchases(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Retrieve purchase invoices with supplier information."""

        self._validate_pagination(limit, offset)

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            total_count = cursor.execute("""
                SELECT COUNT(*) AS total
                FROM purchases
            """).fetchone()["total"]

            cursor.execute("""
                SELECT
                    p.id AS purchase_id,
                    p.supplier_id,
                    s.name AS supplier_name,
                    p.invoice_number,
                    p.invoice_date,
                    p.total_amount_paise,
                    p.created_at
                FROM purchases p
                INNER JOIN suppliers s
                    ON s.id = p.supplier_id
                ORDER BY p.id DESC
                LIMIT ? OFFSET ?
            """, (limit, offset))

            purchases = [
                dict(row)
                for row in cursor.fetchall()
            ]

            return {
                "total_purchases": total_count,
                "returned_purchases": len(purchases),
                "limit": limit,
                "offset": offset,
                "purchases": purchases,
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # PURCHASE DETAILS RETRIEVAL
    # --------------------------------------------------

    def get_purchase_details(
        self,
        purchase_id: int,
    ) -> dict[str, Any]:
        """Retrieve invoice details and purchased products."""

        self._validate_id(
            purchase_id,
            "purchase_id",
        )

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            cursor.execute("""
                SELECT
                    p.id AS purchase_id,
                    p.supplier_id,
                    s.name AS supplier_name,
                    p.invoice_number,
                    p.invoice_date,
                    p.total_amount_paise,
                    p.created_at
                FROM purchases p
                LEFT JOIN suppliers s
                    ON s.id = p.supplier_id
                WHERE p.id = ?
            """, (purchase_id,))

            purchase = cursor.fetchone()

            if purchase is None:
                raise ValueError(
                    f"Purchase with ID {purchase_id} was not found"
                )

            cursor.execute("""
                SELECT
                    pi.id AS purchase_item_id,
                    pi.product_id,
                    pr.name AS product_name,
                    pi.quantity,
                    pi.purchase_unit_id,
                    u.name AS purchase_unit,
                    u.abbreviation AS purchase_unit_abbreviation,
                    pi.stock_quantity,
                    pi.conversion_factor,
                    pi.unit_cost_paise,
                    pi.gst_rate_bps,
                    pi.input_gst_paise
                FROM purchase_items pi
                LEFT JOIN products pr
                    ON pr.id = pi.product_id
                LEFT JOIN units u
                    ON u.id = pi.purchase_unit_id
                WHERE pi.purchase_id = ?
                ORDER BY pi.id
            """, (purchase_id,))

            items = [
                dict(row)
                for row in cursor.fetchall()
            ]

            return {
                "purchase": dict(purchase),
                "total_items": len(items),
                "items": items,
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # SUPPLIER PURCHASE RETRIEVAL
    # --------------------------------------------------

    def get_supplier_purchases(
        self,
        supplier_id: int,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Retrieve purchase invoices for one supplier."""

        self._validate_id(
            supplier_id,
            "supplier_id",
        )

        self._validate_pagination(limit, offset)

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            supplier = cursor.execute("""
                SELECT
                    id,
                    name,
                    phone,
                    gstin,
                    address
                FROM suppliers
                WHERE id = ?
            """, (supplier_id,)).fetchone()

            if supplier is None:
                raise ValueError(
                    f"Supplier with ID {supplier_id} was not found"
                )

            total_count = cursor.execute("""
                SELECT COUNT(*) AS total
                FROM purchases
                WHERE supplier_id = ?
            """, (supplier_id,)).fetchone()["total"]

            cursor.execute("""
                SELECT
                    id AS purchase_id,
                    invoice_number,
                    invoice_date,
                    total_amount_paise,
                    created_at
                FROM purchases
                WHERE supplier_id = ?
                ORDER BY id DESC
                LIMIT ? OFFSET ?
            """, (supplier_id, limit, offset))

            purchases = [
                dict(row)
                for row in cursor.fetchall()
            ]

            return {
                "supplier": dict(supplier),
                "total_purchases": total_count,
                "returned_purchases": len(purchases),
                "limit": limit,
                "offset": offset,
                "purchases": purchases,
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # PURCHASE EXPENSE RETRIEVAL
    # --------------------------------------------------

    def get_purchase_expenses(
        self,
        purchase_id: int,
    ) -> dict[str, Any]:
        """Retrieve purchase expenses and product allocations."""

        self._validate_id(
            purchase_id,
            "purchase_id",
        )

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            purchase = cursor.execute("""
                SELECT
                    p.id AS purchase_id,
                    p.invoice_number,
                    p.invoice_date,
                    s.name AS supplier_name
                FROM purchases p
                LEFT JOIN suppliers s
                    ON s.id = p.supplier_id
                WHERE p.id = ?
            """, (purchase_id,)).fetchone()

            if purchase is None:
                raise ValueError(
                    f"Purchase with ID {purchase_id} was not found"
                )

            cursor.execute("""
                SELECT
                    id AS expense_id,
                    expense_type,
                    description,
                    amount_paise,
                    recoverable_gst_paise
                FROM purchase_expenses
                WHERE purchase_id = ?
                ORDER BY id
            """, (purchase_id,))

            expenses = [
                dict(row)
                for row in cursor.fetchall()
            ]

            total_amount = 0
            total_recoverable_gst = 0
            total_allocated = 0

            for expense in expenses:

                cursor.execute("""
                    SELECT
                        ea.id AS allocation_id,
                        ea.purchase_item_id,
                        ea.allocated_amount_paise,
                        pi.product_id,
                        pr.name AS product_name,
                        pi.quantity,
                        pi.stock_quantity
                    FROM expense_allocations ea
                    INNER JOIN purchase_items pi
                        ON pi.id = ea.purchase_item_id
                    LEFT JOIN products pr
                        ON pr.id = pi.product_id
                    WHERE ea.expense_id = ?
                    ORDER BY ea.id
                """, (expense["expense_id"],))

                allocations = [
                    dict(row)
                    for row in cursor.fetchall()
                ]

                allocated_amount = sum(
                    row["allocated_amount_paise"]
                    for row in allocations
                )

                expense["allocations"] = allocations

                expense["allocated_amount_paise"] = (
                    allocated_amount
                )

                total_amount += expense["amount_paise"]

                total_recoverable_gst += (
                    expense["recoverable_gst_paise"] or 0
                )

                total_allocated += allocated_amount

            return {
                "purchase": dict(purchase),
                "total_expenses": len(expenses),
                "total_amount_paise": total_amount,
                "total_recoverable_gst_paise": (
                    total_recoverable_gst
                ),
                "total_allocated_amount_paise": total_allocated,
                "expenses": expenses,
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # PRODUCT PURCHASE COST HISTORY
    # --------------------------------------------------

    def get_purchase_cost_history(
        self,
        product_id: int,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Retrieve historical purchase and landed costs."""

        self._validate_id(
            product_id,
            "product_id",
        )

        self._validate_pagination(limit, offset)

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            product = cursor.execute("""
                SELECT
                    id,
                    sku,
                    name,
                    purchase_cost_paise
                FROM products
                WHERE id = ?
            """, (product_id,)).fetchone()

            if product is None:
                raise ValueError(
                    f"Product with ID {product_id} was not found"
                )

            total_count = cursor.execute("""
                SELECT COUNT(*) AS total
                FROM product_cost_history
                WHERE product_id = ?
            """, (product_id,)).fetchone()["total"]

            cursor.execute("""
                SELECT
                    pch.id AS history_id,
                    pch.purchase_item_id,
                    pch.purchase_cost_paise,
                    pch.allocated_expense_paise,
                    pch.landed_cost_paise,
                    pch.recorded_at,
                    pi.purchase_id,
                    pu.invoice_number,
                    pu.invoice_date,
                    s.name AS supplier_name
                FROM product_cost_history pch
                LEFT JOIN purchase_items pi
                    ON pi.id = pch.purchase_item_id
                LEFT JOIN purchases pu
                    ON pu.id = pi.purchase_id
                LEFT JOIN suppliers s
                    ON s.id = pu.supplier_id
                WHERE pch.product_id = ?
                ORDER BY pch.id DESC
                LIMIT ? OFFSET ?
            """, (product_id, limit, offset))

            history = [
                dict(row)
                for row in cursor.fetchall()
            ]

            return {
                "product": dict(product),
                "total_records": total_count,
                "returned_records": len(history),
                "limit": limit,
                "offset": offset,
                "cost_history": history,
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # SUPPLIER SUMMARY
    # --------------------------------------------------

    def get_supplier_summary(
        self,
        supplier_id: int,
    ) -> dict[str, Any]:
        """Retrieve supplier purchase and expense summary."""

        self._validate_id(
            supplier_id,
            "supplier_id",
        )

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            cursor.execute("""
                SELECT
                    s.id AS supplier_id,
                    s.name AS supplier_name,
                    s.phone,
                    s.gstin,
                    s.address,
                    s.email,
                    s.is_active,

                    COUNT(DISTINCT p.id) AS total_purchases,

                    COALESCE(
                        SUM(p.total_amount_paise), 0
                    ) AS total_purchase_amount_paise,

                    COALESCE((
                        SELECT SUM(pe.amount_paise)
                        FROM purchase_expenses pe
                        INNER JOIN purchases p2
                            ON p2.id = pe.purchase_id
                        WHERE p2.supplier_id = s.id
                    ), 0) AS total_expenses_paise,

                    COALESCE((
                        SELECT SUM(pe.recoverable_gst_paise)
                        FROM purchase_expenses pe
                        INNER JOIN purchases p3
                            ON p3.id = pe.purchase_id
                        WHERE p3.supplier_id = s.id
                    ), 0) AS total_recoverable_gst_paise,

                    MAX(p.invoice_date) AS latest_purchase_date

                FROM suppliers s

                LEFT JOIN purchases p
                    ON p.supplier_id = s.id

                WHERE s.id = ?

                GROUP BY
                    s.id,
                    s.name,
                    s.phone,
                    s.gstin,
                    s.address,
                    s.email,
                    s.is_active
            """, (supplier_id,))

            summary = cursor.fetchone()

            if summary is None:
                raise ValueError(
                    f"Supplier with ID {supplier_id} was not found"
                )

            return dict(summary)

        finally:
            connection.close()

    # --------------------------------------------------
    # OPERATION DISPATCHER
    # --------------------------------------------------

    def process(
        self,
        task: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute a supported purchase operation."""

        if not isinstance(task, dict):
            raise ValueError(
                "Task must be a dictionary"
            )

        operation = task.get("operation")

        if operation not in self.capabilities:
            raise ValueError(
                f"Unsupported purchase operation: {operation}"
            )

        if operation == "get_purchases":
            return self.get_purchases(
                limit=task.get("limit", 50),
                offset=task.get("offset", 0),
            )

        if operation == "get_purchase_details":
            return self.get_purchase_details(
                purchase_id=task.get("purchase_id"),
            )

        if operation == "get_supplier_purchases":
            return self.get_supplier_purchases(
                supplier_id=task.get("supplier_id"),
                limit=task.get("limit", 50),
                offset=task.get("offset", 0),
            )

        if operation == "get_purchase_expenses":
            return self.get_purchase_expenses(
                purchase_id=task.get("purchase_id"),
            )

        if operation == "get_purchase_cost_history":
            return self.get_purchase_cost_history(
                product_id=task.get("product_id"),
                limit=task.get("limit", 50),
                offset=task.get("offset", 0),
            )

        if operation == "get_supplier_summary":
            return self.get_supplier_summary(
                supplier_id=task.get("supplier_id"),
            )

        raise ValueError(
            f"Unsupported purchase operation: {operation}"
        )
