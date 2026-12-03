# Changelog

All notable changes to this project will be documented in this file.

The format is based on Keep a Changelog, and the project uses Semantic Versioning.

PyPI releases start at `0.3.0`; earlier `0.1.x` / `0.2.x` tags predate publication and are intentionally omitted here.

Entries below are historical and are not rewritten. The Asana provider
mentioned in `0.3.0` was removed in `0.4.0`.

## [0.5.2] - 2026-12-03

### Fixed
- GitHub metadata-only task updates now use the issue payload already read plus `issue_field_values` returned by the write endpoint. They no longer repeat `GET issue` or preload field values that the POST response replaces. Main-issue payload updates retain the required readback.

## [0.5.1] - 2026-12-03

### Added
- `TaskWriteResult.field_issues` adds structured `(field, reason)` diagnostics while preserving `ignored_fields`. Reasons cover `field_not_found`, `option_missing`, `unsupported`, `transition_unavailable`, and an explicit `not_applied` fallback.

### Fixed
- GitHub issue-field writes now verify the returned field values from the write endpoint instead of discarding them and potentially reporting an applied priority as ignored when the subsequent issue payload is stale.
- GitHub API errors include `X-Accepted-GitHub-Permissions` when GitHub supplies it, making fine-grained token failures actionable.
- Forbidden GitHub field-catalog reads no longer masquerade as an empty catalog. The original `GitHubForbiddenError` and provider diagnostics propagate; a genuine 404 still maps to an empty catalog.
- Jira/Yandex metadata transport errors no longer degrade silently into an empty priority/work-type mapping.
- Documented the separate organization `Issue Fields: read` permission needed for field catalog discovery.

## [0.5.0] - 2026-12-02

### Breaking
- `TrackerClient` now accepts a typed `ProviderAuthConfig` plus separate provider, connection, and execution options. The old `provider`, `auth_data`, `connection_timeout`, `max_retries`, and `relation_mapping` constructor arguments were removed.
- `count_tasks()` returns `TaskCount(value, is_exact)` instead of `int`. Jira Cloud counts are explicitly approximate.
- `create_task()` and `update_task()` return `TaskWriteResult(task, ignored_fields)` so unapplied requested fields are visible.
- Jira Cloud API tokens use `email + api_token` with Basic auth. Bearer PATs use `access_token` without `email`.
- Provider relation mappings moved out of the shared domain into `JiraOptions` and `YandexTrackerOptions`; the combined `RelationMappingConfig` was removed.
- GitHub concurrency moved from `GitHubAuthConfig` to `ExecutionOptions.max_concurrency`.

### Added
- Single-flight connection checks, generation-safe invalidation, and cache population by successful explicit diagnostics.
- Coordinated, idempotent shutdown for every provider. New work is rejected during shutdown and active operations finish before resources close.
- Serialized Jira/Yandex SDK execution, including client construction and pagination; cancellation no longer lets shutdown race a live worker thread.
- Jira Cloud and Data Center search strategies, enhanced Cloud search, approximate Cloud counts, and an explicit deployment selector.
- `list_relations_many()` with bounded reads, semantic-edge deduplication, and per-task normalized failures through `RelationBatch`.
- Runtime operation discovery with `Capability` and `client.supports(...)`.
- `ConflictError`, `RateLimitError`, and `ClientClosedError`, plus normalization of expected Jira/Yandex transport failures.
- `TaskQuery.limit` support for Jira and Yandex.
- Cross-provider contract tests and focused concurrency, lifecycle, Jira search/auth, batch, and relation replacement tests.
- [Migration guide](docs/migration-0.5.md).

### Changed
- Relation replacement creates the new relation before deleting the old one, treats an unchanged provider ID as a no-op, and attempts compensation when old deletion fails. It is explicitly not a distributed transaction.
- Jira project updates use trackerkit's own authenticated HTTP client instead of private `JIRA._get_url` and `JIRA._session` APIs.
- Jira relation debug output uses a named logger instead of shared mutable `_last_issue_link_debug`; examples no longer access private facade internals.
- Retry defaults are zero for every provider. GitHub retries only eligible GET requests; Jira/Yandex use their SDK policies when enabled.
- Yandex stale updates surfaced through SDK `If-Match` failures are normalized to `ConflictError`.
- `requests` is declared as a direct dependency because Jira transport exceptions are normalized explicitly.

