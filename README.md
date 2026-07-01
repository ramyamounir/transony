# transony — bake a Sony → Canon look into single DNGs

Turns each Sony `.ARW` into one self-contained **linear DNG** that opens in
Lightroom already Canon-styled — **no preset to apply** — and stays editable as
a raw file.

## Quick start (folder picker + progress bar)

```bash
cd transony
./bake_folder.zsh
```

This activates the environment, opens a **folder picker**, bakes every `.ARW`
in the folder you choose (in parallel, with a progress bar), writes the DNGs to
a folder named **`<input>_baked` next to that input folder** (e.g. choosing
`shoot1/` writes to `shoot1_baked/`), then deactivates and exits. You can also
skip the picker: `./bake_folder.zsh /path/to/shoot`.

Parallelism auto-scales to your cores/RAM. Override it with `JOBS`:

```bash
JOBS=4 ./bake_folder.zsh          # process 4 files at once
```

Works on **macOS and Linux** (zsh). The picker is native `osascript` on macOS;
on Linux it uses `zenity`/`kdialog`/`yad` if installed, otherwise a built-in
Python (tkinter) dialog. Requires [uv](https://docs.astral.sh/uv/) installed.
The environment is created automatically on first run — and rebuilt
automatically if you copy the folder between a Mac and a Linux box.

## Direct usage (no picker)

```bash
uv run main.py bake input/ baked/           # a folder of .ARW files, or one file
uv run main.py bake input/ baked/ --jobs 4  # process 4 at once (default: auto)
```

Every `input/DSC0xxxx.ARW` becomes `baked/DSC0xxxx.dng`. Import the DNGs into
Lightroom and edit from there; your originals are untouched.

**Speed:** these are large files — roughly 25–30 s per 61 MP raw on one core
(most of it the color math; the rest is demosaicing + writing a ~366 MB DNG).
Baking runs files in parallel by default, so wall-clock scales with your cores.

## How it works

- The raw is developed and the Canon look applied in 16-bit, then written as a
  **linear DNG** (a raw container) with the look baked into the pixels.
- The DNG embeds a **"transony Linear"** profile (identity tone curve) under an
  unknown camera identity, so Lightroom renders it pass-through instead of
  stacking its own default tone curve on top. That's what makes it open looking
  exactly as baked. (Verified against a straight render of the baked pixels.)
- A single *ARW* with the look baked in is impossible — proprietary raws can't
  store edits internally. DNG is the only raw container that can.

## Tuning the look

Edit **`look.toml`** — no Python needed. It holds the tone, per-band HSL, and
highlight-tint values, each commented. Change a value, save, re-run the bake,
compare in Lightroom, repeat. Any key you omit falls back to a built-in default,
and deleting `look.toml` entirely restores the shipped look.

```toml
[tone]
highlights = -18    # raise toward 0 if the look is too dark
[hsl.hue]
orange = -4         # more negative = warmer skin
```

## The accuracy caveat

This is **chart-free** — a tasteful approximation of Canon's colour tendencies,
not a measured match. For an accurate match, shoot an X-Rite/Calibrite
ColorChecker on both bodies and build a DCP with
[DCamProf](https://torger.se/anders/dcamprof.html), then bake against that.

## Files

| File               | Purpose                                              |
|--------------------|------------------------------------------------------|
| `bake_folder.zsh`  | Folder-picker launcher with progress bar (Mac/Linux) |
| `main.py`          | CLI (`bake`)                                          |
| `look.toml`        | **Tunable look values** (edit this to adjust the look) |
| `look.py`          | Loads `look.toml`, defines & applies the look        |
| `bake.py`          | Develop the raw + write the linear DNG               |
| `input/`           | Sample Sony `.ARW` files                             |
| `baked/`           | Output `.dng` files                                 |

Dependencies: `numpy`, `rawpy`, `pidng`.

## Moving between Mac and Linux

Copy the whole `transony/` folder **except `.venv/`** (a venv is
platform-specific). If you do copy `.venv`, no harm — `bake_folder.zsh` detects
a foreign venv and rebuilds it. On Apple Silicon Macs all dependencies install
as prebuilt wheels (no compiler). On Intel Macs, `rawpy` compiles from source
(needs Xcode Command Line Tools: `xcode-select --install`).
