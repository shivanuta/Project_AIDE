
import logging

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from app.database import get_connection
from app.auth.dependencies import require_permission

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/products",
    tags=["Products"]
)

class ProductCreate(BaseModel):
    sku: str
    name: str
    brand: str
    category_id: int
    stock_unit_id: int
    hsn_code: str
    mrp_paise: int = Field(gt=0)
    purchase_cost_paise: int = Field(ge=0)
    gst_rate_bps: int = Field(ge=0, le=10000)
    target_margin_bps: int = Field(ge=0, lt=10000)
    minimum_margin_bps: int = Field(ge=0, lt=10000)

class ProductUpdate(BaseModel):
    sku: str
    name: str
    brand: str
    category_id: int
    stock_unit_id: int
    hsn_code: str
    mrp_paise: int = Field(gt=0)
    purchase_cost_paise: int = Field(ge=0)
    gst_rate_bps: int = Field(ge=0, le=10000)
    target_margin_bps: int = Field(ge=0, lt=10000)
    minimum_margin_bps: int = Field(ge=0, lt=10000)

class ManualSellingPriceUpdate(BaseModel):
    selling_price_paise: int = Field(gt=0)

def calculate_selling_price(
    cursor,
    product_id: int,
    purchase_cost_paise: int,
    target_margin_bps: int
):
    """
    Calculate selling price using the latest landed cost.
    Falls back to purchase_cost_paise if landed cost is unavailable.
    """

    if target_margin_bps < 0 or target_margin_bps >= 10000:
        raise HTTPException(
            status_code=400,
            detail="Target margin must be between 0% and 100%"
        )

    # Fetch latest landed cost
    cursor.execute("""
        SELECT landed_cost_paise
        FROM product_cost_history
        WHERE product_id = ?
        ORDER BY recorded_at DESC, id DESC
        LIMIT 1
    """, (product_id,))

    cost_record = cursor.fetchone()

    if cost_record and cost_record["landed_cost_paise"] > 0:
        landed_cost_paise = cost_record["landed_cost_paise"]
        cost_source = "LANDED_COST"
    else:
        landed_cost_paise = purchase_cost_paise
        cost_source = "PURCHASE_COST"

    if landed_cost_paise <= 0:
        raise HTTPException(
            status_code=400,
            detail="Valid purchase cost or landed cost is required"
        )

    # Calculate selling price using margin on selling price
    denominator = 10000 - target_margin_bps

    selling_price_paise = (
        landed_cost_paise * 10000 + denominator - 1
    ) // denominator

    return {
        "landed_cost_paise": landed_cost_paise,
        "cost_source": cost_source,
        "selling_price_paise": selling_price_paise
    }

@router.get(
    "/",
    dependencies=[Depends(require_permission("products.read"))],
)
def get_products(
    search: str = None,
    brand: str = None,
    category_id: int = None,
    page: int = 1,
    page_size: int = 20,
):

    if page < 1:
        raise HTTPException(
            status_code=400,
            detail="Page must be greater than 0"
        )

    if page_size < 1 or page_size > 100:
        raise HTTPException(
            status_code=400,
            detail="Page size must be between 1 and 100"
        )

    conn = get_connection()

    try:
        cursor = conn.cursor()

        query = """
            SELECT
                id,
                sku,
                name,
                brand,
                category_id,
                mrp_paise,
                purchase_cost_paise,
                gst_rate_bps,
                target_margin_bps,
                minimum_margin_bps
            FROM products
            WHERE is_active = 1
        """

        params = []

        if search:
            query += " AND (name LIKE ? OR sku LIKE ?)"
            search_value = f"%{search}%"
            params.extend([search_value, search_value])

        if brand:
            query += " AND brand LIKE ?"
            params.append(f"%{brand}%")

        if category_id is not None:
            query += " AND category_id = ?"
            params.append(category_id)

        # Count matching products before pagination
        count_query = """
            SELECT COUNT(*)
            FROM products
            WHERE is_active = 1
        """

        count_params = []

        if search:
            count_query += " AND (name LIKE ? OR sku LIKE ?)"
            search_value = f"%{search}%"
            count_params.extend([search_value, search_value])

        if brand:
            count_query += " AND brand LIKE ?"
            count_params.append(f"%{brand}%")

        if category_id is not None:
            count_query += " AND category_id = ?"
            count_params.append(category_id)

        cursor.execute(count_query, count_params)
        total_products = cursor.fetchone()[0]

        # Calculate pagination
        offset = (page - 1) * page_size

        query += " ORDER BY id LIMIT ? OFFSET ?"
        params.extend([page_size, offset])

        cursor.execute(query, params)
        products = cursor.fetchall()

        total_pages = (
            total_products + page_size - 1
        ) // page_size

        return {
            "total_products": total_products,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "products": [dict(product) for product in products]
        }

    finally:
        conn.close()


