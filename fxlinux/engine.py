# Audio engine. Writes a PipeWire filter-chain config, runs it with `pipewire -c`
# (a virtual sink), and makes that sink the default output.
# Chain: bass shelf -> fidelity shelf -> surround mix -> ambience -> gain -> limiter.
# See docs/HOW_IT_WORKS.md.

import json
import os
import signal
import subprocess
import time
from pathlib import Path

SINK_NAME = "fxlinux_sink"
EFFECTS = ("fidelity", "ambience", "surround", "boost", "bass")

CFG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "fxlinux"
RUN_DIR = Path(os.environ.get("XDG_RUNTIME_DIR", f"/tmp/fxlinux-{os.getuid()}")) / "fxlinux"
SETTINGS_FILE = CFG_DIR / "settings.json"
STATE_FILE = CFG_DIR / "state.json"
CONF_FILE = RUN_DIR / "filter-chain.conf"
LOG_FILE = RUN_DIR / "engine.log"

PRESETS = {
    "Flat":       dict(fidelity=0,  ambience=0,  surround=0,  boost=0,  bass=0),
    "Music":      dict(fidelity=40, ambience=20, surround=30, boost=50, bass=45),
    "Movie":      dict(fidelity=30, ambience=35, surround=70, boost=60, bass=55),
    "Gaming":     dict(fidelity=55, ambience=25, surround=60, boost=55, bass=35),
    "Voice":      dict(fidelity=50, ambience=0,  surround=0,  boost=65, bass=0),
    "Bass Boost": dict(fidelity=20, ambience=0,  surround=20, boost=45, bass=85),
}

DEFAULT_SETTINGS = {
    "enabled": False,
    "preset": "Music",
    "values": dict(PRESETS["Music"]),
    "device": "",  # sink name; empty = whatever was default before enabling
}

# Slider (0..100) to DSP value
BASS_FREQ, BASS_MAX_DB = 110.0, 12.0
FID_FREQ, FID_MAX_DB = 5500.0, 9.0
SURROUND_MAX_K = 0.8
AMBIENCE_MAX = 0.5
BOOST_MAX_DB = 6.0           # no limiter: plain gain
BOOST_MAX_DB_LIMITED = 12.0  # limiter: input gain into it
LIMIT_DB = -1.0
LIMIT_RELEASE_S = 0.5
DELAY_L, DELAY_R = 0.021, 0.029  # seconds
LIMITER_FILE = "fast_lookahead_limiter_1913.so"  # ladspa-swh-plugins
LIMITER_LABEL = "fastLookaheadLimiter"


# ---------------------------------------------------------------- config ---

def find_limiter():
    # Path of the swh limiter, or None
    dirs = [p for p in os.environ.get("LADSPA_PATH", "").split(":") if p]
    dirs += ["/usr/lib64/ladspa", "/usr/lib/ladspa", "/usr/local/lib64/ladspa",
             "/usr/local/lib/ladspa", str(Path.home() / ".ladspa"),
             str(Path.home() / ".local/share/ladspa")]
    for d in dirs:
        p = Path(d) / LIMITER_FILE
        if p.is_file():
            return str(p)
    return None


def derive(values, limiter=False):
    # Without a limiter the output is turned down to avoid clipping. With one,
    # boost is the limiter's input gain.
    v ={k: max(0.0, min(100.0, float(values.get(k, 0)))) for k in EFFECTS}
    bass_db = v["bass"] / 100 * BASS_MAX_DB
    fid_db = v["fidelity"] / 100 * FID_MAX_DB
    k = v["surround"] / 100 * SURROUND_MAX_K
    a = v["ambience"] / 100 * AMBIENCE_MAX
    mix_norm = 1 / ((1 + k) * (1 + a))
    if limiter:
        boost_db = v["boost"] / 100 * BOOST_MAX_DB_LIMITED
        final = mix_norm ** 0.5
        limiter_gain_db = boost_db
    else:
        boost_db = v["boost"] / 100 * BOOST_MAX_DB
        headroom_db = max(bass_db, fid_db)
        final = 10 ** ((boost_db - headroom_db) / 20) * mix_norm
        limiter_gain_db = 0.0
    return dict(bass_db=bass_db, fid_db=fid_db, k=k, a=a, final=final,
                limiter_gain_db=limiter_gain_db)


def _builtin(name, label, control=None, config=None):
    parts = [f"type = builtin name = {name} label = {label}"]
    if control:
        parts.append("control = { " + " ".join(f'"{k}" = {x:.6f}' for k, x in control.items()) + " }")
    if config:
        parts.append("config = { " + " ".join(f'"{k}" = {x}' for k, x in config.items()) + " }")
    return "{ " + " ".join(parts) + " }"


