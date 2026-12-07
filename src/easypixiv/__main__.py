"""Module entrypoint for `python -m easypixiv`."""

from __future__ import annotations

from easypixiv.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