@router.post("/", status_code=201)
def create_product(
    product: ProductCreate,
    current_user: dict = Depends(require_permission("products.manage"))
):

    conn = get_connection()

    try:
        cursor = conn.cursor()

        if product.target_margin_bps < product.minimum_margin_bps:
            raise HTTPException(
                status_code=400,
                detail="Target margin cannot be lower than minimum margin"
            )

        # 1. Check whether category exists
        cursor.execute(
            "SELECT id FROM categories WHERE id = ?",
            (product.category_id,)
        )

        if cursor.fetchone() is None:
            raise HTTPException(
                status_code=404,
                detail="Category not found"
            )

        # 2. Check whether stock unit exists
        cursor.execute(
            "SELECT id FROM units WHERE id = ?",
            (product.stock_unit_id,)
        )

        if cursor.fetchone() is None:
            raise HTTPException(
                status_code=404,
                detail="Stock unit not found"
            )

        # 3. Insert product into database
        cursor.execute("""
            INSERT INTO products (
                sku,
                name,
                brand,
                category_id,
                stock_unit_id,
                hsn_code,
                mrp_paise,
                purchase_cost_paise,
                gst_rate_bps,
                target_margin_bps,
                minimum_margin_bps
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            product.sku,
            product.name,
            product.brand,
            product.category_id,
            product.stock_unit_id,
            product.hsn_code,
            product.mrp_paise,
            product.purchase_cost_paise,
            product.gst_rate_bps,
            product.target_margin_bps,
            product.minimum_margin_bps
        ))

        product_id = cursor.lastrowid

        # 4. Calculate automatic selling price
        pricing = calculate_selling_price(
            cursor=cursor,
            product_id=product_id,
            purchase_cost_paise=product.purchase_cost_paise,
            target_margin_bps=product.target_margin_bps
        )

        selling_price_paise = pricing["selling_price_paise"]

        # 5. Calculate maximum selling price allowed by MRP
        max_selling_price_paise = (
            product.mrp_paise * 10000
        ) // (10000 + product.gst_rate_bps)

        # 6. Validate selling price against MRP
        if selling_price_paise > max_selling_price_paise:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Calculated selling price exceeds MRP. "
                    "Please review the purchase cost, target margin or MRP."
                )
            )

        # 7. Save automatic selling price
        cursor.execute("""
            UPDATE products
            SET
                selling_price_paise = ?,
                selling_price_mode = 'AUTO',
                selling_price_updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (
            selling_price_paise,
            product_id
        ))

        # Record initial selling price in history
        record_price_change(
            cursor=cursor,
            product_id=product_id,
            previous_price_paise=None,
            new_price_paise=selling_price_paise,
            previous_mode=None,
            new_mode="AUTO",
            change_reason="Switched to automatic pricing",
            changed_by=current_user["username"]
        )

        # 8. Commit transaction
        conn.commit()

        # 9. Return product details
        return {
            "message": "Product created successfully",
            "product_id": product_id,
            "sku": product.sku,
            "name": product.name,
            "landed_cost_paise": pricing["landed_cost_paise"],
            "cost_source": pricing["cost_source"],
            "selling_price_paise": selling_price_paise,
            "selling_price_rupees": selling_price_paise / 100,
            "gst_rate_bps": product.gst_rate_bps,
            "pricing_mode": "AUTO"
        }

    except HTTPException:
        conn.rollback()
        raise

    except Exception:
        conn.rollback()
        logger.exception("Unexpected error in product route")
        raise HTTPException(
            status_code=500,
            detail="An internal error occurred while processing the product request"
        )

    finally:
        conn.close()



