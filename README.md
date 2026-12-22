# Project_AIDE

Project_AIDE is a FastAPI business-management backend for Vajraa Building Solutions. It combines inventory, purchasing, sales, GST, supplier/customer, company-profile, and wire-series operations with a local AI runtime backed by Ollama.

## Features

- Product catalog management with HSN, category, unit, purchase cost, margin, and selling-price controls
- Supplier and customer records
- Wire-brand and wire-series cataloging
- Purchase invoices, purchase items, expenses, expense allocations, landed-cost history, and stock movements
- Sales invoices, stock reservation, CGST/SGST/IGST calculation, and discounts
- Inventory summaries and manual stock adjustments
- Company-profile data used for state and GST calculations
- Local Ollama chat integration with one registered calculation tool
- Shared agent registry, task manager, message bus, monitoring engine, and incident store
- Interactive API documentation at `/docs` and alternative docs at `/redoc`

## Technology

- Python 3.12+
- FastAPI and Pydantic
- SQLite, stored at `data/vajraa.db`
- Ollama HTTP API at `http://localhost:11434`
- Default model: `qwen3:4b`

## Quick start

### 1. Install Python dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
```

### 2. Install and start Ollama

Install Ollama separately, start its service, then make the configured model available:

```bash
ollama pull qwen3:4b
ollama serve
```

Ollama must remain available at `http://localhost:11434`. The business APIs can run without Ollama, but AI chat and tool calls will fail until the service and model are available.

### 3. Run the API

```bash
uvicorn app.main:app --reload
```

Open:

- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- Health check: http://127.0.0.1:8000/health

The SQLite database and `ai_incidents` table are created automatically on application startup.

## Basic example

Calculate a selling price:

```bash
curl -X POST http://127.0.0.1:8000/ai-tools/calculate-selling-price \
  -H 'Content-Type: application/json' \
  -d '{
    "quantity": 10,
    "purchase_price": 100,
    "gst_rate": 18,
    "markup_rate": 25
  }'
```

## Project layout

```text
app/
  main.py                 FastAPI application, lifespan, and router registration
  database.py             SQLite connection and schema initialization
  *_routes.py             Business REST API routers
  financial_calculations.py
                          Decimal-safe financial calculations
  ai/
    agent.py              Ollama conversational agent
    ollama_client.py      Ollama chat HTTP client
    tools.py              Ollama tool definitions and dispatch
    runtime.py            Shared AI component construction
    core/                 Agent base, registry, task manager
    communication/        In-memory message bus
    agents/               Main and Supervisor agents
    monitoring/           Background monitor, incidents, supervisor API
static/branding/          Vajraa branding assets
tests/ai/                 Manual AI and monitoring verification scripts
data/                     Runtime SQLite database (gitignored)
```

## Money and units

- Most persisted monetary values use integer paise. Divide these values by 100 to obtain rupees.
- GST and margin values use basis points: `1800` is 18%, `2500` is 25%.
- Discount and percentage fields use basis points where named `_bps`.
- Financial calculations use Python `Decimal`, with final money values rounded to two decimal places using `ROUND_HALF_UP`.
- Purchase and selling markup rules differ: `markup_rate` is markup on purchase cost, while product `target_margin_bps` is a margin on selling price.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [API guide](docs/API.md)
- [Development and testing](docs/DEVELOPMENT.md)
