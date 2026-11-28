# Powtórka HVK-01 bez zabezpieczeń

Izolowany test symulowany. Broker Mosquitto udostępnia w sieci tego projektu MQTT bez TLS, anonimowe połączenia i brak ACL. Żaden port nie jest publikowany na hoście; pozostały projekt EMQX nie jest zatrzymywany ani zmieniany.

Uruchom z PowerShell:

```powershell
.\run-open-test.ps1
```

Skrypt uruchamia osobną sieć Docker, odbiornik, przechwytywanie TCP na porcie 1883 i pięć publikacji. Po teście usuwa kontenery i sieć; pliki w `evidence/` pozostają.
