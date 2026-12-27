#!/usr/bin/env python3
"""Fetch pinned Home Assistant custom integrations into --output-dir (default: docker/.build-cache/)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ComponentSpec:
    repo: str
    tag: str
    domain: str
    asset: str | None = None


COMPONENTS: tuple[ComponentSpec, ...] = (
    ComponentSpec(
        repo="XiaoMi/ha_xiaomi_home",
        tag="v0.5.0",
        domain="xiaomi_home",
        asset="xiaomi_home.zip",
    ),
    ComponentSpec(
        repo="AlexxIT/XiaomiGateway3",
        tag="v4.3.0",
        domain="xiaomi_gateway3",
    ),
    ComponentSpec(
        repo="jekalmin/extended_openai_conversation",
        tag="2.0.3",
        domain="extended_openai_conversation",
    ),
    ComponentSpec(
        repo="hasscc/hass-edge-tts",
        tag="v0.7.8",
        domain="edge_tts",
        asset="edge_tts.zip",
    ),
    ComponentSpec(
        repo="hacs/integration",
        tag="2.0.5",
        domain="hacs",
        asset="hacs.zip",
    ),
)

CACHE_DIR = Path(__file__).resolve().parent / ".build-cache"
_DOWNLOAD_ATTEMPTS = 3
_RETRY_DELAY_SECONDS = 2.0


def _download_zip(spec: ComponentSpec, dest_zip: Path) -> None:
    if spec.asset:
        url = f"https://github.com/{spec.repo}/releases/download/{spec.tag}/{spec.asset}"
    else:
        url = f"https://github.com/{spec.repo}/archive/refs/tags/{spec.tag}.zip"

    last_exc: Exception | None = None
    for attempt in range(1, _DOWNLOAD_ATTEMPTS + 1):
        req = urllib.request.Request(url, headers={"User-Agent": "home-control-builder"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp, dest_zip.open("wb") as out:
                shutil.copyfileobj(resp, out)
            return
        except Exception as exc:
            last_exc = exc
            if attempt < _DOWNLOAD_ATTEMPTS and _RETRY_DELAY_SECONDS > 0:
                time.sleep(_RETRY_DELAY_SECONDS)

    if spec.asset and shutil.which("gh") is not None:
        subprocess.run(
            [
                "gh",
                "release",
                "download",
                spec.tag,
                "--repo",
                spec.repo,
                "--pattern",
                spec.asset,
                "--output",
                str(dest_zip),
                "--clobber",
            ],
            check=True,
            timeout=120,
        )
        return
    assert last_exc is not None
    raise last_exc


def _manifest_matches_domain(manifest_path: Path, domain: str) -> dict[str, object] | None:
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if isinstance(data, dict) and data.get("domain") == domain:
        return data
    return None


def _extract_component(
    zip_path: Path, domain: str, expected_ver: str, target_dir: Path
) -> dict[str, object]:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(tmp_path)

        candidates: list[tuple[Path, dict[str, object]]] = []
        for manifest in tmp_path.rglob("manifest.json"):
            data = _manifest_matches_domain(manifest, domain)
            if data is not None:
                candidates.append((manifest.parent, data))

        if not candidates:
            raise RuntimeError(f"Cannot locate valid component '{domain}' in {zip_path.name}")

        src_dir, manifest_data = sorted(candidates, key=lambda item: len(item[0].parts))[0]

        # Stage and mark version before swapping so a bad zip never corrupts existing cache.
        parent_dir = target_dir.parent
        parent_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent_dir, prefix=f".{domain}.stage.") as stage_tmp:
            stage_dir = Path(stage_tmp) / domain
            shutil.copytree(src_dir, stage_dir)
            (stage_dir / ".ha-gateway-version").write_text(f"{expected_ver}\n", encoding="utf-8")

            backup_dir = parent_dir / f".{domain}.bak.{os.getpid()}"
            if backup_dir.exists():
                shutil.rmtree(backup_dir)
            if target_dir.exists():
                target_dir.rename(backup_dir)
            try:
                stage_dir.rename(target_dir)
            except Exception:
                if backup_dir.exists() and not target_dir.exists():
                    backup_dir.rename(target_dir)
                raise
            finally:
                if backup_dir.exists():
                    shutil.rmtree(backup_dir)

        return manifest_data


def _write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.tmp.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(content)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch pinned HA custom integrations")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=CACHE_DIR,
        help="Output directory for custom_components/ and requirements.txt",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download all integrations even if matching version is cached",
    )
    args = parser.parse_args()

    output_dir = args.output_dir.resolve()
    custom_dir = output_dir / "custom_components"
    custom_dir.mkdir(parents=True, exist_ok=True)

    requirements: dict[str, None] = {}
    fetched = 0
    reused = 0
    with tempfile.TemporaryDirectory() as dl_tmp:
        dl_root = Path(dl_tmp)
        for spec in COMPONENTS:
            expected_ver = f"{spec.repo}@{spec.tag}"
            target_dir = custom_dir / spec.domain
            version_file = target_dir / ".ha-gateway-version"
            manifest_path = target_dir / "manifest.json"

            cached_manifest = (
                _manifest_matches_domain(manifest_path, spec.domain)
                if (
                    not args.force
                    and version_file.is_file()
                    and manifest_path.is_file()
                    and version_file.read_text(encoding="utf-8").strip() == expected_ver
                )
                else None
            )

            if cached_manifest is not None:
                print(f"Reusing cached {expected_ver} ({spec.domain})")
                manifest = cached_manifest
                reused += 1
            else:
                zip_path = dl_root / f"{spec.domain}.zip"
                print(f"Fetching {expected_ver} ({spec.domain})...")
                _download_zip(spec, zip_path)
                manifest = _extract_component(zip_path, spec.domain, expected_ver, target_dir)
                fetched += 1

            raw_reqs = manifest.get("requirements")
            if isinstance(raw_reqs, list):
                for req in raw_reqs:
                    requirements[str(req)] = None

    req_file = output_dir / "requirements.txt"
    req_lines = list(requirements.keys())
    _write_atomic(req_file, "\n".join(req_lines) + "\n")
    print(f"Ready: {reused} cached, {fetched} downloaded -> {custom_dir}")
    print(f"Collected {len(req_lines)} requirements into {req_file}: {req_lines}")


if __name__ == "__main__":
    main()
