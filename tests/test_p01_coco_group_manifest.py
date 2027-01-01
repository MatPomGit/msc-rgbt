"""Focused pre-test FLIR COCO grouping and denominator regression checks."""

import json
import subprocess
import sys
import zipfile
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parents[1]
          / "manuscripts/MSC-RGBT-P01/analyses/build_coco_group_manifest.py")


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def dataset(tmp_path, *, duplicate_group=False, missing_group=False, ignored=False):
    categories = [{"id": 3, "name": "car"}, {"id": 1, "name": "person"}]
    train = {
        "images": [
            {
                "id": 1, "file_name": "data/train-1.jpg", "video_id": "video-A",
                "width": 640, "height": 512,
            },
            {
                "id": 2, "file_name": "data/train-2.jpg", "video_id": "video-A",
                "width": 640, "height": 512,
            },
            {
                "id": 3, "file_name": "data/train-3.jpg",
                "extra_info": {"video_id": "video-B"},
                "width": 640, "height": 512,
            },
        ],
        "categories": categories,
        "annotations": [
            {"id": 101, "image_id": 1, "category_id": 3, "bbox": [0, 0, 4, 4], "iscrowd": 0},
            {"id": 102, "image_id": 1, "category_id": 3, "bbox": [0, 0, 20, 20], "iscrowd": 0},
            {"id": 103, "image_id": 2, "category_id": 1, "bbox": [0, 0, 2, 2]},
        ],
    }
    validation = {
        "images": [
            {"id": 10, "file_name": "data/val-1.jpg",
             "video_id": "video-A" if duplicate_group else "video-C",
             "width": 640, "height": 512},
            {
                "id": 11, "file_name": "data/val-2.jpg", "video_id": "video-D",
                "width": 640, "height": 512,
            },
        ],
        "categories": categories,
        "annotations": [
            {"id": 201, "image_id": 10, "category_id": 3, "bbox": [0, 0, 8, 8], "iscrowd": 0},
        ],
    }
    if missing_group:
        validation["images"][0]["video_id"] = "video-\u200bC"
    if ignored:
        validation["annotations"][0]["iscrowd"] = 1
    return (
        write_json(tmp_path / "train.json", train),
        write_json(tmp_path / "validation.json", validation),
    )


def run(tmp_path, train, validation, *, mode="preserve", name="out.json"):
    output = tmp_path / name
    proc = subprocess.run([
        sys.executable, str(SCRIPT),
        "--train-annotations", str(train),
        "--validation-annotations", str(validation),
        "--release-id", "FLIR-archive-UNVERIFIED",
        "--mode", mode,
        "--output", str(output),
    ], capture_output=True, text=True, check=False)
    return proc, output


def test_preserve_source_coco_counts_and_input_hashes(tmp_path):
    train, validation = dataset(tmp_path)
    result, output = run(tmp_path, train, validation)
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["status"] == "PROVISIONAL_VIDEO_PROXY_SPLIT"
    assert report["heldout_opened"] is False
    assert report["rights_verified"] is False
    assert report["independent_acquisitions_verified"] is False
    assert report["per_split"]["train"]["frames"] == 3
    assert report["per_split"]["train"]["source_reference_negative_frames"] == 2
    assert report["per_split"]["train"]["source_gt_targets_by_footprint_bin"] == {
        "small": 1, "intermediate": 0, "reference": 1,
    }
    assert report["per_split"]["validation"]["source_gt_targets_by_footprint_bin"] == {
        "small": 0, "intermediate": 1, "reference": 0,
    }
    assert len(report["source_annotation_sha256"]["train"]) == 64
    assert len(report["frame_manifest_sha256"]) == 64
    assert report["validation_threshold_exposure_meets_software_floor"] is False
    assert report["per_split"]["train"]["source_reference_negative_groups"] == 2
    assert report["validation_threshold_candidate_exposure"] == {
        "at_least_200_frames": False,
        "at_least_10_source_video_groups": False,
        "at_least_20_reference_negative_frames": False,
        "at_least_2_reference_negative_groups": False,
    }
    assert all(len(v) == 64 for v in report["implementation_sha256"].values())
    assert report["annotation_contract"]["bbox_encoding"] == "xywh [x, y, width, height]"
    assert (
        report["annotation_contract"]["category_selection"]
        == "exact source category name; no aliases or merges"
    )
    assert report["per_split"]["train"]["source_annotation_counts_by_category"] == {
        "car": 2, "person": 1,
    }
    assert report["per_split"]["validation"]["source_annotation_counts_by_category"] == {
        "car": 1, "person": 0,
    }
    assert report["per_split"]["train"]["source_gt_target_annotations_total"] == 2
    assert report["per_split"]["train"]["source_gt_target_annotations_eligible"] == 2
    assert report["per_split"]["train"]["source_gt_target_annotations_excluded"] == 0
    assert report["per_split"]["train"][
        "source_gt_target_annotation_field_presence"
    ] == {
        "bbox": {"present": 2, "absent": 0},
        "iscrowd": {"present": 2, "absent": 0},
        "ignore": {"present": 0, "absent": 2},
    }
    assert report["per_split"]["train"][
        "source_gt_target_annotation_flag_values"
    ]["iscrowd"] == {"true": 0, "false": 2, "invalid": 0}
    assert report["per_split"]["train"]["eligible_target_bbox_width_lt_1px"] == 0
    assert report["per_split"]["train"]["eligible_target_bbox_height_lt_1px"] == 0
    assert report["target_annotation_evaluation_eligible"] is True


