from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, model_validator
from backend.models import Number

LIMIT_NAMES=('low_crit','low_warn','high_warn','high_crit')


class Limits(BaseModel):
    model_config=ConfigDict(extra='forbid')
    low_crit: Number | None
    low_warn: Number | None
    high_warn: Number | None
    high_crit: Number | None
    hysteresis: Annotated[float,Field(strict=True,gt=0,allow_inf_nan=False)]

    @model_validator(mode='after')
    def check_order(self):
        previous=None
        for name in LIMIT_NAMES:
            value=getattr(self,name)
            if value is None:
                continue
            if previous is not None and value<=previous:
                raise ValueError(f'{name} must be strictly above the previous configured limit')
            previous=value
        return self
