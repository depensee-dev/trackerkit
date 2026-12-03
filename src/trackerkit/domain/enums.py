from enum import Enum


class Provider(str, Enum):
    JIRA = "jira"
    YANDEX_TRACKER = "yandex_tracker"
    GITHUB = "github"


class Capability(str, Enum):
    LIST_WORKSPACES = "list_workspaces"
    GET_PROJECT = "get_project"
    LIST_PROJECTS = "list_projects"
    CREATE_PROJECT = "create_project"
    UPDATE_PROJECT = "update_project"
    DELETE_PROJECT = "delete_project"
    GET_TASK = "get_task"
    LIST_TASKS = "list_tasks"
    COUNT_TASKS = "count_tasks"
    CREATE_TASK = "create_task"
    UPDATE_TASK = "update_task"
    DELETE_TASK = "delete_task"
    LIST_USERS = "list_users"
    LIST_COMMENTS = "list_comments"
    CREATE_COMMENT = "create_comment"
    LIST_RELATIONS = "list_relations"
    LIST_RELATIONS_MANY = "list_relations_many"
    CREATE_RELATION = "create_relation"
    UPDATE_RELATION = "update_relation"
    DELETE_RELATION = "delete_relation"


class TaskField(str, Enum):
    TITLE = "title"
    DESCRIPTION = "description"
    ASSIGNEE_ID = "assignee_id"
    STATUS_ID = "status_id"
    STATE = "state"
    PRIORITY = "priority"
    WORK_TYPE = "work_type"
    START_DATE = "start_date"
    DUE_DATE = "due_date"


class TaskFieldIssueReason(str, Enum):
    FIELD_NOT_FOUND = "field_not_found"
    OPTION_MISSING = "option_missing"
    UNSUPPORTED = "unsupported"
    TRANSITION_UNAVAILABLE = "transition_unavailable"
    NOT_APPLIED = "not_applied"


class RelationType(str, Enum):
    RELATES = "relates"
    BLOCKS = "blocks"
    CONTAINS = "contains"


class TaskPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TaskWorkType(str, Enum):
    BUG = "bug"
    FEATURE = "feature"
    TASK = "task"
    REFACTOR = "refactor"


class TaskState(str, Enum):
    """Portable open/done state shared by every provider."""

    OPEN = "open"
    DONE = "done"


class ConnectionErrorKind(str, Enum):
    """Stable taxonomy of connection-check failure reasons.

    `ConnectionDiagnostic.error_kind` uses these values; the string base
    keeps backward compatibility with callers that compare against literals
    like ``"authentication"``.
    """

    AUTHENTICATION = "authentication"
    CONFIGURATION = "configuration"
    CAPABILITY = "capability"
    PROVIDER = "provider"
