# Granice bezpieczeństwa

Panel jest narzędziem dla zaufanego użytkownika lokalnego, bez logowania. Serwer wiąże się z `127.0.0.1`; nie należy go wystawiać do sieci ani dodawać zdalnych endpointów bez osobnej analizy modelu zagrożeń.

- `LocalOriginMiddleware` w `main.py` akceptuje dokładny nagłówek `Host` dla wybranego portu i odrzuca obcy `Origin` dla HTTP oraz WebSocket. Dodaje `X-Frame-Options: DENY` i `Content-Security-Policy: frame-ancestors 'none'`.
- `app/files.py:local_file` wymaga pełnej istniejącej ścieżki lokalnej, odrzuca `..` i ścieżki UNC na Windows. `output_directory` analogicznie ogranicza lokalizację wyników. Nie poszerzaj zakresu ścieżek lub protokołów bez uzasadnienia.
- Procesy FFmpeg/FFprobe są uruchamiane argumentami, bez `shell=True`. Probe, wejścia FFmpeg i podglądy ograniczają protokoły do `file,pipe,crypto,data`; concat korzysta z listy tworzonej wewnętrznie. Zachowaj te ograniczenia przy nowych przepływach.
- `app/files.py:publish` nie nadpisuje istniejącego wyniku. Przetwarzanie używa pliku częściowego, a czyszczenie nie obejmuje źródeł ani folderów wynikowych.
- Uploady trafiają do unikalnych podkatalogów `data/uploads`; nazwa przeglądarkowa jest normalizowana. Tokeny podglądu są mapowane do plików dodanych w bieżącym procesie. `data/temp` jest katalogiem roboczym czyszczonym przy starcie; nie umieszczaj tam trwałych danych.
- `app/single_instance.py` blokuje drugą instancję dla tego samego katalogu danych. SQLite przechowuje ścieżki, konfigurację i historię lokalnie.

Sekrety nie są potrzebne aplikacji. Nie zapisuj sekretów, nazw plików użytkownika ani pełnych logów w dokumentacji. Przy zmianach bezpieczeństwa sprawdź testy origin, nieosiągalnego źródła sieciowego, ścieżek i publikacji wyniku w `tests/`.
