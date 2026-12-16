# Change Log

## Public repository preparation — 2026-12-15

Removed machine-specific absolute archive paths from README and the three history/review documents while retaining original acceptance facts, counts, hashes and findings. README now leads with source checkout, dependency installation, explicit General initialization and application startup, and distinguishes the public source repository from local database-bearing delivery ZIPs. Expanded .gitignore for databases and sidecars/backups, ZIPs, common virtual environments/caches and private configuration at any directory depth. Third-party licensing is retained; no project license was added.

Verified an isolated source copy with no existing database or copied virtual environment. A newly created Python 3.13 virtual environment installed requirements successfully (Flask 3.1.3, SQLAlchemy 2.0.59, Pytest 9.2.0); pip check reported no broken requirements. The initial sandbox environment/installation restrictions were resolved with approved execution. The CLI created General from code: 120 vehicles, 32 internal users, 50 customers, 21 organizations, 3 models, 9 variants, 30 reservations, 23 waitlist records and 5 orders. SQLite integrity returned ok with no foreign-key violations.

Two real localhost Flask process starts served account selection, BA inventory, Regional Overview and the stylesheet successfully (HTTP 200); both temporary servers were stopped. Repeat initialization without reset and server restart preserved all initialized records. The complete copied test suite passed **263 tests in 27.91s**. This validates Windows/Python 3.13; no new Linux/macOS or browser-layout verification is claimed. Checked 16 exclusion and four retention examples against ignore patterns without creating a Git repository; all 31 relative documentation links resolve and no machine-specific absolute path remains in README/docs.

The working business database and all 39 application files (including final theme B and the Bootstrap license) matched their pre-work hashes. No business logic, schema, fixture, UI color or existing database was changed. No Git initialization, commit, push or new delivery ZIP was performed. Deterministic demonstration scripts, Technical Walkthrough and illustrated README remain separate outstanding work.

## Final approved theme B — 2026-12-15

Applied the selected B preview globally through app.css: primary #F28C28, hover #E67E22, pressed #D97318, light background #FFF5E9, section tint #FFEBD6 and decorative border #F6C48D. Buttons and Switch account retain stronger orange borders; dark text, semantic status colors, layout, content and interactions remain unchanged. Earlier palette entries below are historical.

Chromium checks at 1440px/390px confirmed the final account and regional pages match the approved preview's element dimensions and computed colors. Twelve normal/hover/actual pressed button checks passed: primary normal 6.27:1, hover 5.40:1, pressed 5.33:1; outline normal 7.34:1 with the same hover/pressed ratios. FIR-001 remains resolved. Full regression: **263 passed in 39.91s** using `.venv/Scripts/python.exe -B -m pytest tests -q -p no:cacheprovider` with approved temporary-directory access.

Removed 33 verified trial files under design/theme-candidates (A/B/C overlay files, static previews, comparison gallery, screenshots and temporary evidence); no runtime theme-switching mechanism had been introduced. Only the accepted theme is integrated. README and current design/review descriptions now identify B without rewriting historical acceptance evidence. Formal delivery remains releases/inventory_final_delivery.zip, rebuilt with a consistent current snapshot and verified file manifest. No backend, business rule, seed, schema or test changes. Deterministic bilingual demo scripts and Technical Walkthrough remain pending.

## Delivery status and historical context — 2026-12-15

Preserved all source, third-party license, tests (including the browser page-function), six documents, local virtual environment and current business database. No logic, seed, schema or policy changes. Confirmed final #F7A66E palette already implemented; no CSS change needed. Prior Chromium checks: 12 button states at desktop/mobile widths, minimum contrast 6.57:1.

Archived 117 historical files in a private local archive outside the repository, grouped by increment, final review, business backups and dated browser evidence. The local archive manifest records original paths, destinations and hashes. Both redundant extracted trees matched all 72 non-cache files of the retained review ZIP. Removed those trees and explicitly checked temporary databases/caches. Reorganized README and marked historical document sections without rewriting acceptance facts; updated ignore rules.

