import math, traceback
import unreal

TAG = "[SWING2]"
LEVEL = "/Game/ThirdPerson/Lvl_ThirdPerson"
MESH = "/Game/Characters/Mannequins/Meshes/SKM_Quinn_Simple"
ANIM = "/Game/GhostSamurai_katana/Mannequin/Animation/Apose/Attack/Inplace/GhostSamurai_APose_Attack03_5_Inplace"
S = {"f": 0, "comp": None, "n": 0, "data": [], "done": False}

def log(m): unreal.log("%s %s" % (TAG, m))
def warn(m): unreal.log_warning("%s %s" % (TAG, m))

def build():
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    a = eas.spawn_actor_from_class(unreal.SkeletalMeshActor, unreal.Vector(0,0,0), unreal.Rotator(0,0,0))
    c = a.skeletal_mesh_component
    c.set_skeletal_mesh_asset(unreal.EditorAssetLibrary.load_asset(MESH))
    c.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
    c.play_animation(unreal.EditorAssetLibrary.load_asset(ANIM), False)
    c.set_play_rate(0.5)          # 放慢，采得更密
    S["comp"] = c
    log("playing")

def sample():
    c = S["comp"]
    up = c.get_up_vector(); right = c.get_right_vector()
    rel = c.get_socket_location("hand_r") - c.get_owner().get_actor_location()
    u = rel.x*up.x + rel.y*up.y + rel.z*up.z
    r = rel.x*right.x + rel.y*right.y + rel.z*right.z
    S["data"].append((u, r))
    S["n"] += 1

def summary():
    d = S["data"]
    log("samples=%d" % len(d))
    moved = 0
    for i in range(len(d)-1):
        du, dr = d[i+1][0]-d[i][0], d[i+1][1]-d[i][1]
        if abs(du)+abs(dr) < 1.5: continue
        moved += 1
        if moved <= 6 or moved % 8 == 0:
            log("  s%02d swing(up=%+.1f right=%+.1f) angleFromHoriz=%+.1f deg"
                % (i, du, dr, math.degrees(math.atan2(du, dr))))
    if len(d) >= 2:
        du = d[-1][0]-d[0][0]; dr = d[-1][1]-d[0][1]
        log("  OVERALL swing(up=%+.1f right=%+.1f) angle=%+.1f deg" % (du, dr, math.degrees(math.atan2(du, dr))))
        lo = min(d); hi = max(d)
        log("  RANGE up: %.1f..%.1f   right: %.1f..%.1f" % (min(x[0] for x in d), max(x[0] for x in d), min(x[1] for x in d), max(x[1] for x in d)))

def on_tick(dt):
    S["f"] += 1
    f = S["f"]
    try:
        if f == 30:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(LEVEL)
        elif f == 90:
            build()
        elif f >= 110 and not S["done"]:
            sample()
            if S["n"] >= 220:
                summary(); S["done"] = True
                log("done"); unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick: %s" % traceback.format_exc())

log("loaded")
try: unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception: pass
unreal.register_slate_post_tick_callback(on_tick)