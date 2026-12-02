#!/usr/bin/env bash
# Make (or update) your own Comfy Build for the LTX nodes on cloud. See docs/cloud_build.md.
#
#   bash cloud_build/make_build.sh            push, release, deploy (first time and updates)
#   bash cloud_build/make_build.sh deploy     deploy the newest release again, e.g. after "no GPU free"
#   BCE_BUILD_NAME=bce-test bash cloud_build/make_build.sh     a second Build, kept apart
#
# Costs money only from the deploy step on, and asks first.

set -e

NAME="${BCE_BUILD_NAME:-bce}"
DEPLOYMENT="$NAME-h100"
GPU="h100-sxm"
REGION="anywhere"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMFY="$HOME/bce/comfy_cli/bin/comfy"
PY="$HOME/bce/comfy_cli/bin/python"
CONFIG="$HOME/bce/config/config.json"
BUILD_DIR="$HOME/bce/comfy_build/$NAME"
SPEC="$BUILD_DIR/comfy-build.yaml"
ANSWER="$BUILD_DIR/last_push.json"

log() { echo "[BCE] $1"; }
stop() { log "$1"; exit 1; }

[ -t 0 ] || stop "Run this in a terminal: it asks before anything costs money."
[ -x "$COMFY" ] || stop "Cloud tools not found. Run: bash install_bce.sh  and answer y to the cloud tools question."

# comfy-cli takes the key from the environment, so no separate sign-in. Same key as BCE Setup.
export DO_NOT_TRACK=1
if [ -z "$COMFY_CLOUD_API_KEY" ]; then
    COMFY_CLOUD_API_KEY=$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1])).get("cloud_api_key","").strip())' "$CONFIG" 2>/dev/null) || true
    export COMFY_CLOUD_API_KEY
fi
[ -n "$COMFY_CLOUD_API_KEY" ] || stop "No API key. In Flame: BCE > Setup and Config > API Key, Save, then run this again."

if [ "$1" != "deploy" ]; then
    # Your copy of the spec carries your Build's id. Keep the id, take everything else from this repo.
    mkdir -p "$BUILD_DIR"
    ID_LINES=""
    if [ -f "$SPEC" ]; then
        cp "$SPEC" "$SPEC.bak"
        ID_LINES=$(grep -E '^(id|syncedRevision):' "$SPEC" || true)
        log "Updating your Build '$NAME' (old spec kept as comfy-build.yaml.bak)"
    else
        log "Making a new Build '$NAME'"
    fi
    sed "s/^name: .*/name: $NAME/" "$REPO_ROOT/cloud_build/comfy-build.yaml" > "$SPEC"
    if [ -n "$ID_LINES" ]; then
        echo "$ID_LINES" >> "$SPEC"
    fi

    log "Pushing (free; about 34 KB goes up, Comfy fetches the models itself)..."
    "$COMFY" --json build push "$SPEC" --models-dir "$REPO_ROOT/comfy_nodes/models" \
        --custom-nodes-dir "$REPO_ROOT/comfy_nodes" > "$ANSWER" || { cat "$ANSWER"; stop "Push failed. Nothing was released or deployed."; }

    # The builder warns here about a model link it can't download. A release would be wasted.
    "$PY" - "$ANSWER" <<'PYEOF' || stop "Stopped before the release. Send Beak the lines above."
import json, sys
warnings = json.load(open(sys.argv[1]))["data"].get("warnings") or []
for w in warnings:
    print(f"[BCE] builder warning: {w['field']}: {w['reason']}")
sys.exit(any(w["field"].startswith("models[") for w in warnings))
PYEOF

    log "Cutting a release (free, uses one of your plan's release slots; 5 to 15 minutes)..."
    "$COMFY" build release create "$SPEC" --target linux/nvidia --watch || stop "Release failed. Nothing was deployed."
fi

[ -f "$SPEC" ] || stop "No Build '$NAME' here yet. Run without 'deploy' first."

echo
echo "  Next: deploy on $GPU. This starts billing on your Comfy account:"
echo "    - GPU time while a worker runs (about \$6.23/hr, 2026-11)"
echo "    - model storage, about \$15/month, until you DELETE the deployment (stopped still counts)"
read -r -p "[BCE] Deploy now? y/N " answer
case "$answer" in
    y|Y) ;;
    *) log "Not deployed. When ready: bash cloud_build/make_build.sh deploy"; exit 0 ;;
esac

# --min 0 always: 1 would keep a GPU billing around the clock.
# --no-editor: BCE only uses the API, so no extra CPU server for the web editor.
"$COMFY" deploy up "$SPEC" --name "$DEPLOYMENT" --gpu "$GPU" --region "$REGION" --min 0 --max 1 --no-editor || {
    log "Deploy didn't finish. It may still be starting, and billing. Check or stop it at platform.comfy.org, Deploy page."
    stop "To try again: bash cloud_build/make_build.sh deploy"
}

URL=$("$COMFY" --json deploy status "$SPEC" --deployment "$DEPLOYMENT" 2>/dev/null \
    | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["data"]["deployment"]["endpointUrl"])')

echo
read -r -p "[BCE] Deployed. Stop it for now? BCE starts it again when you launch a job. Y/n " answer
case "$answer" in
    n|N) log "Left running. With no jobs, the GPU shuts off by itself after a few minutes." ;;
    *)
        "$COMFY" deploy stop "$SPEC" --deployment "$DEPLOYMENT" || true
        "$COMFY" deploy status "$SPEC" --deployment "$DEPLOYMENT" || true
        log "Check that it says stopped (or stopping). If not, stop it at platform.comfy.org, Deploy page."
        ;;
esac

echo
log "Last step. In Flame: BCE > Setup and Config > Build Deployment, paste this and Save:"
echo
echo "    $URL"
echo
