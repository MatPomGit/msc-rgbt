# Runbook msc-rgbt

## Przygotowanie
Sprawdź `git rev-parse HEAD`, `git status --short`, [AGENTS.md](../../AGENTS.md), uprawnienia, protokół i dostępne zasoby. Używaj izolowanego środowiska; wersje zależności zgodnie z [CI](../../.github/workflows/offline-tests.yml). Nie uruchamiaj niezaufanych PR na stałym runnerze.

## Weryfikacja i odtwarzanie
```bash
python -m pip install -e '.[dev]'
python -m pytest -q
python -m ruff check src tests tools
python -m tools.check_docs
```

Eksperymenty E00–E02: używaj konfiguracji i syntetycznych manifestów wskazanych w CI; wyniki zapisuj w nowym katalogu, nie nadpisuj istniejących. Przed pozyskaniem RGB/LWIR potwierdź kalibrację, synchronizację, identyfikację urządzeń i zgodę. Nie utożsamiaj testów syntetycznych z pomiarem fizycznym.

## Diagnostyka i zatrzymanie
Przy FAIL zapisz pierwszy błąd, dokładny SHA, polecenie i wersje narzędzi. Napraw przyczynę i powtórz właściwy test. Zatrzymuj tylko własne procesy, zachowaj wyniki częściowe. Brak danych lub środowiska oznacz NOT_RUN/UNAVAILABLE.

## Odtworzenie i odbiór
Zabezpiecz konfiguracje i wyniki w uprawnionym magazynie; odtwórz poprzedni zweryfikowany SHA w osobnym katalogu i ponownie uruchom kontrole. Nie wykonuj force-push ani automatycznego usuwania danych. W PR zapisz wyniki PASS/FAIL/NOT_RUN oraz blokady. Publikacja i zmiany produkcyjne wymagają odrębnej zgody.
