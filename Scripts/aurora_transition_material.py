"""M_AuroraSky 改造 v4：世界方位角擦除（路线 B）。

不再依赖屏幕坐标（ScreenPosition 在 bIsSky 材质里实测不可用，
相机点积方案也未能收敛）。改用**世界方位角**：

    h = normalize(CameraVectorWS.xy)        // 视线的水平分量（UE 世界 Z 向上）
    c = normalize(StarCenterDir.xy)         // 擦除中心方位（进 Play 时由相机朝向给出）
    d = acos(clamp(dot(h,c), -1, 1)) / PI   // 0=中心方位, 1=正对面

    StarMask = 1 - smoothstep(Reveal - Softness, Reveal, d)
    Sky      = lerp(DefaultSkyCube, AuroraSkyCube, StarMask) * SkyIntensity

视觉上：一条竖缝从中心方位向两侧展开，最终包住整个天空 —— 展开区域固定在世界里。

PROBE=True 时只把 d 接到 Emissive 并显式重编译，用来确认 d 的分布是否正确；
PROBE=False 时接成完整的双 cube 混合。

用法：
  UnrealEditor.exe <project>.uproject -ExecutePythonScript="<本文件>"
"""

import traceback

import unreal

TAG = "[MAT4]"
MAT_PATH = "/Game/ArtEffect/StarSky/M_AuroraSky"

# ★ 调试开关：先量 d，再上混合
PROBE = True

_state = {"f": 0, "done": False}
mel = unreal.MaterialEditingLibrary


def log(m):
    unreal.log("%s %s" % (TAG, m))


def warn(m):
    unreal.log_warning("%s %s" % (TAG, m))


def all_exprs(material):
    return list(mel.get_material_expressions(material))


def by_desc(material, desc):
    for e in all_exprs(material):
        try:
            if e.get_editor_property("desc") == desc:
                return e
        except Exception:
            continue
    return None


def by_param(material, cls_name, param_name):
    for e in all_exprs(material):
        if e.get_class().get_name() != cls_name:
            continue
        try:
            if e.get_editor_property("parameter_name") == param_name:
                return e
        except Exception:
            continue
    return None


def get_or_make(material, cls_name, desc, x, y):
    found = by_desc(material, desc)
    if found is not None:
        return found
    cls = getattr(unreal, cls_name, None)
    if cls is None:
        warn("没有表达式类 %s" % cls_name)
        return None
    node = mel.create_material_expression(material, cls, x, y)
    try:
        node.set_editor_property("desc", desc)
    except Exception:
        pass
    return node


def link_any(src, dst, names, label):
    if src is None or dst is None:
        warn("  link 跳过（节点缺失）: %s" % label)
        return False
    for n in names:
        try:
            if mel.connect_material_expressions(src, "", dst, n):
                log("  link OK   %-38s ('%s')" % (label, n))
                return True
        except Exception:
            pass
    warn("  link FAIL %-38s 候选=%s" % (label, names))
    return False


def set_prop(node, prop, value):
    if node is None:
        return
    try:
        node.set_editor_property(prop, value)
    except Exception:
        warn("设置 %s 失败: %s" % (prop, traceback.format_exc()))


def param_scalar(material, name, default, x, y):
    node = by_param(material, "MaterialExpressionScalarParameter", name)
    if node is None:
        node = get_or_make(material, "MaterialExpressionScalarParameter", "StarSky_Param_" + name, x, y)
        set_prop(node, "parameter_name", name)
        log("新增 ScalarParameter(%s)" % name)
    set_prop(node, "default_value", default)
    return node


def param_vector(material, name, default_rgba, x, y):
    node = by_param(material, "MaterialExpressionVectorParameter", name)
    if node is None:
        node = get_or_make(material, "MaterialExpressionVectorParameter", "StarSky_Param_" + name, x, y)
        set_prop(node, "parameter_name", name)
        log("新增 VectorParameter(%s)" % name)
    try:
        node.set_editor_property("default_value", default_rgba)
    except Exception:
        pass
    return node


def mask_rg(node):
    if node is None:
        return
    for ch, on in (("r", True), ("g", True), ("b", False), ("a", False)):
        try:
            node.set_editor_property(ch, on)
        except Exception:
            pass


