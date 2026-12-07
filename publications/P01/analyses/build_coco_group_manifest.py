"""Create P01 pre-test source-GT denominators and disjoint group proposals.

Reads existing train/validation COCO labels ONLY. Never reads held-out test,
model predictions or images. All groups are source video-ID proxies; passing
structural checks cannot prove true independent acquisitions or lawful use.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from run_coco_reference import digest, source_group

MAX_COCO_BYTES = 256 * 1024 * 1024
BINS = ("small", "intermediate", "reference")
EXCLUSION_REASONS = (
    "iscrowd", "ignore", "missing_iscrowd_flag",
    "invalid_iscrowd_flag", "invalid_ignore_flag",
    "missing_bbox", "malformed_bbox", "nonpositive_bbox", "outside_export_grid",
)


def _load(path: Path, class_name: str, source_split: str) -> tuple[list[dict], dict]:
    if not 0 < path.stat().st_size <= MAX_COCO_BYTES:
        raise ValueError("COCO annotations are empty or exceed 256 MiB")
    coco = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(coco, dict):
        raise ValueError("COCO root must be an object")
    images = coco.get("images")
    objects = coco.get("annotations")
    categories = coco.get("categories")
    if not all(isinstance(x, list) for x in (images, objects, categories)):
        raise ValueError("Expected COCO images, annotations, categories arrays")

    category_map = {}
    category_names = set()
    for category in categories:
        if (not isinstance(category, dict)
                or type(category.get("id")) is not int
                or not isinstance(category.get("name"), str)
                or not category["name"].strip()):
            raise ValueError("Malformed source COCO category")
        category_id, name = category["id"], category["name"]
        if category_id in category_map or name in category_names:
            raise ValueError("Duplicate source COCO category ID or name")
        category_map[category_id] = name
        category_names.add(name)
    if sum(name == class_name for name in category_map.values()) != 1:
        raise ValueError("Exactly one source category must match the target class")

    frames = {}
    for image in images:
        image_id = image.get("id")
        if type(image_id) is not int or image_id in frames:
            raise ValueError("Invalid or repeated image ID within source split")
        try:
            group = source_group(image)
        except ValueError:
            group = None
        width, height = image.get("width"), image.get("height")
        if (type(width) is not int or type(height) is not int
                or width <= 0 or height <= 0):
            raise ValueError("Missing or invalid COCO image dimensions")
        frames[image_id] = {
            "frame_id": f"{source_split}:{image_id}",
            "group_id": group,
            "original_split": source_split,
            "width": width,
            "height": height,
            "annotation_counts_by_category": Counter(),
            "target_annotation_count": 0,
            "eligible_target_annotation_count": 0,
            "eligible_target_bbox_width_lt_1px": 0,
            "eligible_target_bbox_height_lt_1px": 0,
            "excluded_target_annotation_count": 0,
            "target_exclusions_by_reason": Counter({
                reason: 0 for reason in EXCLUSION_REASONS
            }),
            "target_annotation_field_presence": Counter({
                field: 0 for field in ("bbox", "iscrowd", "ignore")
            }),
            "target_annotation_flag_values": {
                flag: Counter({"true": 0, "false": 0, "invalid": 0})
                for flag in ("iscrowd", "ignore")
            },
            "bins": Counter(),
        }

    seen_annotation_ids = set()
    for ann in objects:
        if (not isinstance(ann, dict)
                or type(ann.get("image_id")) is not int
                or ann["image_id"] not in frames
                or type(ann.get("category_id")) is not int):
            raise ValueError("Malformed or orphan annotation")
        if ann["category_id"] not in category_map:
            raise ValueError("Annotation references unknown source category")
        annotation_id = ann.get("id")
        if type(annotation_id) is not int or annotation_id in seen_annotation_ids:
            raise ValueError("Missing, invalid or repeated COCO annotation ID")
        seen_annotation_ids.add(annotation_id)

        frame = frames[ann["image_id"]]
        category_name = category_map[ann["category_id"]]
        frame["annotation_counts_by_category"][category_name] += 1
        if category_name != class_name:
            continue

        frame["target_annotation_count"] += 1
        reasons = []
        for field in ("bbox", "iscrowd", "ignore"):
            frame["target_annotation_field_presence"][field] += field in ann
        for flag in ("iscrowd", "ignore"):
            if flag not in ann:
                if flag == "iscrowd":
                    reasons.append("missing_iscrowd_flag")
                continue
            value = ann[flag]
            if type(value) not in (int, bool) or value not in (0, 1, False, True):
                reasons.append(f"invalid_{flag}_flag")
                frame["target_annotation_flag_values"][flag]["invalid"] += 1
            elif value:
                reasons.append(flag)
                frame["target_annotation_flag_values"][flag]["true"] += 1
            else:
                frame["target_annotation_flag_values"][flag]["false"] += 1

        bbox = ann.get("bbox")
        if "bbox" not in ann:
            reasons.append("missing_bbox")
        elif (not isinstance(bbox, list) or len(bbox) != 4
              or any(type(value) not in (int, float) or not math.isfinite(value)
                     for value in bbox)):
            reasons.append("malformed_bbox")
        else:
            x, y, width, height = bbox
            if width <= 0 or height <= 0:
                reasons.append("nonpositive_bbox")
            elif (x < 0 or y < 0
                  or x + width > frame["width"]
                  or y + height > frame["height"]):
                reasons.append("outside_export_grid")

        if reasons:
            frame["excluded_target_annotation_count"] += 1
            for reason in set(reasons):
                frame["target_exclusions_by_reason"][reason] += 1
            continue

        frame["eligible_target_annotation_count"] += 1
        frame["eligible_target_bbox_width_lt_1px"] += width < 1
        frame["eligible_target_bbox_height_lt_1px"] += height < 1
        footprint = math.sqrt(width * height)
        name = ("small" if footprint < 8 else
                "intermediate" if footprint < 16 else "reference")
        frame["bins"][name] += 1

    return list(frames.values()), {
        "sha256": digest(path),
        "image_count": len(images),
        "category_map": [
            {"id": category_id, "name": category_map[category_id]}
            for category_id in sorted(category_map)
        ],
    }


def prepare(train: Path, validation: Path, class_name: str,
            mode: str, seed: int, validation_fraction: float,
            release_id: str) -> dict:
    """Build manifest with explicit barriers, never an empirical admission."""
    if mode not in ("preserve", "propose"):
        raise ValueError("Unsupported split mode")
    if not 0 < validation_fraction < 1 or type(seed) is not int:
        raise ValueError("Invalid split parameters")
    if not release_id.strip():
        raise ValueError("A source release identifier is required")
    if train.resolve() == validation.resolve():
        raise ValueError("Train and validation COCO inputs must differ")
    first, train_source = _load(train, class_name, "train")
    second, validation_source = _load(validation, class_name, "validation")
    if train_source["category_map"] != validation_source["category_map"]:
        raise ValueError("Train and validation source category maps differ")
    frames = first + second
    known_groups = sorted({f["group_id"] for f in frames if f["group_id"] is not None})
    missing = sum(f["group_id"] is None for f in frames)
    existing_overlap = sorted(
        {f["group_id"] for f in first if f["group_id"] is not None}
        & {f["group_id"] for f in second if f["group_id"] is not None}
    )
    if mode == "propose" and not missing and len(known_groups) >= 2:
        ranking = sorted(
            known_groups,
            key=lambda group: (
                hashlib.sha256(f"{seed}:{group}".encode()).hexdigest(), group
            ),
        )
        n_validation = max(1, min(len(ranking) - 1,
                                  round(len(ranking) * validation_fraction)))
        validation_groups = set(ranking[:n_validation])
        assignments = {
            group: ("validation" if group in validation_groups else "train")
            for group in known_groups
        }
    else:
        assignments = {}
    per_split = {}
    for name in ("train", "validation"):
        selected = [
            f for f in frames
            if (assignments[f["group_id"]] if mode == "propose" and
                f["group_id"] in assignments else f["original_split"]) == name
        ]
        category_counts = Counter()
        exclusions = Counter({reason: 0 for reason in EXCLUSION_REASONS})
        field_presence = Counter({
            field: 0 for field in ("bbox", "iscrowd", "ignore")
        })
        flag_values = {
            flag: Counter({"true": 0, "false": 0, "invalid": 0})
            for flag in ("iscrowd", "ignore")
        }
        for frame in selected:
            category_counts.update(frame["annotation_counts_by_category"])
            exclusions.update(frame["target_exclusions_by_reason"])
            field_presence.update(frame["target_annotation_field_presence"])
            for flag in ("iscrowd", "ignore"):
                flag_values[flag].update(
                    frame["target_annotation_flag_values"][flag]
                )
        per_split[name] = {
            "frames": len(selected),
            "source_reference_negative_frames": sum(
                f["target_annotation_count"] == 0 for f in selected
            ),
            "source_reference_negative_groups": len({
                f["group_id"] for f in selected
                if f["target_annotation_count"] == 0 and f["group_id"] is not None
            }),
            "source_reference_positive_frames": sum(
                f["target_annotation_count"] > 0 for f in selected
            ),
            "eligible_source_gt_positive_frames": sum(
                f["eligible_target_annotation_count"] > 0 for f in selected
            ),
            "frames_with_excluded_target_annotations": sum(
                f["excluded_target_annotation_count"] > 0 for f in selected
            ),
            "frames_with_only_excluded_target_annotations": sum(
                f["target_annotation_count"] > 0
                and f["eligible_target_annotation_count"] == 0
                and f["excluded_target_annotation_count"] > 0
                for f in selected
            ),
            "source_annotation_counts_by_category": {
                category["name"]: category_counts[category["name"]]
                for category in train_source["category_map"]
            },
            "source_gt_target_annotations_total": sum(
                f["target_annotation_count"] for f in selected
            ),
            "source_gt_target_annotations_eligible": sum(
                f["eligible_target_annotation_count"] for f in selected
            ),
            "source_gt_target_annotations_excluded": sum(
                f["excluded_target_annotation_count"] for f in selected
            ),
            "eligible_target_bbox_width_lt_1px": sum(
                f["eligible_target_bbox_width_lt_1px"] for f in selected
            ),
            "eligible_target_bbox_height_lt_1px": sum(
                f["eligible_target_bbox_height_lt_1px"] for f in selected
            ),
            "source_gt_target_exclusions_by_reason": {
                reason: exclusions[reason] for reason in EXCLUSION_REASONS
            },
            "source_gt_target_annotation_field_presence": {
                field: {
                    "present": field_presence[field],
                    "absent": sum(
                        frame["target_annotation_count"] for frame in selected
                    ) - field_presence[field],
                }
                for field in ("bbox", "iscrowd", "ignore")
            },
            "source_gt_target_annotation_flag_values": {
                flag: dict(flag_values[flag]) for flag in ("iscrowd", "ignore")
            },
            "source_gt_targets_by_footprint_bin": {
                bin_name: sum(f["bins"][bin_name] for f in selected)
                for bin_name in BINS
            },
            "source_video_proxy_groups": len({
                f["group_id"] for f in selected if f["group_id"] is not None
            }),
        }
    # Per-video support is needed to assess paired-bin feasibility before
    # any detector predictions or untouched holdout access.
    for name in ("train", "validation"):
        grouped = {}
        for frame in frames:
            allocated = (assignments.get(frame["group_id"])
                         if mode == "propose" and
                         frame["group_id"] in assignments
                         else frame["original_split"])
            if allocated != name or frame["group_id"] is None:
                continue
            group_id = frame["group_id"]
            if group_id not in grouped:
                grouped[group_id] = {
                    "source_video_id": group_id,
                    "frames": 0,
                    "source_reference_negative_frames": 0,
                    "source_gt_target_annotations_total": 0,
                    "source_gt_target_annotations_eligible": 0,
                    "source_gt_target_annotations_excluded": 0,
                    "eligible_target_bbox_width_lt_1px": 0,
                    "eligible_target_bbox_height_lt_1px": 0,
                    "source_gt_target_exclusions_by_reason": {
                        reason: 0 for reason in EXCLUSION_REASONS
                    },
                    "source_gt_target_annotation_field_presence": {
                        field: {"present": 0, "absent": 0}
                        for field in ("bbox", "iscrowd", "ignore")
                    },
                    "source_gt_target_annotation_flag_values": {
                        flag: {"true": 0, "false": 0, "invalid": 0}
                        for flag in ("iscrowd", "ignore")
                    },
                    "source_gt_targets_by_footprint_bin": {
                        bin_name: 0 for bin_name in BINS
                    },
                }
            item = grouped[group_id]
            item["frames"] += 1
            item["source_reference_negative_frames"] += (
                frame["target_annotation_count"] == 0
            )
            item["source_gt_target_annotations_total"] += (
                frame["target_annotation_count"]
            )
            item["source_gt_target_annotations_eligible"] += (
                frame["eligible_target_annotation_count"]
            )
            item["source_gt_target_annotations_excluded"] += (
                frame["excluded_target_annotation_count"]
            )
            item["eligible_target_bbox_width_lt_1px"] += (
                frame["eligible_target_bbox_width_lt_1px"]
            )
            item["eligible_target_bbox_height_lt_1px"] += (
                frame["eligible_target_bbox_height_lt_1px"]
            )
            for reason in EXCLUSION_REASONS:
                item["source_gt_target_exclusions_by_reason"][reason] += (
                    frame["target_exclusions_by_reason"][reason]
                )
            for field in ("bbox", "iscrowd", "ignore"):
                item["source_gt_target_annotation_field_presence"][field][
                    "present"
                ] += frame["target_annotation_field_presence"][field]
                item["source_gt_target_annotation_field_presence"][field][
                    "absent"
                ] += (
                    frame["target_annotation_count"]
                    - frame["target_annotation_field_presence"][field]
                )
            for flag in ("iscrowd", "ignore"):
                for value in ("true", "false", "invalid"):
                    item["source_gt_target_annotation_flag_values"][flag][value] += (
                        frame["target_annotation_flag_values"][flag][value]
                    )
            for bin_name in BINS:
                item["source_gt_targets_by_footprint_bin"][bin_name] += (
                    frame["bins"][bin_name]
                )
        rows = [grouped[key] for key in sorted(grouped)]
        for item in rows:
            counts = item["source_gt_targets_by_footprint_bin"]
            item["paired_small_reference_bin_support"] = (
                counts["small"] > 0 and counts["reference"] > 0
            )
        per_split[name]["source_video_proxy_group_support"] = rows
        per_split[name]["paired_small_reference_video_proxy_groups"] = sum(
            item["paired_small_reference_bin_support"] for item in rows
        )
        per_split[name]["frames_missing_source_video_id"] = sum(
            frame["group_id"] is None for frame in frames
            if (assignments.get(frame["group_id"])
                if mode == "propose" and frame["group_id"] in assignments
                else frame["original_split"]) == name
        )
    validation_counts = per_split["validation"]
    validation_threshold_exposure = {
        "at_least_200_frames": validation_counts["frames"] >= 200,
        "at_least_10_source_video_groups": (
            validation_counts["source_video_proxy_groups"] >= 10
        ),
        "at_least_20_reference_negative_frames": (
            validation_counts["source_reference_negative_frames"] >= 20
        ),
        "at_least_2_reference_negative_groups": (
            validation_counts["source_reference_negative_groups"] >= 2
        ),
    }
    target_excluded = sum(
        per_split[name]["source_gt_target_annotations_excluded"]
        for name in per_split
    )
    if target_excluded:
        status = "BLOCKED_TARGET_ANNOTATION_CONVENTION"
    elif missing:
        status = "BLOCKED_MISSING_OR_NONCANONICAL_GROUPS"
    elif len(known_groups) < 2:
        status = "BLOCKED_INSUFFICIENT_GROUPS"
    elif mode == "preserve" and existing_overlap:
        status = "BLOCKED_SOURCE_GROUP_OVERLAP"
    elif min(per_split[name]["frames"] for name in per_split) == 0:
        status = "BLOCKED_EMPTY_SPLIT"
    else:
        status = "PROVISIONAL_VIDEO_PROXY_SPLIT"
    manifest = [{
        "frame_id": f["frame_id"],
        "source_video_id": f["group_id"],
        "split": (assignments.get(f["group_id"]) if mode == "propose" and
                  f["group_id"] in assignments else f["original_split"]),
        "source_gt_target_annotations_total": f["target_annotation_count"],
        "source_gt_target_annotations_eligible": f["eligible_target_annotation_count"],
        "source_gt_target_annotations_excluded": f["excluded_target_annotation_count"],
        "source_gt_target_annotation_field_presence": dict(
            f["target_annotation_field_presence"]
        ),
        "source_gt_target_annotation_flag_values": {
            flag: dict(f["target_annotation_flag_values"][flag])
            for flag in ("iscrowd", "ignore")
        },
        "eligible_target_bbox_width_lt_1px": f["eligible_target_bbox_width_lt_1px"],
        "eligible_target_bbox_height_lt_1px": f["eligible_target_bbox_height_lt_1px"],
        "selected_gt_bins": {name: f["bins"][name] for name in BINS},
    } for f in sorted(frames, key=lambda row: row["frame_id"])]
    manifest_sha = hashlib.sha256(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "schema_version": 1,
        "status": status,
        "research_tier": "A_source_reference_candidate_only",
        "empirical_admission": False,
        "rights_verified": False,
        "native_sensor_geometry_verified": False,
        "independent_acquisitions_verified": False,
        "model_training_independence_verified": False,
        "heldout_opened": False,
        "release_id_claim": release_id,
        "selected_class": class_name,
        "source_category_map": train_source["category_map"],
        "annotation_contract": {
            "format": "MS COCO JSON",
            "category_selection": "exact source category name; no aliases or merges",
            "bbox_encoding": "xywh [x, y, width, height]",
            "bbox_coordinate_space": "declared COCO image width/height; source export grid",
            "bbox_eligibility": (
                "finite numeric values; positive area; fully within declared grid"
            ),
            "crowd_ignore_handling": (
                "iscrowd must be explicitly present and valid; true/invalid "
                "iscrowd or ignore flags block evaluation; absent optional "
                "ignore is reported as absent, not as an explicit false"
            ),
            "candidate_detection_matching": (
                "same-class one-to-one IoU >= 0.50 in run_coco_reference.py; "
                "protocol remains UNFROZEN"
            ),
        },
        "target_annotation_convention_status": (
            "BLOCKED_TARGET_ANNOTATION_CONVENTION" if target_excluded
            else "NO_TARGET_EXCLUSIONS_OBSERVED"
        ),
        "target_annotation_evaluation_eligible": target_excluded == 0,
        "source_grid": "source_coco_export_unverified",
        "group_basis": "source_video_proxy_unverified",
        "split_mode": mode,
        "seed": seed if mode == "propose" else None,
        "validation_fraction_candidate": validation_fraction if mode == "propose" else None,
        "source_annotation_sha256": {
            "train": train_source["sha256"],
            "validation": validation_source["sha256"],
        },
        "source_group_ids_missing_or_noncanonical": missing,
        "source_video_groups_in_both_original_splits": len(existing_overlap),
        "per_split": per_split,
        "validation_threshold_candidate_exposure": validation_threshold_exposure,
        "validation_threshold_exposure_meets_software_floor": (
            all(validation_threshold_exposure.values()) and target_excluded == 0
        ),
        "implementation_sha256": {
            "manifest_builder": digest(Path(__file__)),
            "reference_runner": digest(Path(__file__).with_name("run_coco_reference.py")),
        },
        "frame_manifest_sha256": manifest_sha,
        "frame_manifest": manifest,
        "limitations": [
            "COCO supplied GT is not certified physically complete.",
            "Video IDs and archive names are not independently verified acquisitions.",
            "Only train and validation source annotation files were opened.",
            "A proposed reassignment is not safe for an already trained checkpoint.",
            (
                "Target crowd/ignore or invalid boxes are counted by reason, "
                "excluded from footprint bins and block detector evaluation."
            ),
            "Frames containing excluded target annotations are not recoded as reference-negative.",
            "No lawful-use, native-optics or scientific G01 approval is implied.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-annotations", type=Path, required=True)
    parser.add_argument("--validation-annotations", type=Path, required=True)
    parser.add_argument("--release-id", required=True)
    parser.add_argument("--class-name", default="car")
    parser.add_argument("--mode", choices=("preserve", "propose"), default="preserve")
    parser.add_argument("--seed", type=int, default=20261109)
    parser.add_argument("--validation-fraction", type=float, default=0.2)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    output = args.output.resolve()
    if output.is_relative_to(root):
        parser.error("Output must be outside the source repository")
    if output in {
        args.train_annotations.resolve(), args.validation_annotations.resolve()
    } or output.exists():
        parser.error("Output must be new and must not overwrite an input")
    try:
        result = prepare(
            args.train_annotations, args.validation_annotations, args.class_name,
            args.mode, args.seed, args.validation_fraction, args.release_id,
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, sort_keys=True, indent=2,
                      allow_nan=False)
            stream.write("\n")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(1, f"P01 metadata: {type(exc).__name__}: {exc}\n")
    print(json.dumps({
        "status": result["status"], "output": str(output),
        "group_missing": result["source_group_ids_missing_or_noncanonical"],
        "heldout_opened": False,
        "real_detector_measurement": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
