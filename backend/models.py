from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field

UInt = Annotated[int, Field(strict=True, ge=0, le=4294967295)]
Boot = Annotated[int, Field(strict=True, ge=1, le=4294967295)]
Nonnegative = Annotated[int, Field(strict=True, ge=0, le=9223372036854775807)]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra='ignore')


class Output(ContractModel):
    id: Annotated[int, Field(strict=True, ge=1, le=4)]
    requested_state: Literal['on', 'off']
    disconnect_state: Literal['open', 'closed', 'unknown']
    mode: Literal['auto', 'manual_on', 'manual_off']
    source: Literal['disconnect', 'switch', 'hardware_default', 'cloud', 'failsafe', 'auto']


class Reading(ContractModel):
    boot_id: Boot
    seq: UInt
    ts: str | None
    uptime_s: Nonnegative
    interval_s: Annotated[int, Field(strict=True, ge=10, le=600)]
    values: dict[str, Number | None]
    status: dict[str, str]
    cal_id: Nonnegative
    cal_overdue: list[str]
    outputs: list[Output]
    flags: list[Literal['time_unsynced', 'backfilled']]


class Batch(ContractModel):
    device_id: Annotated[str, Field(pattern=r'^[a-z0-9]{12}$')]
    fw: str
    readings: Annotated[list[dict], Field(min_length=1, max_length=100)]
