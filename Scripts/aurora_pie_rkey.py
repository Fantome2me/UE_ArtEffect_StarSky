"""PIE 真按键验证：等外部真的按一下键盘 R，确认过渡被触发。

和 aurora_pie_transition.py 的区别：**不**调用 AuroraSky.SimulateR，
而是打一条 READY_FOR_R 到日志，由外部 PowerShell 激活窗口并 SendKeys 发送 "r"。
之后按固定节奏截图，最后退出。

判定：日志里出现 "Trigger source: R key" 即成功。
"""

import os
import traceback

import unreal

TAG = "[PIE-RKEY]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
SHOT_DIR = os.path.join(unreal.Paths.project_saved_dir(), "Screenshots", "WindowsEditor")

READY_FRAME = 200
_state = {"frame": 0, "done": False}
_schedule = [(300, "t~1.0"), (420, "t~3.0"), (540, "t~5.0"), (680, "t~7.5"), (800, "t~9.5")]


def log(msg):
    unreal.log("%s %s" % (TAG, msg))


def warn(msg):
    unreal.log_warning("%s %s" % (TAG, msg))


def game_world():
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()


def console(cmd):
    world = game_world()
    if world is None:
        return
    try:
        unreal.SystemLibrary.execute_console_command(world, cmd)
    except Exception:
        warn("console('%s') 失败: %s" % (cmd, traceback.format_exc()))


def aim(pitch, yaw):
    world = game_world()
    if world is None:
        return
    try:
        pc = unreal.GameplayStatics.get_player_controller(world, 0)
        if pc is None:
            return
        pawn = unreal.GameplayStatics.get_player_pawn(world, 0)
        if pawn is not None:
            pawn.set_actor_location(unreal.Vector(0.0, -900.0, 400.0), False, False)
        pc.set_control_rotation(unreal.Rotator(0.0, pitch, yaw))
    except Exception:
        warn("aim 失败: %s" % traceback.format_exc())


def on_tick(delta_seconds):
    _state["frame"] += 1
    frame = _state["frame"]

    try:
        if frame == 30:
            les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
            log("load_level -> %s" % les.load_level(LEVEL_PATH))
        elif frame == 90:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()
            log("已请求 BeginPlay")
        elif frame == 140:
            aim(6.0, 0.0)
        elif frame == READY_FRAME:
            aim(6.0, 0.0)
            console("AuroraSky.Status")
            log("READY_FOR_R")          # 外部据此按 R

        for f, label in _schedule:
            if frame == f:
                aim(6.0, 0.0)
                console("AuroraSky.Status")
                console("HighResShot 1280x720")
                log("截图 %s @ frame %d" % (label, frame))

        if frame == 860 and not _state["done"]:
            _state["done"] = True
            console("AuroraSky.Status")
            log("结束，退出编辑器")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("R 键验证脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    warn("keep-alive 失败: %s" % traceback.format_exc())

unreal.register_slate_post_tick_callback(on_tick)
