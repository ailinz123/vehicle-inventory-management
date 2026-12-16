# Data Model

## Delivery status and historical context — 2026-12-15

Current baseline: twelve business tables and two technical singletons, Demo State and Database Mode. Earlier increment sections (including Increment 04's CR-007/008 deferral) describe historical scope; later reporting/UI sections describe implementation. Housekeeping changes no schema, seeds or transaction rules. The delivery database is a consistent current snapshot, not a reset seed.

## 1. Scope and Conventions

This relational model supports the [Business Requirements](business-requirements.md) and [Functional Specification](functional-specification.md). It targets SQLite through SQLAlchemy in the confirmed modular monolith. All records are simulated. No independent Order Code entity, stored queue position, or stored vehicle availability is introduced.

Unless stated otherwise, fields are required. `PK` denotes primary key, `FK` foreign key, `UQ` uniqueness, and `?` nullable. Surrogate IDs are integer keys; VIN is the Vehicle primary key. Timestamp fields hold comparable UTC instants from the unified backend clock, with consistent precision; `stock_entry_date` is a date. Monetary amounts use integer CNY minor units to avoid binary floating-point rounding. Prices and battery capacity are nonnegative; battery capacity uses a fixed unit (Wh). Enum values below use their business labels; storage must enforce the allowed set.

Constants are centrally defined: reservation duration 30 minutes, cooldown 24 hours, maximum one Active reservation per internal user, and combined resource limit three. No parameter configuration UI is included.

## 2. Entity Relationship Diagram

Attributes shown are representative keys; section 3 specifies the remaining fields. Optional audit links are independent associations, not requirements for every event.

```mermaid
erDiagram
    ORGANIZATION o|--o{ ORGANIZATION : parents
    ORGANIZATION ||--o{ INTERNAL_USER : employs
    ORGANIZATION ||--o{ VEHICLE : physically_holds
    VEHICLE_MODEL ||--o{ VEHICLE_VARIANT : defines
    VEHICLE_VARIANT ||--o{ VEHICLE : classifies
    VEHICLE ||--o{ VEHICLE_OPTION : includes
    EQUIPMENT_OPTION ||--o{ VEHICLE_OPTION : selected_as
    VEHICLE ||--o{ RESERVATION : reservation_history
    INTERNAL_USER ||--o{ RESERVATION : reserves
    VEHICLE ||--o{ WAITLIST_ENTRY : queue_history
    INTERNAL_USER ||--o{ WAITLIST_ENTRY : queues
    WAITLIST_ENTRY o|--o| RESERVATION : source_of_promotion
    VEHICLE ||--o| SALES_ORDER : assigned_to
    RESERVATION ||--o| SALES_ORDER : converts_to
    CUSTOMER ||--o{ SALES_ORDER : places
    INTERNAL_USER ||--o{ SALES_ORDER : credited_salesperson
    ORGANIZATION ||--o{ SALES_ORDER : sales_organization
    ORGANIZATION ||--o{ SALES_ORDER : location_at_order
    INTERNAL_USER o|--o{ AUDIT_EVENT : internal_actor
    CUSTOMER o|--o{ AUDIT_EVENT : customer_actor
    VEHICLE o|--o{ AUDIT_EVENT : references_vehicle
    RESERVATION o|--o{ AUDIT_EVENT : references_reservation
    WAITLIST_ENTRY o|--o{ AUDIT_EVENT : references_entry
    SALES_ORDER o|--o{ AUDIT_EVENT : references_order

    ORGANIZATION {
        int id PK
        int parent_id FK
        string code UK
        string type
        string name
    }
    INTERNAL_USER {
        int id PK
        string account_key UK
        int organization_id FK
        string role
    }
    CUSTOMER {
        int id PK
        string account_key UK
        string display_name
    }
    VEHICLE_MODEL {
        int id PK
        string model_code
        int model_year
    }
    VEHICLE_VARIANT {
        int id PK
        int model_id FK
        string variant_code
        int base_price_minor
    }
    VEHICLE {
        string vin PK
        int variant_id FK
        int physical_location_id FK
        string sharing_scope
        boolean base_sale_eligible
        int final_sale_price_minor
    }
    EQUIPMENT_OPTION {
        int id PK
        string option_code UK
        int standard_price_minor
    }
    VEHICLE_OPTION {
        string vehicle_vin PK,FK
        int option_id PK,FK
        int actual_price_minor
    }
    RESERVATION {
        int id PK
        string vehicle_vin FK
        int internal_user_id FK
        int source_waitlist_entry_id FK,UK
        string order_code UK
        datetime starts_at
        datetime expires_at
        datetime ended_at
        string status
    }
    WAITLIST_ENTRY {
        int id PK
        string vehicle_vin FK
        int internal_user_id FK
        datetime queued_at
        datetime ended_at
        string status
        string end_reason
    }
    SALES_ORDER {
        int id PK
        string order_number UK
        string vehicle_vin FK,UK
        int reservation_id FK,UK
        int customer_id FK
        int salesperson_id FK
        int sales_organization_id FK
        int vehicle_location_id FK
        int price_snapshot_minor
        datetime ordered_at
        string status
    }
    AUDIT_EVENT {
        int id PK
        datetime event_at
        string actor_type
        int internal_actor_id FK
        int customer_actor_id FK
        string vehicle_vin FK
        int reservation_id FK
        int waitlist_entry_id FK
        int sales_order_id FK
        string event_type
        string outcome
    }
    DEMO_STATE {
        int id PK
        datetime current_time
        string dataset
        string generation
    }
    DATABASE_MODE {
        int id PK
        string mode
    }
```

Demo State and Database Mode are technical singletons with no business-entity relationships. They represent the persisted clock and database isolation, not additional business concepts.

## 3. Entities and Key Fields

### 3.1 Organization

`id PK`, `code UQ`, `name`, `type` (Region, City, Store, Warehouse), `parent_id FK → Organization.id ?`.

One parent has zero or more children; each non-root organization has one parent. Seed exactly one Region root, Cities beneath it, and Stores/Warehouses beneath the appropriate City. Validate a cycle-free hierarchy and that every organization belongs to that root. Vehicle locations reference physical Store/Warehouse organizations, not the salesperson's city. This hierarchy represents the simulated region and supplies city ancestry for Local/Regional access checks (BR-018); it does not implement transfer workflows or additional organization-level access policies.

### 3.2 Internal User

`id PK`, `account_key UQ`, `display_name`, `role` (Sales Consultant, Regional BA), `organization_id FK → Organization.id`.

Each user belongs to one organization; an organization has zero or more users. Preset identities support simulated sign-in. No production identity subsystem or account-maintenance workflow is specified. Both roles share reservation limits. A valid internal identity is required for reservation and queue actions; no additional eligibility category is invented.

### 3.3 Customer

`id PK`, `account_key UQ`, `display_name`.

Preset registered customer accounts have zero or more orders. Reservations have no customer FK: a vehicle is not customer-bound at locking time. Customers do not gain access to internal inventory or queue administration.

Customer order history is selected by the authenticated customer's ID. Order-number or primary-key lookup alone is not authorization: direct confirmation/detail requests must also match `customer_id`. Retained orders remain visible to their owner after the source code is consumed.

### 3.4 Vehicle Model

`id PK`, `model_code`, `model_name`, `model_year`; `UQ(model_code, model_year)`.

A record identifies one model/year combination and has zero or more variants.

### 3.5 Vehicle Variant

`id PK`, `model_id FK → Vehicle Model.id`, `variant_code`, `variant_name`, `drive_type`, `battery_capacity_wh`, `base_price_minor`; `UQ(model_id, variant_code)`.

Each variant belongs to one model/year and can classify many VINs. Base price supports configuration information and seed generation; it is not a live formula for final selling price.

### 3.6 Vehicle

`vin PK`, `variant_id FK → Vehicle Variant.id`, `exterior_color`, `interior_color`, `physical_location_id FK → Organization.id`, `purpose` (Ordinary Stock, Display, Test Drive), `stock_entry_date`, `final_sale_price_minor`, `base_sale_eligible` (boolean), `sharing_scope` (Local, Regional).

Each vehicle has one variant and one current physical location. `sharing_scope` is required and constrained to Local or Regional; seed data controls it, with no editing interface. A consultant's city is resolved from their organization ancestry, and a vehicle's city from its physical location ancestry. Consultants may access same-city Local inventory and any Regional inventory in the single region; BA may access all regional inventory. Apply this backend policy to queries and actions, not only UI filters. Do not derive sharing scope from physical location or change location when reserving. VIN is unique and immutable. Test-drive fixtures are sale-ineligible by default. Display fixtures may use the option-inclusive equivalent new vehicle price less CNY 15,000. Final prices are supplied by seed data, not recalculated or editable through internal user actions. Cross-city ordering does not update `physical_location_id`.

Do not store an availability field. After settling due events, derive availability in this order:

1. An order exists: Order Assigned.
2. Otherwise, `base_sale_eligible = false`: Blocked.
3. Otherwise, an Active reservation exists: Reserved.
4. Otherwise: Available.

Runtime mutations prevent reservation/order creation for sale-ineligible vehicles. Master-data edits are outside scope.

### 3.7 Equipment Option and Vehicle Option

Equipment Option: `id PK`, `option_code UQ`, `name`, `description ?`, `standard_price_minor`.

Vehicle Option: `vehicle_vin PK/FK → Vehicle.vin`, `option_id PK/FK → Equipment Option.id`, `actual_price_minor`.

The composite primary key prevents duplicate assignment of one option to one VIN. Vehicles and options are many-to-many; either may have no associations. `SUM(actual_price_minor)` for a VIN is its option total (zero if none). The association price can differ from the option's standard price. Inventory maximum-option-amount filters use this same calculated total with an inclusive upper bound. Selling-price range filters use inclusive bounds on `final_sale_price_minor`. Neither filter requires a redundant persisted aggregate. Do not add the calculated total to `final_sale_price_minor` at checkout: the latter is already the complete selling price.

### 3.8 Reservation

`id PK`, `vehicle_vin FK → Vehicle.vin`, `internal_user_id FK → Internal User.id`, `source_waitlist_entry_id FK → Waitlist Entry.id ? UQ`, `starts_at`, `expires_at`, `ended_at ?`, `status` (Active, Expired, Released, Converted), `order_code UQ`.

Every reservation belongs to one VIN and one internal user. A direct reservation has no source entry. A promoted reservation has exactly one source entry; an entry creates at most one reservation. The source entry must match the reservation's VIN and user and be Promoted in the committed state.

`expires_at = starts_at + 30 minutes`. Active requires null `ended_at`. Every terminal state requires an end no earlier than start. Expired requires `ended_at = expires_at`; Released and Converted require `ended_at < expires_at`. The code is generated once and remains globally unique across retained history. It is usable only while the reservation is Active and `starts_at <= now < expires_at`; no independent expiry/status or Order Code table is needed. Retaining the code does not imply that it remains usable or visible to other users.

### 3.9 Waitlist Entry

`id PK`, `vehicle_vin FK → Vehicle.vin`, `internal_user_id FK → Internal User.id`, `queued_at`, `ended_at ?`, `status` (Waiting, Promoted, Withdrawn, Skipped, Closed), `end_reason ?`.

A user and VIN each have many historical entries. Waiting requires null end/reason. All terminal statuses require `ended_at >= queued_at` and a nonempty reason. Reasons include promotion, owner withdrawal, existing Active reservation, cooldown, quota failure, and vehicle ordered, according to the event that occurred; these examples are not new eligibility policies.

Use ascending `(queued_at, id)` for FIFO and ties. IDs provide a stable unique ordering within each preset scenario. Queue position is a query result over Waiting entries, never a permanent field. No waitlist `expires_at` exists. Terminal entries are retained and excluded from resource counts and position calculations.

### 3.10 Sales Order

`id PK`, `order_number UQ`, `vehicle_vin FK → Vehicle.vin UQ`, `reservation_id FK → Reservation.id UQ`, `customer_id FK → Customer.id`, `salesperson_id FK → Internal User.id`, `sales_organization_id FK → Organization.id`, `vehicle_location_id FK → Organization.id`, `price_snapshot_minor`, `currency` (CNY), `ordered_at`, `status` (Assigned).

Each order has an immutable unique order number displayed on successful confirmation, and exactly one vehicle, source reservation, and customer. Each vehicle and reservation has at most one order. `Assigned` is the only MVP order status; payment and cancellation states are absent.

At creation, require order VIN to match the source reservation VIN and salesperson to match its owner. Copy the user's then-current organization and vehicle's then-current physical location into the order's explicit FKs; do not derive them later from mutable relationships. Snapshot `final_sale_price_minor` and CNY. These captured references and amount are immutable historical facts. The vehicle remains at its physical location.

No duplicate order-code column is needed: the source reservation has one globally unique code and can produce at most one order, so each code can be consumed at most once. Enforce one order per VIN and source reservation with database uniqueness.

The customer portal reads these captured fields for order confirmation and history. Client-submitted price, salesperson, organization, or location values are never authoritative. The existing schema already supplies all required Increment 04 order snapshots; no separate code or checkout-session entity is required.

### 3.11 Audit Event

`id PK`, `event_at`, `recorded_at`, `actor_type` (Internal User, Customer, System), `internal_actor_id FK → Internal User.id ?`, `customer_actor_id FK → Customer.id ?`, `vehicle_vin FK → Vehicle.vin ?`, `reservation_id FK → Reservation.id ?`, `waitlist_entry_id FK → Waitlist Entry.id ?`, `sales_order_id FK → Sales Order.id ?`, `event_type`, `outcome` (Success, Rejected, Failure), `reason ?`, `object_reference ?`.

`event_at` is the effective business instant; `recorded_at` is the unified clock instant at which the event is recorded. They may differ during delayed settlement. Internal User actors require only the internal actor FK; Customer actors require only the customer actor FK; System actors require neither. Automatic events identify affected users through the referenced reservation or entry.

Reference at least one existing business object, or supply a safe object reference for a rejected attempt that created no record. Never retain an attempted order code in the audit reference or reason. Linked objects must be mutually consistent. Rejected/failed events and skipped/closed outcomes require meaningful reasons. A failed conversion must not leave a success event; a separate rejection/failure event may be written after rollback.

## 4. Integrity Constraints and Transaction Responsibilities

| Invariant | Enforcement | Traceability |
| --- | --- | --- |
| One Active reservation per VIN | Partial unique index on Reservation(vehicle_vin) where status = Active. | BR-001; FR-RES-001, FR-WLT-005 |
| One Active reservation per internal user | Partial unique index on Reservation(internal_user_id) where status = Active. | BR-002; FR-RES-001, FR-WLT-005 |
| No duplicate active queue membership | Partial unique index on Waitlist Entry(vehicle_vin, internal_user_id) where status = Waiting. | BR-012; FR-WLT-001 |
| One promotion per entry | Unique nullable Reservation.source_waitlist_entry_id; controlled transaction checks matching VIN/user and Promoted state. | BR-006; FR-WLT-004 |
| Unique single-use codes and no duplicate sale | Unique Reservation.order_code, Sales Order.order_number, Sales Order.vehicle_vin, and Sales Order.reservation_id; transaction enforces validity and conversion. | BR-008–BR-010, BR-013; FR-ORD-002–FR-ORD-004 |
| At most three resources | Serialize writes before counting Active reservations plus Waiting entries; validate projected post-operation count. Promotion removes one Waiting and adds one Active in the same transaction. | BR-002, BR-013; FR-WLT-003, FR-WLT-005 |
| Cooldown | Within the transaction, find the latest ended reservation for the user/VIN and reject while now is earlier than ended_at + 24 hours. Settle due events first. | BR-003, BR-004; FR-RES-001–FR-RES-003 |
| Queue admission only for another user's Reserved VIN | Transactionally check derived Reserved status, an unexpired Active reservation owned by another user, sharing scope, Active + Waiting after insertion no greater than three, cooldown, and duplicate membership. An Active reservation for another VIN does not prohibit admission. Promotion independently rechecks the one-Active limit and closes an ineligible entry as Skipped with its reason. Reject all other availability states on admission. | BR-002, BR-012, BR-018; FR-WLT-001 |
| State/time consistency | CHECK constraints for enums, nullability, nonnegative values, and within-row temporal relationships; controlled transitions enforce allowed edges and duration constants. | BR-003, BR-012, BR-016; section 4 of Functional Specification |
| Atomic order conversion | Revalidate source, owner, VIN, code, time, eligibility, and no existing sale; insert order, convert reservation, close Waiting entries, and audit in one transaction. | BR-009, BR-010, BR-013; FR-ORD-003 |
| Historical references | Enable SQLite FK enforcement on every connection; restrict normal deletion of referenced master and transaction records. | BR-016; FR-AUD-002 |

Aggregate quotas, cooldown, cross-table consistency, and allowed state transitions cannot be guaranteed by basic column uniqueness alone. Use controlled service transactions for every write path, including clock processing. SQLite write serialization must be acquired before checking and mutating business state; do not depend on row-level locking. On lock contention, retry the whole operation with fresh checks or return a retryable conflict. Constraint failures roll back all changes for that operation.

For expiry/release, ending the reservation and processing its queue are protected against competing acquisition. At a simultaneous expiry instant, end the full due batch first, then allocate affected VINs in ascending VIN order; candidate order is `(queued_at, id)`. Ending and allocation must not expose an intermediate free VIN to competing requests. Continuous clock advancement repeats this process for all intervening times and newly created expiries.

Recommended supporting indexes: Reservation(status, expires_at); Reservation(internal_user_id, vehicle_vin, ended_at); Waitlist Entry(vehicle_vin, status, queued_at, id); Waitlist Entry(internal_user_id, status); Sales Order(sales_organization_id, ordered_at); Audit Event(event_at, id). These support queries without adding business rules.

## 5. History, Clock, and Seed Data

Normal operations never overwrite terminal outcomes or delete transaction history. No terminal reservation/queue state is reopened. The explicit demo reset replaces the scenario and clock together under exclusive control, including the audit baseline; it is not a production history-deletion workflow. Referential integrity must remain valid across the reset.

The clock is a shared backend service, not an additional domain entity. Persist Demo State as technical state so every process handling the same SQLite database observes the same effective clock. Never permit independent backward movement of business time. Backend configuration enables isolated local Demo Mode, where all signed-in simulated roles may operate advancement/reset independently of business-role permissions. Account/role switches and application restarts preserve the shared time and all business data. Ordinary mode uses UTC real time and disables both controls on the backend.

Technical Demo State: `id PK` (CHECK `id = 1`), `current_time` (UTC datetime), `dataset` (CHECK controlled/general), `generation` (32-character UUID hex reset token). Exactly one initialized row identifies the selected preset and current scenario generation. The clock reads this persisted time in Demo Mode; account sessions do not own a clock. No FK joins technical state to business entities. A reset changes generation, enabling stale reset forms and account sessions to be detected before they affect a replacement scenario.

Technical Database Mode (CTR-001, option B): `id PK` (CHECK `id = 1`), `mode` (required; CHECK Demo/Ordinary). Initialization stores exactly one row under SQLite writer serialization; supported operations never change or delete it. Default paths are `instance/inventory.sqlite` for Demo and `instance/inventory-ordinary.sqlite` for Ordinary. Runtime clock/control checks and initialization validate the stored identity even for explicitly supplied paths. An existing unmarked database is treated as legacy Demo and cannot be adopted by Ordinary. Explicit Demo initialization adds the table/row transactionally without changing any existing business or Demo State record; schema/marker failures roll back. Startup performs no migration. A missing or mismatched marker blocks access rather than choosing a clock silently.

Clock advancement acquires SQLite write serialization before reading current time, processing events, and updating `current_time`; all changes commit together or roll back. At a multi-event jump the algorithm visits every effective expiry, including reservations created earlier in that jump. It never commits a partially settled target time. UI controls accept forward preset increments or exact UTC targets, including microseconds; stored timestamp precision supports the same boundary checks.

The Demo Clock HTTP scenario reset verifies backend Demo Mode, database mode identity, a signed-in simulated account, CSRF, the selected dataset, current generation, and explicit `RESET` confirmation. Under the writer lock, create a verified backup of the committed pre-reset database through a separate read connection before deleting records only when the web user selects backup (CR-008, default off). If requested backup fails, abort reset. Delete records in FK-safe dependency order and reseed the selected scenario and initial clock within one transaction; do not drop tables. Preserve Database Mode, and update the existing Demo State only as part of the same transaction. Failure rolls back to the prior data, time, generation, and mode. CTR-002 makes the offline CLI reuse this replacement operation under its own writer transaction, with explicit `--reset` and mandatory verified backup; run it with the server stopped. CTR-003 explicitly closes both raw backup connections even if opening the target, copying, or validation fails. Normal startup neither performs schema migration nor initializes or resets data.

CR-008 is implemented in Increment 06: the web form defaults to General (120 vehicles), Controlled is under Advanced options and backup is optional/unchecked. The same transactional replacement and mode protection remain; CLI reset still requires a verified backup.

Seed fixtures include the single region's cities/stores/warehouses, both internal roles, registered customers, varied models/options, ordinary/display/test-drive VINs, and controlled reservation/queue histories. Fixtures must obey constraints, use stable queue ordering, and support the acceptance cases in the Functional Specification, including equal expiry instants and repeated promotion during a long time jump.

## 6. Increment 01 Historical Scope and Deferred Features

Increment 01 establishes this core schema and database integrity constraints with read-only inventory workflows and preset account entry points. Explicit initialization creates repeatable fixtures for all four availability states, including necessary reservation/order examples. Initialization is separate from application startup; restarting preserves data.

Use one fixed backend demonstration/test time for this increment. Availability derives Reserved only from `status = Active` with `starts_at <= now < expires_at`. This read predicate prevents overdue records from appearing valid; it does not implement expiry status transitions, cooldown settlement, or allocation. Seed Active examples must be valid at that shared baseline. Order precedence and base sale-ineligibility precedence remain as specified in section 3.6. Full expiry processing, queue/reservation/order mutations, and demo time/reset interfaces are outside Increment 01; cross-record transaction responsibilities describe the target MVP and must not be claimed as implemented action workflows.

Independent code protection, waitlist expiry, customer-bound reservations, cancellation, and transfers are not modeled as active MVP workflows. A future Customer Order Protection Window will require revisiting lifecycle, quotas, cooldown, and possibly code persistence; no independent code table is introduced prematurely.

## 7. Increment 02 Persistence and Access (Accepted Historical Baseline)

The accepted Increment 01 baseline preserves data across restart, denies customers access to internal inventory, and excludes manual data editing. Increment 02 adds the required Vehicle.sharing_scope field and read/write enforcement of BR-018. The field has a CHECK for Local/Regional; both fixture data and any existing-data update must set explicit, reproducible values without clearing reservation/order history on ordinary startup. Existing VINs receive Regional during the explicit `init-db` schema upgrade, preserving their previous region-wide visibility without reseeding or clearing transactions. Ordinary application startup neither migrates nor seeds. In a newly initialized Controlled scenario, VIN DEMO0000000000001 is Shanghai Local and VIN DEMO0000000000005 is Hangzhou Local; the other controlled VINs are Regional. No independent scope or permission entity is required.

Direct reservations write Reservation with a null source entry, an unrepeatable unique code, start from the shared backend clock, and expiry exactly 30 minutes later. Owner release writes Released and actual end before expiry. Request-time expiry writes Expired and scheduled expiry as end, even if processed later. Retain records for cooldown queries; find the latest same-user/VIN ended reservation and compare against end plus 24 hours. This processing uses controlled serialized transactions, alongside one-Active partial indexes and Active+Waiting aggregate quota checks.

Clock controls and background scheduling are not introduced. Demo time stays fixed; tests supply controlled instants. Expiry/release audit events distinguish effective event time from recording time. Core transaction history and codes survive account switching and normal restart; usable codes remain owner-only. Queue actions, promotion, customer orders, and their full transaction orchestration remain future increment work, with their target schema and constraints retained.

Increment 02 applies a transactionally checked temporary guard: any Waitlist Entry with `status = Waiting` for the requested VIN prevents new direct reservation. Return an explicit waitlist-processing-not-enabled outcome. Release/expiry still persist normally; existing Waiting records and their quota occupancy remain unchanged. Do not add a new stored or derived availability value, change queue states, or create promotion records. This is an action check separate from availability; the target FIFO transaction requirements above remain unchanged. Increment 02 functional acceptance passed; the guard is superseded by Increment 03 allocation and assessed with that workflow.

## 8. Increment 03 Persistence and Compatibility (Accepted Historical Baseline)

Use the existing Reservation, Waitlist Entry, and Audit Event entities for joining, withdrawal, promotion, skipping, and release/expiry processing. Promotion sets the source entry Promoted and inserts one linked Active reservation in one transaction; flush terminal statuses before inserting the new reservation so partial unique constraints remain valid. Count only Active reservations and Waiting entries. The converted queue slot is removed from the projected count before adding the new reservation, preserving the three-resource limit. Allocate by `(queued_at, id)` and calculate positions from current Waiting records.

Replace the temporary rejection guard with complete FIFO settlement under the same write lock as direct acquisition. Reconcile any retained Waiting queue whose VIN has no Active reservation at the current settlement instant, then recheck direct-reservation availability. This upgrades retained Increment 02 records without deleting them or manufacturing a past allocation. Normal expiry-driven allocation still uses scheduled expiry time. Scope, quota, active-reservation limit, and cooldown are rechecked at allocation; terminal skip outcomes retain their reasons.

Explicit `init-db` adds missing technical Demo State and its initial row without changing existing business records. Infer the existing preset from its seeded VIN prefix rather than replacing it with the command's default scenario. For a database previously using the fixed Demo Clock, initialize `current_time` to that same baseline; later upgrades preserve its persisted value and generation. Retain both the General Demo Dataset and original Controlled Test Dataset. Explicit reset remains the only operation allowed to replace a populated scenario; initialization and application restart must preserve normal history.

Customer order submission and its transaction orchestration remain deferred. Existing seeded orders and target constraints stay intact. No queue-expiry field, independent order-code table, stored queue position, or additional vehicle availability state is introduced.

The user confirmed that Increment 03 manual functional acceptance groups A through F all passed. This sign-off includes the replacement of the temporary queue guard by complete automatic allocation; no additional group-level execution details are inferred.

## 9. Increment 04 Order Persistence and Compatibility

Implement customer ordering with the existing Sales Order, Reservation, Waitlist Entry, Customer, and Audit Event entities. Acquire SQLite write serialization before reading the shared clock, settling due events, and checking customer identity, scenario generation, code, source reservation, sale eligibility, and absence of an order. Only an Active source with `starts_at <= now < expires_at` may convert. Preview does not persist a customer binding or alter code lifetime.

Create the Assigned order and its unique number from validated backend records, capture the price and relationship snapshots in section 3.10, set the source reservation Converted with `ended_at = ordered_at`, and close all remaining Waiting entries for the VIN with the same effective end time and `VEHICLE_ORDERED`. Persist successful order/conversion/closure audit events in that same transaction with the Customer actor and consistent object references. Do not invoke queue promotion on successful sale. Preserve previously terminal reservations and queue entries unchanged.

Uniqueness and revalidation prevent repeated code use and duplicate VIN assignment. Concurrent order, release, expiry, and scenario reset operations must serialize; a stale page cannot override committed state or the current clock/generation. Failed conversion rolls back the order and all associated business changes and success events. A rejected request may retain completed due-event settlement, but cannot restore an expired source or leave a partial sale.

Preserve existing orders, reservations, queues, shared clock state, and both General and Controlled fixtures. No schema change or database reset is required for this increment. CR-007 visibility and CR-008 reset changes remain deferred; they do not authorize new queries, master-data changes, or history deletion in this delivery. The final project's deterministic account/VIN/initial-state demonstration script is a recorded later deliverable, not an Increment 04 data migration or script.

Increment 04 user manual acceptance records A, B, C, E, and F as passed. D verifies rejection of an expired code; submission from an already-open preview after expiry remains pending user manual verification. The [Core Transaction Review](core-transaction-review.md) separately records schema, transaction, and boundary checks. CR-009 is a presentation/copy candidate only and preserves the existing order-number format and UTC display; it introduces no data-model change.


## 10. Increment 05 - Reporting Projections

No table, relationship or stored metric is added. Regional analytics use Vehicle and its derived availability, actual Vehicle Option association prices, Reservation outcomes, Waitlist Entry outcomes/timestamps, and Sales Order price/organization/location snapshots. Audit Event is a history source, never a surrogate metric counter. See Functional Specification section 14 for exact denominators, scope and filters.

Organization ancestry resolves physical and sales cities. Orders use captured organization/location foreign keys; current reservation/queue affiliations and audit internal-actor affiliations use Internal User.organization_id. Region-level sales organizations have no inferred city. Master data remains read-only. No historical organization-name or tree-version model is introduced.

Reporting runs after chronological settlement inside the existing request transaction at one backend instant. Queue positions are derived before filters; no position or aggregate is persisted. HTML and CSV consume explicit field projections excluding Reservation.order_code and account keys; free-text projected values redact known reservation codes. Regional projections require a BA guard. VIN-level occupancy details preserve the existing visibility predicate and never grant codes or owner actions.

History pages paginate at 50; exports include every filtered row. Query results are materialized in memory for the local demo scale; this is not an external BI/data warehouse integration. Existing business records, both presets and the persistent mode/clock safeguards remain unchanged.


## 11. Increment 06 - Presentation and Projection Changes

No schema migration, seed change or current-data reset is required. Facets derive permission-scoped counts from existing Vehicle/Variant/Option relationships; no facet values/counts are stored. Existing read-only organization ancestry groups sales accounts by city.

CR-010/011 revise projections only: Reservation Rate denominator is Available + Reserved, the Explorer's default scope is those states, and order-city classification uses the captured Sales Order.sales_organization_id and vehicle_location_id. Region-type sales organizations classify Regional-level first; other records classify Same-city/Cross-city when both cities exist, otherwise Unclassified. All four counts sum to orders. Stock-age boundaries are specified in Functional Specification section 14.

CR-012 projects only approved order-summary fields after both VIN visibility and BA-or-salesperson checks. Customer configuration displays use read-only master relationships; captured price/organization/location/order time remain the existing authoritative snapshots. No code, customer identity or full order projection is added to other consultants' VIN view.

Web reset may skip backup but still executes complete replacement under writer serialization; failures restore all previous rows/time/generation. CLI backup behavior is unchanged. CRM/Lead entities and independent order ownership are not introduced: lead owner, reservation holder and order owner are future attribution distinctions, while current Sales Order salesperson remains the source reservation holder.

## Increment 07 - Read-only Projections

No schema, constraint, seed or transaction changes. My Sales Orders uses Sales Order.salesperson_id as the authenticated ownership predicate; Organization is resolved from captured sales_organization_id, price from price_snapshot_minor, time from ordered_at. Vehicle/Variant/Model supply read-only current configuration, not a new snapshot claim. Do not project order codes or customer identity. Personal history ownership does not broaden VIN inventory permissions.

Explorer purpose counts group the same filtered Vehicle rows used by all other structure dimensions, with zero-valued categories retained. KPI sources, time boundaries and denominators remain unchanged.
