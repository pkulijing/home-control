"""将 DeepSmartSnapshot 生成为 Home Assistant 2026.12.3 配置与大模型提示词。"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from home_control.models import DeepSmartSnapshot, DeviceSpec, KnxCommand

ROOM_SLUGS: dict[str, str] = {
    "玄关": "entrance",
    "客厅": "living_room",
    "餐厅": "dining_room",
    "次卧": "guest_bedroom",
    "主卧": "master_bedroom",
    "多功能室": "multipurpose_room",
}

DEVICE_SLUGS: dict[str, str] = {
    "玄关筒灯": "entrance_downlight",
    "玄关灯带灯": "entrance_strip_light",
    "客厅主灯": "living_room_main_light",
    "客厅灯带灯": "living_room_strip_light",
    "客厅筒灯": "living_room_downlight",
    "餐厅主灯": "dining_room_main_light",
    "餐厅筒灯": "dining_room_downlight",
    "主卧主灯": "master_bedroom_main_light",
    "主卧筒灯": "master_bedroom_downlight",
    "主卧灯带灯": "master_bedroom_strip_light",
    "主卫筒灯": "master_bathroom_downlight",
    "主卫灯带灯": "master_bathroom_strip_light",
    "客厅布帘": "living_room_cloth_curtain",
    "客厅纱帘": "living_room_sheer_curtain",
    "主卧布帘": "master_bedroom_cloth_curtain",
    "主卧纱帘": "master_bedroom_sheer_curtain",
}

HVAC_MODE_MAP: tuple[tuple[str, str], ...] = (
    ("modedry", "dry"),
    ("modeheat", "heat"),
    ("modeauto", "auto"),
    ("modecold", "cool"),
    ("modefan", "fan_only"),
)

FAN_MODE_MAP: tuple[tuple[str, str], ...] = (
    ("fanauto", "auto"),
    ("fanlow", "low"),
    ("fanmid", "medium"),
    ("fanhigh", "high"),
)

FRESH_AIR_SENSORS: tuple[tuple[str, str, str, str | None, str | None], ...] = (
    ("空气质量", "quality", "2byte_float", None, None),
    ("PM2.5", "pm25", "concentration_ugm3", "pm25", "measurement"),
    ("CO2", "co2", "ppm", "carbon_dioxide", "measurement"),
    ("HCHO", "hcho", "2byte_float", None, None),
    ("TVOC", "tvoc", "2byte_float", None, None),
    ("室温", "temp", "temperature", "temperature", "measurement"),
    ("湿度", "humidity", "humidity", "humidity", "measurement"),
)


def _validate_non_empty_entity_id(value: Any, context: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{context} must be a non-empty string, got {value!r}")
    return value.strip()


def _normalize_bulb_target(value: Any, context: str) -> tuple[str, ...]:
    if isinstance(value, str):
        return (_validate_non_empty_entity_id(value, context),)
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        bulbs = tuple(
            _validate_non_empty_entity_id(item, f"{context}[{idx}]")
            for idx, item in enumerate(value)
        )
        if not bulbs:
            raise ValueError(f"{context} must not be empty")
        return bulbs
    raise ValueError(f"{context} must be a string or list of strings, got {type(value).__name__}")


@dataclass(frozen=True)
class EntityBindings:
    """可选的米家实体绑定（用于灯光软开关自愈和房间真实室温替换）。"""

    mijia_lights: Mapping[str, str | Sequence[str]] = field(default_factory=dict)
    room_temp_sensors: Mapping[str, str] = field(default_factory=dict)

    def normalized_bulbs(self, device_id: int | str) -> tuple[str, ...]:
        raw = self.mijia_lights.get(str(device_id))
        if raw is None:
            return ()
        return _normalize_bulb_target(raw, f"mijia_lights[{device_id!r}]")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> EntityBindings:
        if not isinstance(data, Mapping):
            raise ValueError("Entity bindings JSON root must be an object")

        allowed_keys = {"mijia_lights", "room_temp_sensors"}
        unknown_keys = sorted(str(k) for k in data if k not in allowed_keys)
        if unknown_keys:
            raise ValueError(f"Unknown top-level key(s) in entity bindings: {unknown_keys}")

        raw_lights = data.get("mijia_lights", {})
        if not isinstance(raw_lights, Mapping):
            raise ValueError("mijia_lights must be an object mapping device_id to entity_id(s)")
        lights: dict[str, str | tuple[str, ...]] = {}
        for dev_id, target in raw_lights.items():
            key = _validate_non_empty_entity_id(str(dev_id), "mijia_lights key")
            normalized = _normalize_bulb_target(target, f"mijia_lights[{key!r}]")
            lights[key] = normalized[0] if len(normalized) == 1 else normalized

        raw_temps = data.get("room_temp_sensors", {})
        if not isinstance(raw_temps, Mapping):
            raise ValueError(
                "room_temp_sensors must be an object mapping room_id to sensor entity_id"
            )
        temps: dict[str, str] = {}
        for room_id, sensor_id in raw_temps.items():
            key = _validate_non_empty_entity_id(str(room_id), "room_temp_sensors key")
            temps[key] = _validate_non_empty_entity_id(sensor_id, f"room_temp_sensors[{key!r}]")

        return cls(mijia_lights=lights, room_temp_sensors=temps)


def load_entity_bindings(path: Path) -> EntityBindings:
    """从 JSON 文件加载米家实体绑定；文件不存在时直接抛 FileNotFoundError。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    return EntityBindings.from_dict(data)


