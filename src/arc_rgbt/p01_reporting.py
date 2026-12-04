"""Render existing P01 metric reports without matching boxes or tuning scores."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

BINS = (
    ("small", "Small: s < 8 px"),
    ("intermediate", "Intermediate: 8 <= s < 16 px"),
    ("reference", "Reference: s >= 16 px"),
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def display(value: float | None) -> str:
    return "N/A" if value is None else f"{value:.4f}"


def render(metrics_path: Path, output: Path, *, split: str = "validation") -> dict:
    """Export aggregate-only artifacts; input provenance remains unverified."""
    if split not in ("validation", "holdout"):
        raise ValueError("Unsupported reporting split")
    raw = metrics_path.read_bytes()
    report = json.loads(raw)
    if (report.get("schema_version") != 1 or report.get("selected_class") != "car"
            or report.get("scientific_claim") != "dataset_reference_descriptive_only"
            or report.get("validation_threshold", {}).get("status") != "CANDIDATE_ONLY"):
        raise ValueError("No compatible P01 candidate metric report")
    if split == "holdout" and (
        report.get("status") != "DESCRIPTIVE_ONLY"
        or not report.get("author_freeze_record_sha256")
        or report.get("operating_threshold_locked_from") != "validation"
    ):
        raise ValueError("No eligible existing holdout report")
    if split == "validation" and report.get("status") not in (
        "VALIDATION_CANDIDATE_ONLY", "DESCRIPTIVE_ONLY"
    ):
        raise ValueError("Blocked validation cannot produce a performance report")

    footprint = report[f"{split}_footprint"]
    ap = report[f"{split}_ap"]
    counts = report[f"{split}_counts"]
    threshold = report["validation_threshold"]["threshold"]
    if (footprint["group_basis"] != "source_video_proxy"
            or footprint["grid_origin"] != "declared_source_export_unverified"
            or footprint["candidate_percentile_ci_95"] is not None
            or ap["operating_score"] != threshold or ap["iou_threshold"] != 0.5):
        raise ValueError("Incompatible P01 descriptive metric contract")

    for value in (ap["tp"], ap["fp"], ap["fn"], ap["frames"],
                  counts["reference_targets"], counts["images"]):
        if type(value) is not int or value < 0:
            raise ValueError("Invalid metric count")
    for value in (threshold, footprint["candidate_fp_ceiling"], ap["fp_per_frame"]):
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError("Invalid numeric operating point")
    if (ap["frames"] == 0 or threshold > 1
            or ap["fp_per_frame"] != ap["fp"] / ap["frames"]
            or type(footprint["operating_condition_met"]) is not bool):
        raise ValueError("Invalid operating-point report")

    rows = []
    for key, label in BINS:
        item = footprint["per_bin"][key]
        tp, n, recall = item["tp"], item["targets"], item["recall"]
        if (type(tp) is not int or type(n) is not int or not 0 <= tp <= n
                or (recall != tp / n if n else recall is not None)):
            raise ValueError("Inconsistent footprint denominator")
        rows.append((key, label, tp, n, recall))
    if (sum(row[3] for row in rows) != counts["reference_targets"]
            or sum(row[2] for row in rows) != ap["tp"]
            or footprint["fp"] != ap["fp"] or footprint["frames"] != ap["frames"]
            or counts["images"] != ap["frames"] or footprint["fp_per_frame"] != ap["fp_per_frame"]):
        raise ValueError("Inconsistent metric report")

    output = output.resolve()
    root = Path(__file__).resolve().parents[2]
    if output.is_relative_to(root) or output.exists():
        raise ValueError("Use a new report directory outside the repository")
    output.mkdir(parents=True)
    label = f"{split.capitalize()} | descriptive | source COCO labels | UNVERIFIED INPUT"
    with (output / "footprint.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["bin", "tp", "targets", "recall"])
        writer.writerows((key, tp, n, recall) for key, _, tp, n, recall in rows)
    with (output / "metrics.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["metric", "value"])
        writer.writerows([
            ("split", split), ("evidence_status", "UNVERIFIED_INPUT"),
            ("operating_condition_met", footprint["operating_condition_met"]),
            ("threshold", threshold), ("iou", ap["iou_threshold"]),
            ("frames", ap["frames"]), ("targets", counts["reference_targets"]),
            ("tp", ap["tp"]), ("fp", ap["fp"]), ("fn", ap["fn"]),
            ("recall", ap["recall_at_operating_score"]),
            ("precision", ap["precision_at_operating_score"]),
            ("AP50_all_points", ap["per_class_ap"].get("car")),
            ("apparent_fp_per_frame", ap["fp_per_frame"]),
            ("video_proxy_groups", footprint["groups_total"]),
            ("paired_video_proxy_groups", footprint["groups_with_both_bins"]),
            ("uncertainty", "SUPPRESSED_UNVERIFIED_GROUP_INDEPENDENCE"),
        ])

    # Standalone vector figure. No new plotting dependency or metric calculation.
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="760" height="340" '
        'viewBox="0 0 760 340">',
        '<rect width="760" height="340" fill="white"/>',
        '<g font-family="sans-serif" fill="#222" font-size="13">',
        f'<text x="20" y="24">{label}</text>',
        f'<text x="20" y="46">IoU 0.50; score &gt;= {threshold:.6g}; '
        f'apparent FP/frame {ap["fp_per_frame"]:.4f}</text>',
        '<text x="20" y="66">Operating condition met: '
        f'{footprint["operating_condition_met"]}</text>',
    ]
    for tick in range(6):
        x = 245 + tick * 80
        svg.append(f'<path d="M{x} 85 V250" stroke="#ddd"/>')
        svg.append(f'<text x="{x}" y="270" text-anchor="middle">{tick / 5:.1f}</text>')
    for i, (_, name, tp, n, recall) in enumerate(rows):
        y = 105 + i * 55
        name = name.replace("<", "&lt;").replace(">", "&gt;")
        svg.append(f'<text x="20" y="{y + 16}">{name}</text>')
        if recall is not None:
            svg.append(
                f'<rect x="245" y="{y}" width="{400 * recall:.4f}" '
                'height="24" fill="#32679b"/>'
            )
        svg.append(f'<text x="650" y="{y + 16}">{display(recall)} ({tp}/{n})</text>')
    svg.extend([
        '<text x="445" y="292" text-anchor="middle">Recall (matched GT / supplied GT)</text>',
        '<text x="20" y="320">Footprint: COCO export grid; no independent-group intervals.</text>',
        '</g></svg>',
    ])
    (output / "recall.svg").write_text("\n".join(svg) + "\n", encoding="utf-8")
    # Compare the measured false-alert rate with the declared operating budget.
    rate, budget = ap["fp_per_frame"], footprint["candidate_fp_ceiling"]
    scale = max(rate, budget, 0.1)
    fp_svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="760" height="250" '
        'viewBox="0 0 760 250">',
        '<rect width="760" height="250" fill="white"/>',
        '<g font-family="sans-serif" font-size="13" fill="#222">',
        f'<text x="20" y="24">{label}</text>',
        f'<text x="20" y="46">IoU 0.50; score &gt;= {threshold:.6g}; '
        f'{ap["fp"]} unmatched detections / {ap["frames"]} frames</text>',
    ]
    for tick in range(6):
        x = 245 + tick * 80
        fp_svg.append(f'<path d="M{x} 65 V175" stroke="#ddd"/>')
        fp_svg.append(
            f'<text x="{x}" y="195" text-anchor="middle">{scale * tick / 5:.3g}</text>'
        )
    for y, name, value in ((85, "Observed", rate), (135, "Candidate ceiling", budget)):
        fp_svg.extend([
            f'<text x="20" y="{y + 16}">{name}</text>',
            f'<rect x="245" y="{y}" width="{400 * value / scale:.4f}" '
            'height="24" fill="#32679b"/>',
            f'<text x="650" y="{y + 16}">{value:.4f}</text>',
        ])
    fp_svg.extend([
        '<text x="445" y="220" text-anchor="middle">Apparent FP per source frame</text>',
        '<text x="20" y="240">Source-label-relative rate; not a population upper bound.</text>',
        '</g></svg>',
    ])
    (output / "fp_per_frame.svg").write_text("\n".join(fp_svg) + "\n", encoding="utf-8")

    # Directly includable LaTeX table body, using fixed labels and numeric values.
    tex = [
        r"\begin{tabular}{lrrr}", r"\hline",
        r"COCO footprint & TP & GT & Recall \\", r"\hline",
    ]
    tex_labels = (r"$s<8$", r"$8\leq s<16$", r"$s\geq16$")
    for tex_label, (_, _, tp, n, recall) in zip(tex_labels, rows, strict=True):
        tex.append(f"{tex_label} & {tp} & {n} & {display(recall)} " + r"\\")
    tex.extend([r"\hline", r"\end{tabular}"])
    (output / "footprint.tex").write_text(
        f"% {split}; descriptive; UNVERIFIED INPUT; IoU 0.50; score >= {threshold:.6g}\n"
        + "\n".join(tex) + "\n", encoding="utf-8",
    )
    manifest = {
        "schema_version": 1,
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "renderer_sha256": sha256(Path(__file__)),
        "split": split,
        "evidence_status": "UNVERIFIED_INPUT",
        "scientific_admission": False,
        "files_sha256": {name: sha256(output / name) for name in (
            "footprint.csv", "metrics.csv", "recall.svg", "fp_per_frame.svg", "footprint.tex"
        )},
    }
    (output / "report_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=("validation", "holdout"), default="validation")
    args = parser.parse_args()
    try:
        render(args.metrics, args.output_dir, split=args.split)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"P01 reporting FAIL: {exc}\n")


if __name__ == "__main__":
    main()
