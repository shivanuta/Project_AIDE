
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.database import get_connection

router = APIRouter(
    prefix="/suppliers",
    tags=["Suppliers"]
)


class SupplierCreate(BaseModel):
    name: str = Field(min_length=2)
    phone: str | None = None
    gstin: str | None = None
    address: str | None = None
    contact_person: str | None = None
    email: str | None = None
    pan: str | None = None
    state: str | None = None
    pincode: str | None = None

def check_duplicate_supplier(cursor, gstin, pan, exclude_id=None):

    if gstin:
        query = """
            SELECT id FROM suppliers
            WHERE UPPER(TRIM(gstin)) = UPPER(TRIM(?))
        """
        params = [gstin]

        if exclude_id is not None:
            query += " AND id != ?"
            params.append(exclude_id)

        if cursor.execute(query, params).fetchone():
            raise HTTPException(
                status_code=400,
                detail="A supplier with this GSTIN already exists"
            )

    if pan:
        query = """
            SELECT id FROM suppliers
            WHERE UPPER(TRIM(pan)) = UPPER(TRIM(?))
        """
        params = [pan]

        if exclude_id is not None:
            query += " AND id != ?"
            params.append(exclude_id)

        if cursor.execute(query, params).fetchone():
            raise HTTPException(
                status_code=400,
                detail="A supplier with this PAN already exists"
            )


@router.post("/")
def create_supplier(supplier: SupplierCreate):

    connection = get_connection()

    try:
        cursor = connection.cursor()
        check_duplicate_supplier(
            cursor,
            supplier.gstin,
            supplier.pan
        )

        cursor.execute("""
            INSERT INTO suppliers (
                name, phone, gstin, address,
                contact_person, email, pan, state, pincode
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

        connection.commit()

        return {
            "message": "Supplier created successfully",
            "supplier_id": cursor.lastrowid
        }

    finally:
        connection.close()

@router.get("/")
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
            "suppliers": [dict(row) for row in suppliers]
        }

    finally:
        connection.close()

@router.delete("/{supplier_id}")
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

    finally:
        connection.close()

@router.put("/{supplier_id}")
def update_supplier(supplier_id: int, supplier: SupplierCreate):

    connection = get_connection()

    try:
        cursor = connection.cursor()

        # Check whether supplier exists and is active
        cursor.execute("""
            SELECT id
            FROM suppliers
            WHERE id = ? AND is_active = 1
        """, (supplier_id,))

        existing_supplier = cursor.fetchone()

        if existing_supplier is None:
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

        # Update supplier details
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
            WHERE id = ?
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

        connection.commit()

        return {
            "message": "Supplier updated successfully",
            "supplier_id": supplier_id
        }

    finally:
        connection.close()

@router.get("/{supplier_id}")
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

    finally:
        connection.close()
