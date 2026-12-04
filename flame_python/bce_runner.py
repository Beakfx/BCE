#!/usr/bin/env python3

import glob
import io
import json
import os
import shutil
import signal
import subprocess
import tarfile
import socket
import struct
import sys
import time
import urllib.error
import urllib.request
import urllib.parse
import uuid


SERVER_ADDR = "127.0.0.1"
SERVER_PORT = 8188
SERVER_URL = "http://127.0.0.1:8188"

FRAME_TIMEOUT_MIN = 5  # per-frame timeout in minutes
FRAME_TIMEOUT_S = FRAME_TIMEOUT_MIN * 60
CLIP_TIMEOUT_MIN = 60  # whole-clip (LTX) jobs: one prompt, model load + 2-12 min render
CLIP_TIMEOUT_S = CLIP_TIMEOUT_MIN * 60

# Build deployments take one upload of at most 110 MB per request; stay well under it.
CHUNK_BYTES = 96_000_000
UPLOAD_LIMIT_BYTES = 110_000_000
MAX_CHUNKS = 128  # BCE Load Frames (Chunks) has chunk_01..chunk_128 (must match the node in the Build)

# Comfy's control plane: where a deployment is started and its status read.
DEPLOY_API_URL = "https://platformapi.comfy.org/deploy/v1"
DEPLOY_START_TIMEOUT_S = 30 * 60  # a first start stages ~45 GB of models
GPU_WAIT_S = 5 * 60  # no free GPU after this long: try the next deployment in the list

# The Flame side watches these in <job>/comfy/ for its progress and done/failed notices.
JOB_COMFY_DIR = ""  # set in main
LAST_ERROR = ""  # the first real error of the run, for failed.flag

# What is running where, so a cancel can stop it there too: a Cloud or Build job keeps
# billing after the runner quits. Filled in as each prompt/job is submitted.
REMOTE_JOB = {}


def log(text):
    global LAST_ERROR
    text = str(text).strip()

    if not LAST_ERROR and text.startswith(("ERROR: ", "Comfy error in ", "/prompt returned ")):
        LAST_ERROR = text.replace("ERROR: ", "", 1)

    noisy_prefixes = (
        "API_JSON=",
        "JOB_DIR=",
        "SRC_DIR=",
        "OUT_DIR=",
        "MANIFEST=",
        "SERVER_URL=",
        "MODE=",
        "COMFY_PY=",
        "COMFY_ROOT=",
        "MAIN=",
        "CLOUD_URL=",
        "source_image=",
        "input_blob=",
        "expected_output=",
        "comfy_pid=",
    )

    if text.startswith(noisy_prefixes):
        return

    if text == "server up":
        text = "SERVER UP"
    elif text.startswith("uploading cloud source image"):
        text = "UPLOAD OK"
    elif text.startswith("queued prompt_id="):
        text = "JOB SUBMITTED"
    elif text.startswith("history ready prompt_id="):
        return
    elif text.startswith("fetching history"):
        return
    elif text.startswith("downloading "):
        text = "WRITING OUTPUT"
    elif text.startswith("waiting for completion"):
        return
    elif text.startswith("waiting for cloud completion"):
        return
    elif text.startswith("waiting for local saved file"):
        return
    elif text.startswith("waiting for output file"):
        return
    elif text.startswith("iterations="):
        return
    elif text.startswith("iter=") and " seed=" in text:
        return
    elif text.startswith("iter=") and " complete -> " in text:
        parts = text.split()
        if parts:
            iter_part = parts[0]
            iter_num = iter_part.split("=")[1]
            text = f"FRAME {int(iter_num):d} COMPLETE"
    elif text == "ALL PASSES COMPLETE":
        return
    elif text == "DONE":
        text = "DONE"

    print(f"[BCE] {text}", flush=True)
    save_status(text)


# One line, swapped in whole, so the Flame side never reads half of it.
def save_status(text):
    if not JOB_COMFY_DIR:
        return
    path = os.path.join(JOB_COMFY_DIR, "status.txt")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(text.splitlines()[0][:200] if text else "")
    os.replace(path + ".tmp", path)


# A warning the artist must not miss: status.txt only holds the latest line, so these get their
# own file, and the Flame side posts each one.
def warn(text):
    log(f"WARNING: {text}")
    if JOB_COMFY_DIR:
        with open(os.path.join(JOB_COMFY_DIR, "warnings.txt"), "a", encoding="utf-8") as f:
            f.write(text + "\n")


def fail(text, code=1):
    log(f"ERROR: {text}")
    raise SystemExit(code)


# Every failed way out of the runner ends here (see the bottom of this file).
def save_failed_flag(error):
    if isinstance(error, SystemExit):
        reason = LAST_ERROR or f"exit code {error.code}"
    else:
        reason = LAST_ERROR or f"{type(error).__name__}: {error}"
    log(f"FAILED: {reason}")
    if JOB_COMFY_DIR:
        with open(os.path.join(JOB_COMFY_DIR, "failed.flag"), "w", encoding="utf-8") as f:
            f.write(reason + "\n")
    play_sound(sound_path("fail"))


# The sound setting as it is now, not at launch: an artist turns Done Sound on mid-render before
# leaving the building, or off during a run of quick SAM jobs. Unreadable config = the launch value.
def sound_path(kind):
    try:
        # BCE's location, as the installer wrote it beside the hooks (bce_lib reads the same file).
        bce_home = "~/bce"
        home_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bce_home_location.txt")
        if os.path.isfile(home_file):
            with open(home_file, "r", encoding="utf-8") as f:
                bce_home = f.read().strip() or bce_home
        config_path = os.path.join(os.path.expanduser(os.path.expandvars(bce_home)), "config", "config.json")
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        return str(cfg.get(f"{kind}_sound") or "").strip() if cfg.get(f"{kind}_sound_on", True) else ""
    except Exception:
        return os.environ.get(f"BCE_{kind.upper()}_SOUND")


# Play a sound file without waiting for it (Setup: Done Sound / Fail Sound). The artist may be
# across the room while a job renders. Empty path, a missing file or no player = silent.
# The player's errors land in runner.log, so a sound that won't play says why.
def play_sound(path):
    if not path or not os.path.isfile(path):
        return
    for player in ("aplay", "afplay"):  # Linux, Mac
        for d in os.environ.get("PATH", "").split(os.pathsep):
            if os.path.isfile(os.path.join(d, player)):
                subprocess.Popen([player, "-q", path] if player == "aplay" else [player, path],
                                 stdout=subprocess.DEVNULL, start_new_session=True)
                return


# An unclamped grade on the plate (-0.06 to 1.36, say) gives goop in the result that looks like a
# model problem. The first frame is enough: either a clamp is in the tree or it isn't. Runs before
# any GPU time. oiiotool is optional: a Comfy env with OpenImageIO has it, a cloud-only install may not.
def warn_plate_range(job_dir, comfy_py=""):
    frames = sorted(glob.glob(os.path.join(job_dir, "source_frame", "*.exr")))
    if not frames:
        return

    oiiotool = shutil.which("oiiotool")
    if not oiiotool and comfy_py:
        oiiotool = shutil.which("oiiotool", path=os.path.dirname(comfy_py))
    if not oiiotool:
        log("no oiiotool here, skipping the 0-1 range check")
        return

    low, high = 0.0, 1.0
    result = subprocess.run([oiiotool, "--stats", frames[0]], capture_output=True, text=True, timeout=120)
    for line in result.stdout.splitlines():
        parts = line.split()
        # "Stats Min: r g b a (float)": RGB only, alpha has its own rules.
        if line.strip().startswith("Stats Min:"):
            low = min([low] + [float(v) for v in parts[2:5]])
        elif line.strip().startswith("Stats Max:"):
            high = max([high] + [float(v) for v in parts[2:5]])

    if low < -0.002 or high > 1.002:
        warn(f"source range is {low:.2f} to {high:.2f}, outside 0-1. That can show up as goop in the result. Clamp it before the BCE node unless you meant it.")


def port_listening(host, port, timeout_s=0.5):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout_s):
            return True
    except Exception:
        return False


def workflow_failure_messages(mode):
    log("Comfy did not complete this workflow.")
    log("Open the workflow directly in ComfyUI, confirm it runs, then try BCE again.")
    log("See comfy_server.log for the ComfyUI error details.")

    if mode == "local" and port_listening("127.0.0.1", 8188, timeout_s=0.5):
        log("Local ComfyUI may still be running after this failed render.")
        log("Close or restart ComfyUI before trying again.")


def find_by_tag(wf, tag, class_type=None):
    for nid, node in (wf or {}).items():
        title = ((node.get("_meta") or {}).get("title") or "")
        if tag in title and (class_type is None or node.get("class_type") == class_type):
            return nid, node
    return None, None


def _next_api_node_id(api):
    max_id = 0

    for node_id in (api or {}).keys():
        node_id = str(node_id)
        if node_id.isdigit():
            max_id = max(max_id, int(node_id))

    return str(max_id + 1)


def _is_api_link(value, node_id, output_idx):
    return (
        isinstance(value, list)
        and len(value) == 2
        and str(value[0]) == str(node_id)
        and value[1] == output_idx
    )


def _is_bce_cloud_mask_invert(node):
    if not isinstance(node, dict):
        return False

    title = ((node.get("_meta") or {}).get("title") or "")
    return node.get("class_type") == "InvertMask" and "[BCE:CLOUD_MASK_INVERT]" in title


# Splice an InvertMask node between the [BCE:LOAD] mask output and its consumers
# Consumes API graph and load node id; mutates graph in place
def insert_invert_mask_after_loadimage_mask(api, load_id):
    if not isinstance(api, dict):
        return 0

    load_id = str(load_id)
    invert_id = None

    for node_id, node in api.items():
        if not _is_bce_cloud_mask_invert(node):
            continue

        inputs = node.get("inputs") or {}
        if _is_api_link(inputs.get("mask"), load_id, 1):
            invert_id = str(node_id)
            break

    consumers = []
    for node_id, node in list(api.items()):
        node_id = str(node_id)
        if node_id == load_id or node_id == invert_id:
            continue
        if not isinstance(node, dict):
            continue

        inputs = node.get("inputs") or {}
        if not isinstance(inputs, dict):
            continue

        for input_name, input_value in inputs.items():
            if _is_api_link(input_value, load_id, 1):
                consumers.append((inputs, input_name))

    if not consumers:
        return 0

    if invert_id is None:
        invert_id = _next_api_node_id(api)
        api[invert_id] = {
            "class_type": "InvertMask",
            "inputs": {
                "mask": [load_id, 1],
            },
            "_meta": {
                "title": "InvertMask [BCE:CLOUD_MASK_INVERT]",
            },
        }

    rewired = 0
    for inputs, input_name in consumers:
        inputs[input_name] = [invert_id, 0]
        rewired += 1

    return rewired