### Fixed
- Documented the separate GitHub permission boundary for permanent issue deletion: personal-account owner, or organization admin/owner with organization deletion enabled.
- Clarified that a non-positive `TaskQuery.limit` skips the task-list request but does not suppress the facade's configured connection diagnostic.
- Examples no longer show cleanup confirmation pauses when no relations or tasks were created.
- Added facade-level regression coverage for legacy Jira/Yandex task payloads, project scoping, count precision, and relation direction.
- Documented the Server/Data Center credential migration and verified missing `deploymentType` plus explicit Data Center fallback without `serverInfo`.

### Compatibility notes
- Canonical task/relation IDs, relation direction, core enum values, and the read shapes of `Task`, `Project`, and `Relation` are unchanged.
- `TrackerKitError` remains an alias of `TrackerClientError`.

## [0.4.2] - 2026-11-18

### Added
- Portable `Task.state` (`open` or `done`) on read and on task create/update. `status_id` remains the exact provider status, and one call accepts only one of the two.
- Optional `start_date` beside `due_date`. Yandex Tracker writes `start`. GitHub writes a date issue field named `Start date` when that field exists. Jira has no stable start field, so the value stays unset.
- Canonical `priority` and `work_type` on task create/update. Each provider writes one mapped value when the target project defines it.
- `list_comments` and `create_comment` for Jira, Yandex Tracker, and GitHub.
- GitHub `delete_task` uses the documented GraphQL `deleteIssue` mutation and the issue `node_id`.

### Changed
- An omitted update field is left unchanged. An explicit `null` clears assignee and dates where the provider can clear them.
- GitHub no longer rejects `due_date` or `start_date`. When the owner has no `Due date` or `Target date` field, the returned task keeps that value unset.

## [0.4.1] - 2026-11-11

### Added
- Added canonical optional `Task.priority` and `Task.work_type` fields with public `TaskPriority` (`low`, `medium`, `high`) and `TaskWorkType` (`bug`, `feature`, `task`, `refactor`) enums.
- Jira maps `priority.name` and `issuetype.name`; Yandex Tracker maps stable priority/type keys; GitHub maps the native issue type and the `Priority` single-select issue field.
- Provider-specific mapping tables accept only explicitly known values. Unknown values return `None` rather than being guessed.

### Tests and docs
- Added exact mapping and mapper tests for all three providers, including GitHub `Bug + High` and unknown-value cases.
- Documented canonical metadata and provider mappings.

## [0.4.0] - 2026-11-11

### Breaking
- Removed the deprecated Asana provider, its auth config, example, and runtime dependency. Use `trackerkit>=0.3.0,<0.4.0` if Asana support is still required.

### Added
- New `github` provider backed by an asynchronous REST transport: workspaces, repository-backed projects, issue read/create/update, task counting, and relation CRUD.
- GitHub relations use native related issues (`relates`), issue dependencies (`blocks`), and sub-issues (`contains`).
- Stable, versioned GitHub task and relation handles that carry the repository and issue coordinates required by different GitHub APIs.
- GitHub pagination, pull-request filtering, bounded concurrency, and normalized authentication/provider errors with rate-limit details.
- `TrackerClient.close()` and async context-manager support for releasing HTTP resources.

### Changed
- Added direct `httpx` runtime dependency for GitHub REST API access.
- `TaskQuery.limit` is now honored by GitHub task listing; GitHub task list/count operations require `project_id`.

### Documentation and tests
- Replaced Asana examples and environment settings with a read-only GitHub live-validation flow.
- Updated provider, auth, project, task, relation, roadmap, and third-party dependency documentation.
- Added GitHub mapper, query, identifier, transport, client, and relation tests.
- Verified the read-only example against `depensee-dev/trackerkit`: two existing issues and their native `contains` relation were loaded without modifying GitHub data.

