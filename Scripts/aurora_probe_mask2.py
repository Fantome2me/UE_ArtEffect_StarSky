"""决定性诊断：把 d = clamp(|dot(v,R)| / max(|dot(v,F)|,1e-3), 0, 1) 接到 Emissive。

判读：
  · 若 d 正确 → 画面是「中间黑、左右白」的横向渐变
  · 若 d 恒 1 → 全白（说明两个点积几乎相等，或者 R/F 参数没生效）
  · 若 d 恒 0 → 全黑

同时把 MID 上两个向量参数读回来打印，确认真的设进去了。
"""

import math
import traceback

import unreal

TAG = "[MASK2]"
MAT_PATH = "/Game/ArtEffect/StarSky/M_AuroraSky"
PITCH = 55.0
_state = {"f": 0, "shot": False, "done": False}
mel = unreal.MaterialEditingLibrary


def log(m):
    unreal.log("%s %s" % (TAG, m))


def warn(m):
    unreal.log_warning("%s %s" % (TAG, m))


def find_dome():
    aes = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for actor in aes.get_all_level_actors():
        if actor.get_class().get_name() == "AuroraSkyDome":
            return actor
    return None


def by_desc(material, desc):
    for e in mel.get_material_expressions(material):
        try:
            if e.get_editor_property("desc") == desc:
                return e
        except Exception:
            continue
    return None


def on_tick(dt):
    _state["f"] += 1
    f = _state["f"]
    try:
        if f == 25:
            dome = find_dome()
            mid = dome.get_sky_material_instance() if dome else None
            if mid is None:
                warn("拿不到 MID")
                unreal.SystemLibrary.quit_editor()
                return

            cp, sp = math.cos(math.radians(PITCH)), math.sin(math.radians(PITCH))
            fwd = unreal.LinearColor(cp, 0.0, sp, 1.0)
            right = unreal.LinearColor(0.0, 1.0, 0.0, 1.0)   # tan(hFOV/2)=1，不用缩放
            mid.set_vector_parameter_value("SkyCamForward", fwd)
            mid.set_vector_parameter_value("SkyCamRight", right)

            # 读回来确认
            for name in ("SkyCamForward", "SkyCamRight"):
                try:
                    v = mid.get_vector_parameter_value(name)
                    log("读回 %s = (%.3f, %.3f, %.3f, %.3f)" % (name, v.r, v.g, v.b, v.a))
                except Exception as exc:
                    log("读回 %s 失败: %s" % (name, exc))

            material = unreal.EditorAssetLibrary.load_asset(MAT_PATH)
            d_node = by_desc(material, "StarSky_ClampD")
            if d_node is None:
                warn("找不到 StarSky_ClampD")
            else:
                ok = mel.connect_material_property(d_node, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
                log("d(clamped) -> Emissive = %s" % ok)

            loc = unreal.Vector(0.0, -900.0, 400.0)
            rot = unreal.Rotator(0.0, PITCH, 0.0)
            try:
                les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
                les.set_level_viewport_camera_info(loc, rot)
            except Exception:
                unreal.EditorLevelLibrary.set_level_viewport_camera_info(loc, rot)

        elif f == 45:
            unreal.SystemLibrary.execute_console_command(
                unreal.EditorLevelLibrary.get_editor_world(), "HighResShot 800x450")
            log("已截图")
            _state["shot"] = True

        elif f == 80 and _state["shot"] and not _state["done"]:
            _state["done"] = True
            log("结束（未保存资产）")
            unreal.SystemLibrary.quit_editor()

    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())
        _state["done"] = True
        unreal.SystemLibrary.quit_editor()


log("d 诊断脚本已加载")
unreal.EditorPythonScripting.set_keep_python_script_alive(True)
unreal.register_slate_post_tick_callback(on_tick)
