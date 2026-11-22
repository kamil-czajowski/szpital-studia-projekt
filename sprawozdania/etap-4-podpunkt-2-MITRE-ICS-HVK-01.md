# Etap 4 Modelowanie zagrożeń

4.2 Przypisanie zagrożeń do MITRE ATT&CK for ICS

Obiekt analizy — czujnik różnicy ciśnień HVK-01 oraz tor HVK-05 → HVK-08 → OT-01 → OT-02. Poniżej przedstawiono modelowane scenariusze ataku, warunki ich realizacji, skutki i odpowiadające im techniki. Scenariusze rozwijają analizę STRIDE o konkretne działania w cyfrowej części toru pomiarowego. Są to założenia do modelowania zagrożeń.

## Tabela wymodelowanych zagrożeń

| ID i STRIDE | Scenariusz i warunki realizacji | Skutek | Technika MITRE ATT&CK for ICS |
| --- | --- | --- | --- |
| Z-01 · S<br>Podszywanie się | Napastnik z dostępem do płaskiej sieci publikuje fałszywe wartości Δp na temacie smartmed/hvk/or3/gw-hvk-01/tele/dp_pa. Wykorzystuje anonimowy MQTT 1883 i brak ACL, aby dane wyglądały jak telemetria HVK-08. | Operator widzi fałszywy stan ciśnienia. Nieprawidłowość może zostać ukryta w systemie nadzoru. | T1692.002 — Unauthorized Message: Reporting Message [1] |
| Z-02 · T<br>Modyfikacja | Napastnik z dostępem do sieci BACnet wysyła nieuprawnione polecenie zmiany nastawy Δp w HVK-05. Wykorzystuje brak uwierzytelnienia i ograniczeń zapisu opisany w stanie początkowym. | Sterownik reguluje wentylację według zmienionej nastawy. Możliwe zaburzenie kaskady ciśnień. | T0836 — Modify Parameter [2]<br>T1692.001 — Unauthorized Message: Command Message [3] |
| Z-03 · R<br>Zaprzeczalność | Po zmianie konfiguracji napastnik usuwa lokalne zapisy operacji z NAD-02 lub OT-02. Scenariusz zakłada uzyskanie uprawnień do modyfikacji tych zapisów oraz brak zabezpieczonej kopii centralnej. | Utrudnione odtworzenie przebiegu zmiany i powiązanie jej z wykonawcą. | T0872 — Indicator Removal on Host [4] |
| Z-04 · I<br>Ujawnienie informacji | Napastnik przechwytuje ruch MQTT 1883 w punkcie sieci, przez który przechodzi telemetria HVK-08. Odczytuje wartości Δp, znaczniki czasu, tematy i identyfikatory. Warunkiem jest widoczność przechwytywanego ruchu. | Ujawnienie parametrów procesu i struktury komunikacji, przydatnych do przygotowania fałszywej telemetrii. | T0842 — Network Sniffing [5] |
| Z-05 · D<br>Odmowa usługi | Wariant A — napastnik po przejęciu bramy lub urządzenia na drodze transmisji blokuje raportowanie Δp. Wariant B — przeciąża OT-01 żądaniami, wykorzystując niewystarczające ograniczenia zasobów. | Brak aktualnych pomiarów w nadzorze centralnym. Lokalna regulacja w HVK-05 działa przy zachowaniu sprawnego czujnika i sterownika. | A: T1691.002 — Block Operational Technology Message: Reporting Message [6]<br>B: T0814 — Denial of Service [7] |
| Z-06 · E<br>Podniesienie uprawnień | Wariant A — napastnik używa przejętego konta administratora NAD-02 do dostępu do narzędzi inżynierskich. Wariant B — wykorzystuje podatność oprogramowania na NAD-02, aby przejść z konta użytkownika do uprawnień administratora. Istnienie takiej podatności jest dodatkowym założeniem scenariusza. | Uzyskanie możliwości ingerencji w konfigurację i obsługę pomiarów HVK-01 oraz nastawy HVK-05. | A: T0859 — Valid Accounts [8]<br>B: T0890 — Exploitation for Privilege Escalation [9] |

Fizyczna podmiana sygnału 4–20 mA i przerwanie przewodu pozostają zagrożeniami toru analogowego z podpunktu 4.1. Z-01 i Z-05 opisują ich cyfrowe warianty. Z-03 doprecyzowuje zaprzeczalność przez celowe usuwanie śladów. Z-06 rozróżnia przejęcie dostępu administracyjnego i wykorzystanie podatności do eskalacji.

## Źródła

Dokumentacja Smart-Med — analiza STRIDE HVK-01 oraz docs/00, docs/01, docs/02, docs/04, docs/05 i docs/07. Oficjalne strony MITRE ATT&CK for ICS, dostęp 18.11.2026 r.

[1] T1692.002 — https://attack.mitre.org/techniques/T1692/002/

[2] T0836 — https://attack.mitre.org/techniques/T0836/

[3] T1692.001 — https://attack.mitre.org/techniques/T1692/001/

[4] T0872 — https://attack.mitre.org/techniques/T0872/

[5] T0842 — https://attack.mitre.org/techniques/T0842/

[6] T1691.002 — https://attack.mitre.org/techniques/T1691/002/

[7] T0814 — https://attack.mitre.org/techniques/T0814/

[8] T0859 — https://attack.mitre.org/techniques/T0859/

[9] T0890 — https://attack.mitre.org/techniques/T0890/
