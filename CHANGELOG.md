# Changelog

## 1.7.0-beta.4 (2026-12-27)

- New, experimental: macOS. Slicing passes the automatic tests with Bambu Studio 2.9.2, but nobody has tried it on their
  own Mac yet. Older versions of Bambu Studio for Mac crash when slicing from the command line

## 1.7.0-beta.3 (2026-12-27)

- New: ask Claude for a problem report. It holds versions, printer model and the last errors, but no access code, serial
  number, address, path, file name or own preset name. Nothing is sent; you check it and post it yourself
- Installing the extension no longer asks for `uv`: current versions of Claude Desktop bring it along
- Slicing is now tested with every Bambu printer and nozzle size in Bambu Studio 2.9.2, and with a filament change

## 1.7.0-beta.2 (2026-12-25)

- Tools, settings and messages are now in English
- Confirmation windows and printer messages follow the language of Windows (German or English)
- Spools are now called "AMS 0 slot 1" and "external spool" instead of "AMS 0 Fach 1" and "externe Spule"

## 1.7.0-beta.1 (2026-12-25)

First public version.

- Slice STL, OBJ, STEP and 3MF with the installed Bambu Studio and your own profiles
- Several plates, settings per object or height, modifiers, pauses and filament changes
- Check models, find an orientation, compare variants, save new profiles
- Printer status, spools, error messages in plain text, camera image, connection test, pre-print check
- Optional and off by default: start, pause, resume, stop, speed, skip parts

Starting, controlling and the camera image have only been tested with a simulated printer.
