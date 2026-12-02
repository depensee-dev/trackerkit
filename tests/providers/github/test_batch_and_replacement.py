from unittest.mock import AsyncMock

import pytest

from trackerkit.contracts.auth import GitHubAuthConfig
from trackerkit.domain.enums import RelationType
from trackerkit.domain.errors import ProviderError
from trackerkit.domain.models import Relation, UpdateRelationInput
from trackerkit.providers.github.client import GitHubClient


def _relation(relation_id: str, source: str = "A", target: str = "B") -> Relation:
    return Relation(
        id=relation_id,
        source_task_id=source,
        target_task_id=target,
        relation_type=RelationType.RELATES,
    )


@pytest.mark.asyncio
async def test_batch_deduplicates_relations_and_collects_failures() -> None:
    client = GitHubClient(GitHubAuthConfig(access_token="secret"))
    client.list_relations = AsyncMock(
        side_effect=[
            [_relation("shared"), _relation("a", target="C")],
            [_relation("shared"), _relation("b", source="B", target="C")],
            ProviderError("denied"),
        ]
    )

    batch = await client.list_relations_many(["A", "B", "C"])

    assert {relation.id for relation in batch.relations} == {"shared", "a", "b"}
    assert set(batch.failures) == {"C"}
    assert isinstance(batch.failures["C"], ProviderError)


@pytest.mark.asyncio
async def test_relation_replacement_creates_before_deleting_old() -> None:
    client = GitHubClient(GitHubAuthConfig(access_token="secret"))
    calls: list[str] = []

    async def create(payload):
        calls.append("create-new")
        return _relation("new", payload.source_task_id, payload.target_task_id)

    async def delete(relation_id: str) -> None:
        calls.append(f"delete-{relation_id}")

    client.create_relation = AsyncMock(side_effect=create)
    client.delete_relation = AsyncMock(side_effect=delete)

    result = await client.update_relation(
        "old",
        UpdateRelationInput(
            source_task_id="A",
            target_task_id="C",
            relation_type=RelationType.RELATES,
        ),
    )

    assert result.id == "new"
    assert calls == ["create-new", "delete-old"]


@pytest.mark.asyncio
async def test_relation_replacement_rolls_back_new_when_old_delete_fails() -> None:
    client = GitHubClient(GitHubAuthConfig(access_token="secret"))
    client.create_relation = AsyncMock(return_value=_relation("new"))

    async def delete(relation_id: str) -> None:
        if relation_id == "old":
            raise ProviderError("old delete failed")

    client.delete_relation = AsyncMock(side_effect=delete)

    with pytest.raises(ProviderError, match="old relation remains"):
        await client.update_relation(
            "old",
            UpdateRelationInput(
                source_task_id="A",
                target_task_id="C",
                relation_type=RelationType.RELATES,
            ),
        )

    assert client.delete_relation.await_args_list[0].args == ("old",)
    assert client.delete_relation.await_args_list[1].args == ("new",)


@pytest.mark.asyncio
async def test_relation_replacement_is_noop_when_provider_returns_same_id() -> None:
    client = GitHubClient(GitHubAuthConfig(access_token="secret"))
    client.create_relation = AsyncMock(return_value=_relation("old"))
    client.delete_relation = AsyncMock()

    result = await client.update_relation(
        "old",
        UpdateRelationInput(
            source_task_id="A",
            target_task_id="B",
            relation_type=RelationType.RELATES,
        ),
    )

    assert result.id == "old"
    client.delete_relation.assert_not_awaited()
