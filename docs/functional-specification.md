# Functional Specification

## Delivery status and historical context — 2026-12-15

Current baseline: Increment 07. Earlier increment exclusions are historical. Final palette: #F28C28, hover #E67E22, pressed #D97318, with dark text, approved #FFF5E9 page background, #FFEBD6 section tint, #F6C48D borders and unchanged semantic colors. Stable FR/AC IDs and core rules are unchanged. The original review was read-only; FIR-001/002 corrections and palette adjustments were separately authorized afterward. Deterministic scenarios, bilingual demonstration scripts and Technical Walkthrough remain pending.

## 1. Scope and Conventions

This document implements the confirmed [Business Requirements](business-requirements.md); persistence is specified in the [Data Model](data-model.md). FR identifiers and BR references are stable. Core requirements are MVP requirements; explicitly marked secondary features retain lower priority.

The application is a lightweight modular monolith using Python, Flask, Jinja, Bootstrap, JavaScript, SQLite, SQLAlchemy, and Pytest. All data and accounts are simulated. No real SAP integration, former employer data, payment, cancellation, transportation, or in-transit workflow is included.

Use one backend clock and comparable UTC instants. A reservation is usable on the half-open interval `starts_at <= now < expires_at`; at `now == expires_at` it is expired. Cooldown blocks eligibility while `now < ended_at + 24 hours`. Resolve due events before evaluating a time-sensitive operation; delayed processing must not extend a reservation. UI countdowns are informative, never authoritative.

## 2. Inventory Management

| ID | Requirement | Business rules |
| --- | --- | --- |
| FR-INV-001 | Internal users can search by VIN, open vehicle details, and combine filters for model, model year, variant, drive type, battery capacity, colors, options, location, purpose, availability, final selling-price minimum/maximum, and maximum total option amount. Price bounds are inclusive and optional; maximum option amount compares the sum of actual association prices, treating no options as zero. Reject negative or malformed price bounds and a minimum above its maximum. Applied filters use intersection semantics; an options selection requires all selected options. Empty results are shown explicitly. | BR-001, BR-014, BR-015 |
| FR-INV-002 | Details show VIN, model/year, variant, drive type, battery capacity, exterior/interior colors, options and actual option prices, calculated option total, physical location, purpose, stock-entry date, final selling price, and derived availability. | BR-015 |
| FR-INV-003 | Include ordinary stock, display vehicles, and test-drive vehicles; seed test-drive vehicles as sale-ineligible by default. Vehicle and option master data are supplied by a simulated upstream source. No manual vehicle creation/editing, price editing, or availability override is exposed. | BR-015 |
| FR-INV-004 | Show the predetermined vehicle selling price. Calculate option totals from Vehicle Option records, without adding options to the final price again. Display-vehicle seed data may use an equivalent new vehicle's option-inclusive price minus CNY 15,000; runtime pricing does not enforce this discount. Cross-city ordering retains physical location. | BR-015 |
| FR-INV-006 | Apply seed-controlled Local/Regional sharing before list filters, detail lookup, or reservation/queue authorization. Sales Consultants see Local VINs in their own city plus Regional VINs across the region; Regional BA sees all regional VINs. Location and scope remain distinct. Scope is read-only and cannot be changed by request parameters. | BR-014, BR-015, BR-018 |
| FR-INV-005 | Regional BA can view regional inventory monitoring, basic analytics, and CSV exports. These outputs use the same region, availability definitions, and permissions as core queries. Increment 05 requirements and metric definitions below govern the delivered reports. | BR-014, BR-015 |

## 3. Reservation and Waitlist Management

| ID | Requirement | Business rules |
| --- | --- | --- |
| FR-RES-001 | On direct reservation, authenticate an internal user, settle due events, and atomically validate Available vehicle status, no existing Active reservation for that user, projected resource count at most three, and no user/VIN cooldown. Create an Active reservation with a unique order code and expiry 30 minutes after start. | BR-001–BR-005, BR-008, BR-013 |
| FR-RES-002 | Only the owner can retrieve the usable code or release an Active reservation. Before expiry, release sets status Released and actual end to the effective release instant, invalidates the code, and triggers allocation. At or after expiry, process Expired instead; a late release request cannot move the end time. | BR-003, BR-004, BR-006, BR-008, BR-014 |
| FR-RES-003 | Natural expiry sets status Expired and end to scheduled expiry, invalidates the code, and triggers allocation. Preserve the record and use that end for cooldown, irrespective of processing delay. | BR-003, BR-004, BR-006, BR-016 |
| FR-RES-004 | Conflicting requests return a clear reason, such as vehicle no longer available, existing Active reservation, resource quota, or cooldown (including eligibility time). A lost direct-reservation race creates neither a reservation nor an unsolicited waitlist entry. | BR-002, BR-004, BR-013 |
| FR-RES-005 | The personal reservation page shows the owner's current valid reservation, remaining time, order code, and release action. The countdown uses the shared backend time and cannot extend validity. | BR-003, BR-008, BR-014 |
| FR-WLT-001 | Queue admission checks internal identity, inventory sharing scope, combined quota, cooldown, no duplicate Waiting entry for that VIN, and no ownership of its Active reservation. A requester holding an Active reservation for another VIN may join, provided Active + Waiting after admission does not exceed three; the one-Active limit is rechecked at promotion, not used to prohibit admission. Persist queued time and a stable sequence. Only a VIN Reserved by another user under an unexpired Active reservation admits a queue entry; reject Available, Blocked, Order Assigned, and self-reserved VINs. | BR-002, BR-004, BR-012, BR-014, BR-018 |
| FR-WLT-002 | Only the entry owner can withdraw a Waiting entry. Set Withdrawn, end time, and reason; release its quota slot. No independent waitlist timer exists. Show position calculated from current Waiting entries ordered by queued time and stable sequence. | BR-012, BR-016 |
| FR-WLT-003 | After expiry or release, process Waiting entries by `(queued_at, id)` ascending. Revalidate internal-user eligibility, inventory sharing scope, vehicle eligibility, absence of another Active reservation, cooldown, and projected quota. A candidate's projected count is `active + waiting - 1 + 1`, not `active + waiting + 1`. | BR-001, BR-002, BR-004, BR-006, BR-007, BR-013, BR-018 |
| FR-WLT-004 | An ineligible candidate becomes Skipped with end time and a specific reason, freeing its slot; continue to the next candidate. Promotion atomically sets Promoted and creates a new Active reservation linked to that entry, with a new code and full 30-minute validity from allocation time. If none qualifies, the sale-eligible, unordered vehicle becomes Available. | BR-006–BR-008, BR-016 |
| FR-WLT-005 | Allocation completes within controlled transactions before another request can take the released vehicle. Serialize quota-affecting actions across vehicles as well as competing actions on one VIN; database constraints and transactional revalidation prevent multiple locks and quota overflow. | BR-001, BR-002, BR-013 |
| FR-WLT-006 | The personal queue page shows current calculated positions and retained historical outcomes, including the reason for every skipped entry. Only the owner's records and permitted actions appear. | BR-012, BR-014, BR-016 |