class _HaYamlDumper(yaml.SafeDumper):
    """输出保留 !include 标签和可读缩进的 HA YAML。"""

    def ignore_aliases(self, data: Any) -> bool:
        return True


class _RawYamlTag:
    def __init__(self, tag: str, value: str) -> None:
        self.tag = tag
        self.value = value


def _represent_raw_tag(dumper: _HaYamlDumper, data: _RawYamlTag) -> yaml.ScalarNode:
    return dumper.represent_scalar(data.tag, data.value)


_HaYamlDumper.add_representer(_RawYamlTag, _represent_raw_tag)


def _dump_yaml(data: Any, header: str | None = None) -> str:
    body = yaml.dump(
        data,
        Dumper=_HaYamlDumper,
        allow_unicode=True,
        sort_keys=False,
        width=120,
    )
    if header:
        return f"{header.rstrip()}\n\n{body}"
    return body


def _room_slug(room_name: str, room_id: int) -> str:
    return ROOM_SLUGS.get(room_name, f"room_{room_id}")


def _device_slug(dev: DeviceSpec) -> str:
    if dev.name in DEVICE_SLUGS:
        return DEVICE_SLUGS[dev.name]
    room = _room_slug(dev.room_name, dev.room_id)
    if dev.element_type_code == "3":
        return f"{room}_ac"
    if dev.element_type_code == "5":
        return f"{room}_fresh_air"
    return f"dev_{dev.id}"


def _find_cmd(cmds: list[KnxCommand], addr_type: int) -> KnxCommand | None:
    for cmd in cmds:
        if cmd.addr_type == addr_type:
            return cmd
    return None


def _friendly_name(dev: DeviceSpec) -> str:
    if dev.element_type_code in {"3", "5"} and not dev.name.startswith(dev.room_name):
        return f"{dev.room_name}{dev.name}"
    return dev.name


