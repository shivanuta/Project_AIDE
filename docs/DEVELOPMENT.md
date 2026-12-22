# Development

## Prerequisites

- Python 3.12 or later
- Ollama for AI features
- `curl` or an API client for manual requests

## Environment setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
```

Run the server:

```bash
uvicorn app.main:app --reload
```

Run against a different host or port:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

No environment variables are currently required. Ollama endpoint and model settings are code constants.

## Database setup

The database is created lazily during FastAPI lifespan startup. `initialize_database()` and `initialize_incident_table()`:

- Create `data/`
- Create or migrate business tables
- Seed three wire brands
- Seed the default company profile
- Create incident indexes

Delete `data/vajraa.db` only when intentional local reset is desired. The `.gitignore` excludes runtime database and SQLite backup files.

## Tests

The `tests/ai/` suite consists of manual executable verification scripts rather than a formal pytest fixture suite. Run each relevant script from the repository root:

```bash
python3 tests/ai/test_incident_manager.py
python3 tests/ai/test_main_agent_manual.py
python3 tests/ai/test_supervisor_manual.py
python3 tests/ai/test_monitoring_engine.py
```

`test_incident_manager.py` writes a test incident and removes only records whose agent ID is `test_supervisor_agent`. Use the test scripts in a disposable local database when possible.

The monitoring script waits several seconds and starts a real daemon thread. Stop it cleanly if interrupted.

## Conventions

- Keep API routes in `app/*_routes.py`.
- Keep shared SQLite access in `app/database.py`.
- Use integer paise for persisted currency.
- Use basis points for GST, margin, and discount calculations stored in the database.
- Use `Decimal` and `ROUND_HALF_UP` for monetary calculations.
- Raise `fastapi.HTTPException` for API-facing validation and lookup failures.
- Use `AgentResult` and `BaseAgent.process()` for department-agent implementations.
- Keep AI runtime components process-local unless persistence is deliberately added.

## Adding a FastAPI route

1. Create or update a Pydantic request model.
2. Create or update an `APIRouter` with a stable prefix and tag.
3. Use `BEGIN IMMEDIATE` for operations that must update stock and invoice records atomically.
4. Close connections in `finally` blocks.
5. Commit only after all relevant checks succeed.
6. Register the router in `app/main.py`.

## Adding an AI department agent

1. Subclass `BaseAgent`.
2. Define a unique `agent_id`, name, department, description, and capabilities.
3. Implement `process(task) -> dict`.
4. Register the agent in `create_ai_runtime()` or a test registry.
5. Delegate work through `MainAgent.delegate_task()` or `TaskManager`.

The registered runtime currently contains only `main_agent` and `supervisor_agent`; additional department agents can be introduced through `app/ai/runtime.py`.

## Troubleshooting

### Ollama connection fails

Check:

```bash
curl http://localhost:11434/api/tags
ollama list
```

Ensure `qwen3:4b` is downloaded and Ollama is running.

### Database table or migration error

Inspect startup logs, verify write permission on `data/`, and reset only a disposable local database.

### Product selling price cannot be calculated

Verify that a valid purchase cost or positive landed cost is available and that `target_margin_bps` is below `10000`.

### Stock adjustment or sale is rejected

Confirm the product is active and, for sales, confirm available stock is greater than or equal to the requested quantity.