def configure_server(mode):
    global SERVER_ADDR, SERVER_PORT, SERVER_URL

    if mode == "lan":
        SERVER_ADDR = os.environ.get("BCE_LAN_HOST", "").strip() or "127.0.0.1"
        SERVER_PORT = int((os.environ.get("BCE_LAN_PORT", "").strip() or "8188"))
    else:
        SERVER_ADDR = "127.0.0.1"
        SERVER_PORT = 8188

    SERVER_URL = f"http://{SERVER_ADDR}:{SERVER_PORT}"


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_done_flag(done_flag_path):
    os.makedirs(os.path.dirname(done_flag_path), exist_ok=True)
    with open(done_flag_path, "w", encoding="utf-8") as f:
        f.write("[BCE] done\n")
    play_sound(sound_path("done"))


# Poll until ComfyUI HTTP server is accepting requests
# Consumes host/port/timeout; returns True when ready
def wait_for_comfy(host, port, timeout_seconds):
    t0 = time.time()
    url = f"http://{host}:{int(port)}/system_stats"

    while (time.time() - t0) < timeout_seconds:
        try:
            urllib.request.urlopen(url, timeout=1).read()
            log("server up")
            return True
        except Exception:
            time.sleep(0.25)

    log("ComfyUI did not become ready.")
    log("See comfy_server.log for the ComfyUI error details.")
    return False


def wait_for_server(timeout_s=30.0):
    if not wait_for_comfy(SERVER_ADDR, SERVER_PORT, timeout_s):
        fail("server did not come up", 10)


# Submit a Comfy API prompt and return the prompt_id
# Consumes graph dict; returns prompt_id string
def post_prompt(graph):
    payload = {
        "prompt": graph,
        "client_id": str(uuid.uuid4()),
    }

    req = urllib.request.Request(
        SERVER_URL + "/prompt",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    raw = urllib.request.urlopen(req, timeout=30).read()
    resp = json.loads(raw)

    prompt_id = resp.get("prompt_id")
    if not prompt_id:
        raise RuntimeError(f"no prompt_id: {resp}")

    REMOTE_JOB.update(kind="comfy", prompt_id=prompt_id)
    return prompt_id


# A crashed Comfy (out of memory, say) refuses the connection. Without this the runner sits out the
# whole timeout: up to an hour on a clip. Busy Comfy answers slowly but never refuses.
def stop_if_comfy_gone(url_error):
    if isinstance(url_error.reason, ConnectionRefusedError):
        raise RuntimeError("ComfyUI stopped during the render (crash or out of memory); see comfy_server.log")


def log_comfy_errors(history_entry):
    for kind, data in (history_entry.get("status") or {}).get("messages") or []:
        if kind == "execution_error":
            log(f"Comfy error in {data.get('node_type')}: {data.get('exception_message')}")


def wait_history(prompt_id, save_nid, timeout_s=FRAME_TIMEOUT_S):
    url = SERVER_URL + f"/history/{prompt_id}"
    t0 = time.time()
    last_log = 0
    comfy_error = False

    while (time.time() - t0) < timeout_s:
        try:
            raw = urllib.request.urlopen(url, timeout=10).read()
            hist = json.loads(raw)

            if prompt_id in hist:
                out = hist[prompt_id]
                outputs = out.get("outputs", {})
                node_out = (outputs or {}).get(str(save_nid)) or (outputs or {}).get(save_nid)

                if node_out is not None:
                    log(f"history ready prompt_id={prompt_id} save_nid={save_nid}")
                    return outputs

                if (out.get("status") or {}).get("status_str") == "error":
                    comfy_error = True
                    log_comfy_errors(out)
        except urllib.error.URLError as e:
            stop_if_comfy_gone(e)
        except Exception:
            pass

        if comfy_error:
            raise RuntimeError("Comfy reported an error on this workflow")

        now = time.time()
        if (now - last_log) >= 10:
            elapsed = int(now - t0)
            log(f"waiting for completion... {elapsed}s")
            last_log = now

        time.sleep(0.25)

    raise TimeoutError(f"timeout waiting for history on [BCE:SAVE] node {save_nid}")


def wait_prompt_done(prompt_id, timeout_s=FRAME_TIMEOUT_S):
    url = SERVER_URL + f"/history/{prompt_id}"
    t0 = time.time()
    last_log = 0

    while (time.time() - t0) < timeout_s:
        try:
            raw = urllib.request.urlopen(url, timeout=10).read()
            hist = json.loads(raw)

            if prompt_id in hist:
                log(f"history ready prompt_id={prompt_id}")
                log_comfy_errors(hist[prompt_id])
                return hist[prompt_id]
        except urllib.error.URLError as e:
            stop_if_comfy_gone(e)
        except Exception:
            pass

        now = time.time()
        if (now - last_log) >= 10:
            elapsed = int(now - t0)
            log(f"waiting for completion... {elapsed}s")
            last_log = now

        time.sleep(0.25)

    raise TimeoutError(f"timeout waiting for history prompt: {prompt_id}")


def get_save_info(wf):
    save_nid, n_save = find_by_tag(wf, "[BCE:SAVE]")

    if not n_save:
        raise RuntimeError("Could not find [BCE:SAVE] node")

    save_type = str(n_save.get("class_type") or "")

    if save_type == "SaveImage":
        out_ext = "png"
    elif save_type == "SaveImageAdvanced":
        out_ext = (n_save.get("inputs") or {}).get("format") or "png"
    elif save_type == "SaveEXR":
        out_ext = "exr"
    elif "RadianceDigitalCinemaWrite" in save_type or save_type == "BCESaveFrames":
        out_ext = "exr"
    else:
        raise RuntimeError(f"Unsupported [BCE:SAVE] node type: {save_type}")

    inputs = n_save.get("inputs") or {}
    raw_prefix = (inputs.get("filename_prefix") or "").strip()
    base_prefix = os.path.basename(raw_prefix)
    if base_prefix.endswith("."):
        base_prefix = base_prefix[:-1]
    if not base_prefix:
        base_prefix = "bce_out"

    return save_nid, save_type, base_prefix, out_ext


def patch_iter_graph(graph, save_nid, save_type, iter_idx):
    node = (graph or {}).get(str(save_nid)) or (graph or {}).get(save_nid)
    if not node:
        raise RuntimeError(f"Could not find save node in graph: {save_nid}")

    ins = node.get("inputs") or {}

    if save_type == "SaveEXR":
        ins["start_frame"] = int(iter_idx)
    elif "RadianceDigitalCinemaWrite" in save_type:
        ins["start_frame"] = int(iter_idx)
        ins["write_mode"] = "Sequence"
    elif save_type in ("SaveImage", "SaveImageAdvanced"):
        pass
    else:
        raise RuntimeError(f"Unsupported save_type: {save_type}")


def patch_seed_for_iteration(graph, seed_patch, seed):
    if not seed_patch:
        # Compatibility fallback only for old prepared jobs that do not have seed_patch.
        _nid, n_seed = find_by_tag(graph, "[BCE:SEED]")
        if n_seed:
            inputs = n_seed.get("inputs") or {}
            if "noise_seed" in inputs:
                inputs["noise_seed"] = int(seed)
                return
            if "seed" in inputs:
                inputs["seed"] = int(seed)
                return

        _nid, n_ksam = find_by_tag(graph, "[BCE:KSAMPLER]")
        if n_ksam:
            inputs = n_ksam.get("inputs") or {}
            if "noise_seed" in inputs:
                inputs["noise_seed"] = int(seed)
                return
            if "seed" in inputs:
                inputs["seed"] = int(seed)
                return

        raise RuntimeError("No seed patch target found")

    node_id = str(seed_patch.get("node_id"))
    input_name = str(seed_patch.get("input"))

    node = (graph or {}).get(node_id) or (graph or {}).get(int(node_id) if node_id.isdigit() else node_id)
    if not node:
        raise RuntimeError(f"Seed patch node not found: {node_id}")

    inputs = node.get("inputs") or {}
    if input_name not in inputs:
        raise RuntimeError(f"Seed patch input not found: node {node_id} input {input_name}")

    inputs[input_name] = int(seed)


def read_iterations(manifest_path):
    try:
        m = load_json(manifest_path)
        return int(((m.get("settings") or {}).get("iterations")) or 1)
    except Exception:
        return 1


def read_base_seed(manifest_path):
    m = load_json(manifest_path)
    seed = int(((m.get("seed") or {}).get("value")) or 0)

    if seed <= 0:
        raise RuntimeError("manifest seed.value is missing or zero")

    return seed


def read_seed_patch(manifest_path):
    m = load_json(manifest_path)
    seed = m.get("seed") or {}

    node_id = str(seed.get("node_id") or "").strip()
    input_name = str(seed.get("input") or "").strip()
    tag = str(seed.get("tag") or "").strip()

    if not node_id or not input_name:
        return None

    return {
        "tag": tag,
        "node_id": node_id,
        "input": input_name,
    }


def start_comfy_server(comfy_py, comfy_root, src_dir, out_dir, comfy_server_log):
    main_py = os.path.join(comfy_root, "main.py")

    cmd = [
        comfy_py,
        main_py,
        "--listen", SERVER_ADDR,
        "--port", str(SERVER_PORT),
        "--output-directory", out_dir,
        "--input-directory", src_dir,
        "--dont-print-server",
        "--disable-auto-launch",
        #"--force-fp16",
    ]

    log(f"COMFY_PY={comfy_py}")
    log(f"COMFY_ROOT={comfy_root}")
    log(f"MAIN={main_py}")
    log(f"SRC_DIR={src_dir}")
    log(f"OUT_DIR={out_dir}")

    os.makedirs(os.path.dirname(comfy_server_log), exist_ok=True)

    f = open(comfy_server_log, "w", encoding="utf-8")
    proc = subprocess.Popen(
        cmd,
        stdout=f,
        stderr=f,
        cwd=comfy_root,
    )

    return proc, f


def _shutdown_comfy(proc, proc_log):
    if proc is not None:
        try:
            proc.terminate()
        except Exception:
            pass

        try:
            proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

            try:
                proc.wait(timeout=3)
            except Exception:
                pass

    if proc_log is not None:
        try:
            proc_log.close()
        except Exception:
            pass


def download_view_file(view_url, rec, dst_path, default_type, headers=None):
    blob_name = rec.get("filename")
    if not blob_name:
        fail("output record missing filename", 57)

    blob_type = rec.get("type") or default_type
    blob_subfolder = rec.get("subfolder") or ""

    view_url = (
        f"{view_url}?filename={urllib.parse.quote(blob_name)}"
        f"&type={urllib.parse.quote(blob_type)}"
        f"&subfolder={urllib.parse.quote(blob_subfolder)}"
    )

    req = urllib.request.Request(
        view_url,
        headers=headers or {},
        method="GET",
    )

    with urllib.request.urlopen(req, timeout=180) as resp, open(dst_path, "wb") as f:
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)


