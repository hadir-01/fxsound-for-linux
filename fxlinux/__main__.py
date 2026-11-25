import sys


def main():
    args = sys.argv[1:]
    if "--apply" in args:  # headless: start engine with saved settings (autostart)
        from . import engine
        s = engine.load_settings()
        ok, msg = engine.start(s["values"], s["device"])
        print(msg)
        return 0 if ok else 1
    if "--stop" in args:
        from . import engine
        print(engine.stop()[1])
        return 0
    if "--help" in args or "-h" in args:
        print("fxlinux            open the app\n"
              "fxlinux --apply    start processing with saved settings (no window)\n"
              "fxlinux --stop     stop processing and restore the previous output")
        return 0
    from .app import run
    return run()


if __name__ == "__main__":
    sys.exit(main())
