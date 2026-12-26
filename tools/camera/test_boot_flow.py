"""Pure in-memory verification. No camera, files, network or USB APIs are used."""

from copy import deepcopy
import unittest

try:
    from . import boot_flow as flow
except ImportError:
    import boot_flow as flow


class Fixture:
    def __init__(self, enabled=False):
        self.events = []
        self.saved = []
        self.failure = None
        self.fail_save = None
        self.non_success = None
        self.corrupt = None
        self.read_count = 0
        self.identity = dict(device_id="mock-R52", model=flow.MODEL,
                             main_firmware=flow.FIRMWARE, s1_firmware=flow.FIRMWARE,
                             idle=True)
        self.words = {"main": [17, flow.ON if enabled else flow.OFF, 21, 22, 23, 24, 25, 26],
                      "s1": [18, flow.ON if enabled else flow.OFF, 31, 32, 33, 34, 35, 36]}

    def sink(self, value):
        self.events.append("save:" + value["stage"])
        if value["stage"] == self.fail_save:
            raise OSError("simulated receipt failure")
        self.saved.append(value)

    def step(self, name):
        self.events.append(name)
        if self.failure == name:
            raise OSError("simulated " + name)
        return False if self.non_success == name else True

    def verify_identity(self, expected):
        assert expected == "mock-R52"
        self.step("identity")
        return deepcopy(self.identity)

    def read_states(self):
        self.read_count += 1
        self.step("read_before" if self.read_count == 1 else "read_after")
        states = deepcopy(self.words)
        if self.read_count == 2 and self.corrupt:
            self.corrupt(states)
        return states

    def prerequisite(self):
        return self.step("prerequisite")

    def stop_view(self):
        return self.step("stop_view")

    def change_main(self, enabled):
        # Persisted intent must already exist before the hypothetical side effect.
        assert self.saved[-1]["stage"] == "request_main"
        assert self.saved[-1]["mutation_requested"]
        self.words["main"][1] = flow.ON if enabled else flow.OFF
        return self.step("change_main")

    def change_s1(self, enabled):
        assert self.saved[-1]["stage"] == "request_s1"
        assert self.saved[-1]["mutation_requested"]
        self.words["s1"][1] = flow.ON if enabled else flow.OFF
        return self.step("change_s1")

    def close(self):
        return self.step("close")

    def run(self, action="enable"):
        return flow.run(action, "mock-R52", self, self.sink)


