# WVC Standalone — ROADMAP V1.0

16 grudnia 2026 • Plan i audyt S1 • Bez zmian w działających usługach

## Cel i zakres

CM5 samodzielnie steruje wentylacją, zapisuje historię w SQLite i wykonuje szyfrowane kopie na wydzielonym udziale NAS. HMI, WebGUI, Home Assistant, pogoda, harmonogram, progi, alarmy urządzeń i algorytmy AUTO pozostają bez zmian. Zachowujemy dotychczasowe dane historyczne w osobnym archiwum. Po przełączeniu szczegółowe próbki 5 s pozostają na CM5 przez 7 dni. Starszą historię reprezentują agregaty i zachowane kopie.

## S1 — wynik audytu odczytowego

- Telemetria wysyła próbki do AI Bridge. Analiza cykliczna i odbiór rekomendacji są wyłączone. Wyłączenie całej usługi telemetrii przerwałoby również lokalne pomiary.
- Klient obsługuje pracę bez URL. Obecne czyszczenie RAW wymaga jednak potwierdzenia synchronizacji. Sprawdzić ścieżki w telemetry/main.py, agent.py, store.py i long_range.py. Zachować warunek ukończenia agregacji.
- WebGUI, polityka alertów, widok serwisowy oraz narzędzia walidacji i migracji odwołują się do klienta AI lub nazwy jednostki telemetrii. Pozostawić obecną nazwę jednostki w pierwszym wdrożeniu, aby ograniczyć zakres zmian.
- Potwierdzono zgodność klucza dedykowanego eksportowi z wpisem na CM5. Stare timery kopii są wyłączone. Nie usuwać innych dostępów serwisowych.
- W PostgreSQL wykryto trzy tabele ventilation_*. Widoczny klucz obcy łączy próbki z paczkami. W sprawdzonym zakresie brak zależnych widoków i własnych wyzwalaczy. Przed migracją ponownie sprawdzić zależności katalogowe i konsumentów aplikacyjnych.
- AI Bridge rejestruje adapter WVC, Gateway udostępnia trasy wentylacji. Stage K tworzy i weryfikuje manifesty WVC obok wspólnego zrzutu PostgreSQL. Monitor i retencja korzystają z tych wyników.
- Kontrola bieżącej kopii CM5 i sumy zrzutu dziennego Stage K przeszła pomyślnie. Ostatni zapisany test odtworzenia tygodniowego Stage K pochodzi z 13 grudnia. Nie wykonywano nowego odtworzenia w S1.

### Przed wdrożeniem

Porównać faktycznie uruchamiane pliki z zatwierdzonymi wersjami obu repozytoriów. Katalog roboczy CM5 jest za main, a w drzewie AI są lokalne zmiany Stage K. Pracować w osobnych gałęziach. Zachować lokalne różnice, konfigurację i stan jednostek poza repozytorium. Przed przełączeniem zapisać świeże punkty powrotu i identyfikatory sprawdzonych kopii. Krótka obserwacja połączeń nie wyklucza zadań okresowych.

## Realizacja w trzech krokach

### I. Lokalna historia i zabezpieczenie danych (S2–S3)

1. **S2.** Wprowadzić jawny tryb lokalny w istniejącej usłudze. Rozróżnić próbki lokalne, oczekujące i potwierdzone. Awaria lub brak adresu w trybie zdalnym nie może uruchomić kasowania kolejki. Nie oznaczać lokalnych próbek jako dostarczonych. Utrzymać retencję 5 s / 7 dni, 1 min / 90 dni, 15 min / minimum 3 lata, 1 h / 5 lat, 1 dzień / 10 lat.
2. Przetestować na syntetycznej bazie granicę 7 dni, niepełne agregaty, zaległe paczki, restart i powrót do synchronizacji. Porównać wykresy i liczniki. Nie zmieniać polityki na podstawie samego braku łączności.
3. **S3.** Wykonać spójny eksport wyłącznie tabel ventilation_telemetry_raw, ventilation_ingest_batches i ventilation_analysis_runs wraz z potrzebnym schematem, sekwencjami i zależnościami. Zaszyfrować age na udział WVC poza rotacją. Zapisać wersje, zakresy czasu, liczby rekordów i SHA-256. Odtworzyć z YubiKey w izolowanej bazie i sprawdzić liczniki, zakresy, integralność relacji i przykładowe rekordy.

### II. Przełączenie i odbiór CM5 (S4–S5)

4. **S4.** Ustalić granicę ostatniej wysyłki, rozliczyć wszystkie paczki do tej granicy i zachować ciągłość lokalnego zapisu. Przełączyć klienta na tryb lokalny. Porównać ostatnie identyfikatory po obu stronach. Po ustaniu zapisów wykonać końcowy eksport i ponowić próbę odtworzenia z S3. Przerwać przy rozbieżności.
5. **S5.** Usunąć klienta rekomendacji, nieaktualne raporty z widoku, adresy AI, wskaźniki i alarmy dotyczące integracji. Zachować sygnalizację awarii lokalnego rejestratora. Sprawdzić działanie bez AI przez pełny cykl roboczy, w tym start, zamknięcie, odczyt historii, HMI, pogodę, AUTO, alerty i backup. Potwierdzić brak nowych zapisów w PostgreSQL oraz ruchu do AI. Nie wyłączać współdzielonego serwera do testu.

### III. Wycofanie integracji po odbiorze (S6–S10)

6. **S6.** Wycofać dedykowane trasy, adapter, zadania, uprawnienia i stary eksport SSH po sprawdzeniu innych konsumentów. Zachować współdzielone usługi AI Bridge i Gateway.
7. **S7.** Dostosować backup.py, k5_run.py, verify_backup.py, k5_retention.py, monitoring i raportowanie. Nowe zestawy bez obowiązkowego manifestu WVC, stare nadal odtwarzalne. Sprawdzić pełny backup i odtworzenie pozostałych domen. Zachować historyczne wspólne kopie do końca retencji.
8. **S8.** Po osobnym potwierdzeniu operacji usuwania sprawdzić ponownie zależności, brak zapisów i odtwarzalność końcowego eksportu. Usunąć wyłącznie obiekty WVC w kontrolowanej migracji bez CASCADE. Zweryfikować pozostałe domeny oraz nową kopię i odtworzenie Stage K.
9. **S9.** Każdą zmianę kodu przed wdrożeniem prowadzić przez PR z testami i kontrolą HEAD. Uzupełnić instalatory, walidatory i dokumentację obu projektów. Sprawdzić czystą instalację bez aktywacji AI.
10. **S10.** Zamknąć po siedmiu dniach obserwacji i potwierdzeniu rzeczywistej rotacji RAW, kopii dziennej i tygodniowej, stabilności historii oraz braku ruchu WVC do AI. Jeżeli pełny cykl wypada później, poczekać na jego wynik.

## Wycofanie

Przy błędzie zatrzymać kolejne etapy. Zachować lokalne próbki i kolejkę. Przed S8 przywrócić najpierw odbiornik i zgodną wersję Stage K, potem konfigurację klienta. Rozliczyć okres lokalny według identyfikatorów próbek bez duplikatów. Po S8 najpierw odtworzyć obiekty WVC z końcowego eksportu w izolacji, sprawdzić zgodność i dopiero wtedy przywrócić je selektywnie. Nie nadpisywać całej wspólnej bazy. Przez cały czas zachować lokalne sterowanie.
