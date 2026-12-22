<div align="center">

# $${\color{cyan}{\normalsize\textsf{🎬}}\ {\Huge\textsf{MINI-MPEG 2}}\ {\Huge\textsf{🎬}}}$$
![Platform](https://img.shields.io/badge/platform-ShaderToy-7e57c2?style=flat-square)
![GLSL](https://img.shields.io/badge/GLSL-ES%203.00-1ca7c0?style=flat-square)
![Python](https://img.shields.io/badge/python-3.9%2B-blue?style=flat-square&logo=python&logoColor=white)
![Blocks](https://img.shields.io/badge/blocks-16x16%20moving-ff69b4?style=flat-square)
![Tiles](https://img.shields.io/badge/tiles-8x8%20%2B%204x4%20DCT-e6a800?style=flat-square)
![Codes](https://img.shields.io/badge/codes-arithmetic-blueviolet?style=flat-square)
![Data](https://img.shields.io/badge/data-ivec4-orange?style=flat-square)

$${\Large\color[RGB]{184,170,156}\textsf{A real video clip inside a ShaderToy shader:}}$$
$${\Large\color{lightgray}\textsf{a Python script packs an mp4 into ivec4 tables,}}$$
$${\Large\color[RGB]{184,170,156}\textsf{a GLSL player builds picture after picture}}$$
$${\Large\color{dimgray}\textsf{© 2026 Orblivius — All rights reserved}}$$

<img src="images/side_by_side.jpg" alt="Two clips, each above its mini-MPEG 2" width="929">

$`{\color{orange}\pmb{\textsf{Upper rows: the clip. Lower rows: the shader. About 80 times smaller than the pixels}}}`$

</div>

## $${\color{gold}\textsf{🚀 Usage}}$$

### Look at one first

Import `example/stargate_shadertoy_import.json` or `example/melee_island_shadertoy_import.json` with the [ShaderToy plug-in](https://github.com/mewza/shadertoy_plugin). It plays in a loop.

### Pack your own

```bash
% pip install numpy
% brew install ffmpeg
% python3 mp4_to_minimpeg2.py clip.mp4 clip.json --start 12 --seconds 8
```

`clip.json` is a finished ShaderToy import file.

<div align="center">

| Option | Meaning | Without it |
|---|---|---|
| `--size N` | the longer side in pixels; both sides become multiples of 16 | 256 |
| `--fps N` | pictures per second | 15 |
| `--start S`, `--seconds S` | the part to use | 0, 8 |
| `--kb N` | how much data it may take: 57 KB a tab, three tabs at most | 171 |
| `--crop X0,Y0,X1,Y1` | the part of the picture, in shares of width and height, e.g. `.1,.1,.9,.9` | all of it |
| `--name TEXT` | the title | the file's name |

</div>

The script finds the best quality that fits by itself. If the picture is too rough: a smaller `--size`, fewer `--seconds`, a lower `--fps`, or `--crop` to what matters. Calm clips get much further than water, smoke or grain.

> [!NOTE]
> Pictures only, no sound. A clip fills up to three buffer tabs, the player takes the next one.

---

## $${\color{mediumseagreen}\textsf{⚙️ How it works}}$$

The first picture is stored whole. Then every fourth picture is made from the one four before it, and the three between are made from both sides. The script picks the cheapest way for every block of 16 x 16 pixels:

<div align="center">

| Block | What is stored | Stargate | Melee | Film |
|---|---|---|---|---|
| stays | one short answer | 52 % | 40 % | 46 % |
| goes along with the block before it | one or two short answers | 6 % | 11 % | 17 % |
| shifted by quarter pixels, whole or in quarters, then corrected | its ways + a few cosine waves | 38 % | 48 % | 35 % |
| drawn new | cosine waves, as in the mini-JPEG | 4 % | 0 % | 2 % |

</div>

### What is new since version 1

<div align="center">

| | Version 1 | Version 2 |
|---|---|---|
| A picture is made from | the one before it | the one four before it, or both sides |
| A shifted block | 16 x 16 | 16 x 16 or four of 8 x 8, from either side or both |
| Corrections | waves of 8 x 8 | waves of 8 x 8 or 4 x 4 |
| Codes | Huffman, 8 tables | arithmetic, 755 chances measured on the clip |
| Tile edges | as they are | smoothed where both sides are smooth |
| After a cut | drawn new, mostly | also blocks from the scenes before, if they fit |

</div>

- **The player** decodes ahead: it keeps a few finished pictures in its buffer (8 pixels per texel) and shows each when it is due. A picture takes two frames, so 30 a second is the most at 60 Hz. A slow computer plays slower; it skips nothing.
- **A few blocks share an address**, so a pixel rarely reads more than about 200 bytes.
- **It survives Import and Compile**, which do not begin at `iFrame == 0`: every clip has a number of its own, and the buffers know by it whether they hold this clip.
- **To use the picture elsewhere**, see `pixel()` and the end of the Image tab: brightness + two colours, mixed to red, green, blue.

## $${\color{tomato}\textsf{🔬 How good}}$$

Quality = [SSIMULACRA2](https://github.com/cloudinary/ssimulacra2), a meter fitted to what people see: 50 = medium, 70 = high.

<div align="center">

| At the same size | Stargate, 320 x 176, 5.4 s | Melee, 256 x 144, 8 s | Film, 320 x 176, 24 s |
|---|---|---|---|
| **Version 2** | **58.7**, 33.5 dB, 171 KB | **82.8**, 41.1 dB, 169 KB | **62.7**, 38.1 dB, 170 KB |
| Version 1 | 54.7, 33.0 dB, 170 KB | 78.1, 39.8 dB, 169 KB | 55.0, 37.0 dB, 169 KB |

| At the same dB | Stargate | Melee | Film |
|---|---|---|---|
| **Version 2** | **142 KB** (33.0 dB) | **121 KB** (40.0 dB) | **124 KB** (36.9 dB) |
| Version 1 | 170 KB (33.0 dB) | 169 KB (39.8 dB) | 169 KB (37.0 dB) |

</div>

So a clip takes about a quarter less space; moving water saves the least (16 %). The two examples now look better than through MPEG-1 and MPEG-4 (part 2) at that size. H.264 is still ahead: 70.5 for Stargate (167 KB), 83.8 for Melee (163 KB). It is still the *mini* version.

`checks/check_player.py` runs an import file in a silent, headless Chrome and compares every number of every picture with what the script expected. Both examples: at most 2 of 4096 off, which is half a step of the 255 on the screen.

---

## $${\color{salmon}\textsf{🚨 Troubleshooting}}$$

<div align="center">

| | What you see | What to do |
|---|---|---|
| 🟥 | `it does not fit` | a smaller `--size`, fewer `--seconds` or a lower `--fps` |
| 🟧 | The picture is cut off | the canvas is smaller than the script said at the end (`needs a canvas of ...`): use a smaller `--size` |
| 🟨 | `No such file or directory: 'ffprobe'` | install ffmpeg |

</div>
