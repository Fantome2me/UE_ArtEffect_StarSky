"""判定走路是否真的坏了：按住 W 的**同时**读速度。

位移会被墙干扰，速度不会：速度 > 0 说明输入和 CharacterMovement 都在工作。
"""

import traceback

import unreal

TAG = "[WALKTEST]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
_state = {"frame": 0, "done": False}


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
    if w is None:
        return None
    return unreal.GameplayStatics.get_player_pawn(w, 0)


def snap(tag):
    p = pawn()
    if p is None:
        log("%s: 没有 pawn" % tag)
        return
    loc = p.get_actor_location()
    vel = p.get_velocity()
    log("%s pos=(%.0f, %.0f, %.0f) 速度=(%.1f, %.1f, %.1f) |v|=%.1f"
        % (tag, loc.x, loc.y, loc.z, vel.x, vel.y, vel.z,
           (vel.x ** 2 + vel.y ** 2 + vel.z ** 2) ** 0.5))


def reset_and_aim():
    """传送到空地并朝 +X（朝向由控制旋转决定）。"""
    w = world()
    p = pawn()
    pc = unreal.GameplayStatics.get_player_controller(w, 0) if w else None
    if p:
        p.set_actor_location(unreal.Vector(0.0, -900.0, 320.0), False, True)
    if pc:
        pc.set_control_rotation(unreal.Rotator(0.0, 0.0, 0.0))


def on_tick(dt):
    _state["frame"] += 1
    f = _state["frame"]
    try:
        if f == 30:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(LEVEL_PATH)
        elif f == 90:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()
        elif f == 150:
            reset_and_aim()
            log("=== 阶段 1：攻击前 ===")
        elif f == 165:
            snap("起立")
            cmd("AuroraSky.InjectKey W down")
        elif f == 225:
            snap("按住 W（攻击前）")     # ★ 松开之前读速度
            cmd("AuroraSky.InjectKey W up")
        elif f == 260:
            cmd("AuroraSky.InjectR")
            log("已按 R")
        elif f == 620:
            reset_and_aim()
            log("=== 阶段 2：攻击+变天之后 ===")
        elif f == 640:
            snap("起立")
            cmd("AuroraSky.InjectKey W down")
        elif f == 700:
            snap("按住 W（攻击后）")     # ★ 松开之前读速度
            cmd("AuroraSky.InjectKey W up")
        elif f == 770 and not _state["done"]:
            _state["done"] = True
            log("结束，退出")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("速度测试脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    pass
unreal.register_slate_post_tick_callback(on_tick)