def record_price_change(
    cursor,
    product_id: int,
    previous_price_paise: int | None,
    new_price_paise: int,
    previous_mode: str | None,
    new_mode: str,
    change_reason: str = None,
    changed_by: str = "SYSTEM"
):
    """
    Record product selling price changes in price history.
    """

    # 1. Validate new selling price
    if new_price_paise < 0:
        raise ValueError("New selling price cannot be negative")

    # 2. Validate previous selling price
    if previous_price_paise is not None and previous_price_paise < 0:
        raise ValueError("Previous selling price cannot be negative")

    # 3. Validate pricing modes
    valid_modes = ("AUTO", "MANUAL")

    if new_mode not in valid_modes:
        raise ValueError("Invalid new pricing mode")

    if previous_mode is not None and previous_mode not in valid_modes:
        raise ValueError("Invalid previous pricing mode")

    # 4. Skip history if price and mode are unchanged
    if (
        previous_price_paise == new_price_paise
        and previous_mode == new_mode
    ):
        return

    # 5. Insert price history
    cursor.execute("""
        INSERT INTO product_price_history (
            product_id,
            previous_price_paise,
            new_price_paise,
            previous_mode,
            new_mode,
            change_reason,
            changed_by
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        product_id,
        previous_price_paise,
        new_price_paise,
        previous_mode,
        new_mode,
        change_reason,
        changed_by
    ))

@router.get(
    "/{product_id}",
    dependencies=[Depends(require_permission("products.read"))]
)
def get_product_by_id(product_id: int):

    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                id,
                sku,
                name,
                brand,
                category_id,
                stock_unit_id,
                hsn_code,
                mrp_paise,
                purchase_cost_paise,
                gst_rate_bps,
                target_margin_bps,
                minimum_margin_bps,
                selling_price_paise,
                selling_price_mode,
                selling_price_updated_at
            FROM products
            WHERE id = ? AND is_active = 1
        """, (product_id,))

        product = cursor.fetchone()

        if product is None:
            raise HTTPException(
                status_code=404,
                detail="Product not found"
            )

        result = dict(product)

        # Calculate GST-inclusive selling price
        selling_price = result["selling_price_paise"]
        gst_rate = result["gst_rate_bps"]

        gst_amount = (
            selling_price * gst_rate + 5000
        ) // 10000

        result["selling_price_rupees"] = selling_price / 100
        result["gst_amount_paise"] = gst_amount
        result["customer_price_paise"] = selling_price + gst_amount
        result["customer_price_rupees"] = (
            result["customer_price_paise"] / 100
        )

        return result

    finally:
        conn.close()

