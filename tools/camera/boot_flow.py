"""Host-only BOOT state machine. This file has no device backend or live entry point.

The caller supplies a constructed, unopened lazy transport and a receipt sink. The sink
must durably persist its independent JSON-compatible snapshot before returning.
If a pre-request save fails, the corresponding change is never requested.

Transport contract
  verify_identity(expected_device) returns a mapping with device_id, model,
    main_firmware, s1_firmware and idle. Model is normalized by the backend to
    'Canon EOS R5 Mark II'; both firmware identities must be '1.3.2'. This method
    must perform fresh identity, firmware and idle checks for every operation.
  read_states() returns {'main': [eight u32], 's1': [eight u32]}. These are the
    existing 32-byte windows, with BOOT at index 1. Only the backend knows where.
  prerequisite(), stop_view(), change_main(enabled), change_s1(enabled), close()
    must return exactly True on confirmed success and otherwise return a failure
    or raise. The backend must not retry, widen requests or hide partial failure.
  close() only ends communication; it must not save settings or undo a change.

This model does not assert that any native entry point is registered or usable.
No actual transport may be attached until its interface and failure semantics
have been independently established. BOOT changes are persistent device changes.
"""

from copy import deepcopy
from typing import Callable, Mapping, Protocol


MODEL = "Canon EOS R5 Mark II"
FIRMWARE = "1.3.2"
ON, OFF = 0xFFFFFFFF, 0
CPUS = ("main", "s1")


class Transport(Protocol):
    def verify_identity(self, expected_device: str) -> Mapping: ...
    def read_states(self) -> Mapping: ...
    def prerequisite(self) -> bool: ...
    def stop_view(self) -> bool: ...
    def change_main(self, enabled: bool) -> bool: ...
    def change_s1(self, enabled: bool) -> bool: ...
    def close(self) -> bool: ...


class FlowError(RuntimeError):
    """A transport reply or sampled state did not satisfy the operation contract."""


def _states(value):
    if not isinstance(value, Mapping) or set(value) != set(CPUS):
        raise FlowError("Expected both CPU snapshots")
    result = {}
    for cpu in CPUS:
        words = value[cpu]
        if not isinstance(words, (list, tuple)) or len(words) != 8:
            raise FlowError("Expected an eight-word CPU snapshot")
        if any(type(word) is not int or not 0 <= word <= ON for word in words):
            raise FlowError("Snapshot contains an invalid u32")
        result[cpu] = list(words)
    return result


def _require_success(value):
    if value is not True:
        raise FlowError("Transport did not confirm success")


