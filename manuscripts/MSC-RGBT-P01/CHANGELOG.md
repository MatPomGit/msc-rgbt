# Historia zmian MSC-RGBT-P01

## 2026-11-29: punkt odniesienia dokumentacji

Założono rejestr zmian zgodny ze standardem ARC 1.0.0. Dotychczasowy stan źródeł: [migawka Git](https://github.com/MatPomGit/arc-robo/tree/114a15ef69e05319482a9cc3071e71e7ab95a3e6/manuscripts/MSC-RGBT-P01). Wcześniejsza historia pozostaje dostępna w Git. Nie zmieniono wersji manuskryptu, hipotez, planu analizy, wyników ani statusu publikacji.


## 2026-12-04: Tier A scope alignment (0.4.0)

Replaced the stale native-physical RGB/LWIR framing with the current prospective Tier A source-GT-relative LWIR design. Added the validation-locked false-alert operating point, export-grid footprint strata, explicit COCO annotation conventions, source-video proxy limitations, and the current data-rights / G01 / author-freeze blockers. Added the 2026 TCLNet FLIR_2 study to the related-work discussion with a non-comparability caveat. No empirical results, source admission, protocol freeze or author approval were added.


## 2026-12-04: related-work and novelty correction (0.4.1)

Added You et al. (2022) as a thermal-detection precedent for FPPI and size-specific AP; expanded the RGBT-Tiny/RAPT-Net comparison to identify prior scale-specific target bins; corrected the RGBT-Tiny author list against the arXiv record. Reframed P01 as a potentially incremental, FLIR ADAS v2-specific source-GT-relative benchmark, not a new metric or scale-binning method. No scientific state, protocol freeze, data admission or empirical result changed.


## 2026-12-04: official FLIR format boundary (0.4.2)

Added the current Teledyne FLIR public specifications for total annotations, still/video counts, Tau 2 model geometry and available TIFF/JPEG representations. Clarified that the implemented P01 baseline consumes only 8-bit grayscale JPEG/PNG and that provider-level specifications do not authenticate the local archive or coordinate transform. No data admission, rights decision, physical claim or empirical result changed.


## 2026-12-04: historical preflight and holdout-access correction (0.4.3)

Recorded the existing 2026-11-06 operator preflight as non-admission feasibility evidence, including its missing owner-hash, rights and acquisition verification. Disclosed that the historical full ZIP CRC pass used `ZipFile.testzip()` and traversed archive entries, so the holdout is analytically unused but not literally byte-level unopened. No test annotations were parsed and no detector inference was performed. No scientific state or data admission changed.

## 2026-12-04: 0.4.4

Integrated historical operator-reported source-composition counts and derived footprint percentages into the LaTeX draft. Explicitly distinguished historical feasibility from the current eligible denominator and detector results. Recorded the conditional integer FP budget. No new archive or test access.

## 2026-12-04: 0.4.5

Added opt-in local Results linkage to the existing renderer's table and vector figures. The canonical manuscript compiles without results; local previews retain the unverified/descriptive label and do not change the scientific state.

## 2026-12-07: 0.4.6

Consolidated both Tier A manuscript branches. Preserved historical CRC disclosure,
annotation denominators and the opt-in Results preview. The existing reporting
step now generates prose and an input-pointer claims map from the same metrics
as its tables and plots. No detector execution, data admission or protocol
freeze changed.