def test_original_overlap_blocks_without_corrupting_source_denominators(tmp_path):
    train, validation = dataset(tmp_path, duplicate_group=True)
    result, output = run(tmp_path, train, validation)
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["status"] == "BLOCKED_SOURCE_GROUP_OVERLAP"
    assert report["source_video_groups_in_both_original_splits"] == 1
    assert report["per_split"]["train"]["frames"] == 3
    assert report["per_split"]["validation"]["frames"] == 2


def test_proposal_is_deterministic_and_video_disjoint(tmp_path):
    train, validation = dataset(tmp_path, duplicate_group=True)
    first, output_one = run(tmp_path, train, validation, mode="propose", name="one.json")
    second, output_two = run(tmp_path, train, validation, mode="propose", name="two.json")
    assert first.returncode == second.returncode == 0
    a = json.loads(output_one.read_text(encoding="utf-8"))
    b = json.loads(output_two.read_text(encoding="utf-8"))
    assert a["frame_manifest_sha256"] == b["frame_manifest_sha256"]
    assert a["status"] == "PROVISIONAL_VIDEO_PROXY_SPLIT"
    grouped = {}
    for frame in a["frame_manifest"]:
        key = frame["source_video_id"]
        grouped.setdefault(key, frame["split"])
        assert grouped[key] == frame["split"]
    assert set(grouped.values()) == {"train", "validation"}
    assert a["source_video_groups_in_both_original_splits"] == 1


def test_unknown_group_blocks_not_silently_approved(tmp_path):
    train, validation = dataset(tmp_path, missing_group=True)
    result, output = run(tmp_path, train, validation, mode="propose")
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["status"] == "BLOCKED_MISSING_OR_NONCANONICAL_GROUPS"
    assert report["source_group_ids_missing_or_noncanonical"] == 1


def test_missing_iscrowd_is_reported_and_blocks_evaluation(tmp_path):
    train, validation = dataset(tmp_path)
    source = json.loads(train.read_text(encoding="utf-8"))
    source["annotations"][0].pop("iscrowd")
    write_json(train, source)
    result, output = run(tmp_path, train, validation)
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    counts = report["per_split"]["train"]
    assert report["status"] == "BLOCKED_TARGET_ANNOTATION_CONVENTION"
    assert report["target_annotation_evaluation_eligible"] is False
    assert counts["source_gt_target_annotations_total"] == 2
    assert counts["source_gt_target_annotations_eligible"] == 1
    assert counts["source_gt_target_annotations_excluded"] == 1
    assert counts["source_gt_target_exclusions_by_reason"][
        "missing_iscrowd_flag"
    ] == 1
    assert counts["source_gt_target_annotation_field_presence"]["iscrowd"] == {
        "present": 1, "absent": 1,
    }


