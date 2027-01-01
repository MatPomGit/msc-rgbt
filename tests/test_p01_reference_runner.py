"""Focused checks for the real-output P01 COCO reference benchmark adapter."""

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from arc_rgbt.p01_metrics import native_footprint_recall
from arc_rgbt.p01_reporting import build_preview, render, sha256

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "manuscripts/MSC-RGBT-P01/analyses/run_coco_reference.py"
)
SPEC = importlib.util.spec_from_file_location("run_coco_reference", SCRIPT)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def sources(tmp_path, *, leaked=False, short_validation=False):
    val_n = 2 if short_validation else 200
    images = [
        {"id": index, "extra_info": {"video_id": f"v-{index // 20}"}}
        for index in range(val_n)
    ]
    labels = [{"id": 1, "name": "car"}, {"id": 2, "name": "person"}]
    gt = {"images": images, "categories": labels, "annotations": [
        {"image_id": 0, "category_id": 1, "bbox": [0, 0, 4, 4], "iscrowd": 0},
    ]}
    pred = [{"image_id": 0, "category_id": 1,
             "bbox": [0, 0, 4, 4], "score": 0.9}]
    test_group = "v-0" if leaked else "holdout-group"
    test_gt = {"images": [
        {"id": 400, "extra_info": {"video_id": test_group}},
    ], "categories": labels, "annotations": [
        {"image_id": 400, "category_id": 1, "bbox": [0, 0, 4, 4], "iscrowd": 0},
        {"image_id": 400, "category_id": 1, "bbox": [100, 0, 20, 20], "iscrowd": 0},
    ]}
    test_pred = [
        {"image_id": 400, "category_id": 1, "bbox": [0, 0, 4, 4], "score": 0.9},
        {"image_id": 400, "category_id": 1, "bbox": [100, 0, 20, 20], "score": 0.9},
    ]
    return (
        write_json(tmp_path / "val-gt.json", gt),
        write_json(tmp_path / "val-det.json", pred),
        write_json(tmp_path / "test-gt.json", test_gt),
        write_json(tmp_path / "test-det.json", test_pred),
    )


def frozen_synthetic_record(tmp_path, paths):
    """Synthetic FROZEN fixture only; never a real author decision."""
    val_gt, val_pred, test_gt, _ = paths
    data = {
        "schema_version": 1, "author_decision": "FROZEN", "claim_tier": "A",
        "validation_annotations_sha256": runner.digest(val_gt),
        "validation_predictions_sha256": runner.digest(val_pred),
        "holdout_annotations_sha256": runner.digest(test_gt),
    }
    for kind in ("protocol", "checkpoint", "split_manifest"):
        artifact = tmp_path / f"fixture-{kind}.bin"
        artifact.write_bytes(f"synthetic-{kind}".encode())
        data[f"{kind}_path"] = str(artifact)
        data[f"{kind}_sha256"] = runner.digest(artifact)
    return write_json(tmp_path / "synthetic-freeze.json", data)


def test_true_predictions_are_only_dataset_reference_descriptive(tmp_path):
    paths = sources(tmp_path)
    result = runner.evaluate_reference(
        *paths, "car", freeze_record=frozen_synthetic_record(tmp_path, paths),
    )
    assert result["status"] == "DESCRIPTIVE_ONLY"
    assert result["validation_threshold"]["threshold"] == 0.0
    assert result["validation_threshold"]["group_basis"] == "source_video_proxy"
    assert result["validation_threshold"]["validation_fp_bootstrap_ci_95"] is None
    assert result["holdout_counts"]["reference_targets"] == 2
    assert result["holdout_footprint"]["per_bin"]["small"]["recall"] == 1.0
    assert result["holdout_footprint"]["per_bin"]["reference"]["recall"] == 1.0
    assert result["holdout_footprint"]["candidate_percentile_ci_95"] is None
    assert result["holdout_ap"]["per_class_ap"]["car"] == 1.0
    assert result["physical_sensor_limits_supported"] is False
    assert set(result["input_sha256"]) == {
        "validation_annotations", "validation_predictions",
        "holdout_annotations", "holdout_predictions",
    }


