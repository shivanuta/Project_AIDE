
import logging
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.database import get_connection
from app.auth.dependencies import require_permission


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/customers",
    tags=["Customers"],
)


class CustomerCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=20)
    gstin: str | None = Field(default=None, max_length=15)
    address: str | None = Field(default=None, max_length=500)
    state: str | None = Field(default=None, max_length=100)
    pincode: str | None = Field(default=None, max_length=10)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value):
        if not value.strip():
            raise ValueError("Customer name cannot be empty.")
        return value

    @field_validator("phone", "gstin", "address", "state", "pincode")
    @classmethod
    def normalize_optional_fields(cls, value):
        if value is not None:
            value = value.strip()
            return value or None
        return value

    @field_validator("gstin")
    @classmethod
    def validate_gstin(cls, value):
        if value is not None:
            value = value.upper()
            if len(value) != 15:
                raise ValueError("GSTIN must contain 15 characters.")
        return value

    @field_validator("pincode")
    @classmethod
    def validate_pincode(cls, value):
        if value is not None:
            if len(value) != 6 or not value.isdigit():
                raise ValueError("Pincode must contain 6 digits.")
        return value


@router.post(
    "/",
    dependencies=[Depends(require_permission("customers.manage"))],
)
def create_customer(data: CustomerCreate):
    connection = None

    try:
        connection = get_connection()

        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO customers (
                name, phone, gstin, address, state, pincode
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            data.name,
            data.phone,
            data.gstin,
            data.address,
            data.state,
            data.pincode,
        ))

        customer_id = cursor.lastrowid
        connection.commit()

        return {
            "message": "Customer created successfully",
            "customer_id": customer_id,
            "name": data.name,
        }

    except sqlite3.IntegrityError as exc:
        if connection is not None:
            connection.rollback()

        if "idx_customers_gstin_normalized" in str(exc):
            raise HTTPException(
                status_code=409,
                detail="A customer with this GSTIN already exists.",
            )

        logger.exception("Customer database integrity error.")
        raise HTTPException(
            status_code=500,
            detail="Unable to create customer.",
        )

    except Exception:
        if connection is not None:
            connection.rollback()

        logger.exception("Customer creation failed.")
        raise HTTPException(
            status_code=500,
            detail="Unable to create customer.",
        )

    finally:
        if connection is not None:
            connection.close()


@router.get(
    "/",
    dependencies=[Depends(require_permission("customers.read"))],
)
def get_customers():
    connection = None

    try:
        connection = get_connection()

        customers = connection.execute("""
            SELECT
                id, name, phone, gstin,
                address, state, pincode
            FROM customers
            ORDER BY name
        """).fetchall()

        return {
            "total_customers": len(customers),
            "customers": [dict(row) for row in customers],
        }

    except Exception:
        logger.exception("Customer retrieval failed.")
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve customers.",
        )

    finally:
        if connection is not None:
            connection.close()