def test_unfrozen_crowd_rule_is_counted_and_blocks_evaluation(tmp_path):
    train, validation = dataset(tmp_path, ignored=True)
    result, output = run(tmp_path, train, validation)
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    counts = report["per_split"]["validation"]
    assert report["status"] == "BLOCKED_TARGET_ANNOTATION_CONVENTION"
    assert report["target_annotation_evaluation_eligible"] is False
    assert counts["source_gt_target_annotations_total"] == 1
    assert counts["source_gt_target_annotations_eligible"] == 0
    assert counts["source_gt_target_annotations_excluded"] == 1
    assert counts["source_gt_target_exclusions_by_reason"]["iscrowd"] == 1
    assert counts["source_gt_target_annotation_field_presence"]["iscrowd"] == {
        "present": 1, "absent": 0,
    }
    assert counts["source_gt_target_annotation_flag_values"]["iscrowd"] == {
        "true": 1, "false": 0, "invalid": 0,
    }
    assert counts["source_gt_target_annotation_field_presence"]["ignore"] == {
        "present": 0, "absent": 1,
    }
    assert counts["frames_with_only_excluded_target_annotations"] == 1
    assert counts["source_reference_negative_frames"] == 1
    assert (
        counts["source_reference_negative_frames"]
        + counts["source_reference_positive_frames"] == counts["frames"]
    )
    assert counts["source_gt_targets_by_footprint_bin"] == {
        "small": 0, "intermediate": 0, "reference": 0,
    }


def test_positive_subpixel_box_is_reported_but_not_excluded(tmp_path):
    train, validation = dataset(tmp_path)
    source = json.loads(train.read_text(encoding="utf-8"))
    source["annotations"][0]["bbox"] = [0, 0, 0.5, 4]
    write_json(train, source)
    proc, output = run(tmp_path, train, validation)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    counts = report["per_split"]["train"]
    assert report["status"] == "PROVISIONAL_VIDEO_PROXY_SPLIT"
    assert counts["source_gt_target_annotations_total"] == 2
    assert counts["source_gt_target_annotations_eligible"] == 2
    assert counts["source_gt_target_annotations_excluded"] == 0
    assert counts["eligible_target_bbox_width_lt_1px"] == 1
    assert counts["eligible_target_bbox_height_lt_1px"] == 0
    assert counts["source_gt_targets_by_footprint_bin"]["small"] == 1


def test_evidence_files_are_immutable(tmp_path):
    train, validation = dataset(tmp_path)
    first, _ = run(tmp_path, train, validation)
    second, _ = run(tmp_path, train, validation)
    assert first.returncode == 0
    assert second.returncode != 0
    assert "already" in second.stderr or "must be new" in second.stderr


def test_duplicate_source_annotation_ids_fail_before_denominator_report(tmp_path):
    train, validation = dataset(tmp_path)
    source = json.loads(train.read_text(encoding="utf-8"))
    # Two distinct target boxes with the same COCO identity must not inflate
    # small/reference-bin denominators or produce a provisional green status.
    source["annotations"][0]["id"] = 42
    source["annotations"][1]["id"] = 42
    write_json(train, source)
    proc, output = run(tmp_path, train, validation)
    assert proc.returncode != 0
    assert "repeated COCO annotation ID" in proc.stderr
    assert not output.exists()


def test_bool_source_annotation_id_is_not_an_integer(tmp_path):
    train, validation = dataset(tmp_path)
    source = json.loads(train.read_text(encoding="utf-8"))
    source["annotations"][0]["id"] = True
    write_json(train, source)
    proc, output = run(tmp_path, train, validation)
    assert proc.returncode != 0
    assert "COCO annotation ID" in proc.stderr
    assert not output.exists()

def test_missing_or_null_annotation_id_is_not_accepted(tmp_path):
    train, validation = dataset(tmp_path)
    for invalid in ("missing", None):
        source = json.loads(train.read_text(encoding="utf-8"))
        if invalid == "missing":
            del source["annotations"][0]["id"]
        else:
            source["annotations"][0]["id"] = invalid
        write_json(tmp_path / "modified-train.json", source)
        proc, output = run(
            tmp_path, tmp_path / "modified-train.json", validation,
            name=f"report-{invalid}.json",
        )
        assert proc.returncode != 0
        assert "COCO annotation ID" in proc.stderr
        assert not output.exists()


def test_duplicate_across_categories_is_not_ignored(tmp_path):
    train, validation = dataset(tmp_path)
    source = json.loads(train.read_text(encoding="utf-8"))
    # Category 1 is not selected, yet its ID must still be unique.
    source["annotations"][2]["id"] = source["annotations"][0]["id"]
    write_json(train, source)
    proc, output = run(tmp_path, train, validation)
    assert proc.returncode != 0
    assert "repeated COCO annotation ID" in proc.stderr
    assert not output.exists()


