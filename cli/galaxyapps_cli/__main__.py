"""Allow ``python -m galaxyapps``."""

from galaxyapps_cli.cli import main

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
