import sys
from pathlib import Path


if __name__ == "__main__":
    if sys.argv[1:2] == ["--cli"]:
        # Windowed builds can start without console streams. Restore the bridge pipes.
        import os

        if sys.stdout is None:
            sys.stdout = os.fdopen(1, "w", encoding="utf-8", buffering=1)
        if sys.stderr is None:
            sys.stderr = sys.stdout
        sys.argv.pop(1)
        os.environ.setdefault("NUMBA_CACHE_DIR", str(Path.home() / "Library/Caches/LPA/numba"))
        from daw_podcast_automation.cli import main
    else:
        from daw_podcast_automation.gui import main
    raise SystemExit(main())
