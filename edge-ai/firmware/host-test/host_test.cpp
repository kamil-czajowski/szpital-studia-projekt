#include <iostream>
#include "../edge_ai_esp32/EdgeAIDetector.h"

static bool is_alarm(float dp, float temp, float humidity, float airflow) {
    EdgeAIDetector detector;
    for (int i = 0; i < 50; ++i) detector.evaluate(15.0f, 20.0f, 50.0f, 2400.0f);
    return detector.evaluate(dp, temp, humidity, airflow).anomaly;
}

int main() {
    EdgeAIDetector normalDetector;
    int normalAlarms = 0;
    for (int i = 0; i < 50; ++i) {
        if (normalDetector.evaluate(15.0f, 20.0f, 50.0f, 2400.0f).anomaly) ++normalAlarms;
    }
    const bool door = is_alarm(1.5f, 20.0f, 50.0f, 2400.0f);
    const bool fan = is_alarm(3.0f, 23.0f, 50.0f, 1350.0f);
    const bool humidifier = is_alarm(15.0f, 20.0f, 66.0f, 2400.0f);
    const bool spoof = is_alarm(2.0f, 20.0f, 50.0f, 2400.0f);

    std::cout << "normal_alarms=" << normalAlarms << "\n";
    std::cout << "door_open_detected=" << door << "\n";
    std::cout << "fan_failure_detected=" << fan << "\n";
    std::cout << "humidifier_failure_detected=" << humidifier << "\n";
    std::cout << "spoofed_pressure_detected=" << spoof << "\n";
    if (normalAlarms != 0 || !door || !fan || !humidifier || !spoof) return 1;
    return 0;
}
