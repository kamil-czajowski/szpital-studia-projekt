# Etap 0 – Inwentaryzacja i ryzyko

Poznanie środowiska, identyfikacja zasobów i ocena ryzyka dla szpitala wojewódzkiego **Smart-Med** (scenariusz 5). Szpital pracuje 24/7 i zintegrował system zarządzania budynkiem (BMS) z wentylacją sal operacyjnych, instalacją tlenu medycznego i zasilaniem gwarantowanym. Protokoły obiektowe (BACnet, Modbus) są tłumaczone na MQTT.

**Zakres:** wentylacja (HVAC) 8 sal operacyjnych i 4 izolatek, tlen medyczny, zasilanie gwarantowane, HVAC ogólny, kontrola dostępu, serwery BMS. **Poza zakresem:** sieć IT szpitala, system HIS i wyroby medyczne podłączone do sieci – traktujemy je jako źródło zagrożeń.

## Inwentaryzacja aktywów (wyciąg)

| Aktywo | Rola | IP (192.168.10.…) | MAC (00:00:5E:00:53:…) | Krytyczność |
|---|---|---|---|---|
| Czujniki różnicy ciśnień, przepustnice i wentylatory sal | Utrzymują kaskadę ciśnień: nadciśnienie na salach operacyjnych, podciśnienie w izolatkach | bez IP (4–20 mA, 0–10 V) | falowniki: Modbus RTU ID 1–10 | 🔴 Krytyczna |
| Sterowniki sal i central wentylacyjnych (BACnet) | Lokalna regulacja ciśnienia i przepływu powietrza | centrale .31–.35, router MS/TP .36 | 51–56; sale: MS/TP MAC 1–12 | 🔴 Krytyczna |
| Panele sal operacyjnych (HMI) | Zmiana trybu pracy sali przez personel | .41–.48 | 58–5F | 🔴 Krytyczna |
| Instalacja tlenu: zbiornik, rampy rezerwowe, przetworniki ciśnienia, panele alarmowe | Zasilanie pacjentów tlenem, alarmy kliniczne | panele alarmowe .51–.61, reszta bez IP | 61–6B | 🔴 Krytyczna |
| Węzły IoT ESP32 (ciśnienie i stężenie O₂) | Telemetria dla dyspozytorni i Edge AI | DHCP .150–.199 (Wi-Fi) | 70–7D | 🔴 Krytyczna |
| Agregaty, SZR, UPS bloku operacyjnego i OIOM | Zasilanie przy zaniku sieci energetycznej | .71–.77 | 81–87 | 🔴 Krytyczna |
| Bramy protokołów → MQTT (HVAC sal, tlen, zasilanie) | Jedyny styk instalacji z siecią | .30 · .50 · .70 | 50 · 60 · 80 | 🔴 Krytyczna |
| Broker MQTT i Node-RED | Integracja danych, logika BMS, polecenia do sal | .10–.11 · .12 | 30–32 | 🔴 Krytyczna – steruje salami |
| Stacja inżynierska | Programowanie sterowników | .25 | 42 | 🔴 Krytyczna – zmienia logikę sterowania |
| Stacje operatorskie BMS | Nadzór 24/7 w dyspozytorni technicznej | .20–.21 | 40–41 | 🟠 Wysoka |
| Kontrola dostępu: kontrolery, kontaktrony drzwi serwerowni | Ochrona fizyczna, zdarzenia dla Edge AI | serwer .110, kontrolery .111–.122 | B0–BC | 🟠 Wysoka |
| Harmonogramy testów agregatów (dane) | Wskazują okna bez rezerwy zasilania | — | — | 🟠 Wysoka |
| Modem GSM dostawcy tlenu | Przesyła dostawcy poziom tlenu w zbiorniku | .250 – wykryty skanem, nieudokumentowany | 7F | 🟠 Wysoka |
| HVAC ogólny (oddziały, biura) | Komfort | .80–.100 | 90–A4 | 🟡 Średnia |