def test_boolean_foreign_keys_cannot_alias_integer_source_ids(tmp_path):
    train, validation = dataset(tmp_path)
    for invalid_field in ("image_id", "category_id"):
        source = json.loads(train.read_text(encoding="utf-8"))
        source["annotations"][0][invalid_field] = True
        modified = tmp_path / f"{invalid_field}.json"
        write_json(modified, source)
        proc, output = run(
            tmp_path, modified, validation, name=f"report-{invalid_field}.json"
        )
        assert proc.returncode != 0
        assert "Malformed or orphan annotation" in proc.stderr
        assert not output.exists()

def test_source_video_proxy_paired_bin_support_without_holdout(tmp_path):
    train, validation = dataset(tmp_path)
    proc, output = run(tmp_path, train, validation)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    train_counts = report["per_split"]["train"]
    validation_counts = report["per_split"]["validation"]
    assert train_counts["paired_small_reference_video_proxy_groups"] == 1
    assert validation_counts["paired_small_reference_video_proxy_groups"] == 0
    assert train_counts["frames_missing_source_video_id"] == 0
    assert validation_counts["frames_missing_source_video_id"] == 0
    grouped = {
        row["source_video_id"]: row
        for row in train_counts["source_video_proxy_group_support"]
    }
    assert grouped["video-A"]["frames"] == 2
    assert grouped["video-A"]["source_reference_negative_frames"] == 1
    assert grouped["video-A"]["source_gt_targets_by_footprint_bin"] == {
        "small": 1, "intermediate": 0, "reference": 1,
    }
    assert grouped["video-A"]["paired_small_reference_bin_support"] is True
    assert grouped["video-B"]["paired_small_reference_bin_support"] is False
    assert report["independent_acquisitions_verified"] is False
    assert report["heldout_opened"] is False


def test_reassigned_groups_preserve_paired_support_counts(tmp_path):
    train, validation = dataset(tmp_path, duplicate_group=True)
    proc, output = run(tmp_path, train, validation, mode="propose")
    assert proc.returncode == 0, proc.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    total_paired = sum(
        report["per_split"][name]["paired_small_reference_video_proxy_groups"]
        for name in ("train", "validation")
    )
    assert total_paired == 1
    all_groups = [
        item["source_video_id"]
        for name in ("train", "validation")
        for item in report["per_split"][name]["source_video_proxy_group_support"]
    ]
    assert len(all_groups) == len(set(all_groups))
    assert report["status"] == "PROVISIONAL_VIDEO_PROXY_SPLIT"


def test_missing_and_malformed_bbox_are_distinct_exclusions(tmp_path):
    train, validation = dataset(tmp_path)
    source = json.loads(train.read_text(encoding="utf-8"))
    source["annotations"][0].pop("bbox")
    source["annotations"][1]["bbox"] = [0, 0, "20", 20]
    write_json(train, source)
    proc, output = run(tmp_path, train, validation)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    counts = report["per_split"]["train"]
    assert report["status"] == "BLOCKED_TARGET_ANNOTATION_CONVENTION"
    assert counts["source_gt_target_annotations_total"] == 2
    assert counts["source_gt_target_annotations_eligible"] == 0
    assert counts["source_gt_target_annotations_excluded"] == 2
    assert counts["source_gt_target_exclusions_by_reason"]["missing_bbox"] == 1
    assert counts["source_gt_target_exclusions_by_reason"]["malformed_bbox"] == 1
    assert counts["source_gt_target_annotation_field_presence"]["bbox"] == {
        "present": 1, "absent": 1,
    }


def test_off_grid_bbox_is_reported_and_cannot_create_paired_support(tmp_path):
    train, validation = dataset(tmp_path)
    source = json.loads(train.read_text(encoding="utf-8"))
    # This invalid reference-sized car must never establish paired support.
    source["annotations"][1]["bbox"] = [10000, 10000, 20, 20]
    write_json(train, source)
    proc, output = run(tmp_path, train, validation)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    counts = report["per_split"]["train"]
    assert report["status"] == "BLOCKED_TARGET_ANNOTATION_CONVENTION"
    assert counts["source_gt_target_annotations_excluded"] == 1
    assert counts["source_gt_target_exclusions_by_reason"]["outside_export_grid"] == 1
    assert counts["source_gt_targets_by_footprint_bin"] == {
        "small": 1, "intermediate": 0, "reference": 0,
    }
    assert counts["paired_small_reference_video_proxy_groups"] == 0


