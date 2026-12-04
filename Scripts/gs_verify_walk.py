"""自测：攻击前后各走一段，比较位移，确认出招没有破坏 locomotion。

用 AuroraSky.InjectKey 注入 W 键，量角色位移。
"""

import traceback

import unreal

TAG = "[GS-WALK]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
_state = {"frame": 0, "l0": None, "l1": None, "l2": None, "done": False}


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


def pawn_loc():
    w = world()
    if w is None:
        return None
    pc = unreal.GameplayStatics.get_player_controller(w, 0)
    p = unreal.GameplayStatics.get_player_pawn(w, 0) if pc else None
    return p.get_actor_location() if p else None


def dist(a, b):
    if a is None or b is None:
        return -1.0
    d = b - a
    return (d.x * d.x + d.y * d.y + d.z * d.z) ** 0.5


def on_tick(dt):
    _state["frame"] += 1
    f = _state["frame"]
    try:
        if f == 30:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(LEVEL_PATH)
        elif f == 90:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()
        elif f == 150:
            w = world(); pc = unreal.GameplayStatics.get_player_controller(w, 0)
            pn = unreal.GameplayStatics.get_player_pawn(w, 0) if pc else None
            if pn:
                pn.set_actor_location(unreal.Vector(0.0, -900.0, 320.0), False, True)
            log("已放回起点")
        elif f == 160:
            _state["l0"] = pawn_loc()
            log("起点 = %s" % _state["l0"])
            cmd("AuroraSky.InjectKey W down")
        elif f == 210:
            cmd("AuroraSky.InjectKey W up")
            _state["l1"] = pawn_loc()
            _v = unreal.GameplayStatics.get_player_pawn(world(), 0)
            log("攻击前速度 = %s" % _v.get_velocity())
            log(">>> 攻击前位移 = %.1f cm" % dist(_state["l0"], _state["l1"]))
        elif f == 280:
            cmd("AuroraSky.InjectR")
            log("已触发 R（出招 + 变天）")
        elif f == 600:
            w = world(); pc = unreal.GameplayStatics.get_player_controller(w, 0)
            pn = unreal.GameplayStatics.get_player_pawn(w, 0) if pc else None
            if pn:
                pn.set_actor_location(unreal.Vector(0.0, -900.0, 320.0), False, True)
            log("攻击后已放回起点")
        elif f == 640:
            _state["l2"] = pawn_loc()
            log("攻击后起点 = %s" % _state["l2"])
            cmd("AuroraSky.InjectKey W down")
        elif f == 690:
            cmd("AuroraSky.InjectKey W up")
            l3 = pawn_loc()
            _v2 = unreal.GameplayStatics.get_player_pawn(world(), 0)
            log("攻击后速度 = %s" % _v2.get_velocity())
            log(">>> 攻击后位移 = %.1f cm" % dist(_state["l2"], l3))
        elif f == 760 and not _state["done"]:
            _state["done"] = True
            log("结束，退出")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("走路自测脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    pass
unreal.register_slate_post_tick_callback(on_tick)