Queue closure is represented by a terminal state: Skipped means failed allocation eligibility; Closed means closed because the vehicle was ordered. Neither state remains in the active queue. Finished records cannot be reopened; later eligible participation creates a new record.

## 4. Business States and Transitions

### 4.1 Vehicle Availability (derived, not separately stored)

Evaluate after due-event settlement in a consistent snapshot: an order yields **Order Assigned**; otherwise base sale-ineligibility yields **Blocked**; otherwise an Active reservation yields **Reserved**; otherwise **Available**. Sale-ineligible vehicles cannot acquire new reservations or orders.

| Transition | Trigger |
| --- | --- |
| Available → Reserved | Successful direct reservation. |
| Reserved → Reserved | Expiry/release followed by allocation to an eligible waiter; the old and new reservations are distinct. |
| Reserved → Available | Expiry/release with no eligible waiter. |
| Reserved → Order Assigned | Successful atomic customer order. |

Blocked and Order Assigned have no ordinary MVP business transition back to sale. Seed/reset establishes base eligibility; there is no runtime blocking, unblocking, transfer, or cancellation workflow. Intermediate availability during allocation is not exposed as a reservation opportunity.

### 4.2 Reservation

| Transition | End time | Meaning |
| --- | --- | --- |
| Creation → Active | Null | Direct reservation or queue promotion. |
| Active → Expired | Scheduled `expires_at` | Clock reaches expiry without prior release or conversion. |
| Active → Released | Actual release instant, before expiry | Owner voluntarily releases. |
| Active → Converted | Order submission instant, before expiry | Order and associated changes commit together. |

Expired, Released, and Converted are terminal; all invalidate the code and retain history. No separate code status or independent expiry is required.

### 4.3 Waitlist Entry

| Transition | Trigger |
| --- | --- |
| Creation → Waiting | Successful admission. |
| Waiting → Promoted | Atomic allocation creates a linked reservation. |
| Waiting → Withdrawn | Owner exits the queue. |
| Waiting → Skipped | Allocation eligibility fails; record reason. |
| Waiting → Closed | Successful order for the vehicle; reason `VEHICLE_ORDERED`. |

Every terminal entry has an end time and reason. No terminal state transitions to another state. On sale, historical Promoted, Withdrawn, and Skipped records retain their original outcomes; only remaining Waiting records become Closed.

## 5. Customer Order Portal

| ID | Requirement | Business rules |
| --- | --- | --- |
| FR-ORD-001 | Provide a separate portal using preset registered customer accounts. A valid code reveals the associated vehicle configuration and final selling price. Reservation creation does not select or bind a customer. Initial code validation does not extend or consume it. | BR-008, BR-009, BR-015 |
| FR-ORD-002 | At final submission, revalidate customer identity, code, Active reservation, `now < expires_at`, sale eligibility, and absence of an order within the protected transaction. A previously opened page confers no ordering right after expiry. | BR-001, BR-008–BR-010, BR-013 |
| FR-ORD-003 | Atomically create one order, snapshot final selling price/currency, record the reservation owner as salesperson, that user's organization at order time, and the vehicle's physical location at order time. Set reservation Converted with end time, invalidate its code through this state, close all Waiting entries for the VIN, and audit the outcome. | BR-008–BR-010, BR-016 |
| FR-ORD-004 | Reject unknown, expired, released, or already-used codes and repeated submissions with a clear outcome. A failure rolls back the entire order conversion; do not leave an order without its state changes or consume a code without an order. Concurrent submission, release, and expiry serialize and revalidate so only a valid winning operation commits. | BR-008–BR-011, BR-013 |
| FR-ORD-005 | Show an order confirmation with its unique, persistent order number after successful submission. Do not provide payment or order-cancellation actions. | BR-009–BR-011 |
| FR-ORD-006 | Provide the signed-in customer with their own order history and order confirmations, including order number, VIN, order time, status, and captured selling price/currency. Enforce customer ownership on list and direct detail requests; another customer or an internal role cannot use customer-only order views. History remains available after the source code becomes invalid. | BR-009, BR-010, BR-014, BR-016 |

Implemented usability note (CR-009, Increment 06): refine vehicle-information presentation and customer-facing wording while preserving the existing order-number format and UTC time display. Customer confirmations and history now include model/year, variant and exterior/interior colors. Transaction policy is unchanged.

## 6. Roles, Permissions, and Audit

| ID | Requirement | Business rules |
| --- | --- | --- |
| FR-SEC-001 | Offer Sales Consultant, Regional BA, and Customer entry points through preset simulated accounts. Enforce role, ownership, and record access on every backend action and query, including direct requests that bypass the UI. Both internal roles follow identical reservation limits; inventory data access follows BR-018 and is revalidated on every relevant backend request. | BR-014 |
| FR-SEC-002 | Consultants see their own business records; BA can query regional records and secondary regional outputs. Regional visibility must not expose another user's usable order code or enable release/withdrawal on their behalf. Customers cannot invoke internal actions or browse regional business records. | BR-014 |
| FR-SEC-003 | In the demo interface retain Switch account and remove the redundant Sign out action. Identity switching changes neither the clock nor business data; it immediately applies the newly selected account's role and inventory scope. | BR-014, BR-017, BR-018 |
| FR-AUD-001 | Record reservation creation, expiry, release, queue admission/withdrawal, promotion, skipped/closed entries, and order outcomes. Each event contains effective event time, actor (internal user, customer, or system), related objects, type, outcome, and necessary reason. Automatic allocation uses a system actor and identifies the affected user through its records. Do not copy usable order codes into audit details. | BR-016 |
| FR-AUD-002 | Persist successful state-change audit events with their transaction. Retain failed-attempt outcomes separately after rollback where applicable, without claiming a successful change. Keep finished business records outside explicit demo resets. | BR-016 |

Implemented UI note (CR-006, Increment 06): retain all simulated accounts, group sales accounts by city, show two sales accounts per city by default, and reveal the rest through expansion. All accounts remain selectable; grouping is presentation only and switching preserves time/data.

