# BCE Workflows

This doc covers per-template guidance for the workflows BCE ships
with — recommended step counts, prompt quirks, known limitations,
and which backends each template runs on.

For the universal "how to use BCE" stuff (launch/import, seeds,
the Note field), see [usage.md](usage.md).

For the contract that lets you bring your own workflow or build a
new node category, see [GLOSSARY.md](../GLOSSARY.md) and
[AGENTS.md](../AGENTS.md).

---

## How to pick a template

Each BCE node category ships with one or more API templates under
`~/bce/templates/`. Pick the template in the BCE node's UI
via the workflow selector.

**API templates vs GUI templates.** BCE patches *API* templates at
render time. The `gui_versions/` subfolder contains the same
workflows in Comfy's GUI format — those are for inspection and
copy-paste into Comfy itself, not for BCE to load. If BCE says
"missing required BCE tag(s)," you probably picked a GUI template
by mistake.

**Steps don't follow the template.** The workflow selector shows only a short model name, e.g. "Flux1 Fill" or "Flux2 Klein". The steps
slider default is baked into the XML and doesn't change when you
switch templates — if you switch from a 12-step template to a 4-step
one and leave the slider alone, you're running 12 steps on a workflow
that expects 4. It'll look bad and take three times as long. Right-click
the node and open **<node name> Usage** for what the selected template wants,
then match your slider.

**Usage window.** BCE nodes have a `<node name> Usage` menu item: a quick reminder of
the selected template's model, sizes, prompt style, and what to watch for. It reads the node's
workflow selector, so the template you have selected comes first.

