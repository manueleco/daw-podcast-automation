"""Generate all macOS icon sizes from the same vector used inside the app."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from AppKit import NSBitmapImageRep, NSBitmapImageFileTypePNG, NSImage

root = Path(__file__).resolve().parents[1]
svg = root / "src/daw_podcast_automation/gui_assets/brand-mark.svg"

with TemporaryDirectory() as temp:
    icons = Path(temp) / "LPA.iconset"
    icons.mkdir()
    image = NSImage.alloc().initWithContentsOfFile_(str(svg))
    bitmap = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
    png = bitmap.representationUsingType_properties_(NSBitmapImageFileTypePNG, {})
    original = Path(temp) / "master.png"
    png.writeToFile_atomically_(str(original), True)
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            suffix = "@2x" if scale == 2 else ""
            filename = icons / f"icon_{size}x{size}{suffix}.png"
            subprocess.run(["sips", "-Z", str(size * scale), original, "--out", filename],
                           check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["iconutil", "-c", "icns", icons, "-o", root / "macos/assets/LPA.icns"], check=True)
