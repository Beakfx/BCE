# BCE — Batch Comfy Extensions

**Bring ComfyUI workflows into Autodesk Flame's Batch.**

![BCE nodes in a Flame Batch schematic — Outpaint, Inpaint, and SAM, with the Inpaint note open](docs/bce_readme_graphic.png)

BCE is a framework for getting shots out of Flame, through ComfyUI, and back
again, without leaving Flame. It's Flame native: a BCE node sits in Batch
like any other node, with a Matchbox UI for its settings and the Note for its
prompt. You launch it from Batch, watch its progress in the message console
and the node's compass color, and the result comes back as a cached clip.
Everything the job used is saved with the Batch setup.

Under the hood it's an open system, built to be extended:

- **Templates** are plain ComfyUI workflow graphs. BCE finds the nodes it fills in
  by a `[BCE:*]` tag in their titles; everything else is yours to change.
  Swap a model or a sampler, save the JSON, done.
- **Nodes** are a Matchbox UI (`.xml`), a pass-through `.glsl`, and one short
  Python file. A new kind of BCE node starts as a copy of an existing one.
- **Backends** are a toggle: Comfy on your workstation, on a LAN render node, or
  in the cloud. Same template, same nodes.
- **Everything is readable**: Python a Flame TD can follow, JSON you can open
  in Comfy, MIT licensed.

If you've ever wanted to drop a ComfyUI workflow into the middle of a
Batch tree without leaving Flame, this is that.

---

## What's in the box

Six nodes, each covering a class of Comfy workflow:

- **BCE Outpaint** — extend single frames
- **BCE Inpaint** — replace or remove content using a matte
- **BCE SAM3** — use Segment Anything Models to generate mattes. Better than the Semantic keyer and faster than whatever Magic Mask thing you were doing. 
- **BCE LTX AlphaGen** — a matte for a whole shot, from LTX 2.5 video
- **BCE LTX CleanPlate** — a clean plate for a whole shot: describe the empty scene
- **BCE LTX CleanMasked** — remove or fill a matted area across a whole shot

Three render backends, switched with a toggle in Setup:

