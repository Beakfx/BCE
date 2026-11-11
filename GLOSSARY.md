## BCE Glossary of Terms

### BCE

**BCE**
Batch Comfy Extensions. A framework for sending shots from Flame Batch to ComfyUI and bringing the results back, without leaving Flame. A BCE node is a Matchbox with its own UI, loads into Batch like any other shader, and is launched from its right-click menu: BCE renders its input, fills in a tagged ComfyUI workflow template from the node's settings, runs it on the chosen backend (local, LAN or cloud) and imports the result as a cached clip.
Open by design: templates are plain Comfy JSON, node categories are one Python file plus a Matchbox, and the shipped nodes are examples of the pattern as much as tools.

**BCE Node**
A Matchbox-based UI node in Flame Batch, such as `BCE Outpaint`, `BCE Inpaint`, `BCE SAM3`, or the LTX nodes `BCE LTX AlphaGen`, `BCE LTX CleanPlate`, `BCE LTX CleanMasked`. The Matchbox node is the artist-facing control panel.

**BCE Category**
A family of BCE behavior, usually mapped to one Python prep hook and one Matchbox UI. Current examples:

```
Outpaint
Inpaint
SAM
Alpha Gen
Clean Plate
Clean Masked
```

---

## Flame / Batch Terms

**Matchbox Node**
The Flame Batch node that provides the BCE UI. It usually does little or no image processing. It acts as a parameter carrier.

**Matchbox Setup Snapshot**
The saved `.matchbox_node` file captured at launch. BCE reads this file to extract prompt, sliders, toggles, thresholds, etc.

**Write File Node / Write Node**
The Flame node BCE creates at launch to render source media into the job folder. BCE uses its generated name to classify job type:

```
op_<short>_src   = Outpaint
ip_<short>_src   = Inpaint
sam_<short>_src  = SAM matte
samp_<short>_src = SAM preview
ag_<short>_src   = Alpha Gen
cp_<short>_src   = Clean Plate
cm_<short>_src   = Clean Masked
```

**Mux Node**
The node BCE inserts between the source and the Write File node. For Outpaint/Inpaint it may freeze one frame. For SAM and the LTX nodes it renders the range.

**Still node / whole-clip node**
Still nodes (Outpaint, Inpaint) send one frame per iteration. Whole-clip nodes (SAM3, AlphaGen, CleanPlate, CleanMasked) send the whole range in one job.

**Compass Node**
The Flame Batch visual grouping BCE creates around the Write File node. It marks the job and changes color as the job state changes (running, done, failed, cancelled). Its name is the job label: the node name without "BCE", plus the job's time, e.g. `CleanPlate305_154455`.

**Frame Code Mode / FCM**
Flame/OpenClip frame-rate mode. For BCE SAM, the TIFF Write File template (`bce_wf_tiff8`) should use:

```
<FCM>-3</FCM>
```

Meaning: conform/match the Batch frame rate.

---

## Job Terms

**Job**
One BCE render package on disk.

Example:

```
~/bce/bce_jobs/sam/20260516_133719/
```

**Job ID**
The timestamp folder name for a job.

```
20260516_133719
```

**Job Short ID**
Shorter ID used in filenames: time with seconds, then month and day, so two launches in one minute don't collide.

```
133719_0516
```

**Job Folder**
The root directory for one BCE job. Contains `manifest.json`, source media, Comfy API JSON, output media, and setup snapshots.

**Manifest**
`manifest.json`. The job contract. It records paths, filenames, user settings, workflow choice, SAM state, output state, and import targets.

**API JSON**
The ComfyUI API-format workflow JSON patched by BCE. This is what the runner submits to Comfy.

**Template**
A reusable Comfy API JSON or Flame Write File setup used as a starting point. BCE patches templates per job.

---

## Job Folder Layout

**`mbox/`**
Stores the saved Matchbox setup and patched Write File setup.

```
mbox_setup.matchbox_node
mbox_setup.xml
mbox_setup.1.glsl
write_patched.export_node
```

**`comfy/`**
Stores the patched Comfy API JSON and runner status files.

```
sam_<short>_API.json
runner.log          the runner's own log; read this first when a job fails
status.txt          current phase, polled by Flame for the console and compass colour
warnings.txt        warnings the runner found (size, range), shown in Flame
done.flag           job finished; Flame imports
failed.flag         job failed; holds the first real error
cancelled.flag      the artist cancelled it (BCE > Cancel AI Workflow)
comfy_server.log    local backend: ComfyUI's own output
```

