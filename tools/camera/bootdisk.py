"""FW1.3.2 native BOOT helper. Default invocation is an offline plan.

Only an explicit --run opens the existing camera transport. Changing BOOT is a
persistent device change through the two dedicated stock BOOT services.
"""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import threading

HERE = Path(__file__).resolve().parent
BACKEND = "native_boot_c1"


def parse():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("status", "enable", "disable"))
    p.add_argument("--run", action="store_true")
    p.add_argument("--camera-id")
    p.add_argument("--expected-wpd-id")
    p.add_argument("--out", type=Path)
    p.add_argument("--camera-cardless-idle", action="store_true")
    p.add_argument("--confirm-boot-change", "--accept-unvalidated-fw132-bootstrap",
                   dest="confirm_boot_change", action="store_true",
                   help="Confirm a persistent BOOT setting change")
    return p, p.parse_args()


class Receipt:
    """Save each intent on the PC before the transport receives it."""
    def __init__(self, path, operator):
        self.path = path
        self.operator = operator
        self.lock = threading.RLock()
        self.last = None
        self.finished = False

    def __call__(self, obj):
        with self.lock:
            item = deepcopy(obj)
            item.update(backend=BACKEND, original_module_used=False,
                        camera_id_operator=self.operator,
                        recorded_utc=datetime.now(timezone.utc).isoformat())
            if item.get("errors"):
                item["error"] = " | ".join(e["stage"] + ": " + e["detail"] for e in item["errors"])
            raw = (json.dumps(item, ensure_ascii=False, indent=2) + "\n").encode("utf8")
            temp = self.path.with_suffix(".pending")
            with temp.open("wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self.path)
            self.last = item

    def expired(self):
        with self.lock:
            if self.finished:
                return
            failed = deepcopy(self.last) if self.last else {}
            failed.update(completed=False, service_ended=False, status="timeout",
                          receipt_saved=False,
                          error="120 second deadline. Result uncertain. Do not retry automatically.")
            if failed.get("mutation_requested"):
                failed.update(state_uncertain=True, partial_change_possible=True)
            try:
                self(failed)
            finally:
                os._exit(124)


def main():
    parser, args = parse()
    if not args.run:
        print(json.dumps(dict(
            offline=True, action=args.action, firmware="1.3.2", backend=BACKEND,
            original_module_used=False, persistent_write=args.action != "status",
            hardware_tested=True,
            hardware_scope="Status, disable and enable with restart checks on one FW1.3.2 body through this CLI", required="Cardless idle body, explicit current request and a new PC output directory."
        )))
        return
    if not args.camera_id or args.out is None or not args.camera_cardless_idle:
        parser.error("--camera-id, --out and --camera-cardless-idle are required")
    if args.action != "status" and not args.confirm_boot_change:
        parser.error("The BOOT change requires explicit confirmation")
    dest = args.out.resolve()
    if dest.exists():
        parser.error("--out must be a new PC directory")
    if dest.drive.upper() not in ("C:", "D:", "E:", "F:"):
        parser.error("Use a PC output directory on C, D, E or F")
    sys.path[:0] = [str(HERE), str(HERE / "usb"), str(HERE.parent / "installer")]
    from boot_flow import run
    from boot_native import NativeBoot
    from device_version import read_version

    dest.mkdir(parents=True)
    sink = Receipt(dest / "receipt.json", args.camera_id)
    initial = dict(action=args.action, completed=False, service_ended=False,
                   mutation_requested=False, status="starting", errors=[])
    sink(initial)
    timer = threading.Timer(120, sink.expired)
    timer.daemon = True
    timer.start()
    result = initial
    try:
        expected = args.expected_wpd_id
        if not expected:
            identity = read_version()
            if identity.get("compatible") is not True or identity.get("version") != "1.3.2":
                raise ValueError("Read a compatible EOS R5 Mark II FW1.3.2 identity")
            expected = identity["device"]
        # Construction is inert. The flow rechecks this identity and current idle state.
        result = run(args.action, expected, NativeBoot(args.action, dest), sink)
        # A sink failure must not leave an earlier completed record as the result.
        if not result.get("receipt_saved"):
            raise IOError("Final BOOT receipt was not durably saved")
    except Exception as exc:
        failed = deepcopy(sink.last or initial)
        failed.update(completed=False, status="failed", error=str(exc))
        sink(failed)
        result = failed
    finally:
        with sink.lock:
            sink.finished = True
        timer.cancel()
    print(json.dumps(sink.last or result, ensure_ascii=False, indent=2))
    if not result.get("completed"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
