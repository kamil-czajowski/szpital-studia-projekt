# Etap 0 – Inwentaryzacja i ryzyko

Poznanie środowiska, identyfikacja zasobów i ocena ryzyka dla szpitala wojewódzkiego **Smart-Med** (scenariusz 5). Szpital pracuje 24/7 i zintegrował system zarządzania budynkiem (BMS) z wentylacją sal operacyjnych, instalacją tlenu medycznego i zasilaniem gwarantowanym. Protokoły obiektowe (BACnet, Modbus) są tłumaczone na MQTT.

**Zakres:** wentylacja (HVAC) 8 sal operacyjnych i 4 izolatek, tlen medyczny, zasilanie gwarantowane, HVAC ogólny, kontrola dostępu, serwery BMS. **Poza zakresem:** sieć IT szpitala, system HIS i wyroby medyczne podłączone do sieci – traktujemy je jako źródło zagrożeń.

## Inwentaryzacja aktywów (wyciąg)

| Aktywo | Rola | Krytyczność |
|---|---|---|
| Czujniki różnicy ciśnień, przepustnice i wentylatory sal | Utrzymują kaskadę ciśnień: nadciśnienie na salach operacyjnych, podciśnienie w izolatkach | 🔴 Krytyczna |
| Sterowniki sal i central wentylacyjnych (BACnet) | Lokalna regulacja ciśnienia i przepływu powietrza | 🔴 Krytyczna |
| Panele sal operacyjnych (HMI) | Zmiana trybu pracy sali przez personel | 🔴 Krytyczna |
| Instalacja tlenu: zbiornik, rampy rezerwowe, przetworniki ciśnienia, panele alarmowe | Zasilanie pacjentów tlenem, alarmy kliniczne | 🔴 Krytyczna |
| Węzły IoT ESP32 (ciśnienie i stężenie O₂) | Telemetria dla dyspozytorni i Edge AI | 🔴 Krytyczna |
| Agregaty, SZR, UPS bloku operacyjnego i OIOM | Zasilanie przy zaniku sieci energetycznej | 🔴 Krytyczna |
| Bramy protokołów → MQTT (HVAC sal, tlen, zasilanie) | Jedyny styk instalacji z siecią | 🔴 Krytyczna |
| Broker MQTT i Node-RED | Integracja danych, logika BMS, polecenia do sal | 🔴 Krytyczna – steruje salami |
| Stacja inżynierska | Programowanie sterowników | 🔴 Krytyczna – zmienia logikę sterowania |
| Stacje operatorskie BMS | Nadzór 24/7 w dyspozytorni technicznej | 🟠 Wysoka |
| Kontrola dostępu: kontrolery, kontaktrony drzwi serwerowni | Ochrona fizyczna, zdarzenia dla Edge AI | 🟠 Wysoka |
| Harmonogramy testów agregatów (dane) | Wskazują okna bez rezerwy zasilania | 🟠 Wysoka |
| Modem GSM dostawcy tlenu | Przesyła dostawcy poziom tlenu w zbiorniku | 🟠 Wysoka |
| HVAC ogólny (oddziały, biura) | Komfort | 🟡 Średnia |

🔴 błąd lub awaria może zagrozić życiu · 🟠 poważny wpływ na zdrowie lub pracę szpitala · 🟡 wpływ na komfort. Aktywo, które steruje aktywem krytycznym, dziedziczy jego krytyczność.

Pełna inwentaryzacja (51 klas aktywów, ocena C/I/A/S, protokoły, właściciele): [aktywa.csv](../inwentaryzacja/aktywa.csv) · [docs/01](../docs/01-inwentaryzacja-aktywow.md).

## Ocena ryzyka zastanego

Przed wdrożeniem zabezpieczeń sieć jest **płaska**: wentylacja sal, instalacja tlenu, zasilanie i serwery BMS są w jednym segmencie, do którego prowadzi trasa z sieci biurowej szpitala. Nic nie sprawdza, kto wysyła polecenie:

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