def _limiter_node(path, gain_db):
    ctl = {"Input gain (dB)": gain_db, "Limit (dB)": LIMIT_DB, "Release time (s)": LIMIT_RELEASE_S}
    return (f'{{ type = ladspa name = limiter plugin = "{path}" label = {LIMITER_LABEL} '
            "control = { " + " ".join(f'"{k}" = {x:.6f}' for k, x in ctl.items()) + " } }")


def build_graph(values, limiter_path=None):
    d = derive(values, limiter=bool(limiter_path))
    nodes, links = [], []
    chans = ("FL", "FR")

    for c in chans:
        nodes.append(_builtin(f"bass_{c}", "bq_lowshelf",
                              {"Freq": BASS_FREQ, "Q": 0.707, "Gain": d["bass_db"]}))
        nodes.append(_builtin(f"fid_{c}", "bq_highshelf",
                              {"Freq": FID_FREQ, "Q": 0.707, "Gain": d["fid_db"]}))
        links.append((f"bass_{c}:Out", f"fid_{c}:In"))

    # Surround: FL' = (1+k)*FL - k*FR, same for FR
    k = d["k"]
    nodes.append(_builtin("wide_FL", "mixer", {"Gain 1": 1 + k, "Gain 2": -k}))
    nodes.append(_builtin("wide_FR", "mixer", {"Gain 1": 1 + k, "Gain 2": -k}))
    links += [("fid_FL:Out", "wide_FL:In 1"), ("fid_FR:Out", "wide_FL:In 2"),
              ("fid_FR:Out", "wide_FR:In 1"), ("fid_FL:Out", "wide_FR:In 2")]

    # Ambience: each side also gets a delayed copy of the other side
    a = d["a"]
    nodes.append(_builtin("dly_FL", "delay", {"Delay (s)": DELAY_L}, {"max-delay": 1.0}))
    nodes.append(_builtin("dly_FR", "delay", {"Delay (s)": DELAY_R}, {"max-delay": 1.0}))
    nodes.append(_builtin("amb_FL", "mixer", {"Gain 1": 1.0, "Gain 2": a}))
    nodes.append(_builtin("amb_FR", "mixer", {"Gain 1": 1.0, "Gain 2": a}))
    links += [("wide_FR:Out", "dly_FL:In"), ("wide_FL:Out", "dly_FR:In"),
              ("wide_FL:Out", "amb_FL:In 1"), ("dly_FL:Out", "amb_FL:In 2"),
              ("wide_FR:Out", "amb_FR:In 1"), ("dly_FR:Out", "amb_FR:In 2")]

    # Output gain
    for c in chans:
        nodes.append(_builtin(f"out_{c}", "linear", {"Mult": d["final"], "Add": 0.0}))
        links.append((f"amb_{c}:Out", f"out_{c}:In"))

    inputs = [f"bass_{c}:In" for c in chans]
    outputs = [f"out_{c}:Out" for c in chans]

    if limiter_path:
        nodes.append(_limiter_node(limiter_path, d["limiter_gain_db"]))
        links += [("out_FL:Out", "limiter:Input 1"), ("out_FR:Out", "limiter:Input 2")]
        outputs = ["limiter:Output 1", "limiter:Output 2"]
    return nodes, links, inputs, outputs


def build_conf(values, target_sink="", limiter_path=None):
    nodes, links, inputs, outputs = build_graph(values, limiter_path)
    q = lambda s: f'"{s}"'
    target = f'target.object = "{target_sink}"' if target_sink else ""
    return f"""# Written by fxlinux on every change, don't edit.
context.properties = {{
    log.level = 2
}}

context.spa-libs = {{
    audio.convert.* = audioconvert/libspa-audioconvert
    support.*       = support/libspa-support
}}

context.modules = [
    {{ name = libpipewire-module-rt
        args = {{ nice.level = -11 }}
        flags = [ ifexists nofail ]
    }}
    {{ name = libpipewire-module-protocol-native }}
    {{ name = libpipewire-module-client-node }}
    {{ name = libpipewire-module-adapter }}
    {{ name = libpipewire-module-filter-chain
        args = {{
            node.description = "FxLinux"
            media.name = "FxLinux"
            filter.graph = {{
                nodes = [
                    {chr(10).join("                    " + n for n in nodes).lstrip()}
                ]
                links = [
                    {chr(10).join("                    { output = " + q(o) + " input = " + q(i) + " }" for o, i in links).lstrip()}
                ]
                inputs = [ {" ".join(q(x) for x in inputs)} ]
                outputs = [ {" ".join(q(x) for x in outputs)} ]
            }}
            capture.props = {{
                node.name = "{SINK_NAME}"
                media.class = Audio/Sink
                audio.channels = 2
                audio.position = [ FL FR ]
            }}
            playback.props = {{
                node.name = "{SINK_NAME}_output"
                node.passive = true
                audio.channels = 2
                audio.position = [ FL FR ]
                {target}
            }}
        }}
    }}
]
"""


