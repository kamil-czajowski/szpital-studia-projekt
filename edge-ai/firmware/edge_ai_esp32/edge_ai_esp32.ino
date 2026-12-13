#include "EdgeAIDetector.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

// Smart-Med offline monitor for ESP32.
// This sketch has deliberately NO Wi-Fi, MQTT, DNS or cloud dependency.
// Demo input over USB/UART: dp_pa,t_c,rh_pct,flow_m3h
// In the target installation, replace handleSample() input with local sensor
// drivers (I2C / SPI / ADC), keeping the detector and monitor logic unchanged.

#ifndef SMARTMED_ALARM_LED_PIN
#define SMARTMED_ALARM_LED_PIN -1  // Set to a board-supported GPIO to enable LED.
#endif

static const unsigned long SENSOR_TIMEOUT_MS = 10000UL;
static const unsigned int NORMAL_SAMPLES_TO_CLEAR = 3;
static const unsigned int EVENT_BUFFER_SIZE = 16;
static const size_t INPUT_BUFFER_SIZE = 96;

struct MonitorEvent {
  unsigned long uptimeMs;
  unsigned long sampleNumber;
  int32_t distance;
  int32_t threshold;
};

EdgeAIDetector detector;
char inputBuffer[INPUT_BUFFER_SIZE];
size_t inputLength = 0;

MonitorEvent events[EVENT_BUFFER_SIZE];
unsigned int eventWriteIndex = 0;
unsigned int eventCount = 0;

unsigned long sampleCount = 0;
unsigned long anomalySampleCount = 0;
unsigned long alarmEpisodeCount = 0;
unsigned long invalidSampleCount = 0;
unsigned long lastSampleMs = 0;
unsigned long startupMs = 0;
unsigned int consecutiveNormalSamples = 0;
bool hasSample = false;
bool sensorStale = false;
bool alarmActive = false;

void setAlarmIndicator(bool enabled) {
#if SMARTMED_ALARM_LED_PIN >= 0
  digitalWrite(SMARTMED_ALARM_LED_PIN, enabled ? HIGH : LOW);
#else
  (void)enabled;
#endif
}

void printHelp() {
  Serial.println(F("Polecenia lokalnego monitora OFFLINE:"));
  Serial.println(F("  dp_pa,t_c,rh_pct,flow_m3h  - analizuj probke"));
  Serial.println(F("  status                     - status i liczniki"));
  Serial.println(F("  history                    - ostatnie alarmy anomalii"));
  Serial.println(F("  reset                      - wyzeruj liczniki i historie"));
  Serial.println(F("  help                       - ta pomoc"));
}

void printStatus() {
  Serial.println(F("--- SMART-MED EDGE AI STATUS (OFFLINE) ---"));
  Serial.printf("uptime_ms=%lu\n", millis());
  Serial.printf("samples=%lu anomaly_samples=%lu alarm_episodes=%lu invalid_samples=%lu\n",
                sampleCount, anomalySampleCount, alarmEpisodeCount, invalidSampleCount);
  Serial.printf("sensor_state=%s\n", (!hasSample || sensorStale) ? "STALE_OR_NO_DATA" : "FRESH");
  Serial.printf("ai_state=%s\n", alarmActive ? "ALARM" : "NORMAL");
  if (hasSample) {
    Serial.printf("last_sample_age_ms=%lu\n", millis() - lastSampleMs);
  }
  Serial.println(F("network_dependency=NONE"));
}

void printHistory() {
  Serial.println(F("--- OSTATNIE ALARMY (RAM, od najstarszego) ---"));
  if (eventCount == 0) {
    Serial.println(F("Brak zapisanych epizodow alarmowych."));
    return;
  }
  const unsigned int first = (eventWriteIndex + EVENT_BUFFER_SIZE - eventCount) % EVENT_BUFFER_SIZE;
  for (unsigned int i = 0; i < eventCount; ++i) {
    const unsigned int index = (first + i) % EVENT_BUFFER_SIZE;
    const MonitorEvent &event = events[index];
    Serial.printf("event=%u uptime_ms=%lu sample=%lu distance=%ld threshold=%ld\n",
                  i + 1, event.uptimeMs, event.sampleNumber,
                  static_cast<long>(event.distance), static_cast<long>(event.threshold));
  }
}

void resetMonitorStats() {
  sampleCount = 0;
  anomalySampleCount = 0;
  alarmEpisodeCount = 0;
  invalidSampleCount = 0;
  eventWriteIndex = 0;
  eventCount = 0;
  consecutiveNormalSamples = 0;
  hasSample = false;
  sensorStale = false;
  lastSampleMs = 0;
  alarmActive = false;
  setAlarmIndicator(false);
  detector.reset();
  Serial.println(F("Lokalne liczniki i historia wyzerowane."));
}

bool parseCsvSample(char *line, float values[4]) {
  char *cursor = line;
  for (int i = 0; i < 4; ++i) {
    while (*cursor == ' ' || *cursor == '\t') ++cursor;
    if (*cursor == '\0') return false;
    char *end = nullptr;
    values[i] = strtof(cursor, &end);
    if (end == cursor || !isfinite(values[i])) return false;
    cursor = end;
    while (*cursor == ' ' || *cursor == '\t') ++cursor;
    if (i < 3) {
      if (*cursor != ',') return false;
      ++cursor;
    }
  }
  while (*cursor == ' ' || *cursor == '\t') ++cursor;
  return *cursor == '\0';
}

