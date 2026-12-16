# Bezpośrednia kopia WVC z CM5 na NAS

CM5 tworzy lokalne migawki SQLite i plików konfiguracji, następnie przesyła strumień gzip do age. Na udział WVC trafiają zaszyfrowane archiwum, jawny manifest z metadanymi plików, suma i znacznik COMPLETE. Ogranicz dostęp do udziału. Kopia obejmuje stan aplikacji, nie obraz systemu. Dane dostępowe NAS oraz klucz do odtworzenia zabezpiecz osobno.

## Konfiguracja odtworzeniowa

Pliki w deploy/cm5 odpowiadają instalacji na koncie operatora. Przed instalacją zweryfikuj ścieżki w export.py i dostęp do danych. Wymagane są Python 3.11+, cifs-utils, systemd z linger dla operatora, działający kalendarz Autostart i narzędzia age.

1. W prywatnej kopii mnt-WVC.mount.in zastąp @NAS_HOST@, @NAS_IP@, @UID@ i @GID@. Umieść wynik jako mnt-WVC.mount wraz z mnt-WVC.automount w /etc/systemd/system. Plik /etc/wvc-backup/globalnas.credentials należy do root z trybem 0600. Użyj dedykowanego konta SMB. Po daemon-reload aktywuj mnt-WVC.automount. Sprawdź źródło CIFS. Bezczynność przez 5 minut zwalnia montowanie.
2. W ~/.local/share/wvc-cm5-backup (0700) umieść export.py oraz direct.py. W b2/bin umieść age i age-plugin-yubikey, w b2/recipients.txt zweryfikowany publiczny adres odbiorcy. W lokalnym direct.py zastąp @NAS_HOST@ tą samą nazwą oraz @RECIPIENT_SHA256@ zatwierdzonym skrótem SHA-256 pliku odbiorcy. Nie przechowuj PIN ani prywatnych danych w repozytorium.
3. Z tego katalogu wykonaj kolejno python3 -IB direct.py plan, pilot oraz check, podając jeden tryb na wywołanie. Pilot zapisuje pełną kopię. Przed przełączeniem wykonaj próbę odtworzenia.
4. Umieść wvc-nas.service i wvc-nas.timer w ~/.config/systemd/user. Uruchom systemctl --user daemon-reload oraz systemctl --user enable --now wvc-nas.timer. Sprawdź systemctl --user status wvc-nas.service i journalctl _SYSTEMD_USER_UNIT=wvc-nas.service. Pusty słownik created oznacza weryfikację istniejącej kopii bez duplikatu.
5. Dopiero po odbiorze wyłącz po stronie AI timery użytkownika ai-platform-wvc-cm5-daily i ai-platform-wvc-cm5-weekly oraz dedykowany wpis ExecStartPost WVC monitora. Zachowaj archiwa i sam monitoring Stage K. Powrót wymaga wyłączenia timera CM5, przywrócenia wpisu monitora, przeładowania menedżera użytkownika i ponownego włączenia obu starych timerów.

## Harmonogram i nadzór

Timer sprawdza kalendarz o 12.00 oraz 4 minuty po starcie menedżera użytkownika. Przy krótkim dniu pracy plan przewiduje kopię od otwarcia. Ostatnie 5 minut jest wyłączone. Dla niestandardowych godzin upewnij się, że któraś z tych pobudek mieści się w oknie. Ostatniego dnia pracy tygodnia powstaje również osobna kopia zaszyfrowanego pliku dziennego. Retencja wynosi 30 dziennych i 12 tygodniowych. Alarm temperatury NVMe blokuje eksport. Błędy trafiają lokalnie do journal, systemd ponawia próbę po 10 minutach, maksymalnie trzy starty w ciągu 3 godzin. Brak powiadomienia HMI.

## Próba odtworzenia

Wybierz gotowy zestaw z cm5-state/daily lub weekly. Sprawdź manifest.sha256 i ciphertext_sha256. Na oddzielnym stanowisku z YubiKey odszyfruj archiwum age w prywatnym katalogu tmpfs, sprawdź plaintext_sha256. Porównaj komplet, rozmiary i SHA-256 plików z manifestem wewnętrznym, odrzuć duplikaty oraz dowiązania. Dla kopii telemetry, alerts i automation wykonaj PRAGMA integrity_check w trybie tylko do odczytu. Każdy wynik musi być ok. Usuń dane jawne po teście. Nie nadpisuj działających baz.
