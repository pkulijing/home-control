"""docker/verify_image.sh 本地命令桩沙盘测试（无真实 Docker 副作用）。"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "docker" / "verify_image.sh"


def _make_exec(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _setup_docker_stub(
    tmp_path: Path,
    *,
    check_output: str = "Testing configuration at /config\n",
    check_rc: int = 0,
    inspect_rc: int = 0,
) -> tuple[Path, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "docker.log"
    out_file = tmp_path / "check_output.txt"
    out_file.write_text(check_output, encoding="utf-8")

    _make_exec(
        bin_dir / "docker",
        f"""#!/bin/sh
printf "%s\\n" "$*" >> "{argv_log}"
case "$1" in
  volume)
    case "$2" in
      create) printf "ha-verify-test-vol\\n" ;;
      rm) exit 0 ;;
    esac
    ;;
  run)
    case "$*" in
      *check_config*)
        cat "{out_file}"
        exit {check_rc}
        ;;
      *custom_components*)
        exit {inspect_rc}
        ;;
    esac
    ;;
esac
exit 0
""",
    )
    return bin_dir, argv_log


def test_verify_image_happy_path_uses_named_volume_and_cleans_up(tmp_path: Path) -> None:
    bin_dir, argv_log = _setup_docker_stub(tmp_path)
    env = {"PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}"}

    res = subprocess.run(
        [str(SCRIPT), "ha-gateway:verify"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert res.returncode == 0, res.stderr + res.stdout
    log_lines = argv_log.read_text(encoding="utf-8").splitlines()
    assert any(line == "volume create" for line in log_lines)
    run_lines = [line for line in log_lines if line.startswith("run ")]
    assert len(run_lines) == 2
    assert all(
        "ha-verify-test-vol:/config" in line and "--network none" in line for line in run_lines
    )
    assert any("volume rm -f ha-verify-test-vol" in line for line in log_lines)


def test_verify_image_fails_when_check_config_exits_zero_with_error(tmp_path: Path) -> None:
    bin_dir, argv_log = _setup_docker_stub(
        tmp_path,
        check_output="Testing configuration at /config\nERROR: Invalid config for 'template'\n",
        check_rc=0,
    )
    env = {"PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}"}

    res = subprocess.run(
        [str(SCRIPT), "ha-gateway:verify"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert res.returncode != 0
    assert "Invalid config" in res.stdout
    assert "volume rm -f ha-verify-test-vol" in argv_log.read_text(encoding="utf-8")


def test_verify_image_fails_on_large_output_with_early_error(tmp_path: Path) -> None:
    # Exceeds Linux 64KB pipe buffer to guard against pipefail + grep -q SIGPIPE bypass.
    large_output = "ERROR: early failure\n" + ("ok line padding 0123456789\n" * 4000)
    bin_dir, _ = _setup_docker_stub(tmp_path, check_output=large_output, check_rc=0)
    env = {"PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}"}

    res = subprocess.run(
        [str(SCRIPT), "ha-gateway:verify"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert res.returncode != 0
    assert "ERROR: early failure" in res.stdout


def test_verify_image_preserves_output_on_nonzero_check_config(tmp_path: Path) -> None:
    bin_dir, argv_log = _setup_docker_stub(
        tmp_path,
        check_output="fatal boom from container\n",
        check_rc=2,
    )
    env = {"PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}"}

    res = subprocess.run(
        [str(SCRIPT), "ha-gateway:verify"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert res.returncode != 0
    assert "fatal boom from container" in res.stdout
    assert "volume rm -f ha-verify-test-vol" in argv_log.read_text(encoding="utf-8")


def test_verify_image_fails_when_file_inspection_fails(tmp_path: Path) -> None:
    bin_dir, argv_log = _setup_docker_stub(tmp_path, inspect_rc=1)
    env = {"PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}"}

    res = subprocess.run(
        [str(SCRIPT), "ha-gateway:verify"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert res.returncode != 0
    assert "volume rm -f ha-verify-test-vol" in argv_log.read_text(encoding="utf-8")


def test_verify_image_fails_when_early_required_file_missing(tmp_path: Path) -> None:
    fake_cfg = tmp_path / "fake_cfg"
    (fake_cfg / "prompts").mkdir(parents=True)
    (fake_cfg / "prompts" / "assistant_system_prompt.txt").write_text("ok\n", encoding="utf-8")
    (fake_cfg / "custom_components" / "demo").mkdir(parents=True)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _make_exec(
        bin_dir / "docker",
        f"""#!/bin/sh
case "$1" in
  volume)
    if [ "$2" = "create" ]; then printf "ha-verify-test-vol\\n"; fi
    exit 0
    ;;
  run)
    case "$*" in
      *check_config*)
        printf "Testing configuration at /config\\n"
        exit 0
        ;;
      *custom_components*)
        while [ "$#" -gt 0 ]; do
          if [ "$1" = "-c" ]; then
            shift
            cmd="$(printf '%s' "$1" | sed "s|/config|{fake_cfg}|g")"
            exec /bin/sh -c "$cmd"
          fi
          shift
        done
        exit 2
        ;;
    esac
    ;;
esac
exit 0
""",
    )
    env = {"PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}"}

    res = subprocess.run(
        [str(SCRIPT), "ha-gateway:verify"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert res.returncode != 0
