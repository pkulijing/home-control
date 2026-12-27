"""环境变量与 .env.local 加载器（不在异常或 repr 中泄露密码）。"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class GatewayCredentials:
    base_url: str
    username: str
    password: str = field(repr=False)


def parse_dotenv(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    result: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        if key:
            result[key] = val
    return result


def load_gateway_credentials(
    env_file: Path | None = Path(".env.local"),
    environ: Mapping[str, str] | None = None,
) -> GatewayCredentials:
    file_vars = parse_dotenv(env_file) if env_file is not None else {}
    env_vars = os.environ if environ is None else environ

    def _get(key: str) -> str:
        if key in env_vars and env_vars[key] != "":
            return env_vars[key]
        return file_vars.get(key, "")

    base_url = _get("DEEPSMART_BASE_URL").rstrip("/")
    username = _get("DEEPSMART_USERNAME")
    password = _get("DEEPSMART_PASSWORD")

    missing = [
        name
        for name, value in (
            ("DEEPSMART_BASE_URL", base_url),
            ("DEEPSMART_USERNAME", username),
            ("DEEPSMART_PASSWORD", password),
        )
        if not value
    ]
    if missing:
        raise ValueError(f"Missing required gateway environment variable(s): {', '.join(missing)}")

    return GatewayCredentials(base_url=base_url, username=username, password=password)
