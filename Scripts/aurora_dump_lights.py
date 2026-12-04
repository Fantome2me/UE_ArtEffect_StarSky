"""只读：把关卡里所有和「光照颜色」有关的 actor 参数打出来。

用来确认「星空状态下把光照从白改成粉」到底改在哪个对象上。

用法：
  UnrealEditor.exe <project>.uproject -ExecutePythonScript="<本文件>"
"""

import traceback

import unreal

TAG = "[DUMP]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
_state = {"frame": 0, "done": False}


def log(msg):
    unreal.log("%s %s" % (TAG, msg))


def warn(msg):
    unreal.log_warning("%s %s" % (TAG, msg))


def g(obj, *names):
    """安全取属性：先试哪些名字存在，返回第一个能取到的值。"""
    if obj is None:
        return "<null>"
    for n in names:
        try:
            return obj.get_editor_property(n)
        except Exception:
            continue
    return "<n/a>"


def dump():
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    actors = eas.get_all_level_actors()
    log("actor 数 = %d" % len(actors))

    for actor in actors:
        try:
            cls = actor.get_class().get_name()
            name = actor.get_name()

            if cls == "SkyLight":
                comp = g(actor, "light_component")
                log("SkyLight '%s': intensity=%s light_color=%s lower_hemi=%s realtime=%s cubemap=%s"
                    % (name,
                       g(comp, "intensity"), g(comp, "light_color"),
                       g(comp, "lower_hemisphere_color"),
                       g(comp, "real_time_capture"), g(comp, "cubemap_resolution")))

            elif cls in ("DirectionalLight", "PointLight", "SpotLight", "RectLight"):
                comp = g(actor, "light_component")
                log("%s '%s': intensity=%s light_color=%s temp=%s use_temp=%s"
                    % (cls, name,
                       g(comp, "intensity"), g(comp, "light_color"),
                       g(comp, "temperature"), g(comp, "use_temperature")))

            elif cls == "ExponentialHeightFog":
                for c in actor.get_components_by_class(unreal.ExponentialHeightFogComponent):
                    log("Fog '%s': density=%s inscat_lum=%s"
                        % (name, g(c, "fog_density"), g(c, "fog_inscattering_luminance")))

            elif cls == "PostProcessVolume":
                s = g(actor, "settings")
                log("PPVolume '%s': unbound=%s scene_color_tint=%s tint_ovr=%s white_temp=%s white_ovr=%s"
                    % (name, g(actor, "unbound"),
                       g(s, "scene_color_tint"), g(s, "override_scene_color_tint"),
                       g(s, "white_temp"), g(s, "override_white_temp")))
                log("   saturate=%s saturate_ovr=%s contrast=%s gain=%s"
                    % (g(s, "color_saturation"), g(s, "override_color_saturation"),
                       g(s, "color_contrast"), g(s, "color_gain")))

            elif cls == "SkyAtmosphere":
                comp = actor.get_editor_property("sky_atmosphere_component") if False else None
                log("SkyAtmosphere '%s' 存在" % name)

            elif cls == "AuroraSkyDome":
                st = g(actor, "sky_settings")
                tr = g(st, "transition")
                log("Dome '%s': sky_intensity=%s cube=%s hz=%s"
                    % (name, g(st, "sky_intensity"), g(st, "cube_resolution"), g(st, "update_frequency")))
                log("   Transition: duration=%s tilt=%s decay=%s focusA=%s focusR=%s soft=%s"
                    % (g(tr, "duration"), g(tr, "axis_tilt"), g(tr, "sweep_decay_power"),
                       g(tr, "sweep_focus_angle"), g(tr, "sweep_focus_ratio"), g(tr, "reveal_soft_angle")))
                log("   Default 侧: sun=%s sun_color=%s skylight=%s light_color=%s hemi=%s skyscale=%s"
                    % (g(tr, "default_sun_intensity"), g(tr, "default_sun_color"),
                       g(tr, "default_sky_light_intensity"), g(tr, "default_sky_light_color"),
                       g(tr, "default_lower_hemisphere_color"), g(tr, "default_sky_scale")))
        except Exception:
            warn("actor '%s' 读取失败: %s" % (actor.get_name(), traceback.format_exc().splitlines()[-1]))


def on_tick(delta_seconds):
    _state["frame"] += 1
    frame = _state["frame"]
    try:
        if frame == 30:
            les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
            log("load_level -> %s" % les.load_level(LEVEL_PATH))
        elif frame == 90:
            dump()
        elif frame == 160 and not _state["done"]:
            _state["done"] = True
            log("结束，退出")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("dump 脚本已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    warn("keep-alive 失败: %s" % traceback.format_exc())

unreal.register_slate_post_tick_callback(on_tick)
