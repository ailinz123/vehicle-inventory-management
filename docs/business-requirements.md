# Vehicle Inventory & Reservation Management System

## Delivery status and historical context — 2026-12-15

Current baseline: Increment 07, functionally frozen. Historical increment boundaries retain their acceptance facts; later implemented sections supersede earlier deferrals. Final accent: #F28C28. Deterministic account/VIN/initial-state scenarios, Chinese/English demonstration scripts and Technical Walkthrough remain pending. Housekeeping changes no business policy.

## 1. Purpose and Business Background

This document defines the confirmed requirements and MVP scope for an independently designed automotive retail simulation. Spreadsheet-based allocation can cause inconsistent inventory information, unfulfilled commitments, and repeated occupation of high-demand vehicles. VIN-level inventory, timed reservations, and automatic waitlists provide controlled access to shared stock.

The project simulates cross-city inventory sharing **within one region**. It is not a real SAP implementation. All accounts and business data are simulated; no former employer's real business data or confidential information is used.

The [Functional Specification](functional-specification.md) defines behavior and acceptance criteria. The [Data Model](data-model.md) defines persistence and integrity requirements.

## 2. Confirmed MVP Scope

| Priority | Capability | Scope |
| --- | --- | --- |
| Core | Inventory | VIN search, details, combined filters (including final selling-price range and maximum option total), and availability across one region. Include ordinary stock, display vehicles, and test-drive vehicles blocked from sale by default. |
| Core | Reservations | Thirty-minute exclusive reservations, voluntary release, resource limits, cooldown, and single-use order codes. |
| Core | Waitlists | Join, withdraw, and automatic FIFO allocation after expiry or release. |
| Core | Customer orders | Separate simulated portal using preset customer accounts and valid order codes. |
| Core | Permissions | Preset Sales Consultant, Regional BA, and Customer accounts with backend enforcement. |
| Core | History and audit | Retained transaction history and core events with outcomes and exception reasons. |
| Core | Demo Clock | Advance simulated time and reset preset scenarios for demonstrations and repeatable tests. |
| Secondary | Regional monitoring, export, and basic analytics | Delivered in Increment 05 for Regional BA: entity-based overview, transaction monitoring/history, and regional CSV export. |

Vehicle master data comes from a simulated upstream system. Internal users cannot manually create or edit vehicles or change selling prices. Final prices are predetermined in seed data. A display vehicle may be seeded at the equivalent new vehicle's price including options minus CNY 15,000; this is not an enforced runtime pricing rule. Options have a many-to-many relationship with vehicles; option totals are calculated from association records.

Cross-city sales do not change physical location. In-transit inventory workflows, transfers, transportation, payment, order cancellation, production identity management, and parameter configuration screens are outside the MVP.

## 3. Confirmed Business Rules

BR-001 through BR-011 retain their original identities. Additional identifiers formalize the confirmed requirements without renumbering existing rules.