# SAM Mask: Save Image returns one PNG per frame, in order. Store them as <base>.0001.png ...
# so the result .clip written at launch finds them. Local Comfy already wrote them into
# out_dir, so just rename; cloud downloads each one.
def store_sam_mattes(records, out_dir, result_name_base, view_url, headers=None):
    for i, rec in enumerate(records, start=1):
        dst = os.path.join(out_dir, f"{result_name_base}.{i:04d}.png")
        local = os.path.join(out_dir, rec.get("subfolder") or "", rec.get("filename") or "")
        if view_url is None and os.path.isfile(local):
            os.replace(local, dst)
        else:
            download_view_file(view_url or f"{SERVER_URL}/view", rec, dst, "output", headers=headers)
    log(f"stored {len(records)} matte frame(s) as {result_name_base}.####.png")


def _http_json(method, url, headers=None, data=None, timeout=120):
    req = urllib.request.Request(
        url,
        data=data,
        headers=headers or {},
        method=method,
    )

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()

    if not raw:
        return {}

    return json.loads(raw.decode("utf-8"))


def _multipart_form_data(fields, files):
    boundary = f"----BCEBoundary{uuid.uuid4().hex}"
    body = bytearray()

    for name, value in (fields or {}).items():
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        body.extend(str(value).encode("utf-8"))
        body.extend(b"\r\n")

    for name, file_info in (files or {}).items():
        filename, content, content_type = file_info
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode("utf-8")
        )
        body.extend(f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"))
        body.extend(content)
        body.extend(b"\r\n")

    body.extend(f"--{boundary}--\r\n".encode("utf-8"))

    return (
        bytes(body),
        f"multipart/form-data; boundary={boundary}",
    )


def _content_type_for_source(path):
    ext = os.path.splitext(path)[1].lower()

    if ext in (".tif", ".tiff"):
        return "image/tiff"
    if ext == ".png":
        return "image/png"

    return "application/octet-stream"


def log_history_filenames(value):
    if isinstance(value, dict):
        if "filename" in value:
            log(
                "history file: "
                f"filename={value.get('filename')} "
                f"type={value.get('type')} "
                f"subfolder={value.get('subfolder')}"
            )

        for child in value.values():
            log_history_filenames(child)
    elif isinstance(value, list):
        for child in value:
            log_history_filenames(child)


# Recursively locate the output file entry in a Comfy Cloud history response
# Consumes history value and expected prefix/ext; returns (filename, type, subfolder) or None
def find_cloud_output_file(history, result_name_base, ext="exr"):
    ext = str(ext or "").lower().lstrip(".")
    suffix = f".{ext}"
    files = []

    def walk(value):
        if isinstance(value, dict):
            if "filename" in value:
                files.append(value)

            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(history)

    exr_files = [
        item
        for item in files
        if str(item.get("filename") or "").lower().endswith(suffix)
    ]

    if not exr_files:
        names = [str(item.get("filename") or "") for item in files]
        compact = ", ".join(name for name in names if name)
        if not compact:
            compact = "(none)"
        raise RuntimeError(f"history has no .{ext} output files; filenames: {compact}")

    chosen = None
    for item in exr_files:
        if result_name_base in str(item.get("filename") or ""):
            chosen = item
            break

    if chosen is None:
        chosen = exr_files[0]

    return {
        "filename": chosen.get("filename"),
        "type": chosen.get("type") or "output",
        "subfolder": chosen.get("subfolder") or "",
    }


# Upload a still image or TIFF to Comfy Cloud input storage
# Consumes cloud URL, auth headers, file path; returns blob name
def upload_asset(cloud_url, auth_headers, input_path):
    with open(input_path, "rb") as f:
        source_bytes = f.read()

    upload_body, upload_ct = _multipart_form_data(
        fields={
            "type": "input",
            "overwrite": "true",
        },
        files={
            "image": (
                os.path.basename(input_path),
                source_bytes,
                _content_type_for_source(input_path),
            )
        },
    )

    upload_data = _http_json(
        "POST",
        f"{cloud_url}/api/upload/image",
        headers={
            **auth_headers,
            "Content-Type": upload_ct,
        },
        data=upload_body,
        timeout=120,
    )

    return upload_data.get("name")


# Upload an MP4 video to Comfy Cloud asset storage
# Consumes cloud URL, auth headers, file path; returns blob name
def upload_video(cloud_url, auth_headers, input_path):
    with open(input_path, "rb") as f:
        input_bytes = f.read()

    basename = os.path.basename(input_path)
    ext = os.path.splitext(input_path)[1]

    upload_body, upload_ct = _multipart_form_data(
        fields={
            "tags": "input,video",
            "name": basename,
            "mime_type": "video/mp4",
        },
        files={
            "file": (
                basename,
                input_bytes,
                "video/mp4",
            )
        },
    )

    upload_data = _http_json(
        "POST",
        f"{cloud_url}/api/assets",
        headers={
            **auth_headers,
            "Content-Type": upload_ct,
        },
        data=upload_body,
        timeout=120,
    )

    # Cloud renamed asset_hash to hash (2026-10); the display name alone doesn't resolve.
    blob = upload_data.get("asset_hash") or upload_data.get("hash") or upload_data.get("name")
    if not blob:
        return None

    if blob.startswith("blake3:"):
        blob = blob.split(":", 1)[1]
    if not os.path.splitext(blob)[1]:
        blob += ext

    return blob


# Execute a BCE job against the local or LAN ComfyUI server
# Consumes API JSON path and Comfy config; starts server if needed, runs prompt, saves result
def run_local(api_json, comfy_py, comfy_root):
    mode = os.environ.get("BCE_BACKEND_MODE", "local").strip().lower()

    job_dir = os.path.dirname(os.path.dirname(api_json))
    src_dir = os.path.join(job_dir, "source_frame")
    out_dir = os.path.join(job_dir, "comfy_out")
    manifest_path = os.path.join(job_dir, "manifest.json")
    comfy_dir = os.path.join(job_dir, "comfy")
    comfy_server_log = os.path.join(comfy_dir, "comfy_server.log")
    done_flag = os.path.join(comfy_dir, "done.flag")

    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(comfy_dir, exist_ok=True)

    log(f"API_JSON={api_json}")
    log(f"JOB_DIR={job_dir}")
    log(f"OUT_DIR={out_dir}")
    log(f"MANIFEST={manifest_path}")
    log(f"SERVER_URL={SERVER_URL}")
    log(f"MODE={mode}")

    manifest = load_json(manifest_path)

    # --- SAM (local only) ---
    if mode == "local" and manifest.get("sam"):
        sam = manifest["sam"]
        transport_path = sam["transport_path"]
        fps = float(sam.get("fps") or 0.0)
        next_action = sam.get("next_action", "render")
        files = manifest.get("files") or {}
        result_name_base = files.get("result") or ""

        if not os.path.isfile(transport_path):
            fail(f"SAM transport not found: {transport_path}", 41)

        input_dir = os.path.dirname(transport_path)
        transport_name = os.path.basename(transport_path)

        proc = None
        proc_log = None
        try:
            proc, proc_log = start_comfy_server(comfy_py, comfy_root, input_dir, out_dir, comfy_server_log)
            log(f"comfy_pid={proc.pid}")
            if not wait_for_comfy("127.0.0.1", 8188, 30.0):
                fail("local ComfyUI did not come up in 30s; see comfy_server.log", 10)

            graph = load_json(api_json)

            _nid, n_load = find_by_tag(graph, "[BCE:LOAD]")
            if not n_load:
                fail("Could not find [BCE:LOAD] node", 44)
            n_load["inputs"]["video"] = transport_name
            n_load["inputs"]["frame_load_cap"] = 0  # the transport movie holds just the range

            _nid, n_preview = find_by_tag(graph, "[BCE:PREVIEW]")
            if n_preview:
                n_preview["inputs"]["fps"] = fps

            _nid, n_save_node = find_by_tag(graph, "[BCE:SAVE]")
            if n_save_node and next_action == "render":
                n_save_node["inputs"]["filename_prefix"] = result_name_base

            try:
                prompt_id = post_prompt(graph)
            except urllib.error.HTTPError as e:
                err = e.read().decode("utf-8", errors="replace")
                log(f"/prompt returned {e.code}")
                log(err)
                workflow_failure_messages("local")
                raise SystemExit(30)
            except Exception as e:
                log(f"ERROR: {e}")
                workflow_failure_messages("local")
                raise SystemExit(30)

            log(f"queued prompt_id={prompt_id}")

            if next_action == "preview":
                output_tag = "[BCE:PREVIEW]"
                output_array = "images"
                output_default_type = "temp"
                local_name = f"{result_name_base}_preview.mp4"
                result_kind = "preview"
            else:
                output_tag = "[BCE:SAVE]"
                output_array = "images"
                output_default_type = "output"
                local_name = None
                result_kind = "matte"

            output_nid, output_node = find_by_tag(graph, output_tag)
            if not output_node:
                fail(f"Could not find {output_tag} node", 45)

            try:
                outputs = wait_history(prompt_id, output_nid, timeout_s=FRAME_TIMEOUT_S)
            except Exception as e:
                log(f"ERROR: {e}")
                workflow_failure_messages("local")
                raise SystemExit(31)

            node_out = (outputs or {}).get(str(output_nid)) or (outputs or {}).get(output_nid)
            if not node_out:
                fail(f"history missing output for {output_tag}", 55)
            records = node_out.get(output_array) or []
            if not records:
                fail(f"{output_tag} has no {output_array}", 56)
            rec = records[0]
            log("WRITING PREVIEW" if result_kind == "preview" else "WRITING MATTE")

            try:
                if result_kind == "matte":
                    store_sam_mattes(records, out_dir, result_name_base, None)
                    dst = os.path.join(out_dir, f"{result_name_base}.0001.png")
                else:
                    dst = os.path.join(out_dir, local_name)
                    download_view_file(f"{SERVER_URL}/view", rec, dst, output_default_type)
            except urllib.error.HTTPError as e:
                err = e.read().decode("utf-8", errors="replace")
                fail(f"download failed: HTTP {e.code} {err}", 58)
            except Exception as e:
                fail(f"download failed: {e}", 58)

            if not os.path.isfile(dst):
                fail(f"downloaded file missing: {dst}", 59)

            sam["last_prompt_id"] = prompt_id
            sam["last_result_kind"] = result_kind
            sam["last_result_movie"] = dst if result_kind == "preview" else ""
            sam["last_result_frames"] = len(records) if result_kind == "matte" else 0
            sam["last_result_display_name"] = rec.get("display_name", "")
            sam["last_result_blob"] = rec.get("filename", "")
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=2)

            save_done_flag(done_flag)
            log("DONE")

        finally:
            _shutdown_comfy(proc, proc_log)
        return

    # --- Whole clip (LTX Alpha) local and LAN ---
    if manifest.get("clip"):
        clip = manifest["clip"]
        frames = int(clip["frames"])
        frames_sent = int(clip["frames_sent"])

        proc = None
        proc_log = None
        try:
            if mode == "local":
                proc, proc_log = start_comfy_server(comfy_py, comfy_root, src_dir, out_dir, comfy_server_log)
                log(f"comfy_pid={proc.pid}")
                if not wait_for_comfy("127.0.0.1", 8188, 30.0):
                    fail("local ComfyUI did not come up in 30s; see comfy_server.log", 10)
            else:
                wait_for_server(timeout_s=30.0)

            graph = load_json(api_json)

            _nid, n_fps = find_by_tag(graph, "[BCE:FPS]")
            # A number node takes "value"; a Create Video node carries its own "fps".
            if n_fps and clip.get("fps"):
                key = "fps" if "fps" in n_fps["inputs"] else "value"
                n_fps["inputs"][key] = float(clip["fps"])

            _save_nid, _save_type, base_prefix, out_ext = get_save_info(graph)
            log(f"frames={frames} frames_sent={frames_sent} fps={clip.get('fps')}")

            try:
                prompt_id = post_prompt(graph)
            except urllib.error.HTTPError as e:
                err = e.read().decode("utf-8", errors="replace")
                log(f"/prompt returned {e.code}")
                log(err)
                workflow_failure_messages(mode)
                raise SystemExit(30)
            except Exception as e:
                log(f"ERROR: {e}")
                workflow_failure_messages(mode)
                raise SystemExit(30)

            log(f"queued prompt_id={prompt_id}")

            try:
                hist = wait_prompt_done(prompt_id, timeout_s=CLIP_TIMEOUT_S)
            except Exception as e:
                log(f"ERROR: {e}")
                workflow_failure_messages(mode)
                raise SystemExit(31)

            # A long job that errors in Comfy still lands in /history; say why instead of "missing frames".
            status = hist.get("status") or {}
            if status.get("status_str") == "error":
                workflow_failure_messages(mode)
                raise SystemExit(32)

            missing = [
                i for i in range(1, frames + 1)
                if not os.path.isfile(os.path.join(out_dir, f"{base_prefix}.{i:04d}.{out_ext}"))
            ]
            if missing:
                fail(f"expected Save Frames output missing: {len(missing)} of {frames} frames, first {missing[0]:04d}", 33)

            # 8n+1 padding frames never import; remove them so the folder matches the .clip.
            for i in range(frames + 1, frames_sent + 1):
                pad = os.path.join(out_dir, f"{base_prefix}.{i:04d}.{out_ext}")
                if os.path.isfile(pad):
                    os.remove(pad)

            # Old user templates with a Radiance Write leave an empty <prefix>_<timestamp>/ folder; tidy it.
            for name in os.listdir(out_dir):
                path = os.path.join(out_dir, name)
                if name.startswith(f"{base_prefix}_") and os.path.isdir(path) and not os.listdir(path):
                    os.rmdir(path)

            save_done_flag(done_flag)
            log(f"{frames} frames complete")
            log("DONE")

        finally:
            _shutdown_comfy(proc, proc_log)
        return

    # --- Image (Outpaint / Inpaint) local and LAN ---
    proc = None
    proc_log = None

    try:
        if mode == "local":
            proc, proc_log = start_comfy_server(
                comfy_py=comfy_py,
                comfy_root=comfy_root,
                src_dir=src_dir,
                out_dir=out_dir,
                comfy_server_log=comfy_server_log,
            )
            log(f"comfy_pid={proc.pid}")
            if not wait_for_comfy("127.0.0.1", 8188, 30.0):
                fail("local ComfyUI did not come up in 30s; see comfy_server.log", 10)
        elif mode == "lan":
            wait_for_server(timeout_s=30.0)
        else:
            fail(f"unsupported runner mode: {mode}", 22)

        iters = read_iterations(manifest_path)
        base_seed = read_base_seed(manifest_path)
        seed_patch = read_seed_patch(manifest_path)
        log(f"iterations={iters}")

        base = load_json(api_json)
        save_nid, save_type, base_prefix, out_ext = get_save_info(base)

        for i in range(1, iters + 1):
            graph = json.loads(json.dumps(base))
            seed = int(base_seed) + (i - 1)

            patch_seed_for_iteration(graph, seed_patch, seed)
            patch_iter_graph(graph, save_nid, save_type, i)

            expected_path = os.path.join(out_dir, f"{base_prefix}.{i:04d}.{out_ext}")

            log(f"iter={i:02d} seed={seed}")
            log(f"expected_output={expected_path}")

            try:
                prompt_id = post_prompt(graph)
            except urllib.error.HTTPError as e:
                err = e.read().decode("utf-8", errors="replace")
                log(f"/prompt returned {e.code}")
                log(err)
                workflow_failure_messages(mode)
                raise SystemExit(30)
            except Exception as e:
                log(f"ERROR: {e}")
                workflow_failure_messages(mode)
                raise SystemExit(30)

            log(f"queued prompt_id={prompt_id}")

            try:
                if "RadianceDigitalCinemaWrite" in save_type:
                    wait_prompt_done(prompt_id, timeout_s=FRAME_TIMEOUT_S)
                    if not os.path.isfile(expected_path):
                        raise RuntimeError(f"expected Radiance output missing: {expected_path}")
                else:
                    # Core save nodes name files <prefix>_00001_.exr in Comfy's output folder and
                    # say so in /history. Local Comfy's output folder is this job's comfy_out, so
                    # rename in place; a LAN render node keeps its own, so download it.
                    outputs = wait_history(prompt_id, save_nid, timeout_s=FRAME_TIMEOUT_S)
                    node_out = outputs.get(str(save_nid)) or outputs.get(save_nid) or {}
                    records = node_out.get("images") or []
                    if not records:
                        raise RuntimeError("history has no saved image for [BCE:SAVE]")
                    local = os.path.join(out_dir, records[0].get("subfolder") or "", records[0].get("filename") or "")
                    if mode == "local" and os.path.isfile(local):
                        os.replace(local, expected_path)
                    else:
                        download_view_file(f"{SERVER_URL}/view", records[0], expected_path, "output")
            except Exception as e:
                log(f"ERROR: {e}")
                workflow_failure_messages(mode)
                raise SystemExit(31)

            log(f"iter={i:02d} complete -> {os.path.basename(expected_path)}")

        save_done_flag(done_flag)
        log("ALL PASSES COMPLETE")
        log("DONE")

    finally:
        _shutdown_comfy(proc, proc_log)


