from typing import Annotated, Literal
from datetime import datetime, timezone
from pydantic import Field, field_validator, model_validator, StrictBool, StrictInt
from backend.models import ContractModel, Output, Boot, Nonnegative, Number

ChannelKey = Literal['temp_c','ph','turb_pct','do_mgl','cond_us','level_cm','air_temp_c']
ChannelStatus = Literal['ok','fault_range','fault_disconnected','fault_no_response',
                        'fault_stuck','calibrating','suspect_stuck',
                        'compensation_unavailable','insufficient_samples']
CommandId = Annotated[str, Field(min_length=1, max_length=64)]


def utc_timestamp(value):
    if value is None:
        return None
    #require an explicit UTC offset and a full date/time
    if 'T' not in value:
        raise ValueError('Expected a UTC timestamp')
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise ValueError('Expected UTC')
    return value


class SyncOutput(Output):
    mode_expires_at: str | None

    @field_validator('mode_expires_at')
    @classmethod
    def check_time(cls, value):
        return utc_timestamp(value)

    @model_validator(mode='after')
    def check_mode(self):
        if self.source == 'disconnect' and self.disconnect_state != 'open':
            raise ValueError('Disconnect source requires sensed open feedback')
        if self.mode == 'auto' and self.mode_expires_at is not None:
            raise ValueError('Auto has no manual expiry')
        return self


class ChannelState(ContractModel):
    key: ChannelKey
    status: ChannelStatus
    cal_id: Nonnegative
    cal_age_d: Nonnegative | None


class TimeAnchor(ContractModel):
    boot_id: Boot
    anchor_utc: str
    anchor_uptime_s: Nonnegative
    uncertainty_s: Annotated[float, Field(strict=True, ge=0, le=2, allow_inf_nan=False)]

    @field_validator('anchor_utc')
    @classmethod
    def check_time(cls, value):
        return utc_timestamp(value)


class CalibrationProgress(ContractModel):
    session_id: CommandId
    channel: ChannelKey
    step: Annotated[int, Field(strict=True, ge=1, le=3)]
    raw_value: Number | None
    display_value: Number | None
    stable: StrictBool
    state: Literal['preparing','stabilising','captured','review','complete','cancelled']
    result: str | dict | None
    last_update_utc: str | None

    @field_validator('last_update_utc')
    @classmethod
    def check_time(cls, value):
        return utc_timestamp(value)


class SyncRequest(ContractModel):
    device_id: Annotated[str, Field(pattern=r'^[a-z0-9]{12}$')]
    fw: Annotated[str, Field(min_length=1, max_length=100)]
    hw: Annotated[str, Field(min_length=1, max_length=100)]
    mode: Literal['boot','setup','online','offline','calibration','updating']
    time_valid: StrictBool
    settings_version: Nonnegative
    uptime_s: Nonnegative
    rssi_dbm: StrictInt | None
    supply: Literal['external_dc','backup']
    batt_pct: Annotated[int, Field(strict=True, ge=0, le=100)] | None
    buffer_pending: Nonnegative
    buffer_lost: Nonnegative
    outputs: Annotated[list[SyncOutput], Field(max_length=4)]
    channels: Annotated[list[ChannelState], Field(max_length=7)]
    results_pending: list[CommandId] = Field(default_factory=list, max_length=100)
    boot_id: Boot
    time_anchor: TimeAnchor | None
    calibration_progress: CalibrationProgress | None

    @model_validator(mode='after')
    def check_consistency(self):
        if len({x.id for x in self.outputs}) != len(self.outputs):
            raise ValueError('Duplicate output')
        if len({x.key for x in self.channels}) != len(self.channels):
            raise ValueError('Duplicate channel')
        if self.time_valid != (self.time_anchor is not None):
            raise ValueError('Valid time requires an anchor; invalid time requires null')
        if self.time_anchor:
            if self.time_anchor.boot_id != self.boot_id:
                raise ValueError('Anchor must be from the same boot')
            if self.time_anchor.anchor_uptime_s > self.uptime_s:
                raise ValueError('Anchor uptime cannot exceed current uptime')
        return self