| ID | Rule |
| --- | --- |
| BR-001 | Each vehicle has a unique VIN and may have at most one Active reservation at a time. |
| BR-002 | Each internal user may hold at most one Active reservation. Active reservations plus Waiting entries must not exceed three resources. Holding a reservation permits joining other VIN queues within this quota. Promotion rechecks the one-Active limit and replaces one Waiting entry with one Active reservation; it does not consume an additional resource. |
| BR-003 | Each reservation lasts 30 minutes. Its owner may voluntarily release it before expiry. Natural expiry ends it at its scheduled expiry time, even if processed later; voluntary release ends it at the actual release time. |
| BR-004 | A 24-hour cooldown applies to the same user and VIN from the reservation's actual end time. During cooldown the user may neither directly reserve that VIN nor join its waitlist. Promotion also revalidates cooldown. Eligibility resumes exactly 24 hours after the end time. |
| BR-005 | No store-level cooldown applies. |
| BR-006 | Natural expiry and voluntary release both trigger automatic FIFO allocation. Equal queue timestamps use a stable tie-breaker. Revalidate each candidate against reservation eligibility; skip and close ineligible entries with a recorded reason, then continue until an eligible user receives a reservation or no entries remain. Promotion creates a new reservation, unique order code, and full 30-minute term. |
| BR-007 | When no eligible user is waiting, a released or expired vehicle becomes Available again, provided its base sale eligibility permits sale and no order exists. |
| BR-008 | Each successful reservation generates a unique, exclusive, single-use order code. In the MVP the code shares the reservation's lifecycle and becomes invalid when the reservation ends, including successful order conversion. |
| BR-009 | Reservation creation does not bind a customer. A customer uses a preset registered account and valid order code to submit an order, only while the reservation remains unexpired. |
| BR-010 | Successful order submission assigns the vehicle to one order, assigns a unique order number, snapshots its selling price, salesperson, sales organization, and physical location, converts the reservation, invalidates the code, and closes all remaining Waiting entries for the VIN atomically. The vehicle is removed from available-for-sale inventory. |
| BR-011 | Order cancellation is not supported in the MVP. |
| BR-012 | Only an eligible internal user may join a VIN currently Reserved by another user under an unexpired Active reservation. Available, Blocked, Order Assigned, and self-reserved VINs do not admit entries. A user cannot have duplicate Waiting entries for a VIN. Users may withdraw their own Waiting entries. Waitlist entries have no independent validity period. |
| BR-013 | Reservation creation validates vehicle availability, the user's Active reservation limit, combined resource quota, and user/VIN cooldown. Concurrent operations must not create multiple locks per vehicle or user, exceed quotas, or sell a VIN more than once. A failed direct reservation does not automatically join a queue. |
| BR-014 | Internal inventory visibility and vehicle actions follow BR-018. All internal users follow the same reservation rules. Only owners may release their reservations, retrieve their codes, or withdraw their entries. Regional BA additionally has regional record access and secondary monitoring, analysis, and export capabilities. Permissions are enforced on the backend. |
| BR-015 | Vehicle base sale eligibility, Active reservations, and orders determine availability. Master data and final prices are supplied by simulated upstream seed data, not user editing. Cross-city sales leave physical location unchanged. |
| BR-016 | Retain ended reservations, waitlist entries, and orders, and audit core reservation, expiry, release, queue, allocation, and order events with time, actor, object, outcome, and necessary reasons. Demo scenario reset is the explicit exception to retaining the current scenario's history. |
| BR-017 | All time-dependent backend rules use one clock. Demo mode can advance time and reset a preset data scenario. Process all intervening expiry and allocation events chronologically, including newly created reservations that expire during the jump. At the same instant, end all due reservations first, then allocate in deterministic order. Reset time only together with scenario data; ordinary business mode rejects time-control and scenario-reset requests. Backend configuration enables isolated local Demo Mode, where all simulated roles may use this global tool independently of business-role permissions. Account or role switching changes neither the clock nor business data. |
| BR-018 | Each vehicle has a seed-controlled sharing scope: Local or Regional. A Sales Consultant may view details, reserve, and queue for Local inventory in their own city and Regional inventory anywhere within the single region. Regional BA may access all regional inventory but follows the same reservation limits. Enforce visibility and action eligibility on the backend; a filter or direct VIN request cannot widen access. Sharing scope does not change physical location. Runtime scope editing is outside the MVP. |

## 4. Roles and Permissions

| Role | Permissions |
| --- | --- |
| Sales Consultant | Query Regional inventory and own-city Local inventory; reserve within that scope; join or withdraw from queues; retrieve own reservation codes; release own reservations; view own business records. |
| Regional BA | Access all inventory in the region with the same reservation limits; additionally query regional business records and use secondary monitoring, basic analytics, and export. Regional record visibility does not grant another user's usable order code or authority to release their reservation. |
| Customer | Use the separate portal with a preset account and a valid code to view the associated vehicle and submit a simulated order; view own order confirmations and history. No internal reservation or regional-record permissions. |

The personal reservation page shows the current reservation, remaining time, order code, and release action; the personal queue page shows current positions, historical outcomes, and skip reasons. Demo Clock is a global demonstration/test tool, not a business-role privilege; in isolated local Demo Mode all simulated roles may operate it.

Demo account navigation keeps **Switch account** and removes redundant **Sign out** actions. Switching identity preserves the shared clock and all business data.

Preset accounts satisfy the registered-account requirement; full identity management is outside scope. No internal role can arbitrarily change availability or prices.

## 5. Confirmed Design Rationale and Trade-offs