#-------------------------------------
# Comfy Build deployment (whole-clip LTX jobs, v2 API)
#-------------------------------------


# Pack EXR frames into uncompressed tar chunks of whole frames, in memory.
# The cloud renames uploads to content hashes, so a folder of frames loses its
# order; names inside a tar survive. Fixed header fields make the same frames
# give the same bytes, so a re-launch uploads nothing new (the cloud dedups by hash).
EXR_MAGIC = 20000630
EXR_MULTIPART = 0x1000
EXR_LONG_NAMES = 0x400


# Read a multi-part scanline EXR as raw parts, without decoding pixels.
# Consumes an EXR path; returns ([(header attributes, chunks), ...], version), or None for a single-part file
def read_exr_parts(path):
    with open(path, "rb") as f:
        b = f.read()
    magic, version = struct.unpack_from("<ii", b, 0)
    if magic != EXR_MAGIC:
        fail(f"not an EXR: {path}", 41)
    if not version & EXR_MULTIPART:
        return None

    # Headers: attributes (name\0 type\0 size value) up to an empty name; an empty header ends the list.
    pos = 8
    headers = []
    while b[pos] != 0:
        attrs = []
        while b[pos] != 0:
            name_end = b.index(b"\0", pos)
            type_end = b.index(b"\0", name_end + 1)
            size = struct.unpack_from("<i", b, type_end + 1)[0]
            attrs.append((b[pos:name_end], b[name_end + 1:type_end], b[type_end + 5:type_end + 5 + size]))
            pos = type_end + 5 + size
        headers.append(attrs)
        pos += 1
    pos += 1

    # One offset table per part, in order. A multi-part chunk is part number, y, size, data;
    # the single-part form is the same without the part number, so that's what we keep.
    parts = []
    for attrs in headers:
        values = {name: value for name, _type, value in attrs}
        if not values[b"type"].startswith(b"scanlineimage"):
            fail(f"{os.path.basename(path)}: only scanline EXR parts can be split", 41)
        count = struct.unpack("<i", values[b"chunkCount"])[0]
        offsets = struct.unpack_from(f"<{count}Q", b, pos)
        pos += 8 * count
        chunks = [b[o + 4:o + 12 + struct.unpack_from("<i", b, o + 8)[0]] for o in offsets]
        parts.append((attrs, chunks))
    return parts, version


