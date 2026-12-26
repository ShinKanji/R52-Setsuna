"""Bounded FW132 BOOT transport using existing firmware events.

Importing this module and constructing NativeBoot do not load WPD or open a
device. A caller must explicitly invoke boot_flow.run after its live checks.
Only the two dedicated BOOT events can change persistent device state. The
transport has no module upload, arbitrary write, setting save or retry path.
"""

from pathlib import Path
from types import SimpleNamespace
import sys

HERE = Path(__file__).resolve().parent
MODEL = "Canon EOS R5 Mark II"
FIRMWARE = "1.3.2"
MAIN_CANARIES = ((0xE0B2F744, 0xB94BDC00), (0xE0613C44, 0xD08FE0D4),
                 (0xE150F330, 0x91088273), (0xE0E3A24C, 0x94176A1D))
S1_CANARIES = ((0xE0100104, 0xE0C635CC), (0xE0100124, 0xE0C90624),
               (0xE0100130, 0xE0D12AA8))
IDLE_ZERO = (0x27ABDC, 0x27ABE4, 0x27AC08, 0x230B7C)
IPC_READY = 0x2CCB68
MAIN_WINDOW = tuple(range(0xE7FF8000, 0xE7FF8020, 4))
S1_WINDOW = tuple(range(0xE3FF8000, 0xE3FF8020, 4))


def _dependencies():
    """The existing standard property reader and packet encoder are reused."""
    sys.path[:0] = [str(HERE / "usb"), str(HERE.parent / "installer")]
    from device_version import read_version
    from wpd_factory import Factory, open_camera, ole, EXT
    from r5m2_service_check import encode, Journal
    return SimpleNamespace(read_version=read_version, Factory=Factory,
                           open_camera=open_camera, ole=ole, EXT=EXT,
                           encode=encode, Journal=Journal)


