# trackerkit

Unified async client library for Jira, Yandex Tracker, and GitHub integrations.

## Status

- early-stage internal library;
- current package version: **0.5.1**;
- maintained providers: Jira, Yandex Tracker, GitHub Issues;
- API and provider coverage may continue to evolve.

Version 0.5.0 is a breaking release focused on concurrency, lifecycle, Jira Cloud support, and explicit result semantics. See [migration from 0.4.x](docs/migration-0.5.md) and [CHANGELOG.md](CHANGELOG.md). Asana was removed in 0.4.0.

## Installation

```bash
pip install trackerkit
```

Install from a Git tag:

```bash
pip install "git+https://github.com/depensee-dev/trackerkit.git@v0.5.1"
```

For local development:

```bash
poetry install
# or
pip install .
```

## Goals

- provide one async contract for supported task trackers;
- hide provider SDK, HTTP, retry, and concurrency details from the host;
- expose shared entities and explicit provider capabilities;
- make connection and resource lifecycle safe under concurrent use;
- keep provider-specific behavior in provider adapters.

## Current scope

- shared models for workspaces, projects, tasks, users, comments, statuses, and relations;
- project and task reads/writes subject to documented provider limits;
- relation CRUD and bounded batch relation reads with per-task failures;
- exactness-aware task counts;
- explicit ignored fields and structured field-issue reasons in task write results;
- runtime operation discovery through `client.supports(...)`;
- single-flight connection checks with generation-safe invalidation;
- serialized synchronous SDK transports and coordinated asynchronous shutdown;
- Jira Cloud enhanced search and Data Center legacy search through separate strategies;
- provider factory with string-based extension IDs.

GitHub repository writes and user listing remain unsupported. Yandex direct issue deletion remains unsupported. Comments can be listed and created for all three providers.

## Quick start

```python
from trackerkit import (
    ExecutionOptions,
    GitHubAuthConfig,
    TaskQuery,
    TrackerClient,
)

async with TrackerClient(
    GitHubAuthConfig(access_token="secret"),
    execution=ExecutionOptions(max_concurrency=10),
) as client:
    projects = await client.list_projects()
    tasks = await client.list_tasks(TaskQuery(project_id=projects[0].id))
    relations = await client.list_relations_many(task.id for task in tasks)

    for relation in relations.relations:
        print(relation)
    for task_id, error in relations.failures.items():
        print(f"Could not read {task_id}: {error}")
```

Configuration is split by responsibility:

- `ProviderAuthConfig`: provider, endpoint, credentials;
- `ProviderOptions`: provider-specific behavior;
- `ConnectionOptions`: timeouts and connection checks;
- `ExecutionOptions`: concurrency and retries.

Jira Cloud uses `email + api_token` with Basic authentication. Jira Server/Data Center uses `access_token` with Bearer authentication. See [docs/auth.md](docs/auth.md).

## Result semantics

### Counts

`count_tasks()` returns `TaskCount(value, is_exact)`. Jira Cloud uses the approximate-count endpoint and returns `is_exact=False`; the other built-in count paths return exact values.

### Task writes

`create_task()` and `update_task()` return `TaskWriteResult`:

```python
result = await client.create_task(payload)
created = result.task
for issue in result.field_issues:
    print(issue.field, issue.reason)
```

`ignored_fields` identifies explicitly requested fields that were not applied. The matching `field_issues` list adds structured reasons: missing fields/options, unsupported mappings, unavailable transitions, or an honest `not_applied` fallback. Permission and catalog transport failures raise their normalized provider errors instead of being disguised as missing fields.

### Relation batches

`list_relations_many()` returns `RelationBatch(relations, failures)`. Relations are deduplicated by semantic edge; failures are normalized per-task `TrackerClientError` instances. A partial failure does not discard successful reads.

## Internal architecture

