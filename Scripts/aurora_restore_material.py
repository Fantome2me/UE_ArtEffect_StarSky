"""把 M_AuroraSky 恢复成「单 cube 直连」的可用状态。

这次功能改造把材质改成了双 cube + 掩码混合，但掩码数值行为未验证通过，
会让编辑器里的天空变白（默认天空 cube 未绑定 → 采样到白色）。
这个脚本把连线恢复成：

    CameraVector → TextureSample(AuroraSkyCube) → Multiply(×SkyIntensity) → Emissive

新增的参数节点（DefaultSkyCube / StarReveal / StarRevealSoftness /
SkyCamForward / SkyCamRight）和掩码节点都保留在图里，只是**不参与最终着色**，
方便后续继续调试。
"""

import traceback

import unreal

TAG = "[RESTORE]"
MAT_PATH = "/Game/ArtEffect/StarSky/M_AuroraSky"
_state = {"f": 0, "done": False}
mel = unreal.MaterialEditingLibrary


def log(m):
    unreal.log("%s %s" % (TAG, m))


def warn(m):
    unreal.log_warning("%s %s" % (TAG, m))


def by_desc(material, desc):
    for e in mel.get_material_expressions(material):
        try:
            if e.get_editor_property("desc") == desc:
                return e
        except Exception:
            continue
    return None


def by_param(material, cls_name, param_name):
    for e in mel.get_material_expressions(material):
        if e.get_class().get_name() != cls_name:
            continue
        try:
            if e.get_editor_property("parameter_name") == param_name:
                return e
        except Exception:
            continue
    return None


def restore():
    material = unreal.EditorAssetLibrary.load_asset(MAT_PATH)
    if material is None:
        warn("加载材质失败")
        return False

    star_cube = by_param(material, "MaterialExpressionTextureSampleParameterCube", "AuroraSkyCube")
    intensity = by_param(material, "MaterialExpressionScalarParameter", "SkyIntensity")
    multiply = by_desc(material, "StarSky_MulIntensity")
    if multiply is None:
        for e in mel.get_material_expressions(material):
            if e.get_class().get_name() == "MaterialExpressionMultiply":
                multiply = e
                break
    if star_cube is None or intensity is None or multiply is None:
        warn("基础节点缺失")
        return False

    try:
        mel.connect_material_expressions(star_cube, "", multiply, "A")
        log("AuroraSkyCube -> Multiply.A")
    except Exception:
        warn("连 AuroraSkyCube 失败: %s" % traceback.format_exc())

    try:
        mel.connect_material_expressions(intensity, "", multiply, "B")
        log("SkyIntensity -> Multiply.B")
    except Exception:
        warn("连 SkyIntensity 失败: %s" % traceback.format_exc())

    try:
        mel.connect_material_property(multiply, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
        log("Multiply -> Emissive")
    except Exception:
        warn("连 Emissive 失败: %s" % traceback.format_exc())

    try:
        mel.recompile_material(material)
        log("recompile OK")
    except Exception:
        warn("recompile 失败: %s" % traceback.format_exc())

    saved = unreal.EditorAssetLibrary.save_asset(MAT_PATH, False)
    log("save_asset -> %s" % saved)
    return saved


def on_tick(dt):
    _state["f"] += 1
    if _state["f"] == 20 and not _state["done"]:
        _state["done"] = True
        try:
            ok = restore()
        except Exception:
            warn("restore 异常: %s" % traceback.format_exc())
            ok = False
        log("结果 = %s，退出" % ok)
        unreal.SystemLibrary.quit_editor()


log("恢复脚本已加载")
unreal.EditorPythonScripting.set_keep_python_script_alive(True)
unreal.register_slate_post_tick_callback(on_tick)
