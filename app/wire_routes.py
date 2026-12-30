import logging
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.database import get_connection
from app.auth.dependencies import require_permission


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/wire-series",
    tags=["Wire Series"],
)


class WireSeriesCreate(BaseModel):
    brand_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value):
        if isinstance(value, str):
            value = value.strip()

            if not value:
                raise ValueError("Wire series name cannot be blank")

        return value

    @field_validator("description", mode="before")
    @classmethod
    def validate_description(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None

        return value


@router.post("/")
def create_wire_series(
    series: WireSeriesCreate,
    current_user: dict = Depends(
        require_permission("products.manage")
    ),
):
    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        brand = cursor.execute(
            """
            SELECT id FROM brands
            WHERE id = ? AND is_active = 1
            """,
            (series.brand_id,),
        ).fetchone()

        if not brand:
            raise HTTPException(
                status_code=404,
                detail="Active brand not found",
            )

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
                series.name,
                series.description,
            ),
        )

        series_id = cursor.lastrowid

        connection.commit()

        return {
            "message": "Wire series created successfully",
            "id": series_id,
            "brand_id": series.brand_id,
            "name": series.name,
        }

    except sqlite3.IntegrityError:
        if connection:
            connection.rollback()

        raise HTTPException(
            status_code=409,
            detail="This wire series already exists for the brand",
        )

    except HTTPException:
        if connection:
            connection.rollback()
        raise

    except Exception:
        if connection:
            connection.rollback()

        logger.exception("Failed to create wire series")

        raise HTTPException(
            status_code=500,
            detail="Unable to create wire series",
        )

    finally:
        if connection:
            connection.close()


@router.get("/")
def get_wire_series(
    brand_id: int | None = Query(default=None, gt=0),
    current_user: dict = Depends(
        require_permission("products.read")
    ),
):
    connection = None

    try:
        connection = get_connection()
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
            rows = cursor.execute(
                query,
                (brand_id,),
            ).fetchall()
        else:
            rows = cursor.execute(query).fetchall()

        return [dict(row) for row in rows]

    except Exception:
        logger.exception("Failed to retrieve wire series")

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve wire series",
        )

    finally:
        if connection:
            connection.close()