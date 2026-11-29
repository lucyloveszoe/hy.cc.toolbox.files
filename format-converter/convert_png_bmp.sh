#!/usr/bin/env bash
# Recursively convert PNG/BMP -> JPEG (quality 70) under the given folder.
# Existing JPEGs are left untouched. Extra options are passed through,
# e.g. --dry-run or --quality 80.
#
# Usage: ./convert_png_bmp.sh <folder> [--dry-run] [--quality N]
set -euo pipefail

if [[ $# -lt 1 ]]; then
    echo "Usage: $0 <folder> [--dry-run] [--quality N]" >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/venv/bin/activate"
python "$SCRIPT_DIR/convert_to_jpeg.py" "$1" --mode convert --quality 70 "${@:2}"
