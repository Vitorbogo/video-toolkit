# Voice treatment

`audio.eq` (`[[lowshelf|highshelf|peak, Hz, dB, q], ...]`) and `audio.exciter` (synthetic air) in the video preset.
Default: the voice untouched (no EQ, no exciter; the chain itself, compressor and loudness target, is picked by
`voice.py` from the recording's noise: SKILL.md step 3). The author's treatment is in `profile/<author>/voice.md`: copy its values into the video's
`preset.json`, and when its status is *testing*, offer the comparison again.

## Craft rules, true for any voice

- Compare variants as *full previews*: in 13 s samples the variants sound the same.
- Keep pitch natural: pitch shifting (asetrate + atempo) sounds awful.
- One low-end move is enough: adding density (a low-mid boost) on top of an EQ that already warms the voice
  muddies it.
