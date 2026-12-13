"""Tests of the ai-guard container logic. They need no broker, numpy or Docker."""
from pathlib import Path
import csv
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from guard.correlation import Correlation
from guard.crosscheck import check
from guard.detector import Detector
from guard.monitor import Monitor

MODEL = ROOT / "models" / "model_int8.json"
NETWORK = ROOT / "models" / "correlation_int8.json"
METRICS = ["dp_pa", "t_c", "rh_pct", "flow_m3h"]
NORMAL = [15.0, 20.0, 50.0, 2400.0]
# Real faults obey physics: pressure follows airflow, humidity follows temperature.
FAN = [4.7, 23, 41.6, 1350]
DOOR = [1.5, 20, 50, 2400]
HUMIDIFIER = [15, 20, 66, 2400]
WARMER_ROOM = [15, 25, 36.9, 2400]


def worst_mismatch(network, values):
    sample = dict(zip(METRICS, values))
    return max(network.mismatch(sample, network.predict(sample)).values())


class ModelTests(unittest.TestCase):
    def test_same_results_as_training_report(self):
        """The container must compute exactly what the metrics in the report were computed from."""
        detector, network = Detector(MODEL), Correlation(NETWORK)
        with (ROOT / "data/generated/test_labeled.csv").open(newline="", encoding="utf-8") as f:
            samples = list(csv.DictReader(f))
        with (ROOT / "reports/test_predictions.csv").open(newline="", encoding="utf-8") as f:
            expected = list(csv.DictReader(f))
        self.assertEqual(len(samples), len(expected))
        previous = None
        for row, report in zip(samples, expected):
            values = [float(row[m]) for m in METRICS]
            if row["sample_index"] == "0":
                previous = None
            self.assertEqual(detector.distance(values, previous), int(report["int32_distance"]))
            self.assertAlmostEqual(worst_mismatch(network, values), float(report["correlation_score"]), places=5)
            previous = values

    def test_network_learned_the_physics(self):
        """Nobody typed these relations in; they come from normal data only."""
        network = Correlation(NETWORK)
        self.assertEqual(network.partner, {"dp_pa": "flow_m3h", "flow_m3h": "dp_pa", "t_c": "rh_pct", "rh_pct": "t_c"})
        expected = network.predict(dict(zip(METRICS, FAN)))
        self.assertAlmostEqual(expected["dp_pa"], 15 * (1350 / 2400) ** 2, delta=0.5)
        self.assertAlmostEqual(network.predict(dict(zip(METRICS, WARMER_ROOM)))["rh_pct"], 36.9, delta=1)

    def test_network_accepts_real_changes_and_rejects_lies(self):
        network = Correlation(NETWORK)
        for values in (NORMAL, FAN, WARMER_ROOM, [15, 18, 56.7, 2400], [5.1, 20, 50, 1400]):
            self.assertLess(worst_mismatch(network, values), 1, values)
        for values in ([15, 21.2, 50, 2400], [15, 20, 45, 2400], [15, 20, 50, 2150], [12, 20, 50, 2400],
                       [15, 1000, 50, 2400], [15, 23, 41.6, 1350]):
            self.assertGreater(worst_mismatch(network, values), 1, values)


