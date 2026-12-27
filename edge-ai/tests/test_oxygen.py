"""Tests of the door + oxygen correlation (guard/oxygen.py). They need no broker, numpy or Docker."""
import random
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "Broker mqtt i symulator telemetrii" / "simulator"))

from app.oxygen import EVENTS, OxygenSite
from guard.alerts import ALERTS, ALL_CLEAR
from guard.monitor import BAD_VALUE, OLD_SEQ
from guard.oxygen import NO_DATA, PRESSURE, WITH_DOOR, OxygenModel, OxygenWatch

MODEL = ROOT / "models" / "oxygen_int8.json"
GAS, DOOR = "zsw-bo/esp-gaz-p-03", "serwerownia-ot/kd-srv-01"


class OxygenCase(unittest.TestCase):
    def setUp(self):
        random.seed(7)
        self.events, self.now, self.seq, self.door_seq = [], 0.0, 0, 0
        self.watch = OxygenWatch(OxygenModel(MODEL), self.events.append)
        self.site = OxygenSite()

    def alarms(self, kind="alarm"):
        return [e["event"] for e in self.events if e["type"] == kind]

    def simulate(self, seconds):
        """The lab simulator, one sample every 2 seconds."""
        for _ in range(seconds // 2):
            self.now += 2
            reading = self.site.read(2)
            if reading["door"]:
                self.watch.door(DOOR, reading["door"], self.now)
            self.watch.message(GAS, reading["pressure"], self.now)
            self.watch.tick(self.now)

    def send(self, value, samples=1, seq=None, q="good"):
        for _ in range(samples):
            self.now += 2
            self.seq = self.seq + 1 if seq is None else seq
            self.watch.message(GAS, {"ts": "t", "v": value, "u": "kPa", "q": q, "seq": self.seq}, self.now)

    def door(self, state, seq=None):
        self.door_seq = self.door_seq + 1 if seq is None else seq
        self.watch.door(DOOR, {"ts": "t", "state": state, "door": "D-OT-01", "seq": self.door_seq}, self.now)


class ScenarioTests(OxygenCase):
    """The buttons from the simulator panel."""

    def press(self, kind, seconds=300):
        self.simulate(60)
        self.site.trigger(kind)
        self.simulate(seconds)
        return self.alarms()

    def test_door_alone_is_normal(self):
        self.assertEqual(self.press("door"), [])

    def test_higher_demand_alone_is_normal(self):
        self.assertEqual(self.press("o2_demand"), [])

    def test_both_together_are_a_possible_attack(self):
        self.assertEqual(self.press("o2_door"), [WITH_DOOR])
        self.assertEqual(self.alarms("clear"), [WITH_DOOR])
        self.assertEqual(self.events[-1]["status"], ALL_CLEAR)

    def test_two_separate_clicks_work_like_the_attack_button(self):
        self.simulate(60)
        self.site.trigger("door")
        self.simulate(40)
        self.site.trigger("o2_demand")
        self.simulate(200)
        self.assertEqual(self.alarms(), [WITH_DOOR])

    def test_attack_uses_exactly_the_harmless_drop(self):
        """Otherwise the size of the drop, not the door, would give the attack away."""
        self.assertEqual(EVENTS["o2_door"]["dip"][1], EVENTS["o2_demand"]["dip"][1])

    def test_leak_is_a_failure_and_is_seen_before_the_plain_limit(self):
        self.simulate(60)
        self.site.trigger("o2_leak")
        while not self.alarms():
            self.simulate(2)
        self.assertEqual(self.alarms(), [PRESSURE])
        self.assertGreater(self.watch.sensors[GAS].pressure, self.site.pressure.alarm_low)

    def test_leak_with_an_open_door_reports_both(self):
        self.simulate(60)
        self.site.trigger("door")
        self.site.trigger("o2_leak")
        self.simulate(100)
        self.assertEqual(set(self.alarms()), {PRESSURE, WITH_DOOR})

    def test_quiet_day(self):
        self.simulate(24 * 3600)
        self.assertEqual(self.alarms(), [])


class WatchTests(OxygenCase):
    def test_everything_beyond_the_plain_limit_is_an_alarm(self):
        model = OxygenModel(MODEL)
        for pressure in [*range(0, 321), *range(480, 1001)]:
            for door in (False, True):
                self.assertGreater(model.score(pressure, door), 1, (pressure, door))

    def test_door_is_remembered_for_a_while_only(self):
        self.send(400, 5)
        self.door("open")
        self.door("closed")
        self.send(400, 30)     # 60 s later: still remembered
        self.send(380, 3)
        self.assertEqual(self.alarms(), [WITH_DOOR])
        self.send(400, 100)    # forgotten
        self.send(380, 3)
        self.assertEqual(self.alarms(), [WITH_DOOR])

    def test_alarm_lasts_until_the_pressure_is_back(self):
        self.send(400, 5)
        self.door("open")
        self.send(380, 5)
        self.door("closed")
        self.send(380, 200)    # the door was closed almost 7 minutes ago, the pressure is still low
        self.assertEqual(self.alarms("clear"), [])
        self.send(400, 5)
        self.assertEqual(self.alarms("clear"), [WITH_DOOR])

    def test_one_odd_sample_is_not_an_alarm(self):
        self.send(400, 5)
        self.send(360)
        self.send(400, 5)
        self.assertEqual(self.alarms(), [])

    def test_first_message_about_a_closed_door_is_not_a_visit(self):
        self.door("closed")
        self.send(380, 5)
        self.assertEqual(self.alarms(), [])

    def test_silence_broken_values_and_repeated_seq(self):
        self.send(400, 5)
        self.watch.tick(self.now + 11)
        self.send(400, 5)
        self.send("abc")
        self.send(400, 5)
        self.send(400, seq=2)
        self.assertEqual(self.alarms(), [NO_DATA, BAD_VALUE, OLD_SEQ])
        self.assertEqual(self.alarms("clear"), [NO_DATA, BAD_VALUE])

    def test_repeated_or_broken_door_message(self):
        """A recorded "closed" played back must not hide that the door is open."""
        self.door("closed")
        self.door("open")
        self.door("closed", seq=1)
        self.assertTrue(self.watch.door_open)
        self.door("ajar")
        self.assertEqual(self.alarms(), [OLD_SEQ, BAD_VALUE])
        self.watch.tick(self.now + 31)
        self.assertEqual(sorted(self.alarms("clear")), sorted([OLD_SEQ, BAD_VALUE]))

    def test_door_works_after_the_simulator_restarts(self):
        self.simulate(20)
        for _ in range(3):
            self.site.trigger("door")
            self.simulate(60)
        self.now += 60
        self.watch.tick(self.now)  # the pressure node was silent, so its numbering may start again
        self.site = OxygenSite()
        self.site.door_seq += 100  # restarted 100 s later
        self.simulate(20)
        self.site.trigger("o2_door")
        self.simulate(120)
        self.assertEqual(self.alarms(), [NO_DATA, WITH_DOOR])

    def test_every_alert_has_texts(self):
        for key in (PRESSURE, WITH_DOOR, NO_DATA):
            self.assertTrue(ALERTS[key].title and ALERTS[key].advice)


if __name__ == "__main__":
    unittest.main()