Visibility note (CR-007, delivered in Increment 05): internal users with vehicle access may view its current reservation holder, organization, remaining time, waiting count and own queue position; Regional BA may additionally view complete queue membership and order, reservation/queue history, and processing reasons. Do not disclose another user's code or grant forced release or queue adjustment. These views were deferred in Increment 04 and are implemented under the Increment 05 requirements below.

## 7. Demo Clock

| ID | Requirement | Business rules |
| --- | --- | --- |
| FR-CLK-001 | All backend expiry, start/end timestamps, cooldown checks, queue ordering, and order eligibility use one time source. Ordinary mode uses real time and rejects demo-control requests on the backend. | BR-003, BR-004, BR-017 |
| FR-CLK-002 | Demo mode supports forward advancement by +1, +5, +15, or +30 minutes, +1 or +24 hours, or to an exact UTC target with microsecond precision for boundary tests. Repeatedly find the earliest expiry at or before the target, move the clock to it, end all reservations due at that instant, then process affected VINs in ascending VIN order. Within each VIN use FIFO `(queued_at, id)`. Newly promoted reservations can expire again before the target and must also be processed. Finally move to the target. | BR-006, BR-017 |
| FR-CLK-003 | At a shared expiry instant, finish the entire expiry batch before any allocation, so eligibility does not depend on stale Active records. Serialize clock advancement with business writes; do not expose partially processed simulated time. Ordinary-mode delayed processing uses the same chronological settlement semantics. | BR-001–BR-004, BR-006, BR-013, BR-017 |
| FR-CLK-004 | Reset requires explicit confirmation of the selected preset and replaces that scenario and its clock together as one consistent operation, including accounts, inventory, transactions, and audit baseline. A stale or unconfirmed reset request cannot replace data. Reject standalone backward time changes. General and Controlled presets support ordinary demonstrations and controlled boundary/concurrency tests. Backend configuration enables isolated local Demo Mode; in that mode every signed-in simulated role may advance time and reset scenarios independently of business-role permissions. | BR-016, BR-017 |
| FR-CLK-005 | Demo Clock is a global demonstration/test tool shared by all business modules and application processes using the same database. Switching simulated accounts or roles and restarting the application do not change effective system time or data. Ordinary mode denies both advancement and scenario-reset interfaces regardless of role, including direct backend requests. | BR-017 |

CTR-001 implementation constraint (confirmed option B): default Demo data remains in `instance/inventory.sqlite`; Ordinary defaults to a separate `instance/inventory-ordinary.sqlite`. Persist a singleton Demo/Ordinary mode identity and validate it before time-dependent business work, Demo controls, and initialization/reset. Explicit URL overrides cannot bypass this check. An unmarked legacy database is recognized as Demo; its compatibility upgrade without `--reset` is non-destructive. Ordinary cannot adopt it. Repeated non-reset initialization preserves mode, business records, time, and generation. Supported operations cannot convert database mode, and no switching page is provided. A mismatch/uninitialized marker fails closed with clear feedback.

CTR-002/003 reset constraint: CLI `init-db --reset` retains explicit intent and a verified backup, acquires writer serialization before validation/backup, and reuses the HTTP scenario-replacement operation. Delete/reseed, clock/generation updates, and reset audit commit or roll back together; do not drop tables. Preserve database mode through all resets. A backup failure aborts mutation; a seeding failure leaves the original scenario usable. Backup source and target connections close deterministically on both successful and exceptional exits.

Implemented reset note (CR-008, Increment 06): the web form always defaults to General Demo Dataset (120 vehicles); Controlled is in Advanced options and optional backup is unchecked. Explicit RESET confirmation, CSRF, current generation, mode isolation and atomic rollback remain required. Requested backup must be verified before replacement; failure aborts reset. CLI mandatory backup is unchanged.

## 8. Acceptance Criteria

These are verifiable acceptance conditions, not a full UAT execution script. Except where stated otherwise, fixtures use sale-eligible vehicles, eligible internal users, and a fixed backend clock. Concurrency checks require independent request/transaction contexts.