class GuardCase(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.monitor = Monitor(Detector(MODEL), Correlation(NETWORK), self.events.append)
        self.seq, self.now = 0, 0.0

    def send(self, values=NORMAL, times=1, seq=None, source="or1/gw-hvk-01", metrics=METRICS, **extra):
        for _ in range(times):
            self.now += 2
            if seq is None:
                self.seq += 1
            for metric, value in zip(metrics, values):
                payload = {"ts": "t", "v": value, "q": "good", "seq": seq or self.seq, **extra}
                self.monitor.message(source, metric, payload, self.now)
            self.monitor.tick(self.now)

    def alarms(self):
        return [(e["type"], e["cause"]) for e in self.events if e["type"] in ("alarm", "clear")]


class MonitorTests(GuardCase):
    def test_normal_operation_is_quiet(self):
        self.send(times=50)
        self.assertEqual(self.alarms(), [])
        self.assertEqual(self.monitor.sources["or1/gw-hvk-01"].samples, 50)

    def test_faults_raise_alarm_and_clear_after_three_normal_samples(self):
        for fault in (DOOR, FAN, HUMIDIFIER):
            with self.subTest(fault=fault):
                self.setUp()
                self.send(times=5)
                self.send(fault)
                self.assertEqual(self.alarms(), [("alarm", "anomaly")])
                self.send(times=3)  # the first one still jumps back by the size of the fault
                self.assertEqual(self.alarms(), [("alarm", "anomaly")])
                self.send()
                self.assertEqual(self.alarms(), [("alarm", "anomaly"), ("clear", "anomaly")])

    def test_stage4_attack_hides_a_real_pressure_drop(self):
        """Stage 4: the room is at 2 Pa, the attacker publishes a calming 15 Pa with an old seq."""
        self.send(times=5)
        self.send([2, 20, 50, 2400])
        self.send([15], seq=1, metrics=["dp_pa"])
        self.send([2, 20, 50, 2400])
        self.assertEqual(self.alarms(), [("alarm", "anomaly"), ("alarm", "old_seq")])
        self.assertEqual(self.monitor.sources["or1/gw-hvk-01"].values[0], 2)

    def test_injected_sample_with_plausible_value_is_caught_by_seq(self):
        self.send(times=5)
        self.send([14.8], seq=3, metrics=["dp_pa"])
        self.assertEqual(self.alarms(), [("alarm", "old_seq")])

    def test_silence_raises_alarm_once_and_restarted_gateway_recovers(self):
        self.send(times=5)
        for _ in range(60):
            self.now += 1
            self.monitor.tick(self.now)
        self.assertEqual(self.alarms(), [("alarm", "no_data")])
        self.seq = 0  # the gateway restarted and counts from 1 again
        self.send(times=3)
        self.assertEqual(self.alarms(), [("alarm", "no_data"), ("clear", "no_data")])

    def test_gateway_restarted_quickly_recovers(self):
        self.send(times=20)
        self.seq = 0
        self.send(times=15)
        self.assertEqual(self.alarms()[-1][0], "clear")

    def test_broken_values_raise_alarm(self):
        bad = [500, -1e9, 10 ** 400, float("nan"), float("inf"), "15", None, True, [15], {}]
        for value in bad:
            with self.subTest(value=str(value)[:20]):
                self.setUp()
                self.send(times=3)
                self.send([value], metrics=["dp_pa"])
                self.assertEqual(self.alarms(), [("alarm", "bad_value")])
        self.setUp()
        self.send(times=3)
        self.send(q="bad")
        self.assertEqual(self.alarms(), [("alarm", "bad_value")])

    def test_missing_seq_and_empty_payload_do_not_crash(self):
        for payload in ({}, {"v": 15, "q": "good"}, {"v": 15, "q": "good", "seq": "7"}):
            self.monitor.message("or1/gw-hvk-01", "dp_pa", payload, 1.0)
        self.monitor.message("or1/gw-hvk-01", "unknown_metric", {"v": 1}, 1.0)
        self.assertEqual(self.alarms(), [("alarm", "bad_value")])

    def test_lost_sample_is_a_warning_not_an_alarm(self):
        self.send(times=3)
        self.seq += 1
        self.send(times=3)
        self.assertEqual(self.alarms(), [])
        self.assertEqual(sum(e["type"] == "gap" for e in self.events), 1)

    def test_rooms_are_independent(self):
        self.send(times=3)
        self.send([1.5, 20, 50, 2400], seq=1, source="or2/gw-hvk-01")
        self.send([1.5, 20, 50, 2400], seq=2, source="or2/gw-hvk-01")
        self.send([1.5, 20, 50, 2400], seq=3, source="or2/gw-hvk-01")
        self.assertEqual(self.monitor.sources["or1/gw-hvk-01"].alarms, {})
        self.assertEqual([c for c, _ in self.monitor.sources["or2/gw-hvk-01"].alarms.values()], ["mismatch"])

    def test_single_channel_source_gets_no_model_score(self):
        for seq, value in ((1, 15), (2, 2), (4, 15)):  # hvk01-post.sh sends dp_pa only
            self.send([value], seq=seq, source="or3/gw-hvk-01", metrics=["dp_pa"])
        self.assertIsNone(self.monitor.sources["or3/gw-hvk-01"].distance)
        self.assertEqual(self.alarms(), [])


class CrossCheckTests(GuardCase):
    """Is it the room or a false measurement?"""

    def details(self):
        return [e["detail"] for e in self.events if e["type"] == "alarm"]

    def test_only_temperature_jumps_to_1000(self):
        self.send(times=5)
        self.send([15, 1000, 50, 2400], times=10)  # 20 s: the sample is complete, so no "no data" alarm
        self.assertEqual(self.alarms(), [("alarm", "bad_value"), ("alarm", "mismatch")])
        self.assertIn("temperatura 20 → 1000 °C, a z pozostałych czujników wychodzi 20 °C", self.details()[1])
        self.assertEqual(self.monitor.sources["or1/gw-hvk-01"].false_metrics, {"t_c"})
        self.send(times=4)
        self.assertEqual(self.alarms()[2:], [("clear", "bad_value")])
        self.assertEqual(self.monitor.sources["or1/gw-hvk-01"].false_metrics, set())

    def test_false_value_inside_the_possible_range(self):
        for fake in ([15, 35, 50, 2400], [15, 22, 50, 2400], [15, 20, 0, 2400], [15, 20, 50, 0], [60, 20, 50, 2400],
                     [-20, 20, 50, 2400]):
            with self.subTest(fake=fake):
                self.setUp()
                self.send(times=5)
                self.send(fake, times=5)
                self.send(times=4)
                self.assertEqual(self.alarms(), [("alarm", "mismatch"), ("clear", "mismatch")])

    def test_real_faults_are_named(self):
        for fault, name in ((FAN, "wentylatora"), (DOOR, "otwarte drzwi"), (HUMIDIFIER, "nawilżacza"),
                            (WARMER_ROOM, "prawdziwa zmiana"), ([6.7, 20, 50, 1600], "tryb dyżurny")):
            with self.subTest(fault=name):
                self.setUp()
                self.send(times=5)
                self.send(fault, times=5)
                self.assertEqual(self.alarms(), [("alarm", "anomaly")])
                self.assertIn(name, self.details()[0])

    def test_lie_that_looks_normal_on_its_own(self):
        """21.2°C and 2150 m³/h are normal values. Only the other sensors give the lie away."""
        for fake, liar in (([15, 21.2, 50, 2400], "t_c"), ([15, 20, 50, 2150], "flow_m3h"), ([11, 20, 50, 2400], "dp_pa")):
            with self.subTest(fake=fake):
                self.setUp()
                self.send(times=5)
                self.send(fake, times=2)
                source = self.monitor.sources["or1/gw-hvk-01"]
                self.assertLess(source.scores[-1][0], 1)  # K-means saw only the jump, now it is calm again
                self.assertEqual(self.alarms(), [("alarm", "mismatch")])
                self.assertEqual(source.false_metrics, {liar})

    def test_fan_failure_masked_with_a_false_normal_pressure(self):
        """Temperature and humidity confirm that something happened, so the calm pressure is the lie."""
        self.send(times=5)
        self.send([15, 23, 41.6, 1350])  # masked from the start
        self.assertEqual(self.alarms(), [("alarm", "mismatch")])
        self.assertEqual(self.monitor.sources["or1/gw-hvk-01"].false_metrics, {"dp_pa"})
        self.send([15, 23, 41.6, 1350], times=3)
        self.assertEqual(self.alarms(), [("alarm", "mismatch"), ("alarm", "anomaly")])
        self.assertIn("wentylatora", self.details()[1])
        self.setUp()
        self.send(times=5)
        self.send(FAN, times=3)
        self.send([15, 23, 41.6, 1350])  # masked later
        self.assertEqual(self.alarms(), [("alarm", "anomaly"), ("alarm", "mismatch")])

    def test_real_fault_is_not_lost_behind_a_broken_sensor(self):
        self.send(times=5)
        self.send([15, 35, 50, 2400], times=3)
        self.send([4.7, 35, 41.6, 1350], times=3)
        self.assertEqual(self.alarms(), [("alarm", "mismatch"), ("alarm", "anomaly")])

    def test_slow_real_change_and_slow_sensor_drift(self):
        for follows, cause in ((True, "anomaly"), (False, "mismatch")):
            with self.subTest(humidity_follows=follows):
                self.setUp()
                self.send(times=5)
                for i in range(60):
                    t = 20 + i * 0.05
                    self.send([15, t, 50 - 3 * (t - 20) if follows else 50, 2400])
                self.assertEqual(self.alarms(), [("alarm", cause)])

    def test_single_wobble_at_the_threshold_is_not_an_alarm(self):
        self.send(times=5)
        for _ in range(5):
            for step in range(3):  # no jump: each step is small
                self.send([15 - 0.8 * step, 20, 50, 2400])
        self.assertEqual(self.alarms(), [])

    def test_injected_temperature_with_next_seq(self):
        """Attacker is faster than the gateway: the real value comes second and has a used seq."""
        self.send(times=5)
        self.send([35], metrics=["t_c"])
        self.send(seq=self.seq)
        self.assertEqual(self.alarms(), [("alarm", "old_seq"), ("alarm", "mismatch")])

    def test_first_sample_has_nothing_to_compare_with(self):
        self.send([15, 35, 50, 2400], times=3)
        self.assertEqual(self.alarms(), [("alarm", "mismatch")])
        self.assertEqual(self.monitor.sources["or1/gw-hvk-01"].false_metrics, {"t_c", "rh_pct"})  # one of these two

    def test_every_combination_gives_a_text(self):
        steps = {"dp_pa": (-40, 0, 2, 15, 60), "t_c": (0, 20, 25, 35, 1000), "rh_pct": (0, 37, 50, 66, 100),
                 "flow_m3h": (0, 1350, 2400, 5000)}
        network, samples = Correlation(NETWORK), [{}]
        for metric, values in steps.items():
            samples = [{**s, metric: v} for s in samples for v in values]
        for previous in samples[::7] + [None]:
            for now in samples:
                found = check(network, previous, now)
                self.assertTrue(found.text)
                self.assertFalse(found.false_metrics and found.fault)


if __name__ == "__main__":
    unittest.main()
