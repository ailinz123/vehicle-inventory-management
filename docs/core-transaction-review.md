# Core Transaction Review — Increment 01–04

Review date: **2026-12-11**. Scope: the implemented inventory, reservation, waitlist, clock, reset, and customer-order workflows, assessed against the three design documents and [Change Log](change-log.md).

**Remediation status:** CTR-001, CTR-002, and CTR-003 were subsequently fixed and regression-verified on 2026-12-11; see section 8. Sections 1–7 retain the original review evidence and its source line references, which refer to the pre-fix implementation.

## Delivery status and historical context — 2026-12-15

Historical counts, hashes, timestamps and code line references describe the reviewed version. CTR-001–003 remediation and manual acceptance facts remain unchanged. Backups are retained in a private local archive outside the repository, with original filenames preserved. The local housekeeping manifest maps moved evidence. The separately generated local delivery package is excluded from the public repository. No core logic or business records changed during housekeeping.

## 1. Result and Review Method

No Critical or High finding was identified in the reviewed paths. The existing **169 tests passed**. Independent isolated checks confirmed that opening a valid order preview does not permit submission at or after expiry. Two conditional operational/configuration risks and one resource-release defect were open at the original review baseline:

| Severity | Count | Classification | Findings |
| --- | ---: | --- | --- |
| Critical | 0 | None identified | — |
| High | 0 | None identified | — |
| Medium | 2 | Potential risks with reproduced triggering conditions | CTR-001: mixed clock modes; CTR-002: failed offline CLI reset |
| Low | 1 | Confirmed defect | CTR-003: backup connections are not explicitly closed |

This was a separate review activity, not a repair increment. The primary agent inspected requirements, source, schema, fixtures, and tests and performed the verification below. A separate read-only `explorer` agent, `review_order_boundary`, independently examined customer submission, ownership, snapshots, rollback, related tests, and the backup-connection finding. Earlier reviewer attempts produced no evidence because of a service limit; they are not counted as completed reviews. This provides a separate code-review perspective, not external organizational independence or formal certification.

No application source, tests, configuration, or business policy was changed. No deferred enhancement was implemented. Current business data was accessed only through read-only SQLite connections; application requests and fault injection used newly created, isolated databases. This review did not repeat graphical browser, mobile-layout, or accessibility testing. HTTP checks used Flask's test client, including fields extracted from the actual rendered preview form.

## 2. Current Database and Constraint Evidence

The populated `instance/inventory.sqlite` contained 13 tables and the General scenario at **2026-12-11 15:36:00 UTC**: 120 vehicles, 32 internal users, 50 customers, 61 reservations, 34 waitlist entries, seven orders, and 205 audit events. Reservation states were Active 1 / Converted 7 / Expired 44 / Released 9. Queue states were Closed 7 / Promoted 18 / Skipped 4 / Withdrawn 5, with no current Waiting entries.

Read-only checks found:

- `PRAGMA integrity_check`: `ok`; `PRAGMA foreign_key_check`: no violations.
- Actual SQLite schema contains the one-Active-per-VIN and one-Active-per-user partial unique indexes, Waiting-user/VIN partial uniqueness, unique promotion sources and codes, and unique order numbers, order VINs, and source reservations. State, time, monetary-value, enum, and FK constraints agree with the reviewed model.
- No order/source VIN or salesperson mismatch; every order has a Converted source whose end equals order time; no Converted reservation lacks an order.
- Promotion sources match VIN/user, Promoted status, and allocation time; no Promoted entry lacks its reservation.
- No Active reservation or Waiting entry remains on a sold VIN; no Active reservation is on a blocked VIN, future-starting, or overdue at the persisted clock. No resource count exceeds three, reservation duration differs from 30 minutes, or chronological same-user/VIN reservation history violates cooldown.
- Current sharing data yields distinct consultant VIN sets across Shanghai, Hangzhou, Nanjing, Suzhou, and Ningbo, with counts **68 / 65 / 62 / 60 / 57**. BA access covers **120**. Existing General-dataset tests additionally compare exact VIN sets for all thirty consultants and both BAs against the application's visibility predicate.

Cross-table transitions, quotas, and cooldown deliberately rely on controlled transactions as specified in the Data Model; column constraints alone do not protect arbitrary external SQL imports. No manual master-data write route is exposed. This trust boundary is not classified as a missing-constraint defect.

Before/after logical fingerprints of all 13 tables and the SQLite schema were compared, together with source/template/static/test file fingerprints. The evidence identifiers are recorded in section 7.

