# How it works

FxLinux does not touch your apps or the system PipeWire config. It starts its own `pipewire -c <config>` process with a generated filter-chain config, the way PipeWire's filter-chain examples are run. That process makes a virtual output called `fxlinux_sink`. FxLinux makes it the default output, so apps play into it, and the processed sound goes on to your real device.

## Signal chain

Each channel (left and right) goes through the same steps in this order:

```
in -> bass shelf -> fidelity shelf -> surround mix -> ambience mix -> gain -> limiter -> out
```

The node names in the config are `bass_*`, `fid_*`, `wide_*`, `dly_*`, `amb_*`, `out_*` and `limiter`. All but the limiter end in `FL` or `FR`.

## What each slider does

Sliders go from 0 to 100. `s` below means the slider value divided by 100.

| Slider | Node | Formula |
|---|---|---|
| Bass | `bq_lowshelf`, 110 Hz, Q 0.707 | gain = 12 dB * s |
| Fidelity | `bq_highshelf`, 5500 Hz, Q 0.707 | gain = 9 dB * s |
| Surround | `mixer` on each side | k = 0.8 * s. Left out = (1+k) * left - k * right. Right is the same the other way round |
| Ambience | `delay` and `mixer` on each side | a = 0.5 * s. Left out = left + a * (right delayed 21 ms). Right out = right + a * (left delayed 29 ms) |
| Dynamic Boost | limiter input gain | 12 dB * s |

Before the limiter, a `linear` node scales the signal by `sqrt(1 / ((1+k) * (1+a)))`. Surround and ambience add signal on top of the original, so this keeps the level from jumping when you raise them.

The limiter is `fast_lookahead_limiter_1913` from swh-plugins (package `ladspa-swh-plugins`). Ceiling is -1 dB and release is 0.5 s.

### Without the limiter

If the plugin file isn't found, or the engine won't start with it, the app starts the chain again without it. Then Dynamic Boost is plain gain from 0 to +6 dB, and the output is turned down by the larger of the bass and fidelity boosts, plus the surround and ambience scaling, so the chain doesn't clip. Strong settings end up quieter than the original. The status line says which mode is running.

The plugin is looked for in `LADSPA_PATH`, `/usr/lib64/ladspa`, `/usr/lib/ladspa`, `/usr/local/lib64/ladspa`, `/usr/local/lib/ladspa`, `~/.ladspa` and `~/.local/share/ladspa`.

## Presets

| Preset | Fidelity | Ambience | Surround | Boost | Bass |
|---|---|---|---|---|---|
| Flat | 0 | 0 | 0 | 0 | 0 |
| Music | 40 | 20 | 30 | 50 | 45 |
| Movie | 30 | 35 | 70 | 60 | 55 |
| Gaming | 55 | 25 | 60 | 55 | 35 |
| Voice | 50 | 0 | 0 | 65 | 0 |
| Bass Boost | 20 | 0 | 20 | 45 | 85 |

They are starting points. These values were picked by hand and not tuned by ear.

## Start and stop

Start (`engine.start`):

1. Remembers the current default output so it can be restored. If the state file already has one, that one is kept, so restarts on a slider change don't lose it.
2. Picks the target device: the one chosen in the window, else the remembered default, else the first sink it can find.
3. Writes `filter-chain.conf` and starts `pipewire -c` in its own session, so it survives the window closing.
4. Waits up to 4 seconds for `fxlinux_sink` to show up in `pactl`. If it doesn't, it kills the process and tries once more without the limiter if it had one.
5. Sets `fxlinux_sink` as the default and moves apps that are already playing onto it.

Stop (`engine.stop`) ends the process and sets the remembered output as the default again.

Changing a slider, the preset or the device runs start again with the new values. That is why there can be a short gap.

## Files

| File | What |
|---|---|
| `~/.config/fxlinux/settings.json` | slider values, preset, chosen device |
| `~/.config/fxlinux/state.json` | process id of the engine and the output to restore |
| `$XDG_RUNTIME_DIR/fxlinux/filter-chain.conf` | the generated config, rewritten on every change |
| `$XDG_RUNTIME_DIR/fxlinux/engine.log` | output of the engine process |

If `XDG_RUNTIME_DIR` isn't set, the last two are under `/tmp/fxlinux-<uid>/fxlinux/` instead. The runtime files are gone after a reboot.

The engine is found again on the next start by checking that the saved process id is a `pipewire` process with this config in its command line, so a reused id isn't mistaken for it.

## Limits of the design

- It restarts to change a value. PipeWire can change filter controls on the fly, but this app doesn't use that yet.
- The limiter is the only dynamics processing. There is no compressor.
- Everything is stereo.
