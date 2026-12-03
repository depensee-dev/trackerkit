# Authentication, configuration, and lifecycle

## Client construction

```python
TrackerClient(
    auth: ProviderAuthConfig,
    *,
    options: ProviderOptions | None = None,
    connection: ConnectionOptions | None = None,
    execution: ExecutionOptions | None = None,
)
```

Configuration is separated by responsibility:

- `auth` contains the provider, endpoint, and credentials;
- `options` contains provider-specific behavior such as Jira deployment and relation mapping;
- `connection` controls request timeouts and connection checks;
- `execution` controls transport concurrency and retries.

Auth configs reject unknown fields. They do not contain timeouts, concurrency, or retry settings.

## Common options

```python
from trackerkit import ConnectionOptions, ExecutionOptions

connection = ConnectionOptions(
    timeout_seconds=3.0,
    check_ttl_seconds=30.0,
    verify_each_call=False,
)
execution = ExecutionOptions(
    max_concurrency=None,
    max_retries=0,
)
```

- `timeout_seconds` applies to provider requests and must be positive.
- `check_ttl_seconds=0` disables the successful-check cache.
- `verify_each_call=True` forces a fresh check before every business operation.
- `max_concurrency=None` selects the provider default: `1` for Jira/Yandex and `10` for GitHub. Jira and Yandex accept only `1` or `None` because their synchronous SDK clients are serialized. GitHub accepts `1..100`.
- `max_retries=0` disables additional retries everywhere. Jira/Yandex pass the value to their SDK retry policy. GitHub retries only `GET` requests on network errors and HTTP `429`, `502`, `503`, or `504`; numeric `Retry-After` is honored. Non-idempotent GitHub writes are not automatically retried.

Invalid option values raise `ConfigurationError`.

## Jira

### Cloud with an Atlassian API token

```python
from trackerkit import (
    ConnectionOptions,
    JiraAuthConfig,
    JiraDeployment,
    JiraOptions,
    TrackerClient,
)

client = TrackerClient(
    JiraAuthConfig(
        base_url="https://your-domain.atlassian.net",
        email="you@example.com",
        api_token="secret",
    ),
    options=JiraOptions(deployment=JiraDeployment.CLOUD),
    connection=ConnectionOptions(timeout_seconds=10),
)
```

`email + api_token` selects HTTP Basic authentication, as required for Jira Cloud API tokens. An API token without `email` is rejected.

### Server / Data Center with a bearer PAT

```python
client = TrackerClient(
    JiraAuthConfig(
        base_url="https://jira.example.com",
        access_token="personal-access-token",
    )
)
```

`access_token` selects Bearer authentication. `email` is not accepted together with `access_token` because it would be unused.

### Deployment selection

`JiraOptions.deployment` accepts:

- `JiraDeployment.AUTO` (default): construct the SDK with `get_server_info=True` and select Cloud or Data Center behavior from `deploymentType`;
- `CLOUD`: skip the server-info request and use enhanced search directly;
- `DATA_CENTER`: skip the server-info request and use the legacy search API.

SDK construction, including the optional server-info request, runs in the worker thread rather than on the event loop.

Cloud search and count require at least one restrictive filter: `project_id`, `assignee_id`, `status_id`, or `updated_since`. Data Center retains unbounded JQL support.

### Server / Data Center and older instances

Server and Data Center are supported as a separate runtime path, not through Cloud compatibility shims:

- list/count uses the legacy `/rest/api/2/search` response and exact `total`;
- issue/project/comment/relation operations continue to use the Jira REST v2 methods rather than Cloud-only endpoints;
- `AUTO` selects Data Center whenever `deploymentType` is absent or is not exactly `Cloud`;
- `DATA_CENTER` skips `serverInfo`, which is useful for older instances or installations where that endpoint is restricted;
- Server/Data Center PATs use `access_token` with Bearer auth, as in 0.4.x.

