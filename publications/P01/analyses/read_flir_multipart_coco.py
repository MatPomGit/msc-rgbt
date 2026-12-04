"""Read original FLIR v2 COCO labels from 12 ZIP chunks without images.

Treat .zip.00 through .zip.11 as consecutive byte ranges of one ZIP file.
Only train and validation COCO members are read; holdout remains untouched.
No downloads, image extraction, model inference or archive modifications.
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

MAX_JSON_BYTES = 256 * 1024 * 1024
MEMBERS = {
    "train": "images_thermal_train/coco.json",
    "validation": "images_thermal_val/coco.json",
}


class MultipartZip(io.RawIOBase):
    """Seekable read-only virtual concatenation of numbered ZIP parts."""

    def __init__(self, parts: list[Path]) -> None:
        super().__init__()
        self.files = [path.open("rb") for path in parts]
        self.offsets = [0]
        for path in parts:
            self.offsets.append(self.offsets[-1] + path.stat().st_size)
        self.position = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            target = offset
        elif whence == 1:
            target = self.position + offset
        elif whence == 2:
            target = self.offsets[-1] + offset
        else:
            raise ValueError("Unsupported seek origin")
        if target < 0:
            raise ValueError("Negative archive seek")
        self.position = target
        return target

    def read(self, size: int = -1) -> bytes:
        if self.position >= self.offsets[-1]:
            return b""
        if size < 0:
            raise ValueError("Unbounded archive reads are forbidden")
        remaining = min(size, self.offsets[-1] - self.position)
        chunks = []
        while remaining:
            index = bisect.bisect_right(self.offsets, self.position) - 1
            count = min(remaining, self.offsets[index + 1] - self.position)
            part = self.files[index]
            part.seek(self.position - self.offsets[index])
            chunk = part.read(count)
            if not chunk:
                raise OSError("Truncated multipart ZIP")
            chunks.append(chunk)
            remaining -= len(chunk)
            self.position += len(chunk)
        return b"".join(chunks)

    def close(self) -> None:
        if not self.closed:
            for part in self.files:
                part.close()
        super().close()


def source_parts(directory: Path) -> list[Path]:
    parts = [
        directory / f"FLIR_ADAS_v2.zip.{index:02d}"
        for index in range(12)
    ]
    if any(not part.is_file() or not part.stat().st_size for part in parts):
        raise ValueError("Expected 12 nonempty FLIR_ADAS_v2.zip.00-.11 parts")
    return parts


def sha256(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def find_unique_member(names: list[str], suffix: str) -> str:
    candidates = [
        name for name in names
        if name == suffix or name.endswith("/" + suffix)
    ]
    if len(candidates) != 1:
        alternatives = [
            name for name in names if name.lower().endswith("coco.json")
        ]
        raise ValueError(
            f"Expected exactly one {suffix}; found {len(candidates)}. "
            f"COCO members found: {alternatives[:20]}"
        )
    return candidates[0]


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}


def _normalise_file_name(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    path = PurePosixPath(value.replace("\\", "/"))
    if path.is_absolute() or any(part == ".." for part in path.parts):
        return None
    parts = [part for part in path.parts if part not in ("", ".")]
    return "/".join(parts) if parts else None


def audit_image_members(
    archive_names: list[str], coco_member: str, coco_path: Path, split: str
) -> dict:
    """Compare COCO file_name records with ZIP image paths without reading pixels."""
    split_dir = {
        "train": "images_thermal_train",
        "validation": "images_thermal_val",
    }.get(split)
    if split_dir is None:
        raise ValueError(f"Unsupported source split: {split}")
    suffix = f"{split_dir}/coco.json"
    if not coco_member.endswith(suffix):
        raise ValueError(f"Unexpected {split} COCO member path")
    root_prefix = coco_member[:-len(suffix)]
    image_prefix = f"{root_prefix}{split_dir}/data/"
    members = [
        name for name in archive_names
        if name.startswith(image_prefix)
        and PurePosixPath(name).suffix.lower() in IMAGE_SUFFIXES
        and not name.endswith("/")
    ]
    member_counts = {}
    for name in members:
        member_counts[name] = member_counts.get(name, 0) + 1
    member_set = set(members)

    coco = json.loads(coco_path.read_text(encoding="utf-8"))
    images = coco.get("images") if isinstance(coco, dict) else None
    if not isinstance(images, list):
        raise ValueError(f"Malformed COCO images array for {split}")

    file_names = []
    resolved_members = set()
    resolved_member_counts = {}
    resolved = missing = ambiguous = invalid = fallback = 0
    for image in images:
        raw = image.get("file_name") if isinstance(image, dict) else None
        name = _normalise_file_name(raw)
        if name is None:
            invalid += 1
            continue
        file_names.append(name)
        if name.startswith(root_prefix) and root_prefix:
            candidates = [name]
        elif name.startswith(split_dir + "/"):
            candidates = [root_prefix + name]
        elif name.startswith("data/"):
            candidates = [root_prefix + split_dir + "/" + name]
        else:
            candidates = [image_prefix + name]

        matches = [candidate for candidate in candidates if candidate in member_set]
        if len(matches) == 1:
            resolved += 1
            resolved_members.add(matches[0])
            resolved_member_counts[matches[0]] = (
                resolved_member_counts.get(matches[0], 0) + 1
            )
            continue
        if len(matches) > 1:
            ambiguous += 1
            continue

        # A basename-only COCO reference is accepted only when unique in this split.
        if "/" not in name:
            basename_matches = [
                member for member in member_set
                if PurePosixPath(member).name == name
            ]
            if len(basename_matches) == 1:
                resolved += 1
                fallback += 1
                resolved_members.add(basename_matches[0])
                resolved_member_counts[basename_matches[0]] = (
                    resolved_member_counts.get(basename_matches[0], 0) + 1
                )
                continue
            if len(basename_matches) > 1:
                ambiguous += 1
                continue
        missing += 1

    duplicates = len(file_names) - len(set(file_names))
    duplicate_resolved_member_references = sum(
        count - 1 for count in resolved_member_counts.values() if count > 1
    )
    duplicate_archive_members = sum(
        count - 1 for count in member_counts.values() if count > 1
    )
    status = (
        "PASS_ALL_COCO_FILE_NAMES_RESOLVE"
        if not (
            missing or ambiguous or invalid or duplicates
            or duplicate_resolved_member_references or duplicate_archive_members
        )
        else "BLOCKED_IMAGE_REFERENCE_MISMATCH"
    )
    return {
        "coco_image_records": len(images),
        "unique_coco_file_names": len(set(file_names)),
        "duplicate_coco_file_name_records": duplicates,
        "duplicate_resolved_archive_member_references": (
            duplicate_resolved_member_references
        ),
        "archive_image_members": len(members),
        "unique_archive_image_members": len(member_set),
        "duplicate_archive_image_member_names": duplicate_archive_members,
        "resolved_coco_file_name_records": resolved,
        "resolved_by_unique_basename_fallback": fallback,
        "missing_coco_file_name_records": missing,
        "ambiguous_coco_file_name_records": ambiguous,
        "invalid_coco_file_name_records": invalid,
        "unreferenced_archive_image_members": len(member_set - resolved_members),
        "image_bytes_read": False,
        "status": status,
    }


def extract_source_labels(parts_dir: Path, output: Path) -> dict:
    """Write only source annotations and hash evidence outside Git."""
    parts = source_parts(parts_dir)
    if output.exists():
        raise ValueError("Evidence output exists; choose a new directory")
    with MultipartZip(parts) as source, zipfile.ZipFile(source) as archive:
        names = archive.namelist()
        members = {
            role: find_unique_member(names, suffix)
            for role, suffix in MEMBERS.items()
        }
        for member in members.values():
            size = archive.getinfo(member).file_size
            if not 0 < size <= MAX_JSON_BYTES:
                raise ValueError(f"Unsafe source annotation size: {member}")
        output.mkdir(parents=True)
        annotations = {}
        image_member_audit = {}
        for role, member in members.items():
            destination = output / (
                "train_coco.json" if role == "train" else "val_coco.json"
            )
            with archive.open(member) as src, destination.open("xb") as dest:
                shutil.copyfileobj(src, dest, 1024 * 1024)
            annotations[role] = {
                "archive_member": member,
                "filename": destination.name,
                "bytes": destination.stat().st_size,
                "sha256": sha256(destination),
            }
            image_member_audit[role] = audit_image_members(
                names, member, destination, role
            )
    evidence = {
        "schema_version": 2,
        "source_identity": "FLIR_ADAS_v2_multipart_candidate",
        "parts": [
            {
                "filename": part.name,
                "bytes": part.stat().st_size,
                "sha256": sha256(part),
            }
            for part in parts
        ],
        "source_annotations": annotations,
        "image_member_audit": image_member_audit,
        "image_reference_audit_status": (
            "PASS_ALL_COCO_FILE_NAMES_RESOLVE"
            if all(item["status"] == "PASS_ALL_COCO_FILE_NAMES_RESOLVE"
                   for item in image_member_audit.values())
            else "BLOCKED_IMAGE_REFERENCE_MISMATCH"
        ),
        "image_bytes_read": False,
        "rights_verified": False,
        "source_acquisition_independence_verified": False,
        "native_sensor_grid_verified": False,
        "heldout_opened": False,
        "images_extracted": False,
        "detector_executed": False,
    }
    (output / "source_manifest.json").write_text(
        json.dumps(evidence, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parts-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    output = args.output_dir.resolve()
    if output.is_relative_to(root):
        parser.error("Output must be outside repository")
    try:
        evidence = extract_source_labels(args.parts_dir, output)
        env = os.environ.copy()
        env["PYTHONPATH"] = str(root / "src") + os.pathsep + env.get(
            "PYTHONPATH", ""
        )
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("build_coco_group_manifest.py")),
                "--train-annotations",
                str(output / "train_coco.json"),
                "--validation-annotations",
                str(output / "val_coco.json"),
                "--release-id",
                "FLIR-ADAS-v2-UNVERIFIED",
                "--output",
                str(output / "p01_group_manifest.json"),
            ],
            check=True,
            env=env,
            stdout=subprocess.DEVNULL,
        )
        report = json.loads(
            (output / "p01_group_manifest.json").read_text(encoding="utf-8")
        )
    except (
        OSError, ValueError, RuntimeError, zipfile.BadZipFile,
        subprocess.CalledProcessError,
    ) as exc:
        parser.exit(1, f"P01 multipart: {type(exc).__name__}: {exc}\n")
    print(json.dumps({
        "status": report["status"],
        "train_frames": report["per_split"]["train"]["frames"],
        "validation_frames": report["per_split"]["validation"]["frames"],
        "validation_paired_video_proxy_groups": report["per_split"][
            "validation"
        ]["paired_small_reference_video_proxy_groups"],
        "evidence_directory": str(output),
        "image_reference_audit_status": evidence["image_reference_audit_status"],
        "train_coco_image_records": evidence["image_member_audit"]["train"][
            "coco_image_records"
        ],
        "train_archive_image_members": evidence["image_member_audit"]["train"][
            "archive_image_members"
        ],
        "validation_coco_image_records": evidence["image_member_audit"][
            "validation"
        ]["coco_image_records"],
        "validation_archive_image_members": evidence["image_member_audit"][
            "validation"
        ]["archive_image_members"],
        "image_bytes_read": evidence["image_bytes_read"],
        "heldout_opened": evidence["heldout_opened"],
        "detector_executed": evidence["detector_executed"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