def run(action: str, expected_device: str, transport: Transport,
        sink: Callable[[dict], None]) -> dict:
    """Execute once and return a receipt, including failures and close failures.

    Invalid caller arguments raise before using transport or sink. Other errors
    become failed receipts. `completed` requires identity checks, state checks,
    successful close and successful final receipt persistence. A failed or absent
    final receipt cannot be promoted to success using an earlier snapshot.

    `mutation_requested` is conservative in the persisted pre-request record.
    `attempted_changes` identifies calls actually entered during this invocation.
    If a call raises, its side effect is unknown until a later separately
    authorized inspection. No recovery read, rollback or automatic retry occurs.
    `partial_change` is true only when the final read observed a split result;
    `partial_change_possible` also covers a request with an unverified outcome.
    """
    if action not in ("status", "enable", "disable"):
        raise ValueError("Unsupported BOOT action")
    if not isinstance(expected_device, str) or not expected_device.strip():
        raise ValueError("A previously selected device ID is required")
    if not callable(sink):
        raise TypeError("A durable receipt sink is required")

    desired = ON if action == "enable" else OFF if action == "disable" else None
    receipt = dict(
        action=action, expected_device=expected_device, firmware=FIRMWARE,
        completed=False, service_ended=False, receipt_saved=False,
        identity_verified=False, idle_verified=False, mutation_requested=False,
        attempted_changes=[], acknowledged_changes=[], confirmed_changes=[],
        state_uncertain=False, partial_change=False, partial_change_possible=False,
        before=None, after=None, desired=desired, pending_change=None,
        idempotent=False, status="in_progress", stage="prepared", errors=[],
        snapshot_scope="32 bytes per CPU; BOOT word at index 1",
        automatic_retry=False, automatic_rollback=False,
    )

    def error(exc, stage):
        receipt["errors"].append(dict(stage=stage, kind=type(exc).__name__, detail=str(exc)))

    def persist(stage):
        receipt["stage"] = stage
        # Never give a sink a mutable alias of the active state.
        sink(deepcopy(receipt))

    try:
        persist("prepared")
    except Exception as exc:
        error(exc, "persist_prepared")
        receipt.update(status="failed", stage="persist_prepared")
        return receipt

    verified = False
    try:
        receipt["stage"] = "verify_identity"
        identity = transport.verify_identity(expected_device)
        if not isinstance(identity, Mapping):
            raise FlowError("Identity is unavailable")
        if identity.get("device_id") != expected_device:
            raise FlowError("Camera changed since selection")
        if identity.get("model") != MODEL:
            raise FlowError("Camera model mismatch")
        if any(identity.get(cpu + "_firmware") != FIRMWARE for cpu in CPUS):
            raise FlowError("FW132 identity mismatch")
        if identity.get("idle") is not True:
            raise FlowError("Camera is not confirmed idle")
        receipt.update(wpd_device_id=identity["device_id"], identity_verified=True,
                       idle_verified=True)

        receipt["stage"] = "read_before"
        before = _states(transport.read_states())
        receipt["before"] = before
        flags = [before[cpu][1] for cpu in CPUS]
        if flags[0] != flags[1] or flags[0] not in (OFF, ON):
            raise FlowError("BOOT flags are unknown or inconsistent")
        persist("validated_before")
        if action == "status" or flags[0] == desired:
            receipt["idempotent"] = action != "status"
            receipt["after"] = deepcopy(before)
            verified = True
            persist("verified_unchanged")
        else:
            receipt["stage"] = "prerequisite"
            _require_success(transport.prerequisite())
            receipt["stage"] = "stop_view"
            _require_success(transport.stop_view())
            for cpu in CPUS:
                # The persisted intent precedes entry into the persistent call.
                receipt.update(mutation_requested=True, state_uncertain=True,
                               partial_change_possible=True, pending_change=cpu)
                persist("request_" + cpu)
                receipt["attempted_changes"].append(cpu)
                receipt["stage"] = "change_" + cpu
                method = transport.change_main if cpu == "main" else transport.change_s1
                _require_success(method(desired == ON))
                receipt["acknowledged_changes"].append(cpu)
                persist("acknowledged_" + cpu)

            receipt["stage"] = "read_after"
            after = _states(transport.read_states())
            receipt["after"] = after
            reached = [cpu for cpu in CPUS if after[cpu][1] == desired]
            receipt["confirmed_changes"] = reached
            receipt["partial_change"] = len(reached) == 1
            expected = deepcopy(before)
            for cpu in CPUS:
                expected[cpu][1] = desired
            if after != expected:
                raise FlowError("BOOT or adjacent words differ from the expected result")
            receipt.update(state_uncertain=False, partial_change_possible=False,
                           pending_change=None)
            verified = True
            persist("verified_after")
    except Exception as exc:
        error(exc, receipt["stage"])
        # A rejected pre-request log may precede the first transport call.
        if not receipt["attempted_changes"]:
            receipt.update(mutation_requested=False, state_uncertain=False,
                           partial_change_possible=False, pending_change=None)
    finally:
        try:
            receipt["stage"] = "close"
            _require_success(transport.close())
            receipt["service_ended"] = True
        except Exception as exc:
            error(exc, "close")

    receipt["completed"] = bool(verified and receipt["service_ended"] and not receipt["errors"])
    receipt["status"] = "complete" if receipt["completed"] else "failed"
    receipt["receipt_saved"] = True
    try:
        persist("finished")
    except Exception as exc:
        error(exc, "persist_finished")
        receipt.update(completed=False, status="failed", stage="persist_finished", receipt_saved=False)
    return receipt
