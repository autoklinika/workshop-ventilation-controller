# Kopia CM5 na GlobalNAS

CM5 udostępnia strumień przez istniejące wymuszone polecenie SSH. Na serwerze AI usługa użytkownika szyfruje go przez age. Repozytorium zawiera poprawki obu stron. Wymagany jest działający odbiornik Stage K i dotychczasowe uprawnienia SSH.

## Aktualizacja istniejącej instalacji

1. Na serwerze AI wstrzymaj timery ai-platform-wvc-cm5-daily i weekly. Poczekaj na zakończenie usług i sprawdź procesy export.py na CM5.
2. Zachowaj poprzedni skrypt i konfigurację. Na CM5 z Pythonem 3.13 wgraj deploy/cm5/export.py do ~/.local/share/wvc-cm5-backup/export.py z prawami 0600. Interpreter uruchamia skrypt przez istniejące polecenie SSH.
3. Na serwerze AI skopiuj katalog deploy/systemd/ai-platform-wvc-cm5-daily.service.d do ~/.config/systemd/user/ użytkownika harrypotter. Sprawdź lokalizację age-plugin-yubikey i wykonaj systemctl --user daemon-reload.
4. W godzinach pracy uruchom systemctl --user start ai-platform-wvc-cm5-daily.service. Potwierdź nowy identyfikator, COMPLETE, sumy SHA-256 i wynik check --scheduled odbiornika. Po sukcesie sprawdź usługę weekly i wznów oba timery. Sam kod wyjścia 0 poza harmonogramem może oznaczać pominięcie.
5. Test odtworzenia wykonaj w izolacji z YubiKey. Zweryfikuj manifest, sumy wszystkich plików i PRAGMA integrity_check trzech baz. Nie nadpisuj czynnych baz.

## Ograniczenia i wycofanie

Każda baza ma osobną transakcję odczytu. W WAL zapis może trwać w trakcie kopiowania. Limit na bazę wynosi 300 s, a na eksport 1200 s. Blokada flock chroni przed nakładaniem eksportów. Aktywny alarm temperatury NVMe blokuje start, jeśli czujnik jest dostępny. Po przerwaniu sprawdź procesy i niekompletne katalogi przed wznowieniem.

W razie regresji zatrzymaj harmonogram, przywróć zachowane pliki i przeładuj systemd użytkownika. Nie uruchamiaj automatycznie starego eksportera, który może zapętlić kopiowanie.