# Write one part as a plain single-part EXR; the compressed chunks are copied as they are.
# Consumes the output path, header attributes, chunks and the source version; replaces the file atomically
def write_exr_part(path, attrs, chunks, version):
    head = b"".join(
        name + b"\0" + typ + b"\0" + struct.pack("<i", len(value)) + value
        for name, typ, value in attrs
        if name not in (b"name", b"type", b"chunkCount")  # multi-part only
    ) + b"\0"
    offsets = []
    o = 8 + len(head) + 8 * len(chunks)
    for c in chunks:
        offsets.append(o)
        o += len(c)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(struct.pack("<ii", EXR_MAGIC, 2 | (version & EXR_LONG_NAMES)))
        f.write(head)
        f.write(struct.pack(f"<{len(chunks)}Q", *offsets))
        f.write(b"".join(chunks))
    os.replace(tmp, path)


# One EXR part as "name: channel, channel, ..." for the log (chlist = name\0 + 16 bytes, ends on \0)
# Consumes a part's header attributes; returns a string
def exr_part_summary(attrs):
    values = {name: value for name, _type, value in attrs}
    chlist = values.get(b"channels", b"")
    channels = []
    pos = 0
    while pos < len(chlist) and chlist[pos] != 0:
        end = chlist.index(b"\0", pos)
        channels.append(chlist[pos:end].decode(errors="replace"))
        pos = end + 1 + 16
    return f"{values.get(b'name', b'?').decode(errors='replace')}: {', '.join(channels)}"


# The clean frame (Clean Plate, Clean Masked) arrives as the second layer of every plate EXR (one
# Multi-Channel Write in Flame). Pull it out of the first frame into <keyframe>.exr, then rewrite every
# frame as plate only: half the disk straight away, and the cloud upload is back to plate size.
# Clean Masked's matte has to stay with the plate as its alpha, so a third part (Flame writing the
# matte as its own part) stops the job rather than quietly dropping the matte.
# Consumes job dir and manifest; writes source_frame/<keyframe name_base>.exr
def split_keyframe_layer(job_dir, manifest):
    keyframe = manifest.get("keyframe")
    if not keyframe:
        return
    src_dir = os.path.join(job_dir, "source_frame")
    source = (manifest.get("files") or {}).get("source")
    key_path = os.path.join(src_dir, f"{keyframe['name_base']}.exr")

    t0 = time.time()
    split = 0
    for path in sorted(glob.glob(os.path.join(src_dir, f"{source}.*.exr"))):
        read = read_exr_parts(path)
        if read is None:
            continue  # already plate only
        parts, version = read
        if split == 0:
            log(f"{os.path.basename(path)} layers: " + "; ".join(exr_part_summary(attrs) for attrs, _chunks in parts))
        if len(parts) < 2:
            fail(f"{os.path.basename(path)} has one layer; the Clean Frame layer is missing", 41)
        if len(parts) > 2:
            fail(f"{os.path.basename(path)} has {len(parts)} layers, BCE expects plate + keyframe (see layers above)", 41)
        if split == 0:
            write_exr_part(key_path, *parts[1], version)
        write_exr_part(path, *parts[0], version)
        split += 1

    if not os.path.isfile(key_path):
        fail(f"a Clean Frame was plugged in, but no keyframe layer was found in {src_dir}", 41)
    if split:
        log(f"keyframe {os.path.basename(key_path)} split out; {split} frames now plate only ({time.time() - t0:.1f}s)")


def pack_frame_chunks(paths):
    chunks = []
    group = []
    size = 0
    for path in paths:
        frame_size = os.path.getsize(path) + 1024  # tar header + padding
        if group and size + frame_size > CHUNK_BYTES:
            chunks.append(group)
            group, size = [], 0
        group.append(path)
        size += frame_size
    if group:
        chunks.append(group)

    # Say so before uploading anything: someone will send 8K.
    largest = max(os.path.getsize(path) for path in paths)
    if largest > UPLOAD_LIMIT_BYTES:
        fail(f"source too big for cloud: one frame is {largest / 1e6:.0f} MB, an upload takes {UPLOAD_LIMIT_BYTES / 1e6:.0f} MB. Crop it, or render local.", 42)
    if len(chunks) > MAX_CHUNKS:
        total = sum(os.path.getsize(path) for path in paths)
        fail(f"source too big for cloud: {total / 1e9:.1f} GB, BCE Load Frames takes about {MAX_CHUNKS * CHUNK_BYTES / 1e9:.1f} GB. Crop it, shorten the range, or render local.", 42)

    for group in chunks:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for path in group:
                info = tarfile.TarInfo(os.path.basename(path))
                info.size = os.path.getsize(path)
                info.mtime = 0
                info.mode = 0o644
                with open(path, "rb") as f:
                    tar.addfile(info, f)
        yield buf.getvalue()


def build_upload(base, headers, name, data):
    # file_path must come before the file: the server stops reading fields at "file".
    body, content_type = _multipart_form_data(
        fields={"content_type": "application/x-tar", "file_path": name},
        files={"file": (name, data, "application/x-tar")},
    )
    asset = _http_json(
        "POST",
        f"{base}/api/v2/assets",
        headers={**headers, "Content-Type": content_type, "Idempotency-Key": str(uuid.uuid4())},
        data=body,
        timeout=600,
    )
    return asset["id"]


# A stopped deployment takes no jobs: start it and wait until it is ready.
# It scales to zero workers when idle (--min 0), so leaving it ready costs no GPU time.
# Returns False when it sits in Comfy's start queue or waits for a GPU too long and another
# deployment is next in the list; that deployment is stopped again so it can't grab a card
# later and bill while the job runs somewhere else. The last one in the list keeps waiting
# (up to DEPLOY_START_TIMEOUT_S): giving up there would only fail the job sooner.
def build_ensure_running(deployment, api_key, has_next):
    # The control plane takes an account key as X-API-Key; a sign-in token as Bearer.
    if api_key.startswith("comfyui-"):
        headers = {"X-API-Key": api_key}
    else:
        headers = {"Authorization": f"Bearer {api_key}"}
    url = f"{DEPLOY_API_URL}/deployments/{deployment}"

    record = _http_json("GET", url, headers=headers, timeout=60)
    status = record.get("status")
    # Artists see these lines: the deployment's own name (bce-h100), not its dep-... id.
    name = record.get("name") or deployment
    if status == "ready":
        return True
    if status in ("stopped", "failed"):
        log(f"cloud GPU {name} is off; starting it (about a minute)")
        _http_json("POST", f"{url}/start", headers=headers, data=b"", timeout=60)
        record = _http_json("GET", url, headers=headers, timeout=60)
        status = record.get("status")

    t0 = time.time()
    gpu_wait_since = None
    last_log = 0
    while status != "ready":
        if status in ("stop_failed", "unhealthy"):
            fail(f"cloud GPU {name} is {status}; check it at platform.comfy.org, Deploy page", 24)
        if (time.time() - t0) > DEPLOY_START_TIMEOUT_S:
            fail(f"cloud GPU {name} still {status} after {DEPLOY_START_TIMEOUT_S // 60} min", 24)

        # Staging models on a first start is real work; only time spent waiting counts: in Comfy's
        # start queue ("queued", 8 min on 2026-11-12) or for a GPU.
        step = (record.get("progress") or {}).get("step")
        if status == "queued" or step == "waiting_for_worker":
            gpu_wait_since = gpu_wait_since or time.time()
            if has_next and (time.time() - gpu_wait_since) > GPU_WAIT_S:
                gpu = (record.get("computeConfig") or {}).get("gpuClass")
                region = (record.get("computeConfig") or {}).get("region")
                log(f"cloud GPU {name} still {status} {step or ''} after {GPU_WAIT_S // 60} min ({gpu}, {region}); stopping it, trying the next one")
                _http_json("POST", f"{url}/stop", headers=headers, data=b"", timeout=60)
                return False
        else:
            gpu_wait_since = None

        if (time.time() - last_log) >= 30:
            log(f"cloud GPU {name} {status} ({int(time.time() - t0)}s)")
            last_log = time.time()
        time.sleep(10)
        record = _http_json("GET", url, headers=headers, timeout=60)
        status = record.get("status")

    log(f"cloud GPU {name} ready ({int(time.time() - t0)}s)")
    return True


# Submit, retrying only while the deployment is still waking up (429). Never resubmit
# after a timeout: the job may exist, and a second submit is a second billed job.
def build_submit(base, headers, graph):
    body = json.dumps({"workflow": graph}).encode("utf-8")
    key = str(uuid.uuid4())
    t0 = time.time()
    while True:
        try:
            return _http_json(
                "POST",
                f"{base}/api/v2/jobs",
                headers={**headers, "Content-Type": "application/json", "Idempotency-Key": key},
                data=body,
                timeout=120,
            )
        except urllib.error.HTTPError as e:
            if e.code != 429 or (time.time() - t0) > 900:
                err = e.read().decode("utf-8", errors="replace")
                fail(f"job submit refused: HTTP {e.code} {err[:1500]}", 30)
            wait = int(e.headers.get("Retry-After") or 15)
            log(f"deployment not ready yet (HTTP 429), retrying in {wait}s")
            time.sleep(wait)
            key = str(uuid.uuid4())  # a refused submit releases its key; a new one is cleaner


