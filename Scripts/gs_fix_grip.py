"""对比两种握刀基准，选定后写回 KatanaSocket。

A 方案：KatanaSocket 的变换直接抄 Manny 自带的 HandGrip_R（它是给握持道具用的）
B 方案：在 A 的基础上再把刀身（本地 +Y）绕 yaw 转 ±90 对齐手骨 +X
"""

import traceback

import unreal

TAG = "[GS-FIX]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
MANNY_MESH = "/Game/Characters/Mannequins/Meshes/SKM_Quinn_Simple"
ATTACK = "/Game/GhostSamurai_katana/Mannequin/Animation/Apose/Attack/Inplace/GhostSamurai_APose_Attack03_5_Inplace"
KATANA = "/Game/GhostSamurai_katana/GhostSamurai_katana/Weapon/Mesh/SM_Katana01"

SRC = unreal.Vector(0.0, -900.0, 400.0)
POSE_T = 1.60

_state = {"frame": 0, "comp": None, "katana": None, "done": False, "grip": None}


def log(msg):
    unreal.log("%s %s" % (TAG, msg))


def warn(msg):
    unreal.log_warning("%s %s" % (TAG, msg))


def load(p):
    return unreal.EditorAssetLibrary.load_asset(p)


def v3(fv):
    return "(%.2f, %.2f, %.2f)" % (fv.x, fv.y, fv.z)


def build():
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    mesh = load(MANNY_MESH)

    # 1) 读出 Manny 自带手部握持插槽的变换
    utils = unreal.AuroraSkyEditorUtils
    log("现有插槽: %s" % ", ".join(utils.list_sockets(mesh)))

    # 1) / 2) 把 KatanaSocket 的变换抄成 Manny 自带 HandGrip_R 的
    ok = utils.copy_socket_transform(mesh, "HandGrip_R", "KatanaSocket")
    log("copy_socket_transform -> %s" % ok)
    for a in (mesh, mesh.get_editor_property("skeleton")):
        log("save %s -> %s" % (a.get_name(), unreal.EditorAssetLibrary.save_loaded_asset(a, False)))

    # 3) 摆角色
    actor = eas.spawn_actor_from_class(unreal.SkeletalMeshActor, SRC, unreal.Rotator(0.0, 0.0, 0.0))
    comp = actor.skeletal_mesh_component
    comp.set_skeletal_mesh_asset(mesh)
    comp.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
    comp.play_animation(load(ATTACK), False)
    comp.set_position(POSE_T, False)
    _state["comp"] = comp

    # 4) 两把刀：A 不额外转，B 额外 yaw -90
    katana_asset = load(KATANA)
    out = []
    for tag, extra in (("A_grip", unreal.Rotator(0.0, 0.0, 0.0)),
                       ("B_grip_yaw90", unreal.Rotator(0.0, 0.0, -90.0))):
        k = eas.spawn_actor_from_class(unreal.StaticMeshActor, SRC, unreal.Rotator(0.0, 0.0, 0.0))
        kc = k.static_mesh_component
        kc.set_mobility(unreal.ComponentMobility.MOVABLE)
        kc.set_static_mesh(katana_asset)
        kc.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
        k.attach_to_component(comp, "KatanaSocket",
                              unreal.AttachmentRule.SNAP_TO_TARGET,
                              unreal.AttachmentRule.SNAP_TO_TARGET,
                              unreal.AttachmentRule.SNAP_TO_TARGET, False)
        k.set_actor_relative_rotation(extra, False, False)
        k.set_actor_label(tag)
        if _state["katana"] is None:
            _state["katana"] = k
        out.append((tag, k, extra))
    _state["both"] = out
    log("已放两把刀做对比")


def shoot(tag, offset):
    comp = _state["comp"]
    target = comp.get_socket_location("KatanaSocket")
    cam = target + offset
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
        elif f == 150:
            shoot("pose", unreal.Vector(-30.0, -300.0, 100.0))
        elif f == 220:
            # 只留 A 方案，拍特写
            for tag, k, extra in _state["both"]:
                if tag != "A_grip":
                    k.destroy_actor()
            shoot("A_closeup", unreal.Vector(-60.0, -150.0, 50.0))
        elif f == 290 and not _state["done"]:
            _state["done"] = True
            log("结束，退出（不保存）")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("对比脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    pass
unreal.register_slate_post_tick_callback(on_tick)
