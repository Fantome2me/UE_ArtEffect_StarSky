"""验证「屏幕中心线 → 两侧」擦除效果（在编辑器里，不需要 PIE）。

做法：
  · 把相机对准天空（pitch 55）
  · 用编辑器相机算出前向/右向，喂给材质 SkyCamForward / SkyCamRight
  · 通过 AuroraSky.SetReveal 控制台命令把进度依次设成 0 / 0.25 / 0.5 / 0.75 / 1
  · 每个进度截一张图

注意：编辑器里没有 PlayerController，所以默认天空 cube 还没被捕获（那是进 Play 才做的），
因此「默认天空侧」现在采样到的是空 cube（黑）。本次只验证**擦除区域的形状与进度**。

用法：
  UnrealEditor.exe <project>.uproject -ExecutePythonScript="<本文件>"
"""

import math
import traceback

import unreal

TAG = "[WIPE]"
STEPS = [0.0, 0.25, 0.5, 0.75, 1.0]
_state = {"f": 0, "i": 0, "phase": 0, "done": False}
PITCH = 55.0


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


def aim():
    loc = unreal.Vector(0.0, -900.0, 400.0)
    rot = unreal.Rotator(0.0, PITCH, 0.0)   # (roll, pitch, yaw)
    try:
        les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        if hasattr(les, "set_level_viewport_camera_info"):
            les.set_level_viewport_camera_info(loc, rot)
            return
    except Exception:
        pass
    unreal.EditorLevelLibrary.set_level_viewport_camera_info(loc, rot)


def set_cam_params(dome):
    """按 UE 的 rotator 约定手算前向/右向（Rotator 没有 rotate_vector）。
       UE: forward = (cos(pitch)cos(yaw), cos(pitch)sin(yaw), sin(pitch))
           right   = (-sin(yaw), cos(yaw), 0)
    """
    yaw = 0.0
    pitch = PITCH
    cp, sp = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
    cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))

    fwd = unreal.Vector(cp * cy, cp * sy, sp)
    right = unreal.Vector(-sy, cy, 0.0)
    tan_half = math.tan(math.radians(90.0 * 0.5))     # 编辑器视口水平 FOV = 90°
    scaled_right = unreal.Vector(right.x / tan_half, right.y / tan_half, right.z / tan_half)

    mid = dome.get_sky_material_instance()
    if mid is None:
        warn("拿不到 MID")
        return False
    # 注意：SetVectorParameterValue 在 Python 里要 LinearColor（xyz 取分量，a 无用）
    mid.set_vector_parameter_value("SkyCamForward", unreal.LinearColor(fwd.x, fwd.y, fwd.z, 1.0))
    mid.set_vector_parameter_value("SkyCamRight", unreal.LinearColor(scaled_right.x, scaled_right.y, scaled_right.z, 1.0))
    log("相机基向量 fwd=(%.2f,%.2f,%.2f) right/tan=(%.2f,%.2f,%.2f)"
        % (fwd.x, fwd.y, fwd.z, scaled_right.x, scaled_right.y, scaled_right.z))
    return True


def set_reveal(value):
    world = unreal.EditorLevelLibrary.get_editor_world()
    unreal.SystemLibrary.execute_console_command(world, "AuroraSky.SetReveal %f" % value)
    log("SetReveal %.2f" % value)


def shot():
    world = unreal.EditorLevelLibrary.get_editor_world()
    unreal.SystemLibrary.execute_console_command(world, "HighResShot 800x450")


def on_tick(dt):
    _state["f"] += 1
    f = _state["f"]
    try:
        if f == 25:
            dome = find_dome()
            if dome is None:
                warn("找不到穹顶")
                _state["done"] = True
                unreal.SystemLibrary.quit_editor()
                return
            _state["dome"] = dome
            aim()
            set_cam_params(dome)
            set_reveal(STEPS[0])
            _state["phase"] = 1
            _state["f_next"] = f + 10

        elif _state.get("phase") == 1 and f >= _state.get("f_next", 10**9):
            if _state["i"] < len(STEPS):
                set_reveal(STEPS[_state["i"]])
                shot()
                log("截图 progress=%.2f" % STEPS[_state["i"]])
                _state["i"] += 1
                _state["f_next"] = f + 12
            else:
                _state["phase"] = 2
                _state["f_next"] = f + 20

        elif _state.get("phase") == 2 and f >= _state.get("f_next", 10**9) and not _state["done"]:
            _state["done"] = True
            log("结束")
            unreal.SystemLibrary.quit_editor()

    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())
        _state["done"] = True
        unreal.SystemLibrary.quit_editor()


log("擦除验证脚本已加载")
unreal.EditorPythonScripting.set_keep_python_script_alive(True)
unreal.register_slate_post_tick_callback(on_tick)