| Decision | Rationale and Accepted Trade-off |
| --- | --- |
| Individual cooldown without store-level cooldown (BR-004, BR-005) | Reduces repeated individual occupation while preserving store coordination. The risk of colleagues taking turns reserving the same VIN is accepted. |
| Close temporarily ineligible waitlist entries (BR-006) | Reduces complexity and improves utilization, at the cost of the user's existing queue position. |
| No independent waitlist expiry (BR-012) | Avoids an additional timer and policy. A Waiting entry occupies a resource until promotion, withdrawal, skipping, or closure on sale. |
| Shared reservation and code lifecycle (BR-008) | Gives one clear expiry boundary and avoids post-reservation protection in the MVP. |
| Exclude order cancellation (BR-011) | Future cancellation must evaluate resale eligibility rather than automatically return a vehicle to inventory. |
| Derived availability (BR-015) | Avoids conflicting stored inventory and transaction states; queries require consistent clock and transaction handling. |

## 6. Future Enhancements — Outside the MVP

These are deferred possibilities, not committed requirements or a development plan:

- Retain temporarily ineligible users' original waitlist positions and dynamically revalidate eligibility.
- Introduce order cancellation with a review of vehicle resale eligibility rather than automatic restoration to available inventory.
- Customer-linked reservations.
- Store-level resource allocation controls.
- Organization-level data access permissions beyond the confirmed Local/Regional sharing policy (BR-018).
- Vehicle condition records.
- Cross-city vehicle transfers.
- Advanced inventory analytics.
- Runtime inventory sharing-scope changes by users; Local/Regional is seed-controlled in the MVP.
- **Fixed waitlist validity period**, for example two hours: reduces stale demand but may remove legitimate waiting users and requires expiry handling and quota release.
- **End-of-business-day waitlist expiration**: clears daily queues but requires a business timezone, closing time, calendar, and treatment of near-closing entries.
- **Customer Order Protection Window**: allow the customer order QR code to have an independent expiry. If the sales reservation expires while its code is valid, keep the vehicle exclusively protected, allow customer ordering, and neither release the vehicle nor process its queue. Release and allocate only when protection ends without a sale. Further decisions are needed on repeated QR-code generation, maximum protection duration, customer binding, reservation quotas, and effective cooldown start. This may delay waiting users and requires a lifecycle beyond the MVP's shared reservation/code expiry.

## 7. Technical and Data Context

Use a lightweight modular monolithic web application: Python, Flask, Jinja, Bootstrap, JavaScript, SQLite, SQLAlchemy, and Pytest. Central definitions hold the 30-minute reservation duration, 24-hour cooldown, and three-resource limit; no configuration UI is included. Simulated seed data must support ordinary demonstrations and repeatable controlled scenarios.

CTR-001 technical isolation uses confirmed option B: Demo remains the default and preserves `instance/inventory.sqlite`; Ordinary uses a separate database. A persistent mode identity prevents either mode from opening the other's data, including explicit path overrides. Legacy Demo data is upgraded without reseeding/reset or time changes. No mode-switching UI or business-policy change is introduced. CTR-002 makes explicit CLI reset atomic like the HTTP reset, retaining mandatory verified backup and rollback on reseeding failure. CTR-003 explicitly closes all backup connections on success and exceptions. These repairs do not implement any deferred CR.

## 8. Increment 01 - Accepted Inventory Foundation (Historical Scope)

Increment 01 implements the core relational schema, repeatable simulated seed data, preset account entry points with backend role checks, internal inventory queries/details and combined filters, calculated option totals, and derived availability. The customer entry is separate and has no ordering action in this increment.

Seed examples cover Available, Reserved, Order Assigned, and Blocked using a single fixed backend demonstration/test time so example reservations remain valid. Application startup must preserve existing SQLite data; initialization is an explicit separate operation. The shared fixed time is infrastructure for this increment, not an implemented Demo Clock control.

Reservation/queue actions, customer order submission, clock advancement/reset interfaces, full expiry/allocation processing, and regional analytics are not implemented in this increment. Requirements above describe the target MVP, not completed features. No unresolved policy decision remains from the prior queue-admission and demo-authorization questions.

The accepted Increment 01 baseline confirms that customers cannot access internal inventory, restarting preserves existing data, and manual data modification is outside that increment. These are expected behaviors, not defects. Its all-region internal visibility is superseded by CR-002 for Increment 02.

## 9. Increment 02 - Accepted Reservation Foundation (Historical Scope)