Current release: `releases/inventory_final_delivery.zip`. Deterministic account/VIN/state scenarios, Chinese/English demonstration scripts and Technical Walkthrough remain **pending**.

Housekeeping verification: `.venv/Scripts/python.exe -B -m pytest tests -q -p no:cacheprovider` passed **263 tests in 38.31s**. The first sandbox run had temporary-directory permission errors (24 passed, 239 setup errors); the same full suite passed with approved execution. Checked 31 relative documentation links with no missing targets. Read-only SQLite integrity check returned `ok`, foreign-key check returned no violations, and all 14 tables were unchanged: 120 vehicles, 30 reservations, 23 waitlist entries, 5 orders and 84 audit events. Logical SHA-256 (ordered table rows encoded as JSON): `ae01182bd4747f042f57ede0db589fe117b287f9a0ce6080d91b0c679b5b2d0c`; unchanged database file SHA-256: `08ec1046c2af8cc37bfd67152d7919fd28d0201824788d8b8542e1cefd41120f`. Hash methods differ from earlier review evidence and are not compared across methods. Release manifest and package metadata record the snapshot and file hashes. No new browser run or independent transaction audit is claimed; a read-only explorer checked documentation/reference consistency, and the primary agent performed cleanup and regression verification.

## Final Delivery Corrections - 2026-12-14

FIR-001 and FIR-002 are fixed: both orange button variants now use pressed text #24170C on #BC7335 (Chromium-verified 4.69:1), and the README introduction accurately describes final Increment 07 and the fictional local-demo scope. The approved accent, backgrounds and status colors are retained. FIR-003 through FIR-005 remain documented known limitations; no extra refactor or functionality was added.

Full canonical test suite: `.venv/Scripts/python.exe -m pytest tests -q -p no:cacheprovider` -> **263 passed in 28.74s**. Explicit `tests` avoids collecting old review staging copies. The new `inventory_final_delivery.zip` includes only deliverable source/tests/docs/dependencies/static assets and a consistent current database snapshot, with a hash manifest. Current business data, initialization scenarios, transaction rules and frozen scope are preserved.

This log records confirmed requests and delivery scope. It is not a schedule for deferred work. See the [Business Requirements](business-requirements.md), [Functional Specification](functional-specification.md), and [Data Model](data-model.md) for the authoritative rules.

## Accepted Increment 01 Baseline

- Customer accounts cannot access internal inventory, as required by the separate entry scope.
- Restarting the application preserves existing database data.
- Manual data modification is outside Increment 01; its absence is not a defect.

## Change Requests

