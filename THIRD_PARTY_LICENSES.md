# Third-party licenses

## video-editing-skill — Frank Heijdenrijk

`src/vtk/engine.py` started as a copy of `scripts/edit_video.py` from
https://github.com/social-media-skills/video-editing-skill (commit `8b6fcf6`, 2026-10-30) and
became our own code, changed freely. The MIT license requires the notice below to
accompany the copied parts:

```
MIT License

Copyright (c) 2026 Frank Heijdenrijk

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## ffmpeg-skill — kajisho5 (reference, nothing copied)

- Source: https://github.com/kajisho5/ffmpeg-skill
- License: MIT
- None of its code is in this repository. If any is ever copied, include its copyright
  notice and the original license text here.

## Poppins — caption and cover font

- Files: `assets/fonts/Poppins-*.ttf`
- License: SIL Open Font License 1.1 (`assets/fonts/OFL-Poppins.txt`)

## Fluent Emoji — Microsoft

- Source: https://github.com/microsoft/fluentui-emoji (3D set)
- License: MIT, Copyright (c) Microsoft Corporation
- Committed in `presets/illustration/styles/cards/assets/` (`man_office_worker_3d_default.png`,
  `face_with_symbols_on_mouth_3d.png`, `anger_symbol_3d.png`) so the `cards` example works offline. Illustrations
  also download more of them per video into `videos/<name>/illustration/assets/` (not committed).