def build():
    material = unreal.EditorAssetLibrary.load_asset(MAT_PATH)
    if material is None:
        warn("加载材质失败")
        return False

    star_cube = by_param(material, "MaterialExpressionTextureSampleParameterCube", "AuroraSkyCube")
    default_cube = by_param(material, "MaterialExpressionTextureSampleParameterCube", "DefaultSkyCube")
    intensity = by_param(material, "MaterialExpressionScalarParameter", "SkyIntensity")
    reveal = param_scalar(material, "StarReveal", 1.0, -1500, 480)
    softness = param_scalar(material, "StarRevealSoftness", 0.10, -1500, 620)
    center = param_vector(material, "StarCenterDir",
                          unreal.LinearColor(1.0, 0.0, 0.0, 1.0), -1500, 760)

    cam = None
    for e in all_exprs(material):
        if e.get_class().get_name() == "MaterialExpressionCameraVectorWS":
            cam = e
            break
    if cam is None or star_cube is None or intensity is None:
        warn("基础节点缺失 cam=%s cube=%s intensity=%s" % (cam, star_cube, intensity))
        return False

    # ---- 方位角链 ----
    h_mask = get_or_make(material, "MaterialExpressionComponentMask", "StarSky_Hz", -1300, 700)
    mask_rg(h_mask)
    h_norm = get_or_make(material, "MaterialExpressionNormalize", "StarSky_HzNorm", -1130, 700)

    c_mask = get_or_make(material, "MaterialExpressionComponentMask", "StarSky_Center", -1300, 880)
    mask_rg(c_mask)
    c_norm = get_or_make(material, "MaterialExpressionNormalize", "StarSky_CenterNorm", -1130, 880)

    dot_hc = get_or_make(material, "MaterialExpressionDotProduct", "StarSky_AziDot", -950, 780)
    clamp_dot = get_or_make(material, "MaterialExpressionClamp", "StarSky_AziClamp", -780, 780)
    set_prop(clamp_dot, "min_default", -1.0)
    set_prop(clamp_dot, "max_default", 1.0)
    acos_node = get_or_make(material, "MaterialExpressionArccosine", "StarSky_AziAcos", -610, 780)
    div_pi = get_or_make(material, "MaterialExpressionDivide", "StarSky_AziD", -440, 780)
    set_prop(div_pi, "const_b", 3.14159265358979)

    link_any(cam, h_mask, ["", "Input"], "CameraVector -> Mask(xy)")
    link_any(h_mask, h_norm, ["", "Input"], "Mask(xy) -> Normalize")
    link_any(center, c_mask, ["", "Input"], "StarCenterDir -> Mask(xy)")
    link_any(c_mask, c_norm, ["", "Input"], "Mask(xy) -> Normalize")
    link_any(h_norm, dot_hc, ["A"], "hNorm -> Dot.A")
    link_any(c_norm, dot_hc, ["B"], "cNorm -> Dot.B")
    link_any(dot_hc, clamp_dot, ["", "Input"], "Dot -> Clamp(-1,1)")
    link_any(clamp_dot, acos_node, ["", "Input"], "Clamp -> Acos")
    link_any(acos_node, div_pi, ["A"], "Acos -> Div(/PI)  ==> d")

    if PROBE:
        log("PROBE 模式：d -> Emissive")
        mel.connect_material_property(div_pi, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    else:
        # ---- 掩码 + 双 cube 混合 ----
        inner = get_or_make(material, "MaterialExpressionSubtract", "StarSky_RevealMinusSoft", -1280, 620)
        smooth = get_or_make(material, "MaterialExpressionSmoothStep", "StarSky_Smooth", -1080, 500)
        one_minus = get_or_make(material, "MaterialExpressionOneMinus", "StarSky_InvMask", -900, 500)
        lerp = get_or_make(material, "MaterialExpressionLinearInterpolate", "StarSky_Lerp", -560, 120)
        multiply = by_desc(material, "StarSky_MulIntensity")
        if multiply is None:
            for e in all_exprs(material):
                if e.get_class().get_name() == "MaterialExpressionMultiply":
                    multiply = e
                    break

        link_any(reveal, inner, ["A"], "Reveal -> Sub.A")
        link_any(softness, inner, ["B"], "Softness -> Sub.B")
        link_any(inner, smooth, ["Min"], "Sub -> Smooth.Min")
        link_any(reveal, smooth, ["Max"], "Reveal -> Smooth.Max")
        link_any(div_pi, smooth, ["Value"], "d -> Smooth.Value")
        link_any(smooth, one_minus, ["", "Input"], "Smooth -> OneMinus")
        link_any(cam, default_cube, ["UVs", "Coordinates", "UV", ""], "CameraVector -> DefaultCube")
        link_any(default_cube, lerp, ["A"], "DefaultCube -> Lerp.A")
        link_any(star_cube, lerp, ["B"], "StarCube -> Lerp.B")
        link_any(one_minus, lerp, ["Alpha"], "Mask -> Lerp.Alpha")
        link_any(lerp, multiply, ["A"], "Lerp -> Multiply.A")
        link_any(intensity, multiply, ["B"], "SkyIntensity -> Multiply.B")
        mel.connect_material_property(multiply, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
        log("混合链路接好：Lerp -> Multiply -> Emissive")

    try:
        mel.recompile_material(material)
        log("recompile OK")
    except Exception:
        warn("recompile 失败: %s" % traceback.format_exc())

    saved = unreal.EditorAssetLibrary.save_asset(MAT_PATH, False)
    log("save_asset -> %s（PROBE=%s）" % (saved, PROBE))
    return saved


def on_tick(dt):
    _state["f"] += 1
    if _state["f"] == 20 and not _state["done"]:
        _state["done"] = True
        try:
            ok = build()
        except Exception:
            warn("build 异常: %s" % traceback.format_exc())
            ok = False
        log("结果 = %s，退出" % ok)
        unreal.SystemLibrary.quit_editor()


log("材质 v4 脚本已加载（PROBE=%s）" % PROBE)
unreal.EditorPythonScripting.set_keep_python_script_alive(True)
unreal.register_slate_post_tick_callback(on_tick)
