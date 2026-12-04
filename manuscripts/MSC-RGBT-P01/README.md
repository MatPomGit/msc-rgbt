# MSC-RGBT-P01: Źródłowo anotowany footprint LWIR i recall detekcji

**Tytuł roboczy EN:** *Source-Annotated LWIR Target Footprint and Localization-Qualified Detection Recall at a Validation-Locked False-Alert Operating Point*.

**Wersja:** 0.4.3, 2026-12-04. **Status naukowy:** `CONDITIONAL_DESIGN / UNFROZEN / G01 BLOCKED`. Dokument opisuje prospektywny projekt Tier A względem istniejących etykiet COCO. Nie jest zamrożoną prerejestracją ani raportem empirycznym.

[Źródło roboczego manuskryptu LaTeX](main.tex) zawiera aktualny zakres Tier A, ograniczenia i bibliografię. [Opis badania](study.md), [metadane](paper.json) i [historia zmian](CHANGELOG.md) są zsynchronizowane z tym zakresem. Kanoniczny protokół i decyzja autora pozostają w [P01 protocol](../../publications/P01/protocol/README.md) w tym repozytorium.

**Granica interpretacji:** ani FPPI, ani stratyfikacja według rozmiaru nie są deklarowane jako nowe metryki. RAPT-Net i wcześniejsze prace termiczne stosują już analogiczne miary. Rozmiar bbox jest mierzony na zadeklarowanej siatce eksportu COCO, a nie na zweryfikowanej natywnej płaszczyźnie sensora. Tier B, czyli fizyczne ograniczenia optyczne, pozostaje zablokowany. Prawa do lokalnego wydania FLIR ADAS v2, identyfikacja akwizycji i zamrożenie konkretnego artefaktu pozostają nierozstrzygnięte. Historyczny audyt lokalny raportuje pełny CRC archiwum, który odczytał wpisy ZIP na poziomie bajtów; holdout pozostaje analitycznie niewykorzystany, ale nie można twierdzić, że archiwum było dosłownie nietknięte. Implementowany pipeline obejmuje wyłącznie 8-bitowe obrazy JPEG/PNG, nie 14-bitowe TIFF. Nie przedstawiono wyników detekcji, dostępu do holdoutu ani zgody na zgłoszenie publikacji.
