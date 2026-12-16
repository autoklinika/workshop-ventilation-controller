# Telemetria lokalna WVC — S2

Opcja --local-only jest jawna i ma pierwszeństwo przed adresem odbiornika.
Bez tej opcji brak adresu lub awaria sieci zachowuje kolejkę w dotychczasowym
trybie. Migracja SQLite dodaje kolumnę local_only z wartością domyślną 0,
więc istniejące potwierdzenia i zaległe próbki nie są zmieniane.

Próbki z trybu lokalnego nie są oznaczane jako dostarczone, nie trafiają do
paczek wysyłkowych i podlegają retencji RAW po ukończeniu wszystkich agregatów.
Przy powrocie do synchronizacji nowe próbki są kolejkowane jak dawniej.
Jeżeli potrzebna jest wysyłka zachowanych próbek z okresu lokalnego, wymaga
jawnej decyzji i kontrolowanego przekwalifikowania wyłącznie tych próbek.
Część szczegółowych próbek może być już usunięta zgodnie z polityką retencji.

Nazwę wvc-telemetry-sync pozostawiamy dla zgodności z diagnostyką.
Włączenie trybu jest zaplanowane na S4, po przygotowaniu i sprawdzeniu archiwum
historycznego PostgreSQL. Przy rollbacku użyć nowej wersji kodu bez --local-only,
aby zachować rozróżnienie stanów lokalnych i kolejki. Starsza wersja kodu
nie rozpoznaje próbek lokalnych.

Testy obejmują migrację i restart, brak paczek z lokalnymi próbkami,
granice retencji i nieukończoną agregację, zachowanie dawnych zaległości
i kompatybilność odczytu starszej bazy.