| ID | Scenario and expected result | Functional requirements | Business rules |
| --- | --- | --- | --- |
| AC-001 | Two users concurrently reserve one Available VIN: exactly one Active reservation and code exist; the loser receives a conflict reason and no queue entry. | FR-RES-001, FR-RES-004, FR-WLT-005 | BR-001, BR-013 |
| AC-002 | One user concurrently reserves two VINs: at most one succeeds. With two resources, concurrent attempts to acquire more resources never result in a total above three. A user already at three cannot acquire a fourth. | FR-RES-001, FR-WLT-001, FR-WLT-005 | BR-002, BR-013 |
| AC-003 | Repeated/concurrent joins for the same user/VIN create at most one Waiting entry. Joining one's own reserved VIN or an Available, Blocked, or Order Assigned VIN fails without using a resource. An otherwise eligible user may join only another user's currently Reserved VIN. Withdrawing one's entry releases one slot and retains its history. | FR-WLT-001, FR-WLT-002 | BR-002, BR-012, BR-016 |
| AC-004 | A user with three Waiting entries and no Active reservation is promoted: the result is one Active plus two Waiting, with no quota rejection. | FR-WLT-003, FR-WLT-004 | BR-002, BR-006 |
| AC-005 | A FIFO head who holds another Active reservation is marked Skipped with a reason; the next eligible waiter receives the vehicle. Equal queued timestamps resolve by entry ID consistently. All-ineligible or empty queues leave the vehicle Available. | FR-WLT-003, FR-WLT-004 | BR-006, BR-007 |
| AC-006 | For a start at T, ordering is eligible immediately before T+30 minutes, subject to other checks, and rejected exactly at T+30 minutes. Late expiry processing stores end T+30 minutes, never processing time. | FR-RES-003, FR-ORD-002, FR-CLK-001 | BR-003, BR-008, BR-009 |
| AC-007 | For an end at E, direct reservation and queue joining for the same user/VIN fail immediately before E+24 hours and pass the cooldown check exactly at E+24 hours. Another colleague has no store-level cooldown. Exercise both release and natural-expiry ends. | FR-RES-001–FR-RES-003, FR-WLT-001 | BR-003–BR-005 |
| AC-008 | Release before expiry stores the actual release instant and immediately allocates. Natural expiry stores the scheduled instant and allocates there. Each promotion receives a distinct reservation/code and expiry exactly 30 minutes later. | FR-RES-002, FR-RES-003, FR-WLT-004 | BR-003, BR-006, BR-008 |
| AC-009 | Unknown, expired, released, and consumed codes fail. Opening a valid order page then submitting at expiry fails. Two submissions using one code produce exactly one order, one Converted reservation, and no remaining Waiting entry for that VIN. | FR-ORD-001–FR-ORD-004 | BR-008–BR-010, BR-013 |
| AC-010 | Inject a failure after order insertion but before completion: no order, conversion, queue closure, or success audit remains committed. If still before expiry, the code remains usable. A successful retry records the seeded selling price, reservation owner, sales organization, and unchanged physical location. | FR-ORD-003, FR-ORD-004, FR-AUD-002 | BR-008, BR-010, BR-015, BR-016 |
| AC-011 | Direct backend requests by a non-owner cannot release, withdraw, or obtain another user's code. A consultant cannot query regional business records; BA can, but has the same reservation quota. Customers cannot invoke internal actions. | FR-SEC-001, FR-SEC-002 | BR-002, BR-014 |
| AC-012 | From T, advance to T+95 minutes with an initial reservation expiring T+30 and three eligible waiters. Expiry/promotion occurs at T+30, T+60, and T+90; the last new reservation expires at T+120. Audit effective times and cooldown starts match event times, not T+95. | FR-CLK-001–FR-CLK-003 | BR-003, BR-004, BR-006, BR-017 |
| AC-013 | Two VINs expire simultaneously and a waiter holds one expiring reservation while queued for the other. Both reservations end before allocation; the former Active record does not cause a false skip. Repeated fixture runs use the same VIN/entry ordering. | FR-WLT-003, FR-CLK-002, FR-CLK-003 | BR-002, BR-006, BR-017 |
| AC-014 | Backward advancement is rejected. Scenario reset restores data and clock together and yields repeatable results. In isolated local Demo Mode each simulated role can advance/reset; changing accounts leaves time/data unchanged. Ordinary-mode backend calls cannot advance or reset time regardless of role. | FR-CLK-001, FR-CLK-004, FR-CLK-005 | BR-017 |
| AC-015 | Combined inventory filters return only matching VINs, including inclusive selling-price bounds and a maximum calculated option total; zero-option vehicles have total zero. Invalid or reversed price bounds return a clear validation error. Details calculate option totals from association prices and show seeded final prices. Test-drive fixtures are Blocked by default; neither internal role can edit prices or vehicle master data. | FR-INV-001–FR-INV-004 | BR-014, BR-015 |
| AC-016 | Waiting entries do not expire merely because two hours or a business day has elapsed; use a vehicle still held through successive valid allocations to isolate the absence of an independent queue timer. Ended records and reasons remain queryable. | FR-WLT-002, FR-AUD-001, FR-AUD-002 | BR-012, BR-016 |
| AC-017 | Race a valid order against release and against expiry: only the operation valid at its serialized effective time commits. No sold VIN is reallocated and no code succeeds after its reservation ends. | FR-ORD-002–FR-ORD-004, FR-WLT-005 | BR-001, BR-008–BR-010, BR-013 |
| AC-018 | The personal reservation page shows the current valid reservation, code, countdown, and owner release action. The personal queue page shows computed positions, historical results, and skip reasons. | FR-RES-005, FR-WLT-006 | BR-003, BR-008, BR-012, BR-014, BR-016 |
| AC-019 | A successful order confirmation shows a unique persistent order number matching its stored order; repeated submission cannot create another order or another number. | FR-ORD-003 through FR-ORD-005 | BR-008, BR-010, BR-013 |

## 9. Transaction and Error Contract

Eligibility checks and mutations must share a controlled database transaction. In SQLite, acquire write serialization before read-check-write decisions (for example an immediate write transaction); do not assume row-level locks. Unique constraints are final safeguards, not substitutes for aggregate quota checks. On contention, retry the whole transaction with fresh time/eligibility checks or return a clear retryable conflict; never reuse stale checks or partially commit.

A due-event settlement may complete before a subsequently rejected order request; rollback of that request must not resurrect an already expired reservation. Distinguish invalid input, unavailable vehicle, quota/cooldown failures, permission denial, invalid code, and retryable transaction conflicts. No failure silently enrolls a user or alters unrelated ownership.

## 10. Increment 01 Delivery Boundary (Accepted Historical Baseline)

Implement the core database schema and integrity constraints; repeatable simulated organizations, preset accounts, vehicle configurations and representative transactions; basic backend role access; inventory lists/details and all FR-INV-001 combined filters; and FR-INV-002 through FR-INV-004 display behavior. Customers receive a separate entry page without ordering functionality. Do not show placeholder buttons for unimplemented business operations.

Use one fixed backend time for the seeded demonstration and controlled tests. For this increment only, a valid reservation means `status = Active` and `starts_at <= now < expires_at` when deriving Reserved availability. There is no automatic expiry mutation or queue allocation; the fixed baseline keeps seeded Active examples valid. The target MVP settlement requirements remain unchanged. Account switching preserves time and data.

Database initialization and startup are separate: normal restart does not clear data. Verify SQLite persistence, schema integrity, combined filters including price bounds, association-price totals, all four derived availability states, and both internal roles' access versus customer/anonymous denial. Test the customer entry independently. Full reservation, queue, order, Demo Clock control, regional analysis and corresponding action-level acceptance scenarios are outside this increment; their definitions above are specifications, not implementation claims.

The previously open admission and demo-authorization policies are confirmed in FR-WLT-001 and FR-CLK-004 and FR-CLK-005.

Customer denial of internal inventory, persistence across restart, and the absence of manual data-editing workflows were accepted for Increment 01. Its all-region internal visibility is historical; FR-INV-006 supersedes it for Increment 02.

## 11. Increment 02 Delivery Boundary (Accepted Historical Baseline)

Implement direct reservation and owner release with actual SQLite writes, a unique code per new reservation, retained history, backend role/scope checks shared by queries and actions, and My Reservation showing the valid reservation, shared-clock remaining time, code, and release action. Show clear failure reasons. Preserve all quota, duration, cooldown, and ownership rules; do not automatically enroll a failed requester in a queue.

Request-time expiry settlement precedes time-sensitive reads and mutations. End due Active reservations at their scheduled expiry and retain them as Expired; no background scheduler is required. At/after expiry, a release request cannot convert an expiry into Released. Settlement must not be undone merely because the subsequent reservation request is rejected. In frozen Demo Mode, remaining time must not decrease according to browser wall time. Tests can supply controlled backend instants without adding time-control endpoints.

Reservation creation and release use serialized transactions, enforce one Active reservation per VIN/user, count Active plus Waiting resources, check the latest same-user/VIN end plus 24 hours, and record core audit events. Code generation and reservation creation commit together. Only the owner may read the usable code or release; BA visibility grants no ownership override. A successful direct reservation has no source waitlist entry.

