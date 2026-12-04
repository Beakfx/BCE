# Your own Comfy Build: the cloud for nodes stock Comfy Cloud can't run

The LTX nodes (Alpha Gen, Clean Plate, Clean Masked) don't run on stock
Comfy Cloud. On the cloud backend they run on a **Comfy Build**: your own
copy of ComfyUI with BCE's nodes and the LTX models baked in, deployed onto
a GPU that only you use. [install.md §5d](install.md#5d-cloud-two-services-one-account)
explains why. This page is the how.

You only need this for the LTX nodes on cloud. Local and LAN don't need it,
and Outpaint, Inpaint and SAM3 run on stock Comfy Cloud without it.

> [!NOTE]
> **Beta.** Beak's Build has these same nodes and models, and passed all three
> LTX nodes. Making one from scratch with the script below, or on someone else's
> account, hasn't been tried yet. If a step breaks, send Beak what it printed.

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
  stays warm about 3 minutes after a job (billed), then shuts off. A deployment
  that says ready or stopped with no worker running costs no GPU time.
- **Model storage, $0.20/GB/month, for every release you keep**, *even one no
  deployment uses*. BCE's models are about 73 GB, so about $15/month per release.
  Four old releases left lying around cost about $60/month. Keep one: the script
  offers to delete the old ones when you update.
- Builds are free. Your plan caps how many you can have
  (Standard: 5 Builds, 2 deployments, 5 releases).

> [!WARNING]
> **Always `--min 0`.** `--min 1` keeps a GPU running and billing around the
> clock, whether or not you render anything.

---

## What you need

- A Comfy account on a paid plan (Standard or up) and its API key, saved in
  **BCE → Setup and Config → API Key**. It's the same key BCE uses for Comfy
  Cloud: one account and one key pay for both.
- BCE installed, with the **cloud tools** (next step).
- The BCE folder you installed from.

You don't need the LTX models on your machine, or ComfyUI. Comfy's builder
fetches the 73 GB itself; about 34 KB goes up your line.

---

## 1. Install the cloud tools

Run the BCE installer again if you said no the first time:

```bash
bash install_bce.sh
```

Press Enter (or **y**) at "Install them? Y/n". It puts comfy-cli, Comfy's command-line tool,
in `~/bce/comfy_cli` (about 315 MB), using the Python that comes with Flame.
Nothing is added to Flame's Python or your system's. Launching BCE jobs doesn't
use it: only making or updating a Build does.

## 2. Make the Build

From the BCE folder:

```bash
bash cloud_build/make_build.sh
```

It does five things:

1. **Push**: sends the recipe to your Comfy account. Free, seconds. If Comfy says
   it can't download a model, the script stops here.
2. **Release**: Comfy freezes the recipe and builds it. 5 to 15 minutes. No GPU
   charge, but from here each release bills model storage.
3. **Deploy**: asks first, because **this is where billing starts**. Copies the
   models next to an H100: 5 to 15 minutes, sometimes longer when Comfy is busy.
   Always `--min 0`.
4. **Clean up**: on an update, offers to delete the older releases no deployment
   uses. Say yes: each one bills about $15/month in storage.
5. **Stop**: offers to stop the deployment. Say yes: BCE starts it again when you
   launch a job.

Then it prints your deployment's URL.

Your copy of the recipe is `~/bce/comfy_build/bce/comfy-build.yaml`. Keep it: it
holds your Build's id, and updates need it.

If the deploy step fails (no GPU free, say), don't start over. This retries just
the deploy:

```bash
bash cloud_build/make_build.sh deploy
```

Beak uses H100 SXM. RTX PRO 6000 is cheaper per hour but had long cold starts
and no free GPUs often enough to give up on (2026-10).

## 3. Point BCE at it

In Flame, **BCE → Setup and Config**:

- **Build Deployment** → paste the URL. The full `https://dep-....run.comfy.app`
  URL or just the `dep-...` id both work.
- **Backend Mode** → `cloud`.

Two deployments, comma-separated, gives BCE a fallback: if the first has no
free GPU for 5 minutes, BCE stops it and tries the next.

## 4. Day to day

- **Launch a job and BCE starts the deployment itself** if it's stopped. It
  doesn't stop it afterwards: with `--min 0` the worker shuts off on its own a
  few minutes after the last job, and then only storage bills.
- **Watch it** on the Deploy page at platform.comfy.org: status, workers, 7-day
  spend.
- **Stop it** there too when you're done for the day, and check the status says
  Stopped. If it says `unhealthy` or `stop_failed`, stop it again.
- **Delete it, and the Build's releases,** to end the storage charge. Making it again is
  `make_build.sh deploy`, but it gets a new URL.

## Updating the Build

When a BCE release changes `comfy_nodes/ComfyUI-BCE` or `cloud_build/comfy-build.yaml`,
run the same script from the new BCE folder:

```bash
bash cloud_build/make_build.sh
```

Same deployment, same URL, nothing to change in BCE Setup. Once the new release
is deployed, say yes when the script offers to delete the old one. If you hit the
release limit, delete an old release at platform.comfy.org first.

---

## Gotchas

- **Adding your own model:** edit `cloud_build/comfy-build.yaml` by hand
  (filename, sha256, sizeBytes, sourceUri, type) and run the script again. Don't
  run `comfy build update`: it pins every pip package in your local Python, and
  the release then fails ("dependencies could not be installed").
- **The three Lightricks LoRAs are gated on Hugging Face.** They worked on Beak's
  account with nothing uploaded, but nobody else has tried. If the script stops
  after the push with a builder warning about one, send Beak that line.
- **Big shots:** a single upload is capped around 100 MB, so BCE splits the
  frames into chunks, up to 128 (about 12 GB). Upload speed is your line's:
  on a slow connection, transfer is most of the job time.
- `cloud.comfy.org`'s editor doesn't show Build jobs. Use the Deploy page, and
  BCE's own messages in Flame.
