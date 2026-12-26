"""No connected devices. Exercise the real bridge against an in-memory WPD peer."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot_native as native
import boot_flow


class MockWPD:
    EXT = "fixture"

    def __init__(self):
        self.identity = dict(device="fixture-R52", model=native.MODEL, version="1.3.2", compatible=True)
        self.initialized = self.uninitialized = self.opens = self.closed = self.released = 0
        self.wpd = self
        self.commands, self.events = [], []
        self.flags = dict(main=0, s1=0)
        self.changed = []
        self.fail_event = None
        self.fail_code = 1
        self.close_fail = False
        self.wpd_close_fail = False
        self.short_event = None
        self.bad_model = False
        self.wrong_canary = None
        self.busy = False
        self.swap = False
        self.bad_return = None
        self.ptp_fail = False
        self.change_then_fail = False
        self.neighbor_changed = False
        self.ipc_ready = 0
        self.ole = SimpleNamespace(CoInitializeEx=self.init, CoUninitialize=self.uninit)

    def init(self, *_):
        self.initialized += 1
        return 0

    def uninit(self):
        self.uninitialized += 1

    def read_version(self, expected=None):
        if expected != self.identity["device"]:
            raise RuntimeError("device changed")
        return dict(self.identity)

    def open_camera(self, expected_id=None):
        if self.swap or expected_id != self.identity["device"]:
            raise RuntimeError("camera changed after identity read")
        self.opens += 1
        return self

    def Journal(self, path):
        return []

    def Factory(self, device, log):
        assert device is self
        return self

    @staticmethod
    def encode(name, args=()):
        # Serialization itself is inherited unchanged from the existing encoder.
        # The fake wire format here makes each permitted request visible to tests.
        return json.dumps([name, list(args)], separators=(",", ":")).encode()

    def call(self, slot, args):
        assert (slot, args) == (8, [])
        self.closed += 1
        if self.wpd_close_fail:
            raise OSError("WPD close failed")

    def release(self):
        self.released += 1

    def command(self, step, fields):
        values = {key: value for key, _, value in fields}
        self.commands.append((step, values))
        if step == 12:
            assert values == {1001: 0x905D, 1002: []}
            return {"fixture:1003": 0 if self.close_fail else 0x2001}
        if step == 14:
            assert values[1001] in (0x9052, 0x905C)
            self.opcode = values[1001]
            self.packet_len = values[1007]
            return {"fixture:1006": "context"}
        if step == 16:
            assert values[1006] == "context" and values[1010] == self.packet_len
            self.event = json.loads(values[1012])
            return {"fixture:1011": self.packet_len - int(self.event[0] == self.short_event)}
        assert step == 17 and values == {1006: "context"}
        name, args = self.event
        self.events.append((name, args))
        if self.ptp_fail:
            return {"fixture:1003": 0x2005}
        if self.opcode == 0x905C:
            assert name == "saitamatch"
            return {"fixture:1003": 0x2001}
        cpu = "main"
        if name == "ExecuteEventProcFactoryIPC":
            cpu = "s1"
            name, count, *args = args
            assert count == len(args)
        if name == "Peek32":
            address, = args
            table = dict(native.MAIN_CANARIES if cpu == "main" else native.S1_CANARIES)
            if (cpu, address) == self.wrong_canary:
                value = 1
            elif address in table:
                value = table[address]
            elif address in native.IDLE_ZERO:
                value = int(self.busy)
            elif address == native.IPC_READY:
                value = self.ipc_ready
            else:
                windows = native.MAIN_WINDOW if cpu == "main" else native.S1_WINDOW
                assert address in windows
                index = windows.index(address)
                value = self.flags[cpu] if index == 1 else index + 200
                if index == 3 and self.neighbor_changed and self.changed:
                    value += 1
        elif name in ("EnableBootDisk", "DisableBootDisk"):
            assert not args
            self.changed.append(cpu)
            if (cpu, name) == self.fail_event:
                value = self.fail_code
                if self.change_then_fail:
                    self.flags[cpu] = 0xFFFFFFFF if name == "EnableBootDisk" else 0
            else:
                self.flags[cpu] = 0xFFFFFFFF if name == "EnableBootDisk" else 0
                value = 0
        else:
            assert name in ("FA_AllActivate", "IsFactoryMode", "InitializeFactoryIPC", "StopEVFDrive")
            assert not args
            value = self.fail_code if (cpu, name) == self.fail_event else 0
            if name == "InitializeFactoryIPC" and value == 0:
                self.ipc_ready = 1
        returned = self.bad_return if self.bad_return is not None else [value]
        return {"fixture:1003": 0x2001, "fixture:1004": returned}


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.peer = MockWPD()
        self.enterContext(patch.object(native, "_dependencies", return_value=self.peer))
        self.snapshots = []

    def execute(self, action="status"):
        self.transport = native.NativeBoot(action, Path("mock-host-output"))
        return boot_flow.run(action, "fixture-R52", self.transport, self.snapshots.append)

    def assert_closed(self):
        self.assertEqual((self.peer.closed, self.peer.released), (self.peer.opens, self.peer.opens))
        self.assertEqual(self.peer.initialized, self.peer.uninitialized)

    def test_import_and_construction_are_offline(self):
        with patch.object(native, "_dependencies", side_effect=AssertionError("device import")):
            obj = native.NativeBoot("status", "mock-output")
            self.assertTrue(obj.close())
        self.assertFalse(self.peer.opens)

    def test_status_has_no_boot_or_stop_request(self):
        receipt = self.execute()
        self.assertTrue(receipt["completed"])
        self.assertFalse(receipt["mutation_requested"])
        self.assertFalse(self.peer.changed)
        self.assertNotIn(("StopEVFDrive", []), self.peer.events)
        self.assertEqual(self.peer.events.count(("InitializeFactoryIPC", [])), 1)
        self.assert_closed()

    def test_enable_preserves_order_and_neighbors(self):
        receipt = self.execute("enable")
        self.assertTrue(receipt["completed"])
        self.assertEqual(receipt["confirmed_changes"], ["main", "s1"])
        self.assertEqual(self.peer.changed, ["main", "s1"])
        self.assertEqual(self.peer.flags, dict(main=0xFFFFFFFF, s1=0xFFFFFFFF))
        events = self.peer.events
        self.assertLess(events.index(("StopEVFDrive", [])), events.index(("EnableBootDisk", [])))
        self.assertLess(events.index(("EnableBootDisk", [])),
                        events.index(("ExecuteEventProcFactoryIPC", ["EnableBootDisk", 0])))
        self.assertEqual(events.count(("InitializeFactoryIPC", [])), 1)
        self.assert_closed()

    def test_disable_and_idempotence(self):
        self.peer.flags = dict(main=0xFFFFFFFF, s1=0xFFFFFFFF)
        receipt = self.execute("disable")
        self.assertTrue(receipt["completed"])
        self.assertEqual(self.peer.flags, dict(main=0, s1=0))
        self.assert_closed()
        self.peer.changed.clear()
        receipt = self.execute("disable")
        self.assertTrue(receipt["completed"] and receipt["idempotent"])
        self.assertFalse(self.peer.changed)

    def test_mismatch_before_vendor_open(self):
        for key, value in (("version", "1.4.0"), ("model", "other"), ("compatible", False)):
            with self.subTest(key=key):
                original = self.peer.identity[key]
                self.peer.identity[key] = value
                result = self.execute("enable")
                self.assertFalse(result["completed"])
                self.assertFalse(self.peer.opens or self.peer.changed)
                self.peer.identity[key] = original

    def test_swap_between_identity_and_open(self):
        self.peer.swap = True
        self.assertFalse(self.execute("enable")["completed"])
        self.assertFalse(self.peer.commands or self.peer.changed)
        self.assert_closed()

    def test_main_identity_and_busy_stop_before_ipc(self):
        for fault in ("identity", "busy"):
            with self.subTest(fault=fault):
                self.peer.events.clear()
                self.peer.wrong_canary = ("main", native.MAIN_CANARIES[0][0]) if fault == "identity" else None
                self.peer.busy = fault == "busy"
                self.assertFalse(self.execute("enable")["completed"])
                self.assertNotIn(("InitializeFactoryIPC", []), self.peer.events)
                self.assertFalse(self.peer.changed)
                self.assert_closed()

    def test_s1_identity_stops_before_change(self):
        self.peer.wrong_canary = ("s1", native.S1_CANARIES[0][0])
        self.assertFalse(self.execute("enable")["completed"])
        self.assertEqual(self.peer.events.count(("InitializeFactoryIPC", [])), 1)
        self.assertNotIn(("StopEVFDrive", []), self.peer.events)
        self.assertFalse(self.peer.changed)
        self.assert_closed()

    def test_inconsistent_or_unknown_boot_stops(self):
        for flags in (dict(main=0, s1=0xFFFFFFFF), dict(main=7, s1=7)):
            with self.subTest(flags=flags):
                self.peer.flags = flags
                self.assertFalse(self.execute("enable")["completed"])
                self.assertFalse(self.peer.changed)
                self.assert_closed()

    def test_preparation_failures_do_not_mutate(self):
        for event in ("FA_AllActivate", "IsFactoryMode", "InitializeFactoryIPC", "StopEVFDrive"):
            with self.subTest(event=event):
                self.peer.ipc_ready = 0
                self.peer.fail_event = ("main", event)
                self.assertFalse(self.execute("enable")["completed"])
                self.assertFalse(self.peer.changed)
                self.assert_closed()

    def test_ipc_ready_skips_initialization(self):
        self.peer.ipc_ready = 1
        self.assertTrue(self.execute()["completed"])
        self.assertNotIn(("InitializeFactoryIPC", []), self.peer.events)
        self.assertIn(("ExecuteEventProcFactoryIPC", ["IsFactoryMode", 0]), self.peer.events)
        self.assert_closed()

    def test_ipc_unknown_state_stops(self):
        self.peer.ipc_ready = 7
        self.assertFalse(self.execute("enable")["completed"])
        self.assertNotIn(("InitializeFactoryIPC", []), self.peer.events)
        self.assertFalse(self.peer.changed)
        self.assert_closed()

    def test_new_invocation_uses_live_ipc_ready_state(self):
        self.assertTrue(self.execute()["completed"])
        self.assertTrue(self.execute()["completed"])
        self.assertEqual(self.peer.events.count(("InitializeFactoryIPC", [])), 1)
        self.peer.ipc_ready = 0  # A later modeled camera startup.
        self.assertTrue(self.execute()["completed"])
        self.assertEqual(self.peer.events.count(("InitializeFactoryIPC", [])), 2)
        self.assert_closed()

    def test_only_zero_confirms_native_control_success(self):
        self.peer.fail_event = ("main", "EnableBootDisk")
        self.peer.fail_code = 2
        result = self.execute("enable")
        self.assertFalse(result["completed"])
        self.assertEqual(result["attempted_changes"], ["main"])
        self.assertTrue(result["state_uncertain"])
        self.assertEqual(self.peer.changed, ["main"])
        self.assert_closed()

    def test_partial_s1_failure_is_not_retried_or_read_back(self):
        self.peer.fail_event = ("s1", "EnableBootDisk")
        self.peer.change_then_fail = True
        result = self.execute("enable")
        self.assertFalse(result["completed"])
        self.assertEqual(result["acknowledged_changes"], ["main"])
        self.assertTrue(result["partial_change_possible"])
        self.assertIsNone(result["after"])
        self.assertEqual(self.peer.changed, ["main", "s1"])
        self.assertEqual(self.peer.events[-1], ("ExecuteEventProcFactoryIPC", ["EnableBootDisk", 0]))
        self.assert_closed()

    def test_changed_neighbor_fails_completion(self):
        self.peer.neighbor_changed = True
        result = self.execute("enable")
        self.assertFalse(result["completed"])
        self.assertIsNotNone(result["after"])
        self.assertTrue(result["state_uncertain"])
        self.assert_closed()

    def test_short_packet_not_completed(self):
        self.peer.short_event = "StopEVFDrive"
        result = self.execute("enable")
        self.assertFalse(result["completed"])
        self.assertFalse(self.peer.changed)
        self.assertNotIn(("StopEVFDrive", []), self.peer.events)
        self.assertEqual([step for step, _ in self.peer.commands[-3:]], [14, 16, 12])
        self.assert_closed()

    def test_bad_ptp_status(self):
        self.peer.ptp_fail = True
        self.assertFalse(self.execute("enable")["completed"])
        self.assertFalse(self.peer.changed)
        self.assert_closed()

    def test_malformed_native_return(self):
        for reply in ([], [0, 0], [True], [-1], [0x100000000], "0"):
            with self.subTest(reply=reply):
                self.peer.bad_return = reply
                self.assertFalse(self.execute("enable")["completed"])
                self.assertFalse(self.peer.changed)
                self.assert_closed()

    def test_teardown_failure_cannot_report_success(self):
        for field in ("close_fail", "wpd_close_fail"):
            with self.subTest(field=field):
                setattr(self.peer, field, True)
                result = self.execute()
                self.assertFalse(result["completed"] or result["service_ended"])
                self.assert_closed()
                setattr(self.peer, field, False)

    def test_action_order_direction_and_upload_restrictions(self):
        obj = native.NativeBoot("enable", "mock-host-output")
        obj.verify_identity("fixture-R52")
        with self.assertRaises(ValueError):
            obj._packet(0x905A, b"module", (0, 6))
        with self.assertRaises(ValueError):
            obj._packet(0x9052, self.peer.encode("Poke32", [0, 1]), (0, 0))
        with self.assertRaises(ValueError):
            obj._packet(0x9052, self.peer.encode("Peek32", [0]), (0, 0))
        with self.assertRaises(ValueError):
            obj.change_main(False)
        with self.assertRaises(RuntimeError):
            obj.change_s1(True)
        with self.assertRaises(RuntimeError):
            obj.change_main(True)
        obj.read_states()
        obj.prerequisite()
        with self.assertRaises(RuntimeError):
            obj.prerequisite()
        obj.stop_view()
        obj.change_main(True)
        with self.assertRaises(RuntimeError):
            obj.change_main(True)
        obj.change_s1(True)
        obj.read_states()
        with self.assertRaises(RuntimeError):
            obj.read_states()
        self.assertTrue(obj.close())
        with self.assertRaises(RuntimeError):
            obj.close()
        with self.assertRaises(RuntimeError):
            obj.verify_identity("fixture-R52")
        self.assert_closed()


if __name__ == "__main__":
    unittest.main()
