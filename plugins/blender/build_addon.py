"""Build the installable Blender add-on zip.

Usage: python plugins/blender/build_addon.py [output_dir]
"""
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "farmhouse_plan_to_blender"
VERSION = "1.0.0"


def build(output_dir=None):
    output_dir = Path(output_dir) if output_dir else HERE / "dist"
    output_dir.mkdir(parents=True, exist_ok=True)
    archive = output_dir / f"farmhouse-plan-to-blender-{VERSION}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(SOURCE.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                zf.write(path, path.relative_to(SOURCE.parent))
    return archive


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else None))
