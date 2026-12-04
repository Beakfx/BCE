#!/usr/bin/env bash
set -e

log() {
    echo "[BCE] $1"
}

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FLAME_DEST="/opt/Autodesk/shared/python/BCE"
HOME_FILE="$FLAME_DEST/bce_home_location.txt"

# ~ and $USER, the same two the Flame hooks and make_build.sh expand when they read HOME_FILE.
expand_home() {
    local p="$1"
    p="${p/#\~/$HOME}"
    p="${p//\$\{USER\}/$USER}"
    p="${p//\$USER/$USER}"
    echo "$p"
}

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

# === BCE location: config, jobs, templates, docs, sounds, cloud tools ===
# One folder, anywhere (a network drive is fine): the jobs folder can fill a system drive.
# Kept as typed in HOME_FILE beside the hooks, so $USER can serve a shop: /mnt/nas/$USER/bce.
OLD_HOME_RAW="~/bce"
if [ -s "$HOME_FILE" ]; then OLD_HOME_RAW="$(head -n 1 "$HOME_FILE")"; fi
HOME_RAW="$OLD_HOME_RAW"

if [ -t 0 ]; then
    echo
    echo "  Location for BCE: config, jobs (these get big), templates, docs, cloud tools."
    echo "  Pick or type a folder and BCE goes in a bce folder inside it (/mnt/MEDIA -> /mnt/MEDIA/bce)."
    echo "  A network drive is fine. \$USER is allowed, e.g. /mnt/nas/\$USER"
    echo "  Enter keeps it, b opens a folder browser, or type a full path."
    read -r -e -p "[BCE] Location [$OLD_HOME_RAW]: " answer
    case "$answer" in
        "") ;;
        b|B)
            start="$(expand_home "$OLD_HOME_RAW")"
            [ -d "$start" ] || start="$HOME"
            if command -v kdialog >/dev/null 2>&1 && [ -n "$DISPLAY" ]; then
                picked="$(kdialog --getexistingdirectory "$start" 2>/dev/null)" && HOME_RAW="$picked"
            elif command -v zenity >/dev/null 2>&1 && [ -n "$DISPLAY" ]; then
                picked="$(zenity --file-selection --directory --title="Location for BCE" --filename="$start/" 2>/dev/null)" && HOME_RAW="$picked"
            else
                log "No folder browser here; type the path instead."
                read -r -e -p "[BCE] Location [$OLD_HOME_RAW]: " answer
                if [ -n "$answer" ]; then HOME_RAW="$answer"; fi
            fi
            ;;
        *) HOME_RAW="$answer" ;;
    esac
fi

HOME_RAW="${HOME_RAW%/}"
USER_ROOT="$(expand_home "$HOME_RAW")"
OLD_ROOT="$(expand_home "$OLD_HOME_RAW")"
case "$USER_ROOT" in
    /*) ;;
    *) log "Use a full path (starting with / or ~), not: $HOME_RAW"; exit 1 ;;
esac
# A new pick gets a bce folder made inside it, so BCE's folders never land loose among the
# user's: /mnt/MEDIA -> /mnt/MEDIA/bce. Left as is: a path already ending in /bce, and a folder
# with a config/ in it (an earlier BCE location).
if [ "$USER_ROOT" != "$OLD_ROOT" ] && [ "$(basename "$USER_ROOT")" != "bce" ] && [ ! -d "$USER_ROOT/config" ]; then
    HOME_RAW="$HOME_RAW/bce"
    USER_ROOT="$USER_ROOT/bce"
fi
mkdir -p "$USER_ROOT" || { log "Can't create $USER_ROOT. Check the path and permissions, then run again."; exit 1; }
log "BCE location: $USER_ROOT"

log "Installing Flame Python hooks..."
sudo mkdir -p "$FLAME_DEST"
sudo rsync -a flame_python/ "$FLAME_DEST/"
echo "$HOME_RAW" | sudo tee "$HOME_FILE" >/dev/null
sudo chmod 644 "$HOME_FILE"

# Moved location: bring the old config along, so Setup (API key, Comfy paths) isn't redone.
# Paths inside it that pointed into the old location are moved with it. Old jobs stay put.
if [ "$USER_ROOT" != "$OLD_ROOT" ] && [ -f "$OLD_ROOT/config/config.json" ] && [ ! -f "$USER_ROOT/config/config.json" ]; then
    answer="y"
    if [ -t 0 ]; then
        read -r -p "[BCE] Copy your config from $OLD_ROOT? Y/n " answer
    fi
    case "$answer" in
        n|N) log "Config not copied. Open BCE > Setup and Config in Flame to set it up." ;;
        *)
            mkdir -p "$USER_ROOT/config"
            python3 - "$OLD_ROOT" "$USER_ROOT" <<'EOF'
import json, os, sys
old, new = sys.argv[1], sys.argv[2]
with open(os.path.join(old, "config", "config.json"), encoding="utf-8") as f:
    cfg = json.load(f)
for key, value in cfg.items():
    if isinstance(value, str) and (value == old or value.startswith(old + "/")):
        cfg[key] = new + value[len(old):]
dst = os.path.join(new, "config", "config.json")
with open(dst, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=2)
    f.write("\n")
os.chmod(dst, 0o600)
EOF
            log "Config copied. Old jobs stay in $OLD_ROOT; delete them when you're done with them."
            ;;
    esac
fi

log "Creating user BCE folders..."
mkdir -p \
    "$USER_ROOT/docs" \
    "$USER_ROOT/sounds" \
    "$USER_ROOT/templates" \
    "$USER_ROOT/templates/write_nodes" \
    "$USER_ROOT/templates/gui_versions" \
    "$USER_ROOT/config" \
    "$USER_ROOT/bce_jobs"

log "Installing docs..."
rsync -a docs/ "$USER_ROOT/docs/"

# Matchbox: into Flame's own shader folder, one per installed Flame version (as Logik Portal
# does), so the BCE nodes show in the Matchbox bin and in Batch Search.
log "Installing Matchbox nodes into Flame's shader folders..."
found_flame=0
for shaders in /opt/Autodesk/presets/*/matchbox/shaders; do
    [ -d "$shaders" ] || continue
    sudo mkdir -p "$shaders/BCE"
    sudo rsync -a matchbox/ "$shaders/BCE/"
    log "  $shaders/BCE"
    found_flame=1
