"""Compress the raster assets that are actually loaded by a page.

The sign-in screen carries a full-bleed photograph of the canteen. It was
2720x1536 and 755 KB, which made it by far the heaviest thing on the first
screen anybody sees. The same picture at the size a browser actually paints
it, in a modern format, is a fraction of that.

Run:  python .hallmark/optimise_images.py
"""

import os
from PIL import Image

ROOT = r"D:\Projects\MessForecast\static\img"

#: (source, output webp, max width, quality)
JOBS = [
    ("kitchen-hero.jpg", "kitchen-hero.webp", 2000, 72),
    ("landing/dough.jpg", "landing/dough.webp", 1200, 74),
]


def human(size):
    return f"{size / 1024:.0f} KB"


def main() -> None:
    for source_name, webp_name, max_width, quality in JOBS:
        source = os.path.join(ROOT, source_name)
        if not os.path.exists(source):
            print(f"skip {source_name}: not found")
            continue

        before = os.path.getsize(source)

        with Image.open(source) as image:
            image = image.convert("RGB")
            if image.width > max_width:
                height = round(image.height * max_width / image.width)
                image = image.resize((max_width, height), Image.LANCZOS)

            webp_path = os.path.join(ROOT, webp_name)
            image.save(webp_path, "WEBP", quality=quality, method=6)

            # The JPEG stays as the fallback for a browser without WebP, but
            # it is re-encoded at the same smaller size.
            jpeg_path = os.path.join(ROOT, source_name)
            image.save(jpeg_path, "JPEG", quality=quality, optimize=True, progressive=True)

        after_jpeg = os.path.getsize(os.path.join(ROOT, source_name))
        after_webp = os.path.getsize(os.path.join(ROOT, webp_name))

        print(
            f"{source_name:<24} {human(before):>9} -> jpeg {human(after_jpeg):>9}"
            f"   webp {human(after_webp):>9}   ({image.width}x{image.height})"
        )


if __name__ == "__main__":
    main()
