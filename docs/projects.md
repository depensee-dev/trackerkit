# Workspaces and projects

## Methods

```python
await client.list_workspaces() -> list[Workspace]
await client.get_project(project_id: str) -> Project
await client.list_projects(workspace_id: str | None = None) -> list[Project]
await client.create_project(payload: CreateProjectInput) -> Project
await client.update_project(project_id: str, payload: UpdateProjectInput) -> Project
await client.delete_project(project_id: str) -> None
```

## Canonical mapping

`Project` is the main operational task container, not necessarily the provider entity literally named “project”.

| Shared entity | Jira | Yandex Tracker | GitHub |
| --- | --- | --- | --- |
| `Workspace` | integration container for one Jira instance | organization context | user or organization owning repositories |
| `Project` | Jira project | queue | repository |
| `Task` container | project | queue | repository |

Yandex Tracker has a separate native `project` entity above queues. It is intentionally not part of the current shared contract. GitHub Projects boards are many-to-many and are not equivalent to repository-backed `Project` objects.

## Identifiers

### Workspace

- Jira: synthetic `jira:<host>`; it is not an API endpoint;
- Yandex Tracker: `cloud_org_id`, `org_id`, or `yandex-tracker` fallback;
- GitHub: `github:user:<id>` or `github:org:<id>`.

### Project

- Jira: provider project ID; `key` retains the project key;
- Yandex Tracker: queue key when available; `key` repeats it;
- GitHub: stable numeric repository ID as a string; `key` is `owner/repository`.

IDs are opaque to callers. `CreateProjectInput` and `UpdateProjectInput` contain `name`, optional `key`, `description`, and (create only) `workspace_id`.

## Capabilities

- All providers implement workspace and project reads.
- Jira supports project create/update/delete subject to permissions and instance configuration.
- Yandex project writes create, update, and delete queues. Queue creation derives required workflow defaults from an existing queue and can raise `ProviderCapabilityError` when those defaults or permissions are unavailable.
- GitHub repository create/update/delete is intentionally unsupported and raises `ProviderCapabilityError`.

Use `client.supports(...)` for operation-level discovery. It does not replace permission checks or provider-specific validation.

Jira partial project update uses trackerkit's own authenticated HTTP client rather than private `JIRA._get_url` / `JIRA._session` APIs. Base URLs with a context path are preserved.

## Example

```python
from trackerkit import GitHubAuthConfig, TrackerClient

async with TrackerClient(
    GitHubAuthConfig(access_token="secret"),
) as client:
    workspaces = await client.list_workspaces()
    projects = await client.list_projects()
    project = await client.get_project(projects[0].id)
```

## Sources

- [Jira projects overview](https://www.atlassian.com/software/jira/guides/projects/overview)
- [Yandex Tracker queues](https://yandex.ru/support/tracker/en/queue-intro)
- [Yandex Tracker native projects](https://yandex.ru/support/tracker/en/api-ref/projects/get-project)
- [GitHub repositories](https://docs.github.com/en/rest/repos/repos)
