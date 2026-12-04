# MSC-RGBT-P01 — Source-annotated LWIR target footprint and detection recall

**Program:** `msc-rgbt` · **area:** `perception` · **kind:** `MANUSCRIPT` · **publication stage:** `PROTOCOL`.

**Version:** 0.4.2, 2026-12-04. **Current scientific state:** `CONDITIONAL_DESIGN / UNFROZEN / G01 BLOCKED`. This is a prospective Tier A draft, not a frozen preregistration or an empirical report.

## Candidate Tier A question

Among source-labelled LWIR car instances, how does localization-qualified detection recall vary across predefined COCO export-grid footprint strata at one validation-selected false-alert operating point?

- **Target:** source COCO `car` category only; no silent class merging.
- **Footprint proxy:** `s = sqrt(width * height)` from COCO `xywh` boxes on the declared export grid.
- **Candidate bins:** small `s < 8 px`; intermediate `8 <= s < 16 px`; reference `s >= 16 px`.
- **Matching:** same-class one-to-one IoU `>= 0.50`.
- **Operating point:** candidate ceiling 0.10 apparent unmatched detections per all source-labelled frames, selected on validation only. The numerical value and selection rule remain unapproved. FP/frame is operationally equivalent to FPPI when each frame is one image; it is an established metric, not a novelty claim.
- **Primary contrast:** equal-weight acquisition-level small-minus-reference recall only if authentic independent acquisition identifiers and paired-bin support are verified. Otherwise report descriptive results only.

## Data and annotation contract

FLIR ADAS v2 is the candidate source, subject to exact dataset-specific rights, accepted terms, release identity, archive hashes, annotation hashes and source-image member coverage. The current manufacturer page describes 9,711 thermal and 9,233 visible training/validation images, 7,498 video frames, 26,442 annotated frames and 520,000 boxes across 15 categories. It specifies Tau 2 640x512, 13 mm f/1.0 optics, 14-bit pre-AGC TIFF and 8-bit AGC JPEG exports. The current P01 baseline uses only 8-bit grayscale JPEG/PNG; it does not ingest TIFF. These provider-level specifications do not authenticate the local archive, its accepted terms or the COCO-to-native coordinate transform.

Every selected target annotation must carry an explicit valid `iscrowd` flag. Missing `iscrowd`, supplied true/invalid crowd or ignore flags, and malformed/nonpositive/out-of-grid boxes block evaluation. The optional `ignore` field is reported as present/absent; absence is not inferred to mean false and remains a source-convention decision. Its source-specific semantics must be documented before real-data admission. Existing source labels are the operational reference, not certified complete ground truth. Reference-negative frames are not certified object-free.

## Literature and novelty boundary

Thermal detection literature already combines size-specific AP and FPPI. RGBT-Tiny and RAPT-Net report scale-specific tiny-object performance, while You et al. (2022) use FPPI and size-specific AP in thermal pedestrian detection. The 8/16-pixel bins and FP/frame metric are therefore not claimed as novel. P01's possible contribution is limited to a source-GT-relative, single-class FLIR ADAS v2 characterization with one validation-selected operating point and explicit source-label denominators. Novelty remains unverified; if independent review finds no distinct empirical contribution, reframe, incorporate into a broader study or stop before submission.

## Split and inference boundary

`video_id` is a grouping proxy, not proof of independent acquisition. Train/validation/test and checkpoint training lineage must be verified against exact hashes. No holdout access is permitted until an artifact-specific author-approved `FROZEN` record binds source, checkpoint, split, threshold and analysis choices.

Without authentic acquisition-level independence and calibrated inference, results remain `DESCRIPTIVE_ONLY`. Tier B claims about native optics, physical sensor limits, angular size or detection range remain blocked.

## Current blockers

- Exact dataset-specific agreement and acceptance evidence.
- Local source archive to image-member/COCO metadata-only reconciliation.
- Authenticated acquisition/session identity and checkpoint training lineage.
- Author-approved artifact-specific protocol freeze and independent methodological review.

No human reannotation or standalone manual dataset-QA workstream is proposed. No artifact-specific FROZEN approval, empirical results, test access or submission are claimed. The existing author-approved CONDITIONAL_DESIGN status is preserved.