@router.put("/{product_id}")
def update_product(
    product_id: int,
    product: ProductUpdate,
    current_user: dict = Depends(require_permission("products.manage"))
):

    conn = get_connection()

    try:
        cursor = conn.cursor()

        # 1. Check whether product exists
        cursor.execute("""
            SELECT
                id,
                selling_price_mode,
                selling_price_paise
            FROM products
            WHERE id = ? AND is_active = 1
        """, (product_id,))

        existing_product = cursor.fetchone()

        if existing_product is None:
            raise HTTPException(
                status_code=404,
                detail="Product not found"
            )

        # 2. Preserve previous price and mode
        previous_price_paise = existing_product["selling_price_paise"]
        previous_mode = existing_product["selling_price_mode"]

        # 3. Validate target margin against minimum margin
        if product.target_margin_bps < product.minimum_margin_bps:
            raise HTTPException(
                status_code=400,
                detail="Target margin cannot be lower than minimum margin"
            )

        # 4. Check category
        cursor.execute(
            "SELECT id FROM categories WHERE id = ?",
            (product.category_id,)
        )

        if cursor.fetchone() is None:
            raise HTTPException(
                status_code=404,
                detail="Category not found"
            )

        # 5. Check stock unit
        cursor.execute(
            "SELECT id FROM units WHERE id = ?",
            (product.stock_unit_id,)
        )

        if cursor.fetchone() is None:
            raise HTTPException(
                status_code=404,
                detail="Stock unit not found"
            )

        # 6. Preserve current pricing mode
        pricing_mode = previous_mode

        selling_price_paise = previous_price_paise
        pricing = None

        # 7. Recalculate only in AUTO mode
        if pricing_mode == "AUTO":

            pricing = calculate_selling_price(
                cursor=cursor,
                product_id=product_id,
                purchase_cost_paise=product.purchase_cost_paise,
                target_margin_bps=product.target_margin_bps
            )

            selling_price_paise = pricing["selling_price_paise"]

        # 8. Validate selling price against MRP
        max_selling_price_paise = (
            product.mrp_paise * 10000
        ) // (10000 + product.gst_rate_bps)

        if selling_price_paise > max_selling_price_paise:
            raise HTTPException(
                status_code=400,
                detail="Selling price exceeds MRP. Please review the cost, margin or MRP."
            )

        # 9. Update product details
        cursor.execute("""
            UPDATE products
            SET
                sku = ?,
                name = ?,
                brand = ?,
                category_id = ?,
                stock_unit_id = ?,
                hsn_code = ?,
                mrp_paise = ?,
                purchase_cost_paise = ?,
                gst_rate_bps = ?,
                target_margin_bps = ?,
                minimum_margin_bps = ?,
                selling_price_paise = ?,
                selling_price_updated_at = CASE
                    WHEN ? = 'AUTO' THEN CURRENT_TIMESTAMP
                    ELSE selling_price_updated_at
                END
            WHERE id = ?
        """, (
            product.sku,
            product.name,
            product.brand,
            product.category_id,
            product.stock_unit_id,
            product.hsn_code,
            product.mrp_paise,
            product.purchase_cost_paise,
            product.gst_rate_bps,
            product.target_margin_bps,
            product.minimum_margin_bps,
            selling_price_paise,
            pricing_mode,
            product_id
        ))

        # 10. Record price change in history
        record_price_change(
            cursor=cursor,
            product_id=product_id,
            previous_price_paise=previous_price_paise,
            new_price_paise=selling_price_paise,
            previous_mode=previous_mode,
            new_mode=pricing_mode,
            change_reason=(
                "Product updated - automatic price recalculated"
                if pricing_mode == "AUTO"
                else "Product updated - manual price retained"
            ),
            changed_by=current_user["username"]
        )

        # 11. Commit transaction
        conn.commit()

        return {
            "message": "Product updated successfully",
            "product_id": product_id,
            "selling_price_paise": selling_price_paise,
            "selling_price_rupees": selling_price_paise / 100,
            "pricing_mode": pricing_mode,
            "cost_source": pricing["cost_source"] if pricing else "MANUAL"
        }

    except HTTPException:
        conn.rollback()
        raise

    except Exception:
        conn.rollback()
        logger.exception("Unexpected error in product route")
        raise HTTPException(
            status_code=500,
            detail="An internal error occurred while processing the product request"
        )

    finally:
        conn.close()

