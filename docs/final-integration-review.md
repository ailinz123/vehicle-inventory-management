# Final Integration Review

## Delivery status and historical context — 2026-12-15

FIR-001/002 remain resolved; FIR-003/004/005 remain known limitations without further refactoring. The previous palette was #F7A66E (hover #EF975C, pressed #E78C4E). Prior Chromium component verification covered both button variants in default/hover/actual pressed states at desktop/mobile widths: 12 checks passed, minimum contrast 6.57:1. Earlier colors, 4.69:1 remediation results, counts and line references remain historical evidence. Theme B now supersedes it: #F28C28 primary, #E67E22 hover, #D97318 pressed, #FFF5E9 light background, #FFEBD6 section tint and #F6C48D borders. See the Change Log for separate final verification.

Historical ZIPs and evidence are retained in a private local archive outside the repository; its manifest maps original paths and hashes. The separately generated local delivery ZIP is excluded from the public repository. Deterministic bilingual scripts and Technical Walkthrough remain pending. Housekeeping is not a new independent integration review.

Housekeeping regression: **263 passed in 38.31s**, with temporary-directory sandbox permission failures resolved by approved execution. All 31 relative documentation links resolve. The current database's 14 tables and file hash are unchanged; integrity is `ok` and no foreign-key violations were found. Current snapshot has 120 vehicles, 30 reservations, 23 queue records, 5 orders and 84 audit events. This does not alter the original review's different historical snapshot. Exact fingerprints and packaging evidence are recorded in the Change Log and release metadata.

## Authorized Final Corrections - 2026-12-14

- **FIR-001 closed:** primary and outline-primary pressed text is now `#24170C` against the unchanged `#BC7335` background. Chromium verified the actual mouse-down computed colors with the project's UTF-8 Bootstrap and application styles. Both contrast ratios are **4.69:1**, exceeding 4.5:1 for ordinary text. Default/hover colors, the #D58A48 accent, semantic colors and layout are unchanged.
- **FIR-002 closed:** README opening now describes the final Increment 07 inventory, reservation/queue, customer orders, personal sales orders, regional analytics/history/export and Demo Clock scope, and clearly identifies the fictional local demonstration rather than production or SAP implementation.
- **FIR-003/004/005 retained:** reporting contention at larger scale, the external browser runner requirement and non-locked dependency resolution remain known limitations. No related refactor, dependency or configuration change was made.
- Regression: `.venv/Scripts/python.exe -m pytest tests -q -p no:cacheprovider` -> **263 passed in 28.74s**. An initial unscoped run found duplicate test-module names in previous review staging/extraction folders, not failing application assertions; explicitly targeting the complete canonical `tests` directory resolves collection. These temporary folders are excluded from the delivery ZIP.
- New formal package: `inventory_final_delivery.zip`, superseding the earlier review ZIP for delivery. Includes current source, tests, documentation, requirements, local static assets, a consistent current SQLite snapshot and a file-hash manifest. Excludes all old archives/backups, staging/extracted trees, browser databases, caches, virtual environments and sensitive configuration. No live database reset or seed change. Package metadata records snapshot preservation and integrity checks.
- This bounded correction was performed and verified by the primary agent; no new independent review is claimed.

Date: 2026-12-14. Scope: Increments 05-07 and their integration with the previously reviewed reservation, queue, order, clock and reset services. This is a review of an isolated local simulation, not production certification.

## 1. Decision and frozen baseline

No Critical, High or Medium finding was confirmed within the reviewed scope. The original review identified five Low findings. Following the authorized final corrections, FIR-001 and FIR-002 are closed; FIR-003 through FIR-005 remain known limitations. Core transaction regressions and reviewed authorization boundaries pass. This is not an unconditional accessibility, security or production-readiness sign-off. Sections 2-5 retain the original review evidence; the remediation record above supersedes their historical open statuses and package description.

