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
# BCE's location, as install_bce.sh wrote it beside the Flame hooks (~ and $USER allowed).
BCE_HOME="$HOME/bce"
HOME_FILE="/opt/Autodesk/shared/python/BCE/bce_home_location.txt"
if [ -s "$HOME_FILE" ]; then
    BCE_HOME="$(head -n 1 "$HOME_FILE")"
    BCE_HOME="${BCE_HOME/#\~/$HOME}"
    BCE_HOME="${BCE_HOME//\$\{USER\}/$USER}"
    BCE_HOME="${BCE_HOME//\$USER/$USER}"
fi
COMFY="$BCE_HOME/comfy_cli/bin/comfy"
PY="$BCE_HOME/comfy_cli/bin/python"
CONFIG="$BCE_HOME/config/config.json"
BUILD_DIR="$BCE_HOME/comfy_build/$NAME"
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
    # The push's upload events are machine-readable JSON: keep them in a file, show them only on failure.
    "$COMFY" --json build push "$SPEC" --models-dir "$REPO_ROOT/comfy_nodes/models" \
        --custom-nodes-dir "$REPO_ROOT/comfy_nodes" > "$ANSWER" 2> "$BUILD_DIR/last_push_events.log" \
        || { cat "$BUILD_DIR/last_push_events.log" "$ANSWER"; stop "Push failed. Nothing was released or deployed."; }
    log "Pushed."

    # The builder warns here about a model link it can't download. A release would be wasted.
    "$PY" - "$ANSWER" <<'PYEOF' || stop "Stopped before the release. Send Beak the lines above."
import json, sys
warnings = json.load(open(sys.argv[1]))["data"].get("warnings") or []
for w in warnings:
    print(f"[BCE] builder warning: {w['field']}: {w['reason']}")
sys.exit(any(w["field"].startswith("models[") for w in warnings))
PYEOF

    log "Cutting a release (uses one of your plan's release slots; about 5 minutes)..."
    log "Comfy builds BCE's ComfyUI on its side; each step prints as it finishes:"
    RELEASE=$("$COMFY" --json build release create "$SPEC" --target linux/nvidia \
        | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["data"]["releaseId"])') \
        || stop "Release failed to start. Nothing was deployed."
    # comfy-cli's own --watch prints "building" every few seconds; read the release's log instead
    # and print a line per step, plus a heartbeat, so a quiet stretch doesn't look like a hang.
    "$PY" - "$COMFY" "$RELEASE" <<'PYEOF' || stop "Release failed. Nothing was deployed."
import json, subprocess, sys, time
comfy, release = sys.argv[1], sys.argv[2]
STEPS = [("cage self-check passed", "sandbox ready"), ("standalone python", "Python installed"),
         ("installed torch", "PyTorch installed"), ("custom node installed", "BCE's nodes installed"),
         ("installed the resolved lock", "packages installed"), ("ComfyUI booted", "ComfyUI starts with BCE's nodes: checked"),
         ("delta_stream", "image uploaded"), ("assemble succeeded", "image done")]
def cli(*args):
    out = subprocess.run([comfy, "--json", *args], capture_output=True, text=True).stdout
    try:
        return json.loads(out).get("data") or {}
    except ValueError:
        return {}
start, shown, last_print = time.time(), set(), time.time()
while True:
    log = cli("build", "release", "logs", release, "--target", "linux/nvidia").get("log", "")
    for key, words in STEPS:
        if key not in shown and key in log:
            shown.add(key)
            m, s = divmod(int(time.time() - start), 60)
            print(f"[BCE]   {m}:{s:02d}  {words}", flush=True)
            last_print = time.time()
    status = cli("build", "release", "show", release).get("status", "")
    if status == "complete":
        m, s = divmod(int(time.time() - start), 60)
        print(f"[BCE]   {m}:{s:02d}  release complete", flush=True)
        break
    if status in ("failed", "cancelled", "stopped"):
        print(f"[BCE] Release {status}. Its log: comfy build release logs {release} --target linux/nvidia")
        sys.exit(1)
    if time.time() - last_print > 60:
        m, s = divmod(int(time.time() - start), 60)
        print(f"[BCE]   {m}:{s:02d}  still building...", flush=True)
        last_print = time.time()
    time.sleep(10)
PYEOF
fi

[ -f "$SPEC" ] || stop "No Build '$NAME' here yet. Run without 'deploy' first."

echo
echo "  Next: deploy on $GPU. This starts billing on your Comfy account:"
echo "    - GPU time while a worker runs (about \$6.23/hr, 2026-11)"
echo "    - model storage, about \$15/month for each release you keep, until you delete it (stopped still counts)"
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

# Every release you keep bills its own model storage (about $15/month each), even unused.
# Old ones are only good for rolling back, so offer to delete the ones no deployment serves.
OLD=$("$PY" - "$COMFY" "$SPEC" <<'PYEOF'
import json, subprocess, sys
comfy, spec = sys.argv[1], sys.argv[2]
def cli(*args):
    out = subprocess.run([comfy, "--json", *args], capture_output=True, text=True).stdout
    return json.loads(out)["data"]
in_use = {d["releaseId"] for d in cli("deploy", "ls", spec)["deployments"]}
for r in cli("build", "release", "ls", spec)["releases"]:
    if r["id"] not in in_use:
        print(r["id"], r["version"])
PYEOF
) || OLD=""
if [ -n "$OLD" ]; then
    echo
    log "Older releases of '$NAME' that no deployment uses (each bills model storage, about \$15/month):"
    echo "$OLD" | while read -r id version; do echo "    v$version  $id"; done
    read -r -p "[BCE] Delete them? Y/n " answer
    case "$answer" in
        n|N) log "Kept. Delete them later at platform.comfy.org, Deploy page, or: $COMFY build release delete <id>" ;;
        *)
            echo "$OLD" | while read -r id version; do
                "$COMFY" build release delete "$id" --yes > /dev/null && log "Deleted v$version" \
                    || log "Couldn't delete v$version ($id). Delete it at platform.comfy.org, Deploy page."
            done
            ;;
    esac
fi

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
