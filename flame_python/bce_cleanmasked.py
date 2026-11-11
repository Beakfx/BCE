# BCE Clean Masked Node - Prepare Hook
#
# LTX 2.5 + in/outpainting IC-LoRA: fills a matted area through the whole shot, EXR in and EXR out.
# The plate goes out RGBA (alpha = the matte); the whole frame comes back regenerated and the
# artist comps it back through the matte.
# Two ways to run it: matte only, or matte + a clean first frame (green input) to steer the fill.
# Local, LAN, or cloud through our own Comfy Build (stock Comfy Cloud has no EXR input).


import os
import re
import json
import random
import flame  # type: ignore
import bce_lib as bce


# Workflow popup order in BCE_CleanMask.xml:
#   0 = LTX 2.5 Clean Masked - 8 steps distilled
#
# Flame saves the popup as a positional integer.

TEMPLATE_0 = "bce_CM_ltx25_API.json"
TEMPLATE_1 = ""


SHADER_NAME = "BCE LTX CleanMasked"
WORK_SUBDIR = "cleanmasked"
NODE_LABEL = "Clean Masked"
ARTIFACT_PREFIX = "cm"

# Matchbox input socket for the optional clean frame: the green input in BCE_CleanMask.xml,
# third after Front and Matte. Flame names Matchbox sockets by position in node.sockets
# ("Input 1", "Input 2", ...), checked on Clean Plate 2026-10-28.
CLEAN_FRAME_SOCKET = "Input 3"

# LTX 2.5 limits. Over them we warn, never refuse: the artist may want to try.
# The in/outpainting graph wants both sides divisible by 64; BCE Load Frames pads, Save Frames crops back.
MAX_FRAMES = 145
MAX_W = 1920
MAX_H = 1088
SIZE_MULTIPLE = 64

# The Note's default text, from Description in BCE_CleanMask.xml (keep them identical). Flame shows
# no Note at all when Description is empty, so the hint stands in for "no prompt" and is sent as "".
NOTE_DEFAULT = "Describe the whole scene, not the edit (empty = fill to match)"


bce.msg(f"LOADED {os.path.basename(__file__)}", "info", 5)


#-------------------------------------
# Entry
#-------------------------------------


# Fill Flame-default control values that may be absent from the saved Matchbox setup XML
# Consumes parsed parameter dict; mutates and returns the same dict
def normalize_probe_defaults(probe):
    if probe["workflow_index"] is None:
        probe["workflow_index"] = 0

    # Flame saves nothing for a field left at its default, so no value means 0 (= pick a new seed).
    if probe["seed"] is None:
        probe["seed"] = 0

    probe["workflow_index"] = int(probe["workflow_index"])
    probe["range_start"] = int(probe["range_start"] or 1)
    probe["range_end"] = int(probe["range_end"] or 1)
    probe["seed"] = int(probe["seed"])

    return probe


