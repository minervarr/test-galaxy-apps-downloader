#!/bin/sh
# Same as the ctest test, without CMake. GAD_SRC_DIR defaults to the sibling src_GalaxyAppsDownloader.
here=$(cd "$(dirname "$0")" && pwd)
GAD_SRC_DIR=${GAD_SRC_DIR:-$here/../src_GalaxyAppsDownloader}
[ -f "$GAD_SRC_DIR/galaxyapps/__init__.py" ] || { echo "src_GalaxyAppsDownloader not found at $GAD_SRC_DIR (set GAD_SRC_DIR)" >&2; exit 1; }
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$GAD_SRC_DIR:$here/cli exec python3 -B -m unittest discover -s "$here/tests" -t "$here/tests" -v
