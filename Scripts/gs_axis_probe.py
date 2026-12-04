"""精确测刀身方向：把刀的长轴换算到角色局部空间，找"正前"对应的 yaw。

刀身长轴是网格本地 +Y，所以 世界方向 = 相对旋转.RotateVector((0,1,0))。
再和角色网格的 forward/right/up 做点积，就知道它朝哪。
"""

import traceback

import unreal

TAG = "[AXIS]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
MANNY_MESH = "/Game/Characters/Mannequins/Meshes/SKM_Quinn_Simple"
ATTACK = "/Game/GhostSamurai_katana/Mannequin/Animation/Apose/Attack/Inplace/GhostSamurai_APose_Attack03_5_Inplace"
KATANA = "/Game/GhostSamurai_katana/GhostSamurai_katana/Weapon/Mesh/SM_Katana01"
SOCKET = "HandGrip_R"
SRC = unreal.Vector(0.0, -900.0, 400.0)

_state = {"frame": 0, "comp": None, "k": None, "done": False}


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
    comp.set_position(1.10, False)
    _state["comp"] = comp

    k = eas.spawn_actor_from_class(unreal.StaticMeshActor, SRC, unreal.Rotator(0.0, 0.0, 0.0))
    kc = k.static_mesh_component
    kc.set_mobility(unreal.ComponentMobility.MOVABLE)
    kc.set_static_mesh(load(KATANA))
    kc.set_collision_profile_name("NoCollision")
    k.attach_to_component(comp, SOCKET,
                          unreal.AttachmentRule.SNAP_TO_TARGET,
                          unreal.AttachmentRule.SNAP_TO_TARGET,
                          unreal.AttachmentRule.SNAP_TO_TARGET, False)
    _state["k"] = k


def probe():
    comp = _state["comp"]
    k = _state["k"]
    fwd = comp.get_forward_vector()
    rgt = comp.get_right_vector()
    up = comp.get_up_vector()
    log("角色 forward=%s right=%s up=%s" % (fwd, rgt, up))

    for yaw in (0.0, 90.0, 180.0, 270.0):
        rot = unreal.Rotator(0.0, 0.0, yaw)      # (roll, pitch, yaw)
        k.set_actor_relative_rotation(rot, False, False)
        world = k.get_actor_rotation()
        # 刀身长轴 = 网格本地 +Y
        d = unreal.MathLibrary.get_right_vector(world)   # rotator 的 Y 轴 = 刀身长轴
        dot = lambda v: d.x * v.x + d.y * v.y + d.z * v.z
        log("yaw=%5.0f 刀身方向=(%.2f, %.2f, %.2f) | fwd=%.2f right=%.2f up=%.2f"
            % (yaw, d.x, d.y, d.z, dot(fwd), dot(rgt), dot(up)))


def on_tick(dt):
    _state["frame"] += 1
    f = _state["frame"]
    try:
        if f == 30:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(LEVEL_PATH)
        elif f == 90:
            build()
        elif f == 150:
            probe()
        elif f == 200 and not _state["done"]:
            _state["done"] = True
            log("结束，退出")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("轴向测量脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    pass
unreal.register_slate_post_tick_callback(on_tick)