# Run a whole-clip job on our own Comfy Build deployment
# Consumes API JSON path; uploads frame chunks, submits, polls, downloads EXRs
def run_build(api_json):
    # One or more deployment ids, comma-separated, in order of preference (e.g. an RTX PRO 6000
    # deployment, then an H100 one of the same Build). The first that gets a GPU runs the job.
    # Comfy's site hands out the full https://<id>.run.comfy.app URL, so take that too: keep the id.
    deployments = [d.strip().split("//")[-1].split(".")[0] for d in os.environ.get("BCE_CLOUD_DEPLOYMENT", "").split(",") if d.strip()]
    api_key = os.environ.get("BCE_CLOUD_API_KEY", "").strip()
    if not deployments:
        fail("BCE_CLOUD_DEPLOYMENT not set (BCE Setup > Build Deployment)", 2)
    if not api_key:
        fail("BCE_CLOUD_API_KEY not set", 2)
    headers = {"Authorization": f"Bearer {api_key}"}

    job_dir = os.path.dirname(os.path.dirname(api_json))
    src_dir = os.path.join(job_dir, "source_frame")
    out_dir = os.path.join(job_dir, "comfy_out")
    manifest_path = os.path.join(job_dir, "manifest.json")
    done_flag = os.path.join(job_dir, "comfy", "done.flag")
    os.makedirs(out_dir, exist_ok=True)

    manifest = load_json(manifest_path)
    clip = manifest["clip"]
    files = manifest.get("files") or {}
    frames = int(clip["frames"])
    frames_sent = int(clip["frames_sent"])
    result_name_base = files.get("result") or ""

    log(f"API_JSON={api_json}")
    log(f"DEPLOYMENTS={', '.join(deployments)}")
    log(f"frames={frames} frames_sent={frames_sent} fps={clip.get('fps')}")

    graph = load_json(api_json)
    load_nid, n_load = find_by_tag(graph, "[BCE:LOAD]")
    save_nid, n_save = find_by_tag(graph, "[BCE:SAVE]")
    if not n_load or n_load.get("class_type") != "BCELoadFrames":
        fail("cloud needs [BCE:LOAD] on a BCE Load Frames node", 44)
    if not n_save or n_save.get("class_type") != "BCESaveFrames":
        fail("cloud needs [BCE:SAVE] on a BCE Save Frames node", 45)

    source_frames = sorted(
        os.path.join(src_dir, name) for name in os.listdir(src_dir)
        if name.startswith(f"{files.get('source')}.") and name.endswith(".exr")
    )[:frames_sent]
    if len(source_frames) < frames_sent:
        fail(f"only {len(source_frames)} of {frames_sent} source frames in {src_dir}", 41)

    for i, deployment in enumerate(deployments):
        if build_ensure_running(deployment, api_key, has_next=i < len(deployments) - 1):
            break
    base = f"https://{deployment}.run.comfy.app"
    log(f"BUILD={base}")

    # --- upload ---
    refs = []
    t0 = time.time()
    for i, data in enumerate(pack_frame_chunks(source_frames), 1):
        name = f"{result_name_base}_chunk{i:02d}.tar"
        asset_id = build_upload(base, headers, name, data)
        refs.append({"__type": "core/ASSET", "info": {"id": asset_id, "file_path": name}})
        log(f"uploaded chunk {i}: {len(data) / 1e6:.1f} MB ({int(time.time() - t0)}s so far)")

    # A keyframe loader (Clean Plate's clean frame) goes up as one more small chunk.
    key_nid, n_key = find_by_tag(graph, "[BCE:KEYFRAME]")
    if n_key:
        key_frames = sorted(glob.glob(n_key["inputs"]["source"]))[:1]
        if not key_frames:
            fail(f"no keyframe found at {n_key['inputs']['source']}", 41)
        name = f"{result_name_base}_key.tar"
        asset_id = build_upload(base, headers, name, next(pack_frame_chunks(key_frames)))
        n_key["class_type"] = "BCELoadFramesChunks"
        n_key["inputs"]["source"] = ""
        n_key["inputs"]["chunk_01"] = {"__type": "core/ASSET", "info": {"id": asset_id, "file_path": name}}
        log(f"uploaded keyframe {os.path.basename(key_frames[0])}")

    # --- patch for the worker ---
    # Graphs carry the small BCE Load Frames; its chunk-fed twin takes the uploads (one asset per input).
    n_load["class_type"] = "BCELoadFramesChunks"
    load_inputs = n_load["inputs"]
    load_inputs["source"] = ""
    load_inputs["frame_limit"] = frames_sent
    for i in range(1, MAX_CHUNKS + 1):
        load_inputs[f"chunk_{i:02d}"] = refs[i - 1] if i <= len(refs) else ""

    # Relative prefix = the worker's output folder, so the job reports (and returns) every frame.
    n_save["inputs"]["filename_prefix"] = result_name_base
    n_save["inputs"]["start_frame"] = 1

    _nid, n_fps = find_by_tag(graph, "[BCE:FPS]")
    # A number node takes "value"; a Create Video node carries its own "fps".
    if n_fps and clip.get("fps"):
        key = "fps" if "fps" in n_fps["inputs"] else "value"
        n_fps["inputs"][key] = float(clip["fps"])

    # --- submit and poll ---
    job = build_submit(base, headers, graph)
    job_id = job["id"]
    REMOTE_JOB.update(kind="build", url=f"{base}/api/v2/jobs/{job_id}/cancel", headers=headers)
    log(f"JOB SUBMITTED id={job_id}")

    t0 = time.time()
    last_log = 0
    while True:
        try:
            job = _http_json("GET", f"{base}/api/v2/jobs/{job_id}", headers=headers, timeout=60)
        except Exception as e:
            log(f"poll error (will retry): {e}")
            time.sleep(10)
            continue

        status = job.get("status")
        if status in ("succeeded", "failed", "canceled", "expired"):
            break
        if (time.time() - t0) > CLIP_TIMEOUT_S:
            fail(f"job {job_id} still {status} after {CLIP_TIMEOUT_MIN} min; cancel it in platform.comfy.org", 31)
        if (time.time() - last_log) >= 10:
            progress = job.get("progress") or {}
            # The Build says "running" for a job still waiting for a worker (cold start, or queued
            # behind another job); only a start time means a GPU has it.
            if not job.get("started_at"):
                log(f"waiting for GPU {int(time.time() - t0)}s")
            elif not progress.get("message") and 0 < int(progress.get("nodes_total") or 0) - 2 <= int(progress.get("nodes_done") or 0):
                # After the last node the Build decodes, writes and stores every frame with no node
                # name to show: minutes of a bare "running" on a long shot.
                log(f"saving results on the Build {int(time.time() - t0)}s")
            else:
                # Sampler progress as a percent: each new "%" is a new phase in the Flame console, so
                # every sampler step posts one line (8 steps = 8 lines). The Build's own overall value
                # counts nodes, so it reads 85% with the sampler (where the time goes) half done;
                # step/steps tracks the wait.
                steps = int(progress.get("steps") or 0)
                step = int(progress.get("step") or 0)
                done = f" {step * 100 // steps}%" if steps and 0 < step < steps else ""
                log(f"{status} {int(time.time() - t0)}s {progress.get('message') or ''}{done}")
            last_log = time.time()
        time.sleep(3)

    if status != "succeeded":
        error = job.get("error") or {}
        log(f"Comfy error in {error.get('class_type')}: {error.get('message')}")
        fail(f"job {job_id} {status}", 32)

    # --- download ---
    outputs = [o for o in job.get("outputs") or [] if str(o.get("node_id")) == str(save_nid)]
    log(f"getting results: {len(outputs)} frames")
    for n, o in enumerate(outputs, 1):
        if n == len(outputs) // 2:
            log("getting results: half done")
        name = os.path.basename(o["name"])
        with urllib.request.urlopen(o["url"], timeout=600) as resp, open(os.path.join(out_dir, name), "wb") as f:
            while chunk := resp.read(1 << 20):
                f.write(chunk)
    log(f"downloaded {len(outputs)} frames")

    missing = [
        i for i in range(1, frames + 1)
        if not os.path.isfile(os.path.join(out_dir, f"{result_name_base}.{i:04d}.exr"))
    ]
    if missing:
        fail(f"returned frames missing: {len(missing)} of {frames}, first {missing[0]:04d}", 33)

    # 8n+1 padding frames never import; remove them so the folder matches the .clip.
    for i in range(frames + 1, frames_sent + 1):
        pad = os.path.join(out_dir, f"{result_name_base}.{i:04d}.exr")
        if os.path.isfile(pad):
            os.remove(pad)

    save_done_flag(done_flag)
    log(f"{frames} frames complete")
    log("DONE")


