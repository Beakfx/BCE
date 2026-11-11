# BCE SAM3 Node - Prepare Hook
#
# One node, two modes (v1.1), picked by its Preview Ids button:
#   Preview on:  a movie of the range with every object SAM3 finds, numbered by id.
#   Preview off: the matte for the range, as a PNG sequence.
#
# Prompt is the Note. "man, gun" = everything SAM finds for each word (Comfy splits on commas).
# "people id=13,72" = only ids 13 and 72: BCE takes "id=..." off the prompt and feeds SAM3 Track to Mask.
# One node means the preview and the matte share prompt, threshold, Max Objects and range, so ids match.
#
# Both send an mp4 transport movie (TIFF Write -> ffmpeg), so stock Comfy Cloud still works.
# 8-bit uncompressed TIFF: Flame writes it ~3.5x faster than PNG (even PNG level 1), same pixels.
# Lossless frames, not JPEG: tested on rope around a tied-up actor, JPEG + a lighter mp4 flipped the matte to a wall ribbon.


import os
import re
import json
import flame  # type: ignore
import bce_lib as bce


# One template per mode, no workflow popup.
PREVIEW_TEMPLATE = "bce_SAM3_preview_API.json"
MASK_TEMPLATE = "bce_SAM3_mask_API.json"

SHADER_NAME = "BCE SAM3"
WORK_SUBDIR = "sam"

# Default Note text in BCE_SAM3.xml (Description=). Sent as an empty prompt.
PROMPT_HINT = "subject prompt"

# Write names start with these; bce_launch routes anything starting "sam" here.
PREVIEW_PREFIX = "samp"
MASK_PREFIX = "sam"


bce.msg(f"LOADED {os.path.basename(__file__)}", "info", 5)


#-------------------------------------
# Entry
#-------------------------------------


# Fill Flame-default control values that may be absent from the saved Matchbox setup XML
# Consumes parsed parameter dict; mutates and returns the same dict
def normalize_probe_defaults(probe):
    # Flame saves nothing for a field left at its default.
    probe["threshold"] = float(0.5 if probe["threshold"] is None else probe["threshold"])
    probe["max_objects"] = int(0 if probe["max_objects"] is None else probe["max_objects"])
    probe["range_start"] = int(probe["range_start"] or 1)
    probe["range_end"] = int(probe["range_end"] or probe["range_start"])

    # "men id=2,5" -> prompt "men", ids "2,5". No id= means all ids.
    m = re.search(r"\bid\s*=\s*([\d,\s]*)$", probe["prompt"])
    if m:
        probe["object_indices"] = ",".join(i for i in re.split(r"[,\s]+", m.group(1)) if i)
        probe["prompt"] = probe["prompt"][:m.start()].strip().rstrip(",").strip()
    else:
        probe["object_indices"] = ""

    # The Note's default text is a hint, not a prompt: left as is, SAM gets an empty prompt
    # (which shows what the model finds on its own: cars, windshields...).
    if probe["prompt"].strip().lower() == PROMPT_HINT:
        probe["prompt"] = ""

    return probe


