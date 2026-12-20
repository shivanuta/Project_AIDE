
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.database import get_connection

router = APIRouter(
    prefix="/company",
    tags=["Company Profile"]
)


# --------------------------------
# REQUEST MODEL
# --------------------------------

class CompanyProfileUpdate(BaseModel):
    legal_name: str = Field(min_length=1, max_length=200)
    gstin: str = Field(min_length=15, max_length=15)
    address: str = Field(min_length=1)
    city: str
    state: str
    pincode: str = Field(min_length=6, max_length=6)
    logo_path: str | None = None


# --------------------------------
# GET COMPANY PROFILE
# --------------------------------

@router.get("/")
def get_company_profile():

    connection = get_connection()

    try:
        cursor = connection.cursor()

        company = cursor.execute("""
            SELECT *
            FROM company_profile
            WHERE id = 1
        """).fetchone()

        if not company:
            raise HTTPException(
                status_code=404,
                detail="Company profile not found"
            )

        return dict(company)

    finally:
        connection.close()


# --------------------------------
# UPDATE COMPANY PROFILE
# --------------------------------

@router.put("/")
def update_company_profile(data: CompanyProfileUpdate):

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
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
        """, (
            data.legal_name,
            data.gstin,
            data.address,
            data.city,
            data.state,
            data.pincode,
            data.logo_path
        ))

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404,
                detail="Company profile not found"
            )

        connection.commit()

        return {
            "message": "Company profile updated successfully"
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()