| ID | Request | Business reason | Priority | Status |
| --- | --- | --- | --- | --- |
| CR-001 | Dynamic faceted inventory filtering. | Help users narrow inventory using mutually relevant filter choices. | High; Increment 06. | Implemented in Increment 06: scope-safe dynamic facets, zero-match disabled choices, retained current selections and no-JavaScript fallback. |
| CR-002 | Inventory sharing scope: seed-controlled Local/Regional. Consultants access own-city Local and region-wide Regional vehicles; BA accesses all regional stock under unchanged reservation limits. Enforce query/detail/action permissions on the backend. | Represent local stock protection while enabling intentional cross-city sharing. | High; Increment 02. | Implemented and verified in Increment 02; BR-018 and FR-INV-006. Runtime scope editing is outside MVP. |
| CR-003 | Refine the visual tone toward a warmer, sales-oriented palette. | Better suit the sales workspace's visual tone. | High; Increment 06. | Implemented in Increment 06: compact warm-orange enterprise theme; business status colors retained. |
| CR-004 | Simplify account navigation by removing redundant account actions: retain Switch account and remove Sign out. | Make simulated identity switching clear and avoid redundant navigation. | High; Increment 06. | Implemented in Increment 02; rechecked in Increment 06: one Switch account entry, no redundant Sign out. |
| CR-005 | Expanded Demo Dataset: independent, repeatable General Demo Dataset alongside the unchanged controlled fixture; explicit dataset selection and verified backup before replacement. | Demonstrate meaningful city visibility differences, inventory variety, and reservation scenarios at a realistic demo scale. | High; current demo-data improvement. | Implemented and verified. No business-policy, UI, or module-scope changes. |
| CR-006 | Simplified Demo Account Selection: retain all simulated accounts; group sales accounts by city, show two sales accounts per city by default, and reveal remaining sales accounts through expansion. | Reduce account-selection effort with the expanded dataset while retaining complete scenario coverage. | High; Increment 06. | Implemented in Increment 06: city groups show two sales accounts initially; native expansion retains every remaining account. |
| CR-007 | Reservation & Queue Visibility: consultants with vehicle access can see its current reservation holder, store, remaining time, and waiting count; Regional BA additionally sees complete queue membership/order, reservation and queue history, and processing reasons. No access to another user's order code, forced release, or queue adjustment. | Improve sales coordination and regional understanding of inventory occupation without broadening action authority. | High; Increment 05. | Implemented in Increment 05: authorized VIN summary, BA queue monitor and history. Codes and owner-only actions remain protected. |
| CR-008 | Simplified Scenario Reset: default to the 120-vehicle General Demo Dataset, place Controlled Dataset selection in advanced options, make database backup optional, and retain explicit confirmation. | Make routine demonstrations easier while retaining controlled test scenarios and intentional reset. | High; Increment 06. | Implemented in Increment 06 for web reset: General default, Controlled advanced, backup optional/default off. CLI mandatory backup and transaction safeguards unchanged. |
| CR-009 | Customer Portal Usability Refinement: refine vehicle-information presentation and customer-facing wording; retain the existing order-number format and UTC time display. | Make vehicle review and customer ordering easier to understand without changing transaction policy. | High; Increment 06. | Implemented in Increment 06: configuration in customer order confirmation/history and clearer wording; order numbers and UTC unchanged. |
| CR-010 | KPI Definition & Presentation: Reservation Rate, explicit total, no duplicate active card, four order-city classes. | Clarify the available-stock denominator and remove duplicate or ambiguous displays. | High; Increment 06. | Implemented; conversion/promotion logic unchanged. |
| CR-011 | Inventory Explorer Refinement: distinct filterable section, purpose/status filters, Available + Reserved default and revised age bands. | Separate fixed regional outcomes from focused inventory analysis and reduce whitespace. | High; Increment 06. | Implemented; all prior analysis dimensions retained. |
| CR-012 | Contextual Vehicle Details: status-dependent information and restricted assigned-order summary. | Show relevant sales context without disclosing another user's full order or code. | High; Increment 06. | Implemented; VIN scope plus BA-or-recorded-salesperson gate. |

## CR-005 Dataset Contract

`init-db --dataset general` initializes an empty database; `init-db --dataset general --reset` explicitly replaces existing demo data after a verified, uniquely named SQLite backup. Failure to back up aborts replacement. Normal startup never initializes or resets data. Selecting another dataset without `--reset` preserves an existing database. The default `controlled` scenario and all original automated-test fixtures remain unchanged.

General contains one region, five cities, ten stores, five warehouses, thirty sales consultants, two BAs, fifty customers, three models, nine variants, and 120 vehicles. Local/Regional counts are 72/48. City totals are Shanghai 32, Hangzhou 28, Nanjing 24, Suzhou 20, Ningbo 16; their Local counts are 20, 17, 14, 12, 9. Consultants see their own Local VINs plus the same 48 Regional VINs, yielding 68, 65, 62, 60, 57 visible vehicles respectively. Both BAs see all 120. Exact VIN ranges, demo accounts, and reproducible reservation/cooldown/queue scenarios are documented in README.