🔴 błąd lub awaria może zagrozić życiu · 🟠 poważny wpływ na zdrowie lub pracę szpitala · 🟡 wpływ na komfort. Aktywo, które steruje aktywem krytycznym, dziedziczy jego krytyczność.

Adresy to stan zastany: wszystkie urządzenia w **jednej podsieci 192.168.10.0/24**, routowanej z sieci biurowej. MAC-i są przykładowe (pula dokumentacyjna RFC 7042). Adresy docelowe po podziale na VLAN-y: [docs/01](../docs/01-inwentaryzacja-aktywow.md#adresacja-ip-i-mac).

Pełna inwentaryzacja (54 klasy aktywów, ocena C/I/A/S, protokoły, adresy IP/MAC, właściciele): [aktywa.csv](../inwentaryzacja/aktywa.csv) · [docs/01](../docs/01-inwentaryzacja-aktywow.md).

## Ocena ryzyka zastanego

Przed wdrożeniem zabezpieczeń sieć jest **płaska**: wentylacja sal, instalacja tlenu, zasilanie i serwery BMS są w jednym segmencie (192.168.10.0/24), do którego prowadzi trasa z sieci biurowej szpitala. Nic nie sprawdza, kto wysyła polecenie:

- BACnet, Modbus i SNMP v2c przyjmują zapis od każdego komputera w sieci,
- broker MQTT działa na porcie 1883 bez szyfrowania, haseł i ACL,
- Node-RED ma edytor bez logowania, a stacja inżynierska – pocztę, Internet i TeamViewera,
- ESP32 pracują w Wi-Fi ze wspólnym hasłem,
- modem GSM dostawcy tlenu jest wpięty w sieć instalacji tlenowej – to wejście z zewnątrz z pominięciem zapory.

**Kluczowe ryzyka:**

| Scenariusz | Skutek | Ryzyko |
|---|---|---|
| Zapis BACnet z dowolnego komputera zmienia tryb sali | Odwrócenie kierunku ciśnienia w trakcie zabiegu lub w izolatce | 🔴 krytyczne |
| Ransomware z sieci biurowej szyfruje serwery BMS | Utrata nadzoru nad całym obiektem | 🔴 krytyczne |
| Fałszywe dane o ciśnieniu tlenu wysłane do brokera | Niezauważony spadek ciśnienia tlenu albo fałszywy alarm | 🔴 krytyczne |
| Przejęcie stacji inżynierskiej (phishing, TeamViewer) | Ciche zmiany logiki sterowników sal i tlenu | 🔴 krytyczne |
| Przełączenie agregatów w tryb OFF przez Modbus | Brak zasilania rezerwowego przy zaniku sieci | 🟠 wysokie |
| Wejście przez modem GSM dostawcy | Dostęp z zewnątrz do sieci instalacji tlenowej | 🟠 wysokie |

Ryzyko = skutek × prawdopodobieństwo (skale 1–5). Pełny rejestr 12 ryzyk: [docs/05](../docs/05-analiza-ryzyka-i-sl-t.md#4-rejestr-ryzyk-stan-obecny).

**Wniosek:** jeden zainfekowany komputer w biurze może dziś zmienić ciśnienie na sali operacyjnej albo ukryć spadek ciśnienia tlenu. Dlatego w [Etapie 1](etap-1-architektura.md) dzielimy sieć na strefy, a sale i tlen dostają najwyższy poziom bezpieczeństwa (SL-T 4).

## Topologia przed podziałem logicznym (stan początkowy)

![Topologia stanu początkowego – płaska sieć BMS](../diagramy/topologia-stan-poczatkowy.png)

Założenia zespołu, do potwierdzenia z prowadzącym:

- scenariusz nie opisuje istniejących zabezpieczeń, więc przyjmujemy typowy stan po integracji BMS (jak na schemacie),
- scenariusz mówi o podciśnieniu na salach operacyjnych; w praktyce sale operacyjne pracują w nadciśnieniu, a podciśnienie utrzymują izolatki – tak przyjmujemy kaskadę ciśnień.
