# Main window (GTK4 + libadwaita)

import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import engine  # noqa: E402

APP_ID = "io.github.fxlinux.FxLinux"

SLIDERS = [
    ("fidelity", "Fidelity", "Restores treble and clarity (high shelf at 5.5 kHz)"),
    ("ambience", "Ambience", "Adds room feel with short cross-channel echoes"),
    ("surround", "Surround", "Widens the stereo image"),
    ("boost", "Dynamic Boost", "Volume boost up to +12 dB, peaks held by a limiter"),
    ("bass", "Bass", "Low-end boost (low shelf at 110 Hz)"),
]
CUSTOM = "Custom"


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="FxLinux", default_width=460, default_height=680)
        self.settings = engine.load_settings()
        self._guard = False
        self._timer = 0
        self._busy = False
        self._again = False

        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.power = Gtk.Switch(valign=Gtk.Align.CENTER, tooltip_text="Enable processing")
        header.pack_start(self.power)
        view.add_top_bar(header)

        page = Adw.PreferencesPage()
        self.status_group = Adw.PreferencesGroup(title="Status")
        self.status_row = Adw.ActionRow(title="Stopped", subtitle="Switch on to process system audio")
        self.status_group.add(self.status_row)
        page.add(self.status_group)

        general = Adw.PreferencesGroup(title="Sound")
        self.preset_row = Adw.ComboRow(title="Preset")
        names = list(engine.PRESETS) + [CUSTOM]
        self.preset_row.set_model(Gtk.StringList.new(names))
        self._preset_names = names
        general.add(self.preset_row)

        self.device_row = Adw.ComboRow(title="Output device")
        general.add(self.device_row)
        page.add(general)

        fx = Adw.PreferencesGroup(title="Effects")
        self.scales = {}
        for key, title, sub in SLIDERS:
            row = Adw.ActionRow(title=title, subtitle=sub)
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
            scale.set_hexpand(True)
            scale.set_size_request(160, -1)
            scale.set_valign(Gtk.Align.CENTER)
            scale.set_draw_value(True)
            scale.set_value_pos(Gtk.PositionType.RIGHT)
            scale.connect("value-changed", self.on_slider, key)
            row.add_suffix(scale)
            fx.add(row)
            self.scales[key] = scale
        page.add(fx)
        view.set_content(page)
        self.set_content(view)

        self.refresh_devices()
        self.load_into_ui()
        self.power.connect("notify::active", self.on_power)
        self.preset_row.connect("notify::selected", self.on_preset)
        self.device_row.connect("notify::selected", self.on_device)

        if engine.find_limiter() is None:
            self.scales["boost"].get_ancestor(Adw.ActionRow).set_subtitle(
                "Needs ladspa-swh-plugins for real boost (sudo dnf install ladspa-swh-plugins)")

        miss = engine.missing_tools()
        if miss:
            self.set_status("Missing: " + ", ".join(miss),
                            "Install pipewire and pulseaudio-utils (see README)")
            self.power.set_sensitive(False)
        elif engine.is_running():
            self._guard = True
            self.power.set_active(True)
            self._guard = False
            self.set_status("Running", "Processing system audio")

    # helpers
    def set_status(self, title, sub=""):
        self.status_row.set_title(title)
        self.status_row.set_subtitle(sub)

    def refresh_devices(self):
        self.sinks = engine.list_sinks()
        labels = ["Current default output"] + [d for _, d in self.sinks]
        self.device_row.set_model(Gtk.StringList.new(labels))

    def load_into_ui(self):
        self._guard = True
        for k, sc in self.scales.items():
            sc.set_value(self.settings["values"].get(k, 0))
        name = self.settings["preset"]
        self.preset_row.set_selected(self._preset_names.index(name) if name in self._preset_names
                                     else len(self._preset_names) - 1)
        idx = 0
        for i, (n, _) in enumerate(self.sinks, start=1):
            if n == self.settings["device"]:
                idx = i
        self.device_row.set_selected(idx)
        self.power.set_active(False)
        self._guard = False

    def save(self):
        engine.save_settings(self.settings)

    # events
    def on_slider(self, scale, key):
        if self._guard:
            return
        self.settings["values"][key] = int(scale.get_value())
        self.settings["preset"] = CUSTOM
        self._guard = True
        self.preset_row.set_selected(len(self._preset_names) - 1)
        self._guard = False
        self.schedule_apply()

    def on_preset(self, row, _p):
        if self._guard:
            return
        name = self._preset_names[row.get_selected()]
        self.settings["preset"] = name
        if name in engine.PRESETS:
            self.settings["values"] = dict(engine.PRESETS[name])
            self._guard = True
            for k, sc in self.scales.items():
                sc.set_value(self.settings["values"][k])
            self._guard = False
        self.schedule_apply()

    def on_device(self, row, _p):
        if self._guard:
            return
        i = row.get_selected()
        self.settings["device"] = self.sinks[i - 1][0] if i > 0 else ""
        self.schedule_apply()

    def on_power(self, sw, _p):
        if self._guard:
            return
        self.settings["enabled"] = sw.get_active()
        self.apply_now()

    # applying changes
    def schedule_apply(self):
        self.save()
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(350, self._debounced)

    def _debounced(self):
        self._timer = 0
        if self.power.get_active():
            self.apply_now()
        return False

    def apply_now(self):
        self.save()
        if self._busy:  # restart already running, go again when it ends
            self._again = True
            return
        self._busy = True
        enable = self.power.get_active()
        self.set_status("Starting..." if enable else "Stopping...")
        vals, dev = dict(self.settings["values"]), self.settings["device"]

        def work():
            ok, msg = engine.start(vals, dev) if enable else engine.stop()
            GLib.idle_add(self._done, enable, ok, msg)

        threading.Thread(target=work, daemon=True).start()

    def _done(self, enable, ok, msg):
        self._busy = False
        if getattr(self, "_again", False):
            self._again = False
            self.apply_now()
            return False
        if not ok:
            self._guard = True
            self.power.set_active(False)
            self._guard = False
            self.set_status("Failed to start", msg)
        elif enable:
            self.set_status("Running", msg)
        else:
            self.set_status("Stopped", "Original output restored")
        return False


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_activate(self):
        win = self.props.active_window or MainWindow(self)
        win.present()


def run():
    return App().run(None)
