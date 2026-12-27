# Round 0 · 全屋 HA 配置生成与容器镜像

> 读者：本项目维护者与后续开发 Agent · 了解全屋 DeepSmart KNX 导出、Home Assistant 配置生成及极空间 ha-gateway 镜像自动构建与部署的架构决策与验收方式
> 来源：与用户对话（全屋 DeepSmart KNX + 米家多模网关 2 + 大模型接入 Home Assistant，并对齐 `family-library` / `family-doctor` 的 GitHub Actions + 阿里云公开 ACR + 极空间 Watchtower 部署体系）

## 目标

1. 从局域网 DeepSmart 网关（`http://192.168.31.111`）只读导出全部 6 个房间、21 个设备点位及串口 `.dat` 翻译表，保存为脱敏快照 `configs/deepsmart_snapshot.json`，并自动生成适配 Home Assistant `2026.12.3` 的全屋声明式配置 `configs/ha/`。
2. 通过根目录自包含多阶段 `Dockerfile` 与 `.github/workflows/docker.yml`，在 GitHub Actions 上完成测试、配置漂移检查与离线 `check_config` 门禁后，构建并推送预置 5 个核心自定义集成及其依赖的 `linux/amd64,linux/arm64` 双架构镜像至阿里云北京 ACR 公开仓库 `crpi-yv7aerydikiw3lai.cn-beijing.personal.cr.aliyuncs.com/pkulijing-dev/ha-gateway`（`:latest` 与 `:sha-<短哈希>`），在极空间 Z2Pro 通过 `./config:/config` + 现有 Watchtower 自动热更。

## 关键决策

1. **物理留用 DeepSmart 网关并走局域网 `3671` 端口（建议路由器禁外网）**
   - 理由：网关已将 KNX 双绞线灯路及 RS485 串口上的杜亚窗帘（`COM1`）、海尔空调（`COM4`）、Modbus-RTU 新风（`COM2`）统一映射为标准 KNXnet/IP `3671` 端口，零额外硬件成本；在主路由禁止其访问外网即可隔离原厂云端依赖与弱口令风险，同时快照保留完整 `.dat` 字典作未来替换硬件的退路。
2. **底层 KNX 原始寄存器 + 上层 `template` 融合实体**
   - 理由：窗帘（1-byte `0`/`1`/`2`）、海尔空调（`libhaier` 非标模式与风速枚举值）、新风均采用原始 KNX 实体承载总线通信，再在上层封装统一面向用户和大模型的 `light` / `cover` / `climate` / `fan` 实体；灯具在未绑定米家蓝牙 Mesh 灯泡前开箱即用，绑定后保持 KNX 供电回路常通电、日常软开关并支持墙面误断电自动合闸自愈。
3. **根目录自包含多阶段构建 + GitHub Actions 双架构推送公开 ACR**
   - 理由：与 `family-library` / `family-doctor` 保持完全一致；构建与拉取海外插件全在 GitHub 云端 runner 完成，不消耗本机代理流量，也不依赖宿主机预缓存目录。显式关闭 Buildx `provenance: false` 与 `sbom: false`，防止多架构 attestation 干扰极空间与 Watchtower；推送凭据仅存 GitHub Actions Secrets，公开仓库允许极空间免密拉取并接入现有 `nickfedor/watchtower:latest`。
4. **`/config` 分层同步配合 Watchtower 自动热更**
   - 理由：HA 将声明式配置与运行时状态混放在 `/config`。每次容器启动时，`docker/ha-gateway-entrypoint.sh` 自动刷新 Git 托管的 `configuration.yaml`、`knx.yaml`、`packages/*`、`prompts/*`（内容变化时原子替换）及带 `.ha-gateway-version` 标记的预置 `custom_components/*`；同时永不覆盖 `.storage/`、数据库、用户自建 `packages/`、HACS 升级的插件及已存在的 `automations.yaml` / `scripts.yaml` / `scenes.yaml`（仅首次缺失时初始化空壳）。
5. **适配 Z2Pro（ARM64，4GB 内存）采用单容器架构**
   - 理由：部署单一 `ha-gateway` 容器（`network_mode: host`，常驻约 300MB 内存），第一阶段直接通过 iPhone / 安卓官方 Home Assistant App 配合千问 / DeepSeek 验证语音与对话控制。
6. **在当前隔离工作树 `nereid` 按 `--no-worktree` 推进 Round 0**
   - 理由：当前已处于 Orca 分配的独立 linked worktree 内，按规范不嵌套创建二级 worktree。

## 实施提纲

1. 配置 `.env.example` 与 `.env.local`（验证忽略规则），引入 `pyyaml` 依赖。
2. 实连 `192.168.31.111` 导出脱敏快照 `configs/deepsmart_snapshot.json`，实现 `src/home_control/` 生成 `configs/ha/`（含 `automations.yaml` / `scripts.yaml` / `scenes.yaml` include 声明与千问 / DeepSeek 系统提示词）。
3. 实现 `docker/fetch_components.py`（支持 `--output-dir`、下载重试、可选 `gh` 回退）、`docker/verify_image.sh`（命名卷隔离的离线 `check_config` 门禁）与 `docker/ha-gateway-entrypoint.sh`（`/config` 分层原子同步、托管文件清单清理与版本标记插件更新）。
4. 在根目录编写自包含多阶段 `Dockerfile`（默认官方 PyPI，可选 `ARG PIP_INDEX_URL`）、`.dockerignore`、本机调试用 `docker-compose.yml`（`build: .` + `./config:/config`）及 `.github/workflows/docker.yml`（`test` + 漂移检查 → 离线 `check_config` 门禁 → 双架构推送 ACR）。
5. 补齐并跑通导出器、配置生成器、插件拉取、启动脚本沙盘及 CLI 集成测试；本机验证多阶段 `Dockerfile` 构建与两次启动分层同步语义（不从本机推送 ACR）。
6. 更新 `README.md`（含极空间 Watchtower 生产 Compose YAML 与公开仓库前置配置步骤）与 `AGENTS.md`，跑 `/review-loop`、`pre-commit`、`pytest`、`ruff`，以中文 semantic format 提交并推送。

## 验收

- `uv run pytest -v`、`uv run ruff check .`、`uv run ruff format --check .` 与 `pre-commit run --all-files` 全部通过。
- `configs/deepsmart_snapshot.json` 覆盖 6 个房间、21 个设备及 `.dat` 字典且不含密码、cookie、序列号与 MAC；`configs/ha/` 不含占位地址 `0/0/0`，`uv run home-control generate` 后 `configs/ha/` 无未提交漂移。
- 根 `Dockerfile` 可在无本地 `.build-cache/` 依赖下自包含构建；离线 `--network none` 首次启动完成 `check_config` 零错误且生成 5 个可读 `custom_components` 与 `automations.yaml` / `scripts.yaml` / `scenes.yaml`，二次启动自动刷新被改旧的 Git 托管文件同时完整保留用户运行时文件。
- `.github/workflows/docker.yml` 配置 `linux/amd64,linux/arm64`、`provenance: false`、`sbom: false`、`:latest`（仅 `master`）与 `:sha-<短哈希>`；待用户在 GitHub Secrets 配置 `ACR_USERNAME` / `ACR_PASSWORD` 并将 ACR 仓库设为公开后，合入 `master` 自动构建推送。
