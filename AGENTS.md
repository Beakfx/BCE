# AGENTS.md — Batch Comfy Extensions (BCE)

Guidance for AI agents working in this repo, whether you're helping
someone install and debug BCE or changing its code.

A companion file, `GLOSSARY.md`, defines terms, the job folder layout,
naming conventions, and the per-category `[BCE:*]` tag details. This file
is rules and rationale; the glossary is reference. The code is the source
of truth when they disagree.

---

## The short version

- BCE is a set of **Flame Python hooks + Matchbox nodes**. A BCE node in
  Flame Batch renders its input, patches a ComfyUI API workflow template
  with the node's settings, runs it, and imports the result as a cached clip.
- **Six nodes.** Stills: Outpaint, Inpaint. Whole-clip: SAM3 (mattes),
  and three LTX 2.5 video nodes, AlphaGen, CleanPlate, CleanMasked.
- **Three backends**, a toggle in BCE Setup: local Comfy, LAN Comfy,
  cloud.
- **"Cloud" is two Comfy services on one account and one API key.**
  Outpaint, Inpaint and SAM3 go to stock **Comfy Cloud**. The LTX nodes go
  to the user's own **Comfy Build** deployment (`<id>.run.comfy.app`),
  made from `cloud_build/comfy-build.yaml`. The runner picks by node; the
  artist doesn't choose. Docs: `docs/install.md` §5d, `docs/cloud_build.md`.
- **Lifecycle:** Launch → Import. The runner is a detached process; Flame
  polls the job's status and flag files, colours the node, prints progress,
  and plays a sound when the job ends.
- **A framework, not just six tools.** Templates are plain tagged Comfy JSON,
  a node category is one Python file plus a Matchbox, and the shipped nodes
  are examples of the pattern. Changing a workflow or adding a node is the
  intended use.
- **v1.1 is in beta** (branch `beta` on the public repo). v1.0 is `master`.

---

## Helping someone install or debug

