# BCE frame I/O nodes for ComfyUI.
#
# Load Frames: an EXR sequence in, as IMAGE + MASK, in frame order: a folder,
#   glob or %04d pattern. This is the one that goes in graphs.
# Load Frames (Chunks): the same loader, fed uncompressed tar chunks
#   (chunk_01..chunk_128) instead of a path. Only BCE's runner uses it: on a
#   Comfy Build it switches the graph's Load Frames to this one. Each uploaded
#   file has to sit alone in its own input for the Build to fetch it, hence the
#   128 inputs; keeping them off the graph node keeps that node small. The
#   cloud renames uploads to content hashes, so a folder glob would lose frame
#   order; inside a tar the frame names survive.
#
# Save Frames: IMAGE (+ optional MASK) out as numbered EXRs, <prefix>.0001.exr,
#   and reports every file to ComfyUI so a cloud job hands them back.
#
# Size: video models want sides in multiples of 32. Load Frames pads the plate up
# (bottom and right, repeating the edge pixels) and Save Frames crops back to the
# plate's size, so the result lines up pixel for pixel. Resizing instead would
# shift every edge.
#
# No colour transforms: pixels pass through as they came (BCE's rule; Flame
# does the colour conversion before and after).

import os
import glob
import shutil
import tarfile
import tempfile

import numpy as np
import torch
import OpenImageIO as oiio
import folder_paths


# 128 x ~96 MB uploads, about 12 GB of EXR per shot (145 frames of 4K RGBA half, uncompressed, is ~10 GB). Separate inputs, not one list:
# Comfy reads any list value as a node link ([node_id, slot]) and rejects the prompt.
# They live on Load Frames (Chunks) only, so the node people see stays small.
MAX_CHUNKS = 128


def read_exr(path):
    inp = oiio.ImageInput.open(path)
    if inp is None:
        raise RuntimeError(f"BCE Load Frames: can't open {path}: {oiio.geterror()}")
    spec = inp.spec()
    pixels = inp.read_image(0, 0, 0, spec.nchannels, oiio.FLOAT)
    inp.close()

    rgb = pixels[..., :3] if spec.nchannels >= 3 else np.repeat(pixels[..., :1], 3, axis=-1)
    alpha = pixels[..., spec.alpha_channel] if spec.alpha_channel >= 0 else np.ones(pixels.shape[:2], np.float32)
    return rgb, alpha


def find_frames(source):
    # Relative paths resolve against Comfy's input folder, as Radiance Read does.
    if not os.path.isabs(source):
        source = os.path.join(folder_paths.get_input_directory(), source)
    if os.path.isdir(source):
        source = os.path.join(source, "*.exr")
    if "%04d" in source:
        source = source.replace("%04d", "[0-9]" * 4)
    return sorted(glob.glob(source))


class BCELoadFrames:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "source": ("STRING", {"default": "", "tooltip": "Folder, glob or %04d pattern. Ignored when chunks are given."}),
                "frame_limit": ("INT", {"default": 0, "min": 0, "max": 100000, "tooltip": "0 = all frames"}),
            },
            "optional": {
                "pad_to_multiple": ("INT", {"default": 32, "min": 0, "max": 256, "tooltip": "Pad width and height up to this multiple (edge pixels repeated). 0 = no padding."}),
            },
        }

    RETURN_TYPES = ("IMAGE", "MASK", "INT")
    RETURN_NAMES = ("images", "mask", "frame_count")
    FUNCTION = "load"
    CATEGORY = "BCE"

    def load(self, source, frame_limit, pad_to_multiple=32, **chunks):
        chunk_paths = [chunks[k] for k in sorted(chunks) if chunks[k]]
        tmp_dir = None

        if chunk_paths:
            # Unpack every chunk into one temp folder; frame names inside the tars keep the order.
            tmp_dir = tempfile.mkdtemp(prefix="bce_frames_", dir=folder_paths.get_temp_directory())
            for path in chunk_paths:
                if not os.path.isabs(path):
                    path = os.path.join(folder_paths.get_input_directory(), path)
                with tarfile.open(path, "r:") as tar:
                    tar.extractall(tmp_dir, filter="data")
            files = sorted(glob.glob(os.path.join(tmp_dir, "*.exr")))
        else:
            files = find_frames(source)

        if frame_limit > 0:
            files = files[:frame_limit]
        if not files:
            raise RuntimeError(f"BCE Load Frames: no EXR frames found ({len(chunk_paths)} chunks, source '{source}')")

        try:
            frames = [read_exr(f) for f in files]
        finally:
            # The unpacked copy has done its job; don't leave a second copy of the plate on the worker.
            if tmp_dir:
                shutil.rmtree(tmp_dir, ignore_errors=True)

        rgb = np.stack([rgb for rgb, _a in frames])
        alpha = np.stack([a for _rgb, a in frames])
        h, w = rgb.shape[1:3]
        if pad_to_multiple > 0:
            pad_h = -h % pad_to_multiple
            pad_w = -w % pad_to_multiple
            rgb = np.pad(rgb, ((0, 0), (0, pad_h), (0, pad_w), (0, 0)), mode="edge")
            alpha = np.pad(alpha, ((0, 0), (0, pad_h), (0, pad_w)), mode="edge")

        images = torch.from_numpy(rgb)
        mask = torch.from_numpy(alpha)
        print(f"[BCE] Load Frames: {len(files)} frames, {w}x{h}" + (f" padded to {images.shape[2]}x{images.shape[1]}" if images.shape[1:3] != (h, w) else ""))
        return (images, mask, len(files))


