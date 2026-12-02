import asyncio
from collections.abc import Iterable

from trackerkit.contracts.task_tracker_client import TaskTrackerClient
from trackerkit.domain.enums import Capability, Provider, RelationType
from trackerkit.domain.errors import ProviderCapabilityError, ProviderError, TrackerClientError
from trackerkit.domain.models import (
    Comment,
    CreateCommentInput,
    CreateRelationInput,
    Relation,
    TaskQuery,
    UpdateRelationInput,
    User,
)
from trackerkit.domain.results import RelationBatch, TaskCount


class BaseTaskTrackerAdapter(TaskTrackerClient):
    provider: Provider | str = "provider"
    provider_name = "provider"
    supported_capabilities = frozenset(
        {
            Capability.LIST_RELATIONS_MANY,
        }
    )

    def __init__(self, *, max_concurrency: int = 1) -> None:
        self._batch_semaphore = asyncio.Semaphore(max_concurrency)
        self._relation_update_lock = asyncio.Lock()

    @property
    def capabilities(self) -> frozenset[Capability]:
        return self.supported_capabilities

    def _unsupported(self, operation: str) -> ProviderCapabilityError:
        return ProviderCapabilityError(
            f"{self.provider_name} does not support '{operation}' in this adapter."
        )

    async def count_tasks(self, query: TaskQuery | None = None) -> TaskCount:
        raise self._unsupported("count_tasks")

    async def list_users(self) -> list[User]:
        raise self._unsupported("list_users")

    async def list_comments(self, task_id: str) -> list[Comment]:
        raise self._unsupported("list_comments")

    async def create_comment(self, payload: CreateCommentInput) -> Comment:
        raise self._unsupported("create_comment")

    async def list_relations(self, task_id: str) -> list[Relation]:
        raise self._unsupported("list_relations")

    async def list_relations_many(self, task_ids: Iterable[str]) -> RelationBatch:
        unique_task_ids = tuple(dict.fromkeys(task_ids))

        async def read(task_id: str) -> list[Relation]:
            async with self._batch_semaphore:
                return await self.list_relations(task_id)

        results = await asyncio.gather(
            *(read(task_id) for task_id in unique_task_ids),
            return_exceptions=True,
        )
        relations: dict[tuple[str, str, RelationType], Relation] = {}
        failures: dict[str, TrackerClientError] = {}
        for task_id, result in zip(unique_task_ids, results, strict=True):
            if isinstance(result, BaseException):
                if not isinstance(result, TrackerClientError):
                    raise result
                failures[task_id] = result
                continue
            for relation in result:
                key = (
                    relation.source_task_id,
                    relation.target_task_id,
                    relation.relation_type,
                )
                relations[key] = relation
        return RelationBatch(relations=tuple(relations.values()), failures=failures)

    async def create_relation(self, payload: CreateRelationInput) -> Relation:
        raise self._unsupported("create_relation")

    async def update_relation(
        self,
        relation_id: str,
        payload: UpdateRelationInput,
    ) -> Relation:
        raise self._unsupported("update_relation")

    async def _replace_relation(
        self,
        relation_id: str,
        payload: UpdateRelationInput,
    ) -> Relation:
        async with self._relation_update_lock:
            created = await self.create_relation(
                CreateRelationInput(
                    source_task_id=payload.source_task_id,
                    target_task_id=payload.target_task_id,
                    relation_type=payload.relation_type,
                )
            )
            if created.id == relation_id:
                return created
            try:
                await self.delete_relation(relation_id)
            except Exception as delete_error:
                rollback_error: Exception | None = None
                if created.id is not None and created.id != relation_id:
                    try:
                        await self.delete_relation(created.id)
                    except Exception as error:
                        rollback_error = error
                if created.id is None:
                    detail = "the old relation remains, but the new relation has no delete handle"
                elif rollback_error is not None:
                    detail = f"rollback also failed: {rollback_error}"
                else:
                    detail = "the new relation was rolled back; the old relation remains"
                raise ProviderError(
                    f"Could not finish replacing relation '{relation_id}': {delete_error}; {detail}."
                ) from delete_error
            return created

    async def delete_relation(self, relation_id: str) -> None:
        raise self._unsupported("delete_relation")
