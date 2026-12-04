#-------------------------------------
# BCE Node - Launch Hook
# 
# BCE VERSION 1.1.0-beta4
#
#-------------------------------------

import flame  # type: ignore

import bce_lib as bce


bce.msg("LOADED bce_launch.py", "info", 5)

# Import a finished SAM Preview movie back into Batch
# Consumes selection, manifest, job_dir; imports clip and marks compass done
def import_sam_result(selection, manifest, job_dir):
    job_id, _job_dir, _node = bce.get_job_id(selection)
    done_flag = bce.os.path.join(job_dir, "comfy", "done.flag")
    if not bce.os.path.exists(done_flag):
        bce.job_not_ready(job_dir)
        return

    movie = (manifest.get("sam") or {}).get("last_result_movie")
    if not movie:
        bce.msg("SAM has no last_result_movie", "error", 8)
        return

    if not bce.os.path.exists(movie):
        bce.msg(f"missing SAM result movie: {movie}", "error", 8)
        return

    reel_name = "BCE Renders"
    try:
        if reel_name not in [r.name for r in flame.batch.reels]:
            flame.batch.create_reel(reel_name)
    except Exception:
        pass

    prev_cache_mode = None
    try:
        prev_cache_mode = flame.mediahub.files.options.cache_mode
    except Exception:
        pass

    try:
        flame.mediahub.files.options.cache_mode = True
    except Exception:
        pass

    try:
        names_before = {str(n.name) for n in flame.batch.nodes}
        try:
            flame.batch.import_clip(movie, reel_name)
        finally:
            if prev_cache_mode is not None:
                try:
                    flame.mediahub.files.options.cache_mode = prev_cache_mode
                except Exception:
                    pass

        for n in flame.batch.nodes:
            if str(n.name) not in names_before:
                try:
                    n.pos_y.set_value(n.pos_y.get_value() - 40)
                except Exception:
                    pass

        bce.set_compass_color_for_job(job_id, bce.BCE_COLOR_IMPORTED)

        kind = (manifest.get("sam") or {}).get("last_result_kind") or "movie"
        bce.msg(f"SAM import done: {kind}", "info", 8)

    except Exception as e:
        bce.msg(f"SAM import failed: {e}", "error", 10)


# Import completed BCE result back into Batch, routing SAM separately
# Consumes selection; delegates to SAM or standard import path
def import_result(selection):
    try:
        _job_id, job_dir, _node = bce.get_job_id(selection)
        if not job_dir:
            return

        manifest_path = f"{job_dir}/manifest.json"
        if not bce.os.path.exists(manifest_path):
            bce.msg(f"missing manifest: {manifest_path}", "error", 8)
            return

        _manifest_path, api_json = bce.check_files(job_dir)
        if not api_json:
            return

        manifest = bce.load_manifest(manifest_path)
        sam = manifest.get("sam") or {}
        # SAM Preview = id movie; SAM Mask = a PNG sequence behind a result .clip, like the rest.
        if sam.get("next_action") == "preview":
            return import_sam_result(selection, manifest, job_dir)
        if sam:
            return bce.import_result(selection, node_name="SAM")

        src_w, src_h = bce.source_plate_size(job_dir, manifest, api_json)
        result_size = bce.compute_result_size(manifest, src_w, src_h)

        bce.import_result(
            selection,
            node_name="BCE",
            result_size=result_size,
        )

    except Exception as e:
        bce.msg(f"import failed: {e}", "error", 10)


#-------------------------------------
# Batch Menu
#-------------------------------------

# Classify BCE job category from the selected Write File node name
# Consumes selection; returns "sam", "ip", "op", "ag", "cp", "cm", or None
def get_bce_job_type(selection):
    for item in (selection or []):
        if isinstance(item, flame.PyNode):
            name = str(getattr(item, "name", "")).strip("'\"")
            break
    else:
        return None

    if not name.endswith("_src"):
        return None

    prefix = name.split("_", 1)[0].lower()

    if prefix.startswith("sam"):
        return "sam"
    if prefix == "ip":
        return "ip"
    if prefix == "op":
        return "op"
    if prefix == "ag":
        return "ag"
    if prefix == "cp":
        return "cp"
    # "vi" = Clean Masked jobs launched while it was still called Video Inpaint
    if prefix in ("cm", "vi"):
        return "cm"

    return None


# Register Batch context menu actions for prepared BCE jobs
# Consumed by Flame; returns menu action descriptors
def get_batch_custom_ui_actions():
    return [
        {
            "name": "BCE",
            "actions": [
                {
                    "name": "Results Import...",
                    "isVisible": lambda sel: get_bce_job_type(sel) in ("sam", "ip", "op", "ag", "cp", "cm"),
                    "execute": import_result,
                    "minimumVersion": "2023.1"
                },
            ],
        }
    ]
