
import sqlite3
from typing import Any, Callable

from app.database import get_connection
from app.ai.core.base_agent import BaseAgent


class CustomerAgent(BaseAgent):
    """
    Read-only agent for customer records and customer intelligence.

    Capabilities:
    1. get_customers
    2. get_customer_details
    3. search_customers
    4. get_customer_summary
    5. get_customer_activity
    """

    def __init__(
        self,
        connection_factory: Callable[
            [], sqlite3.Connection
        ] = get_connection,
    ):
        super().__init__(
            agent_id="customer_agent",
            name="Customer Agent",
            department="Customer",
            description=(
                "Retrieves customer profiles, searches customer records, "
                "and provides customer sales summaries and activity."
            ),
            capabilities=[
                "get_customers",
                "get_customer_details",
                "search_customers",
                "get_customer_summary",
                "get_customer_activity",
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
    def _validate_search_term(value: Any) -> str:
        """Validate and normalize a customer search term."""

        if not isinstance(value, str):
            raise ValueError(
                "search_term must be a non-empty string"
            )

        search_term = value.strip()

        if not search_term:
            raise ValueError(
                "search_term must be a non-empty string"
            )

        if len(search_term) > 150:
            raise ValueError(
                "search_term cannot exceed 150 characters"
            )

        return search_term

    # --------------------------------------------------
    # INTERNAL HELPERS
    # --------------------------------------------------

    @staticmethod
    def _get_customer(
        cursor: sqlite3.Cursor,
        customer_id: int,
    ):
        """Retrieve one customer record."""

        return cursor.execute(
            """
            SELECT
                id,
                name,
                phone,
                gstin,
                address,
                state,
                pincode
            FROM customers
            WHERE id = ?
            """,
            (customer_id,),
        ).fetchone()

    # --------------------------------------------------
    # 1. GET CUSTOMERS
    # --------------------------------------------------

    def get_customers(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> dict:
        """Retrieve customers with pagination."""

        self._validate_pagination(limit, offset)

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            total_customers = cursor.execute(
                """
                SELECT COUNT(*) AS total
                FROM customers
                """
            ).fetchone()["total"]

            rows = cursor.execute(
                """
                SELECT
                    id,
                    name,
                    phone,
                    gstin,
                    address,
                    state,
                    pincode
                FROM customers
                ORDER BY name COLLATE NOCASE, id
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()

            customers = [dict(row) for row in rows]

            return {
                "total_customers": total_customers,
                "returned_customers": len(customers),
                "limit": limit,
                "offset": offset,
                "customers": customers,
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # 2. GET CUSTOMER DETAILS
    # --------------------------------------------------

    def get_customer_details(
        self,
        customer_id: int,
    ) -> dict:
        """Retrieve complete information for one customer."""

        self._validate_id(customer_id, "customer_id")

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            customer = self._get_customer(
                cursor,
                customer_id,
            )

            if customer is None:
                raise ValueError(
                    f"Customer with ID {customer_id} not found"
                )

            return {
                "customer": dict(customer),
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # 3. SEARCH CUSTOMERS
    # --------------------------------------------------

    def search_customers(
        self,
        search_term: str,
        limit: int = 50,
        offset: int = 0,
    ) -> dict:
        """
        Search customers by name, phone, GSTIN,
        address, state or pincode.
        """

        search_term = self._validate_search_term(
            search_term
        )

        self._validate_pagination(limit, offset)

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            pattern = f"%{search_term}%"

            where_clause = """
                WHERE
                    name LIKE ?
                    OR phone LIKE ?
                    OR gstin LIKE ?
                    OR address LIKE ?
                    OR state LIKE ?
                    OR pincode LIKE ?
            """

            parameters = (
                pattern,
                pattern,
                pattern,
                pattern,
                pattern,
                pattern,
            )

            total_customers = cursor.execute(
                f"""
                SELECT COUNT(*) AS total
                FROM customers
                {where_clause}
                """,
                parameters,
            ).fetchone()["total"]

            rows = cursor.execute(
                f"""
                SELECT
                    id,
                    name,
                    phone,
                    gstin,
                    address,
                    state,
                    pincode
                FROM customers
                {where_clause}
                ORDER BY name COLLATE NOCASE, id
                LIMIT ? OFFSET ?
                """,
                parameters + (limit, offset),
            ).fetchall()

            customers = [dict(row) for row in rows]

            return {
                "search_term": search_term,
                "total_customers": total_customers,
                "returned_customers": len(customers),
                "limit": limit,
                "offset": offset,
                "customers": customers,
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # 4. GET CUSTOMER SUMMARY
    # --------------------------------------------------

    def get_customer_summary(
        self,
        customer_id: int,
    ) -> dict:
        """
        Retrieve customer invoice statistics and
        completed sales financial summary.

        Cancelled invoices are excluded from revenue.
        """

        self._validate_id(customer_id, "customer_id")

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            customer = self._get_customer(
                cursor,
                customer_id,
            )

            if customer is None:
                raise ValueError(
                    f"Customer with ID {customer_id} not found"
                )

            summary = cursor.execute(
                """
                SELECT
                    COUNT(*) AS total_invoices,
                 COALESCE(
                    SUM(
                        CASE
                            WHEN status = 'COMPLETED'
                            THEN 1 ELSE 0
                        END
                        ),0
                    ) AS completed_invoices,
                 COALESCE(
                    SUM(
                        CASE
                            WHEN status = 'CANCELLED'
                            THEN 1 ELSE 0
                        END
                        ),0
                    ) AS cancelled_invoices,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN status = 'COMPLETED'
                                THEN subtotal_paise
                                ELSE 0
                            END
                        ), 0
                    ) AS subtotal_paise,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN status = 'COMPLETED'
                                THEN discount_paise
                                ELSE 0
                            END
                        ), 0
                    ) AS discount_paise,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN status = 'COMPLETED'
                                THEN taxable_amount_paise
                                ELSE 0
                            END
                        ), 0
                    ) AS taxable_amount_paise,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN status = 'COMPLETED'
                                THEN gst_amount_paise
                                ELSE 0
                            END
                        ), 0
                    ) AS gst_amount_paise,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN status = 'COMPLETED'
                                THEN total_amount_paise
                                ELSE 0
                            END
                        ), 0
                    ) AS total_sales_paise,

                    MAX(invoice_date) AS latest_invoice_date,

                    MAX(
                        CASE
                            WHEN status = 'COMPLETED'
                            THEN invoice_date
                            ELSE NULL
                        END
                    ) AS latest_completed_invoice_date

                FROM sales
                WHERE customer_id = ?
                """,
                (customer_id,),
            ).fetchone()

            return {
                "customer": dict(customer),
                "summary": dict(summary),
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # 5. GET CUSTOMER ACTIVITY
    # --------------------------------------------------

    def get_customer_activity(
        self,
        customer_id: int,
        limit: int = 20,
        offset: int = 0,
    ) -> dict:
        """
        Retrieve customer invoice activity.

        Both completed and cancelled invoices are included
        so the activity history remains complete.
        """

        self._validate_id(customer_id, "customer_id")
        self._validate_pagination(limit, offset)

        connection = self.connection_factory()

        try:
            cursor = connection.cursor()

            customer = self._get_customer(
                cursor,
                customer_id,
            )

            if customer is None:
                raise ValueError(
                    f"Customer with ID {customer_id} not found"
                )

            total_invoices = cursor.execute(
                """
                SELECT COUNT(*) AS total
                FROM sales
                WHERE customer_id = ?
                """,
                (customer_id,),
            ).fetchone()["total"]

            rows = cursor.execute(
                """
                SELECT
                    id,
                    invoice_number,
                    customer_id,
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
                ORDER BY invoice_date DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (customer_id, limit, offset),
            ).fetchall()

            invoices = [dict(row) for row in rows]

            return {
                "customer": dict(customer),
                "total_invoices": total_invoices,
                "returned_invoices": len(invoices),
                "limit": limit,
                "offset": offset,
                "invoices": invoices,
            }

        finally:
            connection.close()

    # --------------------------------------------------
    # TASK DISPATCHER
    # --------------------------------------------------

    def process(self, task: dict) -> dict:
        """Dispatch supported customer operations."""

        if not isinstance(task, dict):
            raise ValueError(
                "Task must be a dictionary"
            )

        operation = task.get("operation")

        if operation == "get_customers":
            return self.get_customers(
                limit=task.get("limit", 50),
                offset=task.get("offset", 0),
            )

        if operation == "get_customer_details":
            return self.get_customer_details(
                customer_id=task.get("customer_id"),
            )

        if operation == "search_customers":
            return self.search_customers(
                search_term=task.get("search_term"),
                limit=task.get("limit", 50),
                offset=task.get("offset", 0),
            )

        if operation == "get_customer_summary":
            return self.get_customer_summary(
                customer_id=task.get("customer_id"),
            )

        if operation == "get_customer_activity":
            return self.get_customer_activity(
                customer_id=task.get("customer_id"),
                limit=task.get("limit", 20),
                offset=task.get("offset", 0),
            )

        raise ValueError(
            f"Unsupported customer operation: {operation}"
        )