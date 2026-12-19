"""Restore missing map and validation assets from the checked-in V4.2 archive.

Run with Python 3 from any directory. No downloads or third-party packages needed.
Existing local files are kept, including files from a newer local build.
"""

from pathlib import Path
from shutil import copyfileobj


ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT.parent / "RoundMind_V4.2_整理"
DATA = ROOT / "data"
RELEASE = "2000939"


def asset_files(archive):
    """Restrict imports to the same release and data families as RoundMind.spec."""
    groups = (
        ("P07", f"map-assets/{RELEASE}", ("manifest.json", "map_data.json", "radars/*.png")),
        ("P07", f"geometry-assets/{RELEASE}", ("manifest.json", "geometry/*.mesh")),
        ("P02", "validation", ("demo-validation.json",)),
    )
    for family, folder, patterns in groups:
        roots = list(archive.glob(f"{family} */{folder}"))
        if len(roots) != 1:
            raise ValueError(f"Expected one {family} archive for {folder}, found {len(roots)}")
        root = roots[0]
        for pattern in patterns:
            files = sorted(path for path in root.glob(pattern) if path.is_file())
            if not files:
                raise FileNotFoundError(f"Missing archive assets: {root / pattern}")
            for source in files:
                yield source, Path(folder) / source.relative_to(root)


def copy_missing(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        output = target.open("xb")
    except FileExistsError:
        if not target.is_file():
            raise
        return False
    try:
        with output, source.open("rb") as stream:
            copyfileobj(stream, output, length=1024 * 1024)
    except BaseException:
        # Leave interrupted copies retryable. Exclusive creation protects old files.
        target.unlink(missing_ok=True)
        raise
    return True


def main():
    # Check all source groups before creating any local files.
    files = list(asset_files(ARCHIVE))
    copied = sum(copy_missing(source, DATA / relative) for source, relative in files)
    print(f"RoundMind assets {RELEASE}: copied {copied}, kept {len(files) - copied} existing.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(f"Cannot prepare RoundMind assets: {error}") from error
