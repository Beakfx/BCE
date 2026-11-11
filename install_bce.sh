#!/usr/bin/env bash
set -e

log() {
    echo "[BCE] $1"
}

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FLAME_DEST="/opt/Autodesk/shared/python/BCE"
USER_ROOT="$HOME/bce"

cd "$REPO_ROOT"

required_dirs=("docs" "flame_python" "matchbox" "resources/sounds" "templates")

for dir in "${required_dirs[@]}"; do
    if [ ! -d "$dir" ]; then
        log "Missing required source folder: $dir"
        log "Please run this installer from the BCE repo root."
        exit 1
    fi
done

if [ ! -d ".git" ]; then
    log "Installing from archive (no .git) — continuing from: $REPO_ROOT"
fi

# === ffmpeg: SAM only ===
# SAM sends its clip as an mp4 (stock Comfy Cloud has no way to load a frame sequence),
# and ffmpeg builds that mp4. The other nodes don't need it, so warn and carry on.
if ! command -v ffmpeg >/dev/null 2>&1; then
    log "ffmpeg not found. BCE SAM3 needs it; the other BCE nodes don't."
    log "To get it:"
    if [ "$(uname)" = "Darwin" ]; then
        echo "    brew install ffmpeg        (no Homebrew? see https://brew.sh)"
    else
        echo "    sudo dnf install -y epel-release"
        echo "    sudo /usr/bin/crb enable"
        echo "    sudo dnf install --nogpgcheck -y \\"
        echo "      https://mirrors.rpmfusion.org/free/el/rpmfusion-free-release-\$(rpm -E %rhel).noarch.rpm \\"
        echo "      https://mirrors.rpmfusion.org/nonfree/el/rpmfusion-nonfree-release-\$(rpm -E %rhel).noarch.rpm"
        echo "    sudo dnf install -y ffmpeg"
    fi
    log "(install.md, Getting ffmpeg, has the details.)"

    # No terminal to ask (scripted install): carry on, SAM waits for ffmpeg.
    if [ -t 0 ]; then
        echo
        echo "  c = continue without ffmpeg (no SAM3 for now; install it later, no need to re-run this)"
        echo "  q = quit now, install ffmpeg, then run this installer again"
        read -r -p "[BCE] c or q? " answer
        case "$answer" in
            c|C) log "Continuing without ffmpeg." ;;
            *)   log "Stopped. Install ffmpeg, then run ./install_bce.sh again."; exit 0 ;;
        esac
    else
        log "WARNING: continuing without ffmpeg. SAM3 won't run until it's installed."
    fi
else
    log "ffmpeg found: $(command -v ffmpeg)"
fi

log "Installing Flame Python hooks..."
sudo mkdir -p "$FLAME_DEST"
sudo rsync -a flame_python/ "$FLAME_DEST/"

log "Creating user BCE folders..."
mkdir -p \
    "$USER_ROOT/docs" \
    "$USER_ROOT/matchbox" \
    "$USER_ROOT/sounds" \
    "$USER_ROOT/templates" \
    "$USER_ROOT/templates/write_nodes" \
    "$USER_ROOT/templates/gui_versions" \
    "$USER_ROOT/config" \
    "$USER_ROOT/bce_jobs"

log "Installing docs..."
rsync -a docs/ "$USER_ROOT/docs/"

log "Installing matchbox files..."
rsync -a matchbox/ "$USER_ROOT/matchbox/"

log "Installing sounds..."
rsync -a resources/sounds/ "$USER_ROOT/sounds/"

log "Installing templates..."
rsync -a templates/ "$USER_ROOT/templates/"

log "Install complete."
log "Flame hooks installed to: $FLAME_DEST"
log "User files installed to: $USER_ROOT"
log "In Flame, open BCE > Setup and Config."
log "Set Work Root to: $USER_ROOT/bce_jobs"
log "Set Templates Dir to: $USER_ROOT/templates"
