# FxLinux

A system-wide audio enhancer for Fedora, with a one-window interface like FxSound's: five sliders, presets and an output picker. It sits between your apps and your speakers and processes everything you play.

It runs on PipeWire. The effects are built from PipeWire's own filter-chain plugins plus one limiter plugin for volume boost.

Not made by or connected to FxSound. The sound is similar in spirit, not identical.

## Install

Needs Fedora with PipeWire (the default since Fedora 34).

```
./install.sh --deps   # dnf install of everything below, asks for sudo
./install.sh          # copies the app to ~/.local, no root
fxlinux
```

`install.sh` puts the app in `~/.local/share/fxlinux`, a launcher in `~/.local/bin/fxlinux` and a menu entry in `~/.local/share/applications`. Make sure `~/.local/bin` is in your PATH.

What it needs:

| Package | Why |
|---|---|
| `python3-gobject`, `libadwaita` | the window |
| `pipewire`, `pipewire-utils` | the audio engine |
| `pulseaudio-utils` | `pactl`, used to switch the default output |
| `ladspa-swh-plugins` | the limiter behind Dynamic Boost. Without it the boost can't make the sound louder than the original |

## How to use it

1. Open FxLinux from the app menu, or run `fxlinux`.
2. Turn on the switch in the title bar. Your system sound now goes through FxLinux.
3. Pick a preset or move the sliders. Changes apply after a short pause (about a third of a second). The sound can drop out for a moment while it restarts.
4. Pick an output device if you don't want the current default.
5. Turn the switch off to stop. Your old default output comes back.

Closing the window does not stop the processing. Use the switch, or `fxlinux --stop`.

## Sliders

| Slider | What it does | Range |
|---|---|---|
| Fidelity | boosts treble (high shelf at 5.5 kHz) | 0 to +9 dB |
| Ambience | mixes in a short delayed copy of the opposite channel | 0 to 50% |
| Surround | widens the stereo image | 0 to 0.8 |
| Dynamic Boost | makes everything louder, peaks held by a limiter | 0 to +12 dB |
| Bass | boosts low end (low shelf at 110 Hz) | 0 to +12 dB |

Presets: Flat, Music, Movie, Gaming, Voice, Bass Boost. Moving a slider switches the preset to Custom. The exact values are in `docs/HOW_IT_WORKS.md`.

## Command line

```
fxlinux            # open the window
fxlinux --apply    # start with your saved settings, no window (for autostart)
fxlinux --stop     # stop and restore the previous output
```

To start it at login, add `fxlinux --apply` to Startup Applications.

Settings are saved in `~/.config/fxlinux/settings.json`.

## Notes and limits

- **Status: not run on a live system yet.** The config generator is checked by `tests/check_config.py`. The window, the PipeWire engine and the limiter plugin have not been run. If something fails, `docs/TROUBLESHOOTING.md` says where the log is.
- Dynamic Boost is a limiter, not a smart loudness processor. At high settings the sound gets denser and can distort. Without the plugin installed the app falls back to turning the output down, so strong presets come out quieter than with the switch off.
- Ambience is a short echo, not a reverb.
- Every slider change restarts the engine, so there can be a brief gap in the sound.
- Stereo only. No tray icon, no spectrum display.
- Strong Bass and Surround together on loud, wide recordings can still clip.
- Only Fedora was targeted. Other distros with PipeWire and `pactl` may work.

## Docs

- `docs/HOW_IT_WORKS.md` the signal chain, every formula, the files it writes, what start and stop do
- `docs/TROUBLESHOOTING.md` what to check when it fails, no sound, or stuck
- `docs/DEVELOPMENT.md` code layout, how to run and test it, how to add an effect
