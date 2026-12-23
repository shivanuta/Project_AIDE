
import sqlite3
from datetime import date
from typing import Any, Callable

from app.database import get_connection
from app.ai.core.base_agent import BaseAgent


class SalesAgent(BaseAgent):
    """
    Read-only agent for sales invoices and sales analysis.

    Capabilities:
    1. get_sales
    2. get_sale_details
    3. get_customer_sales
    4. get_sales_summary
    5. get_product_sales
    """

    def __init__(
        self,
        connection_factory: Callable[
            [], sqlite3.Connection
        ] = get_connection,
    ):
        super().__init__(
            agent_id="sales_agent",
            name="Sales Agent",
            department="Sales",
            description=(
                "Retrieves sales invoices, customer sales, "
                "product sales and revenue summaries."
            ),
            capabilities=[
                "get_sales",
                "get_sale_details",
                "get_customer_sales",
                "get_sales_summary",
                "get_product_sales",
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

    @staticmethod
    def _validate_date(
        value: Any,
        field_name: str,
    ) -> None:
        """Validate dates in YYYY-MM-DD format."""

        if value is None:
            return

        if not isinstance(value, str):
            raise ValueError(
                f"{field_name} must be a string in YYYY-MM-DD format"
            )

        try:
            date.fromisoformat(value)
        except ValueError:
            raise ValueError(
                f"{field_name} must be a valid date in YYYY-MM-DD format"
            )

        if len(value) != 10:
            raise ValueError(
                f"{field_name} must use YYYY-MM-DD format"
            )

    @classmethod
    def _validate_date_range(
        cls,
        start_date: Any,
        end_date: Any,
    ) -> None:
        """Validate optional date range."""

        cls._validate_date(start_date, "start_date")
        cls._validate_date(end_date, "end_date")

        if (
            start_date is not None
            and end_date is not None
            and start_date > end_date
        ):
            raise ValueError(
                "start_date cannot be later than end_date"
            )

    @staticmethod
    def _build_date_filter(
        start_date: str | None,
        end_date: str | None,
        column: str = "s.invoice_date",
    ) -> tuple[str, list[Any]]:
        """Build parameterized SQL date conditions."""

        conditions = []
        parameters = []

        if start_date is not None:
            conditions.append(f"{column} >= ?")
            parameters.append(start_date)

        if end_date is not None:
            conditions.append(f"{column} <= ?")
            parameters.append(end_date)

        if not conditions:
            return "", []

        return " AND " + " AND ".join(conditions), parameters

    # --------------------------------------------------
    # SALES INVOICE RETRIEVAL
    # --------------------------------------------------

    def get_sales(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Retrieve sales invoices with customer information."""

        self._validate_pagination(limit, offset)

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            total_count = cursor.execute("""
                SELECT COUNT(*) AS total
                FROM sales
            """).fetchone()["total"]

            cursor.execute("""
                SELECT
                    s.id AS sale_id,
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
                    s.total_amount_paise,
                    s.place_of_supply_state,
                    s.supply_type,
                    s.status,
                    s.created_at
                FROM sales s
                LEFT JOIN customers c
                    ON c.id = s.customer_id
                ORDER BY s.id DESC
                LIMIT ? OFFSET ?
            """, (limit, offset))

            sales = [
                dict(row)
                for row in cursor.fetchall()
            ]

            return {
                "total_invoices": total_count,
                "returned_invoices": len(sales),
                "limit": limit,
                "offset": offset,
                "sales": sales,
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # SALES INVOICE DETAILS
    # --------------------------------------------------

    def get_sale_details(
        self,
        sale_id: int,
    ) -> dict[str, Any]:
        """Retrieve complete sales invoice and item details."""

        self._validate_id(sale_id, "sale_id")

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            cursor.execute("""
                SELECT
                    s.id AS sale_id,
                    s.invoice_number,
                    s.customer_id,
                    c.name AS customer_name,
                    c.phone AS customer_phone,
                    c.gstin AS customer_gstin,
                    c.address AS customer_address,
                    c.state AS customer_state,
                    c.pincode AS customer_pincode,
                    s.invoice_date,
                    s.subtotal_paise,
                    s.discount_paise,
                    s.taxable_amount_paise,
                    s.gst_amount_paise,
                    s.cgst_paise,
                    s.sgst_paise,
                    s.igst_paise,
                    s.total_amount_paise,
                    s.place_of_supply_state,
                    s.supply_type,
                    s.status,
                    s.created_at
                FROM sales s
                LEFT JOIN customers c
                    ON c.id = s.customer_id
                WHERE s.id = ?
            """, (sale_id,))

            sale = cursor.fetchone()

            if sale is None:
                raise ValueError(
                    f"Sale with ID {sale_id} was not found"
                )

            cursor.execute("""
                SELECT
                    si.id AS sale_item_id,
                    si.product_id,
                    si.product_name,
                    si.sku,
                    si.hsn_code,
                    si.quantity,
                    si.unit_price_paise,
                    si.discount_bps,
                    si.subtotal_paise,
                    si.discount_paise,
                    si.taxable_amount_paise,
                    si.gst_rate_bps,
                    si.gst_amount_paise,
                    si.cgst_paise,
                    si.sgst_paise,
                    si.igst_paise,
                    si.total_amount_paise
                FROM sales_items si
                WHERE si.sale_id = ?
                ORDER BY si.id
            """, (sale_id,))

            items = [
                dict(row)
                for row in cursor.fetchall()
            ]

            return {
                "sale": dict(sale),
                "total_items": len(items),
                "items": items,
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # CUSTOMER SALES RETRIEVAL
    # --------------------------------------------------

    def get_customer_sales(
        self,
        customer_id: int,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Retrieve sales invoices and summary for a customer."""

        self._validate_id(customer_id, "customer_id")
        self._validate_pagination(limit, offset)

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            customer = cursor.execute("""
                SELECT
                    id,
                    name,
                    phone,
                    gstin,
                    address
                FROM customers
                WHERE id = ?
            """, (customer_id,)).fetchone()

            if customer is None:
                raise ValueError(
                    f"Customer with ID {customer_id} was not found"
                )

            summary = cursor.execute("""
                SELECT
                    COUNT(*) AS total_invoices,

                    SUM(
                        CASE
                            WHEN status = 'COMPLETED' THEN 1
                            ELSE 0
                        END
                    ) AS completed_invoices,

                    SUM(
                        CASE
                            WHEN status = 'CANCELLED' THEN 1
                            ELSE 0
                        END
                    ) AS cancelled_invoices,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN status = 'COMPLETED'
                                THEN total_amount_paise
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_sales_paise,

                    MAX(invoice_date) AS latest_invoice_date

                FROM sales
                WHERE customer_id = ?
            """, (customer_id,)).fetchone()

            total_count = summary["total_invoices"]

            cursor.execute("""
                SELECT
                    id AS sale_id,
                    invoice_number,
                    invoice_date,
                    subtotal_paise,
                    discount_paise,
                    taxable_amount_paise,
                    gst_amount_paise,
                    total_amount_paise,
                    status,
                    created_at
                FROM sales
                WHERE customer_id = ?
                ORDER BY id DESC
                LIMIT ? OFFSET ?
            """, (customer_id, limit, offset))

            invoices = [
                dict(row)
                for row in cursor.fetchall()
            ]

            return {
                "customer": dict(customer),
                "summary": dict(summary),
                "returned_invoices": len(invoices),
                "limit": limit,
                "offset": offset,
                "invoices": invoices,
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # SALES SUMMARY
    # --------------------------------------------------

    def get_sales_summary(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        """
        Retrieve sales, discount and GST summaries.

        Supports:
        - All-time summary
        - Start-date filtering
        - End-date filtering
        - Date-range filtering
        - Monthly sales breakdown
        """

        self._validate_date_range(start_date, end_date)

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            date_filter, parameters = (
                self._build_date_filter(
                    start_date,
                    end_date,
                )
            )

            summary = cursor.execute(f"""
                SELECT
                    COUNT(*) AS total_invoices,

                    SUM(
                        CASE
                            WHEN s.status = 'COMPLETED' THEN 1
                            ELSE 0
                        END
                    ) AS completed_invoices,

                    SUM(
                        CASE
                            WHEN s.status = 'CANCELLED' THEN 1
                            ELSE 0
                        END
                    ) AS cancelled_invoices,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN s.status = 'COMPLETED'
                                THEN s.subtotal_paise
                                ELSE 0
                            END
                        ),
                        0
                    ) AS subtotal_paise,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN s.status = 'COMPLETED'
                                THEN s.discount_paise
                                ELSE 0
                            END
                        ),
                        0
                    ) AS discount_paise,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN s.status = 'COMPLETED'
                                THEN s.taxable_amount_paise
                                ELSE 0
                            END
                        ),
                        0
                    ) AS taxable_amount_paise,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN s.status = 'COMPLETED'
                                THEN s.gst_amount_paise
                                ELSE 0
                            END
                        ),
                        0
                    ) AS gst_amount_paise,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN s.status = 'COMPLETED'
                                THEN s.cgst_paise
                                ELSE 0
                            END
                        ),
                        0
                    ) AS cgst_paise,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN s.status = 'COMPLETED'
                                THEN s.sgst_paise
                                ELSE 0
                            END
                        ),
                        0
                    ) AS sgst_paise,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN s.status = 'COMPLETED'
                                THEN s.igst_paise
                                ELSE 0
                            END
                        ),
                        0
                    ) AS igst_paise,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN s.status = 'COMPLETED'
                                THEN s.total_amount_paise
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_sales_paise

                FROM sales s
                WHERE 1 = 1
                {date_filter}
            """, parameters).fetchone()

            monthly_breakdown = cursor.execute(f"""
                SELECT
                    substr(s.invoice_date, 1, 7) AS month,

                    COUNT(*) AS total_invoices,

                    COALESCE(
                        SUM(s.subtotal_paise), 0
                    ) AS subtotal_paise,

                    COALESCE(
                        SUM(s.discount_paise), 0
                    ) AS discount_paise,

                    COALESCE(
                        SUM(s.taxable_amount_paise), 0
                    ) AS taxable_amount_paise,

                    COALESCE(
                        SUM(s.gst_amount_paise), 0
                    ) AS gst_amount_paise,

                    COALESCE(
                        SUM(s.total_amount_paise), 0
                    ) AS total_sales_paise

                FROM sales s
                WHERE s.status = 'COMPLETED'
                {date_filter}
                GROUP BY substr(s.invoice_date, 1, 7)
                ORDER BY month DESC
            """, parameters).fetchall()

            return {
                "period": {
                    "start_date": start_date,
                    "end_date": end_date,
                },
                "summary": dict(summary),
                "monthly_breakdown": [
                    dict(row)
                    for row in monthly_breakdown
                ],
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # PRODUCT SALES ANALYSIS
    # --------------------------------------------------

    def get_product_sales(
        self,
        product_id: int | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Retrieve product-wise sales performance."""

        if product_id is not None:
            self._validate_id(product_id, "product_id")

        self._validate_date_range(start_date, end_date)
        self._validate_pagination(limit, offset)

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            conditions = [
                "s.status = 'COMPLETED'"
            ]
            parameters = []

            if product_id is not None:
                product = cursor.execute("""
                    SELECT
                        id,
                        sku,
                        name
                    FROM products
                    WHERE id = ?
                """, (product_id,)).fetchone()

                if product is None:
                    raise ValueError(
                        f"Product with ID {product_id} was not found"
                    )

                conditions.append("si.product_id = ?")
                parameters.append(product_id)

            if start_date is not None:
                conditions.append("s.invoice_date >= ?")
                parameters.append(start_date)

            if end_date is not None:
                conditions.append("s.invoice_date <= ?")
                parameters.append(end_date)

            where_clause = " AND ".join(conditions)

            total_count = cursor.execute(f"""
                SELECT COUNT(*)
                FROM (
                    SELECT si.product_id
                    FROM sales_items si
                    INNER JOIN sales s
                        ON s.id = si.sale_id
                    WHERE {where_clause}
                    GROUP BY si.product_id
                )
            """, parameters).fetchone()[0]

            cursor.execute(f"""
                SELECT
                    si.product_id,
                    si.product_name,
                    si.sku,
                    si.hsn_code,

                    COUNT(DISTINCT s.id) AS total_invoices,

                    SUM(si.quantity) AS total_quantity,

                    SUM(si.subtotal_paise) AS subtotal_paise,

                    SUM(si.discount_paise) AS discount_paise,

                    SUM(si.taxable_amount_paise)
                        AS taxable_amount_paise,

                    SUM(si.gst_amount_paise)
                        AS gst_amount_paise,

                    SUM(si.cgst_paise) AS cgst_paise,

                    SUM(si.sgst_paise) AS sgst_paise,

                    SUM(si.igst_paise) AS igst_paise,

                    SUM(si.total_amount_paise)
                        AS total_sales_paise

                FROM sales_items si

                INNER JOIN sales s
                    ON s.id = si.sale_id

                WHERE {where_clause}

                GROUP BY
                    si.product_id,
                    si.product_name,
                    si.sku,
                    si.hsn_code

                ORDER BY total_sales_paise DESC

                LIMIT ? OFFSET ?
            """, parameters + [limit, offset])

            products = [
                dict(row)
                for row in cursor.fetchall()
            ]

            return {
                "product_id": product_id,
                "total_products": total_count,
                "returned_products": len(products),
                "period": {
                    "start_date": start_date,
                    "end_date": end_date,
                },
                "limit": limit,
                "offset": offset,
                "products": products,
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # OPERATION DISPATCHER
    # --------------------------------------------------

    def process(
        self,
        task: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute a supported sales operation."""

        if not isinstance(task, dict):
            raise ValueError(
                "Task must be a dictionary"
            )

        operation = task.get("operation")

        if operation not in self.capabilities:
            raise ValueError(
                f"Unsupported sales operation: {operation}"
            )

        if operation == "get_sales":
            return self.get_sales(
                limit=task.get("limit", 50),
                offset=task.get("offset", 0),
            )

        if operation == "get_sale_details":
            return self.get_sale_details(
                sale_id=task.get("sale_id"),
            )

        if operation == "get_customer_sales":
            return self.get_customer_sales(
                customer_id=task.get("customer_id"),
                limit=task.get("limit", 50),
                offset=task.get("offset", 0),
            )

        if operation == "get_sales_summary":
            return self.get_sales_summary(
                start_date=task.get("start_date"),
                end_date=task.get("end_date"),
            )

        if operation == "get_product_sales":
            return self.get_product_sales(
                product_id=task.get("product_id"),
                start_date=task.get("start_date"),
                end_date=task.get("end_date"),
                limit=task.get("limit", 50),
                offset=task.get("offset", 0),
            )

        raise ValueError(
            f"Unsupported sales operation: {operation}"
        )
