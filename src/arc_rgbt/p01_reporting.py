"""Render existing P01 metric reports without matching boxes or tuning scores."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import shutil
import subprocess
from pathlib import Path

BINS = (
    ("small", "Small: s < 8 px"),
    ("intermediate", "Intermediate: 8 <= s < 16 px"),
    ("reference", "Reference: s >= 16 px"),
)

REPORT_ARTIFACTS = (
    "footprint.csv", "metrics.csv", "recall.svg", "fp_per_frame.svg",
    "footprint.tex", "metrics.tex", "p01-results.tex", "results_claims.json",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def display(value: float | None) -> str:
    return "N/A" if value is None else f"{value:.4f}"


def _narrative(report: dict, split: str, rows: list) -> list[dict]:
    """Bind the sentences shown in Results to exact pointers in the input."""
    ap = report[f"{split}_ap"]
    fp = report[f"{split}_footprint"]
    ap_path, fp_path = f"/{split}_ap", f"/{split}_footprint"
    matched, targets = ap["tp"], report[f"{split}_counts"]["reference_targets"]
    recall = f"{matched}/{targets} ({display(ap['recall_at_operating_score'])})"
    selected = report["validation_threshold"]["threshold"]
    prefix = "In the validation split" if split == "validation" else "In the held-out split"
    bins = "; ".join(
        f"{key} {tp}/{n} ({display(value)})" for key, _, tp, n, value in rows
    )
    rate, budget = ap["fp_per_frame"], fp["candidate_fp_ceiling"]
    comparison = (
        "met the candidate ceiling" if fp["operating_condition_met"]
        else "exceeded the candidate ceiling"
    )
    return [
        {
            "id": "P01-R01",
            "text": f"{prefix}, the validation-selected operating score was {selected:.12g} "
                    f"(IoU 0.50). The report records {ap['frames']} source-labelled frames "
                    f"and {targets} supplied car targets, with source-relative recall {recall}.",
            "json_pointers": ["/validation_threshold/threshold", f"{ap_path}/iou_threshold",
                              f"{ap_path}/frames", f"/{split}_counts/reference_targets",
                              f"{ap_path}/tp", f"{ap_path}/recall_at_operating_score"],
        },
        {
            "id": "P01-R02",
            "text": f"Recall by COCO export-grid footprint was {bins}. "
                    "N/A identifies an empty denominator, not zero recall.",
            "json_pointers": [f"{fp_path}/per_bin/{key}/{field}" for key, *_ in rows
                              for field in ("tp", "targets", "recall")],
        },
        {
            "id": "P01-R03",
            "text": f"The apparent false-alert rate was {rate:.6g} per source frame "
                    f"({ap['fp']}/{ap['frames']}) and {comparison} ({budget:.6g}). "
                    "Unmatched detections are defined relative to supplied labels.",
            "json_pointers": [f"{ap_path}/{key}" for key in ("fp", "frames", "fp_per_frame")]
                             + [f"{fp_path}/candidate_fp_ceiling",
                                f"{fp_path}/operating_condition_met"],
        },
        {
            "id": "P01-R04",
            "text": f"All-points AP50 was {display(ap['per_class_ap'].get('car'))} "
                    "over the available ranked predictions, not at the operating cutoff.",
            "json_pointers": [f"{ap_path}/per_class_ap/car", f"{ap_path}/iou_threshold"],
        },
        {
            "id": "P01-R05",
            "text": f"The report contains {fp['groups_total']} source video-ID proxy groups; "
                    f"{fp['groups_with_both_bins']} contain targets in both extreme bins. "
                    "The proxy identifiers do not establish independent acquisitions; "
                    "no inferential interval or primary acquisition effect is reported.",
            "json_pointers": [f"{fp_path}/{key}" for key in (
                "groups_total", "groups_with_both_bins", "group_basis",
                "candidate_percentile_ci_95",
            )],
        },
    ]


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
                  counts["reference_targets"], counts["images"],
                  footprint["groups_total"], footprint["groups_with_both_bins"]):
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

    if (ap["tp"] + ap["fn"] != counts["reference_targets"]
            or ap["recall_at_operating_score"] != (
                ap["tp"] / counts["reference_targets"] if counts["reference_targets"] else None
            )
            or "car" not in ap["per_class_ap"]
            or footprint["groups_with_both_bins"] > footprint["groups_total"]
            or footprint["operating_condition_met"] != (
                ap["fp_per_frame"] <= footprint["candidate_fp_ceiling"]
            )):
        raise ValueError("Inconsistent narrative metrics")
    precision = ap["precision_at_operating_score"]
    detections = ap["tp"] + ap["fp"]
    if detections:
        if type(precision) not in (int, float) or precision != ap["tp"] / detections:
            raise ValueError("Inconsistent operating-point precision")
    elif precision is not None:
        raise ValueError("Operating-point precision is undefined without detections")
    ap50 = ap["per_class_ap"]["car"]
    if ap50 is not None and (
        type(ap50) not in (int, float) or not math.isfinite(ap50) or not 0 <= ap50 <= 1
    ):
        raise ValueError("Invalid AP50")
    claims = _narrative(report, split, rows)
    input_sha = hashlib.sha256(raw).hexdigest()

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
    metric_rows = [
        ("split", split), ("evidence_status", "UNVERIFIED_INPUT"),
        ("operating_condition_met", footprint["operating_condition_met"]),
        ("threshold", threshold), ("iou", ap["iou_threshold"]),
        ("frames", ap["frames"]), ("targets", counts["reference_targets"]),
        ("tp", ap["tp"]), ("fp", ap["fp"]), ("fn", ap["fn"]),
        ("recall", ap["recall_at_operating_score"]),
        ("precision", precision),
        ("AP50_all_points", ap["per_class_ap"].get("car")),
        ("apparent_fp_per_frame", ap["fp_per_frame"]),
        ("video_proxy_groups", footprint["groups_total"]),
        ("paired_video_proxy_groups", footprint["groups_with_both_bins"]),
        ("uncertainty", "SUPPRESSED_UNVERIFIED_GROUP_INDEPENDENCE"),
    ]
    with (output / "metrics.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["metric", "value"])
        writer.writerows(metric_rows)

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
    numeric_metrics = {
        "threshold": "Operating score",
        "iou": "IoU",
        "frames": "Source frames",
        "targets": "Source targets",
        "tp": "Matched targets (TP)",
        "fp": "Unmatched detections (FP)",
        "fn": "Unmatched targets (FN)",
        "recall": "Recall",
        "precision": "Precision",
        "AP50_all_points": "AP50 (all-points)",
        "apparent_fp_per_frame": "Apparent FP/frame",
        "video_proxy_groups": "Video proxy groups",
        "paired_video_proxy_groups": "Paired video proxy groups",
    }
    metric_tex = [r"\begin{tabular}{lr}", r"\hline", r"Metric & Value \\", r"\hline"]
    for key, value in metric_rows:
        if key not in numeric_metrics:
            continue
        if value is not None and (
            type(value) not in (int, float) or not math.isfinite(value) or value < 0
        ):
            raise ValueError("Invalid numeric metric for LaTeX table")
        formatted = str(value) if type(value) is int else display(value)
        metric_tex.append(f"{numeric_metrics[key]} & {formatted} " + r"\\")
    metric_tex.extend([r"\hline", r"\end{tabular}"])
    (output / "metrics.tex").write_text(
        "\n".join(metric_tex) + "\n", encoding="utf-8",
    )
    # Reuse the already generated table and plots; no additional metrics.
    results = [
        r"\subsection{Local descriptive detector report}",
        r"\noindent\textbf{UNVERIFIED INPUT: local working preview only.}",
        f"Split: {split}. The supplied metric file is not independent evidence "
        "of legal admission or model provenance. No scientific GO is inferred.",
        *[line for claim in claims for line in (f"% {claim['id']}", claim["text"], "")],
        r"\begin{table}[htbp]\centering",
        r"\caption{Aggregate detector metrics relative to supplied COCO labels.}",
        r"\label{tab:p01-local-metrics}",
        r"\input{metrics.tex}",
        r"\end{table}",
        r"\begin{table}[htbp]\centering",
        r"\caption{Source-COCO-relative recall by export-grid footprint.}",
        r"\label{tab:p01-local-footprint}",
        r"\input{footprint.tex}",
        r"\end{table}",
        r"\begin{figure}[htbp]\centering",
        r"\includegraphics[width=\linewidth]{recall.pdf}",
        r"\caption{Recall at the validation-selected operating score.}",
        r"\label{fig:p01-local-recall}",
        r"\end{figure}",
        r"\begin{figure}[htbp]\centering",
        r"\includegraphics[width=\linewidth]{fp_per_frame.pdf}",
        r"\caption{Apparent false positives per source frame and candidate ceiling.}",
        r"\label{fig:p01-local-fp}",
        r"\end{figure}",
        r"\par\noindent Metric input SHA-256: \texttt{"
        + r"\allowbreak ".join(
            input_sha[i:i + 16] for i in range(0, 64, 16)
        ) + "}.",
    ]
    (output / "p01-results.tex").write_text(
        "\n".join(results) + "\n", encoding="utf-8",
    )
    metadata = {
        "schema_version": 1,
        "input_sha256": input_sha,
        "split": split,
        "evidence_status": "UNVERIFIED_INPUT",
        "scientific_admission": False,
    }
    (output / "results_claims.json").write_text(
        json.dumps({**metadata, "claims": claims}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    manifest = {
        **metadata,
        "renderer_sha256": sha256(Path(__file__)),
        "files_sha256": {name: sha256(output / name) for name in REPORT_ARTIFACTS},
    }
    (output / "report_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8",
    )
    return manifest


def build_preview(output: Path) -> Path:
    """Compile a local draft from fresh renderer output; never modify the checkout."""
    output = output.resolve()
    root = Path(__file__).resolve().parents[2]
    if output.is_relative_to(root):
        raise ValueError("Preview must stay outside the repository")
    manifest = json.loads((output / "report_manifest.json").read_text(encoding="utf-8"))
    if (not isinstance(manifest, dict)
            or manifest.get("evidence_status") != "UNVERIFIED_INPUT"
            or manifest.get("scientific_admission") is not False):
        raise ValueError("Incompatible local report evidence status")
    files = manifest.get("files_sha256")
    if not isinstance(files, dict):
        raise ValueError("Invalid report artifact inventory")
    for name in REPORT_ARTIFACTS:
        path = output / name
        if name not in files or not path.is_file():
            raise ValueError("Report manifest missing required artifact: " + name)
        if sha256(path) != files[name]:
            raise ValueError("Report artifact hash mismatch: " + name)
    mapping = json.loads((output / "results_claims.json").read_text(encoding="utf-8"))
    digest = manifest.get("input_sha256")
    if (not isinstance(mapping, dict)
            or type(manifest.get("schema_version")) is not int
            or manifest["schema_version"] != 1
            or type(mapping.get("schema_version")) is not int
            or manifest.get("split") not in ("validation", "holdout")
            or not isinstance(digest, str) or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)
            or mapping.get("scientific_admission") is not False
            or any(mapping.get(key) != manifest[key] for key in (
                "schema_version", "input_sha256", "split", "evidence_status"
            ))):
        raise ValueError("Inconsistent report claims metadata")
    claims = mapping.get("claims")
    if not isinstance(claims, list) or not claims or not all(
        isinstance(claim, dict)
        and all(isinstance(claim.get(key), str) and claim[key].strip()
                for key in ("id", "text"))
        and isinstance(claim.get("json_pointers"), list)
        and claim["json_pointers"]
        and all(isinstance(pointer, str) and pointer.startswith("/")
                for pointer in claim["json_pointers"])
        for claim in claims
    ):
        raise ValueError("Invalid report claims mapping")
    latex = shutil.which("pdflatex")
    converter = shutil.which("inkscape")
    if latex is None or converter is None:
        raise ValueError("Local manuscript preview requires pdflatex and inkscape")
    names = ("main.tex", "p01-preview.tex", "p01-preview.pdf", "recall.pdf",
             "fp_per_frame.pdf", "preview_manifest.json")
    if any((output / name).exists() for name in names):
        raise ValueError("Preview already exists; preserve the immutable report")
    source = root / "manuscripts/MSC-RGBT-P01/main.tex"
    shutil.copyfile(source, output / "main.tex")
    (output / "p01-preview.tex").write_text(
        r"\def\PoneLocalResults{1}" + "\n" + r"\input{main.tex}" + "\n",
        encoding="utf-8",
    )
    for name in ("recall", "fp_per_frame"):
        subprocess.run(
            [converter, f"{name}.svg", f"--export-filename={name}.pdf"],
            cwd=output, check=True, timeout=60,
        )
    for _ in range(2):
        subprocess.run(
            [latex, "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode",
             "p01-preview.tex"],
            cwd=output, check=True, timeout=120,
        )
    pdf = output / "p01-preview.pdf"
    evidence = {
        "schema_version": 1,
        "evidence_status": "UNVERIFIED_INPUT",
        "scientific_admission": False,
        "report_manifest_sha256": sha256(output / "report_manifest.json"),
        "files_sha256": {name: sha256(output / name) for name in names[:-1]},
    }
    (output / "preview_manifest.json").write_text(
        json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8",
    )
    return pdf


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=("validation", "holdout"), default="validation")
    parser.add_argument("--manuscript-preview", action="store_true")
    args = parser.parse_args()
    try:
        render(args.metrics, args.output_dir, split=args.split)
        if args.manuscript_preview:
            build_preview(args.output_dir)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"P01 reporting FAIL: {exc}\n")


if __name__ == "__main__":
    main()
