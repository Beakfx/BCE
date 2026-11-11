# Install ComfyUI for BCE (Linux)

This installs ComfyUI in an isolated folder without modifying your system shell.

---

## 1. Choose Install Location

Example:

```
~/comfy
```

```bash
mkdir -p ~/comfy
cd ~/comfy
```

---

## 2. Install Miniconda (local only)

Download Miniconda (Linux x86_64) from:

```
https://docs.conda.io/en/latest/miniconda.html
```

Install into:

```
~/comfy/miniconda3
```

Do NOT allow it to modify your .bashrc.

---

## 3. Create Comfy Environment

```bash
source miniconda3/bin/activate
conda create -n comfy python=3.12 -y
conda activate comfy
```

---

## 4. Install ComfyUI

```bash
git clone https://github.com/comfyanonymous/ComfyUI.git
cd ComfyUI
pip install -r requirements.txt
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128
```

---

## 5. Install ComfyUI Manager

```bash
cd custom_nodes
git clone https://github.com/ltdrdata/ComfyUI-Manager comfyui-manager
```

Restart ComfyUI after installing Manager.

---

## 6. Launch ComfyUI

```bash
cd ~/comfy/ComfyUI
source ../miniconda3/bin/activate comfy
python main.py
```

Open:

http://127.0.0.1:8188

---

## 7. BCE's node pack (every node, local and LAN)

BCE's templates load EXRs with BCE's own node pack, `ComfyUI-BCE`, and save
with ComfyUI's built-in Save Image (Advanced). So every local or LAN Comfy needs:

- **ComfyUI 0.23 or later** (Save Image (Advanced) arrived in 0.23; BCE is tested on 0.38.1)
- **The BCE pack** (from the ComfyUI folder, in Comfy's Python env):

```bash
cd custom_nodes
cp -r /path/to/BCE/comfy_nodes/ComfyUI-BCE .
pip install -r ComfyUI-BCE/requirements.txt          # OpenImageIO, for EXR in/out
```

When a BCE release updates the pack, copy it in again. Restart ComfyUI.

The still nodes need nothing else from BCE: their models are listed in
[workflows.md](workflows.md), and ComfyUI Manager offers to fetch missing ones.

---

## 8. The LTX nodes

Alpha Gen, Clean Plate and Clean Masked also need the LTXVideo pack and the
LTX 2.5 models. Tested on ComfyUI 0.38.1, torch 2.9.1+cu128, an RTX 4090 (24 GB).

**Node pack** (from the ComfyUI folder):

```bash
cd custom_nodes
git clone https://github.com/Lightricks/ComfyUI-LTXVideo
git -C ComfyUI-LTXVideo checkout 220e1d45aa0469f518e982102fca4dca92a61862
pip install -r ComfyUI-LTXVideo/requirements.txt
```

**Models** (into ComfyUI's `models/` folder, about 73 GB):

| Folder | File | Used by | Get it |
|---|---|---|---|
| `diffusion_models` | `ltx-2.5-22b-distilled-transformer-bf16.safetensors` (42 GB) | all three | [unsloth/LTX-2.5-GGUF](https://huggingface.co/unsloth/LTX-2.5-GGUF/tree/main/diffusion_models) |
| `vae` | `ltx-2.5-video-vae-conv-bf16.safetensors` | all three | [unsloth/LTX-2.5-GGUF](https://huggingface.co/unsloth/LTX-2.5-GGUF/tree/main/vae) |
| `vae` | `ltx-2.5-audio-vae-bf16.safetensors` | Alpha Gen | same |
| `clip` | `gemma4-12b-with-proj-ltx-2.5-bf16.safetensors` (26 GB) | Clean Plate, Clean Masked | [unsloth/LTX-2.5-GGUF](https://huggingface.co/unsloth/LTX-2.5-GGUF/tree/main/text_encoders) |
| `loras` | `ltx-2.5-22b-ic-lora-alpha-gen-0.9.safetensors` | Alpha Gen | [Lightricks/LTX-2.5-22b-IC-LoRA-Alpha-Gen](https://huggingface.co/Lightricks/LTX-2.5-22b-IC-LoRA-Alpha-Gen) |
| `loras` | `ltx-2.5-22b-ic-lora-clean-plate-1.0.safetensors` | Clean Plate | [Lightricks/LTX-2.5-22b-IC-LoRA-Clean-Plate](https://huggingface.co/Lightricks/LTX-2.5-22b-IC-LoRA-Clean-Plate) |
| `loras` | `ltx-2.3-22b-ic-lora-in-outpainting-0.9.safetensors` | Clean Masked | [Lightricks/LTX-2.3-22b-IC-LoRA-In-Outpainting](https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-In-Outpainting) |
| `embeddings` | `ltx25_gemma12b_empty_prompt.safetensors` (25 KB) | Alpha Gen | ships with BCE: `comfy_nodes/models/embeddings/` |

The unsloth repo is an ungated mirror of Lightricks' base files (same sha256).
The Lightricks LoRA repos are gated: sign in to Hugging Face and accept the
license once. All of it is under the LTX-2 Community License.

The empty-prompt file is the empty prompt run through the Gemma encoder once
and saved, so Alpha Gen never loads the 26 GB encoder.

**Check it:** open the GUI versions in `~/bce/templates/gui_versions/LTX_bce/`
in Comfy. No red nodes and no missing-model errors = ready. (The load node
wants a real EXR sequence path to actually run.)

