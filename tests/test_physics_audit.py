"""The shared physics-audit retention rule both plants post on."""

from __future__ import annotations

import copy

from cyberwave_contracts.physics_audit import QUIET_AFTER_COMMAND_S, retention_signature

TWIN = "00000000-0000-0000-0000-000000000001"


def _envelope(**physics: object) -> dict:
    audit = {
        "observed_steps": 10,
        "finished": False,
        "control_interfaces": {},
        "control_interfaces_changed": False,
        "external_wrenches_seen": False,
        "unaccounted_external_wrenches_seen": False,
        "all_states_finite": True,
        "warnings": {},
        "tracked_body_pairs": [],
        "contact_pairs": [],
        "tracked_bodies": [],
    }
    audit.update(physics)
    return {
        "command_activity": [
            {
                "workload_uuid": "w",
                "session_uuid": "s",
                "command_count": 3,
                "last_command_age_s": 2.0,
                "joints": [],
            }
        ],
        "physics_audit": audit,
    }


def test_nothing_before_a_measured_step() -> None:
    assert retention_signature(_envelope(observed_steps=0)) is None
    assert retention_signature({}) is None


def test_startup_needs_a_measured_control_interface() -> None:
    idle = _envelope()
    idle["command_activity"] = []
    assert retention_signature(idle) is None
    idle["physics_audit"]["control_interfaces"] = {TWIN: {"root_joint": "/World/drone"}}
    assert retention_signature(idle) is not None


def test_never_while_a_command_is_in_flight() -> None:
    envelope = _envelope()
    envelope["command_activity"][0]["last_command_age_s"] = QUIET_AFTER_COMMAND_S / 2
    assert retention_signature(envelope) is None
    envelope["command_activity"][0]["last_command_age_s"] = None
    assert retention_signature(envelope) is None


def test_signature_changes_with_commands_and_plant_evidence() -> None:
    base = _envelope()
    signature = retention_signature(base)
    assert signature == retention_signature(copy.deepcopy(base))

    more_commands = copy.deepcopy(base)
    more_commands["command_activity"][0]["command_count"] = 4
    assert retention_signature(more_commands) != signature

    contact = _envelope(
        contact_pairs=[
            {
                "geoms": ["/World/a", "/World/b"],
                "samples": 1,
                "max_normal_force_n": 9.81,
            }
        ]
    )
    assert retention_signature(contact) != signature

    finished = _envelope(finished=True)
    assert retention_signature(finished) != signature

    wrench = _envelope(external_wrenches_seen=True)
    assert retention_signature(wrench) != signature


def test_command_age_does_not_change_the_signature() -> None:
    later = _envelope()
    later["command_activity"][0]["last_command_age_s"] = 30.0
    assert retention_signature(later) == retention_signature(_envelope())
