import re
from datetime import datetime
from typing import Annotated, Literal
from pydantic import Field, StrictBool, model_validator, field_validator
from backend.models import ContractModel, Boot, Nonnegative, Number
from backend.sync_models import ChannelKey

Text = Annotated[str, Field(min_length=1,max_length=200)]
OutputID = Annotated[int, Field(strict=True, ge=1, le=4)]
Mode = Literal['boot','setup','online','offline','calibration','updating']
Fault = Literal['fault_range','fault_disconnected','fault_no_response','fault_stuck']
Positive = Annotated[int, Field(strict=True, ge=1, le=9223372036854775807)]
Signed = Annotated[int, Field(strict=True, ge=-9223372036854775808,le=9223372036854775807)]


class SelfTest(ContractModel):
    name: Text
    result: Literal['pass','fail']


class BootData(ContractModel):
    reset_reason: Literal['power_on','low_supply','watchdog','software']
    fw: Text
    hw: Text
    self_test: Annotated[list[SelfTest], Field(max_length=50)]


class ModeData(ContractModel):
    from_: Mode = Field(alias='from')
    to: Mode
    reason: Text


class ChannelFaultData(ContractModel):
    channel: ChannelKey
    code: Fault


class ChannelData(ContractModel):
    channel: ChannelKey


class CalibrationData(ContractModel):
    channel: ChannelKey
    procedure: Literal['two_point','three_point','offset','zero_span','zero_air']
    accepted: StrictBool
    reason: Text | None
    old_cal_id: Nonnegative
    new_cal_id: Nonnegative
    slope: Number | None
    offset: Number | None
    reference_values: Annotated[list[Number],Field(max_length=20)]
    temp_c: Number | None


class OutputData(ContractModel):
    output: OutputID


class OutputChangeData(OutputData):
    from_: Literal['on','off'] = Field(alias='from')
    to: Literal['on','off']
    source: Literal['disconnect','switch','hardware_default','cloud','failsafe','auto']
    disconnect_state: Literal['open','closed','unknown']

    @model_validator(mode='after')
    def check_disconnect(self):
        if self.source=='disconnect' and self.disconnect_state!='open':
            raise ValueError('Disconnect source requires sensed open feedback')
        return self


class SettingsData(ContractModel):
    version: Nonnegative


class SettingsRejectedData(SettingsData):
    reason: Text


class FirmwareData(ContractModel):
    from_version: Text
    to_version: Text
    result: Literal['installed','failed','rolled_back']


class BufferData(ContractModel):
    lost: Positive


class OutageData(ContractModel):
    duration_s: Nonnegative


class TimeSyncData(ContractModel):
    offset_ms: Signed


class RejectedData(ContractModel):
    count: Positive
    first_code: Text


#known event types, required severity and data schema
EVENT_TYPES = {
    'boot':('info',BootData),
    'mode_change':('info',ModeData),
    'channel_fault':('warning',ChannelFaultData),
    'channel_recovered':('info',ChannelData),
    'calibration':('info',CalibrationData),
    'output_change':('info',OutputChangeData),
    'aerator_no_load':('error',OutputData),
    'settings_applied':('info',SettingsData),
    'settings_rejected':('warning',SettingsRejectedData),
    'firmware':('info',FirmwareData),
    'buffer_overflow':('warning',BufferData),
    'network_outage':('info',OutageData),
    'time_sync':('info',TimeSyncData),
    'readings_rejected':('warning',RejectedData),
    'credential_rotated':('info',ContractModel),
}


class Event(ContractModel):
    event_id: Annotated[str,Field(min_length=3,max_length=64)]
    boot_id: Boot
    uptime_s: Nonnegative
    ts: str | None
    type: str
    severity: Literal['info','warning','error']
    data: dict

    @field_validator('ts')
    @classmethod
    def check_timestamp(cls, value):
        if value is not None:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z',value):
                raise ValueError('Expected UTC milliseconds and Z')
            datetime.fromisoformat(value.replace('Z','+00:00'))
        return value

    @model_validator(mode='after')
    def validate_event(self):
        if not re.fullmatch(r'(?:[1-9][0-9]*)-(?:0|[1-9][0-9]*)',self.event_id):
            raise ValueError('Expected boot-counter event ID')
        boot,counter=self.event_id.split('-')
        if int(boot)!=self.boot_id or int(counter)>9223372036854775807:
            raise ValueError('Invalid event identity')
        if self.type not in EVENT_TYPES:
            raise ValueError('Unknown event type')
        severity, schema = EVENT_TYPES[self.type]
        if severity!=self.severity:
            raise ValueError('Incorrect severity for event type')
        self.data=schema.model_validate(self.data).model_dump(by_alias=True)
        return self


class EventBatch(ContractModel):
    device_id: Annotated[str,Field(pattern=r'^[a-z0-9]{12}$')]
    events: Annotated[list[Event],Field(min_length=1,max_length=50)]