class BCELoadFramesChunks(BCELoadFrames):
    @classmethod
    def INPUT_TYPES(cls):
        inputs = BCELoadFrames.INPUT_TYPES()
        for i in range(1, MAX_CHUNKS + 1):
            inputs["optional"][f"chunk_{i:02d}"] = ("STRING", {"default": ""})
        return inputs


class BCESaveFrames:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "images": ("IMAGE",),
                "filename_prefix": ("STRING", {"default": "bce", "tooltip": "Relative = Comfy's output folder. Absolute = that path (BCE local jobs)."}),
                "start_frame": ("INT", {"default": 1, "min": 0, "max": 999999}),
                "bit_depth": (["half", "float"],),
                "compression": (["piz", "zip", "dwab", "none"],),
            },
            "optional": {
                "mask": ("MASK",),
                "crop_width": ("INT", {"default": 0, "min": 0, "max": 16384, "tooltip": "Crop back to the plate's width (undoes Load Frames' padding). 0 = no crop."}),
                "crop_height": ("INT", {"default": 0, "min": 0, "max": 16384, "tooltip": "Crop back to the plate's height. 0 = no crop."}),
            },
        }

    RETURN_TYPES = ()
    OUTPUT_NODE = True
    FUNCTION = "save"
    CATEGORY = "BCE"

    def save(self, images, filename_prefix, start_frame, bit_depth, compression, mask=None, crop_width=0, crop_height=0):
        output_dir = folder_paths.get_output_directory()
        prefix = filename_prefix if os.path.isabs(filename_prefix) else os.path.join(output_dir, filename_prefix)
        os.makedirs(os.path.dirname(prefix), exist_ok=True)

        pixels = images.cpu().numpy().astype(np.float32)
        if mask is not None:
            alpha = mask.cpu().numpy().astype(np.float32)[..., None]
            pixels = np.concatenate([pixels, alpha], axis=-1)
        if crop_width > 0 and crop_height > 0:
            pixels = pixels[:, :crop_height, :crop_width]

        results = []
        for i, frame in enumerate(pixels):
            path = f"{prefix}.{start_frame + i:04d}.exr"
            spec = oiio.ImageSpec(frame.shape[1], frame.shape[0], frame.shape[2], oiio.HALF if bit_depth == "half" else oiio.FLOAT)
            spec.attribute("compression", compression)
            out = oiio.ImageOutput.create(path)
            if out is None or not out.open(path, spec):
                raise RuntimeError(f"BCE Save Frames: can't write {path}: {oiio.geterror()}")
            # VAE output reaches us with channels spread out in memory; OIIO refuses that
            # and would leave a header-only file, so hand it a packed copy and check the write.
            ok = out.write_image(np.ascontiguousarray(frame))
            error = out.geterror()
            out.close()
            if not ok:
                raise RuntimeError(f"BCE Save Frames: write failed for {path}: {error}")

            # Only files inside the output folder can be reported; a cloud job returns exactly these.
            rel = os.path.relpath(path, output_dir)
            if not rel.startswith(".."):
                results.append({"filename": os.path.basename(rel), "subfolder": os.path.dirname(rel), "type": "output"})

        print(f"[BCE] Save Frames: {len(pixels)} frames -> {prefix}.####.exr ({bit_depth}, {compression})")
        return {"ui": {"images": results}}


NODE_CLASS_MAPPINGS = {
    "BCELoadFrames": BCELoadFrames,
    "BCELoadFramesChunks": BCELoadFramesChunks,
    "BCESaveFrames": BCESaveFrames,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "BCELoadFrames": "BCE Load Frames",
    "BCELoadFramesChunks": "BCE Load Frames (Chunks)",
    "BCESaveFrames": "BCE Save Frames",
}