This increment adds database-backed direct reservations, owner release, request-time expiry settlement, cooldown enforcement from retained history, shared backend visibility/action authorization, and My Reservation. A successful reservation generates a unique code; customer code validation and order submission remain deferred. Apply CR-002 (sharing scope) and CR-004 (account navigation); the [Change Log](change-log.md) records requests and acceptance evidence.

Keep the demo clock fixed and shared. On relevant requests, settle due Active reservations as Expired with `ended_at = expires_at`, including when processing occurs later. There is no background scheduler or time-advancement interface. Release before expiry records the actual release time; requests at/after expiry cannot rewrite that end as a release. The target MVP's FIFO rules remain specified, but queue admission/promotion, customer ordering, clock controls, regional analytics, dynamic facets, and palette redesign are outside Increment 02.

For Increment 02 only, preserve existing Waiting entries and reject a new direct reservation for any VIN that still has a Waiting entry, with a clear explanation that waitlist processing is not enabled. Release and expiry still record their normal terminal states and effective end times. This temporary delivery guard neither promotes nor modifies Waiting entries and introduces no additional vehicle availability state: an otherwise Available VIN may remain ineligible for direct reservation under this guard. The confirmed FIFO policy (BR-006) is unchanged and will govern allocation when that workflow is implemented.

Increment 02 functional acceptance passed. Its temporary queue guard is a historical delivery safeguard; acceptance of its replacement is assessed with the complete FIFO allocation workflow in Increment 03.

## 10. Increment 03 - Accepted Waitlist and Demo Clock (Historical Scope)

Implement queue admission and owner withdrawal, personal queue positions and history, FIFO allocation on release/expiry, and revalidation of scope, reservation limit, quota, and cooldown. A user holding an Active reservation may join another vehicle's queue, provided Active + Waiting after admission does not exceed three. The user's own reserved VIN cannot be waitlisted. Promotion revalidates the one-Active limit: a user still holding another reservation is skipped and the entry closed as Skipped with a recorded reason. Promotion converts an existing Waiting resource into a reservation, so three Waiting entries do not prevent an otherwise eligible promotion. Preserve skipped records and their reasons.

Replace the Increment 02 guard with serialized queue allocation before competing direct acquisition. A retained Waiting queue whose prior reservation already ended is reconciled at the current settlement instant before a direct reservation can take its VIN. Ordinary expiry is still allocated at its scheduled effective time. No new queue expiry, availability state, or preferential acquisition rule is introduced.

Provide the shared Demo Clock to every signed-in simulated role in isolated local Demo Mode. Support preset forward increments and exact target instants for boundary testing. Process every intervening expiry and promotion, ending all reservations at a shared expiry instant before allocating by ascending VIN and FIFO entry order. Persist the shared time across account switches and application restarts. Ordinary mode rejects demo controls and uses the same event-settlement rules with real time.

Scenario reset requires explicit confirmation and atomically restores the selected General or Controlled dataset and its initial clock. Normal startup and schema upgrade preserve existing business records. Keep both datasets available and retain controlled test fixtures. Customer ordering, regional analytics, dynamic facets, palette changes, and CR-006 account-selection changes are outside this increment.

The user confirmed that all six manual functional acceptance groups, A through F, passed for Increment 03, including acceptance of the complete allocation workflow that replaces the temporary Increment 02 queue guard. This records the supplied sign-off without inferring additional group-level test details.

## 11. Increment 04 - Customer Order Portal

Deliver the separate preset-customer portal, code validation and vehicle/price preview, final transactional revalidation and order conversion, a unique order-number confirmation, and the customer's own order history. Apply BR-008 through BR-011 without extending the reservation/code lifecycle. Preserve the reservation owner, sales organization, vehicle location, price, and order time as historical order facts. Order creation, reservation conversion, code invalidation, remaining queue closure, and successful audit events commit together or roll back together.

Use the existing shared clock and serialized transaction mechanism to resolve expiry, release, and competing submissions. Preserve current business records and both seed scenarios; no database reset is part of this increment. Payment, cancellation, independent code protection, regional analytics, and the unimplemented portions of CR-001 through CR-008 remain outside scope.

Final project delivery must include a reproducible demonstration script based on deterministic account identifiers, VINs, and initial business states. Record this delivery requirement now; authoring that script is outside Increment 04.

