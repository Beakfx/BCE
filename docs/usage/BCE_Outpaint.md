# BCE Outpaint
Extends one frame past its borders. Result is the padded size, one frame per iteration.

## template 0: Flux.1 Fill
! Steps 12, Guidance 29
! Prompt: start with this opener, then describe the scene
> Extend the image naturally, matching the original lighting, perspective, and style.
flux1-fill-dev.
Non-commercial license on the model card: check before paid work.
Size: unreliable above about 1MP of generated output: the ADDING figure in the launch dialog.
- The opener suppresses hallucination: random objects, sea monsters.
- Keeps texture well. Can struggle on large adds.

## template 1: Flux.2 Klein 9B
! Steps 4
! Prompt: start with this opener, then describe the scene
> replace the border by extending the image naturally
flux-2-klein-9b, distilled.
Non-commercial license on the model card: check before paid work.
Size: best up to 2MP, max 4MP (2048×2048) of total frame, plate plus added: the "to" size in the launch dialog.
- The Note default is the Flux.1 prompt: replace it. Without the opener you get black patches at the edges.
- Black edge left over? Add: extend the image into the black border. Or try a new seed.
- Better at adding objects. Softens and shifts source pixels a bit more than Flux.1.
- The Guidance slider does nothing here: Flux.1 only.

## Every template
- Best results extending top and bottom, or left and right, not all 4.
- The Steps slider doesn't follow the popup: 12 for Flux.1, 4 for Klein.
- The launch dialog works it out before anything renders: ADDING x.xx MegaPixels, and size from → to. Check it against the limit above.
- Iterations: one version per frame of the result clip, seed +1 each.

## Color and comp
- BCE does no color conversion, and Flux doesn't need it: Rec709, ACEScg and ACEScct all work.
- Flame messages window prints X and Y axis offsets after each render: use them to land your plate in the comp.
- The model moves source pixels (as always). Comp your plate back over the result.

[Full docs: Outpaint (web browser)](https://github.com/Beakfx/BCE/blob/master/docs/workflows.md#outpaint)