Increment 07 manual acceptance **A-D passed**, with two minor Group A visual requests. Before the read-only review began, the primary accent was changed to **#D58A48**, with related hover/pressed treatments, and Switch account received a persistent border independent of active-page state. Backgrounds, semantic state colors, compact spacing and active navigation remain. Functional scope is formally frozen in the Change Log and Functional Specification. A pressed-state contrast shortfall was discovered during subsequent verification; it is recorded below, not repaired in the read-only phase.

No review finding was fixed. No core rule, schema, seed, configuration, dependency or test was changed during the review. The two visual source files changed before review were `inventory_app/static/app.css` and `inventory_app/templates/base.html`. Review/package artifacts are additional deliverables.

## 2. Findings

Current status: FIR-001 and FIR-002 are fixed and verified in the correction record above. The original observations and recommendations below remain historical evidence. FIR-003 through FIR-005 remain open known limitations.

Severity refers to this 120-vehicle local-demo scope. A potential risk is not a reproduced application defect.

| ID | Severity | Classification | Location and concrete evidence | Trigger and business impact | Recommendation; status |
| --- | --- | --- | --- | --- | --- |
| FIR-001 | Low | Confirmed visual defect | `inventory_app/static/app.css:225-226` uses pressed background `#BC7335` with text `#35200E`. Chromium mouse-down computed styles confirmed these values. Calculated text contrast is **4.14:1**, below the 4.5:1 normal-text target. Default `#D58A48` is 5.54:1; hover `#C77E3E` is 4.75:1. | While a primary or outline-primary button is pressed, its ordinary-sized label has insufficient target contrast. No transaction or permission impact; the requested contrast goal is not fully met for this state. | In a separately authorized change, darken pressed text or lighten pressed background and verify all interaction states. **Open; not fixed.** |
| FIR-002 | Low | Confirmed documentation inconsistency | `README.md:3` introduces Increment 06 while later sections and the application document Increment 07. | A new reviewer can misidentify the delivered version. Installation commands still apply. | Reconcile the opening version description when documentation edits are next authorized. **Open; README not silently corrected during review.** |
| FIR-003 | Low | Potential scaling/contention risk | `routes.py:87-94` obtains `BEGIN IMMEDIATE` for settlement/read requests; reporting retains it until response handling commits. `analytics.py:82-86` and `regional_history.py:49-52,110,126` materialize collections; history pagination slices afterward at `routes.py:149-152`. Facet refreshes also call full inventory GET (`static/app.js:17`). | Long retained histories or concurrent report/export/facet requests may delay writes or cause lock retry responses. No failure reproduced at current demo scale. | Before expanding scale, measure query/lock duration and consider SQL aggregation/filtering plus shorter consistent reporting transactions. Do not remove settlement serialization casually. **Open risk, not a current rule defect.** |
| FIR-004 | Low | General testing/reproducibility improvement | `tests/browser_increment07.js:1-3` is an externally invoked Playwright page-function. `README.md:256` correctly states it is not a Pytest test; no repository browser runner/dependency setup is provided. | Running the full Python suite alone does not exercise actual async draft/apply behavior, DOM scrolling or browser layout. This review ran those separately; future reviewers need equivalent tooling. | Later add a supported browser runner and one documented invocation if repeated browser automation is required. **Suggestion only; no dependency installed.** |
| FIR-005 | Low | Potential environment-reproduction risk | `requirements.txt:1-3` uses compatible version ranges rather than an exact dependency lock, including indirect packages. | A future installation may resolve different patch/minor dependencies than those tested. A clean network install was not repeated; no present incompatibility was observed. | Keep the packaged observed dependency inventory as evidence; consider a reviewed lock/constraints workflow later. **Open risk; no project configuration change.** |

Critical: none identified. High: none identified. Medium: none identified. Low: five as listed. Existing limitations or untested failure modes are not evidence of hidden Critical/High defects.

## 3. Integration conclusions and evidence

### Analytics and inventory structure