Queue joining/withdrawal/promotion, order submission, Demo Clock controls, regional analytics, dynamic facets (CR-001), and palette changes (CR-003) remain outside this increment. Target MVP requirements for those capabilities are retained and must not be represented as completed features.

### Temporary Waiting-Entry Guard (Superseded in Increment 03)

FR-RES-006 applies only to Increment 02: before creating a direct reservation, transactionally check for Waiting entries on the requested VIN. If any exist, reject with a clear message that waitlist processing is not enabled. Preserve those entries unchanged; do not skip, close, promote, or automatically enroll anyone. Release and request-time expiry still complete normally with their correct end times. Derived availability remains Available / Reserved / Order Assigned / Blocked; the guard is a separate action-eligibility check, so an Available VIN may still reject direct reservation. This guard preserves the future FIFO workflow rather than replacing BR-006 or implying completed queue processing.

| ID | Requirement | Business rules |
| --- | --- | --- |
| FR-RES-006 | Increment 02 only: reject direct reservation of a VIN with any retained Waiting entry; explain that waitlist processing is not enabled. Preserve queue records and normal release/expiry history without introducing another availability state. | BR-006, BR-013, BR-016 |

### Increment 02 Acceptance Additions

| ID | Scenario and expected result | Functional requirements | Business rules |
| --- | --- | --- | --- |
| AC-020 | A consultant can list, open, and reserve own-city Local and any regional Regional VIN, subject to reservation eligibility. Foreign-city Local VINs are excluded and direct requests fail. BA can access every regional VIN but still obeys the same quota and cooldown. | FR-INV-006, FR-SEC-001, FR-RES-001 | BR-002, BR-004, BR-014, BR-018 |
| AC-021 | With no Waiting entries on the affected VIN, release before expiry records actual end and restores availability. A later request settles an overdue Active reservation as Expired at its scheduled end. Same-user/VIN reservation fails before end+24 hours and passes the cooldown check exactly at that boundary. | FR-RES-001, FR-RES-002, FR-RES-003 | BR-003, BR-004, BR-007 |
| AC-022 | My Reservation shows only the signed-in owner's valid reservation, code, remaining time, and release action. Account switching preserves time/data and applies the new scope immediately; no Sign out action remains. In frozen demo time the displayed remainder stays fixed. | FR-RES-005, FR-SEC-003, FR-CLK-001 | BR-003, BR-008, BR-014, BR-017, BR-018 |
| AC-023 | Concurrent direct requests cannot create two Active reservations for a VIN or user. Three existing resources reject another direct reservation. Failures leave no partial reservation/code and do not enqueue; historical reservations remain after release/expiry and restart. | FR-RES-001, FR-RES-004, FR-AUD-002 | BR-001, BR-002, BR-008, BR-013, BR-016 |
| AC-024 | Historical Increment 02 guard only: release or expire a reservation whose VIN has a Waiting entry; the reservation ends with the correct status/time, the Waiting entry remains unchanged, and another direct reservation is rejected with a waitlist-processing-not-enabled explanation. Superseded for Increment 03 by AC-005, AC-008, and AC-025. | FR-RES-006, FR-RES-002, FR-RES-003 | BR-003, BR-006, BR-013, BR-016 |

## 12. Increment 03 Delivery Boundary (Accepted Historical Baseline)

Increment 02 functional acceptance passed. Increment 03 implements FR-WLT-001 through FR-WLT-006 and FR-CLK-001 through FR-CLK-005, together with release/expiry allocation in FR-RES-002 and FR-RES-003. Retain existing personal reservation behavior, sharing-scope authorization, historical records, and audit requirements. FR-RES-006 and AC-024 retain their identifiers as historical requirements and are replaced by complete allocation, not an additional permanent rejection policy.

Before a direct reservation can acquire a VIN with a retained Waiting queue and no Active reservation, reconcile that queue at the current settlement instant under the same serialized transaction. This supports records retained by Increment 02 without resetting data. Normal expiry/release allocations use their effective event instants. A failed direct request never implicitly joins the queue.

Demo controls require a signed-in simulated account, backend Demo Mode, and CSRF protection. Business roles do not limit these controls; customer access does not grant internal inventory or queue permissions. Advance time and settle related business events atomically. Reset uses an explicit confirmation page and a POST containing the selected dataset, current scenario generation, and confirmation text `RESET`; revalidate them inside the transaction. Invalid or stale confirmations leave the scenario intact. Initialization remains separate from startup; an additive upgrade introduces shared technical clock state without reseeding existing business records.

General Demo and Controlled Test datasets remain available. Customer order submission and order-specific acceptance (AC-009, AC-010, AC-017, AC-019 and the ordering portion of AC-006), regional analytics/record-query enhancements, dynamic facets, palette refinement, and CR-006 account-selection changes remain deferred.

The user confirmed all six Increment 03 manual acceptance groups, A through F, passed. No additional group-level execution details are inferred. The temporary queue guard is superseded by the accepted automatic allocation workflow.

### Increment 03 Acceptance Additions

Existing AC-001 through AC-008 and AC-011 through AC-016 apply to implemented workflows, with AC-006 testing reservation expiry/code lifecycle rather than a customer-order endpoint. AC-018 and AC-020 through AC-023 remain applicable. The regional-record-query portion of AC-011 is deferred. Additional checks make the current delivery boundary explicit:

| ID | Scenario and expected result | Functional requirements | Business rules |
| --- | --- | --- | --- |
| AC-025 | Race a direct reservation against release/expiry of a VIN with eligible waiters: allocation completes first in the serialized transaction and the oldest eligible waiter receives it. A retained queue on an already released VIN is reconciled before direct acquisition. No queued resource or historical result is lost. | FR-RES-001–FR-RES-003, FR-WLT-003–FR-WLT-005 | BR-001, BR-006, BR-013, BR-016 |
| AC-026 | Concurrent queue joins cannot create duplicate entries or more than three combined resources. A user holding VIN A may join queues for B and C, but a further join fails. Admission rejects an inaccessible Local VIN, cooldown, or the user's own reserved VIN. At promotion, a user still holding another Active reservation is skipped and the entry closed as Skipped with a specific reason; scope, quota, and cooldown are also revalidated. Foreign-city Local list/detail/reservation/queue requests enforce the same scope. | FR-WLT-001, FR-WLT-003–FR-WLT-005, FR-INV-006 | BR-002, BR-004, BR-012–BR-014, BR-018 |
| AC-027 | Inject a failure during release/allocation or a multi-event clock advance: reservation/entry mutations, new codes, successful audit events, and clock advancement from that operation all roll back. Retry produces one valid allocation sequence with preserved history. | FR-WLT-004, FR-WLT-005, FR-AUD-002, FR-CLK-003 | BR-001, BR-006, BR-013, BR-016, BR-017 |
| AC-028 | Each simulated role can use Demo controls. Switch accounts and restart a second application instance against the same SQLite database: both observe the persisted time and data. Advance to one microsecond before expiry/cooldown and then exactly to the boundary; eligibility follows the backend instant. Ordinary-mode direct control/reset requests fail without mutation. | FR-CLK-001–FR-CLK-005, FR-SEC-003 | BR-003, BR-004, BR-017 |
| AC-029 | Unconfirmed, CSRF-invalid, or stale-generation reset submissions do not replace data. A confirmed General or Controlled reset atomically restores its original data and time; an injected reset failure leaves the prior scenario intact. Normal startup never resets either dataset. | FR-CLK-004, FR-CLK-005 | BR-016, BR-017 |
| AC-030 | In ordinary mode, a late business request settles each intervening expiry and promotion in event order, including a promoted reservation that expires before request time. At a shared instant all due reservations end before deterministic VIN allocation; cooldown ends derive from scheduled expiry or actual release. | FR-RES-002, FR-RES-003, FR-CLK-001–FR-CLK-003 | BR-003, BR-004, BR-006, BR-017 |

## 13. Increment 04 Delivery Boundary

Implement FR-ORD-001 through FR-ORD-006 using the existing customer accounts, relational schema, shared backend clock, and serialized transaction services. Provide code entry, validated vehicle configuration and final price preview, final submission, a unique order-number confirmation, and customer-owned order history. Preview does not bind a customer, consume a code, extend validity, or guarantee later submission. Revalidate the current customer account and scenario generation on submission; a page opened before account switching or scenario reset cannot authorize the prior identity or scenario.

At the serialized submission instant, settle due events and require an Active reservation with `starts_at <= now < expires_at`, matching valid code, a sale-eligible VIN, and no existing order. Record price/currency, reservation owner, the owner's organization, physical location, and time from backend data rather than submitted display fields. Create the order, mark the reservation Converted, invalidate its code through that terminal state, close only remaining Waiting entries with `VEHICLE_ORDERED`, and record audit events atomically. Conversion does not promote the queue. Existing terminal reservation and queue records remain intact.

Order and customer-history routes enforce customer identity and ownership on the backend. Existing internal inventory, reservation, queue, and Demo Clock rules remain unchanged. No payment, cancellation, independent code protection, regional analytics, unimplemented CR-001 through CR-008 enhancements, or overall UI redesign is delivered. Preserve both datasets and the populated database without reset.

The final project delivery must include a demonstration script specifying deterministic accounts, VINs, and initial business states. Script authoring is deferred beyond this increment.

User manual acceptance has passed groups A, B, C, E, and F. D has verified rejection when validating an expired code, but the already-open-page submission case remains pending user manual verification. The separate [Core Transaction Review](core-transaction-review.md) records automated boundary evidence without marking that manual case complete; see the [Change Log](change-log.md).

### Increment 04 Acceptance Additions

AC-006 (including customer ordering), AC-009, AC-010, AC-017, and AC-019 now apply to the customer-order workflow, alongside regression coverage of the accepted inventory, reservation, waitlist, and clock behaviors.

| ID | Scenario and expected result | Functional requirements | Business rules |
| --- | --- | --- | --- |
| AC-031 | A preset customer previews a valid code without changing its lifecycle, then submits before expiry. Exactly one Assigned order and unique order number are created with backend price/currency, reservation owner, owner's organization, physical location, and effective order time. The reservation becomes Converted at that instant and the VIN derives Order Assigned. | FR-ORD-001–FR-ORD-005 | BR-008–BR-010, BR-015, BR-016 |
| AC-032 | After a valid preview, release, expiry, conversion by another customer, loss of sale eligibility, or scenario reset prevents a stale submission. Check one microsecond before expiry and exactly at expiry, and race submission against release and clock advancement. No invalid code can sell or reallocate an ordered VIN. | FR-ORD-002–FR-ORD-004, FR-CLK-001, FR-CLK-003 | BR-001, BR-003, BR-008–BR-010, BR-013, BR-017 |
| AC-033 | Successful ordering closes all remaining Waiting entries for that VIN with end time and reason VEHICLE_ORDERED, freeing their resource slots. Prior Promoted, Withdrawn, Skipped, and Closed outcomes remain unchanged. Inject failure during conversion/closure/audit: the order, conversion, closures, and success events all roll back; retry before expiry succeeds once. | FR-ORD-003, FR-ORD-004, FR-AUD-001, FR-AUD-002 | BR-002, BR-008, BR-010, BR-016 |
| AC-034 | A customer sees only their own order history and confirmations, including orders whose codes are consumed. Direct requests for another customer's order fail. Anonymous and internal-role requests cannot preview, submit, or use customer-only order views. Account switching applies the new customer identity; forged submitted price, salesperson, organization, or location values cannot change captured order facts. | FR-ORD-001–FR-ORD-006, FR-SEC-001 | BR-009, BR-010, BR-014–BR-016 |
| AC-035 | Repeated and concurrent submissions of one code by the same or different customers yield one order, one immutable number, one Converted source reservation, and no remaining Waiting entries for that VIN. The losing request receives a clear conflict or invalid-code outcome. Order and source history survive account switching and application restart. | FR-ORD-002–FR-ORD-006, FR-AUD-002 | BR-001, BR-008–BR-010, BR-013, BR-016 |


## 14. Increment 05 - Regional Oversight

All regional routes require a current Internal User with Regional BA role, validated before querying or settling transactions. Reports settle due events using the existing serialized read/settlement transaction and shared backend clock. They are current snapshots, not historical state reconstruction. UTC is retained. No new transaction actions, schema changes or resets are introduced.