class NativeBoot:
    def __init__(self, action, receipt_dir):
        if action not in ("status", "enable", "disable"):
            raise ValueError("Unsupported BOOT action")
        self.action = action
        self.receipt_dir = Path(receipt_dir)
        self._dep = self._factory = self._device = None
        self._com = self._started = self._handshake = self._closed = False
        self._ready = self._failed = self._prerequisite = self._stopped = False
        self._main_done = self._s1_done = self._main_attempted = self._s1_attempted = False
        self._reads = 0
        self._allowed = set()

    def _require_ready(self):
        if not self._ready or self._failed or self._closed:
            raise RuntimeError("BOOT session is not ready")

    def _events(self):
        """Build exact packets, including fixed read windows and one direction."""
        encode = self._dep.encode
        allowed = {(0x905C, encode("saitamatch", [v]), ())
                   for v in ("gunmafukaya", 479572, 2564816)}
        main = set(MAIN_WINDOW) | set(IDLE_ZERO) | {IPC_READY} | {a for a, _ in MAIN_CANARIES}
        sub = set(S1_WINDOW) | {a for a, _ in S1_CANARIES}
        calls = [("Peek32", [a]) for a in sorted(main)]
        calls += [(name, []) for name in ("FA_AllActivate", "IsFactoryMode", "InitializeFactoryIPC")]
        calls += [("ExecuteEventProcFactoryIPC", ["IsFactoryMode", 0])]
        calls += [("ExecuteEventProcFactoryIPC", ["Peek32", 1, a]) for a in sorted(sub)]
        if self.action != "status":
            name = "EnableBootDisk" if self.action == "enable" else "DisableBootDisk"
            calls += [("StopEVFDrive", []), (name, []),
                      ("ExecuteEventProcFactoryIPC", [name, 0])]
        allowed.update((0x9052, encode(name, args), (0, 0)) for name, args in calls)
        return allowed

    def _packet(self, opcode, data, params=()):
        if self._closed or self._failed or self._factory is None:
            raise RuntimeError("No active native BOOT session")
        if (opcode, data, tuple(params)) not in self._allowed:
            raise ValueError("Request is outside the fixed BOOT allowlist")
        ext = self._dep.EXT
        try:
            result = self._factory.command(14, [(1001, "u32", opcode),
                (1002, "params", params), (1007, "u64", len(data))])
            context = result.get(ext + ":1006")
            if not context:
                raise RuntimeError("Missing native transfer context")
            sent = self._factory.command(16, [(1006, "str", context),
                (1010, "u32", len(data)), (1012, "bytes", data)])
            if sent.get(ext + ":1011") != len(data):
                raise RuntimeError("Short native packet; no completion request sent")
            result = self._factory.command(17, [(1006, "str", context)])
            if result.get(ext + ":1003") != 0x2001:
                raise RuntimeError("Unexpected native PTP completion status")
            return result
        except Exception:
            self._failed = True
            raise

    def _event(self, name, args=(), expected=None):
        try:
            result = self._packet(0x9052, self._dep.encode(name, args), (0, 0))
            values = result.get(self._dep.EXT + ":1004")
            if not isinstance(values, (tuple, list)) or len(values) != 1:
                raise RuntimeError("Expected one native return value")
            value = values[0]
            if type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
                raise RuntimeError("Invalid native return value")
            if expected is not None and value != expected:
                raise RuntimeError("Native event did not confirm success")
            return value
        except Exception:
            self._failed = True
            raise

    def verify_identity(self, expected_device):
        if self._started or self._closed:
            raise RuntimeError("A native BOOT instance may be used only once")
        if not isinstance(expected_device, str) or not expected_device.strip():
            raise ValueError("A previously selected camera is required")
        self._started = True
        try:
            self._dep = _dependencies()
            identity = self._dep.read_version(expected=expected_device)
            if (identity.get("device") != expected_device or identity.get("model") != MODEL
                    or identity.get("version") != FIRMWARE or identity.get("compatible") is not True):
                raise RuntimeError("Camera identity or FW132 version mismatch")
            rc = self._dep.ole.CoInitializeEx(None, 0)
            if rc is not None and rc not in (0, 1):
                raise RuntimeError("COM initialization failed")
            self._com = True
            self._device = self._dep.open_camera(expected_id=expected_device)
            self._factory = self._dep.Factory(self._device, self._dep.Journal(self.receipt_dir / "usb.jsonl"))
            self._allowed = self._events()
            self._handshake = True
            for value in ("gunmafukaya", 479572, 2564816):
                self._packet(0x905C, self._dep.encode("saitamatch", [value]))
            for address, wanted in MAIN_CANARIES:
                if self._event("Peek32", [address]) != wanted:
                    raise RuntimeError("Main FW132 identity mismatch")
            if any(self._event("Peek32", [a]) != 0 for a in IDLE_ZERO):
                raise RuntimeError("Camera is not idle")
            self._event("FA_AllActivate", expected=0)
            self._event("IsFactoryMode", expected=0)
            # Original module prerequisite +0x20A0 targets E13D8600. Its
            # ready word is read at E13D8618 and set to 1 at E13D8748.
            # This read is fresh for each invocation, including a new process.
            ready = self._event("Peek32", [IPC_READY])
            if ready == 0:
                self._event("InitializeFactoryIPC", expected=0)
            elif ready != 1:
                raise RuntimeError("Unknown IPC initialization state")
            self._event("ExecuteEventProcFactoryIPC", ["IsFactoryMode", 0], expected=0)
            for address, wanted in S1_CANARIES:
                if self._event("ExecuteEventProcFactoryIPC", ["Peek32", 1, address]) != wanted:
                    raise RuntimeError("S1 FW132 identity mismatch")
            self._ready = True
            return dict(device_id=expected_device, model=MODEL, main_firmware=FIRMWARE,
                        s1_firmware=FIRMWARE, idle=True)
        except Exception:
            self._failed = True
            raise

    def read_states(self):
        self._require_ready()
        if self._reads != 0 and not (self._reads == 1 and self._main_done and self._s1_done):
            raise RuntimeError("Unexpected state read sequence")
        self._reads += 1
        return dict(main=[self._event("Peek32", [a]) for a in MAIN_WINDOW],
                    s1=[self._event("ExecuteEventProcFactoryIPC", ["Peek32", 1, a]) for a in S1_WINDOW])

    def prerequisite(self):
        self._require_ready()
        if self.action == "status" or self._reads != 1 or self._prerequisite:
            raise RuntimeError("Unexpected BOOT prerequisite sequence")
        self._prerequisite = True
        return True

    def stop_view(self):
        self._require_ready()
        if not self._prerequisite or self._stopped:
            raise RuntimeError("Unexpected viewfinder stop sequence")
        self._event("StopEVFDrive", expected=0)
        self._stopped = True
        return True

    def _direction(self, enabled):
        self._require_ready()
        if type(enabled) is not bool or self.action == "status" or enabled != (self.action == "enable"):
            raise ValueError("BOOT direction differs from the selected operation")
        return "EnableBootDisk" if enabled else "DisableBootDisk"

    def change_main(self, enabled):
        name = self._direction(enabled)
        if not self._stopped or self._main_attempted or self._reads != 1:
            raise RuntimeError("Unexpected Main BOOT request")
        self._main_attempted = True
        self._event(name, expected=0)
        self._main_done = True
        return True

    def change_s1(self, enabled):
        name = self._direction(enabled)
        if not self._main_done or self._s1_attempted or self._reads != 1:
            raise RuntimeError("Unexpected S1 BOOT request")
        self._s1_attempted = True
        self._event("ExecuteEventProcFactoryIPC", [name, 0], expected=0)
        self._s1_done = True
        return True

    def close(self):
        if self._closed:
            raise RuntimeError("Native BOOT session has already been closed")
        self._closed = True
        self._ready = False
        errors = []
        # Only communication teardown is allowed here, even after a partial change.
        if self._factory is not None and self._handshake:
            try:
                reply = self._factory.command(12, [(1001, "u32", 0x905D), (1002, "params", [])])
                if reply.get(self._dep.EXT + ":1003") != 0x2001:
                    raise RuntimeError("Vendor session termination failed")
            except Exception as exc:
                errors.append(exc)
        if self._device is not None:
            try:
                self._device.call(8, [])
            except Exception as exc:
                errors.append(exc)
            try:
                self._device.release()
            except Exception as exc:
                errors.append(exc)
            self._device = None
        if self._com:
            try:
                self._dep.ole.CoUninitialize()
            except Exception as exc:
                errors.append(exc)
            self._com = False
        if errors:
            raise RuntimeError("Communication teardown was not fully confirmed") from errors[0]
        return True
