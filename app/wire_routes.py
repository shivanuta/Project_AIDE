import sqlite3

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.database import get_connection


router = APIRouter(
    prefix="/wire-series",
    tags=["Wire Series"]
)


class WireSeriesCreate(BaseModel):
    brand_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None


@router.post("/")
def create_wire_series(series: WireSeriesCreate):

    connection = get_connection()

    try:
        cursor = connection.cursor()

        # Check whether brand exists and is active
        brand = cursor.execute(
            """
            SELECT id FROM brands
            WHERE id = ? AND is_active = 1
            """,
            (series.brand_id,)
        ).fetchone()

        if not brand:
            raise HTTPException(
                status_code=404,
                detail="Active brand not found"
            )

        # Insert wire series
        cursor.execute(
            """
            INSERT INTO wire_series (
                brand_id,
                name,
                description
            )
            VALUES (?, ?, ?)
            """,
            (
                series.brand_id,
                series.name.strip(),
                series.description
            )
        )

        connection.commit()

        return {
            "message": "Wire series created successfully",
            "id": cursor.lastrowid,
            "brand_id": series.brand_id,
            "name": series.name.strip()
        }

    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="This wire series already exists for the brand"
        )

    finally:
        connection.close()


@router.get("/")
def get_wire_series(brand_id: int | None = None):

    connection = get_connection()

    try:
        cursor = connection.cursor()

        query = """
            SELECT
                ws.id,
                ws.brand_id,
                b.name AS brand_name,
                ws.name AS series_name,
                ws.description
            FROM wire_series ws
            JOIN brands b ON ws.brand_id = b.id
        """

        if brand_id is not None:
            query += " WHERE ws.brand_id = ?"
            rows = cursor.execute(query, (brand_id,)).fetchall()
        else:
            rows = cursor.execute(query).fetchall()

        return [dict(row) for row in rows]

    finally:
        connection.close()