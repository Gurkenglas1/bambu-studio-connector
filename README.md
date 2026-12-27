# Bambu Studio connector for Claude (unofficial, beta)

[Deutsch](README.de.md) · **[Download](https://github.com/Gurkenglas1/bambu-studio-connector/releases)** · [Install](#install) · [Report a problem](https://github.com/Gurkenglas1/bambu-studio-connector/issues/new/choose)

[![Check](https://github.com/Gurkenglas1/bambu-studio-connector/actions/workflows/check.yml/badge.svg)](https://github.com/Gurkenglas1/bambu-studio-connector/actions/workflows/check.yml)
[![Release](https://img.shields.io/github/v/release/Gurkenglas1/bambu-studio-connector?include_prereleases)](https://github.com/Gurkenglas1/bambu-studio-connector/releases)
[![MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)
![Windows, macOS experimental](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20(experimental)-lightgrey)

A local MCP server that lets Claude slice models with **your installed Bambu Studio** and your own profiles, check
your printer over the local network and, only if you allow it, start and control prints.

> **Not affiliated with, endorsed by or supported by Bambu Lab.** "Bambu Studio" and "Bambu Lab" are names of their
> respective owner and are used here only to say what this works with.

> **Beta. Use at your own risk and stay near the printer.** See [what has been tested](#what-has-been-tested).

Tools, settings and messages are in English. Claude still answers in your language. The confirmation windows on the
computer are in German on a German system and in English everywhere else.

## Example

<img src="docs/example.png" alt="Shelf bracket in the preview made by Bambu Studio" width="230" align="right">

> **You:** Compare 15 % and 30 % infill for bracket.stl, and 30 % with 4 walls.

| Variant | Time | Filament |
|---|---|---|
| 15 % infill | 34 min | 15.1 g |
| 30 % infill | 35 min | 17.6 g |
| 30 % infill, 4 walls | 37 min | 21.7 g |

Estimates by Bambu Studio, read by the connector: X2D, 0.4 mm nozzle, Bambu PLA Basic, 0.20 mm Standard. More things to ask:

- "Slice C:\models\holder.stl with my PETG profile and 30 % infill."
- "Put 4 holders and 2 lids on one plate, the holders with 5 walls."
- "Pause at 12 mm so I can insert magnets."
- "Save my print profile with 4 walls as a new profile called Strong."
- "Does this file match what is loaded in the printer?"

## What it does

- Slice STL, OBJ, STEP and 3MF; change almost any print or filament setting for one slice
- Several models, copies and plates; settings per object or height range; modifiers, cut-outs, support blockers
- Pauses and filament changes at a given height
- Check models (size, holes, overhangs), find a good orientation, compare variants by time, weight and cost
- Save new profiles. Existing ones are never overwritten
- Printer status, loaded spools, plain-text error messages, camera image, "does this file match what is loaded?"
- Optional: start prints, pause, resume, stop, change speed, skip single parts

Bambu Studio's command line silently ignores inherited profile values. This connector resolves the profiles itself, so
the result matches what you selected.

## Requirements

- Windows, or macOS (experimental, see [Mac](#mac))
- [Bambu Studio](https://bambulab.com/en/download/studio), started at least once. Developed with 2.9.2
- Claude Desktop, up to date

## Install

**As an extension.** Download `bambu-studio.mcpb` from the [releases](https://github.com/Gurkenglas1/bambu-studio-connector/releases)
(or build it with `uv run --no-project build.py`). In Claude Desktop open Settings → Extensions → Advanced settings → Install extension and choose the file. Double-clicking only
works if Windows has linked `.mcpb` files to Claude. Claude downloads Python and the required packages itself, so the first
start can take a minute and needs internet. If an older version of Claude says that `uv` is missing, update Claude or
install it with `winget install astral-sh.uv`.

**Or by configuration file.** This way needs [uv](https://docs.astral.sh/uv/): `winget install astral-sh.uv`. Put this folder in a permanent place and add this to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "bambu-studio": {
      "command": "uv",
      "args": ["run", "--directory", "C:\\path\\to\\bambu-studio-connector", "src/server.py"]
    }
  }
}
```

If `uv` is not found, use its full path. Quit Claude completely and start it again. The first start downloads the
required Python packages. Use only one of the two ways.

If Bambu Studio is not in the usual program folder, set its path in the extension settings or as `BAMBU_STUDIO_EXE`.

Then ask Claude: *"Show my Bambu profiles."*

### Mac

**Experimental: not yet tried on a user's Mac.** Installing works as above; for the configuration file install `uv` with
`brew install uv` and use a path such as `/Users/you/bambu-studio-connector`. Bambu Studio is expected in the
Applications folder.

Slicing passes the automatic tests on Apple and Intel Macs with Bambu Studio 2.9.2, for all Bambu models. Older versions
[crash when slicing from the command line](https://github.com/bambulab/BambuStudio/issues/9968), so please update Bambu Studio.
Confirmation windows and opening files in Bambu Studio still need a try on a real Mac.

## Printer access (optional)

Slicing needs none of this. For status and camera enter IP address, serial number and LAN access code in the extension
settings, or as `BAMBU_HOST`, `BAMBU_SERIAL` and `BAMBU_ACCESS_CODE` in the `env` section of the configuration file.
Separate several printers with commas, always in the same order. The camera also needs the LAN live view switched on at
the printer. Never post your access code in a chat or an issue. In the configuration file it is stored as plain text.

### Starting and controlling prints

Everything is **off by default**, and Claude has no tool to switch it on:

| Extension setting | Variable | Effect when `true` |
|---|---|---|
| Allow starting prints | `BAMBU_ALLOW_PRINT` | A window on the PC asks before every start |
| Start prints without asking | `BAMBU_PRINT_WITHOUT_ASKING` | Only for files this session sliced itself |
| … after a finished print | `BAMBU_PRINT_AFTER_FINISH` | **Risky:** the old part may still be on the plate |
| … despite warnings | `BAMBU_PRINT_DESPITE_WARNINGS` | Otherwise it asks |
| Allow controlling the printer | `BAMBU_ALLOW_CONTROL` | Pause, resume, light, speed |
| Allow stopping prints or single parts | `BAMBU_ALLOW_STOP` | Separate switch |
| Resume, stop and skip without asking | `BAMBU_CONTROL_WITHOUT_ASKING` | Resume, stop and skip without the window |

`BAMBU_MAX_AUTO_HOURS` (such as `4`) and `BAMBU_QUIET_HOURS` (such as `22:00-07:00`) limit automatic starts further.

With the configuration file, a Claude that may edit your files could change these values. The extension settings are the
safer choice.

The printer must be in LAN-only mode with Developer Mode, which **turns off the Bambu cloud and the Handy app**, and
needs a USB stick or SD card. H2C, H3C and P3C change nozzles themselves; start those prints in Bambu Studio.

## What stays locked

- Moving, heating and free G-code on the printer
- G-code, machine limits, build volume, collision sizes, nozzle size and post-processing scripts in profiles
- Nozzle temperatures outside the filament's range, bed temperatures far from the profile, drying temperatures
- Overwriting or deleting profiles, and Bambu Studio's own settings

## What has been tested

| | Bambu Studio 2.9.2, Windows 11 | Simulated printer | Real printer |
|---|---|---|---|
| Slicing | yes, all 16 Bambu models with every nozzle size | – | one small single-colour print on an X2D |
| Status, spools, connection test, pre-print check | – | yes | X2D |
| Start, pause, stop, speed, skip parts | – | X2D, P1S | **no** |
| Camera image | – | both camera types | **no** |
| Cloud sync of saved profiles | **no** | – | – |

On a Mac only the automatic tests on GitHub have run so far, see [Mac](#mac).

## If something goes wrong

Ask Claude right after the error: *"Create a problem report for the Bambu connector."* It holds versions, printer model and
the last errors, without access code, serial number, addresses, paths, file names or names of your own presets. Nothing is sent
automatically. Check it, then paste it into a
[bug report](https://github.com/Gurkenglas1/bambu-studio-connector/issues/new?template=bug_report.yml).

Tested it on your printer? Please send a [printer report](https://github.com/Gurkenglas1/bambu-studio-connector/issues/new?template=printer_report.yml).

## Development

    uv run --group dev pytest  # needs Windows or macOS and Bambu Studio; no printer
    uv run --no-project build.py  # writes bambu-studio.mcpb

The tests use a temporary data folder and a simulated printer on 127.0.0.1 (ports 322, 990, 6000 and 8883). They do
not touch your profiles or your printer. On GitHub's Windows machine there is no Bambu Studio, so most of them are skipped there.

See also [Contributing](CONTRIBUTING.md), [Security](SECURITY.md) and [Changelog](CHANGELOG.md).

## Licence and credits

[MIT](LICENSE). The libraries used keep their own licences. Bambu Studio is a separate program (AGPL-3.0) and is not
included. `src/extra_defaults.json` lists setting names and default values taken from its output. Printer
communication builds on the public work of [OpenBambuAPI](https://github.com/Doridian/OpenBambuAPI),
[bambu-lan](https://github.com/canndurmaz/bambu-lan) and
[open-bamboo-networking](https://github.com/ClusterM/open-bamboo-networking).
