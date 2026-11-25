# Checks the generated config without PipeWire: node names, ports, links, brackets, gain range.
# Usage: python3 tests/check_config.py
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fxlinux import engine  # noqa: E402

PORTS = {
    "bq_lowshelf": ({"In"}, {"Out"}), "bq_highshelf": ({"In"}, {"Out"}),
    "mixer": ({f"In {i}" for i in range(1, 9)}, {"Out"}),
    "delay": ({"In"}, {"Out"}), "linear": ({"In"}, {"Out"}),
    "fastLookaheadLimiter": ({"Input 1", "Input 2"}, {"Output 1", "Output 2"}),
}
LIM = "/usr/lib64/ladspa/fast_lookahead_limiter_1913.so"


def balanced(text):
    stack, pairs = [], {")": "(", "]": "[", "}": "{"}
    in_str = False
    for ch in text:
        if ch == '"':
            in_str = not in_str
        elif not in_str:
            if ch in "([{":
                stack.append(ch)
            elif ch in ")]}":
                if not stack or stack.pop() != pairs[ch]:
                    return False
    return not stack and not in_str


def check(values, lim=None):
    nodes, links, inputs, outputs = engine.build_graph(values, lim)
    labels = {}
    for n in nodes:
        name = re.search(r"name = (\S+)", n).group(1)
        label = re.search(r"label = (\S+)", n).group(1)
        assert name not in labels, f"duplicate node {name}"
        labels[name] = label

    def port_ok(ref, direction):
        name, port = ref.split(":", 1)
        assert name in labels, f"unknown node in {ref}"
        ins, outs = PORTS[labels[name]]
        assert port in (outs if direction == "out" else ins), f"bad port {ref}"

    for o, i in links:
        port_ok(o, "out")
        port_ok(i, "in")
    for i in inputs:
        port_ok(i, "in")
    for o in outputs:
        port_ok(o, "out")

    # every non-input node must have something feeding it
    fed = {i.split(":")[0] for _, i in links}
    for name in labels:
        assert name in fed or f"{name}:In" in inputs, f"{name} has no input"

    conf = engine.build_conf(values, "alsa_output.test", lim)
    assert balanced(conf), "unbalanced brackets/quotes in config"
    assert "nan" not in conf.lower() and "inf" not in conf.lower()
    d = engine.derive(values, bool(lim))
    assert 0.1 < d["final"] < 2.0, f"final gain out of range: {d['final']}"
    if lim:
        assert -20 <= d["limiter_gain_db"] <= 20 and "limiter:Output 1" in outputs
        assert "type = ladspa" in conf and lim in conf
    else:
        assert "ladspa" not in conf, "ladspa node present without limiter"


for name, vals in engine.PRESETS.items():
    check(vals)
    check(vals, LIM)
    print("ok  ", name, f"no-limiter gain {engine.derive(vals)['final']:.3f}, "
          f"limiter input gain +{engine.derive(vals, True)['limiter_gain_db']:.1f} dB")
check({k: 100 for k in engine.EFFECTS})
check({k: 100 for k in engine.EFFECTS}, LIM)
check({k: 0 for k in engine.EFFECTS})
check({k: 0 for k in engine.EFFECTS}, LIM)
for lim in (None, LIM):
    check({"bass": 500, "fidelity": -20}, lim)  # out of range and missing keys
print("all checks passed")
