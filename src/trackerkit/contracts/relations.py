from abc import ABC, abstractmethod
from collections.abc import Iterable

from trackerkit.domain.models import (
    CreateRelationInput,
    Relation,
    UpdateRelationInput,
)
from trackerkit.domain.results import RelationBatch


class RelationReadCapability(ABC):
    @abstractmethod
    async def list_relations(self, task_id: str) -> list[Relation]:
        raise NotImplementedError

    async def list_relations_many(self, task_ids: Iterable[str]) -> RelationBatch:
        raise NotImplementedError


class RelationWriteCapability(RelationReadCapability):
    @abstractmethod
    async def create_relation(self, payload: CreateRelationInput) -> Relation:
        raise NotImplementedError

    @abstractmethod
    async def update_relation(
        self,
        relation_id: str,
        payload: UpdateRelationInput,
    ) -> Relation:
        raise NotImplementedError

    @abstractmethod
    async def delete_relation(self, relation_id: str) -> None:
        raise NotImplementedError


RelationCapability = RelationWriteCapability
