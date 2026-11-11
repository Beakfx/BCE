# BCE LTX CleanPlate
! No steps, baked into model
! Not linear: feed Rec709 or ACEScct, never ACEScg
! Prompt: describe the empty scene
> a quiet street, daylight
> empty room
! Clean Frame seldom helps: test a short range first
LTX 2.5 distilled + LTX 2.5 Clean Plate IC-LoRA.
- BCE adds the trigger phrase in front if it's missing.
- Empty Note: the trigger phrase only.

## Size and length
- Best at 1024×576, the size it was trained on. Works up to 1920×1088; over that warns at launch.
- The model works in 32×32 blocks, so sizes must be ÷32. BCE pads to fit and crops back.
- The model works in blocks of 8 frames, plus 1 to start ('8n+1'): 9, 17, 25, 33, 41, 49...
- BCE pads the end to fit and drops those tail frames on import.
- Trained on 49 frames, but that is not a hard limit. Expect more drift the longer it goes.
- Over 145 frames warns at launch.
- Start the range in the handles: first frames can be rough.

## Clean Frame
- Optional, input 2. Must match the first frame sent.
- Seldom helps, often makes it worse. Test a short range first (just sayin').

## Color and comp
- BCE does no color conversion. Feed Rec709 or ACEScct.
- Linear (ACEScg) comes back with lifted shadows and shifted color. Launch warns on a linear tag.
- The model moves source pixels (as always). Comp your plate back over the result.

[Full docs (web browser)](https://github.com/Beakfx/BCE/blob/master/docs/workflows.md)
