# Vehicle Inventory & Reservation Management System

An independent, AI-assisted portfolio project inspired by my experience in automotive retail and regional business analysis.

**[Live Interactive Demo](https://vehicle-inventory-management-iwgd.onrender.com/)**

No registration required. Explore the system using an isolated, temporary demo workspace.

**120 demo vehicles · 5 cities · 14 database tables · 319 automated tests passed**

## Business Context

Automotive retail involves coordinating limited vehicle inventory across stores while accommodating specific customer preferences. This project addresses resource competition, manual allocation and limited regional visibility through clearly defined business rules and transaction controls.

The application is a functional prototype using simulated business data.

## My Role & Contributions

- **Business analysis:** defined business requirements, organizational boundaries and exception scenarios.
- **Functional design:** designed inventory sharing, reservation policies, automated allocation and order workflows.
- **Data & analytics design:** modeled relational entities, historical snapshots and operational KPIs.
- **AI-assisted delivery:** guided implementation across seven development increments, managed requirement changes and conducted functional acceptance testing.

AI coding tools supported implementation, automated testing and technical reviews.

## Solution Overview

```mermaid
flowchart LR
    A[Inventory Search] --> B[Reservation]
    B --> C[Customer Ordering]
    B -->|Release or expiry| D[FIFO Allocation]
    D -->|Eligible waiting user| B
    C --> E[Regional Analytics]
```

## Key Features

### Regional Inventory Sharing

VIN-level inventory search with configuration, pricing and availability filters. Organizational access rules distinguish local inventory from regional shared resources.

![Inventory search](docs/images/inventory-search.png)

### Reservation & Automated Allocation

30-minute reservations, individual resource limits and a 24-hour cooldown for the same user and VIN prevent excessive inventory occupation. Automatic allocation follows FIFO with eligibility revalidation, skipping ineligible applicants and recording the reason.

![Regional monitor](docs/images/regional-monitor.png)

[View reservation interface](docs/images/vehicle-reservation.png)

### Customer Ordering

Customers submit orders using single-use codes, revalidated at final submission. Order creation, reservation conversion and waitlist closure are processed within an atomic transaction. Price and organizational snapshots preserve historical accuracy.

![Customer order confirmation](docs/images/customer-order.png)

### Regional Business Analytics

Regional KPIs cover reservation rate, reservation conversion, queue promotion and cross-city orders. Multidimensional inventory analysis, historical records and CSV exports support operational decisions.

![Regional overview](docs/images/regional-overview.png)

[View multidimensional inventory analysis](docs/images/inventory-explorer.png)

## System Architecture

**Technology stack:** Python · Flask · SQLAlchemy · SQLite · Jinja2 · Bootstrap · JavaScript · pytest

```mermaid
flowchart LR
    A[Browser] --> B[Flask Routes]
    B --> C[Business Services]
    C --> D[SQLAlchemy]
    D --> E[(SQLite)]
```

The modular architecture separates inventory, reservation, ordering, access control and analytics. Database constraints and transaction controls protect business integrity.

## Quality Assurance

- 263 automated tests passed in the [final review](docs/final-integration-review.md).
- Incremental functional acceptance and documented technical reviews.
- Deterministic demo datasets and a shared Demo Clock for reproducible business scenarios.

## Future Enhancements

- **CRM integration:** separate customer lead ownership from reservation ownership and sales attribution.
- Independent customer order protection window.
- Configurable business rules.
- Enterprise authentication, database scalability and system integration.

## Getting Started

Python 3.13 is the validated version. Clone the repository and run the following commands in PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m flask --app inventory_app init-db --dataset general
.venv\Scripts\python.exe -m flask --app inventory_app run --host 127.0.0.1 --port 5000
```

Open http://127.0.0.1:5000 and select a simulated account.

The demo database is generated from code. Restarting the application preserves existing records. To replace current records with the initial dataset, open **Demo Clock → Review scenario reset** and explicitly confirm the reset.

[Detailed setup and demo guide](docs/local-run-guide.md)

## Documentation

- [Business Requirements](docs/business-requirements.md)
- [Functional Specification](docs/functional-specification.md)
- [Data Model](docs/data-model.md)
- [Change Log](docs/change-log.md)
- [Core Transaction Review](docs/core-transaction-review.md)
- [Final Integration Review](docs/final-integration-review.md)

## Online portfolio demo

The public **Interactive Sandbox** gives each browser session its own temporary General Dataset, Demo Clock and business records. No password or registration is required: start a demo, switch simulated roles, reset your own scenario, or end it. Sessions expire after 15 idle minutes or one hour; cloud sleep/restart may erase them sooner. Five sandboxes are available at a time.

See [Render deployment](docs/render-demo.md) for the public Start Command, resource limits, validation and rollback to the retained password-protected shared demo. Both online entry points are isolated from the local startup instructions above. All data is fictional and intended only for portfolio evaluation.
