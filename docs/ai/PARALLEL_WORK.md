# Praca równoległa

Stosuj osobne worktree dla niezależnych zadań, żeby każdy agent pracował na własnym branchu i katalogu. Zanim utworzysz worktree, sprawdź `git status` i `git worktree list`; nie przenoś ani nie resetuj istniejących zmian. Worktree bazuj na uzgodnionym, aktualnym commicie i używaj osobnych nazw branchy.

Przykład w PowerShell (z katalogu repozytorium; ścieżka docelowa musi być wolna):

```powershell
git worktree add ..\WebUI-MediaConverter-task -b task/krotki-opis main
Set-Location ..\WebUI-MediaConverter-task
```

Przed usunięciem worktree upewnij się, że jego zmiany zostały zintegrowane lub zachowane. Nie używaj `git reset --hard`, `git clean` ani wymuszonego usuwania jako sposobu integracji.

## Podział i integracja

- Ustal właściciela plików przed rozpoczęciem. Nie przydzielaj dwóm osobom równoczesnej edycji tego samego pliku.
- `app/ui.py` jest dużym, często współdzielonym punktem zmian. `models.py`, `engine.py` i `jobs.py` tworzą ścisły przepływ, więc zmiany ich kontraktów wymagają wspólnej koordynacji i walidacji.
- `tests/test_ui.py` i `tests/test_core.py` są rozbudowane; rozdzielaj zmiany testów według funkcji lub zadaj jednemu agentowi integrację testów. Dokumentację aktualizuj małymi, tematycznymi diffami.
- Dziel zadania po kontraktach: model opcji, budowanie komendy, wykonanie kolejki, persystencja, UI, pliki/bezpieczeństwo. Przy zmianie publicznego przepływu opisz oczekiwane wejście i wynik przed równoległą implementacją.
- Integrator sprawdza każdy branch i diff, rozwiązuje konflikty jawnie, uruchamia testy odpowiadające łącznemu zakresowi i dopiero potem scala. Repo nie ma CI, które wykona tę walidację automatycznie.
