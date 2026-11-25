# Development

## Files

```
fxlinux/engine.py     builds the PipeWire config, starts and stops the engine, settings, presets (no GTK)
fxlinux/app.py        the window
fxlinux/__main__.py   command line: open the window, --apply, --stop
tests/check_config.py checks the generated config without PipeWire
install.sh            user install to ~/.local, and --deps for dnf
fxlinux.desktop       menu entry template (@EXEC@ is replaced by the installer)
docs/                 these docs
```

`engine.py` doesn't import GTK, so you can use it from a script or a test without a display.

## Run from source

```
python3 -m fxlinux            # the window
python3 -m fxlinux --apply    # engine only, saved settings
python3 -m fxlinux --stop
```

Run these from the repo folder. You need the packages listed in the README.

## Tests

```
python3 tests/check_config.py
```

It builds the config for every preset, for all sliders at 100, all at 0 and for out-of-range values, each with and without the limiter. For each one it checks that:

- node names are unique and every node has an input
- every link and every graph input and output points at a port that exists for that node type
- brackets and quotes in the whole config are balanced
- the output gain is in a sane range, and a `ladspa` node is in the config only when the limiter is on

It does not start PipeWire, so it can't tell you if PipeWire accepts the config or what it sounds like. The window has no tests.

## Changing the sound

The numbers are at the top of `engine.py` (frequencies, maximum gains, delays, limiter ceiling). `derive()` turns slider values into DSP values and `build_graph()` builds the nodes and links. Change them, run the check, then look at the generated `filter-chain.conf` before running it for real.

Presets are the `PRESETS` dict in `engine.py`.

## Adding an effect

1. Add its name to `EFFECTS` and a value to every preset in `PRESETS`.
2. Add its mapping in `derive()`.
3. Add the nodes and links in `build_graph()`. Keep node names unique, and use the real port names for the plugin. The built-in ones are `In` and `Out`, mixers have `In 1` to `In 8`.
4. Add the port names to `PORTS` in `tests/check_config.py` if it is a new node type, then run the check.
5. Add a slider in `SLIDERS` in `app.py`.
6. Update `docs/HOW_IT_WORKS.md`.

## Rules to keep

- Always restore the user's previous output on stop. Never leave `fxlinux_sink` as the default with no engine behind it.
- Don't edit the user's PipeWire config files. Everything runs from the generated file in the runtime folder.
- The window must not block on the engine. Start and stop run in a thread (`apply_now` in `app.py`).

## Known problems

- Every change restarts the engine. Live control changes would avoid the gap.
- `pactl` is used for the default output and moving apps. It works through `pipewire-pulse`, so it needs that running (default on Fedora).
- The node and port names of the limiter come from published PipeWire configs for the same plugin, not from running it here.
- There is a report of this plugin loading but passing the sound through unprocessed ([PipeWire issue 3890](https://gitlab.freedesktop.org/pipewire/pipewire/-/issues/3890)), with no answer in the thread. If boost does nothing, look at the engine log first.
