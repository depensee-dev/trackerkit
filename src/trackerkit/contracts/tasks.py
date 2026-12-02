from abc import ABC, abstractmethod

from trackerkit.domain.models import CreateTaskInput, Task, TaskQuery, UpdateTaskInput
from trackerkit.domain.results import TaskCount, TaskWriteResult


class TaskReadCapability(ABC):
    @abstractmethod
    async def get_task(self, task_id: str) -> Task:
        raise NotImplementedError

    @abstractmethod
    async def list_tasks(self, query: TaskQuery | None = None) -> list[Task]:
        raise NotImplementedError

    async def count_tasks(self, query: TaskQuery | None = None) -> TaskCount:
        raise NotImplementedError


class TaskWriteCapability(ABC):
    @abstractmethod
    async def create_task(self, payload: CreateTaskInput) -> TaskWriteResult:
        raise NotImplementedError

    @abstractmethod
    async def update_task(self, task_id: str, payload: UpdateTaskInput) -> TaskWriteResult:
        raise NotImplementedError

    @abstractmethod
    async def delete_task(self, task_id: str) -> None:
        raise NotImplementedError
