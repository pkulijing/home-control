"""docker/build_and_push.sh 本地命令桩沙盘测试（无真实 Docker/网络副作用）。"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "docker" / "build_and_push.sh"


def _make_exec(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _setup_stubs(
    tmp_path: Path,
    *,
    check_output: str = "Testing configuration at /config\n",
    check_rc: int = 0,
) -> tuple[Path, Path, Path, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "docker.log"
    py_log = tmp_path / "python.log"

    py_stub = _make_exec(
        bin_dir / "stub_python.sh",
        f'#!/bin/sh\nprintf "proxy=%s args=%s\\n" "${{http_proxy:-}}" "$*" >> "{py_log}"\n',
    )
    _make_exec(
        bin_dir / "docker",
        f"""#!/bin/sh
printf "proxy=%s cmd=%s\\n" "${{http_proxy:-}}" "$*" >> "{argv_log}"
case "$1" in
  build) exit 0 ;;
  run)
    case "$*" in
      *check_config*)
        printf '%s' {check_output!r}
        exit {check_rc}
        ;;
      *) exit 0 ;;
    esac
    ;;
  push) exit 0 ;;
  *) exit 0 ;;
esac
""",
    )
    return bin_dir, py_stub, argv_log, py_log


def test_build_and_push_passes_build_arg_and_unsets_proxy_only_for_docker(tmp_path: Path) -> None:
    bin_dir, py_stub, argv_log, py_log = _setup_stubs(tmp_path)
    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "PYTHON_BIN": str(py_stub),
        "HA_VERSION": "2026.12.9",
        "ACR_REGISTRY": "example.invalid",
        "ACR_REPOSITORY": "ns/ha-gateway",
        "http_proxy": "http://127.0.0.1:7897",
        "https_proxy": "http://127.0.0.1:7897",
    }
    res = subprocess.run([str(SCRIPT)], env=env, capture_output=True, text=True, check=False)

    assert res.returncode == 0, res.stderr + res.stdout
    py_lines = py_log.read_text(encoding="utf-8")
    assert "proxy=http://127.0.0.1:7897" in py_lines

    docker_lines = argv_log.read_text(encoding="utf-8").splitlines()
    build_line = next(line for line in docker_lines if "cmd=build " in line)
    assert build_line.startswith("proxy= ")
    assert "--build-arg HA_VERSION=2026.12.9" in build_line
    pushes = [line for line in docker_lines if "cmd=push " in line]
    assert len(pushes) == 2
    assert all(p.startswith("proxy= ") for p in pushes)
    assert any("example.invalid/ns/ha-gateway:2026.12.9" in p for p in pushes)
    assert any("example.invalid/ns/ha-gateway:latest" in p for p in pushes)


def test_build_and_push_aborts_push_when_check_config_exits_zero_with_error(tmp_path: Path) -> None:
    bin_dir, py_stub, argv_log, _ = _setup_stubs(
        tmp_path,
        check_output="Testing configuration at /config\nERROR: Invalid config for 'template'\n",
        check_rc=0,
    )
    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "PYTHON_BIN": str(py_stub),
    }
    res = subprocess.run([str(SCRIPT)], env=env, capture_output=True, text=True, check=False)

    assert res.returncode != 0
    assert "Invalid config" in res.stdout
    assert "cmd=push " not in argv_log.read_text(encoding="utf-8")


def test_build_and_push_preserves_output_and_aborts_on_nonzero_check_config(tmp_path: Path) -> None:
    bin_dir, py_stub, argv_log, _ = _setup_stubs(
        tmp_path,
        check_output="fatal boom from container\n",
        check_rc=2,
    )
    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "PYTHON_BIN": str(py_stub),
    }
    res = subprocess.run([str(SCRIPT)], env=env, capture_output=True, text=True, check=False)

    assert res.returncode != 0
    assert "fatal boom from container" in res.stdout
    assert "cmd=push " not in argv_log.read_text(encoding="utf-8")
