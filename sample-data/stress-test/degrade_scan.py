"""Turns _scan-source.png into a tilted, blurred, faded, noisy JPEG. Needs Pillow."""

import random
from pathlib import Path

from PIL import Image, ImageFilter

OUT = Path(__file__).resolve().parent
random.seed(4)
source = OUT / "_scan-source.png"
image = Image.open(source).convert("L")
image = image.rotate(1.2, resample=Image.BICUBIC, expand=True, fillcolor=255)
image = image.filter(ImageFilter.GaussianBlur(0.9)).point(lambda v: 60 + v * 0.7)
image.putdata([max(0, min(255, int(v + random.gauss(0, 9)))) for v in image.getdata()])
image.save(OUT / "stress-4-blurry-scan.jpg", quality=35, dpi=(120, 120))
source.unlink()