bool sampleInPlausibleRange(const float v[4]) {
  // Broad engineering sanity limits, not clinical acceptance limits.
  return v[0] >= -100.0f && v[0] <= 100.0f &&
         v[1] >= -10.0f && v[1] <= 60.0f &&
         v[2] >= 0.0f && v[2] <= 100.0f &&
         v[3] >= 0.0f && v[3] <= 10000.0f;
}

void addAlarmEvent(const EdgeAIResult &result) {
  MonitorEvent &event = events[eventWriteIndex];
  event.uptimeMs = millis();
  event.sampleNumber = sampleCount;
  event.distance = result.distance;
  event.threshold = result.threshold;
  eventWriteIndex = (eventWriteIndex + 1) % EVENT_BUFFER_SIZE;
  if (eventCount < EVENT_BUFFER_SIZE) ++eventCount;
}

void handleSample(const float values[4]) {
  if (!sampleInPlausibleRange(values)) {
    ++invalidSampleCount;
    Serial.println(F("INPUT_ERROR: probka poza szerokim zakresem kontrolnym; odrzucono."));
    return;
  }

  // Do not calculate a delta across a long communication/sensor gap.
  if (sensorStale) {
    detector.reset();
    Serial.println(F("INFO: wznowienie probek; zresetowano historie roznic modelu."));
  }

  const EdgeAIResult result = detector.evaluate(values[0], values[1], values[2], values[3]);
  ++sampleCount;
  lastSampleMs = millis();
  hasSample = true;
  sensorStale = false;

  Serial.printf("SAMPLE,%lu,dp=%.2f,t=%.2f,rh=%.2f,flow=%.2f,distance=%ld,threshold=%ld,result=%s\n",
                sampleCount, values[0], values[1], values[2], values[3],
                static_cast<long>(result.distance), static_cast<long>(result.threshold),
                result.anomaly ? "ANOMALY" : "NORMAL");

  if (result.anomaly) {
    ++anomalySampleCount;
    consecutiveNormalSamples = 0;
    if (!alarmActive) {
      alarmActive = true;
      ++alarmEpisodeCount;
      addAlarmEvent(result);
      Serial.println(F("LOCAL_ALARM: wykryto anomalie telemetrii."));
      Serial.println(F("UWAGA: alarm informacyjny; monitor nie steruje HVAC."));
    }
  } else {
    if (consecutiveNormalSamples < NORMAL_SAMPLES_TO_CLEAR) ++consecutiveNormalSamples;
    if (alarmActive && consecutiveNormalSamples >= NORMAL_SAMPLES_TO_CLEAR) {
      alarmActive = false;
      Serial.println(F("LOCAL_STATUS: powrot do stanu normalnego po 3 poprawnych probkach."));
    }
  }
  setAlarmIndicator(alarmActive);
}

void handleLine(char *line) {
  while (*line == ' ' || *line == '\t') ++line;
  while (strlen(line) > 0 && (line[strlen(line) - 1] == ' ' || line[strlen(line) - 1] == '\t')) {
    line[strlen(line) - 1] = '\0';
    if (strlen(line) == 0) break;
  }
  if (strcmp(line, "status") == 0) {
    printStatus();
  } else if (strcmp(line, "history") == 0) {
    printHistory();
  } else if (strcmp(line, "reset") == 0) {
    resetMonitorStats();
  } else if (strcmp(line, "help") == 0) {
    printHelp();
  } else {
    float values[4];
    if (!parseCsvSample(line, values)) {
      ++invalidSampleCount;
      Serial.println(F("INPUT_ERROR: oczekiwano 4 liczb: dp_pa,t_c,rh_pct,flow_m3h."));
      return;
    }
    handleSample(values);
  }
}

void setup() {
  Serial.begin(115200);
  startupMs = millis();
  inputBuffer[0] = '\0';
#if SMARTMED_ALARM_LED_PIN >= 0
  pinMode(SMARTMED_ALARM_LED_PIN, OUTPUT);
  setAlarmIndicator(false);
#endif
  Serial.println();
  Serial.println(F("Smart-Med Edge AI / ESP32 - LOKALNY MONITOR OFFLINE"));
  Serial.println(F("Inferencja i alarmy dzialaja bez Wi-Fi, MQTT i chmury."));
  Serial.println(F("Demo: podawaj probki przez USB/UART; wpisz help po komende."));
  Serial.println(F("Brak danych przez 10 s powoduje status STALE_OR_NO_DATA."));
  printHelp();
}

void loop() {
  while (Serial.available() > 0) {
    const char ch = static_cast<char>(Serial.read());
    if (ch == '\n' || ch == '\r') {
      if (inputLength > 0) {
        inputBuffer[inputLength] = '\0';
        handleLine(inputBuffer);
        inputLength = 0;
      }
    } else if (inputLength < INPUT_BUFFER_SIZE - 1) {
      inputBuffer[inputLength++] = ch;
    } else {
      inputLength = 0;
      ++invalidSampleCount;
      Serial.println(F("INPUT_ERROR: linia jest za dluga; odrzucono."));
    }
  }

  const bool noInitialData = !hasSample && (millis() - startupMs > SENSOR_TIMEOUT_MS);
  const bool sampleTimedOut = hasSample && !sensorStale && (millis() - lastSampleMs > SENSOR_TIMEOUT_MS);
  if ((noInitialData || sampleTimedOut) && !sensorStale) {
    sensorStale = true;
    Serial.println(F("LOCAL_WARNING: brak probek przez 10 s; sprawdz czujniki/lacze lokalne."));
  }
}
