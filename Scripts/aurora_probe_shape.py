"""PIE 造型探针：把擦除进度钉在几个固定值上各截一张，用来看「上大下小」的形状。

流程：进 PIE → 注入一次 R（触发原生天空捕获）→ 等过渡跑完（5 秒）
      → 依次 AuroraSky.SetReveal 到固定值并截图 → 退出

用法：
  UnrealEditor.exe <project>.uproject -ExecutePythonScript="<本文件>"
"""

import json
import os
import traceback

import unreal

TAG = "[SHAPE]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
SHOT_DIR = os.path.join(unreal.Paths.project_saved_dir(), "Screenshots", "WindowsEditor")
TUNING_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tuning.json")

INJECT_FRAME = 200
SWEEP_START = 720          # 必须晚于「5 秒过渡跑完」，否则时间线会覆盖 SetReveal
STEP_FRAMES = 45           # 每个 reveal 值之间隔多少帧
REVEALS = [0.12, 0.25, 0.40, 0.60, 0.80]

_state = {"frame": 0, "phase": 0, "idx": 0, "sub": 0, "done": False}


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


def apply_tuning():
    """只覆盖造型相关的几项，方便对比不同参数下的形状。"""
    if not os.path.isfile(TUNING_PATH):
        return
    try:
        with open(TUNING_PATH, "r", encoding="utf-8-sig") as fh:
            tuning = json.load(fh)
    except Exception:
        warn("读 tuning.json 失败: %s" % traceback.format_exc())
        return

    mapping = {
        "focus_ratio": "sweep_focus_ratio",
        "focus_angle": "sweep_focus_angle",
        "decay_power": "sweep_decay_power",
        "soft_angle": "reveal_soft_angle",
        "axis_tilt": "axis_tilt",
    }

    try:
        eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        for actor in eas.get_all_level_actors():
            if actor.get_class().get_name() != "AuroraSkyDome":
                continue
            settings = actor.get_editor_property("sky_settings")
            trans = settings.get_editor_property("transition")
            for key, prop in mapping.items():
                if key in tuning:
                    trans.set_editor_property(prop, tuning[key])
            settings.set_editor_property("transition", trans)
            actor.set_editor_property("sky_settings", settings)
            log("已应用 tuning: %s" % json.dumps(
                {k: v for k, v in tuning.items() if k in mapping}, ensure_ascii=False))
            return
        warn("找不到 AuroraSkyDome")
    except Exception:
        warn("应用 tuning 失败: %s" % traceback.format_exc())


def on_tick(delta_seconds):
    _state["frame"] += 1
    frame = _state["frame"]

    try:
        if frame == 30:
            les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
            log("load_level -> %s" % les.load_level(LEVEL_PATH))
        elif frame == 60:
            apply_tuning()
        elif frame == 90:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()
            log("已请求 BeginPlay")
        elif frame == 130:
            aim(6.0, 0.0)
        elif frame == INJECT_FRAME:
            aim(6.0, 0.0)
            console("AuroraSky.InjectR")
            log("已注入 R，等待过渡跑完")

        if frame >= SWEEP_START and not _state["done"]:
            slot = (frame - SWEEP_START) // STEP_FRAMES
            if slot >= len(REVEALS):
                _state["done"] = True
                log("造型探针结束，退出编辑器")
                unreal.SystemLibrary.quit_editor()
                return
            reveal = REVEALS[slot]
            local = frame - (SWEEP_START + slot * STEP_FRAMES)
            if local == 0:
                aim(6.0, 0.0)
                console("AuroraSky.SetReveal %.3f" % reveal)
                console("AuroraSky.Status")
                log("reveal -> %.2f" % reveal)
            elif local == 15:
                console("HighResShot 1280x720")
                log("截图 reveal=%.2f" % reveal)
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("造型探针已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    warn("keep-alive 失败: %s" % traceback.format_exc())

unreal.register_slate_post_tick_callback(on_tick)