**Backend compatibility.** All templates BCE ships with run on local,
LAN, and cloud. On cloud, Outpaint, Inpaint and SAM3 run on Comfy Cloud and
the LTX nodes on your own Comfy Build ([install.md §5d](install.md#5d-cloud-two-services-one-account)). Templates that rely on nodes outside Comfy Cloud's
supported set (LanPaint, or anything else cloud won't run) are not
included — if one is added, its title should say so explicitly.

---

## Outpaint

Outpaint extends a single frame beyond its original borders, filling
in new pixels via diffusion. Inputs: one image. Outputs: one image
at the requested padded size.

**Pick two sides.** Best results come from extending top and bottom, or left and right, not all four.

**Comping the offset.** After each Outpaint render, BCE prints axis offset values to the Flame messages window — X and Y distances to shift your comp node's axis so your original plate lands square in the center of the new frame. Read those values before you start pushing and cursing in the action node.

### Flux.1

**Model:** `flux1-fill-dev.safetensors`

Good at preserving texture in the extended area. Can struggle on large adds. Default 12 steps is fine — with guidance at 29 and a descriptive prompt, diminishing returns kick in early.

**Prompt:** Start with *"extend the image naturally…"* then describe the scene. The mechanical opener suppresses hallucination (random objects, sea monsters) that guidance alone doesn't always catch.

**Resolution limit.** Flux.1 gets unreliable above ~1.0 MP of generated output. The launch dialog shows the calculated megapixel count (ADDING x.xx MegaPixels) so you can catch this before you launch. Try to keep your added area within that budget.

**Pixel shift.** Like all Flux models, Flux.1 will move your source pixels slightly. Always comp the original back over the result. The BCE message in the Flame messages window gives you the axis offset values to use as a cheat for your comp.

### Flux.2

**Model:** `flux-2-klein-9b.safetensors`

A general-purpose image edit model repurposed for outpainting — the same model as Flux.2 Inpaint, with different masking, output size, and prompt. BCE fills the pad area with a black border and the prompt tells the model to replace it. It's a hack, but it works well.

**Prompt.** The default *"replace the border by extending the image naturally…"* is load-bearing. Skip it and the model may leave black patches at the edges. Add your scene description after it.

**Strengths.** Better than Flux.1 at adding objects and features that look like they belong. Faster, and fewer random artifacts. It does soften and shift source pixels a bit more than Flux.1, but the results are hard to compare directly — different training data, different character. Expect a "feels different" takeaway rather than a measurable quality delta. Probably the future default, since BFL doesn't appear to be shipping a dedicated Flux.2 Fill.

**Resolution limit.** Handles up to ~4 MP of total frame, plate plus added, with up to 2 MP recommended by BFL. The whole frame is generated, so check the output size in the launch dialog.

**Steps.** 4, the step count the model is distilled for. 8 gives different detail, not more (like a new seed).

**Known quirk — black border artifact.** Occasionally one or more edges will have a residual black outline — a side effect of the border-replacement approach. First try adding *"extend the image into the black border"* to your prompt — that often clears it. If not, rerun with a different seed; most renders come out clean.

---

## Inpaint

Inpaint replaces or removes content within a frame using a matte.
Inputs: front image + matte. Outputs: one image at source resolution.

**Matte required.** The BCE inpaint node won't launch without a matte connected. No exceptions.

**Change the prompt — the default is a placeholder.** The Note field loads with *"inpaint prompt"* as a reminder. It does nothing on its own. Replace it with what you actually want: `"remove girl"` or something as detailed as `"add graffiti to wall — artistic tags, some sloppy gang lettering, old peeling paint, faded"`. A more descriptive prompt can be better when generating new content.

**Mask softness.** Hard mattes can make blending rough at the edges. A little softness helps the model blend; comping your original back over the result helps more. BCE workflows ship with all feathering and blending parameters off — Comfy is not a comp tool,  especially if you're sitting on a Flame :).

### Flux.2 Klein 9B

**Model:** `flux-2-klein-9b.safetensors`

The same model as Flux.2 Outpaint, here used for inpaint. Default 4 steps. Beyond that — try it and find out. The two inpaint models have different character; which one works better depends on the shot.

### Qwen Edit 2511

**Model:** `qwen_image_edit_2511_int8_convrot.safetensors` + `Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors` (4-step distilled)

Newer model, only recently in use. Different character from Flux.2 Klein — hard to measure directly, but you'll feel it. Qwen can shift and twist pixels harder than Klein, so comping your original plate back in matters even more here.

**Steps.** 4 is the default (Lightning LoRA, distilled for low step counts). In our one test on a warehouse plate, 40 steps without the LoRA took about 15 times as long and looked no better. 3 can look less baked; 8 or 16 with the LoRA goes cartoony.

**The model never sees the matte.** Only the sampler uses it, discarding anything outside at every step. So "inside the masked area" does nothing in a prompt. The model sizes an object blind, and whatever lands past the matte is cut off. When adding an object, make the matte bigger than the object, but keep it off anything that should stay in front.

**Prompt the light and the distance.** `add a coke machine` got a glowing display fridge that looked pasted in. `add an old Coke machine against the back wall of the warehouse, turned off and dusty, standing in shadow, lit only by the dim warehouse light, far from camera` sat in the scene. Same plate, same seed, one take each, so treat it as a pointer.

**Why 2511.** BCE used Qwen Edit 2509 until v1.1. On Comfy Cloud, 2509 returned black frames from BCE's 16-bit source, and 2511 doesn't.

---

## The LTX nodes: what they share

Alpha Gen, Clean Plate and Clean Masked are whole-clip nodes: one launch sends
the whole range, and the result comes back the same size and length. They run
LTX 2.5 22B distilled with an IC-LoRA per node, so there's no steps slider:
the step count is baked into the model.

- **Frames: 8n+1.** LTX works in blocks of 8 frames plus 1 to start: 9, 17,
  25 ... 145. The Range End slider steps by 8 so you land on one. Any other
  length works too: BCE pads the tail with repeats and drops them on import.
- **Length:** 145 frames is the longest tested. Over that warns at launch.
- **Size:** about 1920×1088 max (over that warns). The model works in blocks
  (÷32, Clean Masked ÷64): BCE pads to fit and crops back. A crop or ROI in
  Flame beats a full plate.
- **Clamp to 0–1** before the node. An unclamped grade turns results to goop.
- **Backends:** local and LAN need the LTX packs and models
  ([comfy_install.md §8](comfy_install.md#8-the-ltx-nodes)); cloud needs your
  own Comfy Build ([cloud_build.md](cloud_build.md)).

---

## Alpha Gen

**Node:** BCE LTX AlphaGen. **Model:** LTX 2.5 distilled + the LTX 2.5 Alpha Gen IC-LoRA.

A matte of the shot's main subject, the whole range in one go. No prompt, no
box, no matte to steer it: it picks the subject itself. If it picks the wrong
one, crop or ROI the shot in Flame so the subject you want is the obvious one.

**Any encoding works** (Rec709, ACEScct, linear): only the matte comes back.

**Watch for:** ghosting on fast motion, and faint noise just off black (check
with gamma).

The prompt is pre-encoded and ships with BCE (`ltx25_gemma12b_empty_prompt`),
so the 26 GB text encoder never loads.

---

## Clean Plate

**Node:** BCE LTX CleanPlate. **Model:** LTX 2.5 distilled + the LTX 2.5 Clean Plate IC-LoRA.

Removes what moves through the shot and gives back the empty scene, the whole
range in one go. Input 2 takes an optional clean frame.

**Prompt: describe the empty scene,** e.g. `a quiet street, daylight`. BCE
adds the LoRA's trigger phrase in front if it's missing; an empty Note sends
the trigger phrase only.

**Size and length.** Best at 1024×576, the size it was trained on; works up
to 1920×1088. Trained on 49 frames, but that's not a hard limit: expect more
drift the longer it goes. **Start the range in the handles:** the first frames
can be rough.

**Clean frame.** Optional. It must match the first frame sent. It seldom
helps, and in our tests it has more often made the result worse: test it on
a short range before you commit a long one. The launch dialog says whether
one is plugged in.

**Color.** Feed Rec709 or ACEScct, never linear (see Clean Masked below).

**Comp your plate back.** The model moves source pixels, as they all do.

---

## Clean Masked

Clean Masked removes or fills a matted area across a shot, using LTX 2.5 with the LTX 2.3 in/outpainting IC-LoRA. Inputs: front, matte, optional clean frame. Outputs: a clip at source size and length.

**Not an edit tool.** That's Lightricks' own note on their inpaint workflow, and our tests agree: it removes and fills, but it won't place props. Two different prompts on the same stump gave nearly the same debris pile. To add an object, edit a still and comp it. Feeding the painted frame as the clean frame is the other route, but the clean frame seldom helps (see Clean Plate): test a short range first.

**Prompt.** Describe the scene, not the edit: `empty path`, not `remove girl`. Leave the Note default to fill to match the surroundings.

**Color.** Feed Rec709 or ACEScct, never linear. ACEScg comes back with lifted shadows and shifted color. BCE converts nothing, so launch warns on a linear tag. Same for Clean Plate.

**How BCE's graph differs from Lightricks' workflow.** Theirs is two stages, half resolution then a 2× refine, with mask dilation 32. Ours is one stage at plate size with dilation 10. Worth knowing if you compare results.

---

## SAM

**Node:** BCE SAM3. **Model:** `sam3.1_multiplex_fp16.safetensors`

Type what you want a matte of, and SAM3 finds and tracks it through the range. SAM sees an mp4 of the plate, not your EXR, and the matte comes back as a PNG sequence. That's still enough for real work: `faces, hair` pulls both in one launch, good enough to work with.

There's one menu item, **Launch AI Workflow**, and the Preview Ids button decides what you get back:

- **Preview Ids on:** a movie of the range with every object numbered.
- **Preview Ids off:** the matte for the range.

### Two ways to work it

*You know what you want.* Put the prompt in the Note, leave Preview Ids off, and launch. With no ids named, you get a matte of every match.

*You have a crowd.* Pick them out by number:

1. Put the prompt in the Note, turn Preview Ids on, and launch.
2. Read the ids off the movie. The big number is the id; the small one under it is confidence %.
3. Add the ids you want after your prompt, turn Preview Ids off, and launch:

   `people id=13,72`

`id=` has to come last in the Note. BCE takes it off before the prompt goes to SAM.

**Keep prompt, Threshold, Max Objects and range Start the same between the preview and the matte.** Change any of them and the numbers can point at different objects, or at nothing. The launch dialog warns about an id that Max Objects rules out.

### Prompting SAM3

The Note takes a short description, not a sentence. Replace "subject prompt" with yours, or leave it (same as blank) for up to 64 of whatever SAM finds.

| Try | Prompt |
|---|---|
| Plain nouns | `people`, `car tires`, `windshields` |
| A description | `man wearing hat` |
| A position | `man in the middle`, `girl on the right` |
| Several things | `man, gun`, `faces, hair` |
| Picked by id | `people id=13,72` |

- **Commas split the prompt into separate searches**, so keep them out of a single description.
- **Keep it short.** The limit is 32 tokens per prompt. SAM3 is built for a noun plus a few descriptors, and it's weaker on long phrases or anything it has to reason out.
- **Be specific when a shot has several of the same thing,** or use the preview and pick by id.

Comfy's [SAM 3.1 page](https://docs.comfy.org/tutorials/utility/video-segment-sam3) is the official reference, though a short one, and the [SAM 3 paper](https://arxiv.org/abs/2511.16719) goes deeper. Comfy's `eye:2, window panels:4` tip does nothing here: the video tracker ignores the number, and Max Objects is the only cap.

### Settings

- **Threshold** (default 0.5): higher gives fewer, surer objects. Lower finds more.
- **Max Objects** (default 0 = no limit, SAM3's own cap of 64): lower is faster, but once it's full, SAM stops finding new objects.
- **Frame Range:** off uses the Batch range, on uses Start to End only.

### If the matte is blank or wrong

1. **You used the confidence number.** An id that doesn't exist gives a black matte, with no error. Use the big number.
2. **Something changed since the preview.** Max Objects is the usual one. Run the preview again with the current settings.
3. **The prompt doesn't match anything in the shot.** Put `subject prompt` back in the Note and turn Preview Ids on to see what SAM finds, then prompt for that.
4. **Threshold is off.** Too high and it finds nothing, too low and it finds everything. Changing it means a new preview, since the ids can change.

---

## Color space on import

BCE does no color conversion. The result comes back tagged as whatever
the source was tagged, Unknown included: Flame leaves an Unknown tag out
of the source clip, so BCE stamps the result Unknown rather than let it
import as the project default. Launch warns on an Unknown source; tag
it before the BCE node if you know what it is.

The LTX Clean Plate and Clean Masked models want Rec709 or ACEScct in.
Linear (ACEScg) comes back with lifted shadows and shifted color, and
launch warns on a linear tag. Every node warns when the source goes
outside 0–1: clamp before the BCE node.

---

## Bring your own workflow

### Level 1 — new template, existing category

If your workflow fits an existing BCE category (Outpaint, Inpaint, SAM, or one of the LTX nodes), swapping in a custom template is straightforward.

1. Build and test the workflow standalone in ComfyUI first.
2. Tag the relevant nodes with `[BCE:*]` markers in their titles (see [glossary.md](glossary.md)). Easiest approach: copy the Load and Save nodes directly from an existing BCE API template — they're already tagged and wired correctly.
3. Save the API JSON to `~/bce/templates/` using the existing naming conventions. The GUI version goes in `gui_versions/` for your reference — BCE only loads API JSON.
4. Add a menu entry in the Matchbox XML for the new template.
5. Edit the top of the matching `bce_<category>.py` — one line, the template filename — to point at your new file.

The node category determines which tags BCE expects. Mismatches surface as "missing required BCE tag(s)" at launch.

### Level 2 — new category

New Matchbox UI, new Python category file, possibly new runner logic. See [claude.md](claude.md). Or ask your neighborhood robot.