The credential field migration is significant. A token previously passed as `api_token` for a Server PAT must move to `access_token`. If the old configuration contained `api_token + email` for a Server PAT, move the token to `access_token` and remove `email`; that pair now means Cloud Basic auth.

Support for every historical Jira version is not claimed. Compatibility depends on the instance exposing the documented REST v2 operations and accepting the configured auth method. Older-version live validation remains a separate environment-specific check.

## Yandex Tracker

```python
from trackerkit import TrackerClient, YandexTrackerAuthConfig

client = TrackerClient(
    YandexTrackerAuthConfig(
        token="oauth-token",
        org_id="your-org-id",
    )
)
```

Provide exactly one of `token` or `iam_token`, and exactly one of `org_id` or `cloud_org_id`. IAM tokens require `cloud_org_id`.

## GitHub

```python
from trackerkit import ExecutionOptions, GitHubAuthConfig, TrackerClient

client = TrackerClient(
    GitHubAuthConfig(
        access_token="secret",
        base_url="https://api.github.com",
        api_version="2026-03-10",
    ),
    execution=ExecutionOptions(max_concurrency=10),
)
```

Use a personal access token or a GitHub/OAuth App **user** access token. GitHub App installation tokens are not supported by the current `/user`, `/user/orgs`, and `/user/repos` discovery flow.

For read-only issue access, grant repository `Issues: read` and `Metadata: read`. Creating and updating issues, comments, and relations requires `Issues: write`. Writing issue-field values through `/repos/.../issues/.../issue-field-values` also uses repository `Issues: write`. For an organization-owned repository, discovering the priority/date field catalog through `/orgs/{org}/issue-fields` separately requires organization `Issue Fields: read`; organization ownership alone does not imply it. Repository access must include the target repository, and organization approval/SSO requirements still apply.

Permanent `delete_task()` has a separate permission boundary. In a personal-account repository, only the account owner can delete issues. In an organization repository, the account needs admin/owner permission and the organization must allow issue deletion. `Issues: write` alone is therefore not a guarantee that `delete_task()` will succeed.

The token must also include the target repository and, where applicable, be authorized for organization SSO. GitHub Enterprise compatibility must be checked separately when using a custom `base_url`.

### Required fine-grained PAT setup for an organization repository

Use a **fine-grained personal access token**, not a classic PAT. Select the organization as the resource owner and configure **Repository access → Only select repositories** with every repository the integration must use. **Public Repositories (read-only)** is not sufficient: it leaves the Repository permissions section empty and every issue write returns 403.

| Setting | Required value | Why |
| --- | --- | --- |
| Repository `Issues` | **Read and write** | Create/edit issues, comments, relations and issue-field values such as priority and dates |
| Repository `Metadata` | **Read** | Repository discovery and basic reads |
| Organization `Issue Fields` | **Read** | Read priority/date field IDs and option names through `/orgs/{org}/issue-fields` |
| Organization `Issue Types` | **Read** | Read the native issue type catalog used for `work_type` mapping |

Organization `Issue Fields: write` is **not** required: the integration reads the catalog but writes values on repository issues through repository `Issues: write`.

The token owner must also have push access to each target repository. If the organization requires fine-grained PAT approval, the token must be active/approved for that organization, and SSO authorization must be granted when the organization enforces it. Organization permissions alone never grant repository issue writes.

For permanent `delete_task()`, the organization setting **Allow repository administrators to delete issues for this organization** must allow the intended role. In a personal-account repository only the account owner can delete issues; in an organization repository the account needs admin/owner permission and organization issue deletion enabled. These restrictions are separate from the token permissions above.

