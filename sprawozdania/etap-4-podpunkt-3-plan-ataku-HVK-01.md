# Etap 4 Plan ataku

4.3 Kontrolowane fałszowanie telemetrii ciśnienia HVK-01

Plan dotyczy symulacji podszywania się pod źródło pomiarów różnicy ciśnień w laboratoryjnym odwzorowaniu systemu Smart-Med. Napastnik publikuje fałszywe dane jako telemetrię bramy HVK-08. Celem eksperymentu jest sprawdzenie, czy broker i system nadzoru przyjmą pomiar od nieuprawnionego klienta oraz jak zareagują po zastosowaniu mTLS i ACL.

## Scenariusz i zakres

| Element | Założenie eksperymentu |
| --- | --- |
| Wymodelowane zagrożenie | Z-01 — podszywanie się pod wydawcę telemetrii Δp. STRIDE S, z naruszeniem integralności danych. |
| Technika ATT&CK for ICS | T1692.002 — Unauthorized Message: Reporting Message. |
| Cel techniczny | Temat smartmed/hvk/or3/gw-hvk-01/tele/dp_pa na laboratoryjnym brokerze OT-01. |
| Warunek początkowy | Dostęp klienta testowego do brokera MQTT 1883, dostęp anonimowy i brak ACL, zgodnie ze stanem początkowym projektu. |
| Elementy laboratorium | Symulator HVK-01/HVK-08, broker Mosquitto, odbiornik Node-RED, klient testowy i rejestrator ruchu Wireshark. Historia pomiarów, jeżeli jest dostępna. |
| Granica eksperymentu | Własna odizolowana sieć laboratoryjna i symulowane pomiary. Interfejsy wykonawcze pozostają odłączone od instalacji szpitalnej. |

Czujnik HVK-01 przekazuje sygnał 4–20 mA do HVK-05, a publikację MQTT realizuje HVK-08. Punkt ingerencji w tym planie znajduje się między bramą a nadzorem. Symulator zapisuje rzeczywistą wartość scenariusza w osobnym pliku referencyjnym, aby można było porównać ją z danymi widocznymi w Node-RED.

## Przygotowanie próby

1. Utworzyć kopię konfiguracji brokera i przepływu Node-RED. Zapisać adresy hostów, wersje oprogramowania oraz identyfikatory klientów. Użyć odrębnych identyfikatorów gw-hvk-01 i test-injector-01, aby uniknąć rozłączania klienta bramy przez konflikt Client ID.

2. Ustawić w symulatorze publikację co 5 s i format wiadomości zgodny z projektem — pola ts, v, u, q i seq. Przyjąć nominalną wartość +15 Pa dla OR3 oraz testowy spadek do +2 Pa. Próg alarmu +10 Pa przyjąć wyłącznie jako parametr tego eksperymentu.

3. Zsynchronizować zegary. Uruchomić logi brokera, zapis surowych wiadomości w odbiorniku i przechwytywanie ruchu na interfejsie laboratorium. Zapisywać każdą wiadomość, aby zachować także wartości nadpisane na dashboardzie.

## Przebieg ataku

| Faza | Czas | Zaplanowana czynność |
| --- | --- | --- |
| Praca normalna | 2 min | Symulator publikuje +15 Pa co 5 s. Klient testowy pozostaje nieaktywny. Zapisać odczyty, stan alarmu i ruch jako punkt odniesienia. |
| Odchylenie procesu | 30 s | Zmienić wartość referencyjną na +2 Pa. Symulator nadal publikuje co 5 s. Potwierdzić odchylenie w odbiorniku i działanie alarmu według przyjętego progu. |
| Fałszywa telemetria | 60 s | Połączyć test-injector-01 anonimowo z brokerem 1883. Publikować +15 Pa co 5 s na tym samym temacie, z przesunięciem około 1 s po wiadomości symulatora. Użyć QoS 1 i retain=false. Zachować format pól i prowadzić osobny licznik seq klienta testowego. |
| Obserwacja | W trakcie próby | Porównać referencyjne +2 Pa z odbieranymi +2 Pa i fałszywymi +15 Pa. Rejestrować zmiany dashboardu, alarmu oraz ewentualne odrzucenia wynikające z walidacji seq, czasu lub źródła. |
| Przywrócenie | 1 min | Zatrzymać klienta testowego, przywrócić +15 Pa w symulatorze i potwierdzić poprawne odbieranie kolejnych pomiarów. Zakończyć przechwytywanie po ustabilizowaniu odczytów. |