done
if [ "$found_flame" = 0 ]; then
    log "WARNING: no Flame shader folder found (/opt/Autodesk/presets/<version>/matchbox/shaders)."
    log "Install Flame, then run this installer again for the Matchbox nodes."
fi
for old_mbox in "$OLD_ROOT/matchbox" "$USER_ROOT/matchbox"; do
    if [ -d "$old_mbox" ]; then
        log "No longer used (Matchbox nodes live in Flame's shader folder now): $old_mbox"
    fi
    if [ "$OLD_ROOT" = "$USER_ROOT" ]; then break; fi
done

log "Installing sounds..."
rsync -a resources/sounds/ "$USER_ROOT/sounds/"

log "Installing templates..."
rsync -a templates/ "$USER_ROOT/templates/"

# === Cloud tools: make and deploy your own Comfy Build (nodes stock Comfy Cloud can't run) ===
# comfy-cli gets its own folder, made with a Flame Python (no system Python needed, and
# nothing is added to Flame's). BCE's launches never use it. Delete the folder to remove it.
# Pinned so docs/cloud_build.md keeps matching it.
COMFY_CLI_VERSION="1.29.0"
COMFY_CLI="$USER_ROOT/comfy_cli"

install_comfy_cli() {
    local py="" p
    for p in $(ls -d /opt/Autodesk/python/*/bin/python3 2>/dev/null | sort -Vr) python3.13 python3.12 python3.11 python3.10; do
        if "$p" -c 'import sys, venv, ensurepip; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
            py="$p"
            break
        fi
    done
    if [ -z "$py" ]; then
        log "WARNING: no Python 3.10 or later found. Cloud tools not installed."
        return
    fi
    log "Downloading comfy-cli $COMFY_CLI_VERSION (about 315 MB, a minute or two; no progress shown) ..."
    if "$py" -m venv --clear "$COMFY_CLI" && "$COMFY_CLI/bin/python" -m pip install -q --disable-pip-version-check "comfy-cli==$COMFY_CLI_VERSION"; then
        log "Cloud tools installed to: $COMFY_CLI"
    else
        log "WARNING: cloud tools did not install. The rest of BCE did; re-run this installer to try again."
    fi
}

if [ "$("$COMFY_CLI/bin/python" -c 'from importlib.metadata import version; print(version("comfy-cli"))' 2>/dev/null)" = "$COMFY_CLI_VERSION" ]; then
    log "Cloud tools found: $COMFY_CLI"
elif [ -t 0 ]; then
    echo
    echo "  Cloud tools (comfy-cli, about 315 MB in $COMFY_CLI)."
    echo "  They make and deploy your own Comfy Build: the cloud for nodes stock Comfy Cloud"
    echo "  can't run (the LTX nodes today, Alpha Gen among them; more to come)."
    echo "  Rendering on cloud? Press Enter. Local or LAN only? n."
    read -r -p "[BCE] Install them? Y/n " answer
    case "$answer" in
        n|N) log "Skipped cloud tools. Re-run this installer if you want them later." ;;
        *)   install_comfy_cli ;;
    esac
fi

log "Install complete."
log "Flame hooks installed to: $FLAME_DEST"
log "User files installed to: $USER_ROOT"
log "After installing a new Flame version, run this installer again (Matchbox nodes)."
log "In Flame, open BCE > Setup and Config."
log "Set Work Root to: $USER_ROOT/bce_jobs"
log "Set Templates Dir to: $USER_ROOT/templates"

# The Build is the step people miss: say it last, so it's the last thing on screen.
if [ -x "$COMFY_CLI/bin/comfy" ]; then
    echo
    log "Local files installed. Next, for cloud: build BCE's image on comfy.org and deploy it:"
    echo
    echo "    bash \"$REPO_ROOT/cloud_build/make_build.sh\""
    echo
    log "It asks before the deploy, the one step that bills. Guide: docs/cloud_build.md"
    echo
fi
