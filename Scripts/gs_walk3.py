"""严谨版走路测试。

修掉上一版的三个错误：
  1. 不传送（之前硬编码的 (0,-900,320) 是悬空点，测的是下落不是走路）
  2. 先确认角色**站在地上**（连续几帧 Z 不变）再开始测
  3. 攻击后转 180° 再走，避免撞墙导致位移为 0
"""

import traceback

import unreal

TAG = "[WALK3]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
_state = {"frame": 0, "done": False, "z": [], "p0": None, "p1": None, "p2": None, "p3": None}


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


def pc():
    w = world()
    return unreal.GameplayStatics.get_player_controller(w, 0) if w else None


def pos(tag):
    p = pawn()
    if p is None:
        log("%s: 无 pawn" % tag)
        return None
    l = p.get_actor_location()
    v = p.get_velocity()
    log("%s pos=(%.0f, %.0f, %.0f) v=(%.0f, %.0f, %.0f)" % (tag, l.x, l.y, l.z, v.x, v.y, v.z))
    return l


def d(a, b):
    if a is None or b is None:
        return -1.0
    return ((b.x - a.x) ** 2 + (b.y - a.y) ** 2 + (b.z - a.z) ** 2) ** 0.5


def on_tick(dt):
    _state["frame"] += 1
    f = _state["frame"]
    try:
        if f == 30:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(LEVEL_PATH)
        elif f == 90:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()

        # 等落地：连续采样 Z
        elif f in (120, 135, 150, 165):
            p = pawn()
            if p:
                _state["z"].append(p.get_actor_location().z)
        elif f == 170:
            zs = _state["z"]
            log("Z 采样 = %s" % (["%.1f" % z for z in zs],))
            if len(zs) >= 2 and abs(zs[-1] - zs[-2]) < 1.0:
                log(">>> 已站稳（Z 稳定）")
            else:
                log(">>> 仍在移动/下落，数据可能不可靠")

        elif f == 180:
            log("=== 阶段 1：攻击前 ===")
            _state["p0"] = pos("起")
            cmd("AuroraSky.InjectKey W down")
        elif f == 300:
            _state["p1"] = pos("走 2 秒后")
            cmd("AuroraSky.InjectKey W up")
            log(">>> 攻击前位移 = %.1f cm" % d(_state["p0"], _state["p1"]))

        elif f == 330:
            cmd("AuroraSky.InjectR")
            log("已按 R")
        elif f == 1100:
            log("=== 阶段 2：攻击+变天之后（转身 180° 再走）===")
            c = pc()
            if c:
                r = c.get_control_rotation()
                c.set_control_rotation(unreal.Rotator(r.roll, r.pitch, r.yaw + 180.0))
            _state["p2"] = pos("起")
            cmd("AuroraSky.InjectKey W down")
        elif f == 1220:
            _state["p3"] = pos("走 2 秒后")
            cmd("AuroraSky.InjectKey W up")
            log(">>> 攻击后位移 = %.1f cm" % d(_state["p2"], _state["p3"]))
        elif f == 1280 and not _state["done"]:
            _state["done"] = True
            log("结束，退出")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("严谨走路测试已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    pass
unreal.register_slate_post_tick_callback(on_tick)
