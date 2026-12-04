"""二分定位：走路 → 卸下刀 → 再走路，比较「位移方向」和「速度方向」的夹角。

夹角接近 0 = 正常；接近 90° = 就是你描述的症状。
"""

import math
import traceback

import unreal

TAG = "[BISECT]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
_state = {"frame": 0, "done": False, "a": None, "b": None}


def log(m):
    unreal.log("%s %s" % (TAG, m))


def warn(m):
    unreal.log_warning("%s %s" % (TAG, m))


def world():
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()


def cmd(c):
    w = world()
    if w:
        unreal.SystemLibrary.execute_console_command(w, c)


def pawn():
    w = world()
    return unreal.GameplayStatics.get_player_pawn(w, 0) if w else None


def snap():
    p = pawn()
    if p is None:
        return None, None
    return p.get_actor_location(), p.get_velocity()


def angle_between(dx, dy, vx, vy):
    dn = math.hypot(dx, dy)
    vn = math.hypot(vx, vy)
    if dn < 1.0 or vn < 1.0:
        return -1.0
    c = (dx * vx + dy * vy) / (dn * vn)
    c = max(-1.0, min(1.0, c))
    return math.degrees(math.acos(c))


def report(tag, p0, p1, v):
    dx, dy = p1.x - p0.x, p1.y - p0.y
    ang = angle_between(dx, dy, v.x, v.y)
    log("%s 位移=(%.0f, %.0f) 速度=(%.0f, %.0f) 夹角=%.1f°" % (tag, dx, dy, v.x, v.y, ang))


def on_tick(dt):
    _state["frame"] += 1
    f = _state["frame"]
    try:
        if f == 30:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(LEVEL_PATH)
        elif f == 90:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()

        # ① 有刀
        elif f == 160:
            _state["a"], _ = snap()
            cmd("AuroraSky.InjectKey W down")
        elif f == 215:
            _, v = snap()
            p1, _ = snap()
            report("① 有刀", _state["a"], p1, v)
            cmd("AuroraSky.InjectKey W up")

        # ② 卸下刀
        elif f == 250:
            cmd("AuroraSky.KatanaToggle")
            log("已请求卸下刀")
        elif f == 270:
            c = unreal.GameplayStatics.get_player_controller(world(), 0)
            if c:
                r = c.get_control_rotation()
                c.set_control_rotation(unreal.Rotator(r.roll, r.pitch, r.yaw + 180.0))

        # ③ 无刀
        elif f == 300:
            _state["b"], _ = snap()
            cmd("AuroraSky.InjectKey W down")
        elif f == 355:
            _, v = snap()
            p1, _ = snap()
            report("② 无刀", _state["b"], p1, v)
            cmd("AuroraSky.InjectKey W up")
        elif f == 400 and not _state["done"]:
            _state["done"] = True
            log("结束，退出")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("二分脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    pass
unreal.register_slate_post_tick_callback(on_tick)
