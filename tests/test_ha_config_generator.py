"""Home Assistant 配置生成器单测。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from home_control.ha_generator import EntityBindings, HaConfigGenerator, load_entity_bindings
from home_control.models import (
    ClientDriverSpec,
    DeepSmartSnapshot,
    DeviceSpec,
    KnxCommand,
    RoomSpec,
)


class _HaYamlLoader(yaml.SafeLoader):
    """支持 HA !include / !include_dir_named 标签的最小 YAML Loader。"""


def _construct_include_tag(loader: _HaYamlLoader, node: yaml.Node) -> str:
    return f"!{node.tag.lstrip('!')} {loader.construct_scalar(node)}"  # type: ignore[arg-type]


_HaYamlLoader.add_constructor("!include", _construct_include_tag)
_HaYamlLoader.add_constructor("!include_dir_named", _construct_include_tag)


def _load_yaml(path: Path) -> Any:
    return yaml.load(path.read_text(encoding="utf-8"), Loader=_HaYamlLoader)


def _sample_snapshot() -> DeepSmartSnapshot:
    return DeepSmartSnapshot(
        gateway_host="192.168.31.111",
        rooms=[
            RoomSpec(id=77331, name="客厅"),
            RoomSpec(id=77332, name="餐厅"),
        ],
        devices=[
            DeviceSpec(
                id=1634831,
                name="客厅主灯",
                room_id=77331,
                room_name="客厅",
                element_type_code="14",
                type_name="开关",
                send_cmds=[KnxCommand(label="开关", addr_type=0, address="1/0/23", value_type=0)],
                receive_cmds=[
                    KnxCommand(label="开关", addr_type=0, address="1/0/23", value_type=0)
                ],
                knx_info={"onvalue": "1", "offvalue": "0"},
            ),
            DeviceSpec(
                id=1634842,
                name="客厅布帘",
                room_id=77331,
                room_name="客厅",
                element_type_code="15",
                type_name="窗帘",
                send_cmds=[
                    KnxCommand(
                        label="停止", addr_type=0, address="2/0/65", value_type=1, value="0"
                    ),
                    KnxCommand(
                        label="向上或左 开",
                        addr_type=1,
                        address="2/0/65",
                        value_type=1,
                        value="1",
                    ),
                    KnxCommand(
                        label="向下或右 开",
                        addr_type=2,
                        address="2/0/65",
                        value_type=1,
                        value="2",
                    ),
                ],
                receive_cmds=[],
                knx_info={},
            ),
            DeviceSpec(
                id=1634857,
                name="空调",
                room_id=77331,
                room_name="客厅",
                element_type_code="3",
                type_name="空调",
                send_cmds=[
                    KnxCommand(label="开关", addr_type=0, address="12/1/3", value_type=0),
                    KnxCommand(label="模式", addr_type=1, address="12/2/3", value_type=1),
                    KnxCommand(label="风速", addr_type=2, address="12/3/3", value_type=1),
                    KnxCommand(label="温度", addr_type=3, address="12/4/3", value_type=2),
                ],
                receive_cmds=[
                    KnxCommand(label="开关", addr_type=0, address="12/1/131", value_type=0),
                    KnxCommand(label="模式", addr_type=1, address="12/2/131", value_type=1),
                    KnxCommand(label="风速", addr_type=2, address="12/3/131", value_type=1),
                    KnxCommand(label="温度", addr_type=3, address="12/4/131", value_type=2),
                    KnxCommand(label="室温", addr_type=4, address="12/5/131", value_type=2),
                    KnxCommand(label="错误码", addr_type=5, address="12/0/131", value_type=3),
                ],
                knx_info={
                    "onvalue": "1",
                    "offvalue": "0",
                    "modeheat": "1",
                    "modecold": "3",
                    "modeauto": "2",
                    "modedry": "0",
                    "modefan": "9",
                    "fanhigh": "5",
                    "fanmid": "3",
                    "fanlow": "1",
                    "fanauto": "0",
                },
            ),
            DeviceSpec(
                id=1634851,
                name="新风",
                room_id=77332,
                room_name="餐厅",
                element_type_code="5",
                type_name="新风",
                send_cmds=[
                    KnxCommand(label="开关", addr_type=0, address="14/1/1", value_type=0),
                    KnxCommand(label="模式", addr_type=1, address="14/2/1", value_type=1),
                    KnxCommand(label="风速", addr_type=2, address="14/3/1", value_type=1),
                    KnxCommand(label="循环", addr_type=3, address="14/4/1", value_type=1),
                ],
                receive_cmds=[
                    KnxCommand(label="开关", addr_type=0, address="14/1/1", value_type=0),
                    KnxCommand(label="循环", addr_type=3, address="14/5/1", value_type=1),
                    KnxCommand(label="PM2.5", addr_type=5, address="6/1/81", value_type=2),
                    KnxCommand(label="CO2", addr_type=6, address="6/2/81", value_type=2),
                    KnxCommand(label="室温", addr_type=9, address="6/5/81", value_type=2),
                    KnxCommand(label="湿度", addr_type=10, address="6/6/81", value_type=2),
                ],
                knx_info={
                    "onvalue": "1",
                    "offvalue": "0",
                    "fanhigh": "5",
                    "fanmid": "3",
                    "fanlow": "1",
                    "fanauto": "-1",
                },
            ),
        ],
        drivers=[
            ClientDriverSpec(
                id="22",
                so="libconvert",
                driver_type="port",
                dev="COM1",
                port="1234",
                baudrate="9600",
                parity="N",
                databits="8",
                stopbits="1",
                appname="UART Convert窗帘",
                dat="2/0/65\twrite\t1byte\t2\t<>\tHEX\t01 04 02 01 64 B9 4B",
            )
        ],
    )


def test_generate_ha_configs_default_unbound_entities(tmp_path: Path) -> None:
    generator = HaConfigGenerator()
    generator.generate(_sample_snapshot(), tmp_path)

    cfg = _load_yaml(tmp_path / "configuration.yaml")
    assert cfg["knx"] == "!include knx.yaml"
    assert cfg["homeassistant"]["packages"] == "!include_dir_named packages"
    assert cfg["automation"] == "!include automations.yaml"
    assert cfg["script"] == "!include scripts.yaml"
    assert cfg["scene"] == "!include scenes.yaml"

    knx = _load_yaml(tmp_path / "knx.yaml")
    switch_addrs = {sw["address"]: sw for sw in knx["switch"]}
    assert "1/0/23" in switch_addrs
    assert "12/1/3" in switch_addrs
    assert "14/1/1" in switch_addrs

    light_pkg = _load_yaml(tmp_path / "packages" / "light_fusion.yaml")
    light_item = light_pkg["template"][0]["light"][0]
    assert light_item["name"] == "客厅主灯"
    assert "switch.knx_living_room_main_light" in light_item["state"]
    assert light_item["turn_on"][0]["action"] == "switch.turn_on"
    assert light_item["turn_off"][0]["action"] == "switch.turn_off"

    climate_pkg = _load_yaml(tmp_path / "packages" / "climate_and_covers.yaml")
    sections = climate_pkg["template"]
    cover_item = next(s["cover"][0] for s in sections if "cover" in s)
    assert cover_item["name"] == "客厅布帘"
    assert cover_item["open_cover"][0]["data"]["address"] == "2/0/65"
    assert cover_item["open_cover"][0]["data"]["payload"] == 2
    assert cover_item["close_cover"][0]["data"]["payload"] == 1
    assert cover_item["stop_cover"][0]["data"]["payload"] == 0

    ac_item = next(s["climate"][0] for s in sections if "climate" in s)
    assert ac_item["name"] == "客厅空调"
    assert "sensor.knx_living_room_ac_current_temp" in ac_item["current_temperature"]
    assert isinstance(ac_item["hvac_modes"], str)
    assert ac_item["hvac_modes"].startswith("{{")
    assert "cool" in ac_item["hvac_modes"] and "fan_only" in ac_item["hvac_modes"]
    assert isinstance(ac_item["fan_modes"], str)
    assert ac_item["fan_modes"].startswith("{{")
    assert "auto" in ac_item["fan_modes"] and "high" in ac_item["fan_modes"]
    assert "is_state('switch.knx_living_room_ac_power', 'on')" in ac_item["hvac_mode"]
    assert "none" in ac_item["hvac_mode"]
    assert "3" in str(ac_item["set_hvac_mode"])
    assert "9" in str(ac_item["set_hvac_mode"])
    assert "5" in str(ac_item["set_fan_mode"])

    fan_item = next(s["fan"][0] for s in sections if "fan" in s)
    assert fan_item["name"] == "餐厅新风"
    assert fan_item["preset_modes"] == ["low", "medium", "high"]
    assert "is_state('switch.knx_dining_room_fresh_air_power', 'on')" in fan_item["percentage"]
    assert "none" in fan_item["percentage"]
    assert "is_state('switch.knx_dining_room_fresh_air_power', 'on')" in fan_item["preset_mode"]
    assert "'none'" not in fan_item["preset_mode"]
    assert "none" in fan_item["preset_mode"]

    # Ensure placeholder 0/0/0 never appears anywhere in generated YAML.
    for yaml_file in tmp_path.rglob("*.yaml"):
        assert "0/0/0" not in yaml_file.read_text(encoding="utf-8")

    prompt_txt = (tmp_path / "prompts" / "assistant_system_prompt.txt").read_text(encoding="utf-8")
    assert "客厅" in prompt_txt and "餐厅" in prompt_txt
    assert "knx_" in prompt_txt


def test_generate_ha_configs_with_mijia_bulb_and_temp_bindings(tmp_path: Path) -> None:
    bindings = EntityBindings(
        mijia_lights={"1634831": "light.yeelink_living_main"},
        room_temp_sensors={"77331": "sensor.miaomiaoce_living_temp"},
    )
    HaConfigGenerator(bindings=bindings).generate(_sample_snapshot(), tmp_path)

    light_pkg = _load_yaml(tmp_path / "packages" / "light_fusion.yaml")
    light_item = light_pkg["template"][0]["light"][0]
    turn_on_dump = str(light_item["turn_on"])
    turn_off_dump = str(light_item["turn_off"])
    assert "switch.knx_living_room_main_light" in turn_on_dump
    assert "light.yeelink_living_main" in turn_on_dump
    # Soft off must NOT turn off the KNX 220V relay switch.
    assert "switch.turn_off" not in turn_off_dump
    assert "light.yeelink_living_main" in turn_off_dump
    # Ensure kelvin clamp and wait_template are present for single-bulb binding too.
    assert light_item["min_kelvin"] == 3000
    assert light_item["max_kelvin"] == 6400
    assert "wait_template" in turn_on_dump
    assert "continue_on_error" in turn_on_dump

    climate_pkg = _load_yaml(tmp_path / "packages" / "climate_and_covers.yaml")
    ac_item = next(s["climate"][0] for s in climate_pkg["template"] if "climate" in s)
    assert "sensor.miaomiaoce_living_temp" in ac_item["current_temperature"]
    assert "sensor.knx_living_room_ac_current_temp" in ac_item["current_temperature"]


def test_generate_ha_configs_with_multi_bulb_binding_and_kelvin_bounds(tmp_path: Path) -> None:
    bindings = EntityBindings(
        mijia_lights={"1634831": ["light.lemesh_center_1", "light.lemesh_center_2"]}
    )
    HaConfigGenerator(bindings=bindings).generate(_sample_snapshot(), tmp_path)

    light_pkg = _load_yaml(tmp_path / "packages" / "light_fusion.yaml")
    light_item = light_pkg["template"][0]["light"][0]
    expected_targets = ["light.lemesh_center_1", "light.lemesh_center_2"]

    assert light_item["min_kelvin"] == 3000
    assert light_item["max_kelvin"] == 6400
    assert (
        light_item["state"] == "{{ is_state('switch.knx_living_room_main_light', 'on') and "
        "(is_state('light.lemesh_center_1', 'on') or is_state('light.lemesh_center_2', 'on')) }}"
    )
    assert "select('number')" in light_item["level"]
    assert "max | int" in light_item["level"]
    assert "3000" in light_item["temperature_kelvin"]
    assert "6400" in light_item["temperature_kelvin"]
    assert "none" in light_item["temperature_kelvin"]

    turn_on = light_item["turn_on"]
    assert turn_on[0]["then"][2]["wait_template"] == (
        "{{ not is_state('light.lemesh_center_1', 'unavailable') and "
        "not is_state('light.lemesh_center_2', 'unavailable') }}"
    )
    assert turn_on[0]["then"][2]["continue_on_error"] is True
    assert turn_on[1]["target"]["entity_id"] == expected_targets

    turn_off = light_item["turn_off"]
    assert turn_off[0]["target"]["entity_id"] == expected_targets
    assert "switch.turn_off" not in str(turn_off)

    set_level = light_item["set_level"]
    assert set_level[1]["target"]["entity_id"] == expected_targets
    assert set_level[1]["data"]["brightness"] == "{{ brightness }}"

    set_temp = light_item["set_temperature"]
    assert set_temp[0]["then"][2]["continue_on_error"] is True
    choose_block = set_temp[1]
    both_cond = choose_block["choose"][0]["conditions"][0]["value_template"]
    assert "brightness is defined" in both_cond
    both_seq = choose_block["choose"][0]["sequence"][0]
    assert both_seq["target"]["entity_id"] == expected_targets
    assert both_seq["data"]["color_temp_kelvin"] == "{{ color_temp_kelvin }}"
    assert both_seq["data"]["brightness"] == "{{ brightness }}"
    default_seq = choose_block["default"][0]
    assert default_seq["target"]["entity_id"] == expected_targets
    assert default_seq["data"] == {"color_temp_kelvin": "{{ color_temp_kelvin }}"}


def test_entity_bindings_from_dict_and_load(tmp_path: Path) -> None:
    bindings = EntityBindings.from_dict(
        {
            "mijia_lights": {
                "1634831": ["light.a", "light.b"],
                "1634838": "light.group_master",
            },
            "room_temp_sensors": {"77331": "sensor.living_temp"},
        }
    )
    assert bindings.normalized_bulbs(1634831) == ("light.a", "light.b")
    assert bindings.normalized_bulbs("1634838") == ("light.group_master",)
    assert bindings.normalized_bulbs(9999999) == ()
    assert bindings.room_temp_sensors["77331"] == "sensor.living_temp"

    bindings_file = tmp_path / "entity_bindings.json"
    bindings_file.write_text(
        '{"mijia_lights": {"1634831": ["light.x", "light.y"]}, '
        '"room_temp_sensors": {"77331": "sensor.t1"}}',
        encoding="utf-8",
    )
    loaded = load_entity_bindings(bindings_file)
    assert loaded.normalized_bulbs(1634831) == ("light.x", "light.y")
    assert loaded.room_temp_sensors == {"77331": "sensor.t1"}

    with pytest.raises(ValueError):
        EntityBindings.from_dict({"mijia_lights": {"1634831": []}})
    with pytest.raises(ValueError):
        EntityBindings.from_dict({"mijia_lights": {"1634831": ["light.a", ""]}})
    with pytest.raises(ValueError):
        EntityBindings.from_dict({"mijia_lights": {"1634831": 123}})
    with pytest.raises(ValueError):
        EntityBindings.from_dict({"room_temp_sensors": {"77331": ""}})
    with pytest.raises(ValueError):
        EntityBindings.from_dict({"mijia_light": {"1634831": ["light.a"]}})


def test_assistant_prompt_includes_exposed_entities_jinja_template(tmp_path: Path) -> None:
    HaConfigGenerator().generate(_sample_snapshot(), tmp_path)
    prompt_txt = (tmp_path / "prompts" / "assistant_system_prompt.txt").read_text(encoding="utf-8")
    assert "{{ now()" in prompt_txt
    assert "{% for entity in exposed_entities" in prompt_txt
    assert "area_name(" in prompt_txt
    assert "current_temperature" in prompt_txt
    assert "execute_services" in prompt_txt
    assert "书房空调" in prompt_txt