## 3. Findings

### CTR-001 — Medium — Potential risk: a database can be used with incompatible clock modes

**Location:** [clock.py](../inventory_app/clock.py), lines 9–19; [application factory](../inventory_app/__init__.py), lines 22–25 and 44; [reservations.py](../inventory_app/reservations.py), lines 50–54. Related requirements: BR-004, BR-017; FR-CLK-001/005; Data Model section 5.

**Evidence:** clock mode belongs to each application instance. Demo Mode reads `demo_state.current_time`; ordinary mode reads wall time. The database does not bind instances to a common mode or record a monotonic ordinary-mode watermark. An isolated probe used two instances against one fresh Controlled database, with ordinary UTC fixed at 13:00 and persisted demo time at 12:00 on 2026-12-08. Ordinary mode reserved and released VIN `DEMO0000000000006` for user 2 at 13:00. An immediate ordinary retry correctly returned 409 for cooldown, ending at 13:00 the next day. The Demo Mode instance then accepted the same user's reservation at 12:00: the cooldown query excludes historical ends later than its current instant.

**Trigger:** two processes sharing one database use different `INVENTORY_DEMO_MODE` values, or an ordinary-mode database is reopened in Demo Mode while its persisted demo time trails recorded transactions. This is a configuration/transition condition; no cooldown bypass was found with one consistent, forward-moving clock.

**Business impact:** business time can move backward without scenario reset, allowing backdated reservations and inconsistent eligibility/history. The cooldown filter is valid for chronological event replay, so changing that filter alone would not solve the underlying clock inconsistency.

**Recommendation:** enforce compatible clock mode for every process using a database and define a controlled mode-transition check. A separate database for each mode is a simple operational option; a populated database should not silently return to an earlier clock. Add mixed-instance and restart-with-mode-change tests. This report does not authorize a reset, impose a new business policy, or implement a transition mechanism.

### CTR-002 — Medium — Potential risk: offline CLI reset can leave an empty database after reseeding fails

**Location:** [seed.py](../inventory_app/seed.py), lines 34–51; [application factory](../inventory_app/__init__.py), lines 76–92. Compare the transactional HTTP implementation in [demo.py](../inventory_app/demo.py), lines 70–95. Related requirements: BR-016/017; FR-CLK-004; Data Model section 5 and the documented offline CLI boundary.

**Evidence:** `init-db --reset` verifies a backup, then `initialize_database` drops/recreates tables before entering the seed transaction. In an isolated CLI invocation, an injected `seed_dataset` exception produced exit code 1. The original Controlled database had seven organizations; the resulting live database had zero, while the verified backup still contained all seven. The seed rollback does not restore the preceding dropped schema/data.

**Trigger:** reseeding fails after a successful backup and table replacement, for example because of a seed error or storage failure. Normal startup does not execute this path.

**Business impact:** the selected database is unavailable as a populated scenario until recovery or successful reinitialization. Committed prior data remains recoverable from the verified backup; this is not evidence of irreversible loss. The current specification explicitly separates offline CLI replacement from atomic HTTP reset, so this is reported as an operational recovery risk rather than a confirmed HTTP-reset acceptance failure.

**Recommendation:** consider transactional delete/reseed for CLI replacement, or build and verify a replacement database before swapping it while the server is stopped. Retain verified backup and explicit reset intent. Add a CLI seed-failure test and document recovery from its printed backup path. These are recommendations only; CR-008's optional-backup proposal remains deferred.

### CTR-003 — Low — Confirmed defect: backup SQLite connections depend on garbage collection for closure

**Location:** [database_backup.py](../inventory_app/database_backup.py), lines 28–34. Related review area: reset/backup resource lifecycle and recoverability.

**Evidence:** both raw `sqlite3.connect` calls use the connection's transaction context manager without `close()`. That context handles commit/rollback, not connection closure. An exploratory run encountered Windows `WinError 32` while cleaning up its backup file. A separate probe closed SQLAlchemy connections, collected existing garbage, and temporarily disabled automatic garbage collection to make lifetime deterministic. Immediately after `backup_database` returned, renaming its new backup failed with `WinError 32`; after `gc.collect()`, the same rename succeeded. No extra read connection to that backup was held by the probe. The independent reviewer also verified the distinction using the local Python API documentation.

**Trigger:** a backup completes but connection objects have not yet been collected. This successful-return path was reproduced. Exception paths also lack explicit closure, and retained tracebacks can extend object lifetime; a fault inside the backup function was not separately injected for the handle-lifetime probe.

