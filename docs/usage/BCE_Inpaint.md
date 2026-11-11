# BCE Inpaint
Fills the matted area of one frame. Result is plate size, one frame per iteration.

## template 0: Flux.2 Klein 9B
! Steps 4
! Prompt: describe what ends up there, not the edit
> a green pepper plant, healthy, starting to fruit
> empty parking space
flux-2-klein-9b, distilled.
Non-commercial license on the model card: check before paid work.
Size: best up to 2MP (1920×1080), max 4MP (2048×2048). Template pads to ÷16, crops back.
- Main subject first.
- Positive only: no negative prompts.

## template 1: Qwen Edit 2511
! Steps 4 (3 can look less baked; more goes cartoony)
! Prompt: tell it the edit. Adding something? Say how it's lit and how far away
> remove the car
> add an old Coke machine against the back wall, turned off and dusty, in shadow, lit only by the dim warehouse light
qwen_image_edit_2511 int8 + 2511 Lightning LoRA.
Size: template pads to ÷8, crops back. Its reference view of the plate is scaled to 1MP.
- It never sees the matte: "inside the masked area" does nothing. It sizes the object blind, and anything past the matte is cut off.
- Adding an object: make the matte bigger than it, but keep it off anything that stays in front.
- Shifts and twists pixels harder than Klein, so comping your plate back matters even more.

## Every template
- The Note default "inpaint prompt" is a placeholder: replace it.
- More description can help when generating new content.
- The Steps slider doesn't follow the popup. Both shipped templates start at 4.
- Iterations: one version per frame of the result clip, seed +1 each.
- Plate over size: crop to the area in Flame, comp back.

## Matte
- Required: no matte, no job.
- A little softness helps the model blend. Hard mattes can go rough at the edges.

## Color and comp
- BCE does no color conversion, and neither model needs it: Rec709, ACEScg and ACEScct all work.
- The model alters pixels outside the matte too: grain, edges, color. Always comp your plate back over the result.

[Full docs: Inpaint (web browser)](https://github.com/Beakfx/BCE/blob/master/docs/workflows.md#inpaint)
