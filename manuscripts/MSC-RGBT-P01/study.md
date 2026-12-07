# MSC-RGBT-P01 — Source-annotated LWIR target footprint and detection recall

**Program:** `msc-rgbt` · **area:** `perception` · **kind:** `MANUSCRIPT` · **publication stage:** `PROTOCOL`.

**Version:** 0.4.6, 2026-12-07. **Current scientific state:** `CONDITIONAL_DESIGN / UNFROZEN / G01 BLOCKED`. This is a prospective Tier A draft, not a frozen preregistration or an empirical report.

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

## Historical local preflight (operator-reported; not admission evidence)

A local report created 2026-11-06, tool v2.0.0, is retained in the user's Library as `p01_flir_audit_v2.json` (SHA-256 `277475abaca08f634c09a1268593a38a28836f15caa0810c3556fd042319bde9`). It records 12 archive parts (11,865,443,849 bytes; 46,447 members), but `part_sha256` is null and owner-hash comparison is false. Rights, native-grid, exhaustive-annotation and acquisition-independence flags are all false; each COCO split declares zero licence entries.

The report's operator-reported train inventory is 10,742 frames, 175,040 COCO annotations and 176,063 source-index annotations (difference 1,023). It records 73,623 car boxes: 7,703 small, 17,753 intermediate and 48,167 reference; 122 source-video proxy groups contain both small and reference cars. The validation inventory is 1,144 frames, 16,696 COCO annotations and 16,786 source-index annotations (difference 90). It records 7,133 car boxes: 491 small, 1,698 intermediate and 4,944 reference; 17 source-video proxy groups contain both bins. The report lists no shared `video_id` between train and validation, but these IDs are not verified independent acquisitions. QA status is missing for 1,992 train frames and 183 validation frames; only 831 train and 96 validation car-negative candidates are marked approved and non-flagged. These counts are historical feasibility evidence only, not a release-pinned denominator or empirical result.

The same report says `test_split_annotations_inspected=false` and `full_zip_crc=PASS`. Its implementation calls `ZipFile.testzip()` for the full CRC check, traversing ZIP entries. Consequently, any held-out archive members present were read at byte level for integrity, although test annotation JSON was not parsed and no detector inference was performed. Do not describe the archive as literally unopened. The report also sampled six train/validation TIFF headers at 640×512 and 16 bits per sample; this does not authenticate the complete image set or original-to-COCO transform.

## Current blockers

- Exact dataset-specific agreement and acceptance evidence.
- Local source archive to image-member/COCO metadata-only reconciliation.
- Authenticated acquisition/session identity and checkpoint training lineage.
- Author-approved artifact-specific protocol freeze and independent methodological review.

No human reannotation or standalone manual dataset-QA workstream is proposed. No artifact-specific FROZEN approval, empirical results, test annotation parsing, test inference or submission are claimed. A historical full-archive CRC pass traversed ZIP members for integrity, so the holdout is analytically unused but not literally byte-level unopened. The existing author-approved CONDITIONAL_DESIGN status is preserved.
