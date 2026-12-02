# Relations

## Methods

```python
await client.list_relations(task_id: str) -> list[Relation]
await client.list_relations_many(task_ids: Iterable[str]) -> RelationBatch
await client.create_relation(payload: CreateRelationInput) -> Relation
await client.update_relation(relation_id: str, payload: UpdateRelationInput) -> Relation
await client.delete_relation(relation_id: str) -> None
```

## Core relation types

- `relates`: weak semantic connection without dependency semantics;
- `blocks`: directed dependency where `source_task_id` blocks `target_task_id`;
- `contains`: structural parent-child relation where the source contains the target.

Provider-native variants such as duplicates, clones, epics, and custom hierarchy levels are intentionally outside the public `RelationType` enum.

`Relation.id` is an opaque provider handle. GitHub IDs are versioned; Jira structural hierarchy and issue-link IDs have different forms; Yandex IDs may include issue and link coordinates. Host code must not parse or construct them.

## Default provider mapping

| Shared relation | Jira default | Yandex Tracker default | GitHub |
| --- | --- | --- | --- |
| `relates` | issue link type `Relates` | native `relates` | native `relates_to` |
| `blocks` | issue link type `Blocks` | `is dependent by` / `depends on` | `blocked_by` / `blocking` |
| `contains` | structural hierarchy (`parent` / subtask) | `is parent task for` / `is subtask for` | parent issue / sub-issues |

GitHub `relates` is symmetric and canonicalized by global issue ID. For `source blocks target`, GitHub adds the source as a `blocked_by` dependency of the target. Adding a sub-issue uses `replace_parent=False` and never silently replaces an existing parent.

## Batch reads

```python
batch = await client.list_relations_many(task_ids)

for relation in batch.relations:
    print(relation)

for task_id, error in batch.failures.items():
    print(f"Could not read {task_id}: {error}")
```

`RelationBatch` contains:

- `relations`: a tuple deduplicated by `(source_task_id, target_task_id, relation_type)`;
- `failures`: a mapping from task ID to the normalized `TrackerClientError` raised for that task.

A failure for one task does not discard relations read for other tasks. The method preserves relations pointing outside `task_ids`; filtering edges to an on-board subset is a host application policy.

Batch reads bound high-level task reads and transport requests. Jira/Yandex execute sequentially per client; GitHub uses the configured concurrency. The single `list_relations(task_id)` GitHub operation still fans out to parent, sub-issues, both dependency directions, and related issues.

## Jira relation options

Provider-specific mapping lives in `JiraOptions`, not in the shared domain:

```python
from trackerkit import (
    JiraAuthConfig,
    JiraContainsMode,
    JiraLinkTypeMapping,
    JiraOptions,
    JiraRelationMappingConfig,
    RelationType,
    TrackerClient,
)

options = JiraOptions(
    relation_mapping=JiraRelationMappingConfig(
        contains_mode=JiraContainsMode.HYBRID,
        contains_link_mappings=(
            JiraLinkTypeMapping(
                relation_type=RelationType.CONTAINS,
                type_name="Contains",
                outward_label="contains",
                inward_label="is contained by",
            ),
        ),
    )
)

client = TrackerClient(
    JiraAuthConfig(
        base_url="https://jira.example.com",
        access_token="personal-access-token",
    ),
    options=options,
)
```

`JiraOptions.from_env()` supports `JIRA_DEPLOYMENT` and these mapping keys:

- `JIRA_RELATES_LINK_TYPES`;
- `JIRA_BLOCKS_LINK_TYPES`;
- `JIRA_CONTAINS_LINK_TYPES`;
- `JIRA_CONTAINS_MODE`.

Link values use `Type;Another type` or the stricter `Type|outward label|inward label` form. When contains mappings are provided without an explicit mode, `custom_link_mapping` is selected.

Modes:

- `structural_hierarchy` (default): read/create contains through issue hierarchy;
- `custom_link_mapping`: use only configured issue links for contains;
- `hybrid`: read both models; create uses hierarchy first.

Deleting or replacing a structural Jira `contains` relation is intentionally rejected because safe generic parent removal is not reliable across Jira configurations. For full contains CRUD, configure a dedicated custom link type.

## Yandex relation options

`YandexTrackerOptions.relation_mapping` overrides native outward/inward values for the three canonical relation types. Creation always uses the configured outward value from source to target.

## Replacement semantics

`update_relation()` means replace. It no longer blindly deletes the old relation first:

1. replacements are serialized per client;
2. the new relation is created;
3. if the provider returns the old ID, the operation is treated as an idempotent no-op;
4. otherwise the old relation is deleted;
5. if old deletion fails, the adapter attempts to delete the new relation and restore the original state.

If compensation fails or the new relation has no delete handle, `ProviderError` explicitly reports that provider state may contain both relations.

This is safer than delete-first, but it is **not a distributed transaction** and cannot prevent every race with other clients or external editors. Provider uniqueness constraints still apply.

## Capability summary

| Provider | Relations | Users | Comments |
| --- | --- | --- | --- |
| Jira | implemented for core types, subject to structural-contains limits | not implemented | list and create |
| Yandex Tracker | implemented for core types | not implemented | list and create |
| GitHub | implemented for core types | not implemented | list and create |

Use `client.supports(Capability.LIST_RELATIONS_MANY)` for runtime discovery.

## Sources

- [Jira issue linking model](https://developer.atlassian.com/cloud/jira/platform/issue-linking-model/)
- [Yandex Tracker issue links](https://yandex.ru/support/tracker/en/api-ref/issues/link-issue)
- [GitHub related issues](https://docs.github.com/en/rest/issues/issues)
- [GitHub issue dependencies](https://docs.github.com/en/rest/issues/issue-dependencies)
- [GitHub sub-issues](https://docs.github.com/en/rest/issues/sub-issues)
