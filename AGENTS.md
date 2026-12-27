# home-control

全屋智能家居（DeepSmart KNX + 米家生态 + Home Assistant + 大模型）集成、配置生成与容器部署

## 目录结构

- `src/home_control/`：核心 Python 包（`models.py`、`env_loader.py`、`deepsmart_client.py`、`ha_generator.py`、`cli.py`）。
- `configs/`：脱敏后的网关点位快照 `deepsmart_snapshot.json` 与自动生成的 Home Assistant 配置目录 `configs/ha/`。
- `docker/`：预置自定义集成的 `linux/arm64` 镜像（`Dockerfile`、`fetch_components.py`、`ha-gateway-entrypoint.sh`、`build_and_push.sh`、`docker-compose.zspace.yml`）。
- `tests/`：pytest 单测、启动脚本沙盘测试与 CLI smoke 集成测试。
- `docs/`：正式轮次批准版 `PLAN.md`。

## 开发注意事项

- **凭据隔离**：真实凭据（密码 / 密钥）与本地配置放项目根 `.env.local`（已 gitignore），不得提交或写入日志 / 异常消息；`.env.example` 密钥仅留占位符，非敏感项可提供推荐值。
- **目录级 `.gitignore`**：子目录忽略规则写在对应目录（如 `docker/.gitignore` 忽略 `.build-cache/`），不要堆到根 `.gitignore`。
- **配置重新生成**：修改 `src/home_control/ha_generator.py` 后运行 `uv run home-control generate`（离线读快照）或 `uv run home-control sync`（直连网关重新导出并生成）；`2026.12.3` 的 `template.climate` 中 `hvac_modes` / `fan_modes` 必须为模板字符串而非裸 YAML 列表。
- **构建与流量**：`docker/build_and_push.sh` 会增量复用 `docker/.build-cache/custom_components`、走清华 PyPI 源并 `unset` 本地代理环境变量直连阿里云北京 ACR，避免消耗代理流量。
- **校验门禁**：Home Assistant `check_config` 在部分配置错误下仍可能返回退出码 `0`，脚本校验必须同时检查输出中是否出现 `ERROR:` / `Invalid config`。
