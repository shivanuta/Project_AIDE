
import logging
import re
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.auth.dependencies import require_permission
from app.database import get_connection


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/suppliers",
    tags=["Suppliers"]
)


class SupplierCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=30)
    gstin: str | None = Field(default=None, max_length=15)
    address: str | None = Field(default=None, max_length=500)
    contact_person: str | None = Field(default=None, max_length=150)
    email: str | None = Field(default=None, max_length=254)
    pan: str | None = Field(default=None, max_length=10)
    state: str | None = Field(default=None, max_length=100)
    pincode: str | None = Field(default=None, max_length=10)

    @field_validator("gstin", "pan", mode="before")
    @classmethod
    def normalize_tax_ids(cls, value):
        if value is None:
            return None

        value = str(value).strip().upper()
        return value or None

    @field_validator(
        "phone",
        "address",
        "contact_person",
        "email",
        "state",
        "pincode",
        mode="before"
    )
    @classmethod
    def normalize_optional_fields(cls, value):
        if value is None:
            return None

        value = str(value).strip()
        return value or None

    @field_validator("email")
    @classmethod
    def validate_email(cls, value):
        if value is not None:
            if not re.fullmatch(
                r"[^@\s]+@[^@\s]+\.[^@\s]+",
                value
            ):
                raise ValueError("Invalid email address")

        return value

    @field_validator("gstin")
    @classmethod
    def validate_gstin(cls, value):
        if value is not None:
            if not re.fullmatch(
                r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]",
                value
            ):
                raise ValueError("Invalid GSTIN format")

        return value

    @field_validator("pan")
    @classmethod
    def validate_pan(cls, value):
        if value is not None:
            if not re.fullmatch(
                r"[A-Z]{5}[0-9]{4}[A-Z]",
                value
            ):
                raise ValueError("Invalid PAN format")

        return value


def check_duplicate_supplier(
    cursor,
    gstin,
    pan,
    exclude_id=None
):
    if gstin:
        query = """
            SELECT id
            FROM suppliers
            WHERE UPPER(TRIM(gstin)) = UPPER(TRIM(?))
        """
        params = [gstin]

        if exclude_id is not None:
            query += " AND id != ?"
            params.append(exclude_id)

        if cursor.execute(query, params).fetchone():
            raise HTTPException(
                status_code=409,
                detail="A supplier with this GSTIN already exists"
            )

    if pan:
        query = """
            SELECT id
            FROM suppliers
            WHERE UPPER(TRIM(pan)) = UPPER(TRIM(?))
        """
        params = [pan]

        if exclude_id is not None:
            query += " AND id != ?"
            params.append(exclude_id)

        if cursor.execute(query, params).fetchone():
            raise HTTPException(
                status_code=409,
                detail="A supplier with this PAN already exists"
            )


@router.post(
    "/",
    status_code=201,
    dependencies=[
        Depends(require_permission("suppliers.manage"))
    ]
)
def create_supplier(supplier: SupplierCreate):

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        check_duplicate_supplier(
            cursor,
            supplier.gstin,
            supplier.pan
        )

        cursor.execute("""
            INSERT INTO suppliers (
                name,
                phone,
                gstin,
                address,
                contact_person,
                email,
                pan,
                state,
                pincode
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            supplier.name,
            supplier.phone,
            supplier.gstin,
            supplier.address,
            supplier.contact_person,
            supplier.email,
            supplier.pan,
            supplier.state,
            supplier.pincode
        ))

        supplier_id = cursor.lastrowid
        connection.commit()

        return {
            "message": "Supplier created successfully",
            "supplier_id": supplier_id
        }

    except HTTPException:
        if connection is not None:
            connection.rollback()
        raise
    except sqlite3.IntegrityError as exc:
        if connection is not None:
            connection.rollback()

        error_message = str(exc)

        if "idx_suppliers_gstin_normalized" in error_message:
            raise HTTPException(
                status_code=409,
                detail="A supplier with this GSTIN already exists"
            )

        if "idx_suppliers_pan_normalized" in error_message:
            raise HTTPException(
                status_code=409,
                detail="A supplier with this PAN already exists"
            )

        logger.exception("Supplier database integrity error")

        raise HTTPException(
            status_code=409,
            detail="Supplier data conflicts with an existing record"
        )
    except Exception:
        if connection is not None:
            connection.rollback()
        logger.exception("Failed to create supplier")

        raise HTTPException(
            status_code=500,
            detail="Unable to create supplier"
        )

    finally:
        if connection is not None:
          connection.close()


@router.get(
    "/",
    dependencies=[
        Depends(require_permission("suppliers.read"))
    ]
)
def get_suppliers():

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT *
            FROM suppliers
            WHERE is_active = 1
            ORDER BY id DESC
        """)

        suppliers = cursor.fetchall()

        return {
            "total_suppliers": len(suppliers),
            "suppliers": [
                dict(row) for row in suppliers
            ]
        }

    except Exception:
        logger.exception("Failed to retrieve suppliers")

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve suppliers"
        )

    finally:
        connection.close()


