# home-control

全屋智能家居（DeepSmart KNX + 米家生态 + Home Assistant + 大模型）集成、配置生成与容器部署

## 目录结构

- `src/home_control/`：核心 Python 包（`models.py`、`env_loader.py`、`deepsmart_client.py`、`ha_generator.py`、`cli.py`）。
- `configs/`：脱敏后的网关点位快照 `deepsmart_snapshot.json` 与自动生成的 Home Assistant 声明式配置目录 `configs/ha/`。
- `Dockerfile` / `.dockerignore` / `docker-compose.yml`：根目录自包含多阶段构建与本机调试 Compose（生产部署 YAML 见 `README.md`）。
- `.github/workflows/docker.yml`：GitHub Actions 流水线（测试 + 配置漂移检查 → 离线 `check_config` 门禁 → `linux/amd64,linux/arm64` 双架构推送阿里云北京 ACR）。
- `docker/`：镜像构建阶段使用的 `fetch_components.py`、CI/本地离线校验门禁 `verify_image.sh` 与容器内分层同步启动脚本 `ha-gateway-entrypoint.sh`。
- `tests/`：pytest 单测、插件拉取单测、校验与启动脚本沙盘测试及 CLI smoke 集成测试。
- `docs/`：正式轮次批准版 `PLAN.md`。

## 开发注意事项

- **凭据隔离**：真实凭据（密码 / 密钥）与本地配置放项目根 `.env.local`（已 gitignore），不得提交或写入日志 / 异常消息；`.env.example` 密钥仅留占位符，非敏感项可提供推荐值。
- **目录级 `.gitignore`**：子目录忽略规则写在对应目录（如 `docker/.gitignore` 忽略 `.build-cache/`），不要堆到根 `.gitignore`；根目录 `/config/` 仅忽略本地 Compose 调试挂载数据。
- **配置重新生成**：修改 `src/home_control/ha_generator.py` 后运行 `uv run home-control generate`（离线读快照）或 `uv run home-control sync`（直连网关重新导出并生成），否则 CI 中 `test -z "$(git status --porcelain -- configs/ha)"` 会失败；`2026.12.3` 的 `template.climate` 中 `hvac_modes` / `fan_modes` 必须为模板字符串而非裸 YAML 列表。
- **镜像构建与 CI**：生产镜像统一由 GitHub Actions 多阶段构建并推送至公开 ACR 仓库，极空间通过 Watchtower 自动更新；上游 `home-assistant` 基础镜像使用 OCI `tar+zstd` 层，推送阿里云个人版 ACR 必须设 `outputs: type=registry,oci-mediatypes=false,compression=gzip,compression-level=3,force-compression=true`（避免 `blob type invalid`）；本机调试构建可按需传 `--build-arg PIP_INDEX_URL=https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple` 走清华源。
- **分层同步契约**：`docker/ha-gateway-entrypoint.sh` 每次启动同步 Git 托管的 `configuration.yaml`、`knx.yaml`、`packages/*`、`prompts/*`（并通过 `.ha-gateway-managed-files` 清理已从仓库移除的历史托管文件）与带 `.ha-gateway-version` 标记的 `custom_components/*`；绝不覆盖 `.storage/`、数据库、用户自建 `packages/`、HACS 升级的插件及已存在的 `automations.yaml` / `scripts.yaml` / `scenes.yaml`。
- **校验门禁**：Home Assistant `check_config` 在部分配置错误下仍可能返回退出码 `0`，CI 与本地校验必须同时检查输出中是否出现 `ERROR:` / `Invalid config`。
