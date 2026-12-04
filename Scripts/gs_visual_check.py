"""视觉验证：在编辑器视口里临时摆一个「小白人 + 刀」，播 GhostSamurai 的招式并截图。

比 PIE 截图可靠：HighResShot 在编辑器视口上一直是好的。
**不保存关卡**，退出即丢弃。

用法：
  UnrealEditor.exe <project>.uproject -ExecutePythonScript="<本文件>"
"""

import os
import traceback

import unreal

TAG = "[GS-VIS]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
MANNY_MESH = "/Game/Characters/Mannequins/Meshes/SKM_Quinn_Simple"
ATTACK = "/Game/GhostSamurai_katana/Mannequin/Animation/Apose/Attack/Inplace/GhostSamurai_APose_Attack03_5_Inplace"
KATANA = "/Game/GhostSamurai_katana/GhostSamurai_katana/Weapon/Mesh/SM_Katana01"
SOCKET = "HandGrip_R"

SRC = unreal.Vector(0.0, -900.0, 400.0)
# 复用之前 PIE 里验证过能看全角色的机位：站在角色后方 3.5 m、稍高
CAM_LOC = unreal.Vector(0.0, -1250.0, 500.0)
CAM_ROT = unreal.Rotator(0.0, -10.0, 90.0)

# 想看的姿势时刻（秒）
TIMES = [0.30, 1.10, 1.90, 2.60]

_state = {"frame": 0, "mesh_actor": None, "katana": None, "done": False}


def log(msg):
    unreal.log("%s %s" % (TAG, msg))


def warn(msg):
    unreal.log_warning("%s %s" % (TAG, msg))


def load(path):
    a = unreal.EditorAssetLibrary.load_asset(path)
    if a is None:
        warn("加载失败 %s" % path)
    return a


def build():
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

    actor = eas.spawn_actor_from_class(unreal.SkeletalMeshActor, SRC, unreal.Rotator(0.0, 0.0, 0.0))
    comp = actor.skeletal_mesh_component
    comp.set_skeletal_mesh_asset(load(MANNY_MESH))
    comp.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
    comp.play_animation(load(ATTACK), False)
    _state["mesh_actor"] = actor

    katana = eas.spawn_actor_from_class(unreal.StaticMeshActor, SRC, unreal.Rotator(0.0, 0.0, 0.0))
    catana_asset = load(KATANA)
    kc = katana.static_mesh_component
    kc.set_mobility(unreal.ComponentMobility.MOVABLE)
    kc.set_static_mesh(catana_asset)
    kc.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    katana.attach_to_component(
        comp, SOCKET,
        unreal.AttachmentRule.SNAP_TO_TARGET,
        unreal.AttachmentRule.SNAP_TO_TARGET,
        unreal.AttachmentRule.SNAP_TO_TARGET,
        False)

    # 刀身长轴是哪一根？把它转到插槽的 +X（=手骨指向）
    bounds = catana_asset.get_bounds()
    e = bounds.box_extent
    ext = [(abs(e.x), "X"), (abs(e.y), "Y"), (abs(e.z), "Z")]
    ext.sort(reverse=True)
    longest = ext[0][1]
    log("SM_Katana01 包围盒 extent=(%.1f, %.1f, %.1f) 最长轴=%s" % (e.x, e.y, e.z, longest))

    # 插槽已经抄了 Manny 自带 HandGrip_R 的朝向，这里不再额外旋转
    rot = unreal.Rotator(0.0, 0.0, 0.0)
    katana.set_actor_relative_rotation(rot, False, False)
    log("刀相对插槽旋转 = %s" % rot)

    _state["katana"] = katana

    log("已放置: %s + %s，刀挂在 %s" % (actor.get_name(), katana.get_name(), SOCKET))
    tips = eas.get_all_level_actors()
    log("关卡 actor 数 = %d" % len(tips))


def aim_and_shoot(tag):
    try:
        unreal.EditorLevelLibrary.set_level_viewport_camera_info(CAM_LOC, CAM_ROT)
    except Exception:
        warn("设置视口相机失败: %s" % traceback.format_exc().splitlines()[-1])
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    unreal.SystemLibrary.execute_console_command(world, "HighResShot 1000x1000")
    log("截图 -> %s (t=%.2fs)" % (tag, tag))


def on_tick(delta_seconds):
    _state["frame"] += 1
    f = _state["frame"]
    try:
        if f == 30:
            les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
            log("load_level -> %s" % les.load_level(LEVEL_PATH))
        elif f == 90:
            build()
        elif f >= 130 and not _state["done"]:
            idx = (f - 130) // 60
            local = (f - 130) % 60
            if idx < len(TIMES):
                if local == 0:
                    comp = _state["mesh_actor"].skeletal_mesh_component
                    comp.set_position(TIMES[idx], False)
                    log("姿势 t=%.2fs" % TIMES[idx])
                elif local == 25:
                    aim_and_shoot("%.2f" % TIMES[idx])
            else:
                _state["done"] = True
                log("结束，退出（不保存关卡）")
                unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("视觉验证脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    warn("keep-alive 失败")

unreal.register_slate_post_tick_callback(on_tick)