# ------------------------------------------------------------- utilities ---

def _run(cmd, timeout=5):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def missing_tools():
    from shutil import which
    return [t for t in ("pipewire", "pactl") if which(t) is None]


def list_sinks():
    # [(name, description)], without our own sink
    rc, out = _run(["pactl", "-f", "json", "list", "sinks"])
    sinks = []
    if rc == 0 and out.strip():
        try:
            for s in json.loads(out):
                if s.get("name") != SINK_NAME:
                    sinks.append((s["name"], s.get("description") or s["name"]))
            return sinks
        except (ValueError, KeyError):
            pass
    rc, out = _run(["pactl", "list", "short", "sinks"])
    for line in out.splitlines():
        cols = line.split("\t")
        if len(cols) > 1 and cols[1] != SINK_NAME:
            sinks.append((cols[1], cols[1]))
    return sinks


def default_sink():
    rc, out = _run(["pactl", "get-default-sink"])
    return out.strip() if rc == 0 else ""


def _load(path, fallback):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return fallback


def _save(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)


def load_settings():
    s = _load(SETTINGS_FILE, {})
    out = json.loads(json.dumps(DEFAULT_SETTINGS))
    out.update({k: s[k] for k in out if k in s})
    out["values"] = {k: int(out["values"].get(k, 0)) for k in EFFECTS}
    return out


def save_settings(s):
    _save(SETTINGS_FILE, s)


# ---------------------------------------------------------------- engine ---

def _pid_alive(pid):
    try:
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return False
    return b"pipewire" in cmd and str(CONF_FILE).encode() in cmd


def is_running():
    pid = _load(STATE_FILE, {}).get("pid")
    return bool(pid) and _pid_alive(pid)


def _wait_for_sink(timeout=4.0):
    end = time.time() + timeout
    while time.time() < end:
        rc, out = _run(["pactl", "list", "short", "sinks"])
        if SINK_NAME in out:
            return True
        time.sleep(0.1)
    return False


def _kill(pid):
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return
    for _ in range(30):
        if not _pid_alive(pid):
            return
        time.sleep(0.1)
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


def start(values, device=""):
    # Start or restart. Returns (ok, message).
    miss = missing_tools()
    if miss:
        return False, "Missing tools: " + ", ".join(miss)

    prev = _load(STATE_FILE, {}).get("prev_default") or default_sink()
    if prev == SINK_NAME:  # left over from a crash
        prev = ""
    target = device or prev
    if not target:
        sinks = list_sinks()
        target = sinks[0][0] if sinks else ""

    RUN_DIR.mkdir(parents=True, exist_ok=True)

    limiter = find_limiter()
    note = ""
    ok = _spawn(values, target, prev, limiter)
    if not ok and limiter:
        # plugin is there but didn't load, try again without it
        ok = _spawn(values, target, prev, None)
        note = "Limiter failed to load; running without it. "
        limiter = None
    if not ok:
        tail = LOG_FILE.read_text()[-600:] if LOG_FILE.exists() else ""
        return False, "Engine did not create its virtual sink.\n" + tail
    if not limiter and not note:
        note = "No limiter found (install ladspa-swh-plugins for volume boost). "

    _run(["pactl", "set-default-sink", SINK_NAME])
    rc, out = _run(["pactl", "list", "short", "sink-inputs"])
    for line in out.splitlines():
        sid = line.split("\t")[0]
        if sid.isdigit():
            _run(["pactl", "move-sink-input", sid, SINK_NAME])
    return True, note + ("Limiter active" if limiter else "Running")


def _spawn(values, target, prev, limiter):
    state = _load(STATE_FILE, {})
    if state.get("pid") and _pid_alive(state["pid"]):
        _kill(state["pid"])
    CONF_FILE.write_text(build_conf(values, target, limiter))
    env = dict(os.environ)
    env["LADSPA_PATH"] = ":".join(filter(None, [env.get("LADSPA_PATH", ""),
                                                "/usr/lib64/ladspa", "/usr/lib/ladspa"]))
    log = open(LOG_FILE, "w")
    proc = subprocess.Popen(["pipewire", "-c", str(CONF_FILE)], stdout=log,
                            stderr=subprocess.STDOUT, start_new_session=True, env=env)
    _save(STATE_FILE, {"pid": proc.pid, "prev_default": prev})
    if _wait_for_sink():
        return True
    _kill(proc.pid)
    return False


def stop():
    # Stop and put the old default output back
    state = _load(STATE_FILE, {})
    pid, prev = state.get("pid"), state.get("prev_default")
    if pid and _pid_alive(pid):
        _kill(pid)
    if prev and prev != SINK_NAME:
        _run(["pactl", "set-default-sink", prev])
    _save(STATE_FILE, {})
    return True, "Stopped"
