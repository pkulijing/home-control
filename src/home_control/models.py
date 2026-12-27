"""DeepSmart 网关导出快照的数据模型。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class RoomSpec:
    id: int
    name: str
    floor: str = "1F"


@dataclass(frozen=True)
class KnxCommand:
    label: str
    addr_type: int
    address: str
    value_type: int
    value: str = ""


@dataclass(frozen=True)
class DeviceSpec:
    id: int
    name: str
    room_id: int
    room_name: str
    element_type_code: str
    type_name: str
    send_cmds: list[KnxCommand] = field(default_factory=list)
    receive_cmds: list[KnxCommand] = field(default_factory=list)
    knx_info: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ClientDriverSpec:
    id: str
    so: str
    driver_type: str
    dev: str
    port: str
    baudrate: str
    parity: str
    databits: str
    stopbits: str
    appname: str
    dat: str = ""


@dataclass(frozen=True)
class DeepSmartSnapshot:
    gateway_host: str
    rooms: list[RoomSpec]
    devices: list[DeviceSpec]
    drivers: list[ClientDriverSpec] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> DeepSmartSnapshot:
        rooms = [RoomSpec(**r) for r in raw.get("rooms", [])]
        devices = [
            DeviceSpec(
                id=int(d["id"]),
                name=str(d["name"]),
                room_id=int(d["room_id"]),
                room_name=str(d["room_name"]),
                element_type_code=str(d["element_type_code"]),
                type_name=str(d.get("type_name", "")),
                send_cmds=[KnxCommand(**c) for c in d.get("send_cmds", [])],
                receive_cmds=[KnxCommand(**c) for c in d.get("receive_cmds", [])],
                knx_info={str(k): str(v) for k, v in d.get("knx_info", {}).items()},
            )
            for d in raw.get("devices", [])
        ]
        drivers = [ClientDriverSpec(**drv) for drv in raw.get("drivers", [])]
        return cls(
            gateway_host=str(raw["gateway_host"]),
            rooms=rooms,
            devices=devices,
            drivers=drivers,
        )
