"""DeepSmart / DeepWiser 网关只读导出客户端。"""

from __future__ import annotations

import http.cookiejar
import json
import urllib.parse
import urllib.request
from typing import Any, Protocol

from home_control.env_loader import GatewayCredentials
from home_control.models import (
    ClientDriverSpec,
    DeepSmartSnapshot,
    DeviceSpec,
    KnxCommand,
    RoomSpec,
)

PLACEHOLDER_GROUP_ADDR = "0/0/0"


class DeepSmartApiError(RuntimeError):
    """DeepSmart 网关接口返回非 200 或请求失败。"""


class DeepSmartAuthError(DeepSmartApiError):
    """DeepSmart 网关登录鉴权失败。"""


class HttpTransport(Protocol):
    def request_json(
        self,
        service: str,
        method: str,
        *,
        params: dict[str, str] | None = None,
        form: dict[str, str] | None = None,
    ) -> dict[str, Any]: ...


class UrllibTransport:
    """直连局域网网关（显式绕过 HTTP 代理），维护会话 Cookie。"""

    def __init__(self, base_url: str, timeout: float = 10.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._cookies = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self._cookies),
            urllib.request.ProxyHandler({}),
        )

    def request_json(
        self,
        service: str,
        method: str,
        *,
        params: dict[str, str] | None = None,
        form: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        query: dict[str, str] = {"service": service, "method": method}
        if params:
            query.update(params)
        url = f"{self._base_url}/api.php?{urllib.parse.urlencode(query)}"
        data = urllib.parse.urlencode(form).encode("utf-8") if form is not None else None
        req = urllib.request.Request(url, data=data)
        try:
            with self._opener.open(req, timeout=self._timeout) as resp:
                raw = resp.read().decode("utf-8")
        except Exception as exc:
            raise DeepSmartApiError(f"Gateway request failed for {service}.{method}") from exc
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise DeepSmartApiError(f"Invalid JSON response for {service}.{method}") from exc
        if not isinstance(parsed, dict):
            raise DeepSmartApiError(f"Unexpected JSON payload for {service}.{method}")
        return parsed


def _parse_cmds(groups: list[dict[str, Any]] | None) -> list[KnxCommand]:
    commands: list[KnxCommand] = []
    for group in groups or []:
        label = str(group.get("label", ""))
        group_addr_type = int(group.get("addr_type", 0))
        for cmd in group.get("cmds") or []:
            addr = str(cmd.get("addr", "")).strip()
            if not addr or addr == PLACEHOLDER_GROUP_ADDR:
                continue
            raw_val = cmd.get("value", "")
            commands.append(
                KnxCommand(
                    label=label,
                    addr_type=int(cmd.get("addr_type", group_addr_type)),
                    address=addr,
                    value_type=int(cmd.get("value_type", 0)),
                    value="" if raw_val is None else str(raw_val),
                )
            )
    return commands


def _walk_rooms(nodes: list[dict[str, Any]], floor: str = "1F") -> list[RoomSpec]:
    rooms: list[RoomSpec] = []
    for node in nodes:
        node_type = str(node.get("type", ""))
        label = str(node.get("label", "")).strip()
        if node_type == "floor":
            rooms.extend(_walk_rooms(node.get("children") or [], floor=label or floor))
        elif node_type == "room":
            rooms.append(RoomSpec(id=int(node["id"]), name=label, floor=floor))
        else:
            rooms.extend(_walk_rooms(node.get("children") or [], floor=floor))
    return rooms


class DeepSmartClient:
    """仅调用登录与只读查询接口导出网关点位快照。"""

    def __init__(self, credentials: GatewayCredentials, transport: HttpTransport) -> None:
        self._credentials = credentials
        self._transport = transport

    def _call_checked(
        self,
        service: str,
        method: str,
        *,
        params: dict[str, str] | None = None,
        form: dict[str, str] | None = None,
    ) -> Any:
        payload = self._transport.request_json(service, method, params=params, form=form)
        code = payload.get("code")
        if service == "UserService" and method == "login" and code != 200:
            raise DeepSmartAuthError(f"DeepSmart login failed (code={code})")
        if code != 200:
            raise DeepSmartApiError(f"DeepSmart API {service}.{method} failed (code={code})")
        return payload.get("data")

    def fetch_snapshot(self) -> DeepSmartSnapshot:
        self._call_checked(
            "UserService",
            "login",
            form={
                "name": self._credentials.username,
                "pwd": self._credentials.password,
            },
        )

        tree_data = self._call_checked("KnxService", "loadCatalogTree", form={}) or []
        rooms = _walk_rooms(tree_data)
        room_map = {room.id: room.name for room in rooms}

        devices: list[DeviceSpec] = []
        seen_ids: set[int] = set()

        for room in rooms:
            assigned = (
                self._call_checked(
                    "KnxService",
                    "loadAssignDeviceInfo",
                    params={"id": str(room.id)},
                )
                or []
            )
            for summary in assigned:
                did = int(summary["id"])
                if did in seen_ids:
                    continue
                seen_ids.add(did)
                devices.append(
                    self._fetch_device(did, room.id, room.name, str(summary.get("type_name", "")))
                )

        unassigned = self._call_checked("KnxService", "loadEmptyDeviceInfo") or []
        for summary in unassigned:
            did = int(summary["id"])
            if did in seen_ids:
                continue
            seen_ids.add(did)
            cat_id = int(summary.get("catalog_id") or 0)
            devices.append(
                self._fetch_device(
                    did,
                    cat_id,
                    room_map.get(cat_id, "未分配"),
                    str(summary.get("type_name", "")),
                )
            )

        raw_clients = self._call_checked("ClientService", "lists", form={}) or []
        drivers: list[ClientDriverSpec] = []
        for client in raw_clients:
            cid = str(client["id"])
            dat_data = self._call_checked("ClientService", "dat", params={"id": cid})
            drivers.append(
                ClientDriverSpec(
                    id=cid,
                    so=str(client.get("so", "")),
                    driver_type=str(client.get("type", "")),
                    dev=str(client.get("dev", "")),
                    port=str(client.get("port", "")),
                    baudrate=str(client.get("baudrate", "")),
                    parity=str(client.get("parity", "")),
                    databits=str(client.get("databits", "")),
                    stopbits=str(client.get("stopbits", "")),
                    appname=str(client.get("appname", "")),
                    dat="" if dat_data is None else str(dat_data),
                )
            )

        parsed_host = urllib.parse.urlparse(self._credentials.base_url).hostname
        host = parsed_host or self._credentials.base_url
        return DeepSmartSnapshot(
            gateway_host=host,
            rooms=rooms,
            devices=devices,
            drivers=drivers,
        )

    def _fetch_device(
        self, device_id: int, room_id: int, room_name: str, type_name: str
    ) -> DeviceSpec:
        detail = (
            self._call_checked(
                "KnxService",
                "loadDeviceInfoById",
                params={"id": str(device_id)},
                form={},
            )
            or {}
        )
        knx_info = {
            str(entry["knx_info_key"]): str(entry["knx_info_value"])
            for entry in (detail.get("knx_info") or [])
            if "knx_info_key" in entry and "knx_info_value" in entry
        }
        return DeviceSpec(
            id=device_id,
            name=str(detail.get("name", "")),
            room_id=room_id,
            room_name=room_name,
            element_type_code=str(detail.get("element_type_code", "")),
            type_name=type_name,
            send_cmds=_parse_cmds(detail.get("sendCmds")),
            receive_cmds=_parse_cmds(detail.get("receiveCmds")),
            knx_info=knx_info,
        )
