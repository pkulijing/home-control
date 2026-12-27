"""docker/ha-gateway-entrypoint.sh 本地沙盘测试（无真实 Docker 副作用）。"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

ENTRYPOINT = Path(__file__).resolve().parents[1] / "docker" / "ha-gateway-entrypoint.sh"


def _make_stub_init(path: Path, args_log: Path) -> Path:
    path.write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$@" > "{args_log}"\n',
        encoding="utf-8",
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _seed_opt_dir(opt_dir: Path, versions: dict[str, str]) -> None:
    for domain, version in versions.items():
        comp = opt_dir / "custom_components" / domain
        comp.mkdir(parents=True, exist_ok=True)
        (comp / "manifest.json").write_text(f'{{"domain": "{domain}"}}\n', encoding="utf-8")
        (comp / ".ha-gateway-version").write_text(f"{version}\n", encoding="utf-8")

    default_cfg = opt_dir / "default_config"
    (default_cfg / "packages").mkdir(parents=True, exist_ok=True)
    (default_cfg / "prompts").mkdir(parents=True, exist_ok=True)
    (default_cfg / "configuration.yaml").write_text("default_config:\n", encoding="utf-8")
    (default_cfg / "knx.yaml").write_text("switch: []\n", encoding="utf-8")
    (default_cfg / "packages" / "light_fusion.yaml").write_text("template: []\n", encoding="utf-8")
    (default_cfg / "prompts" / "assistant_system_prompt.txt").write_text(
        "prompt\n", encoding="utf-8"
    )


def test_entrypoint_seeds_empty_config_and_execs_init(tmp_path: Path) -> None:
    opt_dir = tmp_path / "opt"
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    args_log = tmp_path / "args.log"
    stub_init = _make_stub_init(tmp_path / "stub_init.sh", args_log)
    _seed_opt_dir(opt_dir, {"xiaomi_gateway3": "AlexxIT/XiaomiGateway3@v4.3.0"})

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HA_GATEWAY_OPT_DIR": str(opt_dir),
        "HA_CONFIG_DIR": str(cfg_dir),
        "HA_INIT_BIN": str(stub_init),
    }
    res = subprocess.run(
        [str(ENTRYPOINT), "--flag", "value with space"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert res.returncode == 0, res.stderr
    assert (cfg_dir / "custom_components" / "xiaomi_gateway3" / ".ha-gateway-version").read_text(
        encoding="utf-8"
    ).strip() == "AlexxIT/XiaomiGateway3@v4.3.0"
    assert (cfg_dir / "configuration.yaml").read_text(encoding="utf-8") == "default_config:\n"
    assert (cfg_dir / "knx.yaml").read_text(encoding="utf-8") == "switch: []\n"
    assert (cfg_dir / "packages" / "light_fusion.yaml").read_text(
        encoding="utf-8"
    ) == "template: []\n"
    assert (cfg_dir / "prompts" / "assistant_system_prompt.txt").read_text(
        encoding="utf-8"
    ) == "prompt\n"
    assert (cfg_dir / "automations.yaml").read_text(encoding="utf-8") == "[]\n"
    assert (cfg_dir / "scripts.yaml").read_text(encoding="utf-8") == "{}\n"
    assert (cfg_dir / "scenes.yaml").read_text(encoding="utf-8") == "[]\n"
    for rel in (
        "configuration.yaml",
        "knx.yaml",
        "packages/light_fusion.yaml",
        "prompts/assistant_system_prompt.txt",
        "automations.yaml",
        "scripts.yaml",
        "scenes.yaml",
        ".ha-gateway-managed-files",
    ):
        assert ((cfg_dir / rel).stat().st_mode & 0o777) == 0o644, f"{rel} mode mismatch"
    assert not (cfg_dir / ".ha-gateway-seeded").exists()
    assert args_log.read_text(encoding="utf-8").splitlines() == ["--flag", "value with space"]


def test_entrypoint_updates_git_managed_configs_while_preserving_runtime_state(
    tmp_path: Path,
) -> None:
    opt_dir = tmp_path / "opt"
    cfg_dir = tmp_path / "config"
    args_log = tmp_path / "args.log"
    stub_init = _make_stub_init(tmp_path / "stub_init.sh", args_log)

    _seed_opt_dir(
        opt_dir,
        {
            "unchanged": "repo/unchanged@v1.0.0",
            "upgraded": "repo/upgraded@v2.0.0",
            "hacs_managed": "repo/hacs_managed@v1.0.0",
        },
    )

    # Pre-existing stale Git-managed files.
    (cfg_dir / "packages").mkdir(parents=True)
    (cfg_dir / "prompts").mkdir(parents=True)
    (cfg_dir / "configuration.yaml").write_text("# stale config\n", encoding="utf-8")
    (cfg_dir / "knx.yaml").write_text("# stale knx\n", encoding="utf-8")
    (cfg_dir / "packages" / "light_fusion.yaml").write_text("# stale light\n", encoding="utf-8")
    (cfg_dir / "prompts" / "assistant_system_prompt.txt").write_text(
        "# stale prompt\n", encoding="utf-8"
    )

    # Pre-existing runtime state & user-created files (must never be overwritten).
    user_pkg = cfg_dir / "packages" / "user_custom.yaml"
    user_pkg.write_text("# user custom package\n", encoding="utf-8")
    storage = cfg_dir / ".storage"
    storage.mkdir(parents=True)
    storage_file = storage / "core.config_entries"
    storage_file.write_text('{"user": "state"}\n', encoding="utf-8")
    db_file = cfg_dir / "home-assistant_v2.db"
    db_file.write_text("sqlite-binary-stub", encoding="utf-8")
    (cfg_dir / "automations.yaml").write_text("- id: '1'\n", encoding="utf-8")
    (cfg_dir / "scripts.yaml").write_text("morning: {}\n", encoding="utf-8")
    (cfg_dir / "scenes.yaml").write_text("- id: 's1'\n", encoding="utf-8")

    unchanged = cfg_dir / "custom_components" / "unchanged"
    unchanged.mkdir(parents=True)
    (unchanged / ".ha-gateway-version").write_text("repo/unchanged@v1.0.0\n", encoding="utf-8")
    sentinel = unchanged / "keep.txt"
    sentinel.write_text("do-not-touch\n", encoding="utf-8")

    upgraded = cfg_dir / "custom_components" / "upgraded"
    upgraded.mkdir(parents=True)
    (upgraded / ".ha-gateway-version").write_text("repo/upgraded@v1.0.0\n", encoding="utf-8")
    (upgraded / "stale.py").write_text("# stale\n", encoding="utf-8")

    hacs_dir = cfg_dir / "custom_components" / "hacs_managed"
    hacs_dir.mkdir(parents=True)
    hacs_marker = hacs_dir / "upgraded_by_hacs.txt"
    hacs_marker.write_text("v2\n", encoding="utf-8")

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HA_GATEWAY_OPT_DIR": str(opt_dir),
        "HA_CONFIG_DIR": str(cfg_dir),
        "HA_INIT_BIN": str(stub_init),
    }
    res = subprocess.run([str(ENTRYPOINT)], env=env, capture_output=True, text=True, check=False)

    assert res.returncode == 0, res.stderr
    # Git-managed files refreshed from image.
    assert (cfg_dir / "configuration.yaml").read_text(encoding="utf-8") == "default_config:\n"
    assert (cfg_dir / "knx.yaml").read_text(encoding="utf-8") == "switch: []\n"
    assert (cfg_dir / "packages" / "light_fusion.yaml").read_text(
        encoding="utf-8"
    ) == "template: []\n"
    assert (cfg_dir / "prompts" / "assistant_system_prompt.txt").read_text(
        encoding="utf-8"
    ) == "prompt\n"
    # Runtime state & user files preserved intact.
    assert user_pkg.read_text(encoding="utf-8") == "# user custom package\n"
    assert storage_file.read_text(encoding="utf-8") == '{"user": "state"}\n'
    assert db_file.read_text(encoding="utf-8") == "sqlite-binary-stub"
    assert (cfg_dir / "automations.yaml").read_text(encoding="utf-8") == "- id: '1'\n"
    assert (cfg_dir / "scripts.yaml").read_text(encoding="utf-8") == "morning: {}\n"
    assert (cfg_dir / "scenes.yaml").read_text(encoding="utf-8") == "- id: 's1'\n"
    # Components synced only when version marker exists and differs.
    assert sentinel.is_file()
    assert not (upgraded / "stale.py").exists()
    assert (upgraded / ".ha-gateway-version").read_text(encoding="utf-8").strip() == (
        "repo/upgraded@v2.0.0"
    )
    assert hacs_marker.is_file()


def test_entrypoint_skips_rewrite_when_git_managed_files_identical(tmp_path: Path) -> None:
    opt_dir = tmp_path / "opt"
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    args_log = tmp_path / "args.log"
    stub_init = _make_stub_init(tmp_path / "stub_init.sh", args_log)
    _seed_opt_dir(opt_dir, {})

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HA_GATEWAY_OPT_DIR": str(opt_dir),
        "HA_CONFIG_DIR": str(cfg_dir),
        "HA_INIT_BIN": str(stub_init),
    }
    res1 = subprocess.run([str(ENTRYPOINT)], env=env, capture_output=True, text=True, check=False)
    assert res1.returncode == 0, res1.stderr

    knx_path = cfg_dir / "knx.yaml"
    before_stat = knx_path.stat()

    res2 = subprocess.run([str(ENTRYPOINT)], env=env, capture_output=True, text=True, check=False)
    assert res2.returncode == 0, res2.stderr
    after_stat = knx_path.stat()
    assert after_stat.st_ino == before_stat.st_ino
    assert after_stat.st_mtime_ns == before_stat.st_mtime_ns
    assert knx_path.read_text(encoding="utf-8") == "switch: []\n"


def test_entrypoint_prunes_removed_managed_files_while_keeping_user_files(
    tmp_path: Path,
) -> None:
    opt_dir = tmp_path / "opt"
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    args_log = tmp_path / "args.log"
    stub_init = _make_stub_init(tmp_path / "stub_init.sh", args_log)
    _seed_opt_dir(opt_dir, {})
    removed_pkg = opt_dir / "default_config" / "packages" / "old_managed.yaml"
    removed_pkg.write_text("template: []\n", encoding="utf-8")

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HA_GATEWAY_OPT_DIR": str(opt_dir),
        "HA_CONFIG_DIR": str(cfg_dir),
        "HA_INIT_BIN": str(stub_init),
    }
    res1 = subprocess.run([str(ENTRYPOINT)], env=env, capture_output=True, text=True, check=False)
    assert res1.returncode == 0, res1.stderr
    assert (cfg_dir / "packages" / "old_managed.yaml").is_file()

    # User creates a custom package alongside managed files.
    user_pkg = cfg_dir / "packages" / "user_custom.yaml"
    user_pkg.write_text("# keep me\n", encoding="utf-8")

    # Next image version removes old_managed.yaml from default_config.
    removed_pkg.unlink()
    res2 = subprocess.run([str(ENTRYPOINT)], env=env, capture_output=True, text=True, check=False)
    assert res2.returncode == 0, res2.stderr
    assert not (cfg_dir / "packages" / "old_managed.yaml").exists()
    assert (cfg_dir / "packages" / "light_fusion.yaml").is_file()
    assert user_pkg.read_text(encoding="utf-8") == "# keep me\n"


def test_entrypoint_fails_when_init_binary_missing(tmp_path: Path) -> None:
    opt_dir = tmp_path / "opt"
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    _seed_opt_dir(opt_dir, {})

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HA_GATEWAY_OPT_DIR": str(opt_dir),
        "HA_CONFIG_DIR": str(cfg_dir),
        "HA_INIT_BIN": str(tmp_path / "does_not_exist"),
    }
    res = subprocess.run([str(ENTRYPOINT)], env=env, capture_output=True, text=True, check=False)

    assert res.returncode != 0
