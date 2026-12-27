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
    assert (cfg_dir / "packages" / "light_fusion.yaml").is_file()
    assert (cfg_dir / "prompts" / "assistant_system_prompt.txt").is_file()
    assert (cfg_dir / ".ha-gateway-seeded").is_file()
    assert args_log.read_text(encoding="utf-8").splitlines() == ["--flag", "value with space"]


def test_entrypoint_preserves_user_data_and_upgrades_changed_component(tmp_path: Path) -> None:
    opt_dir = tmp_path / "opt"
    cfg_dir = tmp_path / "config"
    args_log = tmp_path / "args.log"
    stub_init = _make_stub_init(tmp_path / "stub_init.sh", args_log)

    _seed_opt_dir(
        opt_dir,
        {
            "unchanged": "repo/unchanged@v1.0.0",
            "upgraded": "repo/upgraded@v2.0.0",
        },
    )

    # Pre-existing runtime state & user customizations.
    storage = cfg_dir / ".storage"
    storage.mkdir(parents=True)
    storage_file = storage / "core.config_entries"
    storage_file.write_text('{"user": "state"}\n', encoding="utf-8")
    user_cfg = cfg_dir / "configuration.yaml"
    user_cfg.write_text("# user customized\n", encoding="utf-8")
    (cfg_dir / ".ha-gateway-seeded").write_text("seeded\n", encoding="utf-8")

    unchanged = cfg_dir / "custom_components" / "unchanged"
    unchanged.mkdir(parents=True)
    (unchanged / ".ha-gateway-version").write_text("repo/unchanged@v1.0.0\n", encoding="utf-8")
    sentinel = unchanged / "keep.txt"
    sentinel.write_text("do-not-touch\n", encoding="utf-8")

    upgraded = cfg_dir / "custom_components" / "upgraded"
    upgraded.mkdir(parents=True)
    (upgraded / ".ha-gateway-version").write_text("repo/upgraded@v1.0.0\n", encoding="utf-8")
    (upgraded / "stale.py").write_text("# stale\n", encoding="utf-8")

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HA_GATEWAY_OPT_DIR": str(opt_dir),
        "HA_CONFIG_DIR": str(cfg_dir),
        "HA_INIT_BIN": str(stub_init),
    }
    res = subprocess.run([str(ENTRYPOINT)], env=env, capture_output=True, text=True, check=False)

    assert res.returncode == 0, res.stderr
    assert storage_file.read_text(encoding="utf-8") == '{"user": "state"}\n'
    assert user_cfg.read_text(encoding="utf-8") == "# user customized\n"
    assert sentinel.is_file()
    assert not (upgraded / "stale.py").exists()
    assert (upgraded / ".ha-gateway-version").read_text(encoding="utf-8").strip() == (
        "repo/upgraded@v2.0.0"
    )


def test_entrypoint_does_not_rollback_hacs_component_or_resurrect_deleted_configs(
    tmp_path: Path,
) -> None:
    opt_dir = tmp_path / "opt"
    cfg_dir = tmp_path / "config"
    args_log = tmp_path / "args.log"
    stub_init = _make_stub_init(tmp_path / "stub_init.sh", args_log)
    _seed_opt_dir(opt_dir, {"hacs_managed": "repo/hacs_managed@v1.0.0"})

    # Simulate an already-seeded config where the user removed knx.yaml and light_fusion.yaml
    # and upgraded a pre-baked integration via HACS (removing .ha-gateway-version).
    (cfg_dir / "custom_components" / "hacs_managed").mkdir(parents=True)
    custom_marker = cfg_dir / "custom_components" / "hacs_managed" / "upgraded_by_hacs.txt"
    custom_marker.write_text("v2\n", encoding="utf-8")
    (cfg_dir / ".ha-gateway-seeded").write_text("seeded\n", encoding="utf-8")

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HA_GATEWAY_OPT_DIR": str(opt_dir),
        "HA_CONFIG_DIR": str(cfg_dir),
        "HA_INIT_BIN": str(stub_init),
    }
    res = subprocess.run([str(ENTRYPOINT)], env=env, capture_output=True, text=True, check=False)

    assert res.returncode == 0, res.stderr
    assert custom_marker.is_file()
    assert not (cfg_dir / "knx.yaml").exists()
    assert not (cfg_dir / "packages" / "light_fusion.yaml").exists()
    assert not (cfg_dir / "prompts" / "assistant_system_prompt.txt").exists()


def test_entrypoint_preserves_existing_subconfigs_when_unseeded(tmp_path: Path) -> None:
    opt_dir = tmp_path / "opt"
    cfg_dir = tmp_path / "config"
    (cfg_dir / "packages").mkdir(parents=True)
    (cfg_dir / "prompts").mkdir(parents=True)
    (cfg_dir / "knx.yaml").write_text("# user knx\n", encoding="utf-8")
    (cfg_dir / "packages" / "light_fusion.yaml").write_text("# user lights\n", encoding="utf-8")
    (cfg_dir / "prompts" / "assistant_system_prompt.txt").write_text(
        "# user prompt\n", encoding="utf-8"
    )
    args_log = tmp_path / "args.log"
    stub_init = _make_stub_init(tmp_path / "stub_init.sh", args_log)
    _seed_opt_dir(opt_dir, {})

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HA_GATEWAY_OPT_DIR": str(opt_dir),
        "HA_CONFIG_DIR": str(cfg_dir),
        "HA_INIT_BIN": str(stub_init),
    }
    res = subprocess.run([str(ENTRYPOINT)], env=env, capture_output=True, text=True, check=False)

    assert res.returncode == 0, res.stderr
    assert (cfg_dir / "knx.yaml").read_text(encoding="utf-8") == "# user knx\n"
    assert (cfg_dir / "packages" / "light_fusion.yaml").read_text(encoding="utf-8") == (
        "# user lights\n"
    )
    assert (cfg_dir / "prompts" / "assistant_system_prompt.txt").read_text(encoding="utf-8") == (
        "# user prompt\n"
    )
    assert (cfg_dir / ".ha-gateway-seeded").is_file()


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
