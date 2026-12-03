# Tasks

## Methods

```python
await client.get_task(task_id: str) -> Task
await client.list_tasks(query: TaskQuery | None = None) -> list[Task]
await client.count_tasks(query: TaskQuery | None = None) -> TaskCount
await client.create_task(payload: CreateTaskInput) -> TaskWriteResult
await client.update_task(task_id: str, payload: UpdateTaskInput) -> TaskWriteResult
await client.delete_task(task_id: str) -> None
```

## Task model

- `id`, `key`: provider-specific opaque identifiers;
- `title`, `description`, `project_id`;
- `status`: provider status; `state`: portable `open` / `done` derived from it;
- `priority`: `low`, `medium`, or `high`;
- `work_type`: `bug`, `feature`, `task`, or `refactor`;
- `assignee`, `reporter`;
- `created_at`, `updated_at`, `start_date`, `due_date`, `url`.

Task and relation IDs must remain opaque to host code. In particular, GitHub IDs are versioned handles containing issue and repository coordinates.

## Query

`TaskQuery` supports `project_id`, `assignee_id`, `status_id`, `updated_since`, and `limit`.

`limit` is now honored by all built-in providers:

- Jira passes it as `maxResults`;
- Yandex stops consuming the lazy paginated iterator after the requested number of rows;
- GitHub applies it after pull-request filtering.

Omitting `limit` allows full pagination. A non-positive limit returns an empty list without issuing a task-list request. The facade may still perform its configured connection diagnostic first.

Jira Cloud list and count require at least one restrictive filter (`project_id`, `assignee_id`, `status_id`, or `updated_since`). Data Center permits an unbounded query. GitHub list/count/create require repository scope through `project_id`; this avoids scanning every accessible repository.

## Count result and precision

```python
count = await client.count_tasks(TaskQuery(project_id=project_id))
print(count.value, count.is_exact)
```

`count_tasks()` no longer returns a bare integer:

| Provider | `TaskCount.value` | `is_exact` |
| --- | --- | --- |
| Jira Cloud | Result of `/search/approximate-count`; recent updates may not be immediately visible | `False` |
| Jira Server / Data Center | Legacy search `total` | `True` |
| Yandex Tracker | Dedicated issue-count endpoint | `True` |
| GitHub | Issue search `total_count` | `True` |

Callers that enforce a hard limit must not treat an approximate Jira Cloud count as a guarantee. Recheck the number of materialized tasks after listing.

## Write result

Create and update return `TaskWriteResult`:

```python
result = await client.create_task(
    CreateTaskInput(
        title="Prepare release notes",
        description="Draft the release notes",
        project_id="123456789",
        due_date=deadline,
    )
)

created = result.task
for issue in result.field_issues:
    print("Requested but not applied:", issue.field, issue.reason)
```

`ignored_fields` remains a tuple of `TaskField` values: `title`, `description`, `assignee_id`, `status_id`, `state`, `priority`, `work_type`, `start_date`, or `due_date`.

`field_issues` is the matching structured diagnostic list. Each `TaskFieldIssue` contains `field` and `reason`:

- `field_not_found`: the provider/owner has no matching writable field or issue type;
- `option_missing`: the requested canonical priority or work type is absent from the provider catalog;
- `unsupported`: the field has no stable canonical write mapping, such as Jira `start_date`;
- `transition_unavailable`: no usable provider transition was found for the requested state;
- `not_applied`: the value differs after the operation, but a more specific cause cannot be established reliably.

The result is built by comparing explicitly requested values with the task read back from the provider, then attaching reasons from the adapter decision points. It distinguishes an unapplied field from a field that is simply empty. Unprovided update fields are not reported. A transport or permission failure while reading a required catalog raises its normalized error instead of being converted into a missing option.

Examples:

- Jira has no stable canonical start field, so a requested `start_date` is reported as ignored;
- GitHub reports priority/work type/dates when the repository owner lacks the matching issue type or issue field;
- an unavailable priority mapping or status transition is visible instead of silently disappearing.

An omitted update field stays unchanged. Explicit `None` clears assignee and dates only where the provider supports clearing. `status_id` and `state` are mutually exclusive.

Yandex SDK updates automatically send the issue version in `If-Match`; a stale update is normalized to `ConflictError`. Jira and GitHub do not expose a common optimistic-concurrency guarantee through this contract. Multi-step writes are not provider transactions.

## Canonical priority and work type

Unknown provider values return `None`; aliases and localized labels are not guessed.

| Canonical value | Jira | Yandex Tracker (stable keys) | GitHub |
| --- | --- | --- | --- |
| `priority=low` | `Lowest`, `Low` | `trivial`, `minor` | `Low` |
| `priority=medium` | `Medium` | `normal` | `Medium` |
| `priority=high` | `High`, `Highest` | `major`, `critical`, `blocker` | `High` |
| `work_type=bug` | `Bug` | `bug` | `Bug` |
| `work_type=feature` | `Story` | `story`, `improvement`, `newFeature` | `Feature` |
| `work_type=task` | `Task`, `Sub-task` | `task`, `subtask` | `Task` |
| `work_type=refactor` | `Refactor`, `Refactoring` | `refactor`, `refactoring` | `Refactor` |

Jira reads `priority.name` and `issuetype.name`. Yandex reads stable object keys. GitHub reads native issue `type.name` and the single-select issue field `Priority` from `issue_field_values`.

## GitHub mapping and limits

- `Task` maps to an issue; pull requests are excluded.
- `Task.key` is `owner/repository#number`; `Task.project_id` is the numeric repository ID.
- `User.id` is the GitHub login.
- Only `open` and `closed` statuses are supported. GitHub Projects status fields are not issue workflow states.
- `start_date` maps to `Start date`; `due_date` maps to `Due date`, then `Target date` as fallback.
- Priority and dates use issue fields owned by the repository owner. Missing fields or permissions produce an ignored-field result on writes.
- `work_type` uses enabled repository issue types (`Bug`, `Feature`, `Task`, or `Refactor`).
- Creating a done issue is create followed by close.
- `delete_task()` uses the GraphQL `deleteIssue` mutation and the issue `node_id`. Personal repositories allow deletion only for the account owner; organization repositories require an admin/owner account and issue deletion enabled for the organization. See [GitHub issue deletion rules](https://docs.github.com/en/issues/tracking-your-work-with-issues/administering-issues/deleting-an-issue).
- Updating `assignee_id` replaces the assignee set with zero or one login, consistent with the canonical single-assignee model.
- Multiple provider assignees collapse to the first on read.
- A metadata-only update uses the already-read issue plus `issue_field_values` returned by the write endpoint. It does not repeat `GET issue` or preload values replaced by that response. Updates to the main issue payload retain the required readback, and a missing write response still falls back to reading current field values.

## Provider mapping

| Shared entity | Jira | Yandex Tracker | GitHub |
| --- | --- | --- | --- |
| `Task` | issue / work item | issue inside queue | issue inside repository |
| `Status` | workflow status | queue workflow status | `open` / `closed` state |
| `User.id` | account ID | provider user ID / login | login |
| `Task.project_id` | Jira project | queue key | numeric repository ID |

Yandex Tracker does not support direct issue deletion through this adapter. Some status transitions depend on provider-specific rules and permissions.

## Sources

- [Jira issue search](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-search/)
- [Jira issue linking model](https://developer.atlassian.com/cloud/jira/platform/issue-linking-model/)
- [Yandex Tracker issue links](https://yandex.ru/support/tracker/en/api-ref/issues/link-issue)
- [GitHub Issues](https://docs.github.com/en/rest/issues/issues)