def test_invalid_validation_does_not_touch_holdout(tmp_path):
    val_gt, val_det, _, _ = sources(tmp_path, short_validation=True)
    report = runner.evaluate_reference(
        val_gt, val_det, tmp_path / "missing-gt", tmp_path / "missing-det", "car",
    )
    assert report["status"] == "BLOCKED_VALIDATION"
    assert "holdout_annotations" not in report["input_sha256"]


def test_shared_video_proxy_detected_between_splits(tmp_path):
    paths = sources(tmp_path, leaked=True)
    with pytest.raises(ValueError, match="group leakage"):
        runner.evaluate_reference(
            *paths, "car", freeze_record=frozen_synthetic_record(tmp_path, paths),
        )


def test_source_export_does_not_get_physical_ci():
    frames = [{
        "id": "x",
        "ground_truth": [{"label": "car", "bbox": [0, 0, 4, 4]}],
        "predictions": [{"label": "car", "bbox": [0, 0, 4, 4], "score": 0.8}],
    }]
    report = native_footprint_recall(
        frames, acquisition_ids=["video-1"],
        annotation_status="source_reference_unverified",
        grid_origin="source_export", group_basis="source_video_proxy",
    )
    assert report["status"] == "DESCRIPTIVE_ONLY"
    assert report["physical_sensor_claims_supported"] is False
    assert report["candidate_percentile_ci_95"] is None


def test_adapter_rejects_unknown_predictions(tmp_path):
    paths = sources(tmp_path)
    bad = [{"image_id": 999, "category_id": 1,
            "bbox": [0, 0, 4, 4], "score": 0.8}]
    write_json(paths[1], bad)
    with pytest.raises(ValueError, match="unknown image_id"):
        runner.evaluate_reference(*paths, "car")


def test_missing_iscrowd_is_not_silently_treated_as_non_crowd(tmp_path):
    val_gt, val_pred, _, _ = sources(tmp_path)
    annotations = json.loads(val_gt.read_text(encoding="utf-8"))
    annotations["annotations"][0].pop("iscrowd")
    write_json(val_gt, annotations)
    with pytest.raises(ValueError, match="lacks explicit iscrowd"):
        runner.load_coco(val_gt, val_pred, "car")


def test_crowd_gt_is_not_silently_treated_as_ordinary_target(tmp_path):
    val_gt, val_pred, _, _ = sources(tmp_path)
    annotations = json.loads(val_gt.read_text(encoding="utf-8"))
    annotations["annotations"][0]["iscrowd"] = 1
    write_json(val_gt, annotations)
    with pytest.raises(ValueError, match="crowd/ignore"):
        runner.load_coco(val_gt, val_pred, "car")


@pytest.mark.parametrize("bad_group", [
    "v-0 ", " v-0", "v-\u200b0", "\uff56-0", "v-0\n",
])
def test_noncanonical_group_cannot_bypass_split_guard(tmp_path, bad_group):
    val_gt, val_pred, test_gt, test_pred = sources(tmp_path)
    payload = json.loads(test_gt.read_text(encoding="utf-8"))
    payload["images"][0]["extra_info"]["video_id"] = bad_group
    write_json(test_gt, payload)
    with pytest.raises(ValueError, match="canonical nonempty source video_id"):
        runner.evaluate_reference(
            val_gt, val_pred, test_gt, test_pred, "car",
            freeze_record=frozen_synthetic_record(
                tmp_path, (val_gt, val_pred, test_gt, test_pred),
            ),
        )


@pytest.mark.parametrize("kind", ["protocol", "checkpoint", "split_manifest"])
def test_frozen_artifact_tamper_blocks_before_heldout_outcomes(tmp_path, kind):
    paths = sources(tmp_path)
    frozen = frozen_synthetic_record(tmp_path, paths)
    payload = json.loads(frozen.read_text(encoding="utf-8"))
    artifact = Path(payload[f"{kind}_path"])
    artifact.write_bytes(b"changed-after-synthetic-freeze")
    with pytest.raises(ValueError, match=f"Frozen {kind} artifact hash mismatch"):
        runner.evaluate_reference(
            paths[0], paths[1], tmp_path / "never-read-holdout.json",
            tmp_path / "never-read-predictions.json", "car",
            freeze_record=frozen,
        )