Reviewed `analytics.py`, `inventory.py`, overview templates, Functional Specification sections 14-16 and related tests. Business entities, not audit-event counts, supply metrics. Reservation Rate uses Reserved/(Available+Reserved); conversion and promotion exclude Active/Waiting from ended denominators. Mean successful wait includes Promoted records only. Zero denominators render N/A. Order amounts use captured prices. Captured sales organization/location and the read-only organization ancestry yield four exhaustive, exclusive classes; only Same-city and Cross-city enter the cross-city rate.

All six Explorer analyses share the same filtered inventory; filters do not alter regional KPIs. Actual association option amounts, UTC calendar age boundaries and purpose zeros are retained. Reports are current settled snapshots, not historical state reconstruction.

On the copied working snapshot at **2026-12-11 15:36:00 UTC**: 120 vehicles = 95 Available + 3 Reserved + 8 Order Assigned + 14 Blocked; Reservation Rate 3/98 = 3.1%; eight orders total CNY 1,867,200.00; conversion 8/61 = 13.1%; promotion 18/34 = 52.9%; successful wait 33.0 minutes; Same-city 7, Cross-city 1, Regional-level 0, Unclassified 0, cross-city rate 12.5%. Independent SQL reconciled outcome counts and amount/mean with the displayed report.

An independent reviewer also used a fresh **in-memory General** scenario: 120 VINs (91/10/5/14), rate 10/101, five Same-city orders, six Explorer dimensions each totaling 101 under default scope. This was not the working database and is not claimed as its current state.

### Permissions, history, export and codes

`routes.py:97-178` guards all regional paths with internal identity plus Regional BA before query/settlement. `regional_history.py:19-23,84-95,160` projects allowlisted fields, redacts known reservation codes from free text, preserves historical records, escapes CSV content and neutralizes formula prefixes. The same filters feed history and exports; exports cover all matching rows while HTML pagination is limited to 50.

VIN summaries (`routes.py:190-216`) require inventory visibility first, then BA or recorded salesperson for captured order facts. My Sales Orders (`routes.py:312-323`) requires Sales Consultant and matches `salesperson_id` to the authenticated user; query parameters cannot widen ownership. It excludes customer identity and codes. Own retained sales history does not grant access to a currently inaccessible VIN detail. Customer My Orders remains separately customer-scoped. These distinctions match FR-INV-008 and FR-ORD-008.

### Facets and transaction boundaries

Facets and actual results use the same backend filtering logic and visibility predicate (`inventory.py:107-217`). Unselected zero-match choices are disabled; incompatible selected values remain clearable. Browser draft changes, including invalid inputs, update controls/feedback only; results and applied URL change on submission. Revision/abort protection rejects superseded responses.

New reads call existing chronological settlement; they do not introduce alternative reservation/order writes. Reservation limits, three-resource accounting, cooldown, FIFO, eligibility revalidation, promotion conversion, unique code generation and transactional orders remain in existing services. The full suite covers simultaneous expiry, continuous time jumps, queue conversion, double submissions, order/release/expiry races and injected rollback. No new core rule regression was observed.

**Previously opened order page after expiry:** `tests/test_customer_portal.py:78-100` previews a valid code, advances to expiry, then submits the original form and asserts 409 and no new order. This test passed in the full suite and independent subset. `orders.py:63-76` re-reads the clock, settles due events and revalidates within the writer transaction; `now >= expires_at` is rejected. This is automated evidence, not a new user manual sign-off for Increment 04 group D.

### Mode isolation, reset and backup

Clock access and services validate the persistent mode identity (`clock.py`, `database_mode.py`); explicit paths cannot mix Demo and Ordinary. HTTP controls require Demo Mode, valid actor/generation and CSRF; Ordinary controls fail closed. Web backup is optional/default off, but confirmed reset remains atomic. CLI reset still requires its verified backup and shared transaction replacement. Failure-injection tests preserve every prior row/time/generation. `database_backup.py:32-38` closes source and destination connections on success and exception. CTR-001 through CTR-003 regressions pass.