Prawidłowy i fałszywy wydawca działają równolegle. Oczekiwanym objawem jest pojawienie się sprzecznych pomiarów lub przełączanie wyświetlanej wartości. Wpływ na alarm zależy od logiki Node-RED, w tym opóźnienia, histerezy i zatrzaskiwania alarmów. Całkowite ukrycie alarmu wymaga potwierdzenia w obserwacji.

## Powtórzenie po zabezpieczeniu

W powtórzeniu z 22.11.2026 r. broker używał mTLS na porcie 8883 i ACL opartego na CN certyfikatu. Konfiguracja nasłuchiwała na 127.0.0.1:8883. Klient testowy miał poprawny certyfikat test CA, ale nie miał prawa zapisu na temat gw-hvk-01. Broker zalogował Denied PUBLISH, a monitor nie otrzymał seq=3. Legalne publikacje gw-hvk-01 zostały odebrane. Oddzielnej próby klienta bez certyfikatu nie wykonano; nie należy oznaczać tego kryterium jako sprawdzonego.

## Dowody i kryteria oceny

Zachować log referencyjny symulatora, log klienta testowego, log brokera, surowy zapis odbiornika, pliki PCAPNG oraz zrzuty dashboardu i alarmu przed próbą, podczas niej i po niej. Dla zabezpieczonego wariantu zachować odmowę połączenia i wpis odrzucenia publikacji, np. Denied PUBLISH. Szyfrowany ruch TLS uzupełnić logami aplikacji.

Powodzenie wstrzyknięcia oznacza odebranie przez Node-RED co najmniej jednej fałszywej wartości +15 Pa podczas referencyjnego +2 Pa. Osobno ocenić zmianę wskazania i stanu alarmu. Skuteczność ochrony oznacza odrzucenie obu prób nieuprawnionego dostępu przy zachowaniu legalnej telemetrii. Kryterium zakończenia obejmuje zatrzymanie klienta testowego, odtworzenie konfiguracji docelowej i poprawne kolejne pomiary.

Próbę przerwać po wykryciu ruchu poza laboratorium, nieoczekiwanych poleceń sterujących lub utracie kontroli nad klientem testowym. Oznaczyć przedział ataku w zapisach i zachować oryginalne pliki dowodowe oddzielnie od danych normalnej pracy przeznaczonych do treningu AI.

Podstawa planu — dokumentacja Smart-Med docs/00, docs/02, docs/05 i docs/06 oraz scenariusz Z-01 z podpunktu 4.2. Parametry czasowe, wartości testowe i próg alarmu stanowią założenia laboratoryjne tego planu. MITRE ATT&CK for ICS — https://attack.mitre.org/techniques/T1692/002/ (dostęp 18.11.2026).

## Wynik wykonanej próby po mTLS i ACL

Klient test-injector-01 przedstawił certyfikat podpisany przez laboratoryjne CA, więc broker zestawił TLSv1.3. Ponieważ CN test-injector-01 nie miał prawa zapisu, broker odrzucił PUBLISH na temacie bramy. Potwierdza to egzekwowanie ACL dla nieuprawnionej tożsamości; nie jest to test certyfikatu nieznanego CA ani skopiowanego klucza gw-hvk-01.

| Zdarzenie | Wartość i seq | Odbiornik | Dowód |
| --- | --- | --- | --- |
| Pomiar legalny | +2 Pa, seq=2 | odebrał | odbiornik-post.log |
| test-injector-01 | +15 Pa, seq=3 | nie odebrał | broker-post.log: Denied PUBLISH; brak seq=3 w odbiornik-post.log |
| Przywrócenie legalne | +15 Pa, seq=4 | odebrał | odbiornik-post.log |

Zakres testu ograniczono do MQTT na jednym komputerze. Nie oceniano reakcji fizycznej wentylacji, dashboardu Node-RED ani alarmów. Materiały znajdują się w test-HVK01/post-mtls-acl/.