# Execute a BCE job against Comfy Cloud
# Consumes API JSON path; uploads source, submits prompt, downloads result
def run_cloud(api_json):
    cloud_url = os.environ.get("BCE_CLOUD_URL", "").strip().rstrip("/")
    cloud_api_key = os.environ.get("BCE_CLOUD_API_KEY", "").strip()

    if not cloud_url:
        fail("BCE_CLOUD_URL not set", 2)
    if not cloud_api_key:
        fail("BCE_CLOUD_API_KEY not set", 2)

    job_dir = os.path.dirname(os.path.dirname(api_json))
    src_dir = os.path.join(job_dir, "source_frame")
    out_dir = os.path.join(job_dir, "comfy_out")
    manifest_path = os.path.join(job_dir, "manifest.json")
    comfy_dir = os.path.join(job_dir, "comfy")
    done_flag = os.path.join(comfy_dir, "done.flag")

    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(comfy_dir, exist_ok=True)

    log(f"API_JSON={api_json}")
    log(f"JOB_DIR={job_dir}")
    log(f"SRC_DIR={src_dir}")
    log(f"OUT_DIR={out_dir}")
    log(f"MANIFEST={manifest_path}")
    log(f"CLOUD_URL={cloud_url}")

    auth_headers = {"X-API-Key": cloud_api_key}
    manifest = load_json(manifest_path)

    # --- SAM cloud ---
    if manifest.get("sam"):
        sam = manifest["sam"]
        transport_path = sam["transport_path"]
        fps = float(sam.get("fps") or 0.0)
        next_action = sam.get("next_action", "render")
        files = manifest.get("files") or {}
        result_name_base = files.get("result") or ""

        if not os.path.isfile(transport_path):
            fail(f"SAM transport not found: {transport_path}", 41)

        log("UPLOAD TRANSPORT")
        try:
            uploaded_blob = upload_video(cloud_url, auth_headers, transport_path)
        except urllib.error.HTTPError as e:
            err = e.read().decode("utf-8", errors="replace")
            fail(f"upload failed: HTTP {e.code} {err}", 42)
        except Exception as e:
            fail(f"upload failed: {e}", 42)

        if not uploaded_blob:
            fail("upload response missing blob name", 43)

        graph = load_json(api_json)

        _nid, n_load = find_by_tag(graph, "[BCE:LOAD]")
        if not n_load:
            fail("Could not find [BCE:LOAD] node", 44)
        n_load["inputs"]["video"] = uploaded_blob
        n_load["inputs"]["frame_load_cap"] = 0  # the transport movie holds just the range

        _nid, n_preview = find_by_tag(graph, "[BCE:PREVIEW]")
        if n_preview:
            n_preview["inputs"]["fps"] = fps

        _nid, n_save_node = find_by_tag(graph, "[BCE:SAVE]")
        if n_save_node and next_action == "render":
            n_save_node["inputs"]["filename_prefix"] = result_name_base

        try:
            submit_data = _http_json(
                "POST",
                f"{cloud_url}/api/prompt",
                headers={**auth_headers, "Content-Type": "application/json"},
                data=json.dumps({"prompt": graph}).encode("utf-8"),
                timeout=120,
            )
        except urllib.error.HTTPError as e:
            err = e.read().decode("utf-8", errors="replace")
            # The workflow is fine, so skip the "open it in ComfyUI" advice: nothing ran.
            if e.code == 402:
                fail(f"Comfy Cloud: out of credits or no subscription, nothing ran. Check platform.comfy.org. ({err})", 48)
            workflow_failure_messages("cloud")
            fail(f"submit failed: HTTP {e.code} {err}", 48)
        except Exception as e:
            workflow_failure_messages("cloud")
            fail(f"submit failed: {e}", 48)

        prompt_id = submit_data.get("prompt_id")
        if not prompt_id:
            fail(f"submit response missing prompt_id: {submit_data}", 49)
        REMOTE_JOB.update(kind="cloud", prompt_id=prompt_id, url=cloud_url, headers=auth_headers)
        log("JOB SUBMITTED")

        t0 = time.time()
        status_data = None
        while (time.time() - t0) < FRAME_TIMEOUT_S:
            try:
                status_data = _http_json(
                    "GET",
                    f"{cloud_url}/api/job/{prompt_id}/status",
                    headers=auth_headers,
                    timeout=60,
                )
                status = status_data.get("status", "")
                if status in ("success", "completed", "failed", "error", "cancelled", "non_retryable_error"):
                    break
            except Exception:
                pass
            time.sleep(0.5)
        else:
            workflow_failure_messages("cloud")
            fail(f"timeout waiting for cloud status: {prompt_id}", 50)

        if not status_data:
            workflow_failure_messages("cloud")
            fail(f"no status data for prompt_id={prompt_id}", 51)
        if status_data.get("status") not in ("success", "completed"):
            err = status_data.get("error_message") or status_data
            workflow_failure_messages("cloud")
            fail(f"cloud run failed: {err}", 52)

        try:
            job_data = _http_json(
                "GET",
                f"{cloud_url}/api/jobs/{prompt_id}",
                headers=auth_headers,
                timeout=120,
            )
        except urllib.error.HTTPError as e:
            err = e.read().decode("utf-8", errors="replace")
            fail(f"job fetch failed: HTTP {e.code} {err}", 53)
        except Exception as e:
            fail(f"job fetch failed: {e}", 53)

        outputs = job_data.get("outputs") or {}

        if next_action == "preview":
            output_tag = "[BCE:PREVIEW]"
            output_array = "images"
            output_default_type = "temp"
            local_name = f"{result_name_base}_preview.mp4"
            result_kind = "preview"
        else:
            output_tag = "[BCE:SAVE]"
            output_array = "images"
            output_default_type = "output"
            local_name = None
            result_kind = "matte"

        output_nid, output_node = find_by_tag(graph, output_tag)
        if not output_node:
            fail(f"Could not find {output_tag} node", 45)
        node_out = (outputs or {}).get(str(output_nid)) or (outputs or {}).get(output_nid)
        if not node_out:
            fail(f"outputs missing node for {output_tag}: {output_nid}", 55)
        records = node_out.get(output_array) or []
        if not records:
            fail(f"{output_tag} has no {output_array}", 56)
        rec = records[0]
        log("WRITING PREVIEW" if result_kind == "preview" else "WRITING MATTE")

        try:
            if result_kind == "matte":
                store_sam_mattes(records, out_dir, result_name_base, f"{cloud_url}/api/view", headers=auth_headers)
                dst = os.path.join(out_dir, f"{result_name_base}.0001.png")
            else:
                dst = os.path.join(out_dir, local_name)
                download_view_file(f"{cloud_url}/api/view", rec, dst, output_default_type, headers=auth_headers)
        except urllib.error.HTTPError as e:
            err = e.read().decode("utf-8", errors="replace")
            fail(f"download failed: HTTP {e.code} {err}", 58)
        except Exception as e:
            fail(f"download failed: {e}", 58)

        if not os.path.isfile(dst):
            fail(f"downloaded file missing: {dst}", 59)

        sam["last_prompt_id"] = prompt_id
        sam["last_result_kind"] = result_kind
        sam["last_result_movie"] = dst if result_kind == "preview" else ""
        sam["last_result_frames"] = len(records) if result_kind == "matte" else 0
        sam["last_result_display_name"] = rec.get("display_name", "")
        sam["last_result_blob"] = rec.get("filename", "")
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)

        save_done_flag(done_flag)
        log("DONE")
        return

    # --- Image cloud (Outpaint / Inpaint) ---
    job_id_short = manifest.get("job_id_short")
    if not job_id_short:
        fail("manifest missing job_id_short", 40)

    files = manifest.get("files") or {}
    source_name_base = files.get("source")
    result_name_base = files.get("result")

    if not source_name_base:
        fail("manifest missing files.source", 40)

    if not result_name_base:
        fail("manifest missing files.result", 40)

    source_ext = files.get("source_ext")
    if not source_ext:
        comfy_api = manifest.get("comfy_api") or {}
        comfy_source_media = str(comfy_api.get("comfy_source_media") or "")
        _root, ext = os.path.splitext(comfy_source_media)
        source_ext = ext.lstrip(".")
    if not source_ext:
        fail("manifest missing files.source_ext", 40)

    src_image = os.path.join(src_dir, f"{source_name_base}.0001.{source_ext}")
    if not os.path.isfile(src_image):
        fail(f"cloud source image not found: {src_image}", 41)

    iters = read_iterations(manifest_path)
    base_seed = read_base_seed(manifest_path)
    seed_patch = read_seed_patch(manifest_path)
    log(f"iterations={iters}")
    log(f"source_image={src_image}")

    log("uploading cloud source image...")
    try:
        input_blob = upload_asset(cloud_url, auth_headers, src_image)
    except urllib.error.HTTPError as e:
        err = e.read().decode("utf-8", errors="replace")
        fail(f"upload failed: HTTP {e.code} {err}", 42)
    except Exception as e:
        fail(f"upload failed: {e}", 42)

    if not input_blob:
        fail("upload response missing blob name", 43)

    log(f"input_blob={input_blob}")

    base = load_json(api_json)

    load_nid, n_load = find_by_tag(base, "[BCE:LOAD]")
    if not n_load:
        fail("Could not find [BCE:LOAD] node", 44)

    if manifest.get("cloud_invert_loadimage_mask"):
        rewired = insert_invert_mask_after_loadimage_mask(base, load_nid)
        log(f"[BCE] cloud mask invert inserted: {rewired} connection(s)")

    save_nid, n_save = find_by_tag(base, "[BCE:SAVE]")
    if not n_save:
        fail("Could not find [BCE:SAVE] node", 45)

    save_inputs = n_save.get("inputs") or {}
    if "filename_prefix" not in save_inputs:
        fail("[BCE:SAVE] missing filename_prefix", 46)
    save_type = str(n_save.get("class_type") or "")

    for i in range(1, iters + 1):
        graph = json.loads(json.dumps(base))
        seed = int(base_seed) + (i - 1)

        patch_seed_for_iteration(graph, seed_patch, seed)
        patch_iter_graph(graph, save_nid, save_type, i)

        node_load = graph[str(load_nid)]
        load_inputs = node_load.get("inputs") or {}
        if "image" not in load_inputs:
            fail("[BCE:LOAD] missing image input", 47)
        load_inputs["image"] = input_blob

        node_save = graph[str(save_nid)]
        save_inputs = node_save.get("inputs") or {}
        if "RadianceDigitalCinemaWrite" in save_type:
            save_inputs["filename_prefix"] = result_name_base
            save_inputs["write_mode"] = "Sequence"
            save_inputs["output_path"] = ""
            save_inputs["start_frame"] = int(i)
        else:
            save_inputs["filename_prefix"] = result_name_base

        log(f"iter={i:02d} seed={seed}")
        log("submitting prompt...")

        try:
            submit_data = _http_json(
                "POST",
                f"{cloud_url}/api/prompt",
                headers={**auth_headers, "Content-Type": "application/json"},
                data=json.dumps({"prompt": graph}).encode("utf-8"),
                timeout=120,
            )
        except urllib.error.HTTPError as e:
            err = e.read().decode("utf-8", errors="replace")
            # The workflow is fine, so skip the "open it in ComfyUI" advice: nothing ran.
            if e.code == 402:
                fail(f"Comfy Cloud: out of credits or no subscription, nothing ran. Check platform.comfy.org. ({err})", 48)
            workflow_failure_messages("cloud")
            fail(f"submit failed: HTTP {e.code} {err}", 48)
        except Exception as e:
            workflow_failure_messages("cloud")
            fail(f"submit failed: {e}", 48)

        prompt_id = submit_data.get("prompt_id")
        if not prompt_id:
            fail(f"submit response missing prompt_id: {submit_data}", 49)
        REMOTE_JOB.update(kind="cloud", prompt_id=prompt_id, url=cloud_url, headers=auth_headers)

        log(f"queued prompt_id={prompt_id}")

        t0 = time.time()
        last_log = 0
        status_data = None

        while (time.time() - t0) < FRAME_TIMEOUT_S:
            try:
                status_data = _http_json(
                    "GET",
                    f"{cloud_url}/api/job/{prompt_id}/status",
                    headers=auth_headers,
                    timeout=60,
                )
                status = status_data.get("status", "")

                if status in ("success", "failed", "error", "cancelled", "non_retryable_error"):
                    log(f"status={status}")
                    break
            except Exception:
                pass

            now = time.time()
            if (now - last_log) >= 10:
                elapsed = int(now - t0)
                log(f"waiting for cloud completion... {elapsed}s")
                last_log = now

            time.sleep(0.5)
        else:
            workflow_failure_messages("cloud")
            fail(f"timeout waiting for cloud status: {prompt_id}", 50)

        if not status_data:
            workflow_failure_messages("cloud")
            fail(f"no status data for prompt_id={prompt_id}", 51)

        if status_data.get("status") != "success":
            err = status_data.get("error_message") or status_data
            workflow_failure_messages("cloud")
            fail(f"cloud run failed: {err}", 52)

        log("fetching history...")

        try:
            hist = _http_json(
                "GET",
                f"{cloud_url}/api/history_v2/{prompt_id}",
                headers=auth_headers,
                timeout=120,
            )
        except urllib.error.HTTPError as e:
            err = e.read().decode("utf-8", errors="replace")
            fail(f"history fetch failed: HTTP {e.code} {err}", 53)
        except Exception as e:
            fail(f"history fetch failed: {e}", 53)

        if not hist:
            fail("history response is empty", 54)

        log_history_filenames(hist)

        top_key = next(iter(hist.keys()))
        run_block = hist[top_key]

        outputs = run_block.get("outputs") or {}
        if "RadianceDigitalCinemaWrite" in save_type:
            out_file = find_cloud_output_file(hist, result_name_base, "exr")
            blob_name = out_file["filename"]
            blob_type = out_file["type"]
            blob_subfolder = out_file["subfolder"]
        else:
            node_out = outputs.get(str(save_nid)) or outputs.get(save_nid)
            if not node_out:
                fail(f"history missing save node outputs: {save_nid}", 55)

            images = node_out.get("images") or []
            if not images:
                fail("history save node has no images", 56)

            blob_name = images[0].get("filename")
            if not blob_name:
                fail("history image missing filename", 57)
            blob_type = images[0].get("type") or "output"
            blob_subfolder = images[0].get("subfolder") or ""

        dst_exr = os.path.join(out_dir, f"{result_name_base}.{i:04d}.exr")
        log(f"downloading {blob_name} -> {dst_exr}")

        view_url = (
            f"{cloud_url}/api/view"
            f"?filename={urllib.parse.quote(blob_name)}"
            f"&type={urllib.parse.quote(blob_type)}"
            f"&subfolder={urllib.parse.quote(blob_subfolder)}"
        )

        req = urllib.request.Request(
            view_url,
            headers=auth_headers,
            method="GET",
        )

        try:
            with urllib.request.urlopen(req, timeout=180) as resp, open(dst_exr, "wb") as f:
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
        except urllib.error.HTTPError as e:
            err = e.read().decode("utf-8", errors="replace")
            fail(f"download failed: HTTP {e.code} {err}", 58)
        except Exception as e:
            fail(f"download failed: {e}", 58)

        if not os.path.isfile(dst_exr):
            fail(f"downloaded file missing: {dst_exr}", 59)

        log(f"iter={i:02d} complete -> {os.path.basename(dst_exr)}")

    save_done_flag(done_flag)
    log("ALL PASSES COMPLETE")
    log("DONE")


