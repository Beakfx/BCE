# BCE LTX CleanMasked
! Not an edit tool: it removes and fills. It won't place props.
! No steps, baked into model
! Not linear: feed Rec709 or ACEScct, never ACEScg
! Prompt: describe the scene, not the edit
> empty path
! Clean Frame seldom helps: test a short range first
LTX 2.5 distilled + LTX 2.3 in/outpaint IC-LoRA.
- Not "remove girl". Leave the Note default to fill to match.

## Size and length
- Crop to the area in Flame: it helps quality. Proven at 1280×704; over 1920×1088 warns at launch.
- This workflow uses 64×64 blocks, so sizes must be ÷64. BCE pads to fit and crops back.
- The model works in blocks of 8 frames, plus 1 to start ('8n+1'): 9, 17, 25, 33, 41, 49...
- BCE pads the end to fit and drops those tail frames on import.
- Over 145 frames warns at launch: 145 is the tested max.
- Start the range in the handles: first frames can be rough.

## Matte
- White = fill. Loose, soft mattes beat tight ones.

## Clean Frame
- Optional, input 3. Must match the first frame sent.
- Seldom helps, often makes it worse. Test a short range first (just sayin').

## Color and comp
- BCE does no color conversion. Feed Rec709 or ACEScct.
- Linear (ACEScg) comes back with lifted shadows and shifted color. Launch warns on a linear tag.
- The model moves source pixels (as always). Comp your plate back over the result.

[Full docs: Clean Masked (web browser)](https://github.com/Beakfx/BCE/blob/master/docs/workflows.md#clean-masked)