- **Local** — ComfyUI on your workstation
- **LAN** — ComfyUI on a render node, via a shared filesystem
- **Cloud** — Comfy Cloud (a paid plan + API key; the Free plan has no API access). The LTX nodes run on your own Comfy Build on the same account; see [install.md §5d](docs/install.md#5d-cloud-two-services-one-account)

You can use more than one — local for fast iteration, LAN if you have a render node, or cloud for offsite rendering. Cloud is good for when your GPU is busy, and great if you're on a Mac.

---

## Why BCE

A few things BCE does differently than the typical "drop a PNG into
Comfy" workflow:

- **Imports stay.** BCE forces MediaHub cache mode during import, so
  every result lands as a fully cached clip in Flame. Job folders on
  disk are safe to delete — your timeline keeps the media. No "missing
  source media" surprises after a purge.
- **Deterministic and archive-safe.** Every parameter — prompt, seed,
  sliders, every Matchbox value — lives in the Flame Batch setup. The
  prompt itself is stored in the BCE node's Note (to finally put that to good use). Pull a Batch setup out
  of archive six months later, re-render, get the exact same result.
- **Float EXR end-to-end on local and LAN.** Source plates go
  to Comfy as EXR and results come back as EXR — no PNG round-trip, no
  8-bit quantization between Flame and inference.
- **Cloud uses 16-bit RGBA TIFF transport.** Comfy Cloud doesn't
  currently support EXR `LoadImage`, so BCE uploads sources as 16-bit
  TIFF and gets EXR back. It's a kludge, and it's named as one — when
  cloud EXR support lands, BCE will switch.
- **Color space is preserved.** The clip BCE imports back into Flame
  wears the color space tag of the source clip — tested across project
  defaults plus oddballs like BMD Film and RED Dragon. Comfy's side of
  the pipeline is still yours to manage in your templates.
- **Three backends, one workflow.** Switch between local, LAN, and
  Comfy Cloud with a toggle in Setup. The same BCE template runs on
  all three (with some node compatibility caveats — see
  [workflows.md](docs/workflows.md)).
- **No black-box patching.** Every shipped template is a normal
  ComfyUI JSON. The `[BCE:*]` tag contract is the only thing BCE
  cares about; everything else is yours to inspect, change, or replace.

The trade-off: BCE constrains a workflow to what its Matchbox UI
exposes. For one-off experiments and workflows BCE doesn't cover,
fall back to ComfyUI directly. BCE is for the workflows you want to
drive from Flame.

---

## Install

Download the ZIP (or `git clone`), unzip, run the installer:

```
bash install_bce.sh
```

Beta testers: v1.1 is on the `beta` branch (`git clone -b beta https://github.com/Beakfx/BCE.git BCE-v1.1-beta`).

Then **BCE → Setup and Config** in Flame.

See **[install.md](docs/install.md)** for the full walkthrough, including
picking and configuring a backend.

### Your first job

1. Run the installer, restart Flame, then **BCE → Setup and Config**: pick a
   backend, fill in its fields, Save.
2. In Batch, add a BCE node: Search, start typing `BCE`. They're Matchbox
   nodes, also in the Matchbox node bin's `BCE` folder.
3. Connect your clip. Not sure what a node wants? Right-click it and open
   its **Usage** item.
4. Type the prompt in the node's Note, and set its values.
5. Right-click the node → **Launch AI Workflow**. Progress shows in the
   message console and the node's compass color.
6. When it's done, right-click the job's Write File node → **BCE → Results
   Import...**. The result comes in as a cached clip.

More in [usage.md](docs/usage.md).

---

## Documentation

- **[install.md](docs/install.md)** — install, setup, backend choice
- **[usage.md](docs/usage.md)** — the launch/import lifecycle, seeds, job folders
- **[workflows.md](docs/workflows.md)** — per-template guidance, backend compatibility
- **[troubleshooting.md](docs/troubleshooting.md)** — common errors and fixes
- **[comfy_install.md](docs/comfy_install.md)** — installing ComfyUI on Linux, plus the LTX node packs and models
- **[cloud_build.md](docs/cloud_build.md)** — your own Comfy Build, for the LTX nodes on cloud
- **[GLOSSARY.md](GLOSSARY.md)** — terms, naming conventions, job folder layout
- **[AGENTS.md](AGENTS.md)** — repo context, for AI assistants and contributors

---

## Requirements

- Autodesk Flame 2023.1 or later, Linux or Mac
- One backend: a local NVIDIA GPU, a LAN render node, or a paid Comfy Cloud plan (Standard or up)
- **SAM3:** `ffmpeg` on the Flame workstation — see [install.md](docs/install.md) for install commands
- **LTX nodes:** a 24 GB+ NVIDIA GPU locally, or a Comfy Build on cloud

---

## Approach

BCE treats GenAI as plate generation, not procedural reproducibility.
You're rendering an image, not building a deterministic pipeline node.
Iterate, pick a take, move on.

---

## Open by design

**Your own node categories.** When a workflow is shaped enough
differently that it needs its own UI (video instead of stills, two
inputs instead of one), copy an existing `bce_<node>.py`, edit the
constants at the top, build a matching Matchbox UI, and you have a
new BCE node type. The four-file pattern (`bce_<node>.py`,
`bce_launch.py`, `bce_lib.py`, `bce_runner.py`) keeps "the file you
edit" small. See [AGENTS.md](AGENTS.md) and [GLOSSARY.md](GLOSSARY.md)
for the contract details.

---

## Credits

- ComfyUI, the engine BCE drives.
- The Logik community, especially Michael V (pyflame.com) for the Flame
  Python style and reference scripts that helped define BCE's shape.
- Lightricks for LTX and its IC-LoRAs, and Meta for SAM.

---

## Author

Built by Beak for the Flame community.
Find me on [Logik](https://forum.logik.tv).

---

## License

See [LICENSE](LICENSE) and [legal.md](docs/legal.md).
