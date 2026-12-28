"""Compare a locally built release ZIP with the public WordPress.org ZIP.

The remote archive is read only and never extracted or executed. Both archives
must contain the same unique plugin paths and identical file bytes.
"""

import hashlib
import re
import sys
from io import BytesIO
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent.parent
SLUG = "nakaryu-shortcode-audit"
MAX_DOWNLOAD_BYTES = 5_000_000
MAX_UNPACKED_BYTES = 20_000_000


def file_hashes(archive):
    """Reject duplicate, foreign, or oversized entries before comparing data."""
    entries = [entry for entry in archive.infolist() if not entry.is_dir()]
    names = [entry.filename for entry in entries]
    if len(names) != len(set(names)) or not names:
        raise ValueError("ZIP has duplicate paths or no files")
    if any(not name.startswith(SLUG + "/") or ".." in name.split("/") for name in names):
        raise ValueError("ZIP contains a path outside the plugin directory")
    if sum(entry.file_size for entry in entries) > MAX_UNPACKED_BYTES:
        raise ValueError("ZIP exceeds the unpacked size limit")
    return {name: hashlib.sha256(archive.read(name)).hexdigest() for name in names}


def main(version):
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", version):
        raise ValueError("Unsafe plugin version")
    # These three declarations must agree before the public package is used
    # as a gate for the GitHub release.
    readme = (ROOT / "readme.txt").read_text()
    header = (ROOT / (SLUG + ".php")).read_text()
    if not re.search(r"^Stable tag: " + re.escape(version) + r"$", readme, re.M):
        raise ValueError("readme.txt Stable tag differs from the release version")
    if not re.search(r"^ \* Version: " + re.escape(version) + r"$", header, re.M):
        raise ValueError("Plugin header version differs from the release version")

    local = ROOT / "dist" / (SLUG + "-" + version + ".zip")
    url = "https://downloads.wordpress.org/plugin/%s.%s.zip" % (SLUG, version)
    request = Request(url, headers={"User-Agent": "Nakaryu release verifier/1.0"})
    with urlopen(request, timeout=20) as response:
        download = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(download) > MAX_DOWNLOAD_BYTES:
        raise ValueError("WordPress.org ZIP exceeds the download size limit")

    with ZipFile(local) as built, ZipFile(BytesIO(download)) as published:
        built_hashes = file_hashes(built)
        published_hashes = file_hashes(published)
    if built_hashes != published_hashes:
        missing = sorted(published_hashes.keys() - built_hashes.keys())
        extra = sorted(built_hashes.keys() - published_hashes.keys())
        changed = sorted(name for name in built_hashes.keys() & published_hashes.keys()
                         if built_hashes[name] != published_hashes[name])
        raise ValueError("WordPress.org package differs: missing %s, extra %s, changed %s"
                         % (missing, extra, changed))
    print("WordPress.org package matches all %d plugin files for %s." % (len(built_hashes), version))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 tools/verify_wordpress.py VERSION")
    main(sys.argv[1])
