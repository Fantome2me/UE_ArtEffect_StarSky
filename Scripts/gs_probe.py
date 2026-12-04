"""只读侦察：确认拷进来的素材能否加载、骨骼是否适配、以及可用的 Python API。"""

import traceback

import unreal

TAG = "[PROBE]"
_state = {"frame": 0}


def log(msg):
    unreal.log("%s %s" % (TAG, msg))


def warn(msg):
    unreal.log_warning("%s %s" % (TAG, msg))


PATHS = [
    "/Game/GhostSamurai_katana/Mannequin/Character/Mesh/UE4_Mannequin_Skeleton",
    "/Game/GhostSamurai_katana/Mannequin/Character/Mesh/SK_Mannequin",
    "/Game/GhostSamurai_katana/Mannequin/Animation/Apose/Attack/Inplace/GhostSamurai_APose_Attack03_5_Inplace",
    "/Game/GhostSamurai_katana/GhostSamurai_katana/Weapon/Mesh/SM_Katana01",
    "/Game/GhostSamurai_katana/GhostSamurai_katana/Weapon/Materials/Mat_Weapon",
]

MANNY_CANDIDATES = [
    "/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple",
    "/Game/Characters/Mannequins/Meshes/SKM_Quinn_Simple",
    "/Game/Characters/Mannequins/Meshes/SK_Mannequin",
]


def probe_assets():
    for p in PATHS + MANNY_CANDIDATES:
        try:
            a = unreal.EditorAssetLibrary.load_asset(p)
            if a is None:
                warn("加载失败: %s" % p)
                continue
            cls = a.get_class().get_name()
            extra = ""
            if isinstance(a, unreal.SkeletalMesh):
                sk = a.get_editor_property("skeleton")
                extra = " skeleton=%s" % (sk.get_path_name() if sk else "None")
            elif isinstance(a, unreal.Skeleton):
                bones = [str(b) for b in a.get_editor_property("bone_tree")]
                extra = " bones=%d" % len(bones)
            elif isinstance(a, unreal.AnimSequence):
                sk = a.get_editor_property("skeleton")
                extra = (" skeleton=%s frames=%s dur=%.3f"
                         % (sk.get_path_name() if sk else "None",
                            a.get_editor_property("number_of_sampled_frames"),
                            a.get_editor_property("sequence_length")))
            elif isinstance(a, unreal.StaticMesh):
                extra = " materials=%d" % len(a.get_editor_property("static_materials"))
            log("%s -> %s%s" % (p, cls, extra))
        except Exception:
            warn("探测 %s 失败: %s" % (p, traceback.format_exc().splitlines()[-1]))


def dump_bones(path):
    try:
        sk = unreal.EditorAssetLibrary.load_asset(path)
        if sk is None:
            warn("骨骼加载失败 %s" % path)
            return []
        bones = [str(b) for b in sk.get_editor_property("bone_tree")]
        log("%s 骨骼数 = %d" % (path, len(bones)))
        log("  前 40 个: %s" % ", ".join(bones[:40]))
        log("  后 15 个: %s" % ", ".join(bones[-15:]))
        return bones
    except Exception:
        warn("dump_bones 失败: %s" % traceback.format_exc().splitlines()[-1])
        return []


def probe_python_api():
    keys = ("IKRig", "IKRetarget", "Retarget", "SkeletalMeshEditor", "AnimationData",
            "AnimSequence", "Skeleton", "AnimationLibrary", "AnimationBlueprint")
    found = sorted(n for n in dir(unreal) if any(k in n for k in keys))
    log("unreal 里相关名字 (%d): %s" % (len(found), ", ".join(found)))

    try:
        sub = unreal.get_editor_subsystem(unreal.SkeletalMeshEditorSubsystem)
        methods = sorted(m for m in dir(sub) if not m.startswith("_"))
        sock = [m for m in methods if "socket" in m.lower()]
        log("SkeletalMeshEditorSubsystem socket 相关: %s" % (sock if sock else "<无>"))
    except Exception:
        warn("SkeletalMeshEditorSubsystem 不可用: %s" % traceback.format_exc().splitlines()[-1])


def probe_character():
    try:
        bp = unreal.EditorAssetLibrary.load_asset("/Game/ThirdPerson/Blueprints/BP_ThirdPersonCharacter")
        if bp is None:
            warn("BP_ThirdPersonCharacter 加载失败")
            return
        cdo = unreal.get_default_object(bp.generated_class())
        mesh = cdo.get_editor_property("mesh")
        log("角色网格 = %s | skeleton = %s | anim_class = %s"
            % (mesh.get_editor_property("skeletal_mesh_asset"),
               mesh.get_editor_property("skeletal_mesh_asset").get_editor_property("skeleton")
               if mesh.get_editor_property("skeletal_mesh_asset") else "None",
               mesh.get_editor_property("anim_class")))
        comps = cdo.get_components_by_class(unreal.SkeletalMeshComponent)
        log("SkeletalMeshComponent 数 = %d" % len(comps))
    except Exception:
        warn("角色探测失败: %s" % traceback.format_exc())


def on_tick(delta_seconds):
    _state["frame"] += 1
    f = _state["frame"]
    try:
        if f == 90:
            probe_python_api()
            probe_assets()
            probe_character()
            a = dump_bones("/Game/GhostSamurai_katana/Mannequin/Character/Mesh/UE4_Mannequin_Skeleton")
            b = dump_bones("/Game/Characters/Mannequins/Meshes/SK_Mannequin")
            if a and b:
                only_src = [x for x in a if x not in b]
                only_dst = [x for x in b if x not in a]
                log("源独有 %d: %s" % (len(only_src), ", ".join(only_src[:20])))
                log("目标独有 %d: %s" % (len(only_dst), ", ".join(only_dst[:20])))
        elif f == 200:
            log("结束，退出")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("侦察脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    warn("keep-alive 失败")

unreal.register_slate_post_tick_callback(on_tick)
