"""Import the 16 preview sprites from the user's own Steam installation."""
import argparse
from pathlib import Path
import tempfile

import UnityPy

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path, help="Steam game folder containing the game's _Data directory")
    args = parser.parse_args()
    source = args.game / "Theta and Paralldox on Worldlines_Data" / "resources.assets"
    if not source.is_file():
        parser.error(f"Cannot find {source}")
    folder = ROOT / "local" / "assets" / "map"
    folder.mkdir(parents=True, exist_ok=True)
    expected = {f"preview_atlas_{i}" for i in range(16)}
    found = set()
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        for obj in UnityPy.load(str(source)).objects:
            if obj.type.name == "Sprite" and obj.peek_name() in expected:
                sprite = obj.read()
                sprite.image.save(Path(temp) / (sprite.m_Name + ".png"))
                found.add(sprite.m_Name)
        if found != expected:
            raise SystemExit("The installed asset format differs; original files were preserved.")
        for path in Path(temp).glob("*.png"):
            path.replace(folder / path.name)
    print(f"Imported {len(found)} preview tiles into {folder}. Restart the HUD to apply.")


if __name__ == "__main__":
    main()
