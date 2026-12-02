from pydantic import BaseModel, ConfigDict, model_validator

from trackerkit.domain.errors import ConfigurationError


class ProviderOptions(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ConnectionOptions(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    timeout_seconds: float = 3.0
    check_ttl_seconds: float = 30.0
    verify_each_call: bool = False

    @model_validator(mode="after")
    def validate_values(self) -> "ConnectionOptions":
        if self.timeout_seconds <= 0:
            raise ConfigurationError("timeout_seconds must be positive.")
        if self.check_ttl_seconds < 0:
            raise ConfigurationError("check_ttl_seconds must be zero or positive.")
        return self


class ExecutionOptions(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    max_concurrency: int | None = None
    max_retries: int = 0

    @model_validator(mode="after")
    def validate_values(self) -> "ExecutionOptions":
        if self.max_concurrency is not None and not 1 <= self.max_concurrency <= 100:
            raise ConfigurationError("max_concurrency must be between 1 and 100.")
        if self.max_retries < 0:
            raise ConfigurationError("max_retries must be zero or positive.")
        return self
