from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import initialize_database
from app.ai.office.office_routes import router as office_router
from app.product_routes import router as product_router
from app.supplier_routes import router as supplier_router
from app.wire_routes import router as wire_router
from app.purchase_routes import router as purchase_router
from app.inventory_routes import router as inventory_router
from app.sales_routes import router as sales_router
from app.customer_routes import router as customer_router
from app.company_routes import router as company_router
from app.ai_tools_routes import router as ai_tools_router
from app.auth.models import initialize_auth_tables
from app.auth.routes import router as auth_router
from app.ai.runtime import create_ai_runtime
from app.ai.monitoring.incident_manager import initialize_incident_table
from app.ai.monitoring.supervisor_routes import (
    router as supervisor_router,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize the existing Vajraa database.
    initialize_database()
    initialize_auth_tables()
    initialize_incident_table()

    # Create shared AI infrastructure.
    app.state.ai_runtime = create_ai_runtime()

    # Start independent Supervisor monitoring.
    app.state.ai_runtime["monitoring_engine"].start()

    print("Project_AIDE AI runtime initialized.")
    print("Supervisor monitoring started.")

    try:
        yield
    finally:
        # Stop monitoring when the application shuts down.
        app.state.ai_runtime["monitoring_engine"].stop()
        print("Supervisor monitoring stopped.")


app = FastAPI(
    title="Vajraa Building Solutions",
    description="Business Management System",
    version="1.0.0",
    lifespan=lifespan,
)


# Existing Vajraa API routers.
app.include_router(product_router)
app.include_router(supplier_router)
app.include_router(wire_router)
app.include_router(purchase_router)
app.include_router(inventory_router)
app.include_router(sales_router)
app.include_router(customer_router)
app.include_router(company_router)
app.include_router(ai_tools_router)
app.include_router(auth_router)

# Project_AIDE Supervisor API.
app.include_router(supervisor_router)
app.include_router(office_router)


@app.get("/")
def home():
    return {
        "message": "Welcome to Vajraa Building Solutions!",
        "status": "Running successfully",
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
    }