| ID | Functional requirement | Business rules |
| --- | --- | --- |
| FR-ANA-001 | Show four derived inventory-state counts, Reservation Rate, total vehicles, Waiting applications, cumulative orders and captured order amount from authoritative business entities. | BR-014-BR-017 |
| FR-ANA-002 | Calculate conversion, queue success, successful average wait, and Same-city/Cross-city/Regional-level/Unclassified order classes using the definitions below. Show N/A for zero denominators. | BR-006, BR-010, BR-014, BR-016, BR-017 |
| FR-ANA-003 | Analyze current inventory structure by physical city, model/year, variant, fitted option total and whole UTC stock-age days. Combine inclusive city/model/variant, option-min/max and age-min/max filters; reject invalid values clearly. These filters do not change region-wide KPIs. | BR-014, BR-015, BR-017 |
| FR-MON-001 | Authorized internal VIN details show holder, organization, remaining seconds, Waiting count and own position. Enforce BR-018 before displaying any VIN information. Show the snapshot timestamp; refresh updates remaining time. | BR-014, BR-018 |
| FR-MON-002 | BA monitor shows all Active reservations and complete Waiting membership/affiliation, deterministic per-VIN positions, and VIN links to full business history and audit events. No code, forced release or queue-reordering authority. | BR-006, BR-008, BR-014, BR-016 |
| FR-HIS-001 | BA can query reservation, waitlist, order and audit history with combined literal case-insensitive VIN substring, organization subtree, status/outcome and inclusive UTC time filters. Preserve terminal records and reasons. Pages contain at most 50 records; monitor shows the complete current queue. | BR-014, BR-016 |
| FR-EXP-001 | BA can download UTF-8 CSV for regional inventory and each core record type using the same filters; export all matching rows independently of pagination. Use fixed field lists, no order codes/account keys, redact known codes from free text, and neutralize spreadsheet formula prefixes. | BR-008, BR-014-BR-016 |

### Metric definitions and scope

KPIs cover the whole single region through the current backend instant and all retained history; there is no period filter on the overview. Audit-event counts never substitute for business outcomes. Amounts are integer minor units aggregated from Sales Order price snapshots and displayed in CNY. Rates are displayed to one decimal percentage; successful waiting time is displayed in minutes to one decimal.

| Metric | Definition |
| --- | --- |
| Inventory states / Reservation Rate | Existing derived Available, Reserved, Order Assigned and Blocked counts plus total VIN count. Reservation Rate = Reserved / (Available + Reserved); exclude assigned/blocked from denominator, N/A at zero. Remove duplicate Active Reservations card. |
| Active reservations / Waiting applications | Current effective Active reservations (`starts_at <= now < expires_at`) and Waiting entries queued by now, after settlement. |
| Orders / amount | Orders with `ordered_at <= now`; sum their captured selling-price amounts. |
| Reservation conversion | Converted / (Expired + Released + Converted), ended by now. Exclude Active records. |
| Queue success | Promoted / (Promoted + Withdrawn + Skipped + Closed), ended by now. Exclude Waiting records. |
| Average successful wait | Mean `ended_at - queued_at` for Promoted entries only; includes allocation success even if its reservation later expires. N/A with no promotions. |
| Cross-city order ratio | Cross-city / (same-city + cross-city). Resolve city ancestors from Sales Order's captured sales organization and vehicle location, not current owner organization/location. If the captured sales organization is a Region, classify Regional-level first. Otherwise both cities known gives Same-city or Cross-city; either city missing gives Unclassified. Show all four counts even at zero; sum equals order count. Exclude Regional-level and Unclassified from the ratio. Classification uses captured organization type, not the current salesperson role. |
| Stock age | `now.date() - stock_entry_date` in whole UTC calendar days. Buckets 0-30, 31-90, 91-180, 181-365, 366+, and Future entry date. Explorer defaults to Available + Reserved; selected status determines its scope. |
| Option amount structure | Sum actual Vehicle Option prices per VIN; bins CNY 0, >0-10,000, >10,000-30,000, >30,000. Inclusive amount filters use CNY with at most two decimals. |

### History and export filter semantics

| Record | Organization subtree applies to | Time field | Status filter |
| --- | --- | --- | --- |
| Reservation | Current reservation-holder organization | starts_at | Reservation status |
| Waitlist | Current member organization | queued_at | Entry status |
| Sales Order | Captured sales organization | ordered_at | Order status |
| Audit Event | Current internal actor organization; Customer/System unassigned | event_at, not recorded_at | Outcome |
| Inventory | Physical location | stock_entry_date | Derived availability |

Organizational master data is read-only; orders retain snapshot references. Inputs accept ISO dates or datetimes; naive datetime inputs mean UTC, offsets normalize to UTC, and a date-only upper bound includes the whole day. Inventory date filters compare midnight UTC. Transaction records after now are excluded; inventory includes all current VINs, with future stock dates separately visible. Queue positions are calculated across the full Waiting queue before filters. Audit VIN lookup also follows reservation/queue/order references when its direct VIN is absent. Reporting filters cannot widen role or VIN access.

### Increment 05 acceptance additions

| ID | Verifiable expected result | Requirements / rules |
| --- | --- | --- |
| AC-036 | Seed known entity outcomes and independent audit counts; assert exact state counts, amounts, rate numerators/denominators and successful-only mean. Empty data produces N/A rates and zero counts. | FR-ANA-001-002; BR-010, BR-015-017 |
| AC-037 | Same-city, cross-city and region-level BA orders classify correctly; changing current user organization/vehicle location does not alter captured order-city classification or amount. Regional-level and Unclassified orders do not dilute the known-city denominator. | FR-ANA-002; BR-010 |
| AC-038 | City/model/variant/option/age filters intersect, including exact bounds. Advancing shared time updates stock-age groups and settles expiry/promotion before current counts; switching accounts preserves the same time. | FR-ANA-003, FR-MON-002; BR-017 |
| AC-039 | Consultants cannot access regional pages or CSVs; customers cannot access internal VIN details or reports. Foreign-city Local VIN detail requests remain denied. BA sees full regional records but no other user's code, including codes injected into audit free text. | FR-MON-001-002, FR-EXP-001; BR-008, BR-014, BR-018 |
| AC-040 | Query terminal histories and VIN-linked audit events; filters retain true full-queue positions. CSV rows match unpaginated filtered results, including quoted text, UTC times, exact CNY values and formula-safe cells. Invalid filters fail clearly without granting wider access. | FR-HIS-001, FR-EXP-001; BR-014, BR-016 |

CR-007 is delivered. Other pending CRs, overall redesign, external BI integration and changes to core transaction policies remain excluded. No additional manual acceptance sign-off is inferred from developer verification.


## 15. Increment 06 - Refinement Requirements

The following changes supersede the original Increment 05 presentation and metric definitions where explicitly stated. Core BR-001 through BR-018 remain unchanged.

