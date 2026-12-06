# Mapa repozytorium i architektura

## Przepływ aplikacji

`main.py` tworzy katalog danych (`MEDIACONVERTER_DATA_DIR` lub `data/`), blokadę pojedynczej instancji, `Store` i `JobManager`, a następnie uruchamia NiceGUI na `127.0.0.1`. Przy starcie kolejka wznawia się przez oznaczenie poprzednich aktywnych zadań jako przerwanych; test enkoderów sprzętowych działa w tle.

Główna ścieżka konwersji:

1. `app/ui.py` buduje widoki, waliduje wejścia formularza przez `ConversionSpec` i przekazuje zlecenia do managera.
2. `app/jobs.py` sprawdza pliki przez FFprobe, planuje ograniczoną liczbę procesów, uruchamia FFmpeg i zapisuje stan kolejki.
3. `app/engine.py` składa argumenty FFmpeg z walidowanego modelu, metadanych i możliwości enkoderów.
4. `app/files.py` waliduje lokalne ścieżki i publikuje gotowe wyniki bez nadpisywania istniejących plików.
5. `app/store.py` zapisuje ustawienia, profile i zadania w SQLite.

Przepływ modułów: `ui → jobs → (engine, media, files, store)`, `engine → (models, media, files)`, `media → files`, `store → models`. `main.py` łączy warstwę aplikacji i serwera.

## Katalogi i odpowiedzialności

- `main.py` — punkt wejścia, argumenty CLI, start/shutdown i middleware lokalnego pochodzenia.
- `app/models.py` — Pydantic `ConversionSpec` i `AppSettings`, walidacja opcji oraz mapy formatów i kodeków.
- `app/engine.py` — wybór enkodera, zgodność łączenia, filtry i budowanie polecenia FFmpeg.
- `app/jobs.py` — kolejka async, procesy, postęp, anulowanie, ponawianie i sprzątanie danych roboczych.
- `app/media.py` — lokalizacja narzędzi, FFprobe, możliwości enkoderów i wykrywanie sprzętu.
- `app/files.py` — ścieżki, nazwy wyników i bezpieczna publikacja pliku.
- `app/store.py` — SQLite; `app/single_instance.py` — blokada procesu; `app/dialogs.py` — windowsowy wybór plików.
- `app/ui.py` i `assets/app.css` — interfejs. `Interface.navigate` przełącza dashboard, edytory, kolejkę, historię i ustawienia. `ui.py` jest dużym modułem (około 58 KB); przed zmianą znajdź właściwą metodę, zamiast wczytywać go wielokrotnie w całości.
- `tests/` — testy logiki, UI i okna dialogowego. `data/` — lokalna baza i pliki użytkownika; nie analizuj ani nie śledź tych danych.
- `requirements.txt` zawiera zależności uruchomieniowe, a `requirements.lock` dokładne wersje używane również przez testy. `install.bat`, `start.bat` i `update.bat` obsługują instalację i uruchomienie na Windows.

Brak osobnego pakietu domenowego/API zewnętrznego, usługi chmurowej, systemu migracji bazy, pipeline'u CI i procesu budowania artefaktu. Zależności aplikacji to głównie NiceGUI/FastAPI, Pydantic i psutil; SQLite pochodzi ze standardowej biblioteki.
