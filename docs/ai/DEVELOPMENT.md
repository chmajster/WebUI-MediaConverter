# Rozwój i walidacja

## Środowisko i polecenia

- Cel: Windows 10/11, Python 3.12+ oraz FFmpeg i FFprobe z tej samej dystrybucji.
- Instalacja: `install.bat`; uruchomienie: `start.bat`. Ręcznie: `.venv\Scripts\python.exe main.py`. Parametry CLI opisuje `README.md`.
- Aktualizacja zależności: `update.bat` instaluje ponownie przypięte pakiety z `requirements.lock`; nie aktualizuje kodu ani FFmpeg.
- Testy: `.venv\Scripts\python.exe -m pytest -q`. Fixture'y generują krótkie pliki przez FFmpeg. `tests/test_core.py` obejmuje walidację, polecenia, kolejkę, konwersje i pliki; `tests/test_ui.py` integruje serwer/UI; `tests/test_dialogs.py` jest przeznaczony dla Windows.
- Testy urządzeń GPU zależą od sprzętu i sterowników. Testy wymagające FFmpeg/FFprobe pomijają się, jeśli narzędzi brakuje w `PATH`.

Nie ma skryptu kompilacji, CI, konfiguracji formattera/lintera, hooków pre-commit ani automatycznej walidacji dokumentacji. Nie deklaruj poprawy szybkości, jakości ani pokrycia bez pomiaru. Przed zmianą zależności sprawdź oba pliki wymagań i testy; nie wprowadzaj nowej infrastruktury dla samej automatyzacji.

## Sposób pracy

- Używaj `rg`/`git grep` do znalezienia symbolu, a potem odczytaj tylko potrzebny fragment. `git diff --check` sprawdza białe znaki w zmianach.
- Zachowuj istniejący styl pliku (Python: wcięcia 4 spacje; w kodzie dominuje prosta składnia i pojedyncze cudzysłowy). Nie formatuj hurtowo.
- Zmiany modelu opcji zwykle wymagają sprawdzenia `app/models.py`, formularza w `app/ui.py`, budowania komend w `app/engine.py` oraz testów. Wybierz testy adekwatne do wpływu; pełny zestaw wykonuj przy szerokim przepływie lub przed wydaniem.
- Nie dopisuj do pamięci projektu pełnych logów, danych użytkownika ani treści sesji. Zapisuj jedynie wnioski, które zostały potwierdzone w kodzie lub poleceniem.
