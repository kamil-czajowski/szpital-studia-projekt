$ErrorActionPreference = 'Stop'
$labDir = $PSScriptRoot
$evidenceDir = Join-Path $labDir 'evidence'
New-Item -ItemType Directory -Force -Path $evidenceDir | Out-Null
$transcript = Join-Path $evidenceDir 'przebieg.log'
Set-Content -Path $transcript -Value '' -Encoding utf8

Push-Location $labDir
try {
    docker compose up -d
    if ($LASTEXITCODE -ne 0) { throw 'Nie udało się uruchomić odizolowanego laboratorium Docker.' }
    Start-Sleep -Seconds 2

    docker compose exec -d sniffer sh -c 'tcpdump -i eth0 -U -s 0 -w /evidence/test-open.pcap "tcp port 1883" >/tmp/tcpdump.log 2>&1 & echo $! >/tmp/tcpdump.pid'
    if ($LASTEXITCODE -ne 0) { throw 'Nie udało się uruchomić przechwytywania pakietów.' }

    docker compose exec -d lab sh -c 'mosquitto_sub -h broker -p 1883 -V mqttv5 -i monitor-01 -q 1 -v -t "smartmed/hvk/or3/+/tele/#" >/evidence/odbiornik.log 2>&1 & echo $! >/evidence/monitor.pid'
    if ($LASTEXITCODE -ne 0) { throw 'Nie udało się uruchomić odbiornika.' }
    Start-Sleep -Seconds 2

    $topic = 'smartmed/hvk/or3/gw-hvk-01/tele/dp_pa'
    function Send-LabReading([string]$client, [int]$value, [int]$sequence) {
        $stamp = [DateTime]::UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'")
        $payload = @{ ts = $stamp; v = $value; u = 'Pa'; q = 'good'; seq = $sequence } | ConvertTo-Json -Compress
        $logName = if ($client -eq 'test-injector-01') { 'pub-attack.log' } else { "pub-$sequence.log" }
        docker compose exec -T lab mosquitto_pub -h broker -p 1883 -V mqttv5 -i $client -q 1 -d -t $topic -m $payload 2>&1 |
            Set-Content -Path (Join-Path $evidenceDir $logName) -Encoding utf8
        $rc = $LASTEXITCODE
        Add-Content -Path $transcript -Value "czas_UTC=$stamp | klient=$client | kod_pub=$rc | payload=$payload" -Encoding utf8
        if ($rc -ne 0) { throw "Publikacja klienta $client zakończyła się kodem $rc." }
        Start-Sleep -Seconds 2
    }

    Send-LabReading 'gw-hvk-01' 15 1
    Send-LabReading 'gw-hvk-01' 2 2
    Send-LabReading 'test-injector-01' 15 1
    Send-LabReading 'gw-hvk-01' 2 3
    Send-LabReading 'gw-hvk-01' 15 4
    Start-Sleep -Seconds 1

    docker compose exec -T lab sh -c 'kill "$(cat /evidence/monitor.pid)" 2>/dev/null || true'
    docker compose exec -T sniffer sh -c 'kill "$(cat /tmp/tcpdump.pid)" 2>/dev/null || true; sleep 1'
    docker compose logs --no-color --no-log-prefix --timestamps broker |
        Set-Content -Path (Join-Path $evidenceDir 'broker.log') -Encoding utf8

    Write-Host "Odbiornik:"; Get-Content (Join-Path $evidenceDir 'odbiornik.log')
    Write-Host "Potwierdzenia publikacji klienta testowego:"; Get-Content (Join-Path $evidenceDir 'pub-attack.log')
    Write-Host "Wyniki: $evidenceDir"
}
finally {
    docker compose down --remove-orphans
    Pop-Location
}