| ID | Requirement | Business rules |
| --- | --- | --- |
| FR-INV-007 | CR-001: compute dynamic facet counts only from permission-visible VINs. For each single-select dimension, apply every other filter but exclude its own selection. Equipment uses AND semantics: candidate counts include all selected equipment. Price/VIN restrictions participate. Disable zero-match unselected choices; retain incompatible selected values with zero count, allow clearing, and never silently broaden results. Invalid inputs fail closed. Debounced browser updates preserve focus; ordinary GET submission works without JavaScript. | BR-014, BR-015, BR-018 |
| FR-UI-001 | CR-003/004/006: apply a compact warm-orange theme while preserving status semantics and accessible focus. Sales accounts are grouped by city, two initially visible per group, remaining accounts in native disclosure panels. Retain all BA/customer accounts and one Switch account entry. | BR-014, BR-017 |
| FR-CLK-006 | CR-008: web reset defaults to General, Controlled in Advanced options, backup optional/default off. Explicit RESET, account, backend mode, generation, CSRF and full transactional replacement/rollback remain mandatory. If selected, backup failure aborts replacement. CLI reset still requires backup. | BR-016, BR-017 |
| FR-ORD-007 | CR-009: customer-owned order confirmation/history includes model/year, variant, exterior and interior colors, plus existing VIN, order number, captured price and UTC time. Configuration comes from read-only Vehicle/Variant master data, not a newly claimed configuration snapshot. Ownership restrictions are unchanged. | BR-009, BR-010, BR-014, BR-015 |
| FR-ANA-004 | CR-010: Reservation Rate replaces Inventory Occupancy using the revised definition above. Show total vehicles and Waiting count; remove duplicate Active Reservations card. Keep conversion/promotion formulas with dynamic numerator/denominator explanations. Combine all four exclusive order-city categories with cross-city rate in one display. | BR-010, BR-014, BR-015, BR-017 |
| FR-ANA-005 | CR-011: visually separate fixed regional KPIs and filterable Inventory Explorer. Add Vehicle Purpose and Availability Status; default Available + Reserved, allow any individual status or all. Retain existing city/model/variant/option/age filters and dimensions, use the revised age buckets above, and avoid tall stretched chart cards. | BR-014, BR-015, BR-017 |
| FR-INV-008 | CR-012: Reserved VIN details show current occupation. Assigned VIN details omit empty reservation fields; only BA or the order's salesperson may see order number/time, captured price, salesperson and captured organization, after VIN visibility validation. BA has a link to the matching regional order record. Other sales see vehicle master data and assigned status only. Blocked VINs explain ineligibility; Available VINs retain normal reservation action. No other user's code is disclosed. | BR-008, BR-010, BR-014, BR-018 |

### Increment 06 acceptance additions

| ID | Expected result | Requirements |
| --- | --- | --- |
| AC-041 | Facets update across combinations, amounts and selected equipment without exposing hidden Local VIN metadata. Incompatible selections stay selected/clearable; zero-match alternatives are disabled. Rapid changes use the latest response, and GET works without JavaScript. | FR-INV-007 |
| AC-042 | Reserved/(Available+Reserved) is exact and N/A with no eligible pool. Four order-city categories sum to all orders even with region-level or incomplete city information. Explorer filters/defaults do not change fixed KPIs; revised age boundaries classify correctly. | FR-ANA-004, FR-ANA-005 |
| AC-043 | BA and recorded salesperson see assigned-order summary only when VIN access is valid; unrelated sales cannot obtain its order details or codes. Customer-owned views contain configuration; other-customer access remains denied. | FR-INV-008, FR-ORD-007 |
| AC-044 | Web defaults General and no backup; selected backup succeeds or aborts on backup failure. Seed failure rolls back every table/time/generation in both cases. Stale/unauthorized/unconfirmed reset fails; CLI mandatory backup regression still passes. | FR-CLK-006 |
| AC-045 | All 30 General sales accounts remain in five city groups, two visible each by default; expansion exposes the rest. Switching preserves data/time. Chromium desktop/mobile checks cover filters, account expansion, customer details, assigned VIN visibility and reset confirmation. | FR-UI-001 |

CRM/lead attribution remains future scope: lead owner, reservation holder and order owner are distinct concepts. Current order attribution continues using the reservation holder. Final deterministic scenarios and Chinese/English demo scripts remain required later deliverables.

## 16. Increment 07 - Final UX Polish

FR-INV-007 clarification: dynamic facet requests update options/counts only. Applied inventory rows and URL stay unchanged until Apply filters, including invalid draft input. Native GET submission remains available without JavaScript. Explorer similarly requires Analyze inventory.

| ID | Requirement | Business rules |
| --- | --- | --- |
| FR-UI-002 | Lighter orange accents, semantic state colors, distinct active navigation, compact cards and page-only vertical inventory scrolling; preserve narrow-screen horizontal table access. | BR-014, BR-015 |
| FR-ANA-006 | Equal-height KPI cards within each row; emphasize dynamic conversion/promotion counts without altering formulas. Add Ordinary Stock, Display and Test Drive buckets, including zeros, calculated from the same filtered inventory. Submit Explorer to its result anchor. | BR-014, BR-015, BR-017 |
| FR-ORD-008 | Sales Consultant-only My Sales Orders queries recorded salesperson ID against the authenticated user. Show order number, VIN, model/year/variant/colors, UTC order time, captured price and sales organization. Read-only, no codes/customer details, exports or other-user selector. Owned historical orders do not require current inventory visibility; vehicle-detail access remains independently guarded. BA uses existing History & Export, customers retain My Orders. | BR-010, BR-014, BR-015 |

| ID | Expected result | Requirements |
| --- | --- | --- |
| AC-046 | Changing draft filters (including invalid inputs) preserves displayed results and applied URL; submission updates both. Zero-match and permission-scoped options continue working. | FR-INV-007 |
| AC-047 | A consultant sees only their attributed orders; forged query parameters cannot broaden scope. Anonymous users must select an account; BA/customer cannot use the sales endpoint. Customer history remains customer-owned. | FR-ORD-008 |
| AC-048 | Purpose bucket counts sum to filtered total; all three purposes remain visible at zero. KPIs remain regional. Chromium desktop/mobile show six analyses and land at results after submission; inventory has no internal vertical scrollbar. | FR-ANA-006, FR-UI-002 |

### Final presentation baseline and feature freeze - 2026-12-14

FR-UI-001/002 use the approved #F28C28 warm-orange main accent with darker readable text/hover treatments; approved theme B backgrounds and borders apply; semantic status colors remain. Switch account always has a visible border while the current page retains its active indication. Increment 07 manual groups A-D passed; functional scope is frozen. The original integration review was reporting-only; subsequent authorized corrections are recorded separately.
