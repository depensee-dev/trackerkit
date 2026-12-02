from pydantic import BaseModel, ConfigDict, Field

from trackerkit.contracts.config import ProviderOptions
from trackerkit.domain.enums import RelationType


class YandexTrackerRelationMapping(BaseModel):
    model_config = ConfigDict(frozen=True)

    relation_type: RelationType
    outward_value: str
    inward_value: str


class YandexTrackerRelationMappingConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    mappings: tuple[YandexTrackerRelationMapping, ...] = Field(
        default_factory=lambda: (
            YandexTrackerRelationMapping(
                relation_type=RelationType.RELATES,
                outward_value="relates",
                inward_value="relates",
            ),
            YandexTrackerRelationMapping(
                relation_type=RelationType.BLOCKS,
                outward_value="is dependent by",
                inward_value="depends on",
            ),
            YandexTrackerRelationMapping(
                relation_type=RelationType.CONTAINS,
                outward_value="is parent task for",
                inward_value="is subtask for",
            ),
        )
    )


class YandexTrackerOptions(ProviderOptions):
    relation_mapping: YandexTrackerRelationMappingConfig = Field(
        default_factory=YandexTrackerRelationMappingConfig
    )
