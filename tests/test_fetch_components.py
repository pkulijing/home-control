"""docker/fetch_components.py 离线单测（无真实网络副作用）。"""

from __future__ import annotations

import importlib.util
import io
import json
import shutil
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "docker" / "fetch_components.py"


def _load_module() -> Any:
    spec = importlib.util.spec_from_file_location("fetch_components_under_test", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _make_component_zip_bytes(domain: str, requirements: list[str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            f"repo-v1/custom_components/{domain}/manifest.json",
            json.dumps({"domain": domain, "requirements": requirements}),
        )
        zf.writestr(f"repo-v1/custom_components/{domain}/__init__.py", "")
    return buf.getvalue()


class _FakeResponse:
    def __init__(self, data: bytes) -> None:
        self._stream = io.BytesIO(data)

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_fetch_components_output_dir_dedups_requirements_and_reuses_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    spec_a = mod.ComponentSpec(repo="org/a", tag="v1.0.0", domain="comp_a", asset="comp_a.zip")
    spec_b = mod.ComponentSpec(repo="org/b", tag="2.0.0", domain="comp_b")
    monkeypatch.setattr(mod, "COMPONENTS", (spec_a, spec_b))
    monkeypatch.setattr(mod, "_RETRY_DELAY_SECONDS", 0.0, raising=False)

    payloads = {
        "comp_a.zip": _make_component_zip_bytes("comp_a", ["pkg-shared==1.0", "pkg-a==2.0"]),
        "2.0.0.zip": _make_component_zip_bytes("comp_b", ["pkg-shared==1.0", "pkg-b==3.0"]),
    }
    calls: list[str] = []

    def fake_urlopen(req: urllib.request.Request, timeout: int = 30) -> _FakeResponse:
        url = req.full_url
        calls.append(url)
        for suffix, data in payloads.items():
            if url.endswith(suffix):
                return _FakeResponse(data)
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    out_dir = tmp_path / "out"

    monkeypatch.setattr(sys, "argv", ["fetch_components.py", "--output-dir", str(out_dir)])
    mod.main()

    assert len(calls) == 2
    assert (out_dir / "custom_components" / "comp_a" / ".ha-gateway-version").read_text(
        encoding="utf-8"
    ).strip() == "org/a@v1.0.0"
    assert (out_dir / "custom_components" / "comp_b" / ".ha-gateway-version").read_text(
        encoding="utf-8"
    ).strip() == "org/b@2.0.0"
    reqs = (out_dir / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert reqs == ["pkg-shared==1.0", "pkg-a==2.0", "pkg-b==3.0"]

    # Second run reuses cache without calling urlopen.
    mod.main()
    assert len(calls) == 2

    # --force re-downloads both components.
    monkeypatch.setattr(
        sys, "argv", ["fetch_components.py", "--output-dir", str(out_dir), "--force"]
    )
    mod.main()
    assert len(calls) == 4


def test_download_zip_retries_transient_urlerror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    spec = mod.ComponentSpec(repo="org/a", tag="v1.0.0", domain="comp_a")
    monkeypatch.setattr(mod, "_RETRY_DELAY_SECONDS", 0.0, raising=False)
    zip_bytes = _make_component_zip_bytes("comp_a", [])

    attempts = 0

    def fake_urlopen(req: urllib.request.Request, timeout: int = 30) -> _FakeResponse:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise urllib.error.URLError("temporary network glitch")
        return _FakeResponse(zip_bytes)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    dest = tmp_path / "comp_a.zip"
    mod._download_zip(spec, dest)

    assert attempts == 3
    assert dest.read_bytes() == zip_bytes


def test_download_zip_surfaces_urlerror_when_gh_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    spec = mod.ComponentSpec(repo="org/a", tag="v1.0.0", domain="comp_a", asset="comp_a.zip")
    monkeypatch.setattr(mod, "_RETRY_DELAY_SECONDS", 0.0, raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: None)

    def fake_urlopen(req: urllib.request.Request, timeout: int = 30) -> _FakeResponse:
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    dest = tmp_path / "comp_a.zip"

    with pytest.raises(urllib.error.URLError, match="offline"):
        mod._download_zip(spec, dest)


def test_download_zip_falls_back_to_gh_when_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_module()
    spec = mod.ComponentSpec(repo="org/a", tag="v1.0.0", domain="comp_a", asset="comp_a.zip")
    monkeypatch.setattr(mod, "_RETRY_DELAY_SECONDS", 0.0, raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gh" if name == "gh" else None)

    def fake_urlopen(req: urllib.request.Request, timeout: int = 30) -> _FakeResponse:
        raise urllib.error.URLError("blocked")

    captured: dict[str, Any] = {}

    def fake_run(cmd: list[str], *, check: bool, timeout: int) -> None:
        captured["cmd"] = cmd
        captured["check"] = check
        captured["timeout"] = timeout
        Path(cmd[cmd.index("--output") + 1]).write_bytes(b"zip-bytes")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    dest = tmp_path / "comp_a.zip"

    mod._download_zip(spec, dest)

    assert captured["cmd"] == [
        "gh",
        "release",
        "download",
        "v1.0.0",
        "--repo",
        "org/a",
        "--pattern",
        "comp_a.zip",
        "--output",
        str(dest),
        "--clobber",
    ]
    assert captured["check"] is True
    assert captured["timeout"] == 120
    assert dest.read_bytes() == b"zip-bytes"
