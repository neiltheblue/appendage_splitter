#!/usr/bin/env bash
set -e

ADDON_ID="appendage_splitter"
ZIP_NAME="${ADDON_ID}.zip"

# 1. Package the extension zip (excluding dev, venv, git, and cache files)
rm -f "$ZIP_NAME"
zip -r "$ZIP_NAME" . \
  -x "*.git*" "*.zed*" "*.venv*" "*__pycache__*" "*.pyc" "pyrightconfig.json" "build_addon.sh" "*.zip"

echo "Built $ZIP_NAME"

# 2. Update the installed extension on disk
BLENDER_CMD="${BLENDER_BIN:-$(command -v blender || true)}"

if [ -n "$BLENDER_CMD" ]; then
  echo "Updating extension in Blender ($BLENDER_CMD)..."
  "$BLENDER_CMD" --command extension install-file -r user_default -e "$ZIP_NAME"
  echo "Updated and enabled '$ADDON_ID' in user_default repository."
else
  EXT_BASE="$HOME/.config/blender"
  LATEST_VER_DIR=$(find "$EXT_BASE" -maxdepth 1 -mindepth 1 -type d 2>/dev/null | sort -V | tail -n 1)

  if [ -n "$LATEST_VER_DIR" ]; then
    TARGET_DIR="$LATEST_VER_DIR/extensions/user_default/$ADDON_ID"
    rm -rf "$TARGET_DIR"
    mkdir -p "$TARGET_DIR"
    unzip -q "$ZIP_NAME" -d "$TARGET_DIR"
    echo "Extracted directly to $TARGET_DIR."
  else
    echo "Warning: 'blender' not found on PATH and no ~/.config/blender folder found."
    exit 1
  fi
fi

# 3. Signal any running Blender instance (if Blender Reload Listener is enabled)
python3 - << 'EOF'
import socket
try:
    with socket.create_connection(("127.0.0.1", 8089), timeout=0.3) as s:
        s.sendall(b"RELOAD")
    print("Signaled running Blender instance to reload scripts.")
except OSError:
    print("Note: Running Blender instance not listening on port 8089 (press F3 -> Reload Scripts in Blender).")
EOF
