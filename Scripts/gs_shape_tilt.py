import traceback
import unreal

TAG = "[SHAPE]"
LEVEL = "/Game/ThirdPerson/Lvl_ThirdPerson"
S = {"f": 0, "done": False}

def log(m): unreal.log("%s %s" % (TAG, m))
def warn(m): unreal.log_warning("%s %s" % (TAG, m))
def world(): return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()
def cmd(c):
    w = world()
    if w: unreal.SystemLibrary.execute_console_command(w, c)
def aim():
    w = world(); pc = unreal.GameplayStatics.get_player_controller(w, 0) if w else None
    if pc: pc.set_control_rotation(unreal.Rotator(0.0, 6.0, 0.0))

def on_tick(dt):
    S["f"] += 1
    f = S["f"]
    try:
        if f == 30:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(LEVEL)
        elif f == 90:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()
        elif f == 190:
            aim()
            cmd("AuroraSky.StartTransition")
            log("transition started")
        elif f == 240:
            cmd("AuroraSky.Tilt 60")
            cmd("AuroraSky.SetReveal 0.20")
            log("shot A: tilt=+60")
        elif f == 300:
            cmd("HighResShot 900x900")
        elif f == 350:
            cmd("AuroraSky.Tilt -60")
            cmd("AuroraSky.SetReveal 0.20")
            log("shot B: tilt=-60")
        elif f == 410:
            cmd("HighResShot 900x900")
        elif f == 470 and not S["done"]:
            S["done"] = True
            log("done"); unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick: %s" % traceback.format_exc())

log("loaded")
try: unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception: pass
unreal.register_slate_post_tick_callback(on_tick)