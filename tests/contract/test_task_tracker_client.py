import pytest

from trackerkit.contracts.auth import (
    GitHubAuthConfig,
    JiraAuthConfig,
    YandexTrackerAuthConfig,
)
from trackerkit.contracts.task_tracker_client import TaskTrackerClient
from trackerkit.domain.enums import Capability
from trackerkit.domain.errors import ProviderCapabilityError
from trackerkit.domain.models import CreateProjectInput
from trackerkit.providers.github.client import GitHubClient
from trackerkit.providers.yandex_tracker.client import YandexTrackerClient
from trackerkit.tracker_client import TrackerClient


def _configs():
    return [
        JiraAuthConfig(
            base_url="https://jira.example.com",
            email="user@example.com",
            api_token="token",
        ),
        YandexTrackerAuthConfig(token="token", org_id="org"),
        GitHubAuthConfig(access_token="token"),
    ]


@pytest.mark.parametrize("config", _configs())
def test_facade_and_adapters_satisfy_common_contract(config) -> None:
    facade = TrackerClient(config)
    adapter = facade._client

    assert isinstance(facade, TaskTrackerClient)
    assert isinstance(adapter, TaskTrackerClient)
    assert facade.supports(Capability.LIST_TASKS)
    assert facade.supports(Capability.LIST_RELATIONS_MANY)
    assert not facade.supports(Capability.LIST_USERS)


@pytest.mark.parametrize("config", _configs())
@pytest.mark.asyncio
async def test_list_users_is_explicitly_unsupported(config) -> None:
    client = TrackerClient(config)._client

    with pytest.raises(ProviderCapabilityError):
        await client.list_users()


@pytest.mark.asyncio
async def test_provider_specific_capability_matrix() -> None:
    github = GitHubClient(GitHubAuthConfig(access_token="token"))
    yandex = YandexTrackerClient(YandexTrackerAuthConfig(token="token", org_id="org"))

    assert not github.supports(Capability.CREATE_PROJECT)
    assert not yandex.supports(Capability.DELETE_TASK)
    with pytest.raises(ProviderCapabilityError):
        await github.create_project(CreateProjectInput(name="demo"))
    with pytest.raises(ProviderCapabilityError):
        await yandex.delete_task("ISSUE-1")


@pytest.mark.parametrize("config", _configs())
@pytest.mark.asyncio
async def test_all_clients_close_idempotently(config) -> None:
    client = TrackerClient(config)

    await client.close()
    await client.close()