**Business impact:** Windows can temporarily deny backup movement/deletion or test-directory cleanup; repeated backups can retain unnecessary handles. This does not demonstrate backup corruption, incomplete copying, or failure of the HTTP reset transaction. Backup integrity/FK validation and atomic HTTP reset tests still pass.

**Recommendation:** explicitly close both connections on success and exception paths, for example with `contextlib.closing` or `try/finally`. Add isolated checks that backup handles are released immediately after successful and failed calls. No fix was made during this review.

## 4. Core Behavior and Test Coverage

| Area | Reviewed implementation and evidence | Assessment |
| --- | --- | --- |
| Inventory and prices | `inventory.py`; `test_app.py`, `test_general_seed.py`: intersection filters, inclusive price/option bounds, association-price sums, order/blocked/reservation precedence. | Consistent with FR-INV-001–004/006 and BR-015/018. Final selling price is not increased by options at checkout. |
| Sharing, roles, and codes | `access.py`, `routes.py`, reservation and customer templates; `test_sharing.py`, reservation/queue/portal tests. List/detail/reserve/join share scope enforcement; release/withdraw/code retrieval are owner-only. Customer confirmations filter both number and customer. | No cross-role or cross-owner disclosure found. BA has full inventory access but no ownership override. Preset account switching is intentional local-demo identity simulation, not production authentication. |
| Reservation, release, cooldown, quota | `reservations.py:163–265`; `test_reservations.py`, `test_waitlist.py`. Writer lock precedes checks; duration is 30 minutes; expiry uses scheduled end, release actual end; cooldown boundary is exclusive until exactly 24 hours. | One Active per VIN/user and three combined resources are enforced. Holding A permits queuing B/C, not a fourth resource. Rejected direct requests do not enqueue. CTR-001 is the distinct mixed-clock caveat. |
| FIFO and eligibility revalidation | `reservations.py:75–148`; `test_waitlist.py`. FIFO uses `(queued_at, id)`, skips retain reasons, promotion replaces a queue slot, and new reservations receive new codes/full terms. | Three Waiting entries can convert to one Active plus two Waiting. Release/expiry and competing direct acquisition serialize; retained Increment 02 queues are reconciled before acquisition. No independent queue timer was added. |
| Transactions and concurrency | `BEGIN IMMEDIATE` in reservation/order/clock services; model uniqueness; concurrent and fault-injection tests across reservation, waitlist, clock, and orders. | No duplicate lock/sale or partial conversion reproduced. Business rejection commits legitimate due-event settlement; exceptions roll back the failed transaction. A held writer-lock probe returned retryable 409 without conversion and succeeded on retry. |
| Clock and reset | `clock.py`, `demo.py`, `process_due`; `test_demo_clock.py`, `test_waitlist.py`, `test_dataset_cli.py`. | Continuous jumps process newly promoted reservations that also expire; all expirations at one instant finish before ascending-VIN allocation. Shared Demo Mode time survives switches/restarts. Ordinary requests settle delayed events and deny controls. HTTP reset validates role-independent demo access, CSRF, generation, confirmation, and backup, with rollback. CTR-001–003 qualify configuration/CLI/resource behavior. |
| Customer orders and snapshots | `orders.py:23–117`, `routes.py:158–210`; `test_order_engine.py`, `test_customer_portal.py`. | Final submission rechecks current customer, generation, time, code, Active source, vehicle eligibility, and existing sale under serialization. Order, source conversion, queue closures, and success audits commit together. Snapshot IDs/price come from backend records; client-supplied display fields are ignored. |
| Audit and retained history | `models.py`, `orders.py`, `reservations.py`; rollback, history, and queue tests plus current-database checks. | Core successful transitions have transaction-linked audit records; rejected business submissions retain reasons without usable codes. Terminal queue states are preserved; only Waiting entries close on sale. Technical-error post-rollback logging has the qualification below. |

Requirements that remain deferred—regional record-query enhancements/analytics, dynamic facets, palette/account/reset refinements, CR-007, and CR-009—were not counted as missing implemented functionality. FR-RES-006 and AC-024 remain historical Increment 02 requirements superseded by complete allocation.

## 5. Stale Customer Preview: Specific Verification

