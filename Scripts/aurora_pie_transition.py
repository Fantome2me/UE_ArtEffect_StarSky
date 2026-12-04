"""PIE 端到端验证：「UE 默认天空 → 星空」的 5 秒擦除过渡。

做四件事：
  1. 打开 Lvl_ThirdPerson，进 PIE
  2. 等「默认天空捕获」完成（~20 帧），截一张默认天空
  3. 触发过渡（注入一次真实的 R 按键事件，和玩家按键同一条代码路径）
  4. 在 5 秒里按时间点连续截图，最后再截一张收尾图

状态一律读 C++ 日志（AuroraSky.Status），因为 Python 拿不到 WorldSubsystem。
过渡参数可以从 Scripts/tuning.json 覆盖，不必重编 C++。

用法：
  UnrealEditor.exe <project>.uproject -ExecutePythonScript="<本文件>"
"""

import json
import os
import traceback

import unreal

TAG = "[PIE-WIPE]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
SHOT_DIR = os.path.join(unreal.Paths.project_saved_dir(), "Screenshots", "WindowsEditor")
TUNING_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tuning.json")

# BeginPlay 之后等多少帧再触发（默认天空捕获大约要 20 帧）
TRIGGER_FRAME = 220

# 触发时的相机朝向（可从 tuning.json 的 aim_yaw 覆盖，
# 用来验证「擦除中心跟随按 R 那一刻的相机方位」）
AIM_YAW = 0.0

_state = {"frame": 0, "t": 0.0, "started": False, "done": False, "shot_idx": 0}
_cap = {"actor": None, "rt": None}
_pending = []          # [(time, label, pitch, yaw)]


def log(msg):
    unreal.log("%s %s" % (TAG, msg))


def warn(msg):
    unreal.log_warning("%s %s" % (TAG, msg))