At CR-005 delivery both datasets used the fixed backend clock. General provides all four derived availability states, all three purposes, option-price variation, order snapshots, valid reservation history, and retained Waiting entries. CR-005 itself did not implement queue processing, customer ordering, or clock controls. Increment 03 adds queue processing and a persisted, advanceable Demo Clock while preserving both datasets. CR-001 and CR-003 remain deferred.

CR-005 verification: full regression completed with 90 passing tests (the original 81 plus 9 new dataset/initialization tests). All thirty sales accounts' exact VIN sets and both BA accounts were checked. SQLite integrity and foreign-key checks passed. The current demo database was replaced only after a verified backup; its pre-replacement logical snapshot hash matches the backup, preserving all prior records. The installed General database was separately checked for 120 vehicles, a 72/48 scope split, visibility counts above, and availability counts of 91 Available, 10 Reserved, 5 Order Assigned, and 14 Blocked. Startup remains independent of data initialization.

## Increment 02 Scope (Accepted Historical Baseline)

Add direct reservation, unique code generation, owner release, request-time expiry settlement, historical cooldown checks, shared backend authorization, and My Reservation with actual database persistence. Preserve existing requirement IDs and target MVP FIFO rules. Queue actions/allocation, customer ordering, clock controls, analytics, dynamic facets, and palette refinement are not part of this increment. Expiry ends at its scheduled time even when settled on a later request; no background scheduler is included and demo time remains frozen.

Implementation and test evidence are reported separately; this log does not claim unrun acceptance tests or completed deferred functionality.

CR-002 compatibility: explicit `init-db` upgrades existing data to the new schema and marks legacy VINs Regional, retaining prior sharing semantics and transaction history. Normal startup does not migrate or seed. Fresh fixtures include Shanghai Local VIN DEMO0000000000001 and Hangzhou Local VIN DEMO0000000000005; all other preset VINs are Regional.

Confirmed Increment 02 transition policy: retain Waiting entries and reject direct reservation of a VIN with any Waiting entry, explaining that waitlist processing is not enabled (FR-RES-006, AC-024). Release/expiry still persist their correct history. Do not promote or modify queue entries, or introduce another availability state. This temporary guard did not alter the FIFO business policy and is superseded by Increment 03 automatic allocation.

## Increment 02 Verification

- Automated regression: `python -m pytest -q` completed with 81 passing tests. Coverage includes reservation/release, exact expiry and cooldown boundaries, concurrent VIN/user attempts, transaction rollback, scope authorization, queue preservation, and legacy database migration.
- Existing database migration was compared against a backup across all 12 tables: prior columns and records were preserved; legacy vehicles received Regional scope.
- Browser checks on an isolated SQLite scenario verified reservation/code display, release/history, cooldown rejection, local scope filtering, BA visibility, customer denial, and the retained-queue guard. Desktop and mobile layouts were inspected.
- Queue allocation, customer ordering, and Demo Clock controls were unimplemented at Increment 02 acceptance, as specified.

## Increment 03 - Waitlist and Demo Clock

Increment 02 functional acceptance passed. The temporary queue protection mechanism remains part of its historical evidence; verify its replacement with full automatic allocation in Increment 03 rather than retain it as a permanent business rule.

Delivery scope: queue admission and owner withdrawal, personal positions and history, FIFO allocation after expiry/release, eligibility revalidation and recorded skip reasons, quota conversion, and shared persistent Demo Clock controls. All signed-in simulated roles can advance time or explicitly confirm a scenario reset in isolated local Demo Mode. Ordinary mode denies these interfaces and performs chronological settlement on relevant business requests. Multi-event advancement, simultaneous expiry, atomic rollback, and backend scope/ownership checks form the acceptance boundary (FR-WLT-001–FR-WLT-006, FR-CLK-001–FR-CLK-005, AC-025–AC-030).

Compatibility: preserve existing business records during the explicit additive schema upgrade, including queues retained by Increment 02. Reconcile such a queue at the current settlement instant before direct acquisition of a now-unreserved VIN. Keep General and Controlled presets; normal startup never resets data. A Demo Clock HTTP scenario reset requires explicit, current-generation confirmation and a verified backup before transactional replacement of data and time.

