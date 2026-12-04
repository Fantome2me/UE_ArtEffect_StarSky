"""分层探针：把方位角链路的三段分别接到 Emissive，逐步定位问题。

  ① CameraVectorWS      → 期望：随像素变化的平滑方向渐变
  ② StarSky_HzNorm (h)  → 期望：只随水平方向变化（水平分量归一化）
  ③ StarSky_AziD   (d)  → 期望：以 +X 方位为 0 向四周增大的斜坡

相机对准天顶（pitch 88），整屏都是天空，方位角绕屏幕中心转一圈，图案最容易判读。
每次改完都**显式 recompile**，否则看到的是旧图。
不保存资产。
"""

import traceback

import unreal

TAG = "[LAYER]"
MAT_PATH = "/Game/ArtEffect/StarSky/M_AuroraSky"
PROBES = ["__CAM__", "StarSky_HzNorm", "StarSky_AziD"]
_state = {"f": 0, "i": -1, "next": 0, "done": False}
mel = unreal.MaterialEditingLibrary


def log(m):
    unreal.log("%s %s" % (TAG, m))


def warn(m):
    unreal.log_warning("%s %s" % (TAG, m))


def by_desc(material, desc):
    for e in mel.get_material_expressions(material):
        try:
            if e.get_editor_property("desc") == desc:
                return e
        except Exception:
            continue
    return None


def by_class(material, cls):
    for e in mel.get_material_expressions(material):
        if e.get_class().get_name() == cls:
            return e
    return None


def aim():
    loc = unreal.Vector(0.0, -900.0, 400.0)
    rot = unreal.Rotator(0.0, 88.0, 0.0)
    try:
        les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        les.set_level_viewport_camera_info(loc, rot)
    except Exception:
        unreal.EditorLevelLibrary.set_level_viewport_camera_info(loc, rot)


def wire(material, desc):
    node = by_class(material, "MaterialExpressionCameraVectorWS") if desc == "__CAM__" else by_desc(material, desc)
    if node is None:
        warn("找不到探针节点 %s" % desc)
        return False
    try:
        mel.connect_material_property(node, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
        mel.recompile_material(material)
        log("探针 %s -> Emissive 已接并重编译" % desc)
        return True
    except Exception:
        warn("接探针失败 %s: %s" % (desc, traceback.format_exc()))
        return False


def on_tick(dt):
    _state["f"] += 1
    f = _state["f"]
    try:
        if f == 25:
            aim()
            _state["next"] = f + 10
        elif _state["i"] < 0 and f >= _state["next"]:
            material = unreal.EditorAssetLibrary.load_asset(MAT_PATH)
            _state["i"] = 0
            wire(material, PROBES[0])
            _state["next"] = f + 15
        elif 0 <= _state["i"] < len(PROBES) and f >= _state["next"]:
            world = unreal.EditorLevelLibrary.get_editor_world()
            if _state.get("shot_done") != _state["i"]:
                unreal.SystemLibrary.execute_console_command(world, "HighResShot 640x360")
                log("截图：%s" % PROBES[_state["i"]])
                _state["shot_done"] = _state["i"]
                _state["next"] = f + 12
            else:
                _state["i"] += 1
                if _state["i"] < len(PROBES):
                    material = unreal.EditorAssetLibrary.load_asset(MAT_PATH)
                    wire(material, PROBES[_state["i"]])
                    _state["next"] = f + 15
        elif _state["i"] >= len(PROBES) and not _state["done"]:
            _state["done"] = True
            log("结束（未保存资产）")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())
        _state["done"] = True
        unreal.SystemLibrary.quit_editor()


log("分层探针脚本已加载")
unreal.EditorPythonScripting.set_keep_python_script_alive(True)
unreal.register_slate_post_tick_callback(on_tick)