def _int_map(knx_info: dict[str, str], spec: tuple[tuple[str, str], ...]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for key, ha_name in spec:
        raw = knx_info.get(key)
        if raw is None:
            continue
        val = int(raw)
        if val >= 0:
            mapping[ha_name] = val
    return mapping


def _dict_jinja_literal(mapping: dict[Any, Any]) -> str:
    items = [f"{k!r}: {v!r}" for k, v in mapping.items()]
    return "{" + ", ".join(items) + "}"


class HaConfigGenerator:
    """从 DeepSmartSnapshot 生成 Home Assistant 声明式配置目录。

    注意：automations.yaml / scripts.yaml / scenes.yaml 属于运行时 UI 文件，
    不在此目录生成，而由容器入口 docker/ha-gateway-entrypoint.sh 首次启动时按需初始化。
    """

    def __init__(self, bindings: EntityBindings | None = None) -> None:
        self._bindings = bindings or EntityBindings()

    def generate(self, snapshot: DeepSmartSnapshot, output_dir: Path) -> None:
        packages_dir = output_dir / "packages"
        prompts_dir = output_dir / "prompts"
        packages_dir.mkdir(parents=True, exist_ok=True)
        prompts_dir.mkdir(parents=True, exist_ok=True)

        knx_switches: list[dict[str, Any]] = []
        knx_numbers: list[dict[str, Any]] = []
        knx_sensors: list[dict[str, Any]] = []
        template_lights: list[dict[str, Any]] = []
        template_covers: list[dict[str, Any]] = []
        template_climates: list[dict[str, Any]] = []
        template_fans: list[dict[str, Any]] = []

        for dev in snapshot.devices:
            if dev.element_type_code == "14":
                sw, light = self._build_light(dev)
                knx_switches.append(sw)
                template_lights.append(light)
            elif dev.element_type_code == "15":
                template_covers.append(self._build_cover(dev))
            elif dev.element_type_code == "3":
                sws, nums, sens, climate = self._build_climate(dev)
                knx_switches.extend(sws)
                knx_numbers.extend(nums)
                knx_sensors.extend(sens)
                template_climates.append(climate)
            elif dev.element_type_code == "5":
                sws, nums, sens, fan = self._build_fresh_air(dev)
                knx_switches.extend(sws)
                knx_numbers.extend(nums)
                knx_sensors.extend(sens)
                template_fans.append(fan)

        configuration = {
            "homeassistant": {
                "name": "家",
                "unit_system": "metric",
                "time_zone": "Asia/Shanghai",
                "packages": _RawYamlTag("!include_dir_named", "packages"),
            },
            "default_config": None,
            "knx": _RawYamlTag("!include", "knx.yaml"),
            "automation": _RawYamlTag("!include", "automations.yaml"),
            "script": _RawYamlTag("!include", "scripts.yaml"),
            "scene": _RawYamlTag("!include", "scenes.yaml"),
        }
        (output_dir / "configuration.yaml").write_text(
            _dump_yaml(
                configuration,
                header=(
                    "# 由 `uv run home-control generate|sync` 自动生成并由镜像分层同步托管；\n"
                    "# 每次容器启动都会按仓库版本刷新，自定义扩展请改生成器或新建独立 packages/*.yaml"
                ),
            ),
            encoding="utf-8",
        )

        knx_data: dict[str, Any] = {}
        if knx_switches:
            knx_data["switch"] = knx_switches
        if knx_numbers:
            knx_data["number"] = knx_numbers
        if knx_sensors:
            knx_data["sensor"] = knx_sensors
        (output_dir / "knx.yaml").write_text(
            _dump_yaml(
                knx_data,
                header=(
                    "# 底层 KNX 原始实体（请勿直接暴露给大模型，统一由 packages/ 下的上层实体对外控制）\n"
                    f"# 网关地址: {snapshot.gateway_host}:3671"
                ),
            ),
            encoding="utf-8",
        )

        light_pkg = {"template": [{"light": template_lights}]} if template_lights else {}
        (packages_dir / "light_fusion.yaml").write_text(
            _dump_yaml(
                light_pkg,
                header=(
                    "# 灯光融合实体：未绑定米家蓝牙 Mesh 灯泡前直接控制 KNX 继电器；\n"
                    "# 绑定后保持 KNX 220V 供电常通电、日常软开关，并在墙面误断电后于下次开灯/调光/调色温时自动合闸恢复供电。"
                ),
            ),
            encoding="utf-8",
        )

        climate_sections: list[dict[str, Any]] = []
        if template_covers:
            climate_sections.append({"cover": template_covers})
        if template_climates:
            climate_sections.append({"climate": template_climates})
        if template_fans:
            climate_sections.append({"fan": template_fans})
        (packages_dir / "climate_and_covers.yaml").write_text(
            _dump_yaml(
                {"template": climate_sections} if climate_sections else {},
                header=(
                    "# 窗帘、海尔中央空调与新风上层实体\n"
                    "# 若某路窗帘实测方向相反，互换对应 open_cover / close_cover 的 payload (1 <-> 2)"
                ),
            ),
            encoding="utf-8",
        )

        (prompts_dir / "assistant_system_prompt.txt").write_text(
            self._build_assistant_prompt(snapshot),
            encoding="utf-8",
        )

    def _build_light(self, dev: DeviceSpec) -> tuple[dict[str, Any], dict[str, Any]]:
        slug = _device_slug(dev)
        send_cmd = _find_cmd(dev.send_cmds, 0)
        recv_cmd = _find_cmd(dev.receive_cmds, 0)
        if send_cmd is None:
            raise ValueError(f"Light device {dev.id} ({dev.name}) missing switch send command")
        power_entity = f"switch.knx_{slug}"
        sw: dict[str, Any] = {
            "name": f"{dev.name} 供电回路",
            "default_entity_id": power_entity,
            "unique_id": f"knx_{dev.id}_power",
            "address": send_cmd.address,
        }
        if recv_cmd is not None:
            sw["state_address"] = recv_cmd.address

        bulbs = self._bindings.normalized_bulbs(dev.id)
        if not bulbs:
            light: dict[str, Any] = {
                "name": _friendly_name(dev),
                "default_entity_id": f"light.{slug}",
                "unique_id": f"fusion_light_{dev.id}",
                "state": f"{{{{ is_state('{power_entity}', 'on') }}}}",
                "turn_on": [
                    {
                        "action": "switch.turn_on",
                        "target": {"entity_id": power_entity},
                    }
                ],
                "turn_off": [
                    {
                        "action": "switch.turn_off",
                        "target": {"entity_id": power_entity},
                    }
                ],
            }
            return sw, light

        target_entity: str | list[str] = bulbs[0] if len(bulbs) == 1 else list(bulbs)
        first_bulb = bulbs[0]
        wait_all_ready = " and ".join(f"not is_state('{b}', 'unavailable')" for b in bulbs)
        ensure_power_on = [
            {
                "if": [
                    {
                        "condition": "state",
                        "entity_id": power_entity,
                        "state": "off",
                    }
                ],
                "then": [
                    {
                        "action": "switch.turn_on",
                        "target": {"entity_id": power_entity},
                    },
                    {"delay": {"milliseconds": 1500}},
                    {
                        "wait_template": f"{{{{ {wait_all_ready} }}}}",
                        "timeout": "00:00:04",
                        "continue_on_error": True,
                    },
                ],
            }
        ]
        if len(bulbs) == 1:
            state_tpl = (
                f"{{{{ is_state('{power_entity}', 'on') and is_state('{first_bulb}', 'on') }}}}"
            )
            level_tpl = f"{{{{ state_attr('{first_bulb}', 'brightness') | int(0) }}}}"
            temp_tpl = (
                f"{{% set k = state_attr('{first_bulb}', 'color_temp_kelvin') %}}"
                "{{ ([3000, [k | int, 6400] | min] | max) if k is number else none }}"
            )
        else:
            or_on = " or ".join(f"is_state('{b}', 'on')" for b in bulbs)
            b_list = ", ".join(f"state_attr('{b}', 'brightness')" for b in bulbs)
            k_list = ", ".join(f"state_attr('{b}', 'color_temp_kelvin')" for b in bulbs)
            state_tpl = f"{{{{ is_state('{power_entity}', 'on') and ({or_on}) }}}}"
            level_tpl = (
                f"{{% set bs = [{b_list}] | select('number') | list %}}"
                "{{ (bs | max | int) if bs else 0 }}"
            )
            temp_tpl = (
                f"{{% set ks = [{k_list}] | select('number') | list %}}"
                "{{ ([3000, [(ks[0] | int), 6400] | min] | max) if ks else none }}"
            )

        light = {
            "name": _friendly_name(dev),
            "default_entity_id": f"light.{slug}",
            "unique_id": f"fusion_light_{dev.id}",
            "state": state_tpl,
            "level": level_tpl,
            "temperature_kelvin": temp_tpl,
            "min_kelvin": 3000,
            "max_kelvin": 6400,
            "turn_on": [
                *ensure_power_on,
                {
                    "action": "light.turn_on",
                    "target": {"entity_id": target_entity},
                },
            ],
            "turn_off": [
                {
                    "action": "light.turn_off",
                    "target": {"entity_id": target_entity},
                }
            ],
            "set_level": [
                *ensure_power_on,
                {
                    "action": "light.turn_on",
                    "target": {"entity_id": target_entity},
                    "data": {"brightness": "{{ brightness }}"},
                },
            ],
            "set_temperature": [
                *ensure_power_on,
                {
                    "choose": [
                        {
                            "conditions": [
                                {
                                    "condition": "template",
                                    "value_template": (
                                        "{{ brightness is defined and brightness is not none }}"
                                    ),
                                }
                            ],
                            "sequence": [
                                {
                                    "action": "light.turn_on",
                                    "target": {"entity_id": target_entity},
                                    "data": {
                                        "color_temp_kelvin": "{{ color_temp_kelvin }}",
                                        "brightness": "{{ brightness }}",
                                    },
                                }
                            ],
                        }
                    ],
                    "default": [
                        {
                            "action": "light.turn_on",
                            "target": {"entity_id": target_entity},
                            "data": {"color_temp_kelvin": "{{ color_temp_kelvin }}"},
                        }
                    ],
                },
            ],
        }
        return sw, light

    def _build_cover(self, dev: DeviceSpec) -> dict[str, Any]:
        slug = _device_slug(dev)
        stop_cmd = _find_cmd(dev.send_cmds, 0)
        close_cmd = _find_cmd(dev.send_cmds, 1)
        open_cmd = _find_cmd(dev.send_cmds, 2)
        if open_cmd is None or close_cmd is None or stop_cmd is None:
            raise ValueError(f"Curtain device {dev.id} ({dev.name}) missing send command(s)")

        return {
            "name": _friendly_name(dev),
            "default_entity_id": f"cover.{slug}",
            "unique_id": f"knx_cover_{dev.id}",
            "device_class": "curtain",
            "optimistic": True,
            "open_cover": [
                {
                    "action": "knx.send",
                    "data": {
                        "address": open_cmd.address,
                        "payload": int(open_cmd.value or "2"),
                        "type": "1byte_unsigned",
                    },
                }
            ],
            "close_cover": [
                {
                    "action": "knx.send",
                    "data": {
                        "address": close_cmd.address,
                        "payload": int(close_cmd.value or "1"),
                        "type": "1byte_unsigned",
                    },
                }
            ],
            "stop_cover": [
                {
                    "action": "knx.send",
                    "data": {
                        "address": stop_cmd.address,
                        "payload": int(stop_cmd.value or "0"),
                        "type": "1byte_unsigned",
                    },
                }
            ],
        }

    def _build_climate(
        self, dev: DeviceSpec
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
        slug = _device_slug(dev)
        label = _friendly_name(dev)
        power_send = _find_cmd(dev.send_cmds, 0)
        mode_send = _find_cmd(dev.send_cmds, 1)
        fan_send = _find_cmd(dev.send_cmds, 2)
        temp_send = _find_cmd(dev.send_cmds, 3)
        if not (power_send and mode_send and fan_send and temp_send):
            raise ValueError(f"AC device {dev.id} ({label}) missing required send command(s)")

        power_recv = _find_cmd(dev.receive_cmds, 0)
        mode_recv = _find_cmd(dev.receive_cmds, 1)
        fan_recv = _find_cmd(dev.receive_cmds, 2)
        temp_recv = _find_cmd(dev.receive_cmds, 3)
        room_temp_recv = _find_cmd(dev.receive_cmds, 4)
        error_recv = _find_cmd(dev.receive_cmds, 5)

        power_entity = f"switch.knx_{slug}_power"
        mode_entity = f"number.knx_{slug}_mode"
        fan_entity = f"number.knx_{slug}_fan_speed"
        target_entity = f"number.knx_{slug}_target_temp"
        current_entity = f"sensor.knx_{slug}_current_temp"

        sw: dict[str, Any] = {
            "name": f"{label} 开关",
            "default_entity_id": power_entity,
            "unique_id": f"knx_{dev.id}_power",
            "address": power_send.address,
        }
        if power_recv:
            sw["state_address"] = power_recv.address

        mode_num: dict[str, Any] = {
            "name": f"{label} 模式寄存器",
            "default_entity_id": mode_entity,
            "unique_id": f"knx_{dev.id}_mode",
            "address": mode_send.address,
            "type": "1byte_unsigned",
            "mode": "box",
            "min": 0,
            "max": 9,
            "step": 1,
        }
        if mode_recv:
            mode_num["state_address"] = mode_recv.address

        fan_num: dict[str, Any] = {
            "name": f"{label} 风速寄存器",
            "default_entity_id": fan_entity,
            "unique_id": f"knx_{dev.id}_fan_speed",
            "address": fan_send.address,
            "type": "1byte_unsigned",
            "mode": "box",
            "min": 0,
            "max": 5,
            "step": 1,
        }
        if fan_recv:
            fan_num["state_address"] = fan_recv.address

        target_num: dict[str, Any] = {
            "name": f"{label} 设定温度",
            "default_entity_id": target_entity,
            "unique_id": f"knx_{dev.id}_target_temp",
            "address": temp_send.address,
            "type": "temperature",
            "mode": "box",
            "device_class": "temperature",
            "min": 16,
            "max": 30,
            "step": 1,
        }
        if temp_recv:
            target_num["state_address"] = temp_recv.address

        sensors: list[dict[str, Any]] = []
        if room_temp_recv:
            sensors.append(
                {
                    "name": f"{label} 回风口室温",
                    "default_entity_id": current_entity,
                    "unique_id": f"knx_{dev.id}_current_temp",
                    "state_address": room_temp_recv.address,
                    "type": "temperature",
                    "device_class": "temperature",
                    "state_class": "measurement",
                }
            )
        if error_recv:
            sensors.append(
                {
                    "name": f"{label} 故障码",
                    "default_entity_id": f"sensor.knx_{slug}_error_code",
                    "unique_id": f"knx_{dev.id}_error_code",
                    "state_address": error_recv.address,
                    "type": "2byte_unsigned",
                }
            )

        hvac_to_byte = _int_map(dev.knx_info, HVAC_MODE_MAP)
        byte_to_hvac = {v: k for k, v in hvac_to_byte.items()}
        fan_to_byte = _int_map(dev.knx_info, FAN_MODE_MAP)
        byte_to_fan = {v: k for k, v in fan_to_byte.items()}

        mijia_temp = self._bindings.room_temp_sensors.get(str(dev.room_id))
        if mijia_temp and room_temp_recv:
            current_temp_tpl = (
                f"{{% set m = states('{mijia_temp}') %}}"
                f"{{{{ m | float if is_number(m) else (states('{current_entity}') | float(none)) }}}}"
            )
        elif mijia_temp:
            current_temp_tpl = f"{{{{ states('{mijia_temp}') | float(none) }}}}"
        else:
            current_temp_tpl = f"{{{{ states('{current_entity}') | float(none) }}}}"

        hvac_modes = ["off", *hvac_to_byte.keys()]
        fan_modes = list(fan_to_byte.keys())

        climate: dict[str, Any] = {
            "name": label,
            "default_entity_id": f"climate.{slug}",
            "unique_id": f"ha_climate_{dev.id}",
            "temperature_unit": "°C",
            "min_temperature": 16,
            "max_temperature": 30,
            "target_temperature_step": 1,
            "hvac_modes": f"{{{{ {hvac_modes!r} }}}}",
            "fan_modes": f"{{{{ {fan_modes!r} }}}}",
            "hvac_mode": (
                f"{{{{ 'off' if is_state('{power_entity}', 'off') else "
                f"({_dict_jinja_literal(byte_to_hvac)}.get(states('{mode_entity}') | int(-1), 'auto') "
                f"if is_state('{power_entity}', 'on') else none) }}}}"
            ),
            "fan_mode": (
                f"{{{{ {_dict_jinja_literal(byte_to_fan)}.get("
                f"states('{fan_entity}') | int(-1), 'auto') }}}}"
            ),
            "current_temperature": current_temp_tpl,
            "target_temperature": f"{{{{ states('{target_entity}') | float(24) }}}}",
            "set_hvac_mode": [
                {
                    "choose": [
                        {
                            "conditions": [
                                {
                                    "condition": "template",
                                    "value_template": "{{ hvac_mode == 'off' }}",
                                }
                            ],
                            "sequence": [
                                {
                                    "action": "switch.turn_off",
                                    "target": {"entity_id": power_entity},
                                }
                            ],
                        }
                    ],
                    "default": [
                        {
                            "action": "number.set_value",
                            "target": {"entity_id": mode_entity},
                            "data": {
                                "value": (
                                    f"{{{{ {_dict_jinja_literal(hvac_to_byte)}.get(hvac_mode, "
                                    f"{hvac_to_byte.get('auto', 2)}) }}}}"
                                )
                            },
                        },
                        {
                            "action": "switch.turn_on",
                            "target": {"entity_id": power_entity},
                        },
                    ],
                }
            ],
            "set_temperature": [
                {
                    "action": "number.set_value",
                    "target": {"entity_id": target_entity},
                    "data": {"value": "{{ temperature | round(0) | int }}"},
                }
            ],
            "set_fan_mode": [
                {
                    "action": "number.set_value",
                    "target": {"entity_id": fan_entity},
                    "data": {
                        "value": (
                            f"{{{{ {_dict_jinja_literal(fan_to_byte)}.get(fan_mode, "
                            f"{fan_to_byte.get('auto', 0)}) }}}}"
                        )
                    },
                }
            ],
        }
        return [sw], [mode_num, fan_num, target_num], sensors, climate

    def _build_fresh_air(
        self, dev: DeviceSpec
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
        slug = _device_slug(dev)
        label = _friendly_name(dev)
        power_send = _find_cmd(dev.send_cmds, 0)
        mode_send = _find_cmd(dev.send_cmds, 1)
        fan_send = _find_cmd(dev.send_cmds, 2)
        cycle_send = _find_cmd(dev.send_cmds, 3)
        if not (power_send and fan_send):
            raise ValueError(f"Fresh air device {dev.id} ({label}) missing required send commands")

        power_recv = _find_cmd(dev.receive_cmds, 0)
        mode_recv = _find_cmd(dev.receive_cmds, 1)
        fan_recv = _find_cmd(dev.receive_cmds, 2)
        cycle_recv = _find_cmd(dev.receive_cmds, 3)

        power_entity = f"switch.knx_{slug}_power"
        fan_entity = f"number.knx_{slug}_fan_speed"

        sw: dict[str, Any] = {
            "name": f"{label} 开关",
            "default_entity_id": power_entity,
            "unique_id": f"knx_{dev.id}_power",
            "address": power_send.address,
        }
        if power_recv:
            sw["state_address"] = power_recv.address

        numbers: list[dict[str, Any]] = []
        if mode_send:
            mode_num: dict[str, Any] = {
                "name": f"{label} 模式寄存器",
                "default_entity_id": f"number.knx_{slug}_mode",
                "unique_id": f"knx_{dev.id}_mode",
                "address": mode_send.address,
                "type": "1byte_unsigned",
                "mode": "box",
                "min": 0,
                "max": 10,
                "step": 1,
            }
            if mode_recv:
                mode_num["state_address"] = mode_recv.address
            numbers.append(mode_num)

        speed_num: dict[str, Any] = {
            "name": f"{label} 风速寄存器",
            "default_entity_id": fan_entity,
            "unique_id": f"knx_{dev.id}_fan_speed",
            "address": fan_send.address,
            "type": "1byte_unsigned",
            "mode": "box",
            "min": 0,
            "max": 5,
            "step": 1,
        }
        if fan_recv:
            speed_num["state_address"] = fan_recv.address
        numbers.append(speed_num)

        if cycle_send:
            cycle_num: dict[str, Any] = {
                "name": f"{label} 循环寄存器",
                "default_entity_id": f"number.knx_{slug}_cycle",
                "unique_id": f"knx_{dev.id}_cycle",
                "address": cycle_send.address,
                "type": "1byte_unsigned",
                "mode": "box",
                "min": 0,
                "max": 5,
                "step": 1,
            }
            if cycle_recv:
                cycle_num["state_address"] = cycle_recv.address
            numbers.append(cycle_num)

        recv_by_label = {cmd.label: cmd for cmd in dev.receive_cmds}
        sensors: list[dict[str, Any]] = []
        for s_label, s_slug, dpt_type, dev_cls, state_cls in FRESH_AIR_SENSORS:
            cmd = recv_by_label.get(s_label)
            if cmd is None:
                continue
            item: dict[str, Any] = {
                "name": f"{label} {s_label}",
                "default_entity_id": f"sensor.knx_{slug}_{s_slug}",
                "unique_id": f"knx_{dev.id}_{s_slug}",
                "state_address": cmd.address,
                "type": dpt_type,
            }
            if dev_cls:
                item["device_class"] = dev_cls
            if state_cls:
                item["state_class"] = state_cls
            sensors.append(item)

        preset_to_byte = _int_map(dev.knx_info, FAN_MODE_MAP)
        byte_to_preset = {v: k for k, v in preset_to_byte.items()}
        preset_modes = list(preset_to_byte.keys())

        low_b = preset_to_byte.get("low", 1)
        mid_b = preset_to_byte.get("medium", 3)
        high_b = preset_to_byte.get("high", 5)

        fan: dict[str, Any] = {
            "name": label,
            "default_entity_id": f"fan.{slug}",
            "unique_id": f"ha_fan_{dev.id}",
            "speed_count": 3,
            "preset_modes": preset_modes,
            "state": f"{{{{ is_state('{power_entity}', 'on') }}}}",
            "percentage": (
                f"{{{{ 0 if is_state('{power_entity}', 'off') else "
                f"({{{low_b}: 33, {mid_b}: 67, {high_b}: 100}}.get(states('{fan_entity}') | int(0), 33) "
                f"if is_state('{power_entity}', 'on') else none) }}}}"
            ),
            "preset_mode": (
                f"{{{{ {_dict_jinja_literal(byte_to_preset)}.get(states('{fan_entity}') | int(-1), 'low') "
                f"if is_state('{power_entity}', 'on') else none }}}}"
            ),
            "turn_on": [
                {
                    "action": "switch.turn_on",
                    "target": {"entity_id": power_entity},
                }
            ],
            "turn_off": [
                {
                    "action": "switch.turn_off",
                    "target": {"entity_id": power_entity},
                }
            ],
            "set_percentage": [
                {
                    "choose": [
                        {
                            "conditions": [
                                {
                                    "condition": "template",
                                    "value_template": "{{ percentage | int(0) == 0 }}",
                                }
                            ],
                            "sequence": [
                                {
                                    "action": "switch.turn_off",
                                    "target": {"entity_id": power_entity},
                                }
                            ],
                        }
                    ],
                    "default": [
                        {
                            "action": "number.set_value",
                            "target": {"entity_id": fan_entity},
                            "data": {
                                "value": (
                                    f"{{% set p = percentage | int(0) %}}"
                                    f"{{{{ {low_b} if p <= 34 else ({mid_b} if p <= 67 else {high_b}) }}}}"
                                )
                            },
                        },
                        {
                            "action": "switch.turn_on",
                            "target": {"entity_id": power_entity},
                        },
                    ],
                }
            ],
            "set_preset_mode": [
                {
                    "action": "number.set_value",
                    "target": {"entity_id": fan_entity},
                    "data": {
                        "value": (
                            f"{{{{ {_dict_jinja_literal(preset_to_byte)}.get(preset_mode, {low_b}) }}}}"
                        )
                    },
                },
                {
                    "action": "switch.turn_on",
                    "target": {"entity_id": power_entity},
                },
            ],
        }
        return [sw], numbers, sensors, fan

    def _build_assistant_prompt(self, snapshot: DeepSmartSnapshot) -> str:
        room_lines: list[str] = []
        for room in snapshot.rooms:
            room_label = "多功能室（书房）" if room.name == "多功能室" else room.name
            names = [_friendly_name(d) for d in snapshot.devices if d.room_id == room.id]
            room_lines.append(f"- {room_label}：{'、'.join(names)}")
        joined_rooms = "\n".join(room_lines)
        return (
            "你是运行在 Home Assistant 中的全屋智能家居管家，请用简练、自然的简体中文回复与执行指令。\n"
            "当前时间：{{ now().strftime('%Y-%m-%d %H:%M (%A)') }}\n\n"
            "## 房屋区域与主要设备\n"
            f"{joined_rooms}\n\n"
            "## 当前可用实体与实时状态\n"
            "```csv\n"
            "entity_id,area,name,state,detail,aliases\n"
            "{% for entity in exposed_entities %}\n"
            "{% set eid = entity.entity_id -%}\n"
            "{% set dom = eid.split('.')[0] -%}\n"
            "{% set area = area_name(eid) or '' -%}\n"
            "{% set detail = '' -%}\n"
            "{% if dom == 'climate' -%}\n"
            "{% set cur = state_attr(eid, 'current_temperature') -%}\n"
            "{% set tgt = state_attr(eid, 'temperature') -%}\n"
            "{% set fan = state_attr(eid, 'fan_mode') -%}\n"
            "{% set detail = 'cur=' ~ (cur if cur is not none else '?') ~ '°C;target=' ~ (tgt if tgt is not none else '?') ~ '°C;fan=' ~ (fan if fan is not none else '?') -%}\n"
            "{% elif dom == 'light' and entity.state == 'on' -%}\n"
            "{% set bri = state_attr(eid, 'brightness') -%}\n"
            "{% set kel = state_attr(eid, 'color_temp_kelvin') -%}\n"
            "{% set detail = 'bri=' ~ (bri if bri is not none else '?') ~ ';kelvin=' ~ (kel if kel is not none else '?') -%}\n"
            "{% elif dom == 'sensor' -%}\n"
            "{% set unit = state_attr(eid, 'unit_of_measurement') -%}\n"
            "{% set detail = unit if unit is not none else '' -%}\n"
            "{% endif -%}\n"
            "{{ eid }},{{ area }},{{ entity.name }},{{ entity.state }},{{ detail }},{{ entity.aliases | join('/') }}\n"
            "{% endfor %}\n"
            "```\n\n"
            "## 操作原则\n"
            "1. 对明确的设备控制指令，直接调用 `execute_services` 工具立即执行，不要先反问确认；仅查询状态时不调用 `execute_services`，直接根据上方表格回答。\n"
            "2. 仅操作上层语义实体（`light.*` / `cover.*` / `climate.*` / `fan.*` / `humidifier.*`），绝不操作任何名称或 entity_id 含 `knx_` 的底层供电或寄存器实体，避免误断智能灯泡供电。\n"
            "3. 用户说“书房空调”时对应 `climate.multipurpose_room_ac`（多功能室空调）；查询室温或做温控联动时，优先使用各房间米家温湿度计的真实体感温度（各空调 `current_temperature` 已融合对应米家温度计）。\n"
            "4. 仅在用户未指明房间且确实存在歧义时，才用一句话简洁追问确认目标房间。\n"
        )
