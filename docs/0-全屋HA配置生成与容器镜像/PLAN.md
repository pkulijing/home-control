# Round 0 · 全屋 HA 配置生成与容器镜像

> 读者：本项目维护者与后续开发 Agent · 了解全屋 DeepSmart KNX 导出、Home Assistant 配置生成及极空间 ha-gateway 容器镜像的架构决策与验收方式
> 来源：与用户对话（全屋 DeepSmart KNX + 米家多模网关 2 + 大模型接入 Home Assistant 并通过阿里云个人版 ACR 部署至极空间 Z2Pro）

## 目标

1. 从局域网 DeepSmart 网关（`http://192.168.31.111`）只读导出全部 6 个房间、21 个设备点位及串口 `.dat` 翻译表，保存为脱敏快照 `configs/deepsmart_snapshot.json`，并自动生成适配 Home Assistant `2026.12.3` 的全屋配置 `configs/ha/`。
2. 构建预置 5 个核心自定义集成及其 Python 依赖的 `linux/arm64` 镜像 `crpi-yv7aerydikiw3lai.cn-beijing.personal.cr.aliyuncs.com/pkulijing-dev/ha-gateway:2026.12.3`（与 `:latest`），通过幂等启动脚本自动注入 `/config`，在容器内完成 `check_config` 校验后推送到阿里云北京个人版 ACR，并提供极空间 Z2Pro 编排文件。

## 关键决策

1. **物理留用 DeepSmart 网关并走局域网 `3671` 端口（建议路由器禁外网）**
   - 理由：网关已将 KNX 双绞线灯路及 RS485 串口上的杜亚窗帘（`COM1`）、海尔空调（`COM4`）、Modbus-RTU 新风（`COM2`）统一映射为标准 KNXnet/IP `3671` 端口，零额外硬件成本；在主路由禁止其访问外网即可隔离原厂云端依赖与弱口令风险，同时快照保留完整 `.dat` 字典作未来替换硬件的退路。
2. **底层 KNX 原始寄存器 + 上层 `template` 融合实体**
   - 理由：窗帘（1-byte `0`/`1`/`2`）、海尔空调（`libhaier` 非标模式与风速枚举值）、新风均采用原始 KNX 实体承载总线通信，再在上层封装统一面向用户和大模型的 `light` / `cover` / `climate` / `fan` 实体；灯具在未绑定米家蓝牙 Mesh 灯泡前开箱即用，绑定后保持 KNX 供电回路常通电、日常软开关并支持墙面误断电自动合闸自愈。
3. **预置插件到镜像 `/opt/ha-gateway/` 并按版本标记启动幂等同步**
   - 理由：极空间 Z2Pro 在家宽环境下直连 GitHub / PyPI 容易失败；将 `xiaomi_home` `v0.5.0`、`xiaomi_gateway3` `v4.3.0`、`extended_openai_conversation` `2.0.3`、`edge_tts` `v0.7.8`、`hacs` `2.0.5` 及依赖预烘焙进镜像，启动时仅在目标缺失或 `.ha-gateway-version` 变化时同步至 `/config/custom_components/`，且绝不覆盖运行期 `/config/.storage` 和用户已自定义的 `configuration.yaml`。
4. **适配 Z2Pro（ARM64，4GB 内存）采用单容器架构**
   - 理由：先部署单一 `ha-gateway` 容器（`network_mode: host`，常驻约 300MB 内存），第一阶段直接通过 iPhone / 安卓官方 Home Assistant App 配合千问 / DeepSeek 验证语音与对话控制。
5. **在当前隔离工作树 `nereid` 按 `--no-worktree` 推进 Round 0**
   - 理由：当前已处于 Orca 分配的独立 linked worktree 内，按规范不嵌套创建二级 worktree。

## 实施提纲

1. 配置 `.env.example` 与 `.env.local`（验证忽略规则），引入 `pyyaml` 依赖。
2. 拉取 `ghcr.io/home-assistant/home-assistant:2026.12.3`（`linux/arm64`），核实容器入口、`template` / `knx` schema 与中文 `slugify` 行为。
3. TDD 先行：编写 DeepSmart 只读导出器、HA 配置生成器、`docker/ha-gateway-entrypoint.sh` 本地沙盘及 CLI 集成测试并确认跑红。
4. 实现 `src/home_control/`（`models.py`、`env_loader.py`、`deepsmart_client.py`、`ha_generator.py`、`cli.py`、`__init__.py`）与 `docker/`（`fetch_components.py`、`ha-gateway-entrypoint.sh`、`Dockerfile`、`docker-compose.zspace.yml`、`build_and_push.sh`、`docker/.gitignore`），跑绿全部测试。
5. 实连 `192.168.31.111` 导出 `configs/deepsmart_snapshot.json` 并生成 `configs/ha/`（含千问 / DeepSeek 系统提示词 `prompts/assistant_system_prompt.txt`）。
6. 构建 `linux/arm64` 镜像，在隔离临时目录执行启动同步验证、离线依赖 import 校验与 `homeassistant --script check_config --config /config`，全部零错误后推送 `:2026.12.3` 与 `:latest` 至阿里云 ACR。
7. 更新 `README.md`（补目录结构、open issue saved query 入口、Z2Pro 部署说明）与 `AGENTS.md`，跑重档 `/review-loop`、`pre-commit`、`pytest`、`ruff`，以 `[round 0]` 前缀提交并推送。

## 验收

- `uv run pytest` 与 `uv run ruff check .` 全部通过（含沙盘脚本测试与端到端 CLI 测试）。
- `configs/deepsmart_snapshot.json` 覆盖 6 个房间、21 个设备及 `.dat` 字典且不含密码、cookie、序列号与 MAC；`configs/ha/` 不含占位地址 `0/0/0`。
- 容器内启动同步脚本将 5 个 `custom_components` 与默认配置幂等写入空 `/config`，离线 Python 依赖全部可导入，`homeassistant --script check_config --config /config` 返回 0 且无错误。
- `crpi-yv7aerydikiw3lai.cn-beijing.personal.cr.aliyuncs.com/pkulijing-dev/ha-gateway:2026.12.3` 与 `:latest` 均成功推送至阿里云 ACR。
