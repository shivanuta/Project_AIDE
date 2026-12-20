
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.database import get_connection

router = APIRouter(
    prefix="/customers",
    tags=["Customers"]
)


class CustomerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    phone: str | None = None
    gstin: str | None = None
    address: str | None = None
    state: str | None = None
    pincode: str | None = None


@router.post("/")
def create_customer(data: CustomerCreate):
    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO customers (
                name, phone, gstin, address, state, pincode
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            data.name.strip(),
            data.phone,
            data.gstin,
            data.address,
            data.state,
            data.pincode
        ))

        customer_id = cursor.lastrowid
        connection.commit()

        return {
            "message": "Customer created successfully",
            "customer_id": customer_id,
            "name": data.name.strip()
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


@router.get("/")
def get_customers():
    connection = get_connection()

    try:
        cursor = connection.cursor()

        customers = cursor.execute("""
            SELECT
                id, name, phone, gstin,
                address, state, pincode
            FROM customers
            ORDER BY name
        """).fetchall()

        return {
            "total_customers": len(customers),
            "customers": [dict(row) for row in customers]
        }

    finally:
        connection.close()