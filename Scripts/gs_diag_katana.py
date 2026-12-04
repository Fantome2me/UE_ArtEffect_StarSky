"""诊断刀的绑定：打印包围盒原点 / 插槽变换 / 刀的世界变换，并拍手部特写。

用法：
  UnrealEditor.exe <project>.uproject -ExecutePythonScript="<本文件>"
"""

import traceback

import unreal

TAG = "[GS-DIAG]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
MANNY_MESH = "/Game/Characters/Mannequins/Meshes/SKM_Quinn_Simple"
ATTACK = "/Game/GhostSamurai_katana/Mannequin/Animation/Apose/Attack/Inplace/GhostSamurai_APose_Attack03_5_Inplace"
KATANA = "/Game/GhostSamurai_katana/GhostSamurai_katana/Weapon/Mesh/SM_Katana01"
SOCKET = "KatanaSocket"

SRC = unreal.Vector(0.0, -900.0, 400.0)
TIMES = [0.30, 1.60]

_state = {"frame": 0, "comp": None, "katana": None, "done": False}


def log(msg):
    unreal.log("%s %s" % (TAG, msg))


def warn(msg):
    unreal.log_warning("%s %s" % (TAG, msg))


def load(p):
    a = unreal.EditorAssetLibrary.load_asset(p)
    if a is None:
        warn("加载失败 %s" % p)
    return a


def v(fv):
    return "(%.1f, %.1f, %.1f)" % (fv.x, fv.y, fv.z)


def build():
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    actor = eas.spawn_actor_from_class(unreal.SkeletalMeshActor, SRC, unreal.Rotator(0.0, 0.0, 0.0))
    comp = actor.skeletal_mesh_component
    comp.set_skeletal_mesh_asset(load(MANNY_MESH))
    comp.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
    comp.play_animation(load(ATTACK), False)
    _state["comp"] = comp

    katana_asset = load(KATANA)
    b = katana_asset.get_bounds()
    log("刀包围盒: origin=%s extent=%s" % (v(b.origin), v(b.box_extent)))
    log("刀包围盒: box_positive=%s" % (v(b.box_positive) if hasattr(b, "box_positive") else "n/a"))

    katana = eas.spawn_actor_from_class(unreal.StaticMeshActor, SRC, unreal.Rotator(0.0, 0.0, 0.0))
    kc = katana.static_mesh_component
    kc.set_mobility(unreal.ComponentMobility.MOVABLE)
    kc.set_static_mesh(katana_asset)
    kc.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    katana.attach_to_component(
        comp, SOCKET,
        unreal.AttachmentRule.SNAP_TO_TARGET,
        unreal.AttachmentRule.SNAP_TO_TARGET,
        unreal.AttachmentRule.SNAP_TO_TARGET,
        False)
    _state["katana"] = katana
    log("刀已挂到 %s（相对旋转 = %s）" % (SOCKET, katana.get_actor_rotation()))


def report(sock_world):
    comp = _state["comp"]
    katana = _state["katana"]
    log("hand_r 世界位置 = %s" % v(comp.get_socket_location("hand_r")))
    log("%s 世界位置 = %s" % (SOCKET, v(sock_world)))
    log("刀 actor 世界位置 = %s  旋转 = %s" % (v(katana.get_actor_location()), katana.get_actor_rotation()))
    # 刀组件自己的包围盒（含旋转后的世界包围）
    origin, extent = katana.static_mesh_component.get_local_bounds().origin, katana.static_mesh_component.get_local_bounds().box_extent
    log("刀组件 local bounds: origin=%s extent=%s" % (v(origin), v(extent)))
    d = katana.get_actor_location() - sock_world
    log(">>> 刀原点相对插槽的偏移 = %s" % v(d))


def closeup(target, mode):
    """把相机放到手边拍特写；mode=wide 时退远一点看全身。"""
    if mode == "close":
        offset = unreal.Vector(0.0, -110.0, 40.0)
    else:
        offset = unreal.Vector(-40.0, -330.0, 110.0)
    cam_loc = target + offset
    rot = unreal.MathLibrary.find_look_at_rotation(cam_loc, target)
    try:
        unreal.EditorLevelLibrary.set_level_viewport_camera_info(cam_loc, rot)
    except Exception:
        warn("相机设置失败")
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    unreal.SystemLibrary.execute_console_command(world, "HighResShot 900x900")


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
            idx = (f - 130) // 90
            local = (f - 130) % 90
            if idx < len(TIMES):
                comp = _state["comp"]
                if local == 0:
                    comp.set_position(TIMES[idx], False)
                    log("=== 姿势 t=%.2fs ===" % TIMES[idx])
                elif local == 20:
                    sock = comp.get_socket_location(SOCKET)
                    report(sock)
                elif local == 35:
                    closeup(comp.get_socket_location(SOCKET), "close")
                elif local == 60:
                    closeup(_state["katana"].get_actor_location() + unreal.Vector(0, 0, 20), "wide")
            else:
                _state["done"] = True
                log("结束，退出（不保存）")
                unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("诊断脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    warn("keep-alive 失败")

unreal.register_slate_post_tick_callback(on_tick)
