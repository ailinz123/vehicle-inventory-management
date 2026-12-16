# Vehicle Inventory & Reservation Management System

A local English-language automotive retail demonstration completed through **Increment 07**: cross-city inventory sharing within one simulated region, reservations, FIFO waitlists, customer ordering, and regional reporting. All accounts and records are fictional. This is not a production system or a real SAP implementation.

## Current functionality

- Permission-scoped inventory, VIN details and combined filters. Dynamic facets update draft choices; **Apply filters** commits the visible results.
- Thirty-minute reservations, single-use order codes, release, same-user/VIN 24-hour cooldown and FIFO allocation. At most one Active reservation and three combined Active + Waiting resources per internal user.
- Personal reservation/waitlist histories; customer code preview, final revalidation, atomic ordering and own order history; Sales Consultant **My Sales Orders** restricted to attributed orders.
- Regional BA overview, transaction monitor, filtered history and CSV exports. Reservation Rate = Reserved / (Available + Reserved); zero denominators show N/A. Inventory Explorer has six separately filtered analyses.
- Shared persistent Demo Clock, confirmed transactional reset, and independent Ordinary Mode database.
- Compact responsive UI with final accent **#F28C28**, dark text, semantic status colors and a persistent Switch account border.

Payment, cancellation, CRM, lead management, master-data editing and independent order-code protection are not implemented. Functional scope is frozen.

## Architecture and project files

Python 3.13 was used for validation. This is a modular monolith using Flask, SQLAlchemy, SQLite, Jinja, Bootstrap, JavaScript and Pytest. Twelve business entities and two technical singletons (DemoState and DatabaseMode) persist the business and clock/mode state.

| Path | Responsibility |
| --- | --- |
| `inventory_app/__init__.py` | App factory, database sessions, initialization CLI |
| `inventory_app/models.py`, `seed.py`, `general_seed.py`, `migrations.py` | Schema, two deterministic datasets, additive migrations |
| `inventory_app/access.py`, `inventory.py`, `routes.py` | Permissions, inventory queries and HTTP routes |
| `inventory_app/reservations.py`, `orders.py` | Reservation/FIFO engine and atomic customer ordering |
| `inventory_app/clock.py`, `demo.py`, `database_mode.py`, `database_backup.py` | Unified time, mode isolation, transactional reset and verified backups |
| `inventory_app/analytics.py`, `regional_history.py` | Entity-based metrics, history and exports |
| `inventory_app/templates/`, `inventory_app/static/` | English UI and local assets, including Bootstrap MIT license |
| `tests/` | Python suite and retained browser regression script |
| `docs/` | Three design documents, Change Log and two review reports |
| `instance/inventory.sqlite` | Generated locally by initialization; excluded from the public repository |
| `releases/` | Local delivery packages and manifests; excluded from the public repository |

## Install and start

