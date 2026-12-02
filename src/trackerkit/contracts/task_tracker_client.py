from trackerkit.contracts.comments import CommentCapability
from trackerkit.contracts.connection import ConnectionCapability
from trackerkit.contracts.projects import (
    ProjectReadCapability,
    ProjectWriteCapability,
    WorkspaceCapability,
)
from trackerkit.contracts.relations import RelationWriteCapability
from trackerkit.contracts.tasks import TaskReadCapability, TaskWriteCapability
from trackerkit.contracts.users import UserCapability
from trackerkit.domain.enums import Capability, Provider


class TaskTrackerClient(
    ConnectionCapability,
    TaskReadCapability,
    TaskWriteCapability,
    WorkspaceCapability,
    ProjectReadCapability,
    ProjectWriteCapability,
    UserCapability,
    CommentCapability,
    RelationWriteCapability,
):
    @property
    def provider(self) -> Provider | str:
        raise NotImplementedError

    @property
    def capabilities(self) -> frozenset[Capability]:
        raise NotImplementedError

    def supports(self, capability: Capability | str) -> bool:
        return Capability(capability) in self.capabilities
