# Troubleshooting

The app has not been run on a live system yet, so this page is mostly the places to look first. If you find a problem, the log and the generated config (below) are what you need.

## Where things are

```
$XDG_RUNTIME_DIR/fxlinux/engine.log          what the engine process printed
$XDG_RUNTIME_DIR/fxlinux/filter-chain.conf   the config it was started with
~/.config/fxlinux/settings.json              your settings
~/.config/fxlinux/state.json                 engine process id, output to restore
```

If `XDG_RUNTIME_DIR` is empty, use `/tmp/fxlinux-<uid>/fxlinux/` instead.

## The window doesn't open

Run `fxlinux` in a terminal and read the error. Check the Python side:

```
python3 -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); print("ok")'
```

If that fails, install `python3-gobject` and `libadwaita`. If the launcher isn't found, add `~/.local/bin` to your PATH.

## The switch turns itself off ("Failed to start")

The status line shows the end of the engine log. To see the whole thing, run the engine by hand and watch the output:

```
pipewire -c $XDG_RUNTIME_DIR/fxlinux/filter-chain.conf
```

Things to look for: a plugin that could not be loaded, a node or port name it doesn't know, or a config syntax error. If the problem is the limiter, the app already retries without it, and the status line says "Limiter failed to load".

## No sound

1. Turn the switch off, or run `fxlinux --stop`. If the sound comes back, the problem is in the chain.
2. Check what the default output is: `pactl get-default-sink`. If it still says `fxlinux_sink` with the engine stopped, set the real one back:
   ```
   pactl list short sinks
   pactl set-default-sink <name of your speakers>
   ```
3. Check that the output chosen in the window is the device you are listening on.

## Boost does nothing, or the status says "No limiter found"

The limiter plugin is missing:

```
sudo dnf install ladspa-swh-plugins
ls /usr/lib64/ladspa/fast_lookahead_limiter_1913.so
```

If the file is somewhere else, put its folder in `LADSPA_PATH` before starting the app. Then turn the switch off and on. The status should say "Limiter active".

## Crackling, or the sound is too dense

- Lower Dynamic Boost. A high boost makes the limiter work on almost every peak.
- Lower Bass or Surround. They add level before the limiter.
- If the crackling is a drop-out right after you moved a slider, that is the restart. It should pass in under a second.
- If it keeps crackling, use the restart (switch off, on). If it comes back, send the engine log.

## Stuck after a crash

If the engine is still running but the window is gone or confused:

```
fxlinux --stop
```

If that doesn't clear it:

```
pkill -f 'pipewire -c .*fxlinux/filter-chain.conf'
pactl set-default-sink <name of your speakers>
```

## Reset everything

```
fxlinux --stop
rm -r ~/.config/fxlinux
```

## Remove the app

```
fxlinux --stop
rm -r ~/.local/share/fxlinux ~/.config/fxlinux
rm ~/.local/bin/fxlinux ~/.local/share/applications/fxlinux.desktop
```