# Prepare a selected BCE SAM node for launch
# Creates job files, source Write branch for the range, API JSON, and manifest state
def prepare_job(selection):
    node = _find_node(selection)
    if node is None:
        return

    cfg = bce.load_config()
    cfg = dict(cfg)
    cfg["work_root"] = os.path.join(cfg["work_root"], WORK_SUBDIR)

    job = bce.new_job(cfg, node, selection)
    render_mode = job["cfg"].get("backend_mode", "local")

    manifest = bce.new_manifest(job)

    try:
        bce.save_mbox_setup(job, manifest)

        probe = _read_normalized_mbox_setup(job["mbox_setup_path"])
        job["probe"] = probe
        preview = probe["preview"]
        label = "SAM3 Preview Ids" if preview else "SAM3 Matte"
        prefix = PREVIEW_PREFIX if preview else MASK_PREFIX
        source_name_base = f"{prefix}_{job['job_id_short']}_src"
        result_name_base = f"{prefix}_{job['job_id_short']}"
        manifest["settings"] = probe
        manifest["geometry"] = {
            "mode": "same_as_source",
            "show_axis_offset": False,
        }

        # Range from the node when Active, otherwise the Batch range (both modes).
        if probe["range_active"]:
            start = probe["range_start"]
            frames = probe["range_end"] - start + 1
            if frames < 1:
                raise RuntimeError(f"Frame Range End ({probe['range_end']}) is before Start ({start}).")
        else:
            start = int(str(flame.batch.start_frame))
            frames = int(str(flame.batch.duration))

        # Not manifest["clip"]: that block routes a job to the LTX Build path in the runner.
        clip = {
            "start": start,
            "frames": frames,
            "frames_sent": frames,
            "width": probe["width"],
            "height": probe["height"],
        }

        template_name = PREVIEW_TEMPLATE if preview else MASK_TEMPLATE
        data = _load_api_template(job, template_name, preview)

        # Ask before anything lands in Batch: Cancel leaves no nodes and no job folder.
        range_from = "Node" if probe["range_active"] else "Batch"
        dialog_lines = bce.clip_dialog_lines(clip, f"{range_from} range")
        if not preview:
            ids = probe["object_indices"]
            dialog_lines.append(f"Ids {ids.replace(',', ', ')}" if ids
                                else f"Ids: all SAM finds (up to {probe['max_objects'] or '64, Max Objects 0 = no limit'})")
            # Ids count from 0, so an id at or past Max Objects can't exist: Comfy drops it, the matte goes black.
            too_high = [i for i in ids.split(",") if i and probe["max_objects"] and int(i) >= probe["max_objects"]]
            if too_high:
                dialog_lines.append(f"\nWARNING: id {', '.join(too_high)} can't exist with Max Objects {probe['max_objects']}.\n"
                                    "Use the Max Objects the preview ran with (0 = no limit).")
        dialog_lines.append(f"Prompt '{probe['prompt']}'" if probe["prompt"] else "Prompt: empty (SAM shows what it finds)")
        if not bce.confirm_launch(job, manifest, label, show_size=False, lines=dialog_lines):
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
            export_template_name="bce_wf_tiff8",
        )

        if prep:
            nodes = bce.add_write_branch(
                prep,
                job["job_id"],
                job["job_id_short"],
                mux_name_base=f"{'SAMp' if preview else 'SAM'}_on_Range",
                write_name_base=source_name_base,
                source_has_matte=False,
                freeze_current_frame=False,
                include_frame_in_mux_name=False,
            )
            if nodes:
                mux = nodes["mux"]
                mux.range_active.set_value(True)
                mux.range_start.set_value(start)
                mux.range_end.set_value(start + frames - 1)

                write_node = nodes["write"]
                write_node.range_start = start
                write_node.range_end = start + frames - 1

                bce.record_write_branch(job, manifest, prep, nodes)

        patch_api_json(job, manifest, data, template_name, source_name_base, result_name_base, preview)
        manifest["sam"]["start"] = start
        manifest["sam"]["frames"] = frames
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


# Find the BCE SAM3 node in the current selection
# Consumes Flame selection; returns the node or None
def _find_node(selection):
    return bce.find_matchbox_node(selection, SHADER_NAME)


# Read the saved Matchbox setup XML into BCE's parameter dictionary
# Consumes setup XML path; returns parsed prompt, frame, size, and controls
def read_mbox_setup(mbox_setup_path):
    with open(mbox_setup_path, "r", encoding="utf-8") as f:
        xml = f.read()

    out = {}

    out["prompt"] = bce.read_note(xml)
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

    # Bools save by position in layout order (page, col, row), not by name:
    # 0 = Preview Ids (col 1), 1 = Frame Range Active (col 3).
    m = re.search(r"<ShaderParameters>(.*?)</ShaderParameters>", xml, re.DOTALL)
    values = re.findall(r"<Parameter>\s*<value>(-?\d+(?:\.\d+)?)</value>\s*</Parameter>", m.group(1)) if m else []
    out["preview"] = len(values) > 0 and float(values[0]) == 1
    out["range_active"] = len(values) > 1 and float(values[1]) == 1

    # Flame saves the channels "Range Start" / "Range End" with underscores.
    out["range_start"] = read_chan("Range_Start")
    out["range_end"] = read_chan("Range_End")
    out["threshold"] = read_chan("Threshold")
    out["max_objects"] = read_chan("max_objects")

    return out