@router.put("/{product_id}/selling-price/manual")
def update_manual_selling_price(
    product_id: int,
    price_data: ManualSellingPriceUpdate,
    current_user: dict = Depends(require_permission("products.pricing.manage"))
):

    conn = get_connection()

    try:
        cursor = conn.cursor()

        # 1. Fetch product details
        cursor.execute("""
            SELECT
                id,
                purchase_cost_paise,
                mrp_paise,
                gst_rate_bps,
                minimum_margin_bps,
                selling_price_paise,
                selling_price_mode
            FROM products
            WHERE id = ? AND is_active = 1
        """, (product_id,))

        product = cursor.fetchone()

        if product is None:
            raise HTTPException(
                status_code=404,
                detail="Product not found"
            )

        # 2. Preserve previous price and mode
        previous_price_paise = product["selling_price_paise"]
        previous_mode = product["selling_price_mode"]

        # 3. Fetch latest landed cost
        cursor.execute("""
            SELECT landed_cost_paise
            FROM product_cost_history
            WHERE product_id = ?
            ORDER BY recorded_at DESC, id DESC
            LIMIT 1
        """, (product_id,))

        cost_record = cursor.fetchone()

        if cost_record and cost_record["landed_cost_paise"] > 0:
            landed_cost_paise = cost_record["landed_cost_paise"]
            cost_source = "LANDED_COST"
        else:
            landed_cost_paise = product["purchase_cost_paise"]
            cost_source = "PURCHASE_COST"

        if landed_cost_paise <= 0:
            raise HTTPException(
                status_code=400,
                detail="Valid purchase cost or landed cost is required"
            )

        # 4. Get requested manual selling price
        selling_price_paise = price_data.selling_price_paise

        # 5. Calculate actual margin
        actual_margin_bps = (
            (selling_price_paise - landed_cost_paise) * 10000
        ) // selling_price_paise

        # 6. Validate minimum margin
        if actual_margin_bps < product["minimum_margin_bps"]:
            raise HTTPException(
                status_code=400,
                detail="Manual selling price is below the minimum margin"
            )

        # 7. Calculate maximum selling price allowed by MRP
        max_selling_price_paise = (
            product["mrp_paise"] * 10000
        ) // (10000 + product["gst_rate_bps"])

        if selling_price_paise > max_selling_price_paise:
            raise HTTPException(
                status_code=400,
                detail="Manual selling price exceeds MRP"
            )

        # 8. Save manual selling price
        cursor.execute("""
            UPDATE products
            SET
                selling_price_paise = ?,
                selling_price_mode = 'MANUAL',
                selling_price_updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (
            selling_price_paise,
            product_id
        ))

        # 9. Record price change in history
        record_price_change(
            cursor=cursor,
            product_id=product_id,
            previous_price_paise=previous_price_paise,
            new_price_paise=selling_price_paise,
            previous_mode=previous_mode,
            new_mode="MANUAL",
            change_reason="Manual selling price updated",
            changed_by=current_user["username"]
        )

        # 10. Commit transaction
        conn.commit()

        # 11. Return result
        return {
            "message": "Manual selling price updated successfully",
            "product_id": product_id,
            "landed_cost_paise": landed_cost_paise,
            "cost_source": cost_source,
            "selling_price_paise": selling_price_paise,
            "selling_price_rupees": selling_price_paise / 100,
            "actual_margin_bps": actual_margin_bps,
            "actual_margin_percentage": actual_margin_bps / 100,
            "minimum_margin_bps": product["minimum_margin_bps"],
            "pricing_mode": "MANUAL"
        }

    except HTTPException:
        conn.rollback()
        raise

    except Exception:
        conn.rollback()
        logger.exception("Unexpected error in product route")
        raise HTTPException(
            status_code=500,
            detail="An internal error occurred while processing the product request"
        )

    finally:
        conn.close()

@router.put("/{product_id}/selling-price/auto")
def switch_to_auto_selling_price(
    product_id: int,
    current_user: dict = Depends(require_permission("products.pricing.manage"))
):

    conn = get_connection()

    try:
        cursor = conn.cursor()

        # 1. Fetch product details
        cursor.execute("""
            SELECT
                id,
                purchase_cost_paise,
                mrp_paise,
                gst_rate_bps,
                target_margin_bps,
                minimum_margin_bps,
                selling_price_paise,
                selling_price_mode
            FROM products
            WHERE id = ? AND is_active = 1
        """, (product_id,))

        product = cursor.fetchone()

        if product is None:
            raise HTTPException(
                status_code=404,
                detail="Product not found"
            )

        # Preserve previous price and mode
        previous_price_paise = product["selling_price_paise"]
        previous_mode = product["selling_price_mode"]

        # 2. Validate target margin
        if product["target_margin_bps"] < product["minimum_margin_bps"]:
            raise HTTPException(
                status_code=400,
                detail="Target margin cannot be lower than minimum margin"
            )

        # 3. Calculate automatic selling price
        pricing = calculate_selling_price(
            cursor=cursor,
            product_id=product_id,
            purchase_cost_paise=product["purchase_cost_paise"],
            target_margin_bps=product["target_margin_bps"]
        )

        selling_price_paise = pricing["selling_price_paise"]

        # 4. Calculate maximum selling price allowed by MRP
        max_selling_price_paise = (
            product["mrp_paise"] * 10000
        ) // (10000 + product["gst_rate_bps"])

        # 5. Validate MRP
        if selling_price_paise > max_selling_price_paise:
            raise HTTPException(
                status_code=400,
                detail="Calculated selling price exceeds MRP"
            )

        # 6. Update pricing mode to AUTO
        cursor.execute("""
            UPDATE products
            SET
                selling_price_paise = ?,
                selling_price_mode = 'AUTO',
                selling_price_updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (
            selling_price_paise,
            product_id
        ))

        # 7. Record price change in history
        record_price_change(
            cursor=cursor,
            product_id=product_id,
            previous_price_paise=previous_price_paise,
            new_price_paise=selling_price_paise,
            previous_mode=previous_mode,
            new_mode="AUTO",
            change_reason="Switched to automatic pricing",
            changed_by=current_user["username"]
        )

        conn.commit()

        # 8. Return updated pricing details
        return {
            "message": "Product switched to AUTO pricing successfully",
            "product_id": product_id,
            "landed_cost_paise": pricing["landed_cost_paise"],
            "cost_source": pricing["cost_source"],
            "selling_price_paise": selling_price_paise,
            "selling_price_rupees": selling_price_paise / 100,
            "target_margin_bps": product["target_margin_bps"],
            "pricing_mode": "AUTO"
        }

    except HTTPException:
        conn.rollback()
        raise

    except Exception:
        conn.rollback()
        logger.exception("Unexpected error in product route")
        raise HTTPException(
            status_code=500,
            detail="An internal error occurred while processing the product request"
        )

    finally:
        conn.close()

@router.delete("/{product_id}")
def deactivate_product(
    product_id: int,
    current_user: dict = Depends(require_permission("products.manage"))
):

    conn = get_connection()

    try:
        cursor = conn.cursor()

        # Check whether product exists and is active
        cursor.execute("""
            SELECT id
            FROM products
            WHERE id = ? AND is_active = 1
        """, (product_id,))

        product = cursor.fetchone()

        if product is None:
            raise HTTPException(
                status_code=404,
                detail="Active product not found"
            )

        # Deactivate product instead of deleting it
        cursor.execute("""
            UPDATE products
            SET is_active = 0
            WHERE id = ?
        """, (product_id,))

        conn.commit()

        return {
            "message": "Product deactivated successfully",
            "product_id": product_id
        }

    except HTTPException:
        conn.rollback()
        raise

    except Exception:
        conn.rollback()
        logger.exception("Unexpected error in product route")
        raise HTTPException(
            status_code=500,
            detail="An internal error occurred while processing the product request"
        )

    finally:
        conn.close()
