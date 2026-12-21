#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

EXT_ID="appendage_splitter"
ZIP_NAME="${EXT_ID}.zip"
BLENDER_CMD="${BLENDER_BIN:-blender}"
RELOAD_HOST="${BLENDER_RELOAD_HOST:-127.0.0.1}"
RELOAD_PORT="${BLENDER_RELOAD_PORT:-8089}"

echo "=========================================="
echo " Updating & Reloading: ${EXT_ID}"
echo "=========================================="

echo "[1/4] Cleaning build artifacts..."
rm -f "$ZIP_NAME"
find . -maxdepth 3 -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true

echo "[2/4] Packaging ${ZIP_NAME}..."
STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGE_DIR"' EXIT
mkdir -p "$STAGE_DIR/$EXT_ID"

rsync -a . "$STAGE_DIR/$EXT_ID/" \
    --exclude ".git" \
    --exclude ".github" \
    --exclude ".zed" \
    --exclude ".venv" \
    --exclude "__pycache__" \
    --exclude "*.pyc" \
    --exclude "pyrightconfig.json" \
    --exclude "build_addon.sh" \
    --exclude "update_and_reload.sh" \
    --exclude "dev_reload_listener.py" \
    --exclude "*.zip"

(cd "$STAGE_DIR" && zip -rq "$SCRIPT_DIR/$ZIP_NAME" "$EXT_ID")
echo "      Built $ZIP_NAME"

echo "[3/4] Updating installed add-on in Blender..."
BLENDER_CFG_ROOT="$HOME/.config/blender"
LATEST_VER=""
if [ -d "$BLENDER_CFG_ROOT" ]; then
    LATEST_VER="$(ls -1 "$BLENDER_CFG_ROOT" | grep -E '^[0-9]+\.[0-9]+' | sort -V | tail -n 1 || true)"
fi

if [ -n "$LATEST_VER" ]; then
    MAJOR="$(echo "$LATEST_VER" | cut -d. -f1)"
    MINOR="$(echo "$LATEST_VER" | cut -d. -f2)"

    if [ "$MAJOR" -gt 4 ] || { [ "$MAJOR" -eq 4 ] && [ "$MINOR" -ge 2 ]; }; then
        if command -v "$BLENDER_CMD" >/dev/null 2>&1; then
            "$BLENDER_CMD" --command extension install-file -r user_default -e "$ZIP_NAME"
        else
            TARGET_DIR="$BLENDER_CFG_ROOT/$LATEST_VER/extensions/user_default/$EXT_ID"
            rm -rf "$TARGET_DIR"
            mkdir -p "$TARGET_DIR"
            cp -r "$STAGE_DIR/$EXT_ID/." "$TARGET_DIR/"
            echo "      Installed to Blender $LATEST_VER extensions: $TARGET_DIR"
        fi
    else
        TARGET_DIR="$BLENDER_CFG_ROOT/$LATEST_VER/scripts/addons/$EXT_ID"
        rm -rf "$TARGET_DIR"
        mkdir -p "$TARGET_DIR"
        cp -r "$STAGE_DIR/$EXT_ID/." "$TARGET_DIR/"
        echo "      Installed to Blender $LATEST_VER add-ons: $TARGET_DIR"
    fi
else
    echo "      Warning: No Blender config folder found in $BLENDER_CFG_ROOT"
fi

echo "[4/4] Triggering reload in running Blender instance..."
python3 -c "
import socket
try:
    with socket.create_connection(('${RELOAD_HOST}', ${RELOAD_PORT}), timeout=0.5) as s:
        s.sendall(b'RELOAD')
    print('      Sent RELOAD signal to Blender (${RELOAD_HOST}:${RELOAD_PORT}).')
except OSError:
    print('      Press F3 -> Reload Scripts in Blender to load changes.')
" 2>/dev/null || true

echo "Done!"
