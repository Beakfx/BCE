# Cloud for the LTX nodes: make your own Comfy Build

The LTX nodes (Alpha Gen, Clean Plate, Clean Masked) don't run on stock
Comfy Cloud. On the cloud backend they run on a **Comfy Build**: your own
copy of ComfyUI with BCE's nodes and the LTX models baked in, deployed onto
a GPU that only you use. [install.md §5d](install.md#5d-cloud-two-services-one-account)
explains why. This page is the how.

You only need this for the LTX nodes on cloud. Local and LAN don't need it,
and Outpaint, Inpaint and SAM3 run on stock Comfy Cloud without it.

> [!NOTE]
> **Beta.** Beak's Build was made from this exact spec and passed all three LTX
> nodes. A Build made from scratch on someone else's account hasn't been
> tried yet. If a step below breaks, send Beak the command and its output.

---

## The words

| Word | What it is |
|---|---|
| **Build** | The recipe: ComfyUI version, custom node packs, model files. `cloud_build/comfy-build.yaml` in this repo. Free to keep. |
| **Release** | A frozen cut of the Build. Every change means a new release. |
| **Deployment** | A release running on a GPU class in a region, with its own URL (`https://dep-....run.comfy.app`). This is what BCE talks to. |
| **Worker** | One GPU actually running. With `--min 0` there are none until a job arrives. |

## What it costs

Check [comfy.org/pricing](https://comfy.org/pricing): these are from 2026-10.

- **GPU time, per second, only while a worker runs.** H100 SXM about $6.23/hr.
  A 2K Clean Plate of 33 frames costs about $0.50 including the cold start. A worker
  stays warm about 3 minutes after a job, then shuts off.
- **Model storage, $0.20/GB/month**, for as long as a deployment exists, *even
  stopped*. BCE's models are about 73 GB, so about $15/month. Only deleting the
  deployment ends it.
- Builds and releases themselves are free. Your plan caps how many you can have
  (Standard: 5 Builds, 2 deployments, 5 releases per Build).

> [!WARNING]
> **Always `--min 0`.** `--min 1` keeps a GPU running and billing around the
> clock, whether or not you render anything.

---

## What you need

- A Comfy account on a plan that includes Builds, and its API key (the same key
  BCE Setup already uses for Comfy Cloud: one account and one key pay for both).
- **comfy-cli** on any Linux or Mac machine with Python 3.10 or later.
- **The LTX model files on that machine** (list in
  [comfy_install.md](comfy_install.md#8-the-ltx-nodes)). `push` checks every file
  locally, then the builder fetches the public ones straight from Hugging Face,
  so your line only uploads BCE's small files. If you already run the LTX
  nodes locally, you have them; symlinks are fine.
- About an hour the first time, most of it waiting.

---

## 1. Install comfy-cli and sign in

```bash
python3 -m venv ~/.venvs/comfy-cli
source ~/.venvs/comfy-cli/bin/activate
pip install comfy-cli
comfy cloud login
```

Every command below runs in that venv (`source ~/.venvs/comfy-cli/bin/activate`
in a new shell).

## 2. Lay out a Build folder

The builder scans a ComfyUI-shaped folder. It doesn't need to be a working
ComfyUI, just the spec, the two node packs and the models:

```bash
BCE=/path/to/BCE                  # this repo
B=~/bce_build/ComfyUI
mkdir -p $B/custom_nodes $B/models/{clip,diffusion_models,embeddings,loras,vae}

cp $BCE/cloud_build/comfy-build.yaml $B/

# Node packs must be real folders: the builder skips symlinked packs.
cp -r $BCE/comfy_nodes/ComfyUI-BCE $B/custom_nodes/
git clone https://github.com/Lightricks/ComfyUI-LTXVideo $B/custom_nodes/ComfyUI-LTXVideo
git -C $B/custom_nodes/ComfyUI-LTXVideo checkout 220e1d45aa0469f518e982102fca4dca92a61862

# Models can be symlinks to wherever yours live.
M=/path/to/ComfyUI/models
cp $BCE/comfy_nodes/models/embeddings/ltx25_gemma12b_empty_prompt.safetensors $B/models/embeddings/
ln -s $M/clip/gemma4-12b-with-proj-ltx-2.5-bf16.safetensors           $B/models/clip/
ln -s $M/diffusion_models/ltx-2.5-22b-distilled-transformer-bf16.safetensors $B/models/diffusion_models/
ln -s $M/loras/ltx-2.5-22b-ic-lora-alpha-gen-0.9.safetensors          $B/models/loras/
ln -s $M/loras/ltx-2.5-22b-ic-lora-clean-plate-1.0.safetensors        $B/models/loras/
ln -s $M/loras/ltx-2.3-22b-ic-lora-in-outpainting-0.9.safetensors     $B/models/loras/
ln -s $M/vae/ltx-2.5-video-vae-conv-bf16.safetensors                  $B/models/vae/
ln -s $M/vae/ltx-2.5-audio-vae-bf16.safetensors                       $B/models/vae/
```

## 3. Check it, then push it

```bash
cd ~/bce_build
comfy build validate ComfyUI
comfy build push ComfyUI --dry-run      # offline: shows what would upload
comfy build push ComfyUI
```

`--dry-run` hashes every model file: minutes on 73 GB. Don't run it on a
Flame workstation while it's playing heavy media off the same drive.

The dry run should show only small uploads (the BCE node pack and the 25 KB
empty-prompt file). If it wants to upload a multi-GB model, its sha256 doesn't
match the spec: you have a different file under the same name.

The first push creates the Build on your account and writes its id into
`comfy-build.yaml`. Keep that file: it's your Build now.

## 4. Cut a release

```bash
comfy build release create ComfyUI --target linux/nvidia --watch
```

A few minutes. Note the `releaseId` it prints.

## 5. Deploy it

```bash
comfy deploy refs compute               # which GPUs are free where, right now
comfy deploy up ComfyUI --create --name bce-h100 --release <releaseId> \
    --gpu h100-sxm --region anywhere --min 0 --max 1
```

The first start stages the models onto the GPU host: 5 to 15 minutes. After
that, a cold job starts in about a minute.

Beak uses H100 SXM. RTX PRO 6000 is cheaper per hour but had long cold starts
and no free GPUs often enough to give up on (2026-10).

## 6. Point BCE at it

Copy the deployment URL from the `up` output or from the Deploy page at
[platform.comfy.org](https://platform.comfy.org). In Flame, **BCE → Setup and
Config**:

- **Build Deployment** → paste it. The full `https://dep-....run.comfy.app` URL
  or just the `dep-...` id both work.
- **API Key** → the same key as for Comfy Cloud.
- **Backend Mode** → `cloud`.

Two deployments, comma-separated, gives BCE a fallback: if the first has no
free GPU for 5 minutes, BCE stops it and tries the next.

## 7. Day to day

- **Launch a job and BCE starts the deployment itself** if it's stopped. It
  doesn't stop it afterwards: with `--min 0` the worker shuts off on its own a
  few minutes after the last job, and then only storage bills.
- **Watch it** on the Deploy page at platform.comfy.org: status, workers, 7-day
  spend.
- **Stop it** when you're done for the day:
  ```bash
  comfy deploy stop ComfyUI --deployment bce-h100
  comfy deploy status ComfyUI --deployment bce-h100
  ```
  `unhealthy` bills like `ready`. If you see `stop_failed`, run stop again.

## Updating the Build

When a BCE release changes `comfy_nodes/ComfyUI-BCE` or `cloud_build/comfy-build.yaml`:

```bash
cp -r /path/to/BCE/comfy_nodes/ComfyUI-BCE ~/bce_build/ComfyUI/custom_nodes/
cd ~/bce_build
comfy build push ComfyUI
comfy build release create ComfyUI --target linux/nvidia --watch
comfy deploy up ComfyUI --deployment bce-h100 --release <new releaseId> --min 0 --max 1
```

Same deployment, same URL, nothing to change in BCE Setup. If you hit the
release limit, delete an old release first.

---

## Gotchas

- **Don't run `comfy build update`.** It pins every pip package in your local
  Python, and the release then fails on the builder ("dependencies could not be
  installed"). If you need to add a model, add its entry to `comfy-build.yaml`
  by hand (filename, localPath, sha256, sizeBytes, sourceUri) and keep the
  empty `pipDependencies` block.
- **Gated Hugging Face weights** (the Lightricks LoRAs) are fine: the spec names
  them by `sourceUri` and the builder fetches them. A plain `curl` of the same
  URL gets 401; that's expected.
- **Big shots:** a single upload is capped around 100 MB, so BCE splits the
  frames into chunks, up to 128 (about 12 GB). Upload speed is your line's:
  on a slow connection, transfer is most of the job time.
- `cloud.comfy.org`'s editor doesn't show Build jobs. Use the Deploy page, and
  BCE's own messages in Flame.