- `TrackerClient` implements `TaskTrackerClient` and delegates provider operations through an operation gate and `ConnectionGuard`.
- `ConnectionGuard` owns TTL caching, single-flight probes, and invalidation generations.
- `OperationGate` prevents new work during shutdown and waits for active operations.
- `SyncSdkExecutor` serializes Jira/Yandex SDK access and prevents a cancelled coroutine from racing the remaining worker-thread call with shutdown.
- Jira search is split into Cloud and Data Center strategies.
- Provider adapters are split into `config`, `transport`, `queries`, `mappers`, `relations`, and `errors`.
- Provider-specific relation mappings live in their provider packages, not in shared domain models.
- GitHub uses native async REST via `httpx`, including sub-issues, dependencies, and related issues.

## Package layout

```text
docs/
examples/
src/
└── trackerkit/
    ├── contracts/       # auth, options, and capability ports
    ├── domain/          # shared models, results, enums, and errors
    ├── factory/         # provider registry
    ├── providers/       # Jira, Yandex Tracker, GitHub
    ├── connection.py    # connection guard
    ├── _execution.py    # operation gate and sync SDK executor
    └── tracker_client.py
tests/
└── contract/           # cross-provider contract and capability tests
```

## Service integration

- Construct typed auth configs explicitly in the host.
- Keep provider options separate from credentials.
- Use one client inside one asyncio event loop.
- Close clients with `async with` or `close()` for every provider, not only GitHub.
- Do not use approximate counts as a hard quota guarantee.
- Treat `ignored_fields` and batch `failures` as part of the result, not as logging noise.

The library does not load `.env` files. Only examples load them for manual development. `JiraOptions.from_env()` is an opt-in helper, not the primary configuration path.

## Documentation

- [Authentication, options, concurrency, and lifecycle](docs/auth.md)
- [Workspaces and projects](docs/projects.md)
- [Tasks, counts, and write results](docs/tasks.md)
- [Relations, batching, mapping, and replacement](docs/relations.md)
- [Migration from 0.4.x to 0.5.0](docs/migration-0.5.md)
- [ROADMAP.md](ROADMAP.md)
- [TECH_ROADMAP.md](TECH_ROADMAP.md)
- [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)

## Examples

- `examples/jira_example.py`: Jira auth selection, project/task flow, relation flow, ignored fields, and cleanup;
- `examples/yandex_example.py`: temporary queue, tasks, relations, ignored fields, and cleanup;
- `examples/github_example.py`: existing repository, four tasks, task update, relations, and cleanup.

Examples use environment variables and interactive pauses before external writes.

The GitHub example requires `Issues: write` for task/comment/relation writes. Its `delete_task()` cleanup uses `deleteIssue`: personal repositories allow deletion only for the account owner, while organization repositories require an admin/owner account and issue deletion enabled for the organization. The token must include the repository and any required SSO authorization.

Common Jira variables:

- `JIRA_BASE_URL`;
- `JIRA_EMAIL` + `JIRA_API_TOKEN` for Cloud Basic auth;
- `JIRA_TOKEN` for Server/Data Center Bearer auth;
- `JIRA_DEPLOYMENT=auto|cloud|data_center`;
- `JIRA_RELATES_LINK_TYPES`, `JIRA_BLOCKS_LINK_TYPES`, `JIRA_CONTAINS_LINK_TYPES`, `JIRA_CONTAINS_MODE`.

Yandex uses `YANDEX_TOKEN`, `YANDEX_CLOUD_ORG_ID` or `YANDEX_ORG_ID`. GitHub uses `GITHUB_TOKEN` and `GITHUB_REPOSITORY`; optional overrides are `GITHUB_API_URL` and `GITHUB_API_VERSION`.

## Entity mapping

| Shared entity | Jira | Yandex Tracker | GitHub |
| --- | --- | --- | --- |
| `Workspace` | one Jira instance | organization context | user or organization |
| `Project` | native project | queue | repository |
| `Task` | issue / work item | issue in queue | issue, excluding pull requests |
| `Status` | workflow status | queue workflow status | `open` / `closed` |
| `User` | account ID | provider user ID / login | login |
| `Relation` | issue link or hierarchy | native issue link | related issue, dependency, or sub-issue |

Core relation values remain `relates`, `blocks`, and `contains`. Provider-specific variants stay outside the public enum.

## Development

Python 3.12+ and Poetry are required. The import root is `src`.

```bash
poetry run pytest
poetry run ruff check .
poetry run ruff format --check .
python -m pip wheel . --no-deps
```
