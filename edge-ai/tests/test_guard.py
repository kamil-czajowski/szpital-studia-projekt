"""Tests of the ai-guard container logic. They need no broker, numpy or Docker."""
from pathlib import Path
import csv
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from guard.alerts import ALERTS, ALL_CLEAR
from guard.correlation import Correlation
from guard.detector import Detector
from guard.events import EventNetwork
from guard.monitor import Monitor
from src.lab_room import ATTACKS, FAILURES, MODES, LabRoom, calm_value, event_of

MODEL = ROOT / "models" / "model_int8.json"
NETWORK = ROOT / "models" / "correlation_int8.json"
EVENTS = ROOT / "models" / "events_int8.json"
METRICS = ["dp_pa", "t_c", "rh_pct", "flow_m3h"]
NORMAL = [15.0, 20.0, 50.0, 2400.0]
# Real faults obey physics: pressure follows airflow, humidity follows temperature.
FAN = [4.7, 23, 41.6, 1350]
WARMER_ROOM = [15, 25, 36.9, 2400]


def worst_mismatch(network, values):
    sample = dict(zip(METRICS, values))
    return max(map(abs, network.errors(sample, network.predict(sample)).values()))


class ModelTests(unittest.TestCase):
    def test_same_results_as_training_report(self):
        """The container must compute exactly what the metrics in the report were computed from."""
        detector, network, events = Detector(MODEL), Correlation(NETWORK), EventNetwork(EVENTS)
        with (ROOT / "data/generated/test_labeled.csv").open(newline="", encoding="utf-8") as f:
            samples = list(csv.DictReader(f))
        with (ROOT / "reports/test_predictions.csv").open(newline="", encoding="utf-8") as f:
            expected = list(csv.DictReader(f))
        self.assertEqual(len(samples), len(expected))
        history = []
        for row, report in zip(samples, expected):
            values = [float(row[m]) for m in METRICS]
            if row["sample_index"] == "0":
                history = []
            self.assertEqual(detector.distance(values, history[-1] if history else None), int(report["int32_distance"]))
            self.assertAlmostEqual(worst_mismatch(network, values), float(report["correlation_score"]), places=5)
            history = (history + [values])[-events.history:]
            if report["prediction"] == "1":
                sample = dict(zip(METRICS, values))
                found = events.probabilities(history, list(network.errors(sample, network.predict(sample)).values()))
                self.assertEqual(" ".join(e for e, p in found.items() if p > 0.5), report["recognized_events"])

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
        self.monitor = Monitor(Detector(MODEL), Correlation(NETWORK), EventNetwork(EVENTS), self.events.append)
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

    def watch(self, room, seconds):
        """The guard reads a simulated room for some time."""
        for _ in range(int(seconds / 2)):
            self.send(room.read())

    def alarms(self):
        return [(e["type"], e["event"]) for e in self.events if e["type"] in ("alarm", "clear")]

    def status(self):
        return next(e["status"] for e in reversed(self.events) if "status" in e)


class MonitorTests(GuardCase):
    def test_normal_operation_is_quiet(self):
        self.send(times=50)
        self.assertEqual(self.alarms(), [])
        self.assertEqual(self.monitor.sources["or1/gw-hvk-01"].samples, 50)

    def test_attack_clears_after_three_normal_samples(self):
        self.send(times=5)
        self.send([15, 35, 50, 2400], times=5)
        self.send(times=3)  # the first one still jumps back by the size of the lie
        self.assertEqual(self.alarms(), [("alarm", "false_t_c")])
        self.send()
        self.assertEqual(self.alarms(), [("alarm", "false_t_c"), ("clear", "false_t_c")])

    def test_stage4_attack_hides_a_real_pressure_drop(self):
        """Stage 4: the pressure is at 2 Pa, the attacker publishes a calming 15 Pa with an old seq."""
        self.send(times=5)
        self.send([2, 20, 50, 2400])
        self.send([15], seq=1, metrics=["dp_pa"])
        self.send([2, 20, 50, 2400], times=3)
        self.assertEqual({key for kind, key in self.alarms() if kind == "alarm"}, {"false_dp_pa", "old_seq"})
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
        self.assertEqual(self.alarms(), [("alarm", "no_data")])
        self.send()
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
        for seq in range(1, 6):
            self.send([1.5, 20, 50, 2400], seq=seq, source="or2/gw-hvk-01")
        self.assertEqual(self.monitor.sources["or1/gw-hvk-01"].alarms, {})
        self.assertNotEqual(self.monitor.sources["or2/gw-hvk-01"].alarms, {})

    def test_single_channel_source_gets_no_model_score(self):
        for seq, value in ((1, 15), (2, 2), (4, 15)):  # hvk01-post.sh sends dp_pa only
            self.send([value], seq=seq, source="or3/gw-hvk-01", metrics=["dp_pa"])
        self.assertIsNone(self.monitor.sources["or3/gw-hvk-01"].distance)
        self.assertEqual(self.alarms(), [])