Confirmed queue-admission clarification: holding an Active reservation permits joining other VIN queues within the combined three-resource limit. Promotion independently rechecks the one-Active limit and closes ineligible entries as Skipped with reasons (FR-WLT-001, AC-026).

Deferred: customer order submission, regional analytics, dynamic facets (CR-001), visual palette refinement (CR-003), and simplified account selection (CR-006). No confirmed business policy is changed.

### Increment 03 Developer Verification - 2026-12-10

- `.venv/Scripts/python.exe -m pytest -q`: **131 passed**. Includes concurrent joins with and without an existing reservation, resource conversion, FIFO ties and eligibility skips, exact expiry/cooldown boundaries, repeated allocations across a jump, simultaneous expiry, rollback, shared time, reset authorization, and additive upgrades for both datasets.
- Independent read-only review identified a far-future cooldown overflow; fixed and regression-tested. Browser testing identified native datetime-input rejection of microseconds; the exact UTC target now uses a validated text input, successfully tested with six fractional digits.
- Chromium checks on an isolated Controlled SQLite database exercised active-reservation queue admission, release/promotion, simultaneous expiry then promotion, Customer clock control, microsecond targets, invalid input, withdrawal/history, and explicitly confirmed reset. Inspected 1440px desktop and 390px mobile layouts, keyboard focus, and reduced-motion behavior. No Safari/Firefox validation is claimed.
- Backed up the current General database before additive clock initialization. All records in its 12 business tables remained identical, including 120 vehicles, 31 reservations, 23 waitlist entries, five orders, and 87 audit events; SQLite integrity and foreign-key checks passed. No reset of the current database was performed.
- These development checks are separate from the subsequent user acceptance sign-off recorded below.

### Increment 03 Manual Functional Acceptance

The user confirmed that all six manual functional acceptance groups, **A through F**, passed. This accepts the complete waitlist and Demo Clock increment, including replacement of Increment 02's temporary queue protection by automatic allocation. No additional group-level test steps or results are inferred from that confirmation.

## Increment 04 - Customer Order Portal

Scope: preset-customer code entry and validation, vehicle configuration and final-price preview, final transactional revalidation, unique order-number confirmation, and customer-owned order history. Successful conversion atomically creates the order and snapshots, converts the reservation, invalidates its code, closes remaining Waiting entries, and records audit events. Use existing clock/transaction mechanisms and preserve all historical records and both dataset scenarios without resetting the populated database.

Acceptance focuses on valid orders, expiry boundaries, stale previews, invalid/released/used codes, duplicate and concurrent requests, order-versus-release/expiry races, rollback, queue closure, role/ownership enforcement, and retained history. FR-ORD-006 and AC-031 through AC-035 supplement the existing order requirements and acceptance criteria without renumbering them. Development verification is recorded only after execution; this scope entry does not claim Increment 04 manual acceptance.

Payment, cancellation, independent code protection, regional analytics, all still-unimplemented CR-001 through CR-008 enhancements, and overall UI redesign remain outside this increment. CR-007 and CR-008 are requirements records only.

### Increment 04 Developer Verification

- `.venv/Scripts/python.exe -m pytest -q`: **169 passed**. The 25 order-engine tests and 13 customer-portal tests cover successful conversion, code and time boundaries, stale previews, duplicates and competing customers, release/expiry races, snapshots, queue closure, rollback, CSRF, customer ownership, and retained records; prior inventory, reservation, waitlist, clock, and dataset tests also pass.
- Chromium checks on an isolated Controlled database verified code entry, invalid/used-code feedback, configuration and actual option prices, keyboard submission, confirmation refresh, own history, empty history, foreign-order 404, internal-role 403, queue closure, and expiry after opening a preview in another tab. Inspected entry, preview, confirmation, history, empty and error states at 1440px and 390px with reduced motion. Safari and Firefox were not tested.
- Independent read-only review found no concrete transaction or access-control defect and separately exercised rollback and HTTP ownership checks against an in-memory SQLite database.
- No schema, configuration, or preset dataset changes were needed. Compared all 13 populated database tables before and after implementation: every row remained identical, including 120 vehicles, 56 reservations, 31 waitlist entries, five orders, 183 audit events, and the persisted clock. SQLite integrity and foreign-key checks passed; the current database was not reset.
- These are developer checks; subsequent user functional acceptance is recorded separately below.