# Prepare a selected BCE Clean Masked node for launch
# Creates job files, source Write branch for the Batch range, API JSON, and manifest state
def prepare_job(selection):
    node = _find_node(selection)
    if node is None:
        return

    cfg = bce.load_config()
    cfg = dict(cfg)
    cfg["work_root"] = os.path.join(cfg["work_root"], WORK_SUBDIR)

    job = bce.new_job(cfg, node, selection)
    render_mode = job["cfg"].get("backend_mode", "local")

    # Stock Comfy Cloud has no EXR input, so cloud means our own Comfy Build deployment.
    if render_mode == "cloud" and not str(cfg.get("cloud_deployment_id") or "").strip():
        bce.msg(f"BCE {NODE_LABEL} on cloud needs a Build deployment. Set 'Build Deployment' in BCE Setup.", "error", 10)
        return

    manifest = bce.new_manifest(job)

    try:
        source_name_base = f"{ARTIFACT_PREFIX}_{job['job_id_short']}_src"
        result_name_base = f"{ARTIFACT_PREFIX}_{job['job_id_short']}"
        manifest["files"] = {
            "source": source_name_base,
            "result": result_name_base,
        }

        bce.save_mbox_setup(job, manifest)
        _resolve_probe_seed(job, manifest)
        manifest["geometry"] = {
            "mode": "same_as_source",
            "show_axis_offset": False,
        }

        # The Frame Range from the node when Active, otherwise the whole Batch range;
        # padded up to 8n+1 frames. LTX works in 8-frame latent blocks plus one, so 121 frames go out as 129.
        probe = job["probe"]
        if probe["range_active"]:
            start = probe["range_start"]
            frames = probe["range_end"] - start + 1
            if frames < 1:
                raise RuntimeError(f"Frame Range End ({probe['range_end']}) is before Start ({start}).")
        else:
            start = int(str(flame.batch.start_frame))
            frames = int(str(flame.batch.duration))
        frames_sent = ((frames - 1 + 7) // 8) * 8 + 1

        manifest["clip"] = {
            "start": start,
            "frames": frames,
            "frames_sent": frames_sent,
            "fps": None,  # read from the source .clip at launch
            "width": int(probe["width"]),
            "height": int(probe["height"]),
        }
        # LTX wants display-referred or log in; a linear plate (ACEScg) comes back with lifted
        # shadows and shifted colour. BCE converts nothing, so launch warns on a linear tag.
        manifest["warn_linear"] = True
        dialog_lines = bce.clip_dialog_lines(
            manifest["clip"],
            "Node Range" if probe["range_active"] else "Batch range",
            SIZE_MULTIPLE, MAX_W, MAX_H, MAX_FRAMES, frames_limit_from="tested",
        )

        validate_api_template(job)

        # Anything plugged into the green Clean Frame input is used: nobody wires it by accident.
        # Then the plate Write is a 2-channel EXR setup: "fill" (the plate + matte) and "keyframe"
        # (the clean frame). The names only live in the setup file, so it's its own file.
        clean_src = _clean_frame_source(job["node"])
        if clean_src is None:
            bce.msg("No Clean Frame plugged in (green input): matte only.", "info", 5)
            dialog_lines.append("Clean Frame: none, matte only")
        else:
            # A brochure feature so far: in Beak's tests it has more often made the result worse.
            clean_name = str(clean_src.name).strip("'\"")
            dialog_lines.append(f"Clean Frame: {clean_name}, at the first frame sent.")
            dialog_lines.append("Seldom helps, often makes it worse: test a short range first.")

        # Ask before anything lands in Batch: Cancel leaves no nodes and no job folder.
        if not bce.confirm_launch(job, manifest, NODE_LABEL, show_size=False, lines=dialog_lines):
            return None
        bce.msg(f"job_id={job['job_id']}  short={job['job_id_short']}")

        prep = bce.prepare_write_export(
            job["selection"],
            job["cfg"],
            job["job_dir"],
            job["job_id_short"],
            job["mbox_setup_path"],
            render_mode,
            _read_normalized_mbox_setup,
            _find_node,
            source_name_base=source_name_base,
            export_template_name="bce_wf_exr_2ch" if clean_src else "bce_wf_exr",
        )

        if prep:
            # The Matchbox puts the Matte input in its alpha; the Write stores it as the EXR's alpha,
            # which BCE Load Frames hands to the graph as the fill mask.
            nodes = bce.add_write_branch(
                prep,
                job["job_id"],
                job["job_id_short"],
                mux_name_base="CleanMasked_on_Range",
                write_name_base=source_name_base,
                source_has_matte=True,
                freeze_current_frame=False,
                include_frame_in_mux_name=False,
            )
            if nodes:
                # Mux holds the real frames; "Repeat Last" after range fills the 8n+1 padding.
                mux = nodes["mux"]
                mux.range_active.set_value(True)
                mux.range_start.set_value(start)
                mux.range_end.set_value(start + frames - 1)

                write_node = nodes["write"]
                write_node.range_start = start
                write_node.range_end = start + frames_sent - 1

                bce.record_write_branch(job, manifest, prep, nodes)

                # The Clean Frame rides along as the "keyframe" layer of the plate's EXRs. The
                # runner keeps it from the first frame sent only (Batch frame `start`) and strips
                # it from the rest, so the clean input only has to be right on that frame.
                if clean_src:
                    flame.batch.connect_nodes(clean_src, "Default", write_node, "Front_2")
                    manifest["keyframe"] = {"name_base": f"{ARTIFACT_PREFIX}_{job['job_id_short']}_keyframe"}
                    clean_name = str(clean_src.name).strip("'\"")
                    bce.msg(f"Clean Frame: {clean_name} at frame {start} (the first frame sent) guides the fill", "info", 5)

        patch_api_json(job, manifest)
        manifest["status"] = "prepare_done"
    except Exception as e:
        manifest["status"] = "prepare_failed"
        manifest["error"] = str(e)
        bce.msg(f"ERROR: {e}", "error", 10)

    bce.save_manifest(job["manifest_path"], manifest)

    if manifest.get("status") == "prepare_done":
        bce.msg("prepare done", "info", 5)
        return job
    else:
        bce.msg("prepare failed", "error", 5)


#-------------------------------------
# Node and Matchbox helpers
#-------------------------------------


# Find the editable BCE Matchbox node in the current selection
# Consumes Flame selection; returns the node or None
def _find_node(selection):
    return bce.find_matchbox_node(selection, SHADER_NAME)


# Read the saved Matchbox setup XML into BCE's parameter dictionary
# Consumes setup XML path; returns parsed frame, size, and controls
def read_mbox_setup(mbox_setup_path):
    with open(mbox_setup_path, "r", encoding="utf-8") as f:
        xml = f.read()

    out = {}

    out["current_time"] = int(re.search(r"<Current_Time>(\d+)</Current_Time>", xml).group(1))

    m_fb = re.search(r'<FrameBounds[^>]*\bW="(\d+)"\s+H="(\d+)"', xml, re.DOTALL)
    if m_fb:
        out["width"] = int(m_fb.group(1))
        out["height"] = int(m_fb.group(2))
    else:
        out["width"] = int(re.search(r"<OutputResolution>.*?<Width>(\d+)</Width>", xml, re.DOTALL).group(1))
        out["height"] = int(re.search(r"<OutputResolution>.*?<Height>(\d+)</Height>", xml, re.DOTALL).group(1))

    def read_chan(name):
        m = re.search(rf'<Channel Name="{re.escape(name)}">(.*?)</Channel>', xml, re.DOTALL)
        if not m:
            return None
        vm = re.search(r"<Value>(-?\d+(?:\.\d+)?)</Value>", m.group(1))
        return float(vm.group(1)) if vm else None

    # The prompt is the node's Note.
    out["prompt"] = bce.read_note(xml)

    # Bools and popups are saved by position, not by name, in LAYOUT order (page, column, row),
    # not XML order (checked on a saved setup 2026-10-28). Page 0 here: Frame Range Active (col 3)
    # is the only bool.
    # One template, no popup, so nothing else is read by position.
    m = re.search(r"<ShaderParameters>(.*?)</ShaderParameters>", xml, re.DOTALL)
    values = re.findall(r"<Parameter>\s*<value>(-?\d+(?:\.\d+)?)</value>\s*</Parameter>", m.group(1)) if m else []
    out["range_active"] = bool(values) and float(values[0]) == 1
    out["workflow_index"] = 0

    # Flame saves the channels "Range Start" / "Range End" with underscores.
    out["range_start"] = read_chan("Range_Start")
    out["range_end"] = read_chan("Range_End")
    out["seed"] = read_chan("Seed")

    return out


#-------------------------------------
# Prepare helpers
#-------------------------------------


# The node plugged into the Matchbox's green Clean Frame input, or None
# Consumes the BCE Matchbox node; returns a PyNode or None
def _clean_frame_source(node):
    connected = (node.sockets.get("input") or {}).get(CLEAN_FRAME_SOCKET) or []
    if not connected:
        return None
    name = str(connected[0]).strip("'\"")
    for n in flame.batch.nodes:
        if str(n.name).strip("'\"") == name:
            return n
    return None


# Read and normalize Matchbox setup values for shared export preparation
# Consumes setup XML path; returns normalized parameter dict
def _read_normalized_mbox_setup(mbox_setup_path):
    return normalize_probe_defaults(read_mbox_setup(mbox_setup_path))


# Keep the artist's seed, or pick a new one when it's 0 and write it back into the node
# Consumes saved Matchbox setup; mutates setup XML, node, job, and manifest
def _resolve_probe_seed(job, manifest):
    mbox_setup_path = job["mbox_setup_path"]
    probe = _read_normalized_mbox_setup(mbox_setup_path)

    if probe["seed"] == 0:
        probe["seed"] = random.randint(1, 9_999_999)
        # Nodes made before the Seed field existed have nowhere to store it; the job still uses it.
        with open(mbox_setup_path, "r", encoding="utf-8") as f:
            has_seed_field = '<Channel Name="Seed">' in f.read()
        if has_seed_field:
            bce.patch_mbox_seed_value(mbox_setup_path, probe["seed"])
            job["node"].load_node_setup(mbox_setup_path)
        bce.dbg(f"seed generated: {probe['seed']}")

    job["probe"] = probe
    manifest["settings"] = probe


# Fail early when the selected template is not a BCE-compatible Comfy API JSON graph
# Consumes job; stores validated template data on job for later patching
def validate_api_template(job):
    cfg = job.get("cfg") or {}
    probe = job.get("probe") or {}
    workflow_index = int(probe.get("workflow_index") or 0)

    if workflow_index == 0:
        template_name = TEMPLATE_0
    elif workflow_index == 1:
        template_name = TEMPLATE_1
    else:
        raise RuntimeError(f"Unknown workflow template index: {workflow_index}")

    if not template_name:
        raise RuntimeError(f"No API template mapped for workflow index: {workflow_index}")

    job["_workflow_index"] = workflow_index
    job["_api_template_name"] = template_name

    template_path = os.path.join(
        cfg.get("templates_dir", bce.TEMPLATES_DIR),
        template_name,
    )

    try:
        with open(template_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        raise RuntimeError(f"Failed to load API template: {e}")

    graph = bce.api_graph_from_template(data)
    nodes = list(bce.iter_api_nodes(graph))
    if not nodes:
        raise RuntimeError("Selected template does not contain Comfy API node entries.")

    tags = set()
    for node in nodes:
        title = (node.get("_meta", {}).get("title") or "").upper()
        for tag in ("[BCE:LOAD]", "[BCE:SAVE]", "[BCE:SEED]", "[BCE:PROMPT]", "[BCE:FPS]", "[BCE:KEYFRAME]", "[BCE:USE_KEYFRAME]"):
            if tag in title:
                tags.add(tag)

    # [BCE:FPS] is optional: without it the graph keeps its own fps value.
    # The keyframe pair is required, or a plugged-in Clean Frame would be silently ignored.
    required = ("[BCE:LOAD]", "[BCE:SAVE]", "[BCE:SEED]", "[BCE:PROMPT]", "[BCE:KEYFRAME]", "[BCE:USE_KEYFRAME]")
    missing = [tag for tag in required if tag not in tags]
    found_tags = ", ".join(sorted(tags)) or "(none)"
    tag_context = f"\nTemplate: {template_path}\nFound BCE tags: {found_tags}"

    if missing:
        raise RuntimeError(
            f"Selected API template is missing required BCE tag(s): {', '.join(missing)}"
            f"{tag_context}"
        )

    job["_api_template_data"] = data
    job["_api_template_graph"] = graph
    job["_api_template_path"] = template_path

    return data, template_path


# Patch the Comfy API template with parsed Mbox values and job paths
# Consumes job and manifest; writes API JSON and mutates manifest
def patch_api_json(job, manifest):
    probe = job.get("probe") or {}
    job_dir = job["job_dir"]
    job_id_short = job["job_id_short"]
    comfy_dir = job["comfy_dir"]
    source_name_base = f"{ARTIFACT_PREFIX}_{job_id_short}_src"
    result_name_base = f"{ARTIFACT_PREFIX}_{job_id_short}"
    frames_sent = int(manifest["clip"]["frames_sent"])
    seed = int(probe["seed"])

    # The Note always wins, empty too. A prompt describes the whole scene, not the edit ("empty dirt
    # path", not "remove the girl"); an empty one fills to match the surroundings (Lightricks' notes).
    prompt = probe.get("prompt", "")
    if prompt == NOTE_DEFAULT:
        prompt = ""

    api_json_path = os.path.join(
        comfy_dir,
        f"{result_name_base}_API.json"
    )

    data = job.get("_api_template_data")
    graph = job.get("_api_template_graph")
    if data is None or graph is None:
        data, _template_path = validate_api_template(job)
        graph = job["_api_template_graph"]

    manifest["template"] = job.get("_api_template_name", "")
    bce.dbg(f"template={manifest['template']}")

    seed_patch = None

    for node_id, node in bce.iter_api_items(graph):
        title = (node.get("_meta", {}).get("title") or "").upper()
        inputs = node.get("inputs", {})

        # load: a glob, so Flame's frame numbering doesn't matter. No colour change:
        # Flame already did the conversion upstream. On cloud the runner swaps the
        # glob for uploaded frame chunks (BCE Load Frames only).
        if "[BCE:LOAD]" in title:
            source_glob = os.path.join(job_dir, "source_frame", f"{source_name_base}.*.exr")
            if node.get("class_type") == "BCELoadFrames":
                inputs["source"] = source_glob
                inputs["frame_limit"] = frames_sent
            elif "source_path" in inputs:
                inputs["source_path"] = source_glob
                inputs["start_frame"] = 1
                inputs["frame_limit"] = frames_sent
                inputs["input_colorspace"] = "Linear (sRGB)"
            else:
                raise RuntimeError("[BCE:LOAD] must be BCE Load Frames or a Radiance Read.")

        if "[BCE:PROMPT]" in title:
            inputs["text"] = prompt

        # keyframe: the clean frame the runner splits out of the plate's EXRs; without one, the
        # plate's frames keep the loader valid while the switch below keeps it out of the render.
        keyframe = manifest.get("keyframe")
        if "[BCE:KEYFRAME]" in title:
            key_file = f"{keyframe['name_base']}.exr" if keyframe else f"{source_name_base}.*.exr"
            inputs["source"] = os.path.join(job_dir, "source_frame", key_file)
            inputs["frame_limit"] = 1
        if "[BCE:USE_KEYFRAME]" in title:
            inputs["value"] = bool(keyframe)

        # seed: on split graphs this is the sampler node inside the Sampler subgraph
        if "[BCE:SEED]" in title:
            if "noise_seed" in inputs:
                seed_input = "noise_seed"
            elif "seed" in inputs:
                seed_input = "seed"
            else:
                raise RuntimeError("Selected API template has [BCE:SEED] but no noise_seed or seed input.")
            inputs[seed_input] = seed
            seed_patch = {"tag": "[BCE:SEED]", "node_id": node_id, "input": seed_input}

        # save: absolute prefix, so frames land directly in comfy_out.
        # On cloud the runner makes it relative so the job reports the files.
        if "[BCE:SAVE]" in title and node.get("class_type") == "BCESaveFrames":
            inputs["filename_prefix"] = os.path.join(job_dir, "comfy_out", result_name_base)
            inputs["start_frame"] = 1
            inputs["bit_depth"] = "half"
            inputs["compression"] = "piz"
            # Load Frames pads to a multiple of 64; crop the result back to the plate.
            inputs["crop_width"] = int(manifest["clip"]["width"])
            inputs["crop_height"] = int(manifest["clip"]["height"])
        elif "[BCE:SAVE]" in title:
            if "RadianceDigitalCinemaWrite" not in str(node.get("class_type") or ""):
                raise RuntimeError("[BCE:SAVE] must be BCE Save Frames or a Radiance Write.")
            inputs["filename_prefix"] = os.path.join(job_dir, "comfy_out", result_name_base)
            inputs["output_path"] = ""
            inputs["write_mode"] = "Sequence"
            inputs["output_format"] = "Image Sequence — EXR (32-bit)"
            inputs["start_frame"] = 1
            inputs["bit_depth"] = "16-bit Half Float"
            inputs["compression"] = "ZIP"
            inputs["output_color_space"] = "Linear (sRGB)"
            inputs["broadcast_safe"] = False

    if seed_patch is None:
        raise RuntimeError("Selected API template has no [BCE:SEED] target.")

    manifest["seed"] = {
        "value": seed,
        "node_id": seed_patch["node_id"],
        "input": seed_patch["input"],
        "tag": seed_patch["tag"],
    }

    with open(api_json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    job["api_json_path"] = api_json_path

    manifest["files"] = {
        "source": source_name_base,
        "result": result_name_base,
        "source_ext": "exr",
    }
    manifest["status"] = "api_json_patched"


#-------------------------------------
# Batch Menu
#-------------------------------------


# Show Prepare only when a BCE Clean Masked Matchbox node is selected
# Consumes Flame selection; returns menu visibility
def scope_node(selection):
    return _find_node(selection) is not None


# Flame menu action: prepare the job, then launch it (one step since v1.1)
# Consumes selection; builds the job's Write branch, then confirms and launches
def run(selection):
    job = prepare_job(selection)
    if job and job.get("branch_info"):
        bce.launch_job(job["job_dir"], job["branch_info"]["write_node"])


# Flame menu action: the Usage window (one template, so nothing to read from the node)
def show_usage(selection):
    bce.usage_dialog(SHADER_NAME)


# Register Batch context menu actions for BCE Clean Masked nodes. Flame sorts actions alphabetically without "order".
# Consumed by Flame; returns menu action descriptors
def get_batch_custom_ui_actions():
    return [
        {
            "name": SHADER_NAME,
            "actions": [
                {
                    "name": "Launch AI Workflow",
                    "isVisible": scope_node,
                    "execute": run,
                    "minimumVersion": "2023.1",
                    "order": 1
                },
                {
                    "name": f"{SHADER_NAME} Usage",
                    "isVisible": scope_node,
                    "execute": show_usage,
                    "minimumVersion": "2023.1",
                    "order": 2
                }
            ],
        }
    ]
