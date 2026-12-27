#!/bin/bash
# Generate the mobile app icon sources. Requires Python with Pillow.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$SCRIPT_DIR/generate-mobile-icon.py"