### Increment 04 Manual Functional Acceptance

The user confirmed that groups **A, B, C, E, and F passed**. For **D**, validation of a code after reservation expiry was verified to fail; submitting an already-open valid preview after expiry has **not yet completed user manual verification**. Do not mark D or the complete Increment 04 manual acceptance as passed. Developer tests and the separate review's stale-page checks do not replace that remaining manual verification.

### Core Transaction Review - 2026-12-11

The [Core Transaction Review](core-transaction-review.md) covers Increment 01–04 against the design documents, source, actual SQLite schema, and tests. A separate read-only agent reviewed customer transaction boundaries and the backup-resource finding; the primary agent reviewed the remaining paths and performed isolated verification.

- Full regression: **169 passed**. Additional isolated checks confirmed stale-page rejection at and after expiry, current-customer enforcement after account switching, order persistence after restart, and rollback/retry on a held writer lock.
- Findings: **0 Critical, 0 High, 2 Medium potential operational/configuration risks, and 1 Low confirmed resource-release defect**. Detailed evidence and recommendations are in the report; none were fixed in this review.
- Current business data, schema, application source, tests, and configuration were preserved. Only this review report and the requested project records were changed. CR-009 remains a candidate; no deferred enhancement was implemented.

### Final Delivery Record

Final project delivery must include a reproducible demonstration script based on deterministic account identifiers, VINs, and initial business states. The requirement is recorded now; the script is not authored in Increment 04.

## CTR-001–003 Targeted Repairs — 2026-12-11

