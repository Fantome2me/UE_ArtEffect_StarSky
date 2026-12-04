"""诊断：把掩码链中间的 d = |uv.x-0.5|*2 直接接到 Emissive，看它的取值范围。

判读：
  · 若 d 是 viewport UV（0..1）→ 画面是「中间黑、左右白」的横向渐变
  · 若 d 是像素坐标（0..1920）→ 画面几乎全白，只有中心附近一条很窄的黑带

不改资产：只在内存里改连线截图，然后直接退出（不 save_asset）。
"""

import traceback

import unreal

TAG = "[MASK]"
MAT_PATH = "/Game/ArtEffect/StarSky/M_AuroraSky"
_state = {"f": 0, "shot": False, "done": False}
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


def aim():
    loc = unreal.Vector(0.0, -900.0, 400.0)
    rot = unreal.Rotator(0.0, 5.0, 0.0)     # (roll, pitch, yaw)
    try:
        les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        if hasattr(les, "set_level_viewport_camera_info"):
            les.set_level_viewport_camera_info(loc, rot)
            return
    except Exception:
        pass
    unreal.EditorLevelLibrary.set_level_viewport_camera_info(loc, rot)


def on_tick(dt):
    _state["f"] += 1
    f = _state["f"]
    try:
        if f == 25:
            material = unreal.EditorAssetLibrary.load_asset(MAT_PATH)
            d_node = by_desc(material, "StarSky_MulTwo")
            if d_node is None:
                warn("找不到 StarSky_MulTwo")
            else:
                ok = mel.connect_material_property(d_node, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
                log("d -> Emissive = %s" % ok)
            aim()
        elif f == 40:
            unreal.SystemLibrary.execute_console_command(
                unreal.EditorLevelLibrary.get_editor_world(), "HighResShot 800x450")
            log("已截图")
            _state["shot"] = True
        elif f == 70 and _state["shot"] and not _state["done"]:
            _state["done"] = True
            log("结束（未保存资产）")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())
        _state["done"] = True
        unreal.SystemLibrary.quit_editor()


log("掩码诊断脚本已加载")
unreal.EditorPythonScripting.set_keep_python_script_alive(True)
unreal.register_slate_post_tick_callback(on_tick)
