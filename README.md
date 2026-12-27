# home-control

全屋智能家居（DeepSmart KNX + 米家生态 + Home Assistant + 大模型）集成、配置生成与容器部署

- 待办与讨论入口：[未关闭 issues](https://github.com/pkulijing/home-control/issues?q=is%3Aissue+is%3Aopen)

## 目录结构

- `src/home_control/`：DeepSmart 只读导出客户端、`.env.local` 加载器、Home Assistant `2026.12.3` 配置生成器与 CLI（`uv run home-control export|generate|sync`）。
- `configs/deepsmart_snapshot.json`：从局域网 DeepSmart 网关导出的 6 个房间、21 个设备（12 灯 / 4 窗帘 / 4 空调 / 1 新风）与 5 个 `.dat` 驱动映射快照（不含密码、cookie、序列号与 MAC）。
- `configs/ha/`：自动生成的 Home Assistant 初始配置（`configuration.yaml`、`knx.yaml`、`packages/light_fusion.yaml`、`packages/climate_and_covers.yaml`、`prompts/assistant_system_prompt.txt`）。
- `docker/`：预烘焙 5 个自定义集成（`xiaomi_home` `v0.5.0`、`xiaomi_gateway3` `v4.3.0`、`extended_openai_conversation` `2.0.3`、`edge_tts` `v0.7.8`、`hacs` `2.0.5`）的 `linux/arm64` 镜像构建脚本、幂等启动同步脚本与极空间 Z2Pro Compose 文件。
- `tests/`：导出器、配置生成器、启动脚本本地沙盘及 CLI 集成测试。
- `docs/`：正式轮次批准版计划文档（`docs/<N>-<中文主题>/PLAN.md`）。

## 极空间 Z2Pro 部署与接入

1. **部署容器**：将 `docker/docker-compose.zspace.yml` 中的卷路径改为极空间 Z2Pro 实际的 Docker 共享目录绝对路径，以「Docker 项目（Compose）」启动。容器使用 `network_mode: host`，首次启动会自动将预置的 5 个自定义集成和 `configs/ha/` 默认配置幂等写入 `/config`（后续重启或升级不会覆盖 `/config/.storage` 与已修改的 `configuration.yaml`）。
2. **接入 DeepSmart KNX（本地有线）**：在主路由器中将 `192.168.31.111` 绑定静态 IP 并禁止访问互联网；打开 `http://<Z2Pro_IP>:8123`，添加 **KNX** 集成 → 选择 Tunneling → 填写 `192.168.31.111`、端口 `3671`。
3. **接入米家多模网关 2（本地无线）**：在米家 App 中关闭多模网关 2 的固件自动升级；在 HA 中添加已预装的 **Xiaomi Gateway 3** 集成即可本地接入蓝牙 Mesh 灯泡与温湿度计。
4. **接入国产大模型（OpenAI 兼容）**：在 HA 中添加已预装的 **Extended OpenAI Conversation** 集成，开启 Tool Calling，并粘贴 `configs/ha/prompts/assistant_system_prompt.txt` 作为系统提示词；仅暴露上层 `light.*` / `cover.*` / `climate.*` / `fan.*` 与传感器实体（不要暴露 `knx_*` 底层供电或寄存器实体）：
   - **通义千问（阿里云百炼）**：Base URL `https://dashscope.aliyuncs.com/compatible-mode/v1`，模型推荐 `qwen-plus` / `qwen-turbo`。
   - **DeepSeek**：Base URL `https://api.deepseek.com/v1`，模型推荐 `deepseek-chat`（不要选 `deepseek-reasoner`）。

## 开发流程

本项目遵循 [全局 Constitution](https://github.com/pkulijing/coding-agent-config/blob/master/GLOBAL_AGENTS.md) 的开发流程。正式轮次先在当前模式中调查和审计划，无需切换原生 Plan 模式，批准后在 `docs/<N>-<中文主题>/PLAN.md` 保存完整计划。轻量改动由 `/quick` 自主验证并提交。
