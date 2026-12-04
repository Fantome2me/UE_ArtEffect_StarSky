"""刀身朝向 A/B 对照：同一姿势下分别用 0° 和 yaw 180° 拍两张。

相机从角色背后看（和第三人称视角一致），方便判断刀在角色的左还是右。
"""

import traceback

import unreal

TAG = "[GS-AB]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
MANNY_MESH = "/Game/Characters/Mannequins/Meshes/SKM_Quinn_Simple"
ATTACK = "/Game/GhostSamurai_katana/Mannequin/Animation/Apose/Attack/Inplace/GhostSamurai_APose_Attack03_5_Inplace"
KATANA = "/Game/GhostSamurai_katana/GhostSamurai_katana/Weapon/Mesh/SM_Katana01"
SOCKET = "HandGrip_R"
POSE_T = 1.10

SRC = unreal.Vector(0.0, -900.0, 400.0)

VARIANTS = [
    ("A_yaw0_p90", unreal.Rotator(0.0, 90.0, 0.0)),
    ("B_yaw0_pm90", unreal.Rotator(0.0, -90.0, 0.0)),
    ("C_yawm90_p90", unreal.Rotator(0.0, 90.0, -90.0)),
    ("D_yawm90_pm90", unreal.Rotator(0.0, -90.0, -90.0)),
]

_state = {"frame": 0, "comp": None, "katana": None, "done": False, "idx": 0}


def log(m):
    unreal.log("%s %s" % (TAG, m))


def warn(m):
    unreal.log_warning("%s %s" % (TAG, m))


def load(p):
    return unreal.EditorAssetLibrary.load_asset(p)


def build():
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    actor = eas.spawn_actor_from_class(unreal.SkeletalMeshActor, SRC, unreal.Rotator(0.0, 0.0, 0.0))
    comp = actor.skeletal_mesh_component
    comp.set_skeletal_mesh_asset(load(MANNY_MESH))
    comp.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
    comp.play_animation(load(ATTACK), False)
    comp.set_position(POSE_T, False)
    _state["comp"] = comp

    k = eas.spawn_actor_from_class(unreal.StaticMeshActor, SRC, unreal.Rotator(0.0, 0.0, 0.0))
    kc = k.static_mesh_component
    kc.set_mobility(unreal.ComponentMobility.MOVABLE)
    kc.set_static_mesh(load(KATANA))
    kc.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    k.attach_to_component(comp, SOCKET,
                          unreal.AttachmentRule.SNAP_TO_TARGET,
                          unreal.AttachmentRule.SNAP_TO_TARGET,
                          unreal.AttachmentRule.SNAP_TO_TARGET, False)
    _state["katana"] = k
    log("刀已挂到 %s" % SOCKET)


def shoot(tag):
    comp = _state["comp"]
    target = comp.get_socket_location(SOCKET)
    # 站在角色正后方 3.2 m、略高，和第三人称视角接近
    cam = target + unreal.Vector(0.0, -320.0, 90.0)
    rot = unreal.MathLibrary.find_look_at_rotation(cam, target)
    try:
        unreal.EditorLevelLibrary.set_level_viewport_camera_info(cam, rot)
    except Exception:
        warn("相机失败")
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    unreal.SystemLibrary.execute_console_command(world, "HighResShot 900x900")
    log("截图 %s" % tag)


def on_tick(dt):
    _state["frame"] += 1
    f = _state["frame"]
    try:
        if f == 30:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(LEVEL_PATH)
        elif f == 90:
            build()
        elif f >= 140 and not _state["done"]:
            idx = (f - 140) // 70
            local = (f - 140) % 70
            if idx < len(VARIANTS):
                tag, rot = VARIANTS[idx]
                if local == 0:
                    _state["katana"].set_actor_relative_rotation(rot, False, False)
                    log("变体 %s rot=%s" % (tag, rot))
                elif local == 20:
                    shoot(tag)
            else:
                _state["done"] = True
                log("结束，退出（不保存）")
                unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("A/B 脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    pass
unreal.register_slate_post_tick_callback(on_tick)
