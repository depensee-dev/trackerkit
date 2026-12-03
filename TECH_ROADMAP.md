# Technical Roadmap

Engineering debt and verification plan for `trackerkit`. Product priorities live in [ROADMAP.md](ROADMAP.md).

**Re-verified against 0.5.2 on 2026-12-03.**

## Status legend

- `[x]` done and covered by tests;
- `[~]` partially done;
- `[ ]` not started;
- `[?]` decision pending.

## Closed in 0.5.0

### CONC-1. Connection-check race — DONE

- [x] One in-flight provider probe for concurrent cache misses.
- [x] Successful explicit diagnostics populate the same cache.
- [x] Generation counter prevents an older probe from overwriting invalidation.
- [x] Tests cover sequential caching, concurrent misses, explicit checks, failure, and invalidation during an active probe.

Files: `src/trackerkit/connection.py`, `src/trackerkit/tracker_client.py`, `tests/test_tracker_client.py`.

### CONC-2. Shared synchronous SDK sessions — DONE

- [x] Jira/Yandex SDK construction and calls run through `SyncSdkExecutor`.
- [x] Calls on one SDK client are serialized, including full pagination.
- [x] Cancellation waits for the actual worker-thread call before shutdown can proceed.
- [x] Both SDK transports close their resources and reject subsequent operations.

Files: `src/trackerkit/_execution.py`, provider `transport.py`, `tests/test_execution.py`.

### CONC-3. GitHub lifecycle — DONE

- [x] `OperationGate` stops new work during close and waits for active operations.
- [x] `AsyncClient` cannot be silently recreated after transport shutdown.
- [x] Close is idempotent and covered by an active-request test.

Files: `src/trackerkit/_execution.py`, `src/trackerkit/providers/github/transport.py`, `tests/providers/github/test_transport.py`.

### JIRA-1. Cloud search and authentication — DONE

- [x] Cloud enhanced search and Data Center legacy search are separate strategies.
- [x] Cloud `approximate-count` returns `TaskCount(is_exact=False)`; Data Center uses exact `total`.
- [x] Unbounded Cloud JQL is rejected with `ProviderCapabilityError`.
- [x] `email + api_token` selects Basic auth; `access_token` selects Bearer.
- [x] Optional server-info discovery runs in the worker thread; explicit deployment skips it.
- [x] Missing `deploymentType` falls back to Data Center; explicit Data Center keeps Bearer auth and legacy search without a server-info request.
- [x] Search calls use named SDK arguments.

Files: `providers/jira/config.py`, `search.py`, `transport.py`, corresponding tests.

### ARCH-2. Private Jira project update — DONE

- [x] Jira project updates use trackerkit's own authenticated HTTP client.
- [x] `_get_url` and `_session` are no longer used.
- [x] Context paths in Jira base URLs are preserved and the request is tested.

### ARCH-3. Jira example/private debug state — DONE

- [x] `_last_issue_link_debug` was removed.
- [x] Link creation logs through `trackerkit.providers.jira`.
- [x] Examples no longer access `client._client._transport`.

### ARCH-5. Typed configuration and provider options — DONE

- [x] The facade accepts `ProviderAuthConfig` plus provider/connection/execution options.
- [x] Timeout, retry, and concurrency concerns are outside auth configs.
- [x] Jira/Yandex relation mappings moved from `domain` to provider packages.
- [x] DEC-1 is resolved by the typed constructor rather than another mixed-signature layer.

### POL-4. Provider registry through the facade — DONE

- [x] `TrackerClient` accepts string provider IDs without coercing them into the built-in enum.
- [x] Custom-provider facade round trip is tested.

### POL-6. Capability discovery — DONE

- [x] `Capability` and `client.supports()` expose operation-level support.
- [x] Relation read/write ports are separate; the existing composite remains as the full client contract.
- [x] Unsupported methods still raise `ProviderCapabilityError` and are covered by contract tests.

### RESULT-1. Explicit result semantics — DONE

- [x] `TaskCount` distinguishes exact and approximate counts.
- [x] `TaskWriteResult.ignored_fields` reports explicitly requested but unapplied fields.
- [x] `TaskWriteResult.field_issues` adds structured reasons without changing the existing tuple.
- [x] GitHub catalog 403 errors propagate with provider diagnostics; 404 remains an empty catalog.
- [x] Jira/Yandex metadata failures propagate instead of masquerading as missing priority/type options.
- [x] `RelationBatch` deduplicates edges and exposes per-task normalized failures.
- [x] `TaskQuery.limit` works for all built-in providers.

### REL-1. Delete-first relation replacement — DONE

- [x] Replacement is serialized per client and creates the new relation first.
- [x] Same-ID replacement is an idempotent no-op.
- [x] Failed old deletion triggers best-effort removal of the new relation.
- [x] Failure without a safe compensation path is explicit in `ProviderError`.
- [x] Jira structural contains replacement is rejected before any write.