Each case used a separate freshly initialized Controlled SQLite database. At **12:00 UTC**, customer 1 posted the valid seeded code `DEMO-RESERVED-0002` and received a 200 preview for `DEMO0000000000002`. The review saved the rendered form's CSRF token, scenario generation, and code. It advanced the shared backend clock, then posted those same fields to `/customer/orders` without reopening or revalidating the page first. This reservation starts at 11:50 and expires at 12:20; it is a full 30-minute reservation with 20 minutes remaining at seed time.

| Submission time on 2026-12-08 (UTC) | HTTP result | Orders for VIN | Source reservation | Original Waiting entry |
| --- | --- | ---: | --- | --- |
| 12:19:59.999999 | 303 to confirmation | 1 | Converted at that instant | Closed |
| 12:20:00.000000 | 409, expired-code feedback | 0 | Expired, ended exactly 12:20 | Promoted to a new Active reservation |
| 12:20:00.000001 | 409, expired-code feedback | 0 | Expired, ended exactly 12:20 | Promoted to a new Active reservation |

The old code cannot order the newly promoted reservation. These results independently confirm FR-ORD-002/004, AC-009, and the stale-page portion of AC-032. The existing suite separately covers late settlement, released/consumed codes, concurrent customers, order-versus-release/expiry races, and a failure after insertion/queue closure with successful retry.

**User manual acceptance remains distinct:** Increment 04 groups **A, B, C, E, F passed**. D has verified that validation after expiry fails; the old-page submission case is still **pending user manual verification**. These automated checks do not change that sign-off. Increment 03 A–F remains accepted.

## 6. General Improvements and Verification Limits

These are recommendations and coverage observations, not additional confirmed business defects or implementation commitments:

- **Retain new regression cases.** The checked-in suite does not directly test a customer switch in the same browser session followed by old-form submission, or application restart after creating a new customer order. Additional isolated probes passed: the old form returned 400 after switching; a newly validated form created an order for the new customer; the former customer received 404; a fresh application instance retained the order number, price, organization/location references, Converted source, and Closed queue. Convert these probes and the held-writer-lock case into permanent tests in an authorized future change. Relevant criteria: AC-034/035.
- **Extend operational failure coverage.** Existing tests verify backup failure, successful CLI replacement, HTTP reset rollback, and WAL backup contents; they do not detect CTR-001–003. Add mode-transition, CLI reseed-failure, and connection-lifetime coverage if those paths are hardened. Existing concurrency tests use threads/connections and shared-database app instances, not a sustained multi-process stress test or forced process-crash/disk-full campaign. Correctness under all such failures is not claimed.
- **Clarify technical-failure audit expectations.** FR-AUD-002 says to retain failed-attempt outcomes after rollback “where applicable”; Data Model section 3.11 says a separate failure event “may” be written. `orders.py:112–117` and `reservations.py:185–190` return constraint/lock errors without adding a separate audit event; normal validation rejections are audited. The optional wording does not establish a confirmed violation. Specify which recoverable failures require independent safe logging before treating that as mandatory. Never log the attempted usable code or leave a success event after rollback.

No new unresolved reservation, queue, order, or sharing policy was inferred. Choosing a mode-transition/recovery strategy remains a technical recommendation, not an amendment to confirmed rules. CR-009 remains a candidate for vehicle-information presentation and customer copy; order-number format and UTC display are unchanged. The deterministic final-delivery demonstration script remains recorded and deferred.

## 7. Execution and Preservation Record

Regression command from the project directory:

```powershell
.venv/Scripts/python.exe -m pytest -q
```

Result: **169 passed in 61.11 seconds**. No test file was added or edited. Additional probes were temporary Python/Flask/SQLite checks, not new committed tests. They checked the three preview boundaries, mixed clock modes, offline CLI seed failure, backup handle lifetime, same-session customer switching, order persistence across application restart, and writer-lock rejection/retry.

One exploratory probe completed its mixed-clock and CLI-failure assertions but then exited with a temporary-directory cleanup error (`WinError 32`). That observation was investigated separately to establish CTR-003; it is not presented as a successful overall script exit. The subsequent connection-lifetime, account/restart, and writer-lock verification run exited successfully.

Preservation evidence uses sorted row values from every table and schema definitions, read through SQLite `mode=ro`; it does not rely on mutable database-file metadata:

| Evidence | SHA-256 before and after review |
| --- | --- |
| All 13 tables, logical contents | `0950d2b5ed1f0e97b54441b92afe470b521ac8ada90724c5c1841fe233267cd0` |
| SQLite schema definitions | `10b6ac43b0df7dbbb7313baefef5fd4b7aca5faab15275f63539b1fac641f9e7` |
| Files under `inventory_app/` and `tests/`, excluding Python bytecode caches | `f1c4cbd30e7bfd7268369c08faf3abb231e7496244a6303ce306b663e620bf94` |

