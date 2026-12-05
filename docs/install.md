# Install BCE

BCE (Batch Comfy Extensions) is a framework for running ComfyUI workflows from
Flame Batch: a BCE node sends its input to Comfy and brings the result back as
a cached clip, so you never leave Flame. It ships with six nodes, and it's
built so you can change their workflows or add your own.

This guide walks you through installing BCE and picking a backend.
Most artists need 10 minutes for local install plus however long Comfy
takes to download models.

Paths in these docs say `~/bce`, the default **BCE location**. If you picked
another one when installing, read `~/bce` as that folder.

---

## 1. What you need

- Autodesk Flame 2023.1 or later, Linux or Mac
- One of:
  - **Local backend** — a workstation with an NVIDIA GPU and ComfyUI installed
  - **LAN backend** — a render node on your network with ComfyUI installed, plus a shared filesystem
  - **Cloud backend** — a paid Comfy Cloud plan ([platform.comfy.org](https://platform.comfy.org); Standard or up, the Free plan has no API access) and an API key. *Recommended default for Mac users — see [section 2](#2-mac-quick-path-cloud) for the short path.*
    Nodes that stock Comfy Cloud can't run (the LTX nodes today: Alpha Gen, Clean Plate, Clean Masked) need your own Comfy Build on cloud: see [section 5d](#5d-cloud-two-services-one-account).
- **SAM3** — requires `ffmpeg` on the Flame workstation, on every backend. See [Getting ffmpeg](#getting-ffmpeg) below. Outpaint, Inpaint, Alpha, Clean Plate and Clean Masked don't need it.

You can use more than one backend. Switching is a toggle in BCE Setup.

### Getting ffmpeg

ffmpeg is needed by SAM3 only: it turns the source frames into the movie SAM3 loads. The installer asks whether to continue without it.

**Linux (Rocky/RHEL):** Not in the default repos — four commands to get the full build (ProRes, H.264, and more):

```
sudo dnf install -y epel-release
sudo /usr/bin/crb enable
sudo dnf install --nogpgcheck -y \
  https://mirrors.rpmfusion.org/free/el/rpmfusion-free-release-$(rpm -E %rhel).noarch.rpm \
  https://mirrors.rpmfusion.org/nonfree/el/rpmfusion-nonfree-release-$(rpm -E %rhel).noarch.rpm
sudo dnf install -y ffmpeg ffmpeg-devel
```

The `$(rpm -E %rhel)` picks up your RHEL version automatically — same commands work on Rocky 8 and 9.
A minimal `ffmpeg` (free repo only, no `-devel`) is enough for BCE, but the full build is cheap insurance and unlocks ProRes and other codecs you'll want anyway. See also: [Jeff's write-up on logik.tv](https://forum.logik.tv/t/mp4-export/6969/4).

**Mac:**

```
brew install ffmpeg
```

If you don't have Homebrew: [brew.sh](https://brew.sh)

Confirm it's on the PATH: `ffmpeg -version`

---

## 2. Mac quick path (cloud)

Most Mac users want the cloud backend — no ComfyUI install, no Python
env to babysit, no GPU contention with Flame. This is the 5-minute path.

If you're a power user who wants local Comfy on Apple Silicon, skip
this and read [section 5](#5-pick-a-backend) — there's a community
guide linked in §5a.

Steps:

1. **Install ffmpeg** (if you haven't already):
   ```
   brew install ffmpeg
   ```
   No Homebrew? Get it from [brew.sh](https://brew.sh) first.

2. **Get a Comfy Cloud API key.** Sign up at
   [platform.comfy.org](https://platform.comfy.org), pick a paid plan
   (Standard or up: the Free plan has no API access, and BCE fails with
   `API Key authentication not supported in free tier accounts`), and
   generate a key.

   > [!WARNING]
   > **Two sites, no link between them:** [cloud.comfy.org](https://cloud.comfy.org)
   > is where workflows run. Account management and API keys live at
   > [platform.comfy.org](https://platform.comfy.org), and there is no
   > navigation between them. Go to platform.comfy.org first.

3. **Install BCE.** Download the release zip, unzip it, run:
   ```
   bash install_bce.sh
   ```
   The installer asks for `sudo` and copies code to
   `/opt/Autodesk/shared/python/BCE/`. It asks where to put BCE's own
   files; press Enter for `~/bce`.

4. **Restart Flame.**

5. **Configure BCE.** In Flame: **BCE → Setup and Config**. Fill in:
   - **Backend Mode** → `cloud`
   - **Cloud API Key** → paste the key from step 2
   - Leave Comfy Root and Comfy Python blank
   - Work Root can stay at its default

6. **Load the Matchbox nodes** — see [section 7](#7-load-the-bce-matchbox-nodes-in-flame).

You're done. Skip to §7 unless something goes wrong; the rest of this
doc is reference material.

---

## 3. Install BCE

Get BCE from [github.com/Beakfx/BCE](https://github.com/Beakfx/BCE): **Code →
Download ZIP** and unzip it, or clone it:

```
git clone https://github.com/Beakfx/BCE.git
```

**Beta testers:** v1.1 is on the `beta` branch. Pick `beta` in GitHub's branch
menu before Download ZIP, or:

```bash
git clone -b beta https://github.com/Beakfx/BCE.git BCE-v1.1-beta
```

From that folder, run the installer:

```
bash install_bce.sh
```

(Use bash install_bce.sh, not ./install_bce.sh — zip downloads often lack the executable bit, which makes ./ fail with Permission denied. bash sidesteps it on Linux and Mac.)

The installer will prompt for `sudo` (Flame's shared python folder is
owned by root). It copies code to `/opt/Autodesk/shared/python/BCE/`.

It then asks for the **BCE location**: one folder for config, job folders,
templates, docs, sounds and the cloud tools. Press Enter for `~/bce`, type `b`
for a folder browser, or type a path. BCE makes a `bce` folder inside the
folder you pick, unless it already ends in `bce`. Job folders can get big (a whole shot of
EXRs per job), so a data or network drive is a good home. `$USER` is allowed,
so one shop-wide answer works for every artist: `/mnt/nas/$USER`. The
choice is saved in `/opt/Autodesk/shared/python/BCE/bce_home_location.txt`;
run the installer again to change it. If you move it, the installer offers to
bring your config along; old job folders stay where they were.

The Matchbox shaders that drive the BCE Batch nodes go into Flame's own shader
folder, `/opt/Autodesk/presets/<version>/matchbox/shaders/BCE/`, for every
Flame version installed. **After installing a new Flame version, run the
installer again** so it gets them too.

The installer's last question, about **cloud tools** (`Install them? Y/n`), sets up comfy-cli,
which makes and deploys your own Comfy Build: BCE's cloud for every node that
stock Comfy Cloud can't run (see [5d](#5d-cloud-two-services-one-account)).
Today that's the LTX nodes, Alpha Gen among them; new nodes will most likely
run there too. If you'll render on cloud, press Enter (yes), then follow
[cloud_build.md](cloud_build.md). Local or LAN only? Answer n; re-run the
installer any time to add them.

When the installer finishes, restart Flame.

If you can't run the installer, see [Manual install](#manual-install) at
the end of this doc.

---

## 4. Run Setup

In Flame: **BCE → Setup and Config**.

Fill in:

- **Work Root** — where BCE writes job folders. The default, `bce_jobs` in
  your BCE location, is fine for local use. LAN users see section 5b.
- **Comfy Root** — local only. Browse to the folder you installed ComfyUI in
  and BCE fills in Comfy Root and Comfy Python for you
  (section 5a).
- **Comfy Python** — local only. Filled in when you Browse; type it only if BCE can't find it.
- **Cloud API Key** — paste from [platform.comfy.org](https://platform.comfy.org)
  (cloud only). It shows as dots; **API Key (show)** reveals it to check a paste.
- **Build Deployment** — cloud LTX nodes only: your Comfy Build's deployment
  URL (section 5d). `make_build.sh` prints it as its last step; it's also on
  your deployment's page at platform.comfy.org. Leave blank otherwise.
- **Backend Mode** — `local`, `lan`, or `cloud`.

Click Save.

---

## 5. Pick a backend

### 5a. Local

You need ComfyUI installed and working on the same workstation as Flame.

If you don't have ComfyUI yet, see [comfy_install.md](comfy_install.md)
for a Miniconda-based setup that doesn't touch your system Python.

**Mac users:** that guide is Linux-only. For Apple Silicon, this
[community install guide](https://github.com/vincyb/Installing-Comfyui-for-Apple-Mac-Silicon)
is a reasonable starting point — PyTorch and launch flags differ enough
that BCE doesn't ship a Mac guide. See section 5c for the cloud alternative.

Once Comfy runs standalone (browse to `http://127.0.0.1:8188` and load
the default workflow), set BCE Setup:

- Backend Mode → `local`
- Comfy Root → Browse to your Comfy install folder
- Comfy Python → filled in for you (check it, see below)

**Every node needs BCE's node pack in your Comfy**, and ComfyUI 0.23 or
later: see [comfy_install.md §7](comfy_install.md#7-bces-node-pack-every-node-local-and-lan).
The LTX nodes also need the LTXVideo pack and about 73 GB of models:
[§8](comfy_install.md#8-the-ltx-nodes).

BCE launches Comfy for you at the start of each render and stops it
when done to recover VRAM. You do not need to start it manually —
and stopping it is intentional, not a bug.

### Finding your Comfy Root and Comfy Python

In BCE Setup, Browse to the folder ComfyUI is installed in. The folder with
`main.py` in it works, and so does the one above it. BCE then:

- sets **Comfy Root** to the folder with `main.py`
- looks for Comfy's Python next to it: a `python` script beside the ComfyUI
  folder, any venv (`venv`, `.venv`, `venv-linux`...), or a conda env in
  `miniconda3` / `anaconda3` / `miniforge3`
- keeps the first Python that can load torch, and says in the message
  console what it found

Save does the same if you typed the folder instead of browsing. Nothing found is a warning, not a
stop: cloud-only users leave both fields blank.

**If BCE can't find your Python** (it lives somewhere unusual), find it
by hand and paste it into Comfy Python. With conda:

    conda env list          # lists your environments and their folders
    conda activate comfy    # use your env's actual name from that list
    which python            # prints the full path: THIS is your Comfy Python

It looks like `/home/you/miniconda3/envs/comfy/bin/python`. Not the base
`/home/you/miniconda3/bin/python`: that one has no torch.

Lost ComfyUI itself?

    find ~ -name main.py -path "*ComfyUI*" 2>/dev/null

To check both paths by hand:

    /your/comfy/python /your/ComfyUI/main.py --help

If that prints ComfyUI's help, both are right.

### 5b. LAN

A LAN render node is another machine on your network running ComfyUI.
BCE sends it each job.

**BCE doesn't start or stop Comfy on a LAN node** (it does for Local and
Cloud). Start Comfy there before you launch; it keeps running after.

**On the render node:**

1. Install ComfyUI (see [comfy_install.md](comfy_install.md)) with the
   models and custom nodes the templates need (section 6).
2. Start Comfy so other machines can reach it:
   ```
   python main.py --listen 0.0.0.0 --port 8188
   ```
   Without `--listen`, Comfy only answers on the render node itself.
   Comfy has no login, so keep it on a network you trust.
   If the node runs a firewall (Rocky does by default), open the port:
   ```
   sudo firewall-cmd --add-port=8188/tcp --permanent && sudo firewall-cmd --reload
   ```
3. Mount the artist's jobs folder at the same path the artist uses (see
   **Shared jobs folder** below).

**On the Flame machine, in BCE Setup:**

- Click **LAN** under Rendering Method (typing the address isn't enough).
- **Server Address**: the render node's IP or hostname, e.g. `192.168.0.70`.
- **Server Port**: `8188`, or whatever `--port` says on the render node.
- **Work Root**: the shared jobs folder.

To check the connection, open `http://192.168.0.70:8188` (your node's
address) in a browser on the Flame machine: Comfy's page should come up.
Then launch as usual.

**Shared jobs folder.** BCE gives Comfy file paths, not files: Comfy
reads each job's source frames from the job folder, and the LTX nodes
write their result frames into the job's `comfy_out`. (Still results
come back by download.) So the render node needs the jobs folder at the
same path the Flame machine uses, with read and write access.

One way to do it is a bind mount: share the artist's `~/bce/bce_jobs`
over the network *and* bind-mount it locally at `/mnt/bce_jobs`; the
render node mounts the same share at `/mnt/bce_jobs`. Work Root is
`/mnt/bce_jobs` in Setup, and every path resolves on both machines.

On the artist workstation:

1. Share `~/bce/bce_jobs` over the network (Samba, NFS, whatever your
   shop uses).
2. Bind-mount it to `/mnt/bce_jobs`. On Linux:
   ```
   sudo mkdir -p /mnt/bce_jobs
   sudo mount --bind ~/bce/bce_jobs /mnt/bce_jobs
   ```
   On Mac, use the equivalent (bindfs, or a symlink as a simpler
   substitute). Make it persistent however your OS handles boot-time
   mounts.
3. In BCE Setup, set Work Root to `/mnt/bce_jobs`.

On the render node, mount the artist's share at `/mnt/bce_jobs`.

**Switching between local and LAN:** leave Work Root on the LAN path
permanently. The bind mount means local renders still hit `~/bce/bce_jobs`
physically, so switching is just the Rendering Method buttons — no
path juggling. If the render farm is down, switch to cloud as the
fallback.

**No second machine: Comfy on the Flame box as another user.** Some setups run Comfy
under its own Linux user, so custom nodes can't touch the artist's
files. BCE can't start that Comfy itself, so Local mode won't work. Use
LAN mode pointed at this machine instead:

1. Start Comfy as its own user, listening on this machine only, e.g.
   `--listen 127.0.0.1 --port 8189` (any free port).
2. Let that user into the jobs folder. Comfy reads the source frames
   there and, for the LTX nodes, writes the result frames into each
   job's `comfy_out`. Once, as the artist (use your Comfy user's name):
   ```
   setfacl -m u:comfyuser:x ~ ~/bce
   setfacl -R -m u:comfyuser:rwX -m d:u:comfyuser:rwX ~/bce/bce_jobs
   ```
   The first line lets it pass through the folders above the jobs
   folder (here `~` and `~/bce`) without listing them. The second gives
   it the jobs folder; `d:` passes that on to every job made later.
   NTFS drives ignore these (everything is open there anyway), and some
   network shares handle permissions their own way.
3. In Setup, click **LAN** under Rendering Method (typing the address
   isn't enough), Server Address `127.0.0.1`, Server Port from step 1.
   Work Root stays where it is: both users see the same path.

### 5c. Cloud

The easiest backend to set up — no Comfy install needed.

> [!WARNING]
> **Two sites, no link between them:** [cloud.comfy.org](https://cloud.comfy.org)
> is where you run workflows. Account management and API keys are at
> [platform.comfy.org](https://platform.comfy.org) — and there is no navigation
> between them. Go to platform.comfy.org first.

1. Sign up at [platform.comfy.org](https://platform.comfy.org), pick a paid plan
   (Standard or up; the Free plan has no API access), and get your API key.
2. In BCE Setup:
   - Backend Mode → `cloud`
   - Cloud API Key → paste the key
   - Comfy Root and Comfy Python can stay blank
3. Click Save.

Cloud is also a good fallback when your local GPU is busy or your LAN
render farm is down.

**Mac:** Local Comfy works on Apple Silicon, but if MPS isn't cutting it,
cloud is the way — Comfy Cloud runs on RTX 6000s.

**Linux:** Worth noting - Flame and PyTorch both compete for VRAM. Cloud keeps
your GPU from exploding when you're hitting it hard.

### 5d. Cloud: two services, one account

"Cloud" in BCE Setup is really two Comfy services. BCE picks one per node; you
don't choose.

| Node | Runs on | Setup needs |
|---|---|---|
| Outpaint, Inpaint, SAM3 | **Comfy Cloud** ([cloud.comfy.org](https://cloud.comfy.org)) | API Key |
| Alpha Gen, Clean Plate, Clean Masked (LTX) | **Your own Comfy Build** (a deployment at `<id>.run.comfy.app`) | API Key + Build Deployment |

**Why two?** Comfy Cloud is a shared ComfyUI with a fixed set of nodes and
models. It can't read EXR, so BCE sends the still nodes' sources as 16-bit TIFF
and SAM3's as a small movie, and that works fine for a frame or a matte. The
LTX nodes send a whole shot of EXR frames and need BCE's own EXR node pack and
LoRAs that Comfy Cloud doesn't have. A Build is your own ComfyUI, with exactly
the nodes and models in BCE's spec, on a GPU that only you use. The LTX
templates run there unchanged, EXR in and EXR out.

**One account, one API key, one bill.** Both come off the same Comfy account
at [platform.comfy.org](https://platform.comfy.org). Both charge for GPU time:

- **Comfy Cloud:** your plan's credits pay for GPU time while a workflow runs.
  Some partner (API) nodes charge a fixed pile of credits per run on top; no BCE
  template uses any, so a BCE job only costs its GPU time.
- **Build:** GPU time per second while a worker runs (about $6/hr for an H100),
  plus model storage (about $15/month for BCE's 73 GB) for each release you
  keep, even stopped. Keep one release: `make_build.sh` offers to delete the old ones.

**Setting up a Build** takes about an hour the first time, once. Step by step:
[cloud_build.md](cloud_build.md). Without one, the LTX nodes still run on
local or LAN; on cloud they stop with `BCE_CLOUD_DEPLOYMENT not set (BCE Setup > Build Deployment)`.

If Builds hold up on real jobs, BCE may move the still nodes onto the Build
too: one service instead of two. Tester feedback decides.

---

## 6. Get the templates running in Comfy first

Before BCE, confirm the workflow dependencies are in place on your
local Comfy.

The shipped load nodes are EXR-based and don't have a file browser —
they're built for BCE, not manual use. For a quick dependency check,
temporarily swap the load node for a standard LoadImage, feed it any
test PNG, and run the workflow. Fix whatever ComfyUI Manager and model
errors throw at you until you get a clean render. Then close without
saving — you're just shaking out missing pieces, not changing the
workflow.

Cloud skips this step entirely.

---

## 7. Load the BCE Matchbox nodes in Flame

The installer puts the Matchbox files in Flame's shader folder,
`/opt/Autodesk/presets/<version>/matchbox/shaders/BCE/`, so the BCE nodes
show up like any other Matchbox:

- **Batch Search:** start typing `BCE`.
- **Node bin:** the Matchbox tab, in the `BCE` folder. If Flame was running
  during the install, click **Refresh** under the node bin.

How you organize Matchbox nodes long-term — node bins, favorites,
shelves, project templates — is up to you and your studio's
conventions. A shop that keeps shaders on a central server can copy the
`BCE` folder there; Flame's `sysconfig.cfg` sets where it reads Matchbox
shaders from.

Once a BCE node is in your Batch: put the prompt in its Note, set its
values, then right-click → **Launch AI Workflow**. When the job is done,
right-click its Write File node → **BCE → Results Import...**.
[usage.md](usage.md) has the full lifecycle.

If something goes wrong, every BCE log line is prefixed `[BCE]`, so you
can filter the Flame app log:

```
grep -F "[BCE]" ~/.flame*/flame*_app.log | tail -50
```

---

## Manual install

If you can't or don't want to run the installer:

**Code (requires sudo):**

```
sudo mkdir -p /opt/Autodesk/shared/python/BCE
sudo cp -r flame_python/* /opt/Autodesk/shared/python/BCE/
```

**Matchbox nodes (requires sudo; once per Flame version):**

```
sudo mkdir -p /opt/Autodesk/presets/<version>/matchbox/shaders/BCE
sudo cp -r matchbox/* /opt/Autodesk/presets/<version>/matchbox/shaders/BCE/
```

**User files** (`~/bce` here; for another BCE location, use that folder and
write its path into `/opt/Autodesk/shared/python/BCE/bce_home_location.txt`):

```
mkdir -p ~/bce/{config,docs,sounds,templates,bce_jobs}
cp -r docs/*      ~/bce/docs/
cp -r resources/sounds/* ~/bce/sounds/
cp -r templates/* ~/bce/templates/
```

The sounds are the done and fail sounds BCE plays when a job ends. Skip
them and BCE still works, silently; Setup can point at your own .wav files.

Restart Flame. Continue from section 4.

---

## Troubleshooting

The most common issues:

- **BCE menu doesn't appear in Flame** — check that
  `/opt/Autodesk/shared/python/BCE/` exists and contains `bce_*.py`
  files. Restart Flame.
- **"No BCE config found"** — expected on first run. Go to
  BCE → Setup and Config and fill it in.
- **Local render fails with `FileNotFoundError`** — Comfy Root or Comfy
  Python is wrong. In Setup, Browse to your Comfy folder again
  (section 5a).
- **Cloud render fails with `401 Unauthorized`** — API key is missing
  or wrong. Re-paste from [platform.comfy.org](https://platform.comfy.org).
- **`API Key authentication not supported in free tier accounts`** — the
  Comfy account is on the Free plan, which has no API access. Any paid plan
  (Standard or up) works. Partner-node credits don't count.
- **BCE nodes don't show in Batch Search** — run the installer again (it
  puts them in Flame's shader folder), then **Refresh** under the node bin.

If you hit something not listed here, check the app log (`grep "[BCE]"`
as shown above) and open an issue.
