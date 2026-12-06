# Instrukcje dla agentów

## Projekt i źródła wiedzy

MediaConverter to lokalna aplikacja Windows do konwersji multimediów. Interfejs używa NiceGUI/FastAPI, przetwarzanie wykonują FFmpeg/FFprobe, a ustawienia, profile i kolejka są zapisywane w SQLite.

- Zacznij od tego pliku, a następnie otwórz tylko właściwą część [indeksu dokumentacji AI](docs/ai/INDEX.md).
- Kod jest źródłem prawdy o działaniu. Gdy dokumentacja się z nim nie zgadza, sprawdź implementację i popraw dokumentację.
- `README.md` opisuje instalację i obsługę aplikacji dla użytkownika.

## Zmiany i walidacja

- Ogranicz odczyty do plików związanych z zadaniem. Używaj `rg`, `git grep`, `git diff` i odczytów wybranych fragmentów; pomijaj `.venv`, cache, `data/` oraz pliki wygenerowane.
- Wprowadzaj małe, lokalne zmiany. Sprawdź `git status` i diff przed edycją, a potem `git diff --check`. Nie nadpisuj zmian użytkownika ani innych agentów.
- Projekt wymaga Python 3.12+. Na Windows `install.bat` instaluje wersje z `requirements.lock`; `start.bat` uruchamia aplikację. Projekt nie ma osobnego kroku kompilacji.
- Testy: `.venv\Scripts\python.exe -m pytest -q`. Wymagają FFmpeg i FFprobe w `PATH`; część testów sprzętowych pomija niedostępne enkodery. Uruchom testy adekwatne do zmienionego obszaru.
- Nie ma skonfigurowanego CI, formattera ani lintera. Nie dodawaj narzędzi ani zależności bez potrzeby wynikającej z zadania.

## Bezpieczeństwo i współpraca

- Zachowuj lokalne wiązanie serwera, ochronę nagłówków `Host`/`Origin`, walidację ścieżek, ograniczenia protokołów FFmpeg, uruchamianie procesów bez powłoki i publikowanie wyników bez nadpisywania. Szczegóły: [bezpieczeństwo](docs/ai/SECURITY.md).
- Nie wykonuj destrukcyjnych operacji Git ani nie publikuj zmian zdalnie bez wyraźnego polecenia.
- Przy równoległej pracy używaj osobnych branchy/worktree i uzgodnionego zakresu plików. `app/ui.py`, `app/models.py`, `app/engine.py` i `app/jobs.py` są ze sobą powiązane; unikaj równoczesnej edycji tych samych plików. Zobacz [pracę równoległą](docs/ai/PARALLEL_WORK.md).
- Po istotnym zadaniu oceń, czy odkryte i zweryfikowane informacje trwale ułatwią kolejną pracę. Jeśli tak, zaktualizuj właściwy dokument zwięźle; nie zapisuj historii rozmów, sekretów ani niepotwierdzonych założeń.