# Runner entry point: dispatch to local or cloud backend from API JSON
# Reads manifest/config from env; calls run_local or run_cloud
# Local jobs take turns: each one starts and stops its own Comfy on port 8188, so a second one
# can't run beside the first. Each local runner drops a ticket in <jobs root>/.local_queue/ and
# waits until it is the oldest live ticket. Tickets of runners that died (or a reboot) don't count.
# The Flame side reads the same folder for "N ahead" and the queue cap.
QUEUE_PORT_WAIT_S = 60  # our turn but 8188 still busy this long = an everyday Comfy is on the port


def runner_alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    # After a reboot an old pid can belong to anything; make sure it's still a BCE runner.
    cmdline = f"/proc/{pid}/cmdline"
    if os.path.exists(cmdline):
        with open(cmdline, "rb") as f:
            return b"bce_runner" in f.read()
    return True


def live_tickets(queue_dir):
    tickets = []
    for name in sorted(os.listdir(queue_dir)):
        path = os.path.join(queue_dir, name)
        try:
            pid = int(load_json(path)["pid"])
        except Exception:
            continue  # half-written by another runner right now
        if runner_alive(pid):
            tickets.append(path)
        else:
            try:
                os.remove(path)
            except FileNotFoundError:
                pass  # another waiting runner cleared it first
    return tickets


def join_local_queue(job_dir):
    queue_dir = os.path.join(os.path.dirname(os.path.dirname(job_dir)), ".local_queue")
    os.makedirs(queue_dir, exist_ok=True)
    # Named by time, so a sorted listing is the queue order.
    ticket = os.path.join(queue_dir, f"{time.time_ns()}_{os.path.basename(job_dir)}.json")
    with open(ticket, "w", encoding="utf-8") as f:
        json.dump({"pid": os.getpid(), "job": job_dir}, f)
    return ticket


def wait_local_turn(ticket):
    queue_dir = os.path.dirname(ticket)
    ahead_before = None
    port_busy_since = None
    while True:
        if not os.path.exists(ticket):  # Jobs Cache Cleanup took the folder: back in line
            os.makedirs(queue_dir, exist_ok=True)
            with open(ticket, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid()}, f)

        tickets = live_tickets(queue_dir)
        ahead = tickets.index(ticket) if ticket in tickets else 0
        if ahead:
            if ahead != ahead_before:
                log(f"QUEUED: {ahead} local job{'s' if ahead != 1 else ''} ahead")
                ahead_before = ahead
            port_busy_since = None
        elif not port_listening("127.0.0.1", SERVER_PORT):
            return
        else:
            # The job before us may still be shutting its Comfy down; give it a minute.
            port_busy_since = port_busy_since or time.time()
            if time.time() - port_busy_since > QUEUE_PORT_WAIT_S:
                fail("port 8188 is in use by another ComfyUI (not BCE's). Close it, then launch again.", 11)
        time.sleep(2)


# Cancel AI Workflow (BCE main menu) sends the runner SIGTERM. Raising from the handler breaks
# out of whatever wait is running. A BaseException, so the poll loops' "except Exception: retry"
# can't swallow it. On the way out, a local Comfy is shut down by run_local's finally.
class Cancelled(BaseException):
    pass


def on_cancel_signal(signum, frame):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)  # one cancel is enough
    raise Cancelled()


# Stop the job where it runs. Local Comfy is already down (it belonged to this job); a LAN Comfy is
# shared, so only our prompt goes. Cloud and Build bill until told, so a failure here is said loudly.
def cancel_remote_job():
    kind = REMOTE_JOB.get("kind")
    mode = os.environ.get("BCE_BACKEND_MODE", "local").strip().lower()
    try:
        if kind == "comfy" and mode == "lan":
            body = json.dumps({"delete": [REMOTE_JOB["prompt_id"]]}).encode("utf-8")
            _http_json("POST", SERVER_URL + "/queue", headers={"Content-Type": "application/json"}, data=body, timeout=10)
            body = json.dumps({"prompt_id": REMOTE_JOB["prompt_id"]}).encode("utf-8")
            _http_json("POST", SERVER_URL + "/interrupt", headers={"Content-Type": "application/json"}, data=body, timeout=10)
        elif kind == "cloud":
            body = json.dumps({"delete": [REMOTE_JOB["prompt_id"]]}).encode("utf-8")
            _http_json("POST", REMOTE_JOB["url"] + "/api/queue", headers={**REMOTE_JOB["headers"], "Content-Type": "application/json"}, data=body, timeout=30)
        elif kind == "build":
            _http_json("POST", REMOTE_JOB["url"], headers=REMOTE_JOB["headers"], timeout=30)
        else:
            return ""
        log(f"cancel sent to {kind} ({mode})")
        return ""
    except Exception as e:
        log(f"cancel request failed: {e}")
        if kind in ("cloud", "build"):
            return " The cloud job may still be running: check platform.comfy.org."
        return f" Comfy on the LAN may still be rendering it: {e}"


def save_cancelled_flag():
    note = cancel_remote_job()
    log("CANCELLED" + note)
    if JOB_COMFY_DIR:
        with open(os.path.join(JOB_COMFY_DIR, "cancelled.flag"), "w", encoding="utf-8") as f:
            f.write("cancelled by artist." + note + "\n")


def main():
    global JOB_COMFY_DIR

    if len(sys.argv) < 2:
        fail("usage: bce_runner.py /path/to/_API.json", 2)

    api_json = sys.argv[1]
    JOB_COMFY_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(api_json))), "comfy")
    os.makedirs(JOB_COMFY_DIR, exist_ok=True)
    mode = os.environ.get("BCE_BACKEND_MODE", "local").strip().lower()
    configure_server(mode)

    comfy_root = os.environ.get("BCE_COMFY_ROOT", "").strip()
    comfy_py = os.environ.get("BCE_COMFY_PY", "").strip()

    if not api_json:
        fail("missing api_json", 2)
    if not os.path.isfile(api_json):
        fail(f"api_json not found: {api_json}", 2)

    job_dir = os.path.dirname(os.path.dirname(api_json))
    manifest_path = os.path.join(job_dir, "manifest.json")
    split_keyframe_layer(job_dir, load_json(manifest_path))
    # Only a warning: a problem in the check itself must never cost the artist the job.
    try:
        warn_plate_range(job_dir, comfy_py)
    except Exception as e:
        log(f"0-1 range check skipped: {e}")

    if mode == "local":
        if not comfy_root:
            fail("BCE_COMFY_ROOT not set", 2)
        if not comfy_py:
            fail("BCE_COMFY_PY not set", 2)
        ticket = join_local_queue(os.path.abspath(job_dir))
        try:
            wait_local_turn(ticket)
            run_local(api_json, comfy_py, comfy_root)
        finally:
            if os.path.exists(ticket):
                os.remove(ticket)
    elif mode == "lan":
        run_local(api_json, comfy_py, comfy_root)
    elif mode == "cloud":
        # Whole-clip (LTX) jobs go to our own Build deployment; still images to stock Comfy Cloud.
        if load_json(manifest_path).get("clip"):
            run_build(api_json)
        else:
            run_cloud(api_json)
    else:
        fail(f"unknown backend mode: {mode}", 22)


if __name__ == "__main__":
    # fail(), Comfy errors and plain Python crashes all come through here, so none go unreported.
    signal.signal(signal.SIGTERM, on_cancel_signal)
    try:
        main()
    except Cancelled:
        save_cancelled_flag()
    except BaseException as e:
        if not (isinstance(e, SystemExit) and not e.code):
            save_failed_flag(e)
        raise
