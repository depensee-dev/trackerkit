# Migration from 0.4.x to 0.5.0

Version 0.5.0 intentionally changes client construction and several result types. It does not change canonical task/relation ID formats, relation direction, core enum values, or the read shapes of `Task`, `Project`, and `Relation`.

## Additive diagnostics in 0.5.1

Version 0.5.1 keeps the 0.5.0 result contracts and adds `TaskWriteResult.field_issues`:

```python
result = await client.update_task(task_id, payload)
for issue in result.field_issues:
    print(issue.field, issue.reason)
```

Each issue identifies a `TaskField` and a reason: `field_not_found`, `option_missing`, `unsupported`, `transition_unavailable`, or `not_applied`. The existing `ignored_fields` tuple is unchanged. A forbidden GitHub field-catalog read now raises the normalized provider error instead of being returned as an empty catalog.

## Constructor

Before:

```python
client = TrackerClient(
    provider="github",
    auth_data={"access_token": "secret"},
    connection_timeout=3,
    max_retries=0,
)
```

Now:

```python
from trackerkit import (
    ConnectionOptions,
    ExecutionOptions,
    GitHubAuthConfig,
    TrackerClient,
)

client = TrackerClient(
    GitHubAuthConfig(access_token="secret"),
    connection=ConnectionOptions(timeout_seconds=3),
    execution=ExecutionOptions(max_retries=0),
)
```

Removed constructor arguments and their replacements:

| 0.4.x | 0.5.0 |
| --- | --- |
| `provider=...` | `auth.provider`, normally inferred from the typed auth config |
| `auth_data={...}` | `JiraAuthConfig`, `YandexTrackerAuthConfig`, or `GitHubAuthConfig` |
| `connection_timeout` | `ConnectionOptions.timeout_seconds` |
| `connection_check_ttl` | `ConnectionOptions.check_ttl_seconds` |
| `verify_each_call` | `ConnectionOptions.verify_each_call` |
| `max_retries` | `ExecutionOptions.max_retries` |
| GitHub `auth_data["max_concurrency"]` | `ExecutionOptions.max_concurrency` |
| `relation_mapping=RelationMappingConfig(...)` | `options=JiraOptions(...)` or `YandexTrackerOptions(...)` |

`RelationMappingConfig` and `trackerkit.domain.relation_mapping` were removed. Relation mapping classes now live in `providers.jira.config` and `providers.yandex_tracker.config`; their commonly used names are still exported from the package root.

## Jira authentication

Jira Cloud API tokens now require `email` and use Basic auth:

```python
JiraAuthConfig(
    base_url="https://your-domain.atlassian.net",
    email="you@example.com",
    api_token="secret",
)
```

Use `access_token` without `email` for a Server/Data Center bearer PAT. The old behavior of treating every token as Bearer was removed.

`JiraOptions.deployment` selects `auto`, `cloud`, or `data_center`. Cloud list/count requires a restrictive task filter. Jira Cloud search uses enhanced search; Data Center retains the legacy endpoint.

### Existing Server / Data Center installations

Runtime support for Server/Data Center is retained. Use a bearer PAT through `access_token`:

```python
from trackerkit import JiraAuthConfig, JiraDeployment, JiraOptions, TrackerClient

client = TrackerClient(
    JiraAuthConfig(
        base_url="https://jira.example.com",
        access_token="personal-access-token",
    ),
    options=JiraOptions(deployment=JiraDeployment.DATA_CENTER),
)
```

Configuration compatibility with 0.4.x is intentionally not complete:

- `access_token` keeps the old Bearer behavior;
- an old Server PAT supplied as `api_token` without email must be moved to `access_token`;
- an old Server configuration with `api_token + email` must also move the token to `access_token` and remove email, because that pair now selects Cloud Basic auth.

`AUTO` treats a missing or non-Cloud `deploymentType` as Data Center. Explicit `DATA_CENTER` avoids the `serverInfo` request entirely for older or restricted installations. The legacy search/count response and exact `total` are covered by dedicated tests. No claim is made that every historical Jira release has been validated live.

## Task counts

Before:

```python
count: int = await client.count_tasks(query)
```

Now:

```python
result = await client.count_tasks(query)
count = result.value
```

Check `result.is_exact` before using the count as a hard guarantee. Jira Cloud returns `False` because Atlassian exposes an approximate count.

## Task writes

Before:

```python
task = await client.create_task(payload)
task = await client.update_task(task_id, payload)
```

Now:

```python
result = await client.create_task(payload)
task = result.task

result = await client.update_task(task_id, payload)
task = result.task
```

Inspect `result.ignored_fields` for requested fields that the provider did not apply. Hosts should no longer infer write success only from the returned task being non-null.

## Relation reads

The single-task `list_relations(task_id)` method remains. For multiple tasks, prefer:

```python
batch = await client.list_relations_many(task_ids)
relations = batch.relations
failures = batch.failures
```

The batch method deduplicates semantic edges and exposes per-task normalized failures. Filter relations to an on-board ID set in the host if required; trackerkit does not discard off-board endpoints automatically.

## Capabilities

`client.supports(Capability.<operation>)` provides operation discovery. Existing unsupported operations continue to raise `ProviderCapabilityError`; a capability check is optional.

New errors include `ConflictError`, `RateLimitError`, and `ClientClosedError`. They all derive from `TrackerClientError`, so existing broad error handlers can be retained while more specific handling is added.

## Concurrency and lifecycle

- Jira and Yandex now serialize calls on one SDK client. `ExecutionOptions.max_concurrency` must be `1` or `None` for these providers.
- GitHub concurrency moved from auth data to `ExecutionOptions`.
- Close every client, including Jira/Yandex, through `async with` or `close()`.
- Shutdown waits for active operations and rejects new ones with `ClientClosedError`.
- Concurrent connection-cache misses share a single provider probe. Invalidation during a probe is generation-safe.

No host-side provider locks should be necessary for ordinary facade use. Provider transactions across multiple writes still do not exist; relation replacement uses create-first plus best-effort compensation and documents its remaining failure modes.
