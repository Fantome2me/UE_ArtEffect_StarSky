"""把 GhostSamurai 的刀与招式接到星空工程的小白人身上（一次性落地脚本）。

做四件事：
  1. 在角色骨骼网格的 hand_r 上加插槽 KatanaSocket（同时写进骨架）
  2. 让 UE5 Manny 骨架兼容 UE4 Mannequin 骨架（否则动画播不了）
  3. 给动画设「重定向源网格」= UE4 SK_Mannequin（引擎据此换算骨骼空间）
  4. 保存这三个资产
"""

import traceback

import unreal

TAG = "[GS-SETUP]"
_state = {"frame": 0, "done": False}

MANNY_MESH = "/Game/Characters/Mannequins/Meshes/SKM_Quinn_Simple"
MANNY_SKEL = "/Game/Characters/Mannequins/Meshes/SK_Mannequin"
UE4_SKEL = "/Game/GhostSamurai_katana/Mannequin/Character/Mesh/UE4_Mannequin_Skeleton"
UE4_MESH = "/Game/GhostSamurai_katana/Mannequin/Character/Mesh/SK_Mannequin"
ATTACK = "/Game/GhostSamurai_katana/Mannequin/Animation/Apose/Attack/Inplace/GhostSamurai_APose_Attack03_5_Inplace"

SOCKET_NAME = "KatanaSocket"
SOCKET_BONE = "hand_r"


def log(msg):
    unreal.log("%s %s" % (TAG, msg))


def warn(msg):
    unreal.log_warning("%s %s" % (TAG, msg))


def load(path):
    a = unreal.EditorAssetLibrary.load_asset(path)
    if a is None:
        warn("加载失败: %s" % path)
    return a


def setup():
    utils = unreal.AuroraSkyEditorUtils

    mesh = load(MANNY_MESH)
    skel_manny = load(MANNY_SKEL)
    skel_ue4 = load(UE4_SKEL)
    mesh_ue4 = load(UE4_MESH)
    anim = load(ATTACK)
    if not all([mesh, skel_manny, skel_ue4, mesh_ue4, anim]):
        return

    # 1) 插槽
    ok = utils.add_socket_to_mesh(
        mesh, SOCKET_NAME, SOCKET_BONE,
        unreal.Vector(0.0, 0.0, 0.0), unreal.Rotator(0.0, 0.0, 0.0), 1.0)
    log("add_socket -> %s" % ok)
    log("现有插槽: %s" % ", ".join(utils.list_sockets(mesh)))

    # 2) 骨架兼容
    ok = utils.make_skeletons_compatible(skel_manny, skel_ue4)
    log("make_compatible -> %s" % ok)

    # 3) 重定向源
    ok = utils.set_anim_retarget_source(anim, mesh_ue4)
    log("set_retarget_source -> %s" % ok)

    # 4) 保存
    for a in (mesh, skel_manny, anim):
        saved = unreal.EditorAssetLibrary.save_loaded_asset(a, False)
        log("save %s -> %s" % (a.get_name(), saved))

    # 报告
    log("动画: 时长=%.3fs 帧数=%d 帧率=%.1f fps"
        % (anim.get_editor_property("sequence_length"),
           anim.get_editor_property("number_of_sampled_frames"),
           utils.get_anim_frame_rate(anim)))

    bones_ue4 = set(utils.list_bones(skel_ue4))
    bones_manny = set(utils.list_bones(skel_manny))
    both = bones_ue4 & bones_manny
    log("骨骼交集 %d / 源 %d / 目标 %d" % (len(both), len(bones_ue4), len(bones_manny)))
    log("源有目标没有的: %s" % ", ".join(sorted(bones_ue4 - bones_manny)))


def on_tick(delta_seconds):
    _state["frame"] += 1
    f = _state["frame"]
    try:
        if f == 60:
            setup()
        elif f == 140 and not _state["done"]:
            _state["done"] = True
            log("结束，退出")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("落地脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    warn("keep-alive 失败")

unreal.register_slate_post_tick_callback(on_tick)