**`source_frame/`**
Source frames rendered by Flame, plus the source `.clip`. Still and LTX nodes write EXR. SAM writes an 8-bit uncompressed TIFF sequence (Flame's PNG writer was the slow step).

```
cp_<short>_src.0001.exr
sam_<short>_src.0001.tif
sam_<short>_src.clip
```

For SAM, the TIFFs may be deleted after the transport movie is built. The `.clip` should remain.

**`source_video/`**
Stores the SAM transport movie.

```
sam_<short>_transport.mp4
```

**`comfy_out/`**
Stores final or preview results from Comfy.

```
samp_<short>_preview.mp4
sam_<short>.0001.png
cp_<short>.0001.exr
```

For LTX jobs the runner deletes the 8n+1 padding frames before import.

---

## Media Terms

**Source Frame / Source Plate**
The image or sequence exported from Flame for Comfy to process.

**Transport Movie**
The temporary MP4 created from the SAM TIFF sequence and sent to Comfy.

Important: this is **not** a Flame proxy, proxy render, or deliverable.

```
source TIFF sequence -> transport movie -> Comfy
```

**Chunks**
How the LTX nodes get a shot onto a Comfy Build: the runner packs the source EXRs into tar files of about 96 MB each (one upload is capped around 100 MB), up to 128 per shot. BCE Load Frames unpacks them on the worker.

**Preview Movie**
The SAM movie of the range with every object numbered.

```
samp_<short>_preview.mp4
```

**Matte Sequence**
The final SAM matte, a PNG sequence the length of the range.

```
sam_<short>.0001.png
```

**Last Result Movie**
Manifest field pointing to the movie BCE should import, for the SAM preview.

```
"last_result_movie": "/path/to/samp_<short>_preview.mp4"
```

---

## SAM Terms

**BCE SAM3**
The BCE node for SAM video segmentation / tracking. One node, one menu item: its Preview Ids button picks the preview or the matte.

**SAM3**
The current SAM implementation being used. BCE naming stays general enough to allow SAM2/SAM4/RMBG/etc. later.

**Preview Ids**
The Matchbox button that makes a launch return the numbered preview movie instead of the matte.

**`next_action`**
SAM manifest field the runner reads to know which result it's making.

```
"next_action": "preview"
```

or:

```
"next_action": "render"
```

**Object ID**
The number SAM gives a tracked object: the big number on the preview movie. The small number under it is confidence %, not an id.

**`id=`**
BCE's syntax at the end of the Note, e.g. `people id=13,72`. BCE takes it off the prompt and sends the ids as `object_indices`. No `id=` means every match.

**Max Objects**
The most objects SAM may track. 0 = no limit (SAM3's own cap of 64).

**Threshold**
Detection threshold for SAM. Higher is stricter; lower is more permissive.

**`object_indices`**
The Comfy SAM input string listing which IDs to extract.

```
"0,3,5"
```

Blank means all available tracked objects.

---

## Comfy / Runner Terms

**Runner**
`bce_runner.py`. The detached process that submits the patched API JSON to Comfy, waits for completion, downloads/copies results, updates manifest, and writes `done.flag` (or `failed.flag` / `cancelled.flag`).

**Job Watcher**
The Flame-side timer that polls each running job's `status.txt` and flags: posts phase changes to the message console, colours the compass, plays the done or fail sound.

**Local Queue**
Local jobs wait their turn: one ComfyUI on port 8188 at a time. Tickets live in `<work root>/.local_queue/`; the console says how many jobs are ahead.

**Backend**
Where Comfy runs.

```
local
lan
cloud
```

**Local Backend**
Comfy runs on the same workstation. BCE starts Comfy and points it at the job folders.

**LAN Backend**
Comfy runs on another machine using the shared BCE job folder, at the same path on both machines. The least-tested backend.

**Cloud Backend**
Two Comfy services on one account and API key. BCE picks by node:

- **Comfy Cloud** ([cloud.comfy.org](https://cloud.comfy.org)) for Outpaint, Inpaint, SAM3. BCE uploads the source as an asset (16-bit TIFF, or SAM's movie) and downloads the result via `/api/view`.
- **Comfy Build** for the LTX nodes: the user's own deployment (`https://<id>.run.comfy.app`) of the spec in `cloud_build/comfy-build.yaml`. BCE uploads EXR chunks and gets EXRs back. Setup field: Build Deployment.

Account management and API keys are at [platform.comfy.org](https://platform.comfy.org) — separate site, no direct link.

**Build / Release / Deployment / Worker**
A Build is the recipe (ComfyUI version, node packs, models). A Release is a frozen cut of it. A Deployment runs one release on a GPU class and has the URL BCE talks to. A Worker is one GPU actually running; with `--min 0` there are none between jobs. See `docs/cloud_build.md`.

**Asset Hash / Blob Name**
Cloud’s storage filename, usually a hash-like name ending in `.mp4`. This is what the API needs, not the friendly display name.

**Display Name**
Cloud/UI-friendly name shown to humans. Do not rely on this for API download.

**Temp Output**
Cloud/Comfy output type used by SAM preview. Usually downloaded with:

```
type=temp
```

**Output Output**
Cloud/Comfy output type used by final saved results. Usually downloaded with:

```
type=output
```

**`done.flag`**
Small file written when the runner completes successfully. Import checks for it.

---

## Workflow Terms

**Launch AI Workflow**
The one step on the BCE node. Reads the Matchbox node, snapshots the setup, creates the job folder and Write File branch, patches the Comfy API JSON, checks sizes and ranges (warnings, never refusals), and starts the backend. For SAM, this builds the transport movie and runs the preview or the matte.

**Cancel AI Workflow**
Main menu BCE > Cancel AI Workflow: pick running or queued jobs and stop them on whichever backend they're on.

**Results Import**
BCE > Results Import..., on the job's Write File node: imports the finished result back into Flame as a cached clip. The watcher's done notice says when it's ready.

**8n+1**
LTX works in blocks of 8 frames plus 1 to start: 9, 17, 25 ... 145. BCE pads the tail with repeats of the last frame and drops them on import.

**Match the Batch**
BCE SAM’s frame-rate rule: derive timing from Flame’s rendered `.clip`, preserving rational rates like:

```
24000/1001
```

for ffmpeg transport creation and Comfy video settings.

---

## BCE Tags in API JSON

**`[BCE:LOAD]`**
The Comfy node BCE patches with the source input.

For SAM:

```
"video": "<uploaded-or-local-transport.mp4>"
```

**`[BCE:PROMPT]`**
The prompt text node.

**`[BCE:VIDTRACK]`**
SAM3 video tracking node. BCE patches threshold and max objects.

**`[BCE:PREVIEW]`**
SAM3 preview node. Produces the numbered object-ID preview movie.

**`[BCE:INDEX]`**
SAM3 Track-to-Mask node. BCE patches `object_indices`.

**`[BCE:SAVE]`**
Final save/output node. For the SAM matte, this is Save Image (PNG). For the LTX nodes, BCE Save Frames (EXR).

**`[BCE:SEED]`**
The noise source: `RandomNoise.noise_seed` on split graphs, or the LTX sampler's seed.

**`[BCE:FPS]`**
LTX nodes: the frame rate, from the source `.clip`.

**`[BCE:KEYFRAME]` / `[BCE:USE_KEYFRAME]`**
Clean Plate / Clean Masked: an optional clean frame (a BCE Load Frames node) and the switch that turns it on.

**BCE Load Frames / BCE Save Frames**
BCE's own ComfyUI nodes (`comfy_nodes/ComfyUI-BCE`): load and save a whole EXR sequence, with alpha as the mask. Pad to a block size on load, crop back on save. On a Build, the runner switches Load Frames to **BCE Load Frames (Chunks)**, the same loader with 128 chunk inputs (one upload per input, which is how a Build fetches files). Only the small Load Frames goes in graphs.

---

## Naming Conventions

**Outpaint prefix**

```
op_
```

**Inpaint prefix**

```
ip_
```

**SAM prefix**

```
sam_
```

**SAM preview prefix**

```
samp_
```

**LTX prefixes**

```
ag_   Alpha Gen
cp_   Clean Plate
cm_   Clean Masked
```

**Source Write node**

```
sam_<short>_src
```

**Transport movie**

```
sam_<short>_transport.mp4
```

**Preview result**

```
samp_<short>_preview.mp4
```

**Matte result**

```
sam_<short>.0001.png
```

---

## Current Known Debt

**Runner size**
`bce_runner.py` is getting too large. Future refactor should make runner behavior more data-driven.

**SAM preview button storage**
Matchbox bools save by position in `ShaderParameters`. This works, but it is fragile.

**LAN**
Not smoke-tested since the Radiance refactor; SAM and the LTX nodes on LAN are untested.

**Transport lifecycle**
Transport movie is durable within the job. The TIFF sequence is disposable after transport creation.
