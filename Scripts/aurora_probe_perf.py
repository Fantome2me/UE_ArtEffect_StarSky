"""量一下天空烘焙到底占多少帧时间。

做法：同一机位、同一场景，只改穹顶的 UpdateFrequency 做 A/B：
  阶段 A：15 Hz（正常烘焙）
  阶段 B：0.1 Hz（等于几乎不烘，其它一切不变）
两个阶段都用帧计数 + perf_counter 算平均帧时间，差值就是烘焙的开销。

优点：不依赖 ProfileGPU、不需要改 C++、场景外观完全不变（贴图还是那张）。

用法：
  UnrealEditor.exe <project>.uproject -ExecutePythonScript="<本文件>"
"""

import time
import traceback

import unreal

TAG = "[PERF]"
LEVEL_PATH = "/Game/ThirdPerson/Lvl_ThirdPerson"

_target_dome = {"actor": None}
_state = {"f": 0, "t0": None, "f0": 0, "phase": "warmup", "results": {}}
WARMUP = 60
MEASURE = 240          # 每阶段采样帧数
FREQ_ON = 15.0
FREQ_OFF = 0.1


def log(m):
    unreal.log("%s %s" % (TAG, m))


def warn(m):
    unreal.log_warning("%s %s" % (TAG, m))


def find_dome():
    aes = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for actor in aes.get_all_level_actors():
        if actor.get_class().get_name() == "AuroraSkyDome":
            return actor
    return None


def set_freq(dome, hz):
    s = dome.get_editor_property("sky_settings")
    s.set_editor_property("update_frequency", hz)
    dome.set_editor_property("sky_settings", s)


def aim():
    loc = unreal.Vector(0.0, -900.0, 400.0)
    rot = unreal.Rotator(0.0, 25.0, 0.0)     # (roll, pitch, yaw)
    try:
        les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        if hasattr(les, "set_level_viewport_camera_info"):
            les.set_level_viewport_camera_info(loc, rot)
            return
    except Exception:
        pass
    unreal.EditorLevelLibrary.set_level_viewport_camera_info(loc, rot)


def start_window(f, label):
    _state["phase"] = label
    _state["f0"] = f
    _state["t0"] = time.perf_counter()


def end_window(f, label):
    dt = time.perf_counter() - _state["t0"]
    frames = f - _state["f0"]
    fps = frames / dt if dt > 0 else 0.0
    _state["results"][label] = (frames, dt, fps)
    log("%s：%d 帧 / %.3f s = %.2f fps（平均帧时间 %.2f ms）"
        % (label, frames, dt, fps, 1000.0 / fps if fps > 0 else 0.0))
    return fps


def on_tick(dt):
    _state["f"] += 1
    f = _state["f"]
    try:
        if f == 20:
            les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
            les.load_level(LEVEL_PATH)
            _target_dome["actor"] = find_dome()
            if not _target_dome["actor"]:
                warn("找不到 AuroraSkyDome")
        elif f == 30:
            aim()
        elif f == WARMUP:
            set_freq(_target_dome["actor"], FREQ_ON)
            start_window(f, "A_15Hz")
        elif f == WARMUP + MEASURE:
            end_window(f, "A_15Hz")
            set_freq(_target_dome["actor"], FREQ_OFF)
            start_window(f, "B_0.1Hz")
        elif f == WARMUP + 2 * MEASURE:
            fps_off = end_window(f, "B_0.1Hz")
            r = _state["results"]
            fps_on = r["A_15Hz"][2]
            if fps_on > 0 and fps_off > 0:
                ms_on = 1000.0 / fps_on
                ms_off = 1000.0 / fps_off
                log("=> 天空烘焙开销 ≈ %.2f ms/帧（开 %.2f ms，关 %.2f ms，%.1f%% 的帧时间）"
                    % (ms_on - ms_off, ms_on, ms_off, 100.0 * (ms_on - ms_off) / ms_on))
            set_freq(_target_dome["actor"], FREQ_ON)
            log("结束")
            unreal.SystemLibrary.quit_editor()
    except Exception:
        warn("tick 出错: %s" % traceback.format_exc())


log("性能 A/B 脚本已加载")
unreal.EditorPythonScripting.set_keep_python_script_alive(True)
unreal.register_slate_post_tick_callback(on_tick)
