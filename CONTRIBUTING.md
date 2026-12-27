# Contributing

Issues and pull requests are welcome in English or German. / Gern auch auf Deutsch.

**The most useful help right now:** try the connector with your printer and send a
[printer report](https://github.com/Gurkenglas1/bambu-studio-connector/issues/new?template=printer_report.yml).
Starting and controlling prints and the camera have only been tested with a simulated printer.

## Set up

You need Windows or macOS, Bambu Studio (started once), Git and [uv](https://docs.astral.sh/uv/).

    git clone https://github.com/Gurkenglas1/bambu-studio-connector.git
    cd bambu-studio-connector
    uv run --group dev pytest
    uv run --no-project build.py

The tests need no printer and do not touch your profiles. Without Bambu Studio most of them are skipped. That is also
the case for the automatic check on GitHub's Windows machine, so please run them on your PC.

## Where things are

| File | Content |
|---|---|
| `src/server.py` | The tools, profiles, slicing, printer status |
| `src/printing.py` | Upload, start and control |
| `src/camera.py` | Camera image |
| `src/meshes.py`, `src/step_convert.py` | Models and STEP files |
| `tests/fake_printer.py` | The simulated printer |

## Rules

- Whatever can start, move or heat a printer stays off by default. Claude must not be able to switch it on.
- No free G-code, no raised machine limits, no overwriting of existing profiles.
- Add a test for each fix or feature. For new tools, update `manifest.json` and both readmes.
- Never include access codes, serial numbers, IP addresses or personal paths, also not in screenshots.

By contributing you agree that your work is published under the [MIT licence](LICENSE).