Clone or download the public source repository, then open its project directory in PowerShell. The repository contains neither an existing SQLite database nor the local delivery ZIP. Python 3.13 is the validated version.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m flask --app inventory_app init-db --dataset general
.venv\Scripts\python.exe -m flask --app inventory_app run --host 127.0.0.1 --port 5000
```

Open **http://127.0.0.1:5000**. Reuse the existing `.venv` if already installed. On macOS/Linux, replace `.venv\Scripts\python.exe` with `.venv/bin/python`.

Initialization creates the complete General Demo Dataset from code, including accounts, organizations, vehicles, options and example transactions. No downloaded database is required. Use the default Demo configuration for this walkthrough; remove any inherited `INVENTORY_DATABASE_URL` override that points to another project. Do not use `--reset` for a fresh checkout.

If separately given a local delivery ZIP containing a database, its snapshot can instead be started without initialization. That ZIP is not part of this public repository.

Starting/restarting never seeds or resets the database. Repeating `init-db` without `--reset` preserves existing records and performs supported additive upgrades. Missing initialization produces an explanatory 503 response.

## Accounts and sharing

Select a preset account; passwords are not required for this isolated local simulation. Sales accounts are grouped by city, initially showing two per city, with the rest expandable.

| Dataset | Sales accounts | Regional BA | Customers |
| --- | --- | --- | --- |
| General | `sales.sh.01`–`sales.sh.06`; equivalent `.01`–`.06` for `hz`, `nj`, `sz`, `nb` | `ba.east.01`, `ba.east.02` | `customer.001`–`customer.050` |
| Controlled | `sales.sh`, `sales.hz` | `ba.east` | `customer.demo` |

Sales Consultants access own-city Local vehicles and all Regional vehicles. Regional BA accesses all vehicles under the same reservation rules. Customers use the separate portal and cannot access internal inventory. Backend authorization and CSRF checks protect actions. Switching accounts changes only the session, never time or business data.

General contains 1 region, 5 cities, 10 stores, 5 warehouses, 30 salespeople, 2 BAs, 50 customers, 120 vehicles, 3 models and 9 variants. VINs are `GDEM` plus a 13-digit sequential number.

| City | VIN suffixes | Local | Regional | Visible per salesperson |
| --- | --- | ---: | ---: | ---: |
| Shanghai | 1–32 | 20 | 12 | 68 |
| Hangzhou | 33–60 | 17 | 11 | 65 |
| Nanjing | 61–84 | 14 | 10 | 62 |
| Suzhou | 85–104 | 12 | 8 | 60 |
| Ningbo | 105–120 | 9 | 7 | 57 |

Local VINs come first within each range; both BAs see all 120. General initially has 91 Available, 10 Reserved, 5 Order Assigned and 14 Blocked vehicles, with FIFO ties, cooldown and quota scenarios. Controlled remains the eight-vehicle fixture used by focused tests. These are initial fixture facts, not current counts after user operations.

## Persistence, clock and reset

Closing the browser or restarting preserves all committed business records and Demo time in the locally generated database. Initialization is separate from startup; restarting never returns to the initial seed.

Every business module uses the backend UTC clock. Demo starts at `2026-12-08 12:00:00 UTC` on initialization/reset and advances explicitly. Long jumps process all intervening expiry/allocation events chronologically. Ordinary Mode uses real UTC and settles due events on relevant business requests; there is no background scheduler. Refresh other tabs after a Demo advance.

All signed-in simulated roles can use Demo controls independently of business permissions. Web reset defaults to General, places Controlled under Advanced options and offers optional backup (off by default). Explicit confirmation, mode isolation, CSRF/generation protection and atomic rollback remain required.

CLI reset replaces the scenario and always creates a verified backup. Stop the server before an intentional reset:

```powershell
.venv\Scripts\python.exe -m flask --app inventory_app init-db --dataset general --reset
```

Use `--dataset controlled --reset` for the small fixture. CLI initialization defaults to Controlled without a dataset argument. Selecting a dataset without `--reset` never replaces an initialized database. CLI backups are saved beside the selected database as `inventory.backup-<UTC timestamp>-<unique suffix>.sqlite`; retain the printed path. Backup or seeding failure preserves the original data. Select an account again after reset.

| Environment variable | Default / purpose |
| --- | --- |
| `INVENTORY_DEMO_MODE` | `true`; `false` uses Ordinary Mode and denies HTTP demo controls and CLI reset |
| `INVENTORY_DATABASE_URL` | Optional SQLite URL; Demo defaults to `instance/inventory.sqlite`, Ordinary to `instance/inventory-ordinary.sqlite` |
| `INVENTORY_SECRET_KEY` | Random per process; optionally supply a stable private value for persistent sessions |

Mode identity is persisted and checked even for explicit database URLs. Changing configuration does not convert a database. To initialize Ordinary Mode, set `INVENTORY_DEMO_MODE=false`, leave the URL unset or select a separate empty/Ordinary database, then run `init-db --dataset general`. Do not edit mode markers. Legacy Demo migration guidance remains in the Core Transaction Review.

Keep the server bound to localhost. A restart can require selecting an account again because of the process-specific session key, but never clears business data. Private environment files must stay outside delivery packages.

## Tests and known limitations

```powershell
.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

Tests use isolated SQLite databases, not the business database. Coverage includes constraints, prices, sharing/roles, quota/cooldown/FIFO, time boundaries and jumps, order races/rollback, mode isolation, reset/backup failures, reporting, exports and ownership isolation.

`tests/browser_increment07.js` is a Playwright page-function, not a Pytest test or standalone Node command. It needs an external Playwright runner and an isolated General server on port 5057; never point it at the business database. Browser-runner provisioning remains FIR-004; no new dependency is introduced here.

Bootstrap 5.3.3 CSS and its MIT license are vendored under `inventory_app/static/vendor/`, so no CDN is required. Reporting contention at larger scale (FIR-003) and version ranges instead of an exact dependency lock (FIR-005) remain documented limitations.

## Documentation, archives and outstanding delivery

- [Business Requirements](docs/business-requirements.md)
- [Functional Specification](docs/functional-specification.md)
- [Data Model](docs/data-model.md)
- [Change Log](docs/change-log.md)
- [Core Transaction Review](docs/core-transaction-review.md)
- [Final Integration Review](docs/final-integration-review.md)

Dated increment/review sections preserve their original acceptance facts, colors, database counts and test results. They describe the state at that time. CTR-001–003 and FIR-001/002 are resolved; FIR-003–005 remain known limitations.

Historical packages, backups, screenshots, validation evidence and helper scripts are retained in a private local archive outside the repository. Its housekeeping manifest preserves original paths and hashes for local traceability; it is not required to run this project. Archived scripts are historical evidence, not supported launchers. The public repository excludes databases, delivery ZIPs, archives, virtual environments, caches and private configuration.

**Still pending:** deterministic scenarios tied to named accounts/VINs/initial states, Chinese and English demonstration scripts, and a Technical Walkthrough. None is marked complete. CRM/lead-based attribution remains a future extension, not an implemented module.