class BootFlowTests(unittest.TestCase):
    def assert_closed_once(self, f):
        self.assertEqual(f.events.count("close"), 1)

    def assert_no_change(self, f):
        self.assertNotIn("prerequisite", f.events)
        self.assertNotIn("stop_view", f.events)
        self.assertNotIn("change_main", f.events)
        self.assertNotIn("change_s1", f.events)

    def test_enable_and_disable(self):
        for enabled, action in ((False, "enable"), (True, "disable")):
            with self.subTest(action=action):
                f = Fixture(enabled)
                before = deepcopy(f.words)
                r = f.run(action)
                self.assertTrue(r["completed"] and r["service_ended"] and r["receipt_saved"])
                self.assertEqual(r["before"], before)
                self.assertEqual(r["after"], f.words)
                self.assertEqual(r["attempted_changes"], ["main", "s1"])
                self.assertEqual(r["acknowledged_changes"], ["main", "s1"])
                self.assertEqual(r["confirmed_changes"], ["main", "s1"])
                self.assertFalse(r["state_uncertain"] or r["partial_change_possible"])
                self.assertEqual(f.events, ["save:prepared", "identity", "read_before", "save:validated_before",
                                           "prerequisite", "stop_view", "save:request_main", "change_main",
                                           "save:acknowledged_main", "save:request_s1", "change_s1",
                                           "save:acknowledged_s1", "read_after", "save:verified_after",
                                           "close", "save:finished"])
                self.assertEqual(r, f.saved[-1])
                self.assertEqual(f.saved[0]["attempted_changes"], [])

    def test_status_and_idempotence_still_check_identity(self):
        for enabled in (False, True):
            for action in ("status", "enable" if enabled else "disable"):
                with self.subTest(enabled=enabled, action=action):
                    f = Fixture(enabled)
                    r = f.run(action)
                    self.assertTrue(r["completed"] and r["identity_verified"] and r["idle_verified"])
                    self.assertFalse(r["mutation_requested"])
                    self.assertEqual(r["idempotent"], action != "status")
                    self.assertEqual(r["before"], r["after"])
                    self.assertEqual(f.read_count, 1)
                    self.assert_no_change(f)
                    self.assert_closed_once(f)

    def test_stale_model_firmware_identity_and_non_idle_always_fail(self):
        for action in ("status", "enable", "disable"):
            for field, wrong in (("device_id", "other"), ("model", "other camera"),
                                 ("main_firmware", "1.4.0"), ("s1_firmware", "1.4.0"),
                                 ("idle", False), ("idle", 1)):
                with self.subTest(action=action, field=field, value=wrong):
                    f = Fixture(action == "enable")  # Already at target is still rejected.
                    f.identity[field] = wrong
                    r = f.run(action)
                    self.assertFalse(r["completed"])
                    self.assertEqual(f.read_count, 0)
                    self.assert_no_change(f)
                    self.assert_closed_once(f)

    def test_missing_identity_and_invalid_windows(self):
        for which in ("identity", "cpu", "count", "range", "boolean"):
            with self.subTest(which=which):
                f = Fixture()
                if which == "identity":
                    f.verify_identity = lambda _: None
                elif which == "cpu":
                    del f.words["s1"]
                elif which == "count":
                    f.words["main"].pop()
                elif which == "range":
                    f.words["main"][3] = flow.ON + 1
                else:
                    f.words["main"][3] = True
                r = f.run()
                self.assertFalse(r["completed"])
                self.assert_no_change(f)
                self.assert_closed_once(f)

    def test_unknown_or_inconsistent_initial_flags(self):
        for pair in ((0, flow.ON), (2, 2), (flow.ON, 17)):
            with self.subTest(pair=pair):
                f = Fixture()
                f.words["main"][1], f.words["s1"][1] = pair
                r = f.run()
                self.assertFalse(r["completed"] or r["mutation_requested"])
                self.assert_no_change(f)

    def test_failure_at_each_stage_does_not_retry_or_advance(self):
        stages = ("identity", "read_before", "prerequisite", "stop_view", "change_main", "change_s1", "read_after")
        for stage in stages:
            with self.subTest(stage=stage):
                f = Fixture()
                f.failure = stage
                r = f.run()
                self.assertFalse(r["completed"])
                self.assertEqual(f.events.count(stage), 1)
                self.assert_closed_once(f)
                completed_at = f.events.index(stage)
                self.assertEqual(f.events[completed_at + 1:], ["close", "save:finished"])
                self.assertEqual(r["state_uncertain"], stage in ("change_main", "change_s1", "read_after"))
                self.assertEqual(r["partial_change_possible"], r["state_uncertain"])
                self.assertFalse(r["automatic_retry"] or r["automatic_rollback"])
                if stage == "change_main":
                    self.assertEqual(f.words["main"][1], flow.ON)
                    self.assertEqual(f.words["s1"][1], flow.OFF)
                    self.assertEqual(r["acknowledged_changes"], [])
                if stage == "change_s1":
                    self.assertEqual(r["acknowledged_changes"], ["main"])

    def test_explicit_success_required(self):
        for stage in ("prerequisite", "stop_view", "change_main", "change_s1", "close"):
            with self.subTest(stage=stage):
                f = Fixture()
                f.non_success = stage
                r = f.run()
                self.assertFalse(r["completed"])
                self.assert_closed_once(f)
                if stage == "close":
                    self.assertFalse(r["service_ended"])

    def test_no_final_success_without_close(self):
        for action in ("status", "enable", "disable"):
            with self.subTest(action=action):
                f = Fixture()
                f.failure = "close"
                r = f.run(action)
                self.assertFalse(r["completed"] or r["service_ended"])
                self.assertEqual(r["errors"][-1]["stage"], "close")
                self.assert_closed_once(f)

    def test_before_request_persistence(self):
        for stage, expected_calls in (("prepared", []), ("validated_before", []),
                                      ("request_main", []), ("acknowledged_main", ["main"]),
                                      ("request_s1", ["main"]), ("acknowledged_s1", ["main", "s1"])):
            with self.subTest(stage=stage):
                f = Fixture()
                f.fail_save = stage
                r = f.run()
                self.assertFalse(r["completed"])
                self.assertEqual(r["attempted_changes"], expected_calls)
                self.assertEqual(r["state_uncertain"], bool(expected_calls))
                self.assertNotIn("read_after", f.events)
                if stage == "prepared":
                    self.assertEqual(f.events, ["save:prepared"])
                else:
                    self.assert_closed_once(f)

    def test_final_receipt_failure_is_not_success(self):
        f = Fixture()
        f.fail_save = "finished"
        r = f.run()
        self.assertFalse(r["completed"] or r["receipt_saved"])
        self.assertTrue(r["service_ended"])
        self.assertEqual(r["confirmed_changes"], ["main", "s1"])
        self.assertEqual(r["errors"][-1]["stage"], "persist_finished")

    def test_adjacent_words_and_both_flags_must_match(self):
        for cpu in flow.CPUS:
            for index in range(8):
                with self.subTest(cpu=cpu, index=index):
                    f = Fixture()
                    def corrupt(words, cpu=cpu, index=index):
                        words[cpu][index] = 0 if index == 1 else words[cpu][index] ^ 1
                    f.corrupt = corrupt
                    r = f.run()
                    self.assertFalse(r["completed"])
                    self.assertTrue(r["state_uncertain"])
                    self.assertEqual(r["partial_change"], index == 1)
                    self.assertEqual(f.read_count, 2)
                    self.assert_closed_once(f)

    def test_failure_and_close_failure_are_both_retained(self):
        f = Fixture()
        f.failure = "change_s1"
        f.non_success = "close"
        r = f.run()
        self.assertEqual([e["stage"] for e in r["errors"]], ["change_s1", "close"])
        self.assertFalse(r["completed"] or r["service_ended"])
        self.assertTrue(r["state_uncertain"])

    def test_invalid_request_has_no_io(self):
        f = Fixture()
        for action, device in (("reset", "mock-R52"), ("enable", ""), ("status", None)):
            with self.subTest(action=action, device=device), self.assertRaises(ValueError):
                flow.run(action, device, f, f.sink)
        self.assertEqual(f.events, [])


if __name__ == "__main__":
    unittest.main()