Documentation delivery: this report; the Change Log's partial Increment 04 manual acceptance and CR-009; corresponding acceptance/candidate notes in the three design documents. Existing requirement identifiers, Future Enhancements, business policies, and deferred scope are retained. Findings are open recommendations; no remediation is included.

## 8. Targeted Remediation — 2026-12-11

This subsequent, explicitly authorized change fixes only CTR-001–003. The original review above remains historical evidence; its statement that no source was modified applies to that review, not this repair. No business policy or deferred CR was implemented, and Increment 04 group D's pending user manual verification remains unchanged.

| Finding | Status | Implemented resolution | Regression evidence |
| --- | --- | --- | --- |
| CTR-001 | Fixed and verified | Confirmed option B: Demo keeps `instance/inventory.sqlite`; Ordinary defaults to `instance/inventory-ordinary.sqlite`. The new `database_mode` singleton binds a database to Demo or Ordinary. Clock reads, HTTP entry through the real clock, Demo services, and initialization check the marker; explicit paths, restarts, and `--reset` cannot convert it. A writer-serialized, non-reset initialization adds the legacy Demo marker without reseeding or changing existing records. | `tests/test_database_mode.py`: separate defaults, both explicit-path mismatch directions, business/control service rejection, same-mode restart, ordinary control denial, legacy preservation/idempotence, failed migration rollback, and opposite-mode initialization race. Ordinary delayed-expiry testing now uses its own database. |
| CTR-002 | Fixed and verified | CLI reset holds `BEGIN IMMEDIATE` before mode validation and backup, uses transactional DML rather than `drop_all`, and shares `seed.replace_scenario` with HTTP reset. Original data, clock, generation, mode, and audit remain if reseeding fails. Explicit CLI `--reset`, HTTP confirmation, and mandatory verified backup are retained. | `tests/test_atomic_cli_reset.py`: Controlled and General scenarios, failure after full reseeding/flush, exact comparison of all tables, retained verified backup, continued account access, successful retry, preserved mode, and changed generation on success. Existing HTTP rollback and backup-failure tests also pass. |
| CTR-003 | Fixed and verified | Nested `contextlib.closing` scopes explicitly close both SQLite connections, retaining the target transaction context. The source closes even when opening the destination fails. | `tests/test_backup_lifecycle.py`: successful backup, copy failure, integrity failure, FK-validation failure, and destination-connect failure; every opened connection is closed exactly once, files can be renamed immediately, and source contents remain intact. |

**Execution:** `.venv/Scripts/python.exe -m pytest -q` completed with **183 passed in 25.03 seconds**. The first full run found one seed-comparison test treating the new technical table as business fixture data; that comparison now excludes both technical tables while retaining every original business-row assertion. No seed business record was changed. Targeted mode/reset-related tests passed before integration, and the five backup-lifecycle cases passed separately.

**Current database preservation:** before migration, a verified backup was saved as `instance/inventory.backup-20261211T100833716724Z-ccf94a32.sqlite`. Explicit `init-db` without `--reset` added only the `database_mode` table with `(1, 'Demo')`, bringing the total to 14 tables. SHA-256 comparisons of sorted row values confirmed that every row in the original 13 tables was unchanged, including 120 vehicles, 61 reservations, 34 queue entries, seven orders, 205 audit events, and Demo State. Their combined original-table fingerprint remains `0950d2b5ed1f0e97b54441b92afe470b521ac8ada90724c5c1841fe233267cd0`. The scenario remains General at **2026-12-11 15:36:00 UTC**, with its original generation. SQLite integrity is `ok` and FK checks return no violations. No scenario reset or reseeding was performed on the current database.

**Review and limits:** the primary agent implemented and tested mode isolation/reset and reviewed the backup fix. Worker `backup_fix` implemented/tested connection closure and independently performed a read-only review of the mode/reset changes, finding no blocking issue. A separate explorer attempt failed due to a service limit and is not counted as a completed review. All old application processes must be restarted to use the new guards; legacy binaries and direct administrator SQL changes are outside application-level enforcement. Ordinary Mode continues to depend on system UTC; this change prevents mode mixing, not operating-system clock manipulation. Fault-injection rollback is covered, but forced process termination and actual disk-full recovery were not tested. No unresolved defect in the three repaired paths was identified within these checks.
