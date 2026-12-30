
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.financial_calculations import calculate_sale_price
from app.auth.dependencies import require_permission


router = APIRouter(
    prefix="/ai-tools",
    tags=["AI Business Tools"]
)


class SellingPriceRequest(BaseModel):
    quantity: Decimal = Field(gt=0)
    purchase_price: Decimal = Field(ge=0)
    gst_rate: Decimal = Field(default=Decimal("18"), ge=0, le=100)
    markup_rate: Decimal = Field(default=Decimal("25"), ge=0)


@router.post("/calculate-selling-price")
def calculate_selling_price_api(
    request: SellingPriceRequest,
    current_user: dict = Depends(
        require_permission("ai_tools.use")
    )
):
    try:
        result = calculate_sale_price(
            quantity=request.quantity,
            purchase_price=request.purchase_price,
            gst_rate=request.gst_rate,
            markup_rate=request.markup_rate
        )

        return {
            "status": "success",
            "message": "Selling price calculated successfully",
            "calculation": result
        }

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        )
