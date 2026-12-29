"""home-control 命令行入口：export / generate / sync。"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from home_control.deepsmart_client import DeepSmartClient, UrllibTransport
from home_control.env_loader import load_gateway_credentials
from home_control.ha_generator import EntityBindings, HaConfigGenerator, load_entity_bindings
from home_control.models import DeepSmartSnapshot

DEFAULT_BINDINGS_PATH = Path("configs/entity_bindings.json")


def _resolve_bindings(bindings_path: Path | None) -> EntityBindings:
    if bindings_path is not None:
        return load_entity_bindings(bindings_path)
    if DEFAULT_BINDINGS_PATH.is_file():
        return load_entity_bindings(DEFAULT_BINDINGS_PATH)
    return EntityBindings()


def _write_snapshot(snapshot: DeepSmartSnapshot, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(snapshot.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _read_snapshot(path: Path) -> DeepSmartSnapshot:
    return DeepSmartSnapshot.from_dict(json.loads(path.read_text(encoding="utf-8")))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="home-control", description="DeepSmart -> HA 配置工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_export = sub.add_parser("export", help="从 DeepSmart 网关只读导出快照 JSON")
    p_export.add_argument("--env-file", type=Path, default=Path(".env.local"))
    p_export.add_argument("--snapshot", type=Path, default=Path("configs/deepsmart_snapshot.json"))

    p_gen = sub.add_parser("generate", help="根据快照 JSON 生成 Home Assistant 配置")
    p_gen.add_argument("--snapshot", type=Path, default=Path("configs/deepsmart_snapshot.json"))
    p_gen.add_argument(
        "--bindings",
        type=Path,
        default=None,
        help="可选的米家实体绑定 JSON（默认读取 configs/entity_bindings.json）",
    )
    p_gen.add_argument("--output", type=Path, default=Path("configs/ha"))

    p_sync = sub.add_parser("sync", help="导出快照并立即生成 Home Assistant 配置")
    p_sync.add_argument("--env-file", type=Path, default=Path(".env.local"))
    p_sync.add_argument("--snapshot", type=Path, default=Path("configs/deepsmart_snapshot.json"))
    p_sync.add_argument(
        "--bindings",
        type=Path,
        default=None,
        help="可选的米家实体绑定 JSON（默认读取 configs/entity_bindings.json）",
    )
    p_sync.add_argument("--output", type=Path, default=Path("configs/ha"))

    return parser


def run_cli(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "export":
        creds = load_gateway_credentials(env_file=args.env_file)
        snapshot = DeepSmartClient(creds, UrllibTransport(creds.base_url)).fetch_snapshot()
        _write_snapshot(snapshot, args.snapshot)
        print(
            f"Exported {len(snapshot.rooms)} rooms, {len(snapshot.devices)} devices, "
            f"{len(snapshot.drivers)} drivers -> {args.snapshot}"
        )
        return 0

    if args.command == "generate":
        snapshot = _read_snapshot(args.snapshot)
        bindings = _resolve_bindings(args.bindings)
        HaConfigGenerator(bindings=bindings).generate(snapshot, args.output)
        print(f"Generated Home Assistant configuration -> {args.output}")
        return 0

    if args.command == "sync":
        bindings = _resolve_bindings(args.bindings)
        creds = load_gateway_credentials(env_file=args.env_file)
        snapshot = DeepSmartClient(creds, UrllibTransport(creds.base_url)).fetch_snapshot()
        _write_snapshot(snapshot, args.snapshot)
        HaConfigGenerator(bindings=bindings).generate(snapshot, args.output)
        print(
            f"Synced {len(snapshot.rooms)} rooms, {len(snapshot.devices)} devices -> "
            f"{args.snapshot} and {args.output}"
        )
        return 0

    raise ValueError(f"Unsupported command: {args.command}")


def main() -> None:
    raise SystemExit(run_cli())
