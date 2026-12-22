# Architecture

## Runtime overview

FastAPI creates the application in `app/main.py`. The lifespan initializes:

1. Core and migration-based SQLite schema updates
2. The AI incident table
3. Agent registry, task manager, message bus, Main Agent, and Supervisor Agent
4. A daemon background monitoring thread

On shutdown, the monitoring thread receives a stop event and has five seconds to join.

```text
HTTP clients
    |
    v
FastAPI routers
    |
    +--> SQLite connection helpers --> data/vajraa.db
    |
    +--> AI runtime
          +--> Main Agent
          +--> Supervisor Agent
          +--> Task Manager
          +--> Message Bus
          +--> Monitoring Engine
                   |
                   +--> ai_incidents

Ollama HTTP API
    ^
    |
app.ai.agent / app.ai.ollama_client
```

## Database

`app/database.py` owns database initialization. `get_connection()` opens a SQLite connection, enables foreign keys, and uses `sqlite3.Row` for dictionary-like rows.

The database is intentionally file-based and is created at `data/vajraa.db`. The module contains both `CREATE TABLE IF NOT EXISTS` declarations and migrations for older tables.

Main tables:

| Area | Tables |
|---|---|
| Catalog | `categories`, `units`, `products`, `product_unit_conversions`, `brands`, `wire_series`, `wire_specifications` |
| Parties | `suppliers`, `customers`, `company_profile` |
| Purchasing | `purchases`, `purchase_items`, `purchase_expenses`, `expense_allocations` |
| Sales | `sales`, `sales_items` |
| Inventory | `stock_movements` |
| Cost and pricing | `product_cost_history`, `product_price_history` |
| AI monitoring | `ai_incidents` |

Data-changing operations use explicit transactions where stock or invoice consistency is important. SQLite foreign-key enforcement is enabled per connection.

## REST application structure

Routers are registered in `app/main.py`:

| Prefix | Responsibility |
|---|---|
| `/products` | Product CRUD and selling-price updates |
| `/suppliers` | Supplier CRUD and soft deactivation |
| `/wire-series` | Wire-series records |
| `/purchases` | Purchases, purchase items, and expenses |
| `/inventory` | Stock summary, movement history, and adjustments |
| `/sales` | Sales invoices |
| `/customers` | Customer creation and listing |
| `/company` | Company profile |
| `/ai-tools` | Direct financial calculation |
| `/supervisor` | Monitoring status, lifecycle, and incidents |

FastAPI generates OpenAPI automatically. The interactive contract is available at `/docs`.

## Business calculations

### Selling price from margin

Product automatic pricing uses the latest positive landed cost from `product_cost_history`, falling back to `purchase_cost_paise`. It calculates the selling price so the target margin is a margin on the selling price:

```text
selling_price = ceil(landed_cost * 10000 / (10000 - target_margin_bps))
```

Manual selling price updates set `selling_price_mode = MANUAL`; automatic updates set it to `AUTO`. Both modes append a record to `product_price_history`.

### AI tool calculation

`calculate_sale_price()` is Decimal-safe and defines markup as a percentage on purchase cost, not a gross margin on selling price. It returns purchase subtotal, input GST, purchase total, selling subtotal, output GST, final total, and gross profit before GST.

### GST

Sales determine `INTRA_STATE` or `INTER_STATE` by comparing the company state and place of supply:

- Intra-state: GST is split between CGST and SGST.
- Inter-state: GST is represented as IGST.

The sale stores invoice-level and item-level tax breakups.

## Inventory accounting

Stock availability is calculated from `stock_movements`:

- Increases: purchase receipts and `ADJUSTMENT_IN`
- Decreases: `SALE`, `DAMAGE`, and `ADJUSTMENT_OUT`

Purchases append stock movements and update purchase cost history. Sales begin an immediate SQLite transaction, validate stock, append sale movements, and commit the invoice atomically.

The system does not implement database-level stock locking outside SQLite's `BEGIN IMMEDIATE` transaction or a separate authentication/authorization layer.

## AI runtime

### Conversational agent

`run_agent()` sends the current conversation, system prompt, and tool definitions to Ollama. It supports up to five tool-calling rounds. Each successful or failed tool call is added back to the conversation as a tool message.

Ollama is configured in `app/ai/ollama_client.py`:

- Endpoint: `http://localhost:11434/api/chat`
- Model: `qwen3:4b`
- Stream: disabled
- Keep alive: 30 minutes
- Max predicted tokens: 256

### Agent framework

`BaseAgent` provides state, timing, capabilities, and success/failure result handling. `AgentRegistry` owns registered agents. `TaskManager` stores task state in memory and applies a 300-second default timeout. `MessageBus` stores in-memory, unread/read messages and correlation IDs.

Runtime components are process-local: tasks and messages are lost on restart. AI incidents are persistent in SQLite.

### Supervisor and incidents

The Supervisor runs immediately and every 30 seconds by default. It checks:

- Agent `error` and `working` states
- Failed and overdue tasks
- Agent execution warning at 300 seconds
- Agent stuck critical at 600 seconds

The incident manager deduplicates unresolved incidents by `(agent_id, incident_type)`, escalates severity, and never downgrades unresolved severity. Incidents progress `OPEN -> ACKNOWLEDGED -> RESOLVED`. Completed task-overdue incidents can be resolved automatically.