### TEST-5. Shared contract tests — DONE

- [x] A common contract module runs against Jira, Yandex Tracker, and GitHub.
- [x] Capability exceptions, facade inheritance, custom providers, and idempotent close are covered.
- [x] Focused tests cover Jira search/auth, connection races, SDK serialization, GitHub close/retry, batch reads, and replacement compensation.
- [x] Facade-level legacy regression tests cover Jira/Yandex task write payloads, queue/project scoping, count precision, and blocker → blocked direction (`tests/contract/test_legacy_business_rules.py`).

### ERR-1. Transport error normalization baseline — DONE

- [x] Jira normalizes expected `JIRAError` and `requests` transport exceptions.
- [x] Yandex normalizes its SDK exception hierarchy instead of leaking ordinary request failures.
- [x] `ConflictError`, `RateLimitError`, and `ClientClosedError` are public.
- [x] Yandex `If-Match` conflicts map to `ConflictError`.

## Remaining work

### 🔴 SEC-1. Credential hygiene — MANUAL

- [ ] Rotate the previously used live tokens and move local credentials out of plaintext `.env` into the chosen secret store. This remains a manual user action; the agent does not read or rotate credentials.

### 🟠 ERR-2. Structured provider context

- [~] Normalized exception classes exist.
- [ ] Add structured provider operation/status/request ID/payload context where safe.
- [ ] Complete retry metadata coverage for Jira/Yandex responses.
- [ ] Add a shared `RetryPolicy` only if provider SDK behavior can be aligned without retrying unsafe writes.

### 🟠 SCALE-1. Optimized relation loading

- [x] Bounded `list_relations_many()` and deduplication.
- [ ] Jira bulk relation extraction from multi-issue JQL reads.
- [ ] GitHub bulk/GraphQL relation loading to replace per-issue REST fan-out for large boards.
- [ ] Benchmark large-board latency and provider request counts before selecting the next optimization.

### 🟠 RATE-1. Shared rate limiter

- [ ] Add configurable provider RPS/burst limits.
- [ ] Preserve provider reset metadata consistently.
- [ ] Coordinate limiter behavior with retries and shutdown.

### 🟡 TEST-2. Relation policy edge coverage

- [~] Core direction, hierarchy, aliases, deduplication, and malformed IDs are covered.
- [ ] Add explicit case-sensitivity and missing-label matrices for Jira.
- [ ] Add direct Yandex alias/localization matrices rather than relying only on indirect coverage.

### 🟡 TEST-4. Mapper edge coverage

- [~] Main field mappings and empty-user fallbacks are covered.
- [ ] Complete Jira `_to_status` and remaining fallback branches.
- [ ] Add recorded provider payloads as a separate compatibility suite; do not replace deterministic unit tests with live-only tests.

### 🟡 TEST-6. Recorded provider compatibility

- [ ] Add sanitized recorded responses for Jira Cloud, Jira Data Center, Yandex, and GitHub.
- [ ] Verify that public ID formats and relation directions remain stable across releases.
- [ ] Keep live provider validation as an explicit manual step with host-provided credentials, never as a default test requirement.
- [~] The user confirmed the complete GitHub example after correcting repository access. Jira/Yandex live validation after the 0.5.0 refactor remains pending; unit/facade mocks are not presented as live verification.

### 🟡 TOOL-3. Pre-commit

- [ ] Add `ruff`, `ruff-format`, and TOML checks.
- [ ] Document the same commands used in local development.

### 🟡 TOOL-4. CI

- [ ] Add GitHub Actions for Python 3.12/3.13: install, `ruff check`, `ruff format --check`, and `pytest`.
- [ ] Add package build and wheel-content verification.

### 🟡 POL-7. Local build artifacts

- [x] Removed the tracked `.wheel-check/` directory and added it to `.gitignore`.
- [ ] Remove stale local `dist/` artifacts during release maintenance. `.wheel-check` and `dist` are excluded from Ruff so generated files do not affect source checks.

## Architectural decisions resolved

- **Facade configuration:** typed auth plus provider/connection/execution options; no mixed provider-specific argument bag.
- **Relation IDs:** retain opaque strings and versioned GitHub handles. Do not parse them in host code.
- **Capabilities:** keep the full facade contract and narrow read/write ports; runtime `supports()` supplements rather than replaces `ProviderCapabilityError`.
- **Counts:** expose approximate precision in `TaskCount` rather than silently treating Jira Cloud counts as exact.
- **Relation replacement:** create-first with explicit compensation limitations; do not claim provider transactions.

## Suggested next order

1. SEC-1 manual credential hygiene.
2. Recorded provider compatibility and remaining relation/mapper edge tests.
3. Structured provider error context.
4. Shared rate limiter.
5. Benchmark and implement bulk relation loading where it removes the most requests.
6. CI and pre-commit automation.