def test_out_of_grid_extent_and_negative_origin_are_counted(tmp_path):
    train, validation = dataset(tmp_path)
    for i, bbox in enumerate((
        [-1, 0, 4, 4],
        [0, -1, 4, 4],
        [639, 0, 4, 4],
        [0, 511, 4, 4],
    )):
        source = json.loads(train.read_text(encoding="utf-8"))
        source["annotations"][0]["bbox"] = bbox
        modified = write_json(tmp_path / f"off-grid-{i}.json", source)
        proc, output = run(tmp_path, modified, validation, name=f"report-{i}.json")
        assert proc.returncode == 0, proc.stderr
        report = json.loads(output.read_text(encoding="utf-8"))
        counts = report["per_split"]["train"]
        assert report["status"] == "BLOCKED_TARGET_ANNOTATION_CONVENTION"
        assert counts["source_gt_target_exclusions_by_reason"]["outside_export_grid"] == 1
        assert counts["source_gt_target_annotations_excluded"] == 1
        assert not report["target_annotation_evaluation_eligible"]


def test_missing_or_invalid_image_dimensions_fail_closed(tmp_path):
    train, validation = dataset(tmp_path)
    for i, value in enumerate(("missing", None, 0, -1, True, 640.0, "640")):
        source = json.loads(train.read_text(encoding="utf-8"))
        if value == "missing":
            source["images"][0].pop("width")
        else:
            source["images"][0]["width"] = value
        modified = write_json(tmp_path / f"invalid-dim-{i}.json", source)
        proc, output = run(tmp_path, modified, validation, name=f"report-dim-{i}.json")
        assert proc.returncode != 0
        assert "Missing or invalid COCO image dimensions" in proc.stderr
        assert not output.exists()


def test_bbox_exactly_on_image_boundary_is_eligible(tmp_path):
    train, validation = dataset(tmp_path)
    source = json.loads(train.read_text(encoding="utf-8"))
    source["annotations"][1]["bbox"] = [620, 492, 20, 20]
    write_json(train, source)
    proc, output = run(tmp_path, train, validation)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["per_split"]["train"]["paired_small_reference_video_proxy_groups"] == 1


def write_multipart_parts(tmp_path, train, validation, *, omit_train_image=None):
    archive_file = tmp_path / "FLIR_ADAS_v2.zip"
    with zipfile.ZipFile(
        archive_file, "w", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        archive.write(train, arcname="FLIR_ADAS_v2/images_thermal_train/coco.json")
        archive.write(
            validation, arcname="FLIR_ADAS_v2/images_thermal_val/coco.json"
        )
        archive.writestr("FLIR_ADAS_v2/images_thermal_test/coco.json", "{}")
        for index in range(1, 4):
            name = f"train-{index}.jpg"
            if name != omit_train_image:
                archive.writestr(
                    f"FLIR_ADAS_v2/images_thermal_train/data/{name}", b"pixel"
                )
        for index in range(1, 3):
            archive.writestr(
                f"FLIR_ADAS_v2/images_thermal_val/data/val-{index}.jpg",
                b"pixel",
            )
        # The test member is deliberately present but must not be audited or opened.
        archive.writestr(
            "FLIR_ADAS_v2/images_thermal_test/data/test-only.jpg", b"test"
        )
    payload = archive_file.read_bytes()
    for index in range(12):
        start = len(payload) * index // 12
        end = len(payload) * (index + 1) // 12
        (tmp_path / f"FLIR_ADAS_v2.zip.{index:02d}").write_bytes(
            payload[start:end]
        )


def run_multipart_reader(tmp_path, output):
    script = (Path(__file__).resolve().parents[1]
              / "manuscripts/MSC-RGBT-P01/analyses/read_flir_multipart_coco.py")
    return subprocess.run([
        sys.executable, str(script), "--parts-dir", str(tmp_path),
        "--output-dir", str(output),
    ], capture_output=True, text=True, check=False)


def test_flir_multipart_zip_audits_train_val_references_without_reading_images(tmp_path):
    train, validation = dataset(tmp_path)
    write_multipart_parts(tmp_path, train, validation)
    output = tmp_path / "p01_evidence"
    proc = run_multipart_reader(tmp_path, output)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout[proc.stdout.index("{"):])
    assert result["status"] == "PROVISIONAL_VIDEO_PROXY_SPLIT"
    assert result["image_reference_audit_status"] == "PASS_ALL_COCO_FILE_NAMES_RESOLVE"
    assert result["train_coco_image_records"] == 3
    assert result["train_archive_image_members"] == 3
    assert result["validation_coco_image_records"] == 2
    assert result["validation_archive_image_members"] == 2
    assert result["image_bytes_read"] is False
    assert result["heldout_opened"] is False
    assert result["detector_executed"] is False
    assert {path.name for path in output.iterdir()} == {
        "source_manifest.json", "train_coco.json",
        "val_coco.json", "p01_group_manifest.json",
    }
    evidence = json.loads((output / "source_manifest.json").read_text())
    assert len(evidence["parts"]) == 12
    assert all(len(part["sha256"]) == 64 for part in evidence["parts"])
    assert evidence["images_extracted"] is False
    assert evidence["image_bytes_read"] is False
    assert evidence["image_reference_audit_status"] == "PASS_ALL_COCO_FILE_NAMES_RESOLVE"
    assert evidence["image_member_audit"]["train"]["resolved_coco_file_name_records"] == 3
    assert evidence["image_member_audit"]["validation"]["resolved_coco_file_name_records"] == 2
    assert evidence["image_member_audit"]["train"]["unreferenced_archive_image_members"] == 0
    assert evidence["image_member_audit"]["train"][
        "duplicate_resolved_archive_member_references"
    ] == 0
    second = run_multipart_reader(tmp_path, output)
    assert second.returncode != 0
    assert "output exists" in second.stderr.lower()