def apply_tuning():
    """在 BeginPlay 之前改穹顶上的过渡参数 —— PIE 会复制编辑器世界，所以不用存盘。

    这样调 Default 侧的亮度/节奏就不必重编 C++。
    """
    global AIM_YAW
    if not os.path.isfile(TUNING_PATH):
        return
    try:
        # utf-8-sig：带不带 BOM 都能读（PowerShell 写的 UTF8 默认带 BOM）
        with open(TUNING_PATH, "r", encoding="utf-8-sig") as fh:
            tuning = json.load(fh)
    except Exception:
        warn("读 tuning.json 失败: %s" % traceback.format_exc())
        return

    AIM_YAW = float(tuning.pop("aim_yaw", AIM_YAW))

    mapping = {
        "sun": "default_sun_intensity",
        "sky_scale": "default_sky_scale",
        "skylight": "default_sky_light_intensity",
        "focus_ratio": "sweep_focus_ratio",
        "focus_angle": "sweep_focus_angle",
        "decay_power": "sweep_decay_power",
        "soft_angle": "reveal_soft_angle",
        "duration": "duration",
        "lower_hemi": "default_lower_hemisphere_color",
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
                if key not in tuning:
                    continue
                value = tuning[key]
                if key == "lower_hemi":
                    value = unreal.LinearColor(*value)
                trans.set_editor_property(prop, value)
            settings.set_editor_property("transition", trans)
            actor.set_editor_property("sky_settings", settings)
            log("已应用 tuning: %s (aim_yaw=%.1f)" % (json.dumps(tuning, ensure_ascii=False), AIM_YAW))
            return
        warn("找不到 AuroraSkyDome，tuning 未应用")
    except Exception:
        warn("应用 tuning 失败: %s" % traceback.format_exc())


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
    """把 PIE 视角摆好：先把 pawn 挪到能看见天空的位置，再设 control rotation。"""
    world = game_world()
    if world is None:
        return
    try:
        pc = unreal.GameplayStatics.get_player_controller(world, 0)
        if pc is None:
            warn("拿不到 PlayerController")
            return
        pawn = unreal.GameplayStatics.get_player_pawn(world, 0)
        if pawn is not None:
            pawn.set_actor_location(unreal.Vector(0.0, -900.0, 400.0), False, False)
        pc.set_control_rotation(unreal.Rotator(0.0, pitch, yaw))
        log("视角 -> pitch=%.1f yaw=%.1f" % (pitch, yaw))
    except Exception:
        warn("aim 失败: %s" % traceback.format_exc())


def shoot(label):
    """用 SceneCapture2D 抓 PIE 画面并导出 PNG。

    不用 HighResShot：它抓的是「当前有焦点的视口」，脚本跑起来时经常是编辑器视口，
    于是拿到的是一张关卡总览而不是玩家视角。
    """
    world = game_world()
    if world is None:
        return
    try:
        if _cap["actor"] is None:
            rt = unreal.RenderingLibrary.create_render_target2d(world, 1280, 720)
            spawned = unreal.GameplayStatics.begin_spawn_actor_from_class(
                world, unreal.SceneCapture2D, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
            actor = unreal.GameplayStatics.finish_spawning_actor(
                spawned, unreal.Transform(unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0)))
            comp = actor.capture_component2d
            comp.texture_target = rt
            comp.capture_source = unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR
            comp.fov_angle = 90.0
            comp.b_capture_every_frame = False
            comp.show_flag_settings = []
            _cap["actor"] = actor
            _cap["rt"] = rt

        pc = unreal.GameplayStatics.get_player_controller(world, 0)
        cam = pc.player_camera_manager if pc else None
        if cam is None:
            warn("没有 PlayerCameraManager，抓不到画面")
            return

        actor = _cap["actor"]
        actor.set_actor_location(cam.get_camera_location(), False, False)
        actor.set_actor_rotation(cam.get_camera_rotation(), False)
        actor.capture_component2d.capture_scene()

        _state["shot_idx"] += 1
        name = "pie_%02d_%s" % (_state["shot_idx"], label.replace(" ", "_").replace("=", "-"))
        unreal.RenderingLibrary.export_render_target(
            world, _cap["rt"], os.path.join(SHOT_DIR), name)
        log("截图 #%d (%s) @ t=%.2fs" % (_state["shot_idx"], label, _state["t"]))
    except Exception:
        warn("截图失败: %s" % traceback.format_exc())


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
            les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
            les.editor_request_begin_play()
            log("已请求 BeginPlay")
        elif frame == 130:
            aim(6.0, AIM_YAW)
        elif frame == TRIGGER_FRAME and not _state["started"]:
            aim(6.0, AIM_YAW)
            console("AuroraSky.Status")
            # 注入一次真实按键事件，走 InputKey -> WasInputKeyJustPressed 那条链路
            console("AuroraSky.InjectR")
            _state["started"] = True
            _state["t"] = 0.0
            log("已触发过渡（InjectR）")
            _pending.extend([
                (0.40, "t=0.4 出刀", 6.0, AIM_YAW),
                (1.60, "t=1.6 挥砍中", 6.0, AIM_YAW),
                (2.95, "t=2.95 招式末尾/天空启动", 6.0, AIM_YAW),
                (4.30, "t=4.3 天空展开", 6.0, AIM_YAW),
                (6.30, "t=6.3 天空将满", 6.0, AIM_YAW),
                (8.40, "t=8.4 完成", 6.0, AIM_YAW),
            ])
            return

        if not _state["started"]:
            return

        _state["t"] += delta_seconds

        while _pending and _state["t"] >= _pending[0][0]:
            _, label, pitch, yaw = _pending.pop(0)
            aim(pitch, yaw)
            console("AuroraSky.Status")
            shoot(label)

        if not _pending and not _state["done"] and _state["t"] > 10.0:
            _state["done"] = True
            log("验证结束，退出编辑器")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("PIE 验证脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    warn("keep-alive 失败: %s" % traceback.format_exc())

unreal.register_slate_post_tick_callback(on_tick)
