"""端到端 CLI smoke 集成测试（含本地 HTTP server 驱动的 sync / main 入口）。"""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from home_control import main
from home_control.cli import run_cli


def _make_handler() -> type[BaseHTTPRequestHandler]:
    class GatewayHandler(BaseHTTPRequestHandler):
        def _send_json(self, obj: dict[str, Any]) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", "PHPSESSID=test-session; Path=/")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _dispatch(self) -> None:
            qs = parse_qs(urlparse(self.path).query)
            service = qs.get("service", [""])[0]
            method = qs.get("method", [""])[0]
            if (service, method) == ("UserService", "login"):
                self._send_json({"code": 200, "data": None})
            elif (service, method) == ("KnxService", "loadCatalogTree"):
                self._send_json(
                    {
                        "code": 200,
                        "data": [
                            {
                                "id": 1,
                                "label": "",
                                "type": "root",
                                "children": [
                                    {
                                        "id": 2,
                                        "label": "1F",
                                        "type": "floor",
                                        "children": [
                                            {
                                                "id": 77330,
                                                "label": "玄关",
                                                "type": "room",
                                                "children": [],
                                            }
                                        ],
                                    }
                                ],
                            }
                        ],
                    }
                )
            elif (service, method) == ("KnxService", "loadAssignDeviceInfo"):
                self._send_json(
                    {
                        "code": 200,
                        "data": [{"id": 1634822, "name": "玄关筒灯", "element_type_code": "14"}],
                    }
                )
            elif (service, method) == ("KnxService", "loadEmptyDeviceInfo"):
                self._send_json({"code": 200, "data": []})
            elif (service, method) == ("KnxService", "loadDeviceInfoById"):
                self._send_json(
                    {
                        "code": 200,
                        "data": {
                            "id": 1634822,
                            "name": "玄关筒灯",
                            "element_type_code": "14",
                            "sendCmds": [
                                {
                                    "label": "开关",
                                    "addr_type": 0,
                                    "cmds": [{"addr": "1/0/17", "value_type": 0, "value": ""}],
                                }
                            ],
                            "receiveCmds": [
                                {
                                    "label": "开关",
                                    "addr_type": 0,
                                    "cmds": [{"addr": "1/0/17", "value_type": 0, "value": "0"}],
                                }
                            ],
                            "knx_info": [
                                {"knx_info_key": "onvalue", "knx_info_value": "1"},
                                {"knx_info_key": "offvalue", "knx_info_value": "0"},
                            ],
                        },
                    }
                )
            elif (service, method) == ("ClientService", "lists"):
                self._send_json({"code": 200, "data": []})
            else:
                self.send_response(404)
                self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            self._dispatch()

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            if length:
                self.rfile.read(length)
            self._dispatch()

        def log_message(self, format: str, *args: Any) -> None:
            return

    return GatewayHandler


def test_cli_generate_from_snapshot_happy_path(tmp_path: Path) -> None:
    snapshot_path = tmp_path / "snapshot.json"
    out_dir = tmp_path / "ha_out"
    snapshot_path.write_text(
        json.dumps(
            {
                "gateway_host": "192.168.31.111",
                "rooms": [{"id": 77330, "name": "玄关"}],
                "devices": [
                    {
                        "id": 1634822,
                        "name": "玄关筒灯",
                        "room_id": 77330,
                        "room_name": "玄关",
                        "element_type_code": "14",
                        "type_name": "开关",
                        "send_cmds": [
                            {
                                "label": "开关",
                                "addr_type": 0,
                                "address": "1/0/17",
                                "value_type": 0,
                                "value": "",
                            }
                        ],
                        "receive_cmds": [
                            {
                                "label": "开关",
                                "addr_type": 0,
                                "address": "1/0/17",
                                "value_type": 0,
                                "value": "0",
                            }
                        ],
                        "knx_info": {"onvalue": "1", "offvalue": "0"},
                    }
                ],
                "drivers": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    code = run_cli(["generate", "--snapshot", str(snapshot_path), "--output", str(out_dir)])
    assert code == 0
    assert (out_dir / "configuration.yaml").is_file()
    assert (out_dir / "knx.yaml").is_file()
    assert (out_dir / "packages" / "light_fusion.yaml").is_file()
    assert (out_dir / "packages" / "climate_and_covers.yaml").is_file()
    assert (out_dir / "prompts" / "assistant_system_prompt.txt").is_file()


def test_cli_main_sync_against_local_stub_server(tmp_path: Path, monkeypatch: Any) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler())
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        env_file = tmp_path / ".env.local"
        env_file.write_text(
            f"DEEPSMART_BASE_URL=http://127.0.0.1:{port}\n"
            "DEEPSMART_USERNAME=testuser\n"
            "DEEPSMART_PASSWORD=testpass\n",
            encoding="utf-8",
        )
        snapshot_path = tmp_path / "snap.json"
        out_dir = tmp_path / "ha_out"
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "home-control",
                "sync",
                "--env-file",
                str(env_file),
                "--snapshot",
                str(snapshot_path),
                "--output",
                str(out_dir),
            ],
        )
        try:
            main()
        except SystemExit as exc:
            assert exc.code == 0
        else:
            raise AssertionError("Expected SystemExit(0)")

        snap_text = snapshot_path.read_text(encoding="utf-8")
        assert "testpass" not in snap_text
        assert "玄关筒灯" in snap_text
        assert (out_dir / "knx.yaml").is_file()
    finally:
        server.shutdown()
        server.server_close()