All three review findings are fixed and regression-verified; the original review remains historical evidence. See [Core Transaction Review section 8](core-transaction-review.md#8-targeted-remediation--2026-12-11).

- CTR-001 uses confirmed option B: separate Demo/Ordinary default files plus a persistent, transactionally checked database-mode identity. Explicit paths cannot bypass isolation. Legacy Demo initialization adds the marker without changing records, time, or generation; no mode-switching UI was added.
- CTR-002 makes CLI reset atomic and reuses HTTP scenario replacement, preserving explicit intent and mandatory verified backup. Reseeding failure rolls back the original scenario instead of leaving an empty database.
- CTR-003 explicitly closes backup connections on success and exceptions.
- Full regression: **183 passed**. The current Demo database was backed up and migrated without reset; all original 13 tables remain row-for-row identical. Only the new technical mode table was added. Integrity and FK checks passed.
- Existing business fixtures, policies, pending manual acceptance, and deferred CR-001–009 scope are unchanged. Restart old application processes to activate the guard. No additional module or unrelated refactor was delivered.

## Increment 05 - Regional BA & Analytics - 2026-12-13

Implemented full-region entity-based metrics and inventory-structure analysis, active reservation/queue monitoring, retained transaction/audit queries, and filtered CSV export. CR-007 is implemented: authorized VIN summaries and BA queue/history visibility, with codes and owner-only actions protected. Other pending CRs remain deferred. Metric denominators, snapshot city classification, UTC time boundaries, and organization-filter meanings are documented in Functional Specification section 14.

- Backend: new `analytics.py` and `regional_history.py`; role-guarded routes and clock-consistent settlement in `routes.py`. No schema or core transaction service changes.
- UI: Regional Overview, Transaction Monitor, five History & Export views, and VIN reservation/queue summary. Reuse existing styles, with responsive tables and accessible labels; no overall redesign.
- Tests: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider` completed with **233 passed** (183 existing plus 50 reporting/integration tests). Covers metrics, zero denominators, captured city/price facts, clock settlement, filters, full queue positions, role/scope access, code redaction, history and CSV integrity.
- Two delegated workers implemented separate reporting modules/tests; the analytics worker also independently reviewed route guards and safe projections. Its extreme-time-input and monitor-order observations were resolved. Current business records were not used for write tests.
- Chromium verification used an isolated General database at 1440px and 390px with reduced motion: overview filtering, VIN monitor, five history types, CSV download, empty/invalid inputs, keyboard focus, and consultant access denial. No page-level horizontal overflow was detected; wide record tables scroll within their containers. Safari/Firefox were not tested.
- Existing `instance/inventory.sqlite`: all 14 tables retain the same logical SHA-256 before/after (`7327a5715fd404099c92418eea890a8bb074555b4ec2ab6563203a18739a3327`), including 120 vehicles, 61 reservations, 34 waitlist entries, seven orders and 205 audit events. Integrity check is `ok`; foreign-key check has no violations. No reset, migration or reseeding occurred.
- Reports materialize query results for the local demo scale and display timestamped snapshots refreshed by navigation/reload. No large-volume performance or cross-browser compatibility claim is made. Increment 05 manual acceptance is not yet recorded; Increment 04's pending manual stale-page case remains unchanged.


## Increment 05 - User Manual Acceptance and Metric Corrections

User-confirmed results: **B and C passed; D basically passed with refinement requests; E export and order-code protection passed; F confirmed ordinary sales directly accessing Regional Overview receive 403.** No result is inferred for unreported groups. Reserved and Active Reservations increasing together is expected: one newly active VIN reservation contributes to both counts; it was duplicate presentation, not duplicate resource allocation.

CR-010 replaces the original occupancy denominator and duplicate card; CR-011 addresses Explorer layout/filter scope; CR-012 adds contextual sold-vehicle details. These are confirmed refinements, not changes to reservation/order transaction policy.

## Increment 06 - UI Refinement & Enhancements

Delivered CR-001, CR-003, CR-006, CR-008, CR-009 and new CR-010/011/012; revalidated CR-004. Existing CR-002/005/007 remain implemented. All original accounts, datasets, schema and core transaction policies are retained. Web optional backup does not alter CLI backup requirements, reset confirmation, rollback or database-mode isolation.

CRM Integration & Lead-based Order Attribution is recorded as a priority future enhancement/interview topic, distinguishing lead owner, reservation holder and order owner. No CRM, lead entity or independent order-attribution workflow is implemented. Deterministic final scenarios and Chinese/English demonstration scripts remain required later deliverables.

Implementation is owned by the main agent. Three delegated workers stopped on tool-reported usage limits; only partial facet code was available and was inspected, completed and tested by the main agent. No completed independent Increment 06 review is claimed.


### Increment 06 Developer Verification - 2026-12-13

- Final full suite: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider` -> **251 passed** (26.41 seconds). Added 18 Increment 06 cases and updated existing analytics/reset expectations for the confirmed policy changes. CLI backup, clock mode isolation and core transaction regressions pass.
- Chromium at 1440px and 390px, reduced motion: inventory facets and rapid changes, invalid-filter recovery, Explorer status selection, account grouping/expansion, reserved/assigned VIN details, customer order configuration and web reset controls. All 16 captured route/viewport combinations returned 200 with no page-level horizontal overflow. Record tables retain contained horizontal scrolling. Screenshots were inspected for layout and readability; Safari/Firefox were not tested.
- In an isolated General database, confirmed reset without optional backup restored the General scenario and created no backup file. The current business database was not reset or used for write verification. GUI confirmation and advanced dataset selection were checked; service tests additionally cover backup-requested success/failure and rollback with/without backup.
- Current `instance/inventory.sqlite` all-table logical hash is unchanged before/after: `0c67b462ddab23df12b56be803723a895c22fad2adbe9b73e1a5d141b27a747c`. Preserved all 14 tables, including 120 vehicles, 62 reservations, 38 queue records, seven orders and 212 audit events. SQLite integrity is `ok` and foreign-key check has no violations.
- No known blocking issue remains from this scope. Facets and reporting target local demo volumes; large-volume performance and cross-browser behavior were not validated. Increment 06 manual acceptance remains for the user; no new manual sign-off or independent review is claimed.

## Increment 07 - Final UX Polish & Delivery Readiness - 2026-12-13

Implemented the latest manual-review refinements without changing core transaction rules, KPI formulas, schema, seeds or pending CRM/demonstration-script scope.

- Lighter orange action colors and warm surfaces; semantic status colors retained. Active navigation, including Switch account, has a bordered tab treatment. Compact spacing retained.
- Inventory uses page-level vertical scrolling with contained horizontal scrolling for complete narrow-screen tables.
- CR-001 interaction clarified: permission-scoped facet choices update immediately; draft and invalid-draft selections never replace applied results/URL. Apply filters commits the visible selection. Explorer retains Analyze inventory and targets its result anchor.
- CR-010/011 presentation refined: KPI cards align to equal height per row; dynamic conversion/promotion numbers are emphasized; Vehicle Purpose is the sixth filtered analysis. All three purposes remain present at zero; original five dimensions and regional formulas remain.
- New read-only Sales Consultant My Sales Orders shows only recorded salesperson ownership, with captured organization/price/time and read-only vehicle configuration. BA/customer access denied; customer My Orders and BA reports unchanged. No customer identities, order codes, export or editing actions added.
- Three design documents and README updated, preserving stable IDs and Future Enhancements. Added FR-UI-002, FR-ANA-006, FR-ORD-008 and AC-046 through AC-048.

### Verification and limits

- Full suite: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider` -> **263 passed in 28.10s**. Twelve added cases cover purpose reconciliation/filter independence, result targeting, sales ownership/role guards, forged filters, read-only behavior, captured organization and customer-history isolation.
- Executed `tests/browser_increment07.js` through Playwright against an isolated General database: Chromium 1440px/390px passed draft/apply consistency, invalid drafts, page scrolling, six analyses, result anchor and no page-level horizontal overflow. Screenshots inspected for overview and sales history at both widths. Sales owner/non-owner switching and active Switch account were also verified. Tables retain horizontal scrolling to expose all columns. Browser-reported 400s for intentionally invalid facet requests are expected, not script errors.
- Current business database retained all 14 tables, including 120 vehicles, 64 reservations, 38 queue records, eight orders and 216 audit events. Before/after logical SHA-256: `6dfe2fb8a8fb00eccefcb5db3dca5d557e680e784b3c4a6598f85404ffb46aab`. Integrity `ok`; no FK violations. No migration, reset or reseeding.
- Sales page and seven scoped tests were delegated to implementation worker `sales07`; the main agent reviewed the route/projection, integrated changes and ran full/browser verification. No separate independent security audit is claimed.
- No known blocking issue in this scope. Safari/Firefox and large-scale performance were not tested. No pagination added: the 120-vehicle local demo remains usable with one vertical page scroll. Automatic application was not adopted because explicit submission keeps the visible result state predictable and gives both buttons a meaningful action. Final deterministic scenarios and bilingual scripts remain later deliverables.

## Final Visual Adjustment and Feature Freeze - 2026-12-14

Increment 07 user manual acceptance: **A-D passed**. Group A requested two minor visual adjustments, now implemented: primary orange accent #D58A48 with coordinated darker hover/pressed colors and dark contrasting text; Switch account has a persistent border independent of the active page. Existing backgrounds, semantic availability colors, compact layout and active-page indication are preserved.

Functional scope is formally frozen. Final Integration Review is read-only after these visual changes and this acceptance record; findings are documented rather than fixed. No deferred CR, CRM, lead management, new transaction rule or unrelated refactor is authorized. Final deterministic scenarios and bilingual demonstration scripts remain tracked later deliverables, not part of this review.
