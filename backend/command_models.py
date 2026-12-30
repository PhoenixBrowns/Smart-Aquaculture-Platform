import re
from datetime import datetime
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from backend.models import Boot, Nonnegative


class AeratorParams(BaseModel):
    model_config = ConfigDict(extra='forbid')
    output: Annotated[int, Field(strict=True, ge=1, le=4)]
    mode: Literal['auto', 'manual_on', 'manual_off']
    duration_s: Annotated[int, Field(strict=True, ge=60, le=86400)] | None

    @model_validator(mode='after')
    def check_duration(self):
        if self.mode == 'auto' and self.duration_s is not None:
            raise ValueError('Auto does not have a manual duration')
        return self


class UnknownTime(BaseModel):
    boot_id: Boot
    uptime_s: Nonnegative


class CommandResult(BaseModel):
    model_config = ConfigDict(extra='forbid')
    device_id: Annotated[str, Field(pattern=r'^[a-z0-9]{12}$')]
    status: Literal['done', 'failed', 'rejected', 'expired']
    code: Annotated[str, Field(min_length=1, max_length=64)] | None
    message: Annotated[str, Field(max_length=200)] | None
    completed_at: str | None
    details: dict | None = None

    @field_validator('completed_at')
    @classmethod
    def check_time(cls, value):
        if value is not None:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)', value):
                raise ValueError('Expected UTC timestamp')
            datetime.fromisoformat(value.replace('Z','+00:00'))
        return value

    @model_validator(mode='after')
    def check_result(self):
        if self.status != 'done' and self.code is None:
            raise ValueError('Unsuccessful result requires a reason code')
        if self.completed_at is None:
            UnknownTime.model_validate(self.details)
        return self
