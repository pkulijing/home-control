"""DeepSmart 只读导出器与环境变量加载单测。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from home_control.deepsmart_client import (
    DeepSmartApiError,
    DeepSmartAuthError,
    DeepSmartClient,
)
from home_control.env_loader import GatewayCredentials, load_gateway_credentials


class StubTransport:
    """按 service/method 返回独立构造的测试响应，不访问真实网络。"""

    def __init__(self, responses: dict[tuple[str, str, str | None], Any]) -> None:
        self._responses = responses
        self.calls: list[tuple[str, str, str | None, dict[str, str] | None]] = []

    def request_json(
        self,
        service: str,
        method: str,
        *,
        params: dict[str, str] | None = None,
        form: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        item_id = params.get("id") if params else None
        self.calls.append((service, method, item_id, form))
        key = (service, method, item_id)
        if key not in self._responses:
            raise AssertionError(f"Unexpected transport call: {key}")
        value = self._responses[key]
        if isinstance(value, Exception):
            raise value
        return value


def _build_fixture_responses() -> dict[tuple[str, str, str | None], Any]:
    return {
        ("UserService", "login", None): {"code": 200, "status": 200, "data": None},
        ("KnxService", "loadCatalogTree", None): {
            "code": 200,
            "data": [
                {
                    "id": 1,
                    "label": "",
                    "type": "root",
                    "children": [
                        {
                            "id": 77329,
                            "label": "1F",
                            "type": "floor",
                            "children": [
                                {"id": 77331, "label": "客厅", "type": "room", "children": []},
                                {"id": 77332, "label": "餐厅", "type": "room", "children": []},
                            ],
                        }
                    ],
                }
            ],
        },
        ("KnxService", "loadAssignDeviceInfo", "77331"): {
            "code": 200,
            "data": [
                {"id": 1634831, "name": "客厅主灯", "element_type_code": "14"},
                {"id": 1634842, "name": "客厅布帘", "element_type_code": "15"},
                {"id": 1634857, "name": "空调", "element_type_code": "3"},
            ],
        },
        ("KnxService", "loadAssignDeviceInfo", "77332"): {
            "code": 200,
            "data": [
                {"id": 1634851, "name": "新风", "element_type_code": "5"},
            ],
        },
        ("KnxService", "loadEmptyDeviceInfo", None): {"code": 200, "data": []},
        ("KnxService", "loadDeviceInfoById", "1634831"): {
            "code": 200,
            "data": {
                "id": 1634831,
                "name": "客厅主灯",
                "element_type_code": "14",
                "catalog_id": 77331,
                "sendCmds": [
                    {
                        "label": "开关",
                        "addr_type": 0,
                        "cmds": [{"addr": "1/0/23", "value_type": 0, "value": ""}],
                    }
                ],
                "receiveCmds": [
                    {
                        "label": "开关",
                        "addr_type": 0,
                        "cmds": [{"addr": "1/0/23", "value_type": 0, "value": "0"}],
                    }
                ],
                "knx_info": [
                    {"knx_info_key": "onvalue", "knx_info_value": "1"},
                    {"knx_info_key": "offvalue", "knx_info_value": "0"},
                ],
            },
        },
        ("KnxService", "loadDeviceInfoById", "1634842"): {
            "code": 200,
            "data": {
                "id": 1634842,
                "name": "客厅布帘",
                "element_type_code": "15",
                "catalog_id": 77331,
                "sendCmds": [
                    {
                        "label": "停止",
                        "addr_type": 0,
                        "cmds": [{"addr": "2/0/65", "value_type": 1, "value": "0"}],
                    },
                    {
                        "label": "向上或左 开",
                        "addr_type": 1,
                        "cmds": [{"addr": "2/0/65", "value_type": 1, "value": "1"}],
                    },
                    {
                        "label": "向下或右 开",
                        "addr_type": 2,
                        "cmds": [{"addr": "2/0/65", "value_type": 1, "value": "2"}],
                    },
                    {
                        "label": "开度百分比",
                        "addr_type": 3,
                        "cmds": [{"addr": "0/0/0", "value_type": 0, "value": 0}],
                    },
                ],
                "receiveCmds": [
                    {
                        "label": "开度百分比",
                        "addr_type": 3,
                        "cmds": [{"addr": "0/0/0", "value_type": 0, "value": 0}],
                    }
                ],
                "knx_info": [],
            },
        },
        ("KnxService", "loadDeviceInfoById", "1634857"): {
            "code": 200,
            "data": {
                "id": 1634857,
                "name": "空调",
                "element_type_code": "3",
                "catalog_id": 77331,
                "sendCmds": [
                    {
                        "label": "开关",
                        "addr_type": 0,
                        "cmds": [{"addr": "12/1/3", "value_type": 0, "value": "0"}],
                    },
                    {
                        "label": "模式",
                        "addr_type": 1,
                        "cmds": [{"addr": "12/2/3", "value_type": 1, "value": "0"}],
                    },
                    {
                        "label": "风速",
                        "addr_type": 2,
                        "cmds": [{"addr": "12/3/3", "value_type": 1, "value": "0"}],
                    },
                    {
                        "label": "温度",
                        "addr_type": 3,
                        "cmds": [{"addr": "12/4/3", "value_type": 2, "value": "0"}],
                    },
                ],
                "receiveCmds": [
                    {
                        "label": "开关",
                        "addr_type": 0,
                        "cmds": [{"addr": "12/1/131", "value_type": 0, "value": "0"}],
                    },
                    {
                        "label": "模式",
                        "addr_type": 1,
                        "cmds": [{"addr": "12/2/131", "value_type": 1, "value": "0"}],
                    },
                    {
                        "label": "风速",
                        "addr_type": 2,
                        "cmds": [{"addr": "12/3/131", "value_type": 1, "value": "0"}],
                    },
                    {
                        "label": "温度",
                        "addr_type": 3,
                        "cmds": [{"addr": "12/4/131", "value_type": 2, "value": "0"}],
                    },
                    {
                        "label": "室温",
                        "addr_type": 4,
                        "cmds": [{"addr": "12/5/131", "value_type": 2, "value": "0"}],
                    },
                    {
                        "label": "错误码",
                        "addr_type": 5,
                        "cmds": [{"addr": "12/0/131", "value_type": 3, "value": "0"}],
                    },
                    {
                        "label": "湿度",
                        "addr_type": 6,
                        "cmds": [{"addr": "0/0/0", "value_type": 0, "value": 0}],
                    },
                ],
                "knx_info": [
                    {"knx_info_key": "onvalue", "knx_info_value": "1"},
                    {"knx_info_key": "offvalue", "knx_info_value": "0"},
                    {"knx_info_key": "modeheat", "knx_info_value": "1"},
                    {"knx_info_key": "modecold", "knx_info_value": "3"},
                    {"knx_info_key": "modeauto", "knx_info_value": "2"},
                    {"knx_info_key": "modedry", "knx_info_value": "0"},
                    {"knx_info_key": "modefan", "knx_info_value": "9"},
                    {"knx_info_key": "fanhigh", "knx_info_value": "5"},
                    {"knx_info_key": "fanmid", "knx_info_value": "3"},
                    {"knx_info_key": "fanlow", "knx_info_value": "1"},
                    {"knx_info_key": "fanauto", "knx_info_value": "0"},
                ],
            },
        },
        ("KnxService", "loadDeviceInfoById", "1634851"): {
            "code": 200,
            "data": {
                "id": 1634851,
                "name": "新风",
                "element_type_code": "5",
                "catalog_id": 77332,
                "sendCmds": [
                    {
                        "label": "开关",
                        "addr_type": 0,
                        "cmds": [{"addr": "14/1/1", "value_type": 0, "value": "0"}],
                    },
                    {
                        "label": "模式",
                        "addr_type": 1,
                        "cmds": [{"addr": "14/2/1", "value_type": 1, "value": "0"}],
                    },
                    {
                        "label": "风速",
                        "addr_type": 2,
                        "cmds": [{"addr": "14/3/1", "value_type": 1, "value": "0"}],
                    },
                    {
                        "label": "循环",
                        "addr_type": 3,
                        "cmds": [{"addr": "14/4/1", "value_type": 1, "value": "0"}],
                    },
                ],
                "receiveCmds": [
                    {
                        "label": "开关",
                        "addr_type": 0,
                        "cmds": [{"addr": "14/1/1", "value_type": 0, "value": "0"}],
                    },
                    {
                        "label": "风速",
                        "addr_type": 2,
                        "cmds": [{"addr": "14/3/1", "value_type": 1, "value": "0"}],
                    },
                    {
                        "label": "PM2.5",
                        "addr_type": 5,
                        "cmds": [{"addr": "6/1/81", "value_type": 2, "value": "0"}],
                    },
                ],
                "knx_info": [
                    {"knx_info_key": "onvalue", "knx_info_value": "1"},
                    {"knx_info_key": "offvalue", "knx_info_value": "0"},
                    {"knx_info_key": "fanhigh", "knx_info_value": "5"},
                    {"knx_info_key": "fanmid", "knx_info_value": "3"},
                    {"knx_info_key": "fanlow", "knx_info_value": "1"},
                    {"knx_info_key": "fanauto", "knx_info_value": "-1"},
                ],
            },
        },
        ("ClientService", "lists", None): {
            "code": 200,
            "data": [
                {
                    "id": "22",
                    "so": "libconvert",
                    "type": "port",
                    "dev": "COM1",
                    "port": "1234",
                    "baudrate": "9600",
                    "parity": "N",
                    "databits": "8",
                    "stopbits": "1",
                    "appname": "UART Convert窗帘",
                },
            ],
        },
        ("ClientService", "dat", "22"): {
            "code": 200,
            "data": "2/0/65\twrite\t1byte\t2\t<>\tHEX\t01 04 02 01 64 B9 4B",
        },
    }


def test_fetch_snapshot_extracts_rooms_devices_and_filters_placeholder_addr() -> None:
    transport = StubTransport(_build_fixture_responses())
    creds = GatewayCredentials(
        base_url="http://192.168.31.111",
        username="admin",
        password="secret-password",
    )
    client = DeepSmartClient(credentials=creds, transport=transport)

    snapshot = client.fetch_snapshot()

    assert snapshot.gateway_host == "192.168.31.111"
    assert [r.name for r in snapshot.rooms] == ["客厅", "餐厅"]
    assert len(snapshot.devices) == 4
    assert len(snapshot.drivers) == 1
    assert "01 04 02 01 64 B9 4B" in snapshot.drivers[0].dat

    # Placeholder 0/0/0 must never leak into exported commands.
    for dev in snapshot.devices:
        for cmd in (*dev.send_cmds, *dev.receive_cmds):
            assert cmd.address != "0/0/0"

    # Snapshot JSON must not contain credentials or hardware serial/MAC fields.
    serialized = json.dumps(snapshot.to_dict(), ensure_ascii=False)
    assert "secret-password" not in serialized
    assert "PHPSESSID" not in serialized
    assert '"serial"' not in serialized
    assert '"mac"' not in serialized

    # Verify only read-only endpoints + login were invoked (no SystemService&serial).
    called_pairs = {(s, m) for s, m, _, _ in transport.calls}
    assert ("SystemService", "serial") not in called_pairs
    assert ("UserService", "login") in called_pairs


def test_login_failure_raises_auth_error_without_leaking_password() -> None:
    responses = _build_fixture_responses()
    responses[("UserService", "login", None)] = {"code": 403, "msg": "forbidden"}
    creds = GatewayCredentials(
        base_url="http://192.168.31.111",
        username="admin",
        password="ultra-secret-value",
    )
    client = DeepSmartClient(credentials=creds, transport=StubTransport(responses))

    with pytest.raises(DeepSmartAuthError) as exc_info:
        client.fetch_snapshot()

    assert "ultra-secret-value" not in str(exc_info.value)
    assert "admin" not in str(exc_info.value)
    assert "ultra-secret-value" not in repr(creds)


def test_api_failure_raises_api_error_without_leaking_password() -> None:
    responses = _build_fixture_responses()
    responses[("KnxService", "loadCatalogTree", None)] = {"code": 500, "msg": "boom"}
    creds = GatewayCredentials(
        base_url="http://192.168.31.111",
        username="admin",
        password="ultra-secret-value",
    )
    client = DeepSmartClient(credentials=creds, transport=StubTransport(responses))

    with pytest.raises(DeepSmartApiError) as exc_info:
        client.fetch_snapshot()

    assert "ultra-secret-value" not in str(exc_info.value)


def test_env_loader_prefers_explicit_env_and_parses_dotenv_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.local"
    env_file.write_text(
        "# comment line\n"
        "DEEPSMART_BASE_URL=http://10.0.0.5/\n"
        "DEEPSMART_USERNAME='gw_admin'\n"
        'DEEPSMART_PASSWORD="file_password"\n',
        encoding="utf-8",
    )

    from_file = load_gateway_credentials(env_file=env_file, environ={})
    assert from_file.base_url == "http://10.0.0.5"
    assert from_file.username == "gw_admin"
    assert from_file.password == "file_password"

    overridden = load_gateway_credentials(
        env_file=env_file,
        environ={"DEEPSMART_PASSWORD": "env_password"},
    )
    assert overridden.password == "env_password"
    assert overridden.username == "gw_admin"


def test_env_loader_empty_env_falls_back_and_supports_none_env_file() -> None:
    creds = load_gateway_credentials(
        env_file=None,
        environ={
            "DEEPSMART_BASE_URL": "http://10.0.0.6",
            "DEEPSMART_USERNAME": "u",
            "DEEPSMART_PASSWORD": "p",
        },
    )
    assert creds.base_url == "http://10.0.0.6"
    assert creds.username == "u"
    assert creds.password == "p"


def test_env_loader_empty_env_var_falls_back_to_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.local"
    env_file.write_text(
        "DEEPSMART_BASE_URL=http://10.0.0.5\n"
        "DEEPSMART_USERNAME=gw_admin\n"
        "DEEPSMART_PASSWORD=file_password\n",
        encoding="utf-8",
    )
    creds = load_gateway_credentials(env_file=env_file, environ={"DEEPSMART_PASSWORD": ""})
    assert creds.password == "file_password"


def test_env_loader_missing_password_raises_value_error(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.local"
    env_file.write_text("DEEPSMART_BASE_URL=http://10.0.0.5\n", encoding="utf-8")

    with pytest.raises(ValueError, match="DEEPSMART_PASSWORD"):
        load_gateway_credentials(env_file=env_file, environ={})
