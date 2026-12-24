# Third-party licenses

## video-editing-skill — Frank Heijdenrijk

`src/vtk/engine.py` started as a copy of `scripts/edit_video.py` from
https://github.com/social-media-skills/video-editing-skill (commit `8b6fcf6`, 2026-10-30) and
became our own code, changed freely. Its rendering, captions, audio chain, cut sheet, chapters and
command line were removed (#22); the cut-decision core remains. The MIT license requires the notice below to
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

## JetBrains Mono — code font of the `screens` illustration style

- Source: https://github.com/JetBrains/JetBrainsMono, release v2.304 (`fonts/ttf/JetBrainsMono-SemiBold.ttf` of its zip,
  unchanged)
- File: `presets/illustration/styles/screens/assets/JetBrainsMono-SemiBold.ttf`
- License: SIL Open Font License 1.1 (`presets/illustration/styles/screens/assets/OFL-JetBrainsMono.txt`), Copyright
  2020 The JetBrains Mono Project Authors

## Fluent Emoji — Microsoft

- Source: https://github.com/microsoft/fluentui-emoji (3D set)
- Version: fetched 2026-11-30 from `main` @ `1ffb34c752ecf5d402f04cfb4b392c77f57c54bc` (the committed PNGs are
  byte-identical to that commit's files)
- License: MIT, Copyright (c) Microsoft Corporation
- Committed in `presets/illustration/styles/cards/assets/` (`man_office_worker_3d_default.png`,
  `face_with_symbols_on_mouth_3d.png`, `anger_symbol_3d.png`) so the `cards` example works offline. Illustrations
  also download more of them per video into `videos/<name>/illustration/assets/` (not committed).

## Lucide — Lucide Icons and Contributors

- Source: https://lucide.dev, npm package `lucide-static` version 1.73.0 (`npm pack`, only `icons/*.svg`,
  `tags.json` and `LICENSE` kept)
- License: ISC; the icons derived from Feather (listed in the notice below) are also MIT, Copyright (c) 2013-present
  Cole Bemis
- Not in git: `src/vtk/lucide.py` downloads it on first use into `.cache/lucide-static-1.73.0/` (gitignored). The
  `flat-icons` example's four icons are inlined in its `example.html`. Illustrations copy the
  icons they use into `videos/<name>/illustration/assets/` (not committed). The package's `LICENSE`, verbatim:

```
ISC License

Copyright (c) 2026 Lucide Icons and Contributors

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

---

The following Lucide icons are derived from the Feather project:

airplay, alert-circle, alert-octagon, alert-triangle, aperture, arrow-down-circle, arrow-down-left, arrow-down-right, arrow-down, arrow-left-circle, arrow-left, arrow-right-circle, arrow-right, arrow-up-circle, arrow-up-left, arrow-up-right, arrow-up, at-sign, calendar, cast, check, chevron-down, chevron-left, chevron-right, chevron-up, chevrons-down, chevrons-left, chevrons-right, chevrons-up, circle, clipboard, clock, code, columns, command, compass, corner-down-left, corner-down-right, corner-left-down, corner-left-up, corner-right-down, corner-right-up, corner-up-left, corner-up-right, crosshair, database, divide-circle, divide-square, dollar-sign, download, external-link, feather, frown, hash, headphones, help-circle, info, italic, key, layout, life-buoy, link-2, link, loader, lock, log-in, log-out, maximize, meh, minimize, minimize-2, minus-circle, minus-square, minus, monitor, moon, more-horizontal, more-vertical, move, music, navigation-2, navigation, octagon, pause-circle, percent, plus-circle, plus-square, plus, power, radio, rss, search, server, share, shopping-bag, sidebar, smartphone, smile, square, table-2, tablet, target, terminal, trash-2, trash, triangle, tv, type, upload, x-circle, x-octagon, x-square, x, zoom-in, zoom-out

The MIT License (MIT) (for the icons listed above)

Copyright (c) 2013-present Cole Bemis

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

## cinetic — Leonxlnx

- Source: https://github.com/Leonxlnx/cinetic at commit `3f7836b6b7b49f09c4b9768d8930b1ca8004164b`
- Copied and changed, only what the `screens` illustration style draws with:
  `presets/illustration/styles/screens/src/cinetic/` (each file names its source path and what changed). Not copied:
  Remotion, which cinetic runs on and whose licence is not open source; `src/frame.ts` beside them, our own code,
  does the few things they need from it.
- License: MIT

```
MIT License

Copyright (c) 2026 Leonxlnx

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

## React — Meta

- npm packages `react` and `react-dom` 19.3.1 and their dependency `scheduler` 0.28.0, pinned in
  `src/vtk/js/package-lock.json`
- Not in git: `src/vtk/jsbundle.py` installs them on first use into `.cache/` (gitignored). They end up inside the
  script bundled into a `screens` illustration (`videos/<name>/illustration/assets/page.js`, not committed), which
  keeps their licence comments. esbuild 0.28.1 (MIT, Copyright (c) 2020 Evan Wallace), installed with them, only
  does the bundling.
- License: MIT

```
MIT License

Copyright (c) Meta Platforms, Inc. and affiliates.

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
