# home-control

全屋智能家居（DeepSmart KNX + 米家生态 + Home Assistant + 大模型）集成、配置生成与容器部署

- 待办与讨论入口：[未关闭 issues](https://github.com/pkulijing/home-control/issues?q=is%3Aissue+is%3Aopen)

## 目录结构

- `src/home_control/`：DeepSmart 只读导出客户端、`.env.local` 加载器、Home Assistant `2026.12.3` 配置生成器与 CLI（`uv run home-control export|generate|sync`）。
- `configs/deepsmart_snapshot.json`：从局域网 DeepSmart 网关导出的 6 个房间、21 个设备（12 灯 / 4 窗帘 / 4 空调 / 1 新风）与 5 个 `.dat` 驱动映射快照（不含密码、cookie、序列号与 MAC）。
- `configs/entity_bindings.json`：可选的米家蓝牙 Mesh 灯泡/灯组与房间温湿度计绑定表（`generate|sync` 默认读取，用于灯光软开关自愈与空调室温替换）。
- `configs/ha/`：自动生成的 Home Assistant 声明式配置（`configuration.yaml`、`knx.yaml`、`packages/light_fusion.yaml`、`packages/climate_and_covers.yaml`、`prompts/assistant_system_prompt.txt`）。
- `Dockerfile` / `.dockerignore` / `docker-compose.yml`：根目录自包含多阶段构建（预置 `xiaomi_home` `v0.5.0`、`xiaomi_gateway3` `v4.3.0`、`extended_openai_conversation` `2.0.3`、`edge_tts` `v0.7.8`、`hacs` `2.0.5` 及依赖）与本机调试编排。
- `.github/workflows/docker.yml`：GitHub Actions 流水线（`test` + 配置漂移检查 → 原生 `check_config` 门禁 → `linux/amd64,linux/arm64` 双架构推送阿里云北京 ACR）。
- `docker/`：镜像构建阶段使用的插件拉取脚本（`fetch_components.py`）、离线校验门禁脚本（`verify_image.sh`）与分层同步启动脚本（`ha-gateway-entrypoint.sh`）。
- `tests/`：导出器、配置生成器、插件拉取、镜像校验门禁、启动脚本沙盘及 CLI 集成测试。
- `docs/`：正式轮次批准版计划文档（`docs/<N>-<中文主题>/PLAN.md`）。

## 极空间 Z2Pro 自动更新部署（推荐）

生产环境与 `family-library` / `family-doctor` 保持一致，走 **GitHub Actions（`master` 测试 + `check_config` + 双架构构建）→ 阿里云 ACR 公开仓库 → 极空间 Compose + Watchtower** 自动更新流水线，无需上传源码或在开发机手动 `build` / `push`。

### 一次性前置准备

1. **GitHub Actions Secrets**：在 `https://github.com/pkulijing/home-control/settings/secrets/actions` 添加：
   - `ACR_USERNAME`：阿里云 ACR 访问用户名
   - `ACR_PASSWORD`：阿里云 ACR 固定密码（推送权限仅留在 GitHub Actions Secrets）
2. **ACR 仓库设为公开**：镜像仅包含代码与脱敏配置，不含 `.env.local`、API Key 或业务数据；在阿里云容器镜像服务控制台将 `pkulijing-dev/ha-gateway` 设为**公开**后，极空间和 Watchtower 均可匿名拉取 `:latest`。

### 极空间 Docker → Compose 生产配置

直接复用极空间上已运行的 `nickfedor/watchtower:latest`（需已开启 `WATCHTOWER_LABEL_ENABLE=true`，**不要再启动第二个 Watchtower 容器**）：

```yaml
services:
  ha-gateway:
    image: crpi-yv7aerydikiw3lai.cn-beijing.personal.cr.aliyuncs.com/pkulijing-dev/ha-gateway:latest
    container_name: ha-gateway
    restart: unless-stopped
    network_mode: host
    environment:
      - TZ=Asia/Shanghai
    volumes:
      - ./config:/config
    labels:
      - "com.centurylinklabs.watchtower.enable=true"
```

> 若在尚未部署 Watchtower 的新机器上独立部署，可参考 `family-library` 在同一 Compose 中追加 `nickfedor/watchtower:latest`（开启 `WATCHTOWER_LABEL_ENABLE=true`、`WATCHTOWER_POLL_INTERVAL=300`、`WATCHTOWER_CLEANUP=true`、`GOMAXPROCS=1` 与 `healthcheck: { disable: true }`）。

挂载统一使用相对路径 `./config:/config`，Compose 会解析为项目目录下的宿主机绝对路径供 Watchtower 重建容器时原样复用。

### `/config` 分层同步规则

Home Assistant 将声明式配置与运行时数据混放在 `/config`，启动脚本 `docker/ha-gateway-entrypoint.sh` 在每次容器启动时按归属分层处理：

- **随镜像自动更新（归 Git 管）**：`configuration.yaml`、`knx.yaml`、`packages/*`、`prompts/*` 中由仓库提供的文件（仅内容变化时原子替换，并通过 `.ha-gateway-managed-files` 清理已从仓库移除/重命名的历史托管文件），以及带 `.ha-gateway-version` 标记且版本变化的预置 `custom_components/*`。每次修改仓库并推送 `master`，Watchtower 拉取新镜像重启后自动生效。若之前按旧版一次性播种手动改过 `configuration.yaml`，升级前请先将自定义内容迁至独立 `packages/*.yaml`。
- **永不覆盖（归极空间运行时管）**：`.storage/`（账号、米家登录态、大模型 Key）、`home-assistant_v2.db`、你自建的 `packages/*.yaml`、以及经 HACS 升级过（不含 `.ha-gateway-version`）的插件；`automations.yaml`、`scripts.yaml`、`scenes.yaml` 仅在首次缺失时初始化空壳，后续 UI 编辑全部保留。

## 首次启动后的 HA 集成配置

1. **接入 DeepSmart KNX（本地有线）**：在主路由器中将 `192.168.31.111` 绑定静态 IP 并禁止访问互联网；打开 `http://<Z2Pro_IP>:8123`，添加 **KNX** 集成 → 选择 Tunneling → 填写 `192.168.31.111`、端口 `3671`。
2. **接入米家多模网关 2**：固件 `1.0.8+` 推荐使用已预装的小米官方 **`Xiaomi Home`** 自定义集成（在「添加集成」直接搜 `Xiaomi Home`，认准橙色小箱子图标，走小米官网 OAuth2 授权；若回调跳转 `http://homeassistant.local:8123/...` 无法打开，将域名改为 `<Z2Pro_IP>:8123` 保留路径参数回车即可）；早期可软件开启 Telnet 的固件也可选用 **Xiaomi Gateway 3** 本地接入。
3. **接入国产大模型与语音助手（Assist）**：在 HA 中添加已预装的 **Extended OpenAI Conversation** 与 **Edge TTS**（`zh-CN-XiaoxiaoNeural`），开启 Tool Calling，并将 `configs/ha/prompts/assistant_system_prompt.txt`（已内置 `exposed_entities` Jinja2 实时状态模板与中文管家规则）粘贴为系统提示词；关闭自动暴露，仅暴露上层 `light.*` / `cover.*` / `climate.*` / `fan.*` / `humidifier.*`、独立米家灯与关键传感器实体（不要暴露 `knx_*` 底层供电或寄存器实体）：
   - **通义千问（阿里云百炼）**：Base URL `https://dashscope.aliyuncs.com/compatible-mode/v1`，模型推荐 `qwen-plus` / `qwen-turbo`。
   - **DeepSeek**：Base URL `https://api.deepseek.com`，模型推荐 `deepseek-flash`。

## 本机调试

```bash
# 本地源码构建调试（默认 http://127.0.0.1:8123，数据落 ./config）
docker compose up -d --build
```

## 开发流程

本项目遵循 [全局 Constitution](https://github.com/pkulijing/coding-agent-config/blob/master/GLOBAL_AGENTS.md) 的开发流程。正式轮次先在当前模式中调查和审计划，无需切换原生 Plan 模式，批准后在 `docs/<N>-<中文主题>/PLAN.md` 保存完整计划。轻量改动由 `/quick` 自主验证并提交。

## 许可证

pkulijing 的原创代码、配置和文档采用 [MIT + NO CLAUDE (MITNC-1.0)](LICENSE)。第三方内容沿用各自的许可。本许可不涵盖设备快照、厂商数据或第三方 Home Assistant 组件。