#-------------------------------------
# Prepare helpers
#-------------------------------------


# Read and normalize Matchbox setup values for shared export preparation
# Consumes setup XML path; returns normalized parameter dict
def _read_normalized_mbox_setup(mbox_setup_path):
    return normalize_probe_defaults(read_mbox_setup(mbox_setup_path))


# Load the node's API template and fail early when a BCE tag is missing
# Consumes job, template file name, preview flag; returns template data
def _load_api_template(job, template_name, preview):
    template_path = os.path.join(job["cfg"].get("templates_dir", bce.TEMPLATES_DIR), template_name)
    with open(template_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    titles = " ".join((n.get("_meta", {}).get("title") or "").upper()
                      for n in bce.iter_api_nodes(bce.api_graph_from_template(data)))
    required = ["[BCE:LOAD]", "[BCE:PROMPT]", "[BCE:VIDTRACK]"]
    required += ["[BCE:PREVIEW]"] if preview else ["[BCE:INDEX]", "[BCE:SAVE]"]
    missing = [tag for tag in required if tag not in titles]
    if missing:
        raise RuntimeError(f"API template is missing BCE tag(s): {', '.join(missing)}\nTemplate: {template_path}")

    return data


# Patch the Comfy API template with parsed Mbox values and job paths
# Consumes job, manifest, template data and names; writes API JSON and mutates manifest
def patch_api_json(job, manifest, data, template_name, source_name_base, result_name_base, preview):
    probe = job["probe"]
    api_json_path = os.path.join(job["comfy_dir"], f"{result_name_base}_API.json")

    for _node_id, node in bce.iter_api_items(bce.api_graph_from_template(data)):
        title = (node.get("_meta", {}).get("title") or "").upper()
        inputs = node.get("inputs", {})

        # The runner points this at the transport movie (local) or the uploaded blob (cloud).
        if "[BCE:LOAD]" in title and "video" in inputs:
            inputs["video"] = f"{source_name_base}.mp4"

        if "[BCE:PROMPT]" in title:
            inputs["text"] = probe["prompt"]

        if "[BCE:VIDTRACK]" in title:
            inputs["detection_threshold"] = probe["threshold"]
            inputs["max_objects"] = probe["max_objects"]
            inputs["detect_interval"] = 1

        if "[BCE:INDEX]" in title:
            inputs["object_indices"] = probe["object_indices"]

        if "[BCE:SAVE]" in title:
            inputs["filename_prefix"] = result_name_base

    with open(api_json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    job["api_json_path"] = api_json_path

    manifest["template"] = template_name
    manifest["files"] = {
        "source": source_name_base,
        "result": result_name_base,
        "source_ext": "tif",
        "transport_movie": f"{result_name_base}_transport.mp4",
    }
    manifest["comfy_api"] = {
        "comfy_source_media": f"{result_name_base}_transport.mp4",
    }
    # The runner reads next_action: "preview" = id movie, "render" = PNG matte sequence.
    manifest["sam"] = {
        "threshold": probe["threshold"],
        "max_objects": probe["max_objects"],
        "object_indices": probe["object_indices"],
        "next_action": "preview" if preview else "render",
    }
    manifest["status"] = "api_json_patched"


#-------------------------------------
# Batch Menu
#-------------------------------------


# Show Launch only when a BCE SAM3 node is selected
# Consumes Flame selection; returns menu visibility
def scope_node(selection):
    return _find_node(selection) is not None


# Flame menu action: prepare the job, then launch it
# Consumes selection; builds the job's Write branch, then launches
def run(selection):
    job = prepare_job(selection)
    if job and job.get("branch_info"):
        bce.launch_video_transport_job([job["branch_info"]["write_node"]], meta_key="sam", label="SAM", confirmed=True)


# Flame menu action: the Usage window (no template popup, so nothing to read from the node)
def show_usage(selection):
    bce.usage_dialog(SHADER_NAME)


# Register Batch context menu actions for BCE SAM3 nodes. Flame sorts actions alphabetically without "order".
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