## [0.3.2] - 2026-07-18
### Fixed
- Yandex Tracker `list_relations`: fixed inverted direction of `BLOCKS` relations on trackers that return **localized** link labels (e.g. Russian "Зависит от" / "Блокирующая задача"). Such labels never match the configured English relationship values (`is dependent by` / `depends on`), so direction fell back to `direction == "outward"`, which put the *dependent* task as `source_task_id` instead of the *blocker*. The relation is now correctly directed blocker → blocked. Verified against live queue data (`ZIR-27` blocks `ZIR-81`).

### Notes
- Only the **read** path (`list_relations`) is affected. Relation **creation** (`create_relation` / `get_create_relationship`) was already correct and is unchanged; `YandexTrackerRelationMappingConfig` values are unchanged, so no configuration migration is required.
- `RELATES` and `CONTAINS` direction handling is unchanged.

## [0.3.1] - 2026-06-25

Bug-fix release focused on correct queue-scoped task retrieval and cheap task counting.

### Added
- `count_tasks(query)` across the stack: `TrackerClient.count_tasks`, the opt-in `TaskReadCapability.count_tasks` contract, and provider adapters — Jira via `search` with `maxResults=0` (reads `total` without mapping any issue) and Yandex Tracker via the dedicated `/issues/_count` endpoint.

### Fixed
- Yandex Tracker `list_tasks`: queue scoping is now encoded in the query DSL (`Queue: "KEY"`) instead of the SDK's top-level `queue` kwarg, which `/issues/_search` and `/issues/_count` ignore — previously tasks leaked across all queues. A client-side `project_id` filter was added as a safety net.
- Yandex Tracker `list_tasks`: removed manual paging that called `len()` on the SDK's lazy `PaginatedList` (which has no `__len__`); the transport now materializes the paginated iterator inside the worker thread.
- Yandex Tracker user mapping: read the already-loaded "short" representation (`as_dict()`) instead of lazy attribute access, avoiding an N+1 request storm when mapping a whole page of issues.

### Tests
- Updated Yandex query-policy tests for DSL-based queue scoping and combined filters.

## [0.3.0] - 2026-06-17

Stabilization release: faster, stricter, and significantly better tested.

### Breaking
- `AsanaClient.list_tasks` now requires `TaskQuery.project_id` (raises `ProviderCapabilityError` otherwise) — no more silent fan-out over all workspaces × projects.
- Jira `Workspace.id` is now a synthetic `"jira:<host>"` identifier instead of the base URL.
- `JiraMapper._to_user` / `YandexTrackerMapper._to_user` return `None` when no usable identifier exists (previously produced `User(id="None")`).
- `TrackerClient` no longer runs a connection diagnostic before every call; it is cached with a TTL (default 30s). Use `verify_each_call=True` to restore the old behavior.
- `connection_timeout` typed as `float` (was `int`) and validated up-front in the facade.

### Added
- `ConnectionErrorKind` enum (exported from `trackerkit`); `ConnectionDiagnostic.error_kind` is typed by it while preserving `str` comparisons.
- `TaskQuery.limit` — soft pagination cap (honored by Asana).
- `TrackerClient.invalidate_connection_cache()` and constructor parameters `connection_check_ttl`, `verify_each_call`.
- `TaskTrackerClientFactory.register(...) / unregister(...)` — pluggable provider registry.

### Changed / Fixed
- JQL escaping for `project_id` / `assignee_id` / `status_id` in Jira queries.
- Jira `delete_task` and `update_task`: fewer round-trips.
- Jira `update_project`: private SDK usage isolated in a single annotated helper.
- Yandex `list_tasks`: `assignee`, `status`, `updated_since` pushed into the server-side query string.

### Tooling / Tests
- `[tool.ruff]` and `[tool.pytest.ini_options]` configured in `pyproject.toml`; `pytest-asyncio` added to dev deps.
- 73 unit tests covering mappers, query builders, relation policies, relation mapping config, error kinds, the connection guard, and the factory.

### Docs
- New `TECH_ROADMAP.md`.
- Updated `README.md`, `docs/auth.md`, `docs/projects.md`, `docs/tasks.md`.
