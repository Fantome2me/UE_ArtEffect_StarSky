import unreal
TAG = "[PROBE]"
LEVEL = "/Game/ThirdPerson/Lvl_ThirdPerson"
def log(m): unreal.log("%s %s" % (TAG, m))
les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
les.load_level(LEVEL)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
dome = None
for a in eas.get_all_level_actors():
    if "AuroraSkyDome" in a.get_class().get_name():
        dome = a
        break
if dome is None:
    log("no dome")
else:
    names = ["transition", "sky_settings", "aurora_settings", "aurora", "sky", "config", "params"]
    for n in names:
        try:
            v = dome.get_editor_property(n)
            log("OK  %-16s -> %s" % (n, type(v).__name__))
        except Exception:
            pass
    # 直接试设置
    for n in names:
        try:
            s = dome.get_editor_property(n)
            try:
                d = s.get_editor_property("duration")
                log("FOUND struct prop '%s' with duration=%.2f" % (n, d))
                s.set_editor_property("axis_tilt", -60.0)
                dome.set_editor_property(n, s)
                d2 = dome.get_editor_property(n)
                log("  now axis_tilt=%.1f duration=%.2f" % (d2.get_editor_property("axis_tilt"), d2.get_editor_property("duration")))
                dome.modify()
                log("  save=%s" % les.save_current_level())
                break
            except Exception:
                continue
        except Exception:
            continue