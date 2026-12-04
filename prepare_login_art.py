"""Prepare the local, high-resolution login photograph at build time.

Source: David Kosling / USDA, 2024-08-09, public domain.
https://commons.wikimedia.org/wiki/File:Photovoltaic_Panels_Reap_Solar_Energy_on_Farms_(20240809-USDA-RD-DCK-0327).jpg
The original is 4000 x 3000. No third-party requests are made from the login page.
"""
from argparse import ArgumentParser
from hashlib import sha1
from io import BytesIO
from pathlib import Path
from urllib.request import Request, urlopen
from PIL import Image, ImageEnhance, ImageOps

SOURCES = (
    "https://upload.wikimedia.org/wikipedia/commons/0/01/Photovoltaic_Panels_Reap_Solar_Energy_on_Farms_%2820240809-USDA-RD-DCK-0327%29.jpg",
    "https://live.staticflickr.com/65535/54084873719_1b70a65e7f_o.jpg",
)
ORIGINAL_SHA1 = "11e22adf4bb83cfc2ba3a70748cb2ce5e8384f45"
MAX_BYTES = 15 * 1024 * 1024

def download_original():
    errors = []
    for url in SOURCES:
        try:
            request = Request(url, headers={"User-Agent": "SolarViewerCRM/1.0 (build-time public-domain image; https://solarviewer.com.br)"})
            with urlopen(request, timeout=30) as response:
                raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES or sha1(raw).hexdigest() != ORIGINAL_SHA1:
                raise ValueError("Unexpected photo checksum or size")
            return raw
        except Exception as exc:
            errors.append(str(exc))
    raise RuntimeError("Could not retrieve the verified login photograph: " + "; ".join(errors))

def prepare(raw, output):
    with Image.open(BytesIO(raw)) as source:
        photo = ImageOps.exif_transpose(source).convert("RGB")
        if photo.width < 3840 or photo.height < 1800:
            raise ValueError("The original photograph is not high-resolution")
        # Wide panoramic crop across the solar modules; no enlargement.
        crop_height = round(photo.width * 850 / 3840)
        top = min(max(0, round(photo.height * .49 - crop_height / 2)), photo.height - crop_height)
        photo = photo.crop((0, top, photo.width, top + crop_height))
        photo = photo.resize((3840, 850), Image.Resampling.LANCZOS)
        photo = ImageEnhance.Color(photo).enhance(.82)
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(".tmp")
        photo.save(temporary, format="WEBP", quality=92, method=6)
        temporary.replace(output)
        with Image.open(output) as check:
            if check.size != (3840, 850):
                raise ValueError("Unexpected output dimensions")
    print(f"Login photograph: {output} ({output.stat().st_size:,} bytes; 3840 x 850)")

if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--output", default="static/auth-landscape-v373.webp")
    args = parser.parse_args()
    prepare(download_original(), args.output)