def test_flir_multipart_zip_blocks_traversal_file_name(tmp_path):
    train, validation = dataset(tmp_path)
    source = json.loads(train.read_text(encoding="utf-8"))
    source["images"][1]["file_name"] = "../train-2.jpg"
    write_json(train, source)
    write_multipart_parts(tmp_path, train, validation)
    output = tmp_path / "p01_evidence_traversal"
    proc = run_multipart_reader(tmp_path, output)
    assert proc.returncode == 0, proc.stderr
    evidence = json.loads((output / "source_manifest.json").read_text())
    audit = evidence["image_member_audit"]["train"]
    assert evidence["image_reference_audit_status"] == "BLOCKED_IMAGE_REFERENCE_MISMATCH"
    assert audit["invalid_coco_file_name_records"] == 1
    assert audit["missing_coco_file_name_records"] == 0
    assert evidence["image_bytes_read"] is False
    assert evidence["heldout_opened"] is False


def test_flir_multipart_zip_blocks_two_records_resolving_to_one_image(tmp_path):
    train, validation = dataset(tmp_path)
    source = json.loads(train.read_text(encoding="utf-8"))
    source["images"][1]["file_name"] = "train-1.jpg"
    write_json(train, source)
    write_multipart_parts(tmp_path, train, validation)
    output = tmp_path / "p01_evidence_duplicate_reference"
    proc = run_multipart_reader(tmp_path, output)
    assert proc.returncode == 0, proc.stderr
    evidence = json.loads((output / "source_manifest.json").read_text())
    audit = evidence["image_member_audit"]["train"]
    assert evidence["image_reference_audit_status"] == "BLOCKED_IMAGE_REFERENCE_MISMATCH"
    assert audit["duplicate_resolved_archive_member_references"] == 1
    assert audit["resolved_coco_file_name_records"] == 3
    assert audit["unreferenced_archive_image_members"] == 1
    assert evidence["image_bytes_read"] is False
    assert evidence["heldout_opened"] is False


def test_flir_multipart_zip_blocks_missing_coco_image_member(tmp_path):
    train, validation = dataset(tmp_path)
    write_multipart_parts(
        tmp_path, train, validation, omit_train_image="train-2.jpg"
    )
    output = tmp_path / "p01_evidence_missing"
    proc = run_multipart_reader(tmp_path, output)
    assert proc.returncode == 0, proc.stderr
    evidence = json.loads((output / "source_manifest.json").read_text())
    assert evidence["image_reference_audit_status"] == "BLOCKED_IMAGE_REFERENCE_MISMATCH"
    assert evidence["image_member_audit"]["train"]["missing_coco_file_name_records"] == 1
    assert evidence["image_member_audit"]["train"]["resolved_coco_file_name_records"] == 2
    assert (
        evidence["image_member_audit"]["validation"]["status"]
        == "PASS_ALL_COCO_FILE_NAMES_RESOLVE"
    )
    assert evidence["image_bytes_read"] is False
    assert evidence["heldout_opened"] is False