@router.get(
    "/{supplier_id}",
    dependencies=[
        Depends(require_permission("suppliers.read"))
    ]
)
def get_supplier_by_id(supplier_id: int):

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT *
            FROM suppliers
            WHERE id = ? AND is_active = 1
        """, (supplier_id,))

        supplier = cursor.fetchone()

        if supplier is None:
            raise HTTPException(
                status_code=404,
                detail="Active supplier not found"
            )

        return dict(supplier)

    except HTTPException:
        raise

    except Exception:
        logger.exception(
            "Failed to retrieve supplier id=%s",
            supplier_id
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve supplier"
        )

    finally:
        connection.close()



@router.put(
    "/{supplier_id}",
    dependencies=[
        Depends(require_permission("suppliers.manage"))
    ]
)
def update_supplier(
    supplier_id: int,
    supplier: SupplierCreate
):
    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT id
            FROM suppliers
            WHERE id = ? AND is_active = 1
        """, (supplier_id,))

        if cursor.fetchone() is None:
            raise HTTPException(
                status_code=404,
                detail="Active supplier not found"
            )

        check_duplicate_supplier(
            cursor,
            supplier.gstin,
            supplier.pan,
            exclude_id=supplier_id
        )

        cursor.execute("""
            UPDATE suppliers
            SET
                name = ?,
                phone = ?,
                gstin = ?,
                address = ?,
                contact_person = ?,
                email = ?,
                pan = ?,
                state = ?,
                pincode = ?
            WHERE id = ? AND is_active = 1
        """, (
            supplier.name,
            supplier.phone,
            supplier.gstin,
            supplier.address,
            supplier.contact_person,
            supplier.email,
            supplier.pan,
            supplier.state,
            supplier.pincode,
            supplier_id
        ))

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404,
                detail="Active supplier not found"
            )

        connection.commit()

        return {
            "message": "Supplier updated successfully",
            "supplier_id": supplier_id
        }

    except HTTPException:
        if connection is not None:
            connection.rollback()
        raise

    except sqlite3.IntegrityError as exc:
        if connection is not None:
            connection.rollback()

        error_message = str(exc)

        if "idx_suppliers_gstin_normalized" in error_message:
            raise HTTPException(
                status_code=409,
                detail="A supplier with this GSTIN already exists"
            )

        if "idx_suppliers_pan_normalized" in error_message:
            raise HTTPException(
                status_code=409,
                detail="A supplier with this PAN already exists"
            )

        logger.exception("Supplier update integrity error")

        raise HTTPException(
            status_code=409,
            detail="Supplier data conflicts with an existing record"
        )

    except Exception:
        if connection is not None:
            connection.rollback()

        logger.exception(
            "Failed to update supplier id=%s",
            supplier_id
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to update supplier"
        )

    finally:
        if connection is not None:
            connection.close()



@router.delete(
    "/{supplier_id}",
    dependencies=[
        Depends(require_permission("suppliers.manage"))
    ]
)
def deactivate_supplier(supplier_id: int):

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            UPDATE suppliers
            SET is_active = 0
            WHERE id = ? AND is_active = 1
        """, (supplier_id,))

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404,
                detail="Active supplier not found"
            )

        connection.commit()

        return {
            "message": "Supplier deactivated successfully",
            "supplier_id": supplier_id
        }

    except HTTPException:
        connection.rollback()
        raise

    except Exception:
        connection.rollback()
        logger.exception(
            "Failed to deactivate supplier id=%s",
            supplier_id
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to deactivate supplier"
        )

    finally:
        connection.close()
