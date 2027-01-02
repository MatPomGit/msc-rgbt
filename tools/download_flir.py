"""Download manufacturer-distributed FLIR ADAS v2 parts for local research."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import time
from collections.abc import Callable
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

PORTAL = "https://adas-dataset-v2.flirconservator.com/"
HOST = urlsplit(PORTAL).hostname
# Manufacturer's published md5sums_parts.txt, reviewed 2027-01-02.
PART_MD5 = dict(zip(
    (f"FLIR_ADAS_v2.zip.{i:02d}" for i in range(12)),
    (
        "2ee37de01cf52eb740de873a827364d3",
        "383e28ab06549c5d69655e272aa6bf86",
        "2ef77ce91c17becfda4d4db44df8e53f",
        "29eaeb3659314db689dc9da482a107db",
        "3c6e7ad5d0518d5f56a612ba1d708548",
        "7bd73c96ef61fa71a0ed7d0818c67cb4",
        "b9dd3f1b4923be068fb785f857eb2eba",
        "ce152d7920c748353fa9a0a1b176d091",
        "fffb236d0847ef6d45ee5399cf809503",
        "d90ff93a418728a886ff9f8d66513766",
        "9ccf7ac93557ae96b4ced6d8f20567b3",
        "8d115d64f4291ff8045d599bb098ca7c",
    ),
    strict=True,
))
META = ("md5sums_parts.txt", "README.txt", "rgb_to_thermal_vid_map.json")
REPO = Path(__file__).resolve().parents[1]
CHUNK = 1024 * 1024


def official_url(url: str) -> str:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https" or parsed.hostname != HOST
        or parsed.username or parsed.password or parsed.port not in (None, 443)
    ):
        raise ValueError("Unexpected FLIR download host or scheme")
    return url


class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, official_url(newurl))


OPENER = build_opener(OfficialRedirect())


class PortalLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href")
        if href:
            url = urljoin(PORTAL, href)
            name = urlsplit(url).path.rsplit("/", 1)[-1]
            if name in PART_MD5 or name in META:
                self.links[name] = official_url(url)


def discover_links() -> dict[str, str]:
    with OPENER.open(PORTAL, timeout=30) as response:
        parser = PortalLinks()
        parser.feed(response.read(2 * CHUNK).decode("utf-8"))
    missing = (set(PART_MD5) | set(META)) - parser.links.keys()
    if missing:
        raise ValueError("Official portal missing links: " + ", ".join(sorted(missing)))
    return parser.links


def digests(path: Path) -> tuple[str, str]:
    md5 = hashlib.md5(usedforsecurity=False)
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            md5.update(chunk)
            sha.update(chunk)
    return md5.hexdigest(), sha.hexdigest()


def read_checksum_list(path: Path) -> dict[str, str]:
    records = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{32})\s+\*?(FLIR_ADAS_v2\.zip\.\d{2})", line.strip())
        if not match or match[2] in records:
            raise ValueError("Unexpected manufacturer checksum format")
        records[match[2]] = match[1]
    if records != PART_MD5:
        raise ValueError("Manufacturer's checksum list changed; review release before downloading")
    return records


def transfer(url: str, partial: Path) -> None:
    offset = partial.stat().st_size if partial.exists() else 0
    headers = {"Accept-Encoding": "identity"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    with OPENER.open(Request(official_url(url), headers=headers), timeout=60) as response:
        status = response.status
        if status == 206:
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get(
                "Content-Range", ""
            ))
            if not match or int(match[1]) != offset or int(match[2]) + 1 != int(match[3]):
                raise ValueError("Unexpected Content-Range; refusing to append")
        elif status == 200:
            # Server ignored Range: restart the temporary file, not the verified final file.
            offset = 0
        else:
            raise ValueError(f"Unexpected HTTP status: {status}")
        length = response.headers.get("Content-Length")
        expected = offset + int(length) if length is not None else None
        if status == 206:
            expected = int(match[3])
        written = offset
        next_report = written + 64 * CHUNK
        with partial.open("ab" if offset else "wb") as stream:
            for chunk in iter(lambda: response.read(CHUNK), b""):
                stream.write(chunk)
                written += len(chunk)
                if written >= next_report:
                    progress = f" ({100 * written / expected:.1f}%)" if expected else ""
                    print(f"  {written / 1e6:.0f} MB{progress}", flush=True)
                    next_report = written + 64 * CHUNK
        if expected is not None and partial.stat().st_size != expected:
            raise OSError("Incomplete response")


def download(
    url: str, target: Path, expected_md5: str | None = None,
    validator: Callable[[Path], object] | None = None,
) -> str:
    if target.is_symlink() or target.with_name(target.name + ".partial").is_symlink():
        raise ValueError(f"Refusing symbolic link: {target.name}")
    if target.exists():
        md5, sha = digests(target)
        if expected_md5 is not None and md5 != expected_md5:
            raise ValueError(f"Existing file checksum mismatch: {target.name}; move it aside")
        if validator:
            try:
                validator(target)
            except ValueError as exc:
                raise ValueError(
                    f"Existing metadata invalid: {target.name}; move it aside"
                ) from exc
        print(f"OK (existing): {target.name}", flush=True)
        return sha

    partial = target.with_name(target.name + ".partial")
    for attempt in range(3):
        try:
            if not (expected_md5 and partial.exists() and digests(partial)[0] == expected_md5):
                transfer(url, partial)
            md5, sha = digests(partial)
            if expected_md5 is not None and md5 != expected_md5:
                # A verified final file is never overwritten; only our temporary file is reset.
                partial.unlink()
                raise OSError(f"Checksum mismatch: {target.name}")
            if validator:
                try:
                    validator(partial)
                except ValueError as exc:
                    partial.unlink()
                    raise OSError(f"Invalid source metadata: {target.name}") from exc
            partial.replace(target)
            print(f"OK: {target.name}", flush=True)
            return sha
        except (OSError, HTTPException) as exc:
            if isinstance(exc, HTTPError) and exc.code == 416 and partial.exists():
                partial.unlink()
            if attempt == 2:
                raise
            print(f"Retry {attempt + 2}/3: {target.name}", flush=True)
            time.sleep(2 ** attempt)
    raise RuntimeError("Unreachable retry state")


def validate_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_readme(path: Path) -> None:
    readme = path.read_text(encoding="utf-8").lstrip()
    if not readme or readme.lower().startswith(("<!doctype html", "<html")):
        raise ValueError("FLIR README is not a text document")


def write_manifest(path: Path, manifest: dict) -> None:
    # Exclusive random temporary file in the same directory; close before Windows replace.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=".flir-", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(manifest, indent=2) + "\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def default_root() -> Path:
    drive = Path("D:/")
    if sys.platform == "win32" and drive.is_dir():
        return drive / "data" / "FLIR"
    return Path.home() / "data" / "FLIR"


def run(data_root: Path) -> None:
    release = (data_root / "FLIR_ADAS_v2").expanduser().resolve()
    if release.is_relative_to(REPO):
        raise ValueError("Dataset must be stored outside the Git checkout")
    metadata = (release / "metadata").resolve()
    if not metadata.is_relative_to(release):
        raise ValueError("Metadata directory must be inside dataset directory")
    metadata.mkdir(parents=True, exist_ok=True)
    links = discover_links()
    print(f"Dataset: {release}", flush=True)
    checksum_file = metadata / META[0]
    download(links[META[0]], checksum_file, validator=read_checksum_list)
    download(links[META[1]], metadata / META[1], validator=validate_readme)
    download(links[META[2]], metadata / META[2], validator=validate_json)
    missing = [name for name in PART_MD5 if not (release / name).exists()]
    if missing:
        print(f"Missing parts: {len(missing)}/12; free space: "
              f"{shutil.disk_usage(release).free / 1e9:.1f} GB", flush=True)
    manifest = {}
    for name, md5 in PART_MD5.items():
        print(f"Checking/downloading {name}", flush=True)
        sha = download(links[name], release / name, md5)
        manifest[name] = {"url": links[name], "sha256": sha}
    # This local manifest works with the existing validation-only launcher.
    manifest_path = metadata / "download_manifest.json"
    write_manifest(manifest_path, manifest)
    print(f"12/12 parts verified. Manifest: {manifest_path}", flush=True)
    print("Source files remain original ZIP parts; no holdout extraction or analysis.", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=default_root())
    parser.add_argument("--rights-acknowledged", action="store_true")
    args = parser.parse_args(argv)
    if not args.rights_acknowledged:
        print(f"Official portal: {PORTAL}")
        print("Review and accept the applicable FLIR dataset terms before downloading.")
        if not sys.stdin.isatty() or input("Type YES to confirm lawful access: ") != "YES":
            print("No files downloaded.")
            return 2
    try:
        run(args.data_root)
    except (OSError, ValueError, HTTPException) as exc:
        print(f"FLIR download incomplete: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
