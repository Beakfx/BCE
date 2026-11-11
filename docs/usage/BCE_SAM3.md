# BCE SAM3
! Prompt: simple nouns, comma between things. Position words work too.
> man, gun
> faces, hair
> man in the middle

Model: SAM 3.1 multiplex.
- Replace "subject prompt" with yours, or leave it (same as blank) for up to 64 of whatever SAM finds.

## Preview Ids
- Preview Ids on, launch: a movie with every object numbered.
- Add the ids you want (the big number, not the small confidence %) after your prompt, turn Preview Ids off, and launch:
> people id=13,72
- No id= in the Note: a matte of every match.
- Same prompt, Threshold, Max Objects and range Start for Preview and matte, or the ids change.

## Settings
- Threshold: higher = fewer, surer objects. Lower finds more.
- Max Objects: 0 = no limit. Lower is faster; once full, SAM stops finding new objects.
- Frame Range: off = Batch range, on = Start to End only.

## Result
- Matte as a PNG sequence, range length.
- SAM sees an mp4 of the plate, not your EXR. Still good on faces and hair.

[Full docs: SAM (web browser)](https://github.com/Beakfx/BCE/blob/master/docs/workflows.md#sam)
