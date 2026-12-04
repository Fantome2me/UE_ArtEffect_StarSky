import unreal
TAG = "[TILT]"
LEVEL = "/Game/ThirdPerson/Lvl_ThirdPerson"
def log(m): unreal.log("%s %s" % (TAG, m))
les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
les.load_level(LEVEL)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
for a in eas.get_all_level_actors():
    if "AuroraSkyDome" not in a.get_class().get_name():
        continue
    s = a.get_editor_property("sky_settings")
    tr = s.get_editor_property("transition")
    old = tr.get_editor_property("axis_tilt")
    new = -60.0 if old > 0.0 else 60.0
    tr.set_editor_property("axis_tilt", new)
    s.set_editor_property("transition", tr)
    a.set_editor_property("sky_settings", s)
    a.modify()
    tr2 = a.get_editor_property("sky_settings").get_editor_property("transition")
    log("%s axis_tilt: %.1f -> %.1f (duration=%.2f yaw=%.1f)"
        % (a.get_name(), old, tr2.get_editor_property("axis_tilt"),
           tr2.get_editor_property("duration"),
           tr2.get_editor_property("reveal_yaw_degrees")))
    log("save=%s" % les.save_current_level())