## 4. Verification execution and limits

- Workspace: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider` -> **263 passed in 28.56s**.
- Separate package staging directory, using its copied source/tests and the existing validated interpreter: full suite -> **263 passed in 28.78s**. No fresh dependency download was performed.
- Independent boundary reviewer: Increment 06/07, customer portal, database mode, atomic CLI reset and backup lifecycle subset -> **50 passed in 5.43s**. Temporary-directory sandbox restriction on the first attempt was resolved through approved execution; it was not an application test failure.
- Chromium at 1440px and 390px on a separate copy of the database: inspected screenshots, persistent inactive Switch account border, active-page indication, exact primary/hover/pressed colors, keyboard skip-link focus, and no page-level horizontal overflow. Executed the existing browser regression with only its server address changed in memory from port 5057 to isolated port 5058: draft/apply, invalid draft preservation, internal-scroll removal, six analyses and result anchor all passed. No source script modification. Expected invalid-filter responses are not application JavaScript failures.
- Two newly created app instances against the staged snapshot successfully loaded account selection and five inventory/regional/history/export paths. All staged rows were unchanged after both instances, supporting restart reliability without initialization/reset.
- Read-only snapshot checks found zero order/source VIN/owner/status/end-time mismatches, Converted reservations without orders, Active reservations on blocked/ordered VINs, users exceeding three Active+Waiting resources, Waiting entries on ordered VINs, or Promoted entries lacking a source-linked reservation. Integrity check was `ok`; FK check returned no violations.
- No Safari/Firefox test, formal accessibility audit, fresh network installation, large-data load campaign, process-kill/disk-full campaign or public deployment was performed. Preset accounts are intentionally passwordless for an isolated local simulation; no production authentication claim is made.

Two explorer agents actually completed independent read-only reviews: `final_reporting` (reporting/access, in-memory reconciliation) and `final_boundaries` (facets, mode/reset/order integration, 50 tests). The primary agent applied the two visual changes before review, inspected evidence, ran full/browser/package checks and assembled this report. Neither agent edited application files or the current business database.

## 5. Preserved data and delivery package

The current database was opened via SQLite `mode=ro` and copied using SQLite's backup API into a standalone, transactionally consistent snapshot, including committed WAL contents if present. No live file-only copy, reset or reseed was used. Snapshot includes all 14 tables: 120 vehicles, 64 reservations, 38 waitlist entries, eight orders, 216 audit events, 32 internal users and 50 customers. Demo mode, time and generation are preserved.

Before/after logical database SHA-256: `6dfe2fb8a8fb00eccefcb5db3dca5d557e680e784b3c4a6598f85404ffb46aab`. Source/test tree fingerprint taken after the visual change and checked after the read-only review: `5746f220db1e975a7c8369175cb7205dac8d5061e6a36dac33a41d6ee2877c6a`. Files and database content are verified again during packaging.

`inventory_final_review.zip` contains complete application source/templates/local static assets, tests, design/change/review documents, README, requirements.txt, .gitignore and `instance/inventory.sqlite`. Package-only `REVIEW_PACKAGE.md`, `review-environment.json` and `MANIFEST.json` explain startup, record observed dependency versions and provide file hashes. Virtual environments, Git history, caches, bytecode, history backups, temporary browser databases, agent/tool configuration and secret environment files are excluded. This is the current progressed General scenario, not its initial seed; do not reset it to reproduce current figures.

Extract to a separate directory. Create a venv, install requirements, then run `python -m flask --app inventory_app run --host 127.0.0.1 --port 5000` using that venv. The included database requires **no init-db or reset**. Run `python -m pytest -q -p no:cacheprovider` for isolated automated tests. Keep the backend in default Demo Mode and avoid an inherited database override pointing to another project. Final deterministic scenarios and Chinese/English scripts remain tracked later deliverables; no CRM, lead management or other module is included.
