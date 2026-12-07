# P01 verified evidence index

No results committed. Link externally archived immutable reproductions with labels (simulated / host reference / physical measurement), dataset versions, code commits and checksums. Never fabricate or overwrite measurements.

## P01 Sensors claim-to-evidence matrix (v0.4.6, #61)

This index distinguishes a supported method, a historical source observation
and a detector finding. Local renderer outputs are unverified as scientific
evidence. Keep them outside Git until the applicable release decision.

| Claim or manuscript location | Evidence and lookup | Status / permitted interpretation |
| --- | --- | --- |
| Source and sensor specification; Methods | [Teledyne FLIR dataset page](https://oem.flir.com/solutions/automotive/adas-dataset-form/), [protocol](../protocol/README.md) | Provider specification. It establishes neither the identity or permitted use of the local export nor a map to native pixels. |
| Source-label composition; Results historical census | [#55](https://github.com/MatPomGit/msc-rgbt/issues/55), [inventory and derivation](../manuscript.md#descriptive-partition-composition-pre-detector) | Historical train/validation label counts; neither an admitted denominator nor detector performance. The candidate maximum of 114 unmatched detections assumes all 1,144 validation frames are eligible. |
| Integrity check and analytically unused holdout; Methods | [Historical integrity-scan disclosure](../protocol/README.md), [study record](../../../manuscripts/MSC-RGBT-P01/study.md#historical-local-preflight-operator-reported-not-admission-evidence) | Historical CRC traversal read ZIP members for integrity. No reported test-annotation analysis or detector inference. |
| Export-grid footprint, matching, candidate budget and lock; Methods | [Protocol](../protocol/README.md), [metric implementation](../../../src/arc_rgbt/p01_metrics.py), [candidate evaluator](../analyses/run_coco_reference.py) | Implemented candidate method; numerical protocol remains unfrozen. |
| Operating score, counts and overall recall; local Results `P01-R01` | `/validation_threshold/threshold`, split-specific AP and denominator records | Descriptive and source-label-relative; validation and holdout are labelled separately. |
| Per-bin recall; `P01-R02` | Split-specific footprint `per_bin`; matched and supplied target counts | Empty bin is N/A; a populated bin with no matches is zero recall. |
| Apparent FP/frame and operating-condition failure; `P01-R03` | Split-specific AP `fp`, `frames` and `fp_per_frame`; footprint ceiling and condition flag | A budget exceedance remains in Results. It does not trigger retuning or imply a population error bound. |
| All-points AP50; `P01-R04` | Split-specific AP `per_class_ap/car` | Ranking summary over available scores, not a thresholded metric or COCO mAP. |
| Proxy groups and absence of inference; `P01-R05` | Split-specific footprint group counts, basis and suppressed interval | Video IDs are proxies; no confirmatory acquisition effect or physical Tier B claim. |
| Novelty and literature comparison; Related work | [P01 prospectus and overlap matrix](../README.md), [scope review #52](https://github.com/MatPomGit/msc-rgbt/issues/52), [RGBT-Tiny author record](https://arxiv.org/abs/2406.14482) | A narrow source-relative benchmark remains a candidate contribution; no new metric or new scale-stratification method is claimed. |
| Actual validation and holdout detector outcomes; Results | [Result lineage and inferential gate #60](https://github.com/MatPomGit/msc-rgbt/issues/60) | No admitted immutable detector report is indexed here. Do not copy fixture or preview values into the public manuscript. |

For a local preview, the renderer writes the exact sentences shown in Results and the input
JSON Pointers to `results_claims.json`. Its input digest must match
`report_manifest.json`; the manifest also hashes the claims file, renderer,
tables, plots and LaTeX fragment. Resolve the pointers against that exact metric
JSON. The exporter checks operating-point precision against TP / (TP + FP)
before writing artifacts. It reports N/A when there are no detections. The source and implementation digests in the metric JSON remain work
products of the evaluator, not proof of data admission or scientific approval.
The code path is tested with synthetic fixtures only. See the [runbook](../../../docs/runbook.md).