Install docs: `docs/install.md` (BCE, Setup, backends), `docs/comfy_install.md`
(ComfyUI on Linux; §7 = BCE's node pack, needed by every node; §8 = LTX pack and models), `docs/cloud_build.md`
(Comfy Build). Errors and fixes: `docs/troubleshooting.md`.

Where things live after install. `~/bce` is the default BCE location; the installer
asks, and saves the answer in `bce_home_location.txt` beside the code (`~` and `$USER`
allowed). Read `~/bce` below as that folder.

```
/opt/Autodesk/shared/python/BCE/      code (the hook), from flame_python/
    bce_home_location.txt             the BCE location (no file = ~/bce)
/opt/Autodesk/presets/<version>/matchbox/shaders/BCE/
                                      Matchbox nodes, per Flame version (Batch Search, node bin)
~/bce/config/config.json              made by BCE > Setup and Config (the installer only copies
                                      an existing one when the BCE location moves); mode 600
~/bce/templates/                      ComfyUI API templates (+ gui_versions/, write_nodes/)
~/bce/docs/                           docs; docs/usage/<shader>.md is the node's Usage window
~/bce/sounds/                         done / fail sounds
~/bce/bce_jobs/<category>/<job_id>/   job folders (safe to delete; imports are cached)
~/bce/comfy_cli/                      cloud tools (comfy-cli), only if picked at install
~/bce/comfy_build/<name>/             make_build.sh's Build spec and last push answer
```

What to ask for when debugging:

- `grep -F "[BCE]" ~/.flame*/flame*_app.log | tail -100` (Flame side)
- `<job>/comfy/runner.log` (backend side), plus `failed.flag` /
  `done.flag` / `cancelled.flag` in the same folder
- `tree <job_id>/` for a real job folder
- For cloud: the Comfy Cloud or Build job id from `runner.log`

Common snags, in rough order of how often they happen:

- **Comfy Python is the conda root, not the env.** It must be
  `.../miniconda3/envs/<env>/bin/python`. Setup's Comfy Root Browse
  finds it; hand-typing is the usual cause.
- **Port 8188 already in use**: another ComfyUI is running. BCE starts
  and stops its own local Comfy per job.
- **"BCELoadFrames" or "SaveImageAdvanced" missing** on local/LAN: the
  `ComfyUI-BCE` pack isn't in that Comfy, or ComfyUI is older than 0.23
  (`docs/comfy_install.md` §7).
- **LTX nodes on local**: missing `ComfyUI-LTXVideo` pack or a model file
  (`docs/comfy_install.md` §8).
- **LTX nodes on cloud**: Build Deployment blank in Setup, or the Build
  doesn't hold a model the template loads.
- **SAM3**: needs `ffmpeg` on the Flame workstation, on every backend.
- **Flame export names**: Flame's token insert can drop the `.` before the
  frame number, and Write node names keep stray spaces into file names.
- **Size warnings are warnings.** LTX wants 8n+1 frames, ≤145 frames,
  sizes ÷32 (CleanMasked ÷64) and about 1920×1088 max. BCE pads and crops
  to fit and warns loudly at launch, but never refuses: the artist may want
  to try it.

---

## Quality bar (for code changes)

A Flame TD opens `bce_outpaint.py` on a Sunday and follows it end to end
without Python expertise.

This outranks elegance, DRY, and abstraction. Flame is one controlled
platform. Do not write code as if it has to run on forty.

**Audience for the code:** Flame artists who can read Python. Not Python
engineers who happen to use Flame.

BCE must run on Flame 2024 (Python 3.10, PySide2) and on Flame 2026+
(Python 3.11+, PySide6). Don't use syntax or libraries newer than 3.10.

---

## Coding style

- Minimal.
- Linear top-to-bottom where possible.
- Clear over clever.
- Not overly defensive. Don't wrap everything in try/except; let real
  errors surface.
- No LLM-style abstraction sprawl. No three-line helpers that exist only
  to name one expression.
- No helper-function confetti. A helper has to genuinely improve
  readability or be reused at least twice.
- Comments explain *why*. Code says *what*.
- Prefer flat data (dicts, manifest JSON) over classes.

Reference style: the python hooks on the Logik Portal (e.g. Michael V's
`import_write_node.py`). When in doubt, match their shape.

---

## What you may edit

| File type                              | Rule                                                       |
|----------------------------------------|------------------------------------------------------------|
| `bce_*.py`                             | Edit freely within the style rules.                        |
| `pyflame_lib_bce.py`                   | **Do not edit.** Vendored PyFlame UI library (Michael Vaglienty). Treat like a dependency. |
| Matchbox files (`.xml`, `.glsl`, `.glsl.p`) | **Do not edit without asking.** BCE uses plain `.xml` menus and pass-through `.glsl` shaders only; no compiled `.mx`. `.glsl.p` is the browser icon. |
| ComfyUI templates (`*_API.json`, GUI versions) | **Do not edit without asking.** Workflow-author territory. |
| `comfy_nodes/ComfyUI-BCE/`             | Ask first. A change here means a new Build release for cloud users. |
| `cloud_build/comfy-build.yaml`         | Ask first. Every change is a new Build release.            |
| `docs/*.md`                            | **Do not edit without asking.** User-facing documentation. |
| `.clip` / OpenClip files               | **Do not edit.** Flame-generated.                          |

If a Python change appears to require an edit to one of the protected
file types, stop and surface it. Explain the why, name the file, propose
the change, and wait for confirmation.

---

## How verification works

Flame python only runs inside Flame. There is no headless test harness.

What an agent can do:

- Syntax-check / compile-check Python:
  ```
  for f in flame_python/bce_*.py; do python3 -c "import ast; ast.parse(open('$f').read())" && echo "OK: $f"; done
  ```
- Logic-review code paths.
- Dry-run API JSON patching against a captured manifest if one is provided.
- Read logs and `tree` output when the user attaches them.

What an agent cannot do:

- Launch or import. Those require clicking through Flame.

Do **not** claim a change is "tested." Say "compile-checks clean, logic
looks right, ready for a launch when you can run it."

---

## Logging

Every log line from BCE Python uses the `[BCE]` prefix, so
`grep -F "[BCE]" flame.app.log` works.

Flame provides two channels and BCE uses both deliberately:

- `flame.messages.show_in_console(...)` — appears in the artist's
  message console *and* lands in the app log. Use for things the
  artist must see (job launched, render failed, missing config).
  Warnings the artist must not miss start with `!!`.
- `print(...)` — app log only (Flame captures stdout into
  `flame*_app.log`). Use for diagnostic detail that would just be
  noise in the artist's UI.

`bce_lib` provides `msg()` for artist-facing output and `dbg()` for
debug-gated output. `dbg()` calls `print()` only when `BCE_DEBUG = 1`
at the top of `bce_lib.py` (default 0).

The runner has its own log, `<job>/comfy/runner.log`. While a job runs,
Flame's watcher posts a console line only when the phase changes.

Don't refactor existing log calls unprompted while working nearby on
something unrelated.

---

## Search order for Flame / Matchbox / Batch / PyNode / socket / Mux questions

When you need to verify Flame-side behavior, search in this order. Stop
as soon as you have a real executable example.

1. `logik-portal/python` GitHub repo (community scripts — *executable
   examples*).
2. `forum.logik.tv` (Flame community Q&A).
3. Autodesk Flame forum.
4. Official Autodesk Flame docs.

Prioritize community scripts over docs/speculation. If you can't find an
example, say so rather than guessing at an API.

For ComfyUI questions, vanilla Comfy docs are fine. For Comfy Cloud
(asset upload, history_v2 download, available custom nodes, output
`type=temp` vs `type=output`), the `cloud.comfy.org` docs are also a
primary source: cloud behavior differs from local. For Builds and
deployments, `comfy build --help` / `comfy deploy --help` (comfy-cli)
and the platform.comfy.org docs.

---

## Repo / install layout

```
flame_python/                 the Flame hook (installed to /opt/Autodesk/shared/python/BCE/)
    bce_lib.py                shared Flame-side helpers, Setup UI
    bce_launch.py             launch orchestration, menus, job watcher, cancel
    bce_runner.py             detached backend process (stdlib only)
    bce_outpaint.py           \
    bce_inpaint.py             |
    bce_SAM.py                 |  one file per node category
    bce_alpha.py               |
    bce_cleanplate.py          |
    bce_cleanmasked.py        /
    pyflame_lib_bce.py        vendored, do not edit
matchbox/                     Matchbox nodes (.xml, .glsl, .glsl.p icon)
templates/                    ComfyUI API templates; gui_versions/ for people; write_nodes/ Flame Write File presets
docs/                         user docs; docs/usage/<shader>.md = the node's Usage window
resources/                    sounds/ (installed), images/ (icon masters)
comfy_nodes/ComfyUI-BCE/      BCE's own ComfyUI pack: whole-clip EXR load/save (LTX nodes)
comfy_nodes/models/           small model files BCE ships (the LTX empty-prompt conditioning)
cloud_build/comfy-build.yaml  the Comfy Build spec for the LTX nodes on cloud
install_bce.sh                installer: code + Matchbox to /opt (sudo), user files to the BCE location
```

The installer does **not** create `config.json`: the user makes it in
Flame's `BCE > Setup and Config`. Missing config is a warning, not a
fatal error. The installer doesn't touch ComfyUI either: `comfy_nodes/`
is copied into the user's Comfy by hand (`docs/comfy_install.md` §7); every node needs it.

---

## File responsibilities

Four-file pattern, repeated per node category:

| File                  | Owns                                                                 |
|-----------------------|----------------------------------------------------------------------|
| `bce_<node>.py`       | Node category definition. Manifest fields, API JSON patching, size checks. **This is the editable file for new node types.** |
| `bce_launch.py`       | Runtime orchestration. Render source, build manifest, create result OpenClip, spawn runner, watch the job, menus. |
| `bce_lib.py`          | Shared Flame-side helpers — config and Setup, OpenClip/import, write-template selection, Matchbox snapshot read, result-size math. |
| `bce_runner.py`       | Backend execution. Detached process. Launches local Comfy, talks to LAN Comfy, Comfy Cloud or a Build, downloads results. Stdlib only. |

`bce_runner.py` runs as a detached child process so Flame is not blocked.
Treat it as a separate program: it has its own logging and minimal imports.

### MES (Minimum Editable Stuff)

`bce_<node>.py` is the *one file an artist edits to make a new node
category*. It should contain only what is genuinely category-specific.
Everything else goes in `bce_lib.py`. When a category file drifts above
~500 lines, something belongs in lib.

---

## Adding a new node category

This is the canonical workflow. Don't invent a new shape.

1. Pick the ComfyUI workflow. Test it standalone in Comfy first, and on
   Comfy Cloud if it's a still-image node (see the cloud constraint).
2. Tag the Comfy nodes with `[BCE:*]` markers in their titles (see
   glossary for the full tag list).
3. Save two templates under `templates/`: `<name>_API.json` for
   runtime, plus a GUI version under `templates/gui_versions/` for
   artists to inspect/copy.
4. Build the Matchbox UI (`.xml` + `.glsl`). Use `BCE_Outpaint.xml`
   or `BCE_Inpaint.xml` as the style reference. Keep workflow popup
   titles to the short model name, about 12 characters at most: Flame
   gives a popup half a column, truncates the rest, and has no width
   setting. The steps slider default is fixed in the XML and doesn't
   change when the artist switches templates; steps, sizes and prompt
   style go in `docs/usage/<shader>.md`, shown by the `<shader> Usage`
   menu item.
5. Copy the closest existing `bce_<node>.py` (a still node: Outpaint;
   whole-clip: SAM or Alpha) and edit. The constants block at the top
   (`SHADER_NAME`, `WORK_SUBDIR`, `ARTIFACT_PREFIX`, etc.) is the first
   thing to change.
6. Patch the API JSON in the category file — read values from the
   Matchbox setup snapshot, substitute into tagged nodes.

---

## The `[BCE:*]` tag contract

BCE finds and patches Comfy nodes by reading tags embedded in node
titles:

- **Common tags**: `LOAD`, `SAVE`, `PROMPT`, `SEED`, `STEPS`,
  `SAMPLER` / `KSAMPLER`.
- **Category-specific tags** exist in one category only, e.g. `PAD`
  and `GUIDE` (Outpaint), `VIDTRACK`, `PREVIEW`, `INDEX` (SAM).

Full tag-by-tag detail lives in `GLOSSARY.md`. The actual
`bce_<category>.py` is the source of truth; verify against it.

### Still nodes: BCE Load Frames in, core Save Image (Advanced) out

```
[BCE:LOAD]  BCELoadFrames                 (comfy_nodes/ComfyUI-BCE)
            inputs["source"]          = <job>/source_frame/<base>.0001.exr
            inputs["frame_limit"]     = 1
            inputs["pad_to_multiple"] = 0      (still templates size the frame themselves)
            outputs: images, mask (= alpha; all ones when there's no alpha)

[BCE:SAVE]  SaveImageAdvanced             (core ComfyUI, 0.23+)
            inputs["filename_prefix"]           = <result_name_base>
            inputs["format"]                    = "exr"
            inputs["format.bit_depth"]          = "32-bit float"   (local Comfy offers only 32-bit)
            inputs["format.input_color_space"]  = "linear"         (= pixels written unchanged, no clamp)
```

The save node writes `<prefix>_00001_.exr` into Comfy's output folder and
reports it in `/history`. The runner renames (local: Comfy's output folder
is the job's `comfy_out/`) or downloads it (LAN, cloud) to the canonical
`comfy_out/<result_name_base>.<iter:04d>.exr`.

Radiance Read/Write (2.3.x) used to fill these slots. Radiance 3.x renamed
and reshaped them, and Comfy Cloud has the Write but no Read, so they're
gone from the shipped templates. The code still accepts them in a user's
own template.

### LTX nodes: BCE Load / Save Frames

The LTX templates load and save whole EXR sequences with `BCELoadFrames`
/ `BCESaveFrames` from `comfy_nodes/ComfyUI-BCE`. Locally they read and
write disk. On a Build the runner uploads the frames as tar chunks (one
upload is capped around 100 MB; up to 128 chunks) and switches the tagged
loaders to `BCELoadFramesChunks`, the same loader with 128 chunk inputs: the
Build only fetches an upload that sits alone in its own input. Graphs only
ever carry the small `BCELoadFrames`; don't put the Chunks node in a
template. Same template on every backend. LTX facts: 8n+1 frames
(BCE pads the tail with repeats and drops them on import), sizes ÷32
(CleanMasked ÷64, BCE pads and crops back), 145 frames tested max.

### Cloud-only mutations (stock Comfy Cloud, still nodes)

The cloud runner does two graph surgeries, both scoped to the tagged
`[BCE:LOAD]` node only — never to every LoadImage in the graph (Qwen,
SAM, and future workflows have multiple loaders):

1. `[BCE:LOAD]` is mutated to LoadImage, pointing at the uploaded TIFF.
2. An `InvertMask` is spliced between the LoadImage MASK output and
   downstream mask consumers.

`[BCE:SAVE]` stays as Save Image (Advanced) on cloud: it's core. On a Build
the only change is the loader swap to `BCELoadFramesChunks` (below).

---

## Backends

| Backend | Nodes | Source transport | Result transport | Notes |
|---|---|---|---|---|
| local | all | EXR on disk | EXR on disk | BCE starts and stops Comfy per job, output folder = the job's `comfy_out/`; local jobs queue. |
| LAN | all | EXR on a shared path | EXR via `/view` (stills), shared path (LTX) | Comfy runs as a service on the render node. Same Work Root path on both machines. Least tested. |
| Comfy Cloud | Outpaint, Inpaint | 16-bit RGBA TIFF upload | EXR via `/api/view` | LoadImage swap + mask invert; output filename from `history_v2`. |
| Comfy Cloud | SAM3 | 8-bit TIFF frames → H.264 movie (ffmpeg) | MP4 / mattes | |
| Comfy Build | AlphaGen, CleanPlate, CleanMasked | EXR tar chunks | EXR tar chunks | User's own deployment; runner starts it if stopped. |

### The cloud constraint (read this before designing a new template)

**Still-image templates must run on local, LAN, and stock Comfy Cloud
from one file.** Comfy Cloud runs a fixed set of custom nodes. If a
custom node appears in a shipped still template, it has been verified
working on cloud.

- Prefer nodes that exist on Comfy Cloud.
- If a node is local-only, the whole template is local-only — label it
  that way and don't try to make it cloud-portable with runtime patching.
- The cloud mutations above are the only ones. Do not add more.

**Whole-clip EXR video nodes (the LTX nodes)** can't meet that: stock
Comfy Cloud has no EXR input and lacks the LoRAs. Their cloud path is a
Comfy Build that mirrors the local node set, so the template runs
unchanged. Any deploy command uses `--min 0` (scale to zero). `--min 1`
keeps a GPU running and billing around the clock.

### Cloud asset filenames

Comfy Cloud writes output assets with hashed names, not the friendly
display name. Do **not** assume the blob filename equals
`<result_name_base>.0001.exr`. The cloud runner must:

```
submit prompt
wait for status success
fetch history_v2
recursively find the actual output filename/type/subfolder
download via /api/view
save locally as canonical:
    comfy_out/<result_name_base>.<iter:04d>.exr
```

### Local completion

Poll `/history` until the `[BCE:SAVE]` node's output appears, then take the
filename from that record. Do not scan directories — Flame may be playing
back a heavy timeline while this runs.

---

## Footguns — do not do these

- **Do not** rewire every LoadImage on cloud. Only the `[BCE:LOAD]`-
  tagged node. Multi-loader workflows (Qwen, SAM) break if you scan
  globally.
- **Do not** bring Radiance back into a shipped template. 3.x broke the
  2.3 nodes, and Comfy Cloud has no Radiance Read.
- **Do not** set Save Image (Advanced) to 16-bit EXR: local ComfyUI only
  offers 32-bit float and rejects the prompt.
- **Do not** use `FluxKontextImageScale` in a BCE template. It goes through
  8-bit (Lanczos), center-crops to a preset size, and leaves the mask uncropped.
- **Do not** add `--force-fp16` to the local Comfy launch. It makes
  Flux.2 and Qwen render black.
- **Do not** patch `SamplerCustomAdvanced.seed`. On modern split graphs
  the real noise source is `RandomNoise.noise_seed` — tag and patch that
  (`[BCE:SEED]`).
- **Do not** assume cloud output blob filename matches `<base>.0001.exr`.
  Get it from `history_v2`.
- **Do not** apply runner-side mask inversion on local/LAN. That fix is
  cloud-only.
- **Do not** auto-create `config.json` at install time. Missing config
  is a warning that routes the user to `BCE > Setup and Config`.
- **Do not** validate `comfy_root` / `comfy_py` strictly at save time —
  cloud-only users legitimately have neither.
- **Comfy Python gotcha:** users will set `comfy_py` to the miniconda
  root. It must be the env Python: `.../miniconda3/envs/<env>/bin/python`.
  Setup's Comfy Root Browse (`find_local_comfy` in `bce_lib.py`) fills
  `comfy_root` (the folder with `main.py`) and `comfy_py` (first candidate
  that can `import torch`); Save runs it too. There is no `comfy_dir` key.
- **Do not** mismatch popup index and `TEMPLATE_N` constants. Flame
  saves the popup value as a positional integer, not the label string.
  `TEMPLATE_0` / `TEMPLATE_1` / … must stay in lockstep with the
  `PopupEntry` order in the matching `.xml`. Flame saves Matchbox values
  by position in *layout* order (page, column, row), not XML order.
- **Do not** run `comfy build update` on the Build spec. It pins every
  pip package from the local env and the release fails on the builder.
- **Do not** deploy with `--min 1`.
- **Do not** turn size warnings into refusals.

---

## Caching

`~/bce/bce_jobs/<category>/<job_id>/` is safe to delete between jobs —
Flame imports are fully cached because BCE forces MediaHub `cache_mode`
on during import and restores it after. This fixed the long-standing
"missing media after purge" issue. **Do not change the cache-mode
handling without understanding that history.**

The SAM transport movie under `<job>/source_video/` is kept after the
job on purpose, so re-renders against the same source clip don't
re-export the frames. The TIFF frames themselves are disposable once
the movie is built.

---

## Colour

BCE is pass-through: no colour conversion anywhere. The imported result
wears the source clip's colour tag. The LTX CleanPlate and CleanMasked
models want Rec709 or ACEScct in, not linear; BCE warns on a linear tag
but doesn't convert. Every node warns when a source has values outside
0–1, because the models clip them. Unknown tag in = Unknown tag out.

---

## References

- `GLOSSARY.md` — terms, naming, job folder layout, full `[BCE:*]` tag
  detail.
- `docs/` — install, usage, workflows, troubleshooting, cloud Build.
- Logik Portal Python script library — reference for Flame python style
  and APIs. Michael V's `import_write_node.py` is a representative
  example.
- `forum.logik.tv` — Flame community Q&A.
- `cloud.comfy.org` and platform.comfy.org docs — Comfy Cloud and Builds.
