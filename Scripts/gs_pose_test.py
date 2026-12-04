"""测姿势：走路时采样手骨/脚骨相对位置，判断动画是否真的在播。

位移和速度正常但骨骼不动 = 动画被冻住（看起来就是"走不了路"）。
"""

import traceback

import unreal

TAG = "[POSE]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"
BONES = ["hand_r", "foot_l"]
_state = {"frame": 0, "done": False, "samples": {}, "phase": 0}


def log(m):
    unreal.log("%s %s" % (TAG, m))


def warn(m):
    unreal.log_warning("%s %s" % (TAG, m))


def world():
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()


def cmd(c):
    w = world()
    if w:
        unreal.SystemLibrary.execute_console_command(w, c)


def mesh():
    w = world()
    p = unreal.GameplayStatics.get_player_pawn(w, 0) if w else None
    if p is None:
        return None
    comps = p.get_components_by_class(unreal.SkeletalMeshComponent)
    return comps[0] if comps else None


def sample():
    m = mesh()
    if m is None:
        return
    for b in BONES:
        loc = m.get_socket_location(b)
        _state["samples"].setdefault(b, []).append((loc.x, loc.y, loc.z))


def variance(vals):
    if len(vals) < 2:
        return 0.0
    xs = [v[0] for v in vals]
    ys = [v[1] for v in vals]
    zs = [v[2] for v in vals]
    out = []
    for axis in (xs, ys, zs):
        mu = sum(axis) / len(axis)
        out.append((sum((v - mu) ** 2 for v in axis) / len(axis)) ** 0.5)
    return max(out)


def report(tag):
    for b in BONES:
        vals = _state["samples"].get(b, [])
        log("%s | %s 采样 %d 次，最大轴标准差 = %.2f cm" % (tag, b, len(vals), variance(vals)))
    _state["samples"] = {}


def on_tick(dt):
    _state["frame"] += 1
    f = _state["frame"]
    try:
        if f == 30:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(LEVEL_PATH)
        elif f == 90:
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()

        # 阶段 1：走路，采样骨骼
        elif f == 200:
            log("=== 阶段 1：走路时采样骨骼（攻击前）===")
            cmd("AuroraSky.InjectKey W down")
        elif 210 <= f <= 290 and f % 10 == 0:
            sample()
        elif f == 300:
            cmd("AuroraSky.InjectKey W up")
            report("攻击前")

        elif f == 330:
            cmd("AuroraSky.InjectR")
            log("已按 R")

        # 阶段 2：攻击后走路，采样骨骼
        elif f == 1100:
            c = unreal.GameplayStatics.get_player_controller(world(), 0)
            if c:
                r = c.get_control_rotation()
                c.set_control_rotation(unreal.Rotator(r.roll, r.pitch, r.yaw + 180.0))
            log("=== 阶段 2：走路时采样骨骼（攻击后）===")
            cmd("AuroraSky.InjectKey W down")
        elif 1110 <= f <= 1190 and f % 10 == 0:
            sample()
        elif f == 1200:
            cmd("AuroraSky.InjectKey W up")
            report("攻击后")

        elif f == 1260 and not _state["done"]:
            _state["done"] = True
            log("结束，退出")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("姿势测试已加载")
try:
    unreal.EditorPythonScripting.set_keep_python_script_alive(True)
except Exception:
    pass
unreal.register_slate_post_tick_callback(on_tick)
