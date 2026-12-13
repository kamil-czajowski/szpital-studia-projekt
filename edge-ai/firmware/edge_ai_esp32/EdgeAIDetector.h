#pragma once
#include <math.h>
#include <stdint.h>
#include "model_int8.h"

struct EdgeAIResult {
    bool anomaly;
    int32_t distance;
    int32_t threshold;
};

// Local-only detector. It has no Wi-Fi, MQTT, DNS or cloud dependency.
// Input order: dp_pa, t_c, rh_pct, flow_m3h.
class EdgeAIDetector {
public:
    EdgeAIDetector() { reset(); }

    void reset() {
        initialized_ = false;
        for (int i = 0; i < 4; ++i) previous_[i] = 0.0f;
    }

    EdgeAIResult evaluate(float dpPa, float temperatureC, float humidityPct, float airflowM3h) {
        const float raw[4] = {dpPa, temperatureC, humidityPct, airflowM3h};
        float feature[SMARTMED_FEATURE_COUNT];
        for (int i = 0; i < 4; ++i) {
            feature[i] = raw[i];
            const float delta = initialized_ ? raw[i] - previous_[i] : 0.0f;
            feature[i + 4] = delta;
            previous_[i] = raw[i];
        }
        initialized_ = true;

        int8_t quantized[SMARTMED_FEATURE_COUNT];
        for (int i = 0; i < SMARTMED_FEATURE_COUNT; ++i) {
            const float stddev = (fabsf(SMARTMED_FEATURE_STD[i]) < 1e-9f) ? 1.0f : SMARTMED_FEATURE_STD[i];
            const float standardized = (feature[i] - SMARTMED_FEATURE_MEAN[i]) / stddev;
            long q = lroundf(standardized / SMARTMED_INPUT_Q_SCALE);
            if (q > 127) q = 127;
            if (q < -127) q = -127;
            quantized[i] = static_cast<int8_t>(q);
        }

        int32_t bestDistance = INT32_MAX;
        for (int c = 0; c < SMARTMED_CENTROID_COUNT; ++c) {
            int32_t distance = 0;
            for (int f = 0; f < SMARTMED_FEATURE_COUNT; ++f) {
                const int32_t diff = static_cast<int32_t>(quantized[f]) -
                                     static_cast<int32_t>(SMARTMED_CENTROIDS_INT8[c][f]);
                distance += diff * diff;
            }
            if (distance < bestDistance) bestDistance = distance;
        }
        EdgeAIResult result;
        result.distance = bestDistance;
        result.threshold = SMARTMED_ANOMALY_THRESHOLD;
        result.anomaly = bestDistance > SMARTMED_ANOMALY_THRESHOLD;
        return result;
    }

private:
    bool initialized_;
    float previous_[4];
};