def test_conflicting_source_video_fields_fail_closed(tmp_path):
    val_gt, val_pred, _, _ = sources(tmp_path)
    payload = json.loads(val_gt.read_text(encoding="utf-8"))
    payload["images"][0]["video_id"] = "different-session"
    write_json(val_gt, payload)
    with pytest.raises(ValueError, match="Conflicting source video_id"):
        runner.load_coco(val_gt, val_pred, "car")


def test_direct_api_requires_author_freeze_before_reading_heldout(tmp_path):
    paths = sources(tmp_path)
    with pytest.raises(ValueError, match="author-FROZEN"):
        runner.evaluate_reference(*paths, "car")


def test_cli_validation_only_never_requires_or_reads_holdout(tmp_path):
    val_gt, val_pred, _, _ = sources(tmp_path)
    out = tmp_path / "validation-only.json"
    assert runner.main([
        "--mode", "validation",
        "--validation-annotations", str(val_gt),
        "--validation-predictions", str(val_pred),
        "--output", str(out),
    ]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["status"] == "VALIDATION_CANDIDATE_ONLY"
    assert report["validation_threshold"]["status"] == "CANDIDATE_ONLY"
    assert "holdout_annotations" not in report["input_sha256"]
    assert "holdout_counts" not in report


def test_cli_refuses_test_inputs_in_default_validation_mode(tmp_path):
    val_gt, val_pred, _, _ = sources(tmp_path)
    with pytest.raises(SystemExit) as err:
        runner.main([
            "--validation-annotations", str(val_gt),
            "--validation-predictions", str(val_pred),
            "--holdout-annotations", str(tmp_path / "missing-test-gt.json"),
            "--output", str(tmp_path / "not-created.json"),
        ])
    assert err.value.code == 2
    assert not (tmp_path / "not-created.json").exists()


def test_cli_blocks_holdout_without_author_freeze(tmp_path):
    val_gt, val_pred, _, _ = sources(tmp_path)
    with pytest.raises(SystemExit) as err:
        runner.main([
            "--mode", "holdout",
            "--validation-annotations", str(val_gt),
            "--validation-predictions", str(val_pred),
            "--holdout-annotations", str(tmp_path / "missing-test-gt.json"),
            "--holdout-predictions", str(tmp_path / "missing-test-det.json"),
            "--output", str(tmp_path / "not-created.json"),
        ])
    assert err.value.code == 2


def test_cli_author_not_frozen_does_not_open_holdout(tmp_path):
    val_gt, val_pred, _, _ = sources(tmp_path)
    frozen = tmp_path / "unapproved-freeze.json"
    write_json(frozen, {
        "schema_version": 1, "author_decision": "CONDITIONAL_DESIGN",
        "claim_tier": "A",
    })
    with pytest.raises(SystemExit) as err:
        runner.main([
            "--mode", "holdout",
            "--validation-annotations", str(val_gt),
            "--validation-predictions", str(val_pred),
            "--holdout-annotations", str(tmp_path / "missing-test-gt.json"),
            "--holdout-predictions", str(tmp_path / "missing-test-det.json"),
            "--freeze-record", str(frozen),
            "--output", str(tmp_path / "not-created.json"),
        ])
    assert err.value.code == 1
    assert not (tmp_path / "not-created.json").exists()


def test_cli_synthetic_frozen_record_binds_inputs_and_remains_descriptive(tmp_path):
    val_gt, val_pred, test_gt, test_pred = sources(tmp_path)
    frozen = frozen_synthetic_record(tmp_path, (val_gt, val_pred, test_gt, test_pred))
    out = tmp_path / "test-report.json"
    assert runner.main([
        "--mode", "holdout",
        "--validation-annotations", str(val_gt),
        "--validation-predictions", str(val_pred),
        "--holdout-annotations", str(test_gt),
        "--holdout-predictions", str(test_pred),
        "--freeze-record", str(frozen),
        "--output", str(out),
    ]) == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["status"] == "DESCRIPTIVE_ONLY"
    assert result["physical_sensor_limits_supported"] is False
    assert result["author_freeze_record_sha256"] == runner.digest(frozen)
    assert result["author_freeze_record_self_declared"] is True
    assert result["frozen_protocol_checkpoint_split_hashes_verified"] is True


def test_render_existing_metrics_without_retraining(tmp_path):
    val_gt, val_det, _, _ = sources(tmp_path)
    report, _ = runner.validation_candidate(val_gt, val_det, "car")
    metrics = write_json(tmp_path / "synthetic-metrics.json", report)
    output = tmp_path / "report"
    manifest = render(metrics, output)
    assert manifest["input_sha256"] == sha256(metrics)
    assert manifest["scientific_admission"] is False
    assert manifest["evidence_status"] == "UNVERIFIED_INPUT"
    assert (output / "footprint.csv").read_text().splitlines() == [
        "bin,tp,targets,recall", "small,1,1,1.0", "intermediate,0,0,", "reference,0,0,"
    ]
    assert "AP50_all_points,1.0" in (output / "metrics.csv").read_text()
    svg = (output / "recall.svg").read_text()
    assert "N/A (0/0)" in svg and "UNVERIFIED INPUT" in svg
    assert "Candidate ceiling" in (output / "fp_per_frame.svg").read_text()
    assert "N/A" in (output / "footprint.tex").read_text()
    assert all(sha256(output / name) == digest
               for name, digest in manifest["files_sha256"].items())
    with pytest.raises(ValueError, match="new report directory"):
        render(metrics, output)
    with pytest.raises(ValueError, match="holdout report"):
        render(metrics, tmp_path / "heldout", split="holdout")


def test_render_blocked_validation_has_no_figures(tmp_path):
    val_gt, val_det, _, _ = sources(tmp_path, short_validation=True)
    report, _ = runner.validation_candidate(val_gt, val_det, "car")
    metrics = write_json(tmp_path / "blocked.json", report)
    with pytest.raises(ValueError, match="compatible P01"):
        render(metrics, tmp_path / "report")
    assert not (tmp_path / "report").exists()


def test_render_holdout_over_budget_is_not_a_pass(tmp_path):
    paths = sources(tmp_path)
    pred = json.loads(paths[3].read_text())
    pred.append({"image_id": 400, "category_id": 1,
                 "bbox": [200, 200, 8, 8], "score": 0.9})
    write_json(paths[3], pred)
    result = runner.evaluate_reference(
        *paths, "car", freeze_record=frozen_synthetic_record(tmp_path, paths),
    )
    metrics = write_json(tmp_path / "synthetic-holdout.json", result)
    output = tmp_path / "holdout-report"
    manifest = render(metrics, output, split="holdout")
    assert manifest["split"] == "holdout"
    assert "operating_condition_met,False" in (output / "metrics.csv").read_text()
    assert "apparent_fp_per_frame,1.0" in (output / "metrics.csv").read_text()
    tex = (output / "p01-results.tex").read_text()
    assert "In the held-out split" in tex
    assert "exceeded the candidate ceiling" in tex


def test_results_fragment_links_existing_outputs(tmp_path):
    val_gt, val_det, _, _ = sources(tmp_path)
    report, _ = runner.validation_candidate(val_gt, val_det, "car")
    metrics = write_json(tmp_path / "synthetic-metrics.json", report)
    output = tmp_path / "report"
    manifest = render(metrics, output)
    tex = (output / "p01-results.tex").read_text()
    assert r"\input{footprint.tex}" in tex
    assert r"\input{metrics.tex}" in tex
    assert "AP50 (all-points) & 1.0000" in (output / "metrics.tex").read_text()
    assert manifest["files_sha256"]["metrics.tex"] == sha256(output / "metrics.tex")
    assert "{recall.pdf}" in tex and "{fp_per_frame.pdf}" in tex
    assert "UNVERIFIED INPUT" in tex
    assert manifest["files_sha256"]["p01-results.tex"] == sha256(output / "p01-results.tex")
    (output / "recall.svg").write_text("modified")
    with pytest.raises(ValueError, match="artifact hash mismatch"):
        build_preview(output)
    assert not (output / "p01-preview.pdf").exists()


def test_results_narrative_claims_are_traceable_and_deterministic(tmp_path):
    val_gt, val_det, _, _ = sources(tmp_path)
    report, _ = runner.validation_candidate(val_gt, val_det, "car")
    metrics = write_json(tmp_path / "synthetic-metrics.json", report)
    first, second = tmp_path / "first", tmp_path / "second"
    render(metrics, first)
    render(metrics, second)
    mapping = json.loads((first / "results_claims.json").read_text())
    tex = (first / "p01-results.tex").read_text()
    assert mapping["input_sha256"] == sha256(metrics)
    assert mapping["scientific_admission"] is False
    assert [claim["id"] for claim in mapping["claims"]] == [
        "P01-R01", "P01-R02", "P01-R03", "P01-R04", "P01-R05",
    ]
    for claim in mapping["claims"]:
        assert f"% {claim['id']}\n{claim['text']}" in tex
        for pointer in claim["json_pointers"]:
            value = report
            for key in pointer.split("/")[1:]:
                value = value[key]
    assert "small 1/1 (1.0000)" in tex
    assert "intermediate 0/0 (N/A)" in tex
    assert (first / "results_claims.json").read_bytes() == (
        second / "results_claims.json"
    ).read_bytes()
    (first / "results_claims.json").write_text("{}")
    with pytest.raises(ValueError, match="artifact hash mismatch: results_claims.json"):
        build_preview(first)


@pytest.mark.parametrize("precision", [0.99, True, None])
def test_render_rejects_wrong_precision_before_writing_artifacts(tmp_path, precision):
    val_gt, val_det, _, _ = sources(tmp_path)
    report, _ = runner.validation_candidate(val_gt, val_det, "car")
    ap = report["validation_ap"]
    assert ap["tp"] == 1 and ap["fp"] == 0
    assert ap["precision_at_operating_score"] == 1.0
    ap["precision_at_operating_score"] = precision
    metrics = write_json(tmp_path / "inconsistent.json", report)
    output = tmp_path / "not-created"
    with pytest.raises(ValueError, match="Inconsistent operating-point precision"):
        render(metrics, output)
    assert not output.exists()


def test_render_preserves_undefined_precision_without_detections(tmp_path):
    paths = sources(tmp_path)
    write_json(paths[3], [])
    report = runner.evaluate_reference(
        *paths, "car", freeze_record=frozen_synthetic_record(tmp_path, paths),
    )
    assert report["holdout_ap"]["precision_at_operating_score"] is None
    metrics = write_json(tmp_path / "no-detections.json", report)
    output = tmp_path / "report"
    render(metrics, output, split="holdout")
    assert "Precision & N/A" in (output / "metrics.tex").read_text()
    report["holdout_ap"]["precision_at_operating_score"] = 0.0
    write_json(metrics, report)
    wrong = tmp_path / "not-created"
    with pytest.raises(ValueError, match="precision is undefined"):
        render(metrics, wrong, split="holdout")
    assert not wrong.exists()


def test_render_rejects_an_inconsistent_budget_before_writing_artifacts(tmp_path):
    val_gt, val_det, _, _ = sources(tmp_path)
    report, _ = runner.validation_candidate(val_gt, val_det, "car")
    report["validation_footprint"]["operating_condition_met"] = False
    metrics = write_json(tmp_path / "inconsistent.json", report)
    output = tmp_path / "not-created"
    with pytest.raises(ValueError, match="Inconsistent narrative metrics"):
        render(metrics, output)
    assert not output.exists()


@pytest.mark.skipif(
    not shutil.which("pdflatex") or not shutil.which("inkscape"),
    reason="Optional local LaTeX and SVG conversion toolchain not installed",
)
def test_compile_local_preview_with_synthetic_fixture(tmp_path):
    val_gt, val_det, _, _ = sources(tmp_path)
    report, _ = runner.validation_candidate(val_gt, val_det, "car")
    metrics = write_json(tmp_path / "synthetic-metrics.json", report)
    output = tmp_path / "report"
    render(metrics, output)
    pdf = build_preview(output)
    assert pdf.read_bytes().startswith(b"%PDF-")
    assert (output / "p01-preview.tex").read_text().splitlines()[0] == (
        r"\def\PoneLocalResults{1}"
    )
    evidence = json.loads((output / "preview_manifest.json").read_text())
    assert evidence["scientific_admission"] is False
    assert evidence["report_manifest_sha256"] == sha256(output / "report_manifest.json")
    assert evidence["files_sha256"]["p01-preview.pdf"] == sha256(pdf)
    with pytest.raises(ValueError, match="Preview already exists"):
        build_preview(output)


@pytest.fixture
def preview_report(tmp_path):
    val_gt, val_det, _, _ = sources(tmp_path)
    report, _ = runner.validation_candidate(val_gt, val_det, "car")
    metrics = write_json(tmp_path / "synthetic-metrics.json", report)
    output = tmp_path / "report"
    render(metrics, output)
    return output


@pytest.mark.parametrize("name", ["results_claims.json", "metrics.csv", "footprint.csv"])
@pytest.mark.parametrize("fault", ["missing_entry", "missing_file", "changed_file"])
def test_preview_requires_report_artifacts(preview_report, name, fault):
    path = preview_report / "report_manifest.json"
    manifest = json.loads(path.read_text())
    if fault == "missing_entry":
        del manifest["files_sha256"][name]
        write_json(path, manifest)
    elif fault == "missing_file":
        (preview_report / name).unlink()
    else:
        (preview_report / name).write_text("modified")
    message = "artifact hash mismatch" if fault == "changed_file" else "missing required artifact"
    with pytest.raises(ValueError, match=message):
        build_preview(preview_report)
    assert not (preview_report / "p01-preview.tex").exists()


@pytest.mark.parametrize(("field", "value", "message"), [
    ("input_sha256", "f" * 64, "Inconsistent report claims metadata"),
    ("split", "holdout", "Inconsistent report claims metadata"),
    ("scientific_admission", True, "Inconsistent report claims metadata"),
    ("evidence_status", "VERIFIED", "Inconsistent report claims metadata"),
    ("schema_version", 2, "Inconsistent report claims metadata"),
    ("schema_version", True, "Inconsistent report claims metadata"),
    ("schema_version", 1.0, "Inconsistent report claims metadata"),
    ("claims", [], "Invalid report claims mapping"),
    ("claims", [{}], "Invalid report claims mapping"),
])
def test_preview_rejects_inconsistent_claims_even_with_matching_hash(
    preview_report, field, value, message,
):
    path = preview_report / "results_claims.json"
    mapping = json.loads(path.read_text())
    mapping[field] = value
    write_json(path, mapping)
    manifest_path = preview_report / "report_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["files_sha256"][path.name] = sha256(path)
    write_json(manifest_path, manifest)
    with pytest.raises(ValueError, match=message):
        build_preview(preview_report)
    assert not (preview_report / "p01-preview.tex").exists()


@pytest.mark.parametrize("value", [None, [], "invalid"])
@pytest.mark.parametrize("field", [None, "files_sha256"])
def test_preview_rejects_invalid_manifest_structure(preview_report, field, value):
    path = preview_report / "report_manifest.json"
    manifest = json.loads(path.read_text())
    if field is None:
        manifest = value
        message = "Incompatible local report evidence status"
    else:
        manifest[field] = value
        message = "Invalid report artifact inventory"
    write_json(path, manifest)
    with pytest.raises(ValueError, match=message):
        build_preview(preview_report)
    assert not (preview_report / "p01-preview.tex").exists()


@pytest.mark.parametrize(("field", "value"), [
    ("input_sha256", "z" * 64),
    ("input_sha256", "a" * 63),
    ("schema_version", True),
    ("schema_version", 1.0),
])
def test_preview_rejects_invalid_matching_metadata(preview_report, field, value):
    path = preview_report / "results_claims.json"
    mapping = json.loads(path.read_text())
    mapping[field] = value
    write_json(path, mapping)
    manifest_path = preview_report / "report_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest[field] = value
    manifest["files_sha256"][path.name] = sha256(path)
    write_json(manifest_path, manifest)
    with pytest.raises(ValueError, match="Inconsistent report claims metadata"):
        build_preview(preview_report)
    assert not (preview_report / "p01-preview.tex").exists()
