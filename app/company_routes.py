import logging
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.database import get_connection
from app.auth.dependencies import require_permission


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/company",
    tags=["Company Profile"],
)


GSTIN_PATTERN = re.compile(
    r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$"
)

PINCODE_PATTERN = re.compile(
    r"^[1-9][0-9]{5}$"
)


class CompanyProfileUpdate(BaseModel):
    legal_name: str = Field(min_length=1, max_length=200)
    gstin: str = Field(min_length=15, max_length=15)
    address: str = Field(min_length=1, max_length=500)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    pincode: str = Field(min_length=6, max_length=6)
    logo_path: str | None = None

    @field_validator(
        "legal_name",
        "address",
        "city",
        "state",
        mode="before",
    )
    @classmethod
    def validate_required_text_fields(cls, value):
        if not isinstance(value, str):
            return value

        value = value.strip()

        if not value:
            raise ValueError("This field cannot be empty or whitespace only")

        return value

    @field_validator("gstin")
    @classmethod
    def validate_gstin(cls, value):
        value = value.strip()

        if not GSTIN_PATTERN.fullmatch(value):
            raise ValueError("Invalid GSTIN format")

        return value

    @field_validator("pincode")
    @classmethod
    def validate_pincode(cls, value):
        value = value.strip()

        if not PINCODE_PATTERN.fullmatch(value):
            raise ValueError("Invalid Indian PIN code")

        return value


# --------------------------------
# GET COMPANY PROFILE
# --------------------------------

@router.get("/")
def get_company_profile(
    current_user: dict = Depends(
        require_permission("company.read")
    ),
):
    connection = get_connection()

    try:
        cursor = connection.cursor()

        company = cursor.execute(
            """
            SELECT *
            FROM company_profile
            WHERE id = 1
            """
        ).fetchone()

        if not company:
            raise HTTPException(
                status_code=404,
                detail="Company profile not found",
            )

        return dict(company)

    except HTTPException:
        raise

    except Exception:
        logger.exception(
            "Unexpected error while retrieving company profile"
        )
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while retrieving company profile.",
        )

    finally:
        connection.close()


# --------------------------------
# UPDATE COMPANY PROFILE
# --------------------------------

@router.put("/")
def update_company_profile(
    data: CompanyProfileUpdate,
    current_user: dict = Depends(
        require_permission("company.manage")
    ),
):
    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute(
            """
            UPDATE company_profile
            SET
                legal_name = ?,
                gstin = ?,
                address = ?,
                city = ?,
                state = ?,
                pincode = ?,
                logo_path = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = 1
            """,
            (
                data.legal_name,
                data.gstin,
                data.address,
                data.city,
                data.state,
                data.pincode,
                data.logo_path,
            ),
        )

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404,
                detail="Company profile not found",
            )

        connection.commit()

        return {
            "message": "Company profile updated successfully"
        }

    except HTTPException:
        connection.rollback()
        raise

    except Exception:
        connection.rollback()

        logger.exception(
            "Unexpected error while updating company profile"
        )

        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while updating company profile.",
        )

    finally:
        connection.close()