Official permission references: [repository issue field values](https://docs.github.com/en/rest/issues/issue-field-values), [organization issue fields](https://docs.github.com/en/rest/orgs/issue-fields), and [organization issue types](https://docs.github.com/en/rest/orgs/issue-types). GitHub's `X-Accepted-GitHub-Permissions` response header is included in `trackerkit` errors when present and is the first thing to check on a 403.

A forbidden issue-field catalog response is not treated as an empty catalog. It raises `GitHubForbiddenError` with GitHub's message and `X-Accepted-GitHub-Permissions` when present. A genuine 404 still means that the optional catalog endpoint is unavailable.

## Provider options

Provider options live with their adapters, not in the shared domain models.

- `JiraOptions`: `deployment` and `relation_mapping`;
- `YandexTrackerOptions`: `relation_mapping`;
- `GitHubOptions`: currently empty.

`JiraOptions.from_env()` is an opt-in helper for examples and hosts that deliberately use environment configuration. Supported keys are `JIRA_DEPLOYMENT`, `JIRA_RELATES_LINK_TYPES`, `JIRA_BLOCKS_LINK_TYPES`, `JIRA_CONTAINS_LINK_TYPES`, and `JIRA_CONTAINS_MODE`. The library itself never loads `.env` files.

See [relations.md](relations.md) for mapping examples.

## Connection diagnostics and caching

```python
await client.check_connection() -> bool
await client.ensure_connection() -> None
await client.get_connection_diagnostic() -> ConnectionDiagnostic
client.invalidate_connection_cache() -> None
```

Business methods call the connection guard before provider operations.

- A successful check is cached for `check_ttl_seconds`.
- Concurrent cache misses share one in-flight check.
- A successful explicit `check_connection()` or `get_connection_diagnostic()` also populates the cache.
- Explicit diagnostics always perform a fresh provider probe; they do not return a cached diagnostic.
- Invalidation increments a generation counter, so completion of an older in-flight probe cannot restore stale success.
- A failed guarded check raises a normalized error based on `ConnectionDiagnostic.error_kind`.

## Concurrency and shutdown

Use one client within one asyncio event loop. Do not share an instance across event loops.

- Jira/Yandex serialize SDK calls, including lazy client construction and pagination.
- Cancellation of a facade operation waits for the underlying synchronous SDK call to finish before resources can be closed.
- GitHub limits concurrent HTTP requests per transport.
- `close()` and `async with` shutdown are idempotent. Shutdown stops new operations, waits for active operations, and then closes provider resources.
- Operations submitted after shutdown starts raise `ClientClosedError`.

```python
async with TrackerClient(
    GitHubAuthConfig(access_token="secret"),
) as client:
    await client.ensure_connection()
```

## Capabilities

```python
from trackerkit import Capability

if client.supports(Capability.LIST_RELATIONS_MANY):
    batch = await client.list_relations_many(task_ids)
```

`supports()` reports operation-level support. It does not prove that a particular project has a custom field or that the current token has permission. Unsupported operations still raise `ProviderCapabilityError`; `supports()` adds discovery rather than replacing exceptions.

## Errors

All expected provider failures derive from `TrackerClientError` (`TrackerKitError` remains an alias).

| Error | Meaning |
| --- | --- |
| `ConfigurationError` | Invalid credentials or client options |
| `AuthenticationError` | Authentication failed or access was denied |
| `ProviderCapabilityError` | The operation or provider-specific constraint is unsupported |
| `ProviderError` | Other provider or transport failure |
| `ConflictError` | A provider rejected a conflicting write, including Yandex `If-Match` failures |
| `RateLimitError` | Provider rate limit; optional `retry_after_seconds` is preserved |
| `ClientClosedError` | Operation was attempted after shutdown started |

Programming errors such as an invalid mapper assumption are not blanket-wrapped as provider errors.

## Factory extensions

`TaskTrackerClientFactory.register(provider, config_cls, client_cls)` accepts string provider IDs as well as built-in `Provider` values. A registered client receives the auth config plus `options`, `connection`, and `execution` keyword arguments and implements `TaskTrackerClient`. `TrackerClient` no longer coerces every provider ID into the built-in enum.