Increment 04 user manual acceptance: A, B, C, E, and F passed. D confirms rejection when validating an expired code; submission from a page opened before expiry remains pending user manual verification. The [Change Log](change-log.md) and [Core Transaction Review](core-transaction-review.md) distinguish that sign-off from automated review evidence. This record changes no business rule or delivery scope.


## 12. Increment 05 - Regional BA & Analytics

Deliver secondary regional oversight without changing BR-001-BR-018. Regional BA can view an entity-based operational overview, all active reservations and complete waiting queues, retained reservation/queue/order/audit histories, and CSV exports of regional inventory and core records. Backend role checks protect every report and export; consultants and customers cannot query regional reports.

CR-007 is implemented: an internal user with access to a VIN sees its current reservation holder and organization, remaining time, waiting count and their own queue position on vehicle details. Regional BA additionally sees queue membership/order and transaction history/reasons. No view or export discloses reservation codes, grants forced release, or permits queue adjustment.

Metrics use the unified clock and business entities, with explicit definitions in the Functional Specification. CR-010 supersedes the original occupancy metric: Reservation Rate = Reserved / (Available + Reserved), with a separate total-vehicle count and no duplicate Active Reservations card. Conversion and promotion rates exclude still-active records; zero denominators show N/A. Cross-city orders use captured sales-organization and vehicle-location references; Same-city, Cross-city, Regional-level and Unclassified form four mutually exclusive, exhaustive categories. Regional-level and Unclassified are excluded from the known-city ratio. Filters for physical city, model/variant, option amounts and stock age apply only to inventory structure. UTC display is retained.

No new schema, reset, transaction-policy change, external BI integration, overall redesign, or other pending CR is included. Historical increment boundaries above remain acceptance records, not current feature limitations.

## 13. Increment 06 - UI Refinement & Enhancements

Implement CR-001 dynamic inventory facets, CR-003 warm-orange compact enterprise styling, CR-006 city-grouped sales-account selection, CR-008 optional web-reset backup, CR-009 customer vehicle presentation, and CR-010 through CR-012 below. Recheck CR-004: retain one Switch account navigation entry and no redundant Sign out. Business-state semantic colors, UTC timestamps, order-number format, all accounts and transaction rules remain unchanged.

Inventory Explorer is visually separate from fixed region-wide KPIs. It defaults to Available + Reserved; purpose/status filters allow individual states or all vehicles. Stock-age bands are 0-30, 31-90, 91-180, 181-365, 366+ UTC calendar days. CR-012 limits assigned-order summaries to Regional BA or the recorded salesperson, and still requires existing VIN visibility. It does not grant other consultants full order information or customer details.

Web reset defaults to General (120 vehicles), places Controlled under Advanced options and leaves optional verified backup unchecked. Confirmation, mode isolation, generation/CSRF checks and atomic rollback remain mandatory. CLI reset continues requiring a verified backup; no current database reset is part of this delivery.

### Future extension and final demonstration requirements

**CRM Integration & Lead-based Order Attribution** is a priority future extension and interview discussion topic. Distinguish the lead owner (relationship/opportunity responsibility), vehicle reservation holder (temporary inventory occupation) and order owner (commercial attribution). The current MVP attributes orders to the reservation holder and snapshots that holder's organization; it has no lead entity, independent attribution workflow or CRM integration. Future changes must explicitly resolve attribution, handover, permissions and audit policy rather than silently equating these three roles.

Final delivery must retain deterministic demo scenarios with named accounts, VINs and initial business states, plus both Chinese and English demonstration scripts. These scripts and CRM implementation are not included in Increment 06.

## Increment 07 - Final UX and Delivery Readiness

Existing business rules, metric definitions and deferred enhancements remain unchanged. The application uses lighter orange accents, semantic availability colors, compact layouts and a distinct active navigation tab. Inventory uses page-level vertical scrolling, retaining contained horizontal table scrolling on narrow screens.

Filter selections are drafts until Apply filters / Analyze inventory is submitted; inventory facet options can update immediately without replacing applied results or the URL. Explorer adds Vehicle Purpose to its five existing analyses and targets results after submission.

Sales Consultants have a read-only My Sales Orders view of orders whose recorded salesperson is the current user. This is personal transaction history, not inventory authorization: retained owned orders remain accessible independently of current vehicle sharing scope. It does not grant access to other sales orders, customer accounts, order codes, BA exports or additional actions. Existing customer My Orders and BA reporting remain unchanged.
