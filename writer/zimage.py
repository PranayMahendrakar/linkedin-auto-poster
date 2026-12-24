"""
Makes post images with Z-Image on Pranay's own server (api.sonytech.si).

    python writer/zimage.py --round 1     # reads writer/out/image.json

Reads the prompt Claude wrote ({"prompt": "...", "text": "..."}) and saves
CANDIDATES versions as writer/out/candidates/r<round>_<n>.jpg for Claude to
look at. Sets the step output `made` to how many worked. If the server is busy
or off, it waits WAIT_MINUTES for it to be free and tries once more. It never
fails the job: with no images after that, the post goes out with its SVG
thumbnail, the way posts were made before Z-Image.

The key comes from the ZIMAGE_API_KEY environment variable (a GitHub secret).
Only the workflow step that runs this file has it, never the Claude steps.
Standard library only.
"""

import argparse
import base64
import json
import os
import random
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

OUT = Path(__file__).resolve().parent / "out"
API = "https://api.sonytech.si/v1/images/generations"
MODEL = "z-image-turbo"
SIZE = "1088x1360"       # 4:5 portrait, the tallest shape LinkedIn shows in full
CANDIDATES = 3
ATTEMPTS = 4             # per picture; the GPU is shared, so "busy" is normal
WAIT_MINUTES = 15        # how long to let a busy server get free before the second try
RETRY = {429, 500, 502, 503, 504, 520, 522, 523, 524}
USER_AGENT = "linkedin-auto-poster/1.0 (+https://github.com/PranayMahendrakar/linkedin-auto-poster)"


class Refused(Exception):
    """The server said no (wrong key, bad prompt), so waiting won't help."""


def generate(prompt, seed, key):
    """One picture as JPEG bytes, or None if the server is busy or off. One per request: Cloudflare cuts long ones."""
    body = json.dumps({"model": MODEL, "prompt": prompt, "n": 1, "size": SIZE,
                       "seed": seed, "output_format": "jpeg"}).encode()
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
               "User-Agent": USER_AGENT}
    for attempt in range(1, ATTEMPTS + 1):
        wait = 20 * attempt
        try:
            with urlopen(Request(API, data=body, headers=headers), timeout=120) as r:
                image = base64.b64decode(json.load(r)["data"][0]["b64_json"])
            if image[:3] == b"\xff\xd8\xff" and len(image) > 20_000:
                return image
            reason = f"not a usable JPEG ({len(image)} bytes)"
        except HTTPError as e:
            try:
                reason = f"HTTP {e.code} {json.load(e)['error']['code']}"
            except (ValueError, KeyError, TypeError):
                reason = f"HTTP {e.code}"
            if e.code not in RETRY:
                raise Refused(reason)
            after = e.headers.get("Retry-After", "")
            wait = min(int(after), 90) if after.isdigit() else wait
        except (URLError, OSError, ValueError, KeyError, IndexError) as e:
            reason = f"{type(e).__name__}: {e}"
        print(f"  attempt {attempt}/{ATTEMPTS} failed ({reason})")
        if attempt < ATTEMPTS:
            time.sleep(wait)
    return None


def paint(prompt, key, round_number):
    """Save up to CANDIDATES pictures. Returns how many worked."""
    folder = OUT / "candidates"
    folder.mkdir(exist_ok=True)
    first = random.randint(1, 2**30)
    for n in range(1, CANDIDATES + 1):
        image = generate(prompt, first + n, key)
        if image is None:
            return n - 1
        (folder / f"r{round_number}_{n}.jpg").write_bytes(image)
        print(f"r{round_number}_{n}.jpg ({len(image) // 1024} KB)")
    return CANDIDATES


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--round", type=int, default=1)
    args = parser.parse_args()

    made = 0
    key = os.environ.get("ZIMAGE_API_KEY", "").strip()
    try:
        prompt = str(json.loads((OUT / "image.json").read_text(encoding="utf-8"))["prompt"]).strip()
    except (OSError, ValueError, KeyError, TypeError) as e:
        prompt = ""
        print(f"::warning::no usable writer/out/image.json ({type(e).__name__})")
    if not key:
        print("::warning::ZIMAGE_API_KEY is not set, so this post keeps its SVG thumbnail")
    elif prompt:
        try:
            made = paint(prompt[:3900], key, args.round)
            if not made:
                print(f"Z-Image is busy or off. Waiting {WAIT_MINUTES} minutes, then trying once more.",
                      flush=True)
                time.sleep(WAIT_MINUTES * 60)
                made = paint(prompt[:3900], key, args.round)
            if not made:
                print("::warning::Z-Image did not answer twice, so this post keeps its SVG thumbnail. "
                      "Is the AMS PC on?")
        except Refused as e:
            print(f"::warning::Z-Image refused the request: {e}")

    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as f:
            f.write(f"made={made}\n")


if __name__ == "__main__":
    main()
