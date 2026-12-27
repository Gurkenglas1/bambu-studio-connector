"""Packt den Konnektor als bambu-studio.mcpb."""
import zipfile
from pathlib import Path

root = Path(__file__).parent
with zipfile.ZipFile(root / "bambu-studio.mcpb", "w", zipfile.ZIP_DEFLATED) as z:
    for name in ("manifest.json", "pyproject.toml", "uv.lock", "README.md", "README.de.md", "LICENSE", "src/server.py", "src/meshes.py",
                 "src/step_convert.py", "src/camera.py", "src/printing.py", "src/report.py", "src/extra_defaults.json"):
        z.write(root / name, name)