class EventTests(GuardCase):
    """Is the event named correctly? reports/diagnosis.md has the same check on hundreds of rooms."""

    def test_every_panel_button_gets_its_own_name(self):
        for button in ATTACKS + FAILURES + MODES:
            with self.subTest(button=button):
                self.setUp()
                random.seed(1)
                room = LabRoom()
                self.watch(room, 120)
                self.assertEqual((self.alarms(), self.status()), ([], ALL_CLEAR))
                room.press(button)
                self.watch(room, 120)
                named = [key for kind, key in self.alarms() if kind == "alarm" and key != "bad_value"]
                self.assertEqual(named, [event_of(button)])

    def test_failure_ends_once_the_room_is_back_to_normal(self):
        random.seed(2)
        room = LabRoom()
        self.watch(room, 60)
        room.press("f_fan")
        self.watch(room, 120)
        self.assertEqual(self.status(), ALERTS["f_fan"].title)
        self.watch(room, 900)
        self.assertEqual(self.alarms(), [("alarm", "f_fan"), ("clear", "f_fan")])
        self.assertEqual(self.status(), ALL_CLEAR)

    def test_failure_hidden_by_an_attack_reports_both(self):
        random.seed(3)
        room = LabRoom()
        self.watch(room, 60)
        room.press("f_fan")
        room.forge("dp_pa", calm_value(room, "dp_pa"), 120)
        self.watch(room, 110)
        self.assertEqual(self.status(), f"{ALERTS['false_dp_pa'].title} + {ALERTS['f_fan'].title}")

    def test_attack_during_a_failure_ends_first(self):
        random.seed(4)
        room = LabRoom()
        self.watch(room, 60)
        room.press("f_heating")
        self.watch(room, 120)
        room.press("sensor35")
        self.watch(room, 6)
        self.assertEqual(self.status(), f"{ALERTS['false_t_c'].title} + {ALERTS['f_heating'].title}")
        self.watch(room, 20)
        self.assertEqual(self.status(), ALERTS["f_heating"].title)

    def test_impossible_value_is_an_attack_too(self):
        self.send(times=5)
        self.send([15, 1000, 50, 2400], times=10)  # 20 s: the sample is complete, so no "no data" alarm
        self.assertEqual(self.alarms(), [("alarm", "bad_value"), ("alarm", "false_t_c")])
        self.assertIn("temperatura 1000 °C, a z pozostałych czujników wychodzi 20 °C",
                      [e for e in self.events if e["type"] == "alarm"][1]["detail"])
        self.assertEqual(self.monitor.sources["or1/gw-hvk-01"].false_metrics, ["t_c"])
        self.send(times=4)
        self.assertEqual(self.monitor.sources["or1/gw-hvk-01"].alarms, {})
        self.assertEqual(self.status(), ALL_CLEAR)

    def test_false_values_that_are_not_in_the_panel(self):
        for fake, metric in (([15, 22, 50, 2400], "t_c"), ([15, 20, 0, 2400], "rh_pct"), ([15, 20, 50, 0], "flow_m3h"),
                             ([60, 20, 50, 2400], "dp_pa"), ([15, 20, 50, 2150], "flow_m3h"), ([11, 20, 50, 2400], "dp_pa")):
            with self.subTest(fake=fake):
                self.setUp()
                self.send(times=5)
                self.send(fake, times=5)
                self.send(times=4)
                self.assertEqual(self.alarms(), [("alarm", f"false_{metric}"), ("clear", f"false_{metric}")])

    def test_injected_temperature_with_next_seq(self):
        """Attacker is faster than the gateway: the real value comes second and has a used seq."""
        self.send(times=5)
        self.send([35], metrics=["t_c"])
        self.send(seq=self.seq)
        self.assertEqual(self.alarms(), [("alarm", "old_seq"), ("alarm", "false_t_c")])

    def test_single_lie_is_reported_even_when_its_name_is_uncertain(self):
        """One false sample leaves no time to confirm the name, but a clear mismatch must not be lost."""
        for certainty, name in ((0.9, "false_t_c"), (0.3, "mismatch")):
            self.setUp()
            self.monitor.events.probabilities = lambda history, errors: {
                **dict.fromkeys(self.monitor.events.events, 0.0), "false_t_c": certainty}
            self.send(times=5)
            self.send([15, 21.5, 50, 2400])
            self.assertEqual(self.alarms(), [])
            self.send(times=6)
            self.assertEqual(self.alarms(), [("alarm", name), ("clear", name)])

    def test_unknown_event_is_reported_as_unknown(self):
        self.send(times=5)
        self.monitor.events.probabilities = lambda history, errors: dict.fromkeys(self.monitor.events.events, 0.1)
        self.send([2, 25, 50, 1500], times=4)
        self.assertEqual(self.alarms(), [])
        self.send([2, 25, 50, 1500])
        self.assertEqual(self.alarms(), [("alarm", "mismatch")])

    def test_single_wobble_at_the_threshold_is_not_an_alarm(self):
        self.send(times=5)
        for _ in range(5):
            for step in range(3):  # no jump: each step is small
                self.send([15 - 0.8 * step, 20, 50, 2400])
        self.assertEqual(self.alarms(), [])

    def test_every_event_has_words_and_advice(self):
        for event in EventNetwork(EVENTS).events:
            self.assertTrue(ALERTS[event].title.startswith(("ATAK", "AWARIA", "TRYB")))
        for alert in ALERTS.values():
            self.assertTrue(alert.advice)


if __name__ == "__main__":
    unittest.main()
