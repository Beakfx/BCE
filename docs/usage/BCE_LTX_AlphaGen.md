# BCE LTX AlphaGen
! No steps, baked into model
! No prompt needed
LTX 2.5 distilled + LTX 2.5 Alpha Gen IC-LoRA.
- It picks the "main subject": no box or matte to steer it.

## Size and length
- Trained size unknown, but maxes out ~1920×1088 (over that warns at launch). Figure a smaller crop/ROI is better.
- The model works in 32×32 blocks, so sizes must be ÷32. BCE pads to fit and crops back.
- The model works in blocks of 8 frames, plus 1 to start ('8n+1'): 9, 17, 25, 33, 41, 49...
- BCE pads the end to fit and drops those tail frames on import.
- Maxes out at 145 frames, over that warns you at launch.

## Plate
- BCE does no color conversion. Any encoding works (Rec709, ACEScct, linear): only the matte comes back.
- Clamp to 0–1: an unclamped grade turns the matte to goop.

## Result
- Matte, same size as the plate.
- Fast motion can ghost.
- Expect faint noise just off black: check with gamma.

[Full docs (web browser)](https://github.com/Beakfx/BCE/blob/master/docs/workflows.md)
