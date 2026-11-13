"""When a plant's per-step physics audit is worth retaining, for every plant.

Both simulators (cyberwave-sim's MuJoCo runner and the Isaac plant) measure
physics on every step and post a ``{simulation_id, environment_uuid,
stream_instance_id, status, command_activity, physics_audit}`` envelope to the
workload's ``/simulation-audit``. The backend keeps the latest one. They post
on the same rule, so a controller sees the same evidence from either engine:

* never before a physics step was measured;
* at startup only when the plant reports a measured control interface, which
  lets a controller check the plant's output adapter before it commands;
* never while a controller command is in flight (one applied under
  :data:`QUIET_AFTER_COMMAND_S` ago): the snapshot is taken between command
  sequences, not in the middle of one;
* again only when :func:`retention_signature` changes: a new command
  sequence, or new plant-measured evidence below the command plane (contacts,
  wrenches, finiteness, tracked vehicles), or the final snapshot.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

#: A controller command applied this recently is still in flight.
QUIET_AFTER_COMMAND_S = 1.0


def retention_signature(envelope: Mapping[str, Any]) -> tuple[Any, ...] | None:
    """What a retained snapshot of ``envelope`` stands for; ``None``: not retainable now."""

    activity = envelope.get("command_activity") or []
    physics = envelope.get("physics_audit") or {}
    if not physics.get("observed_steps"):
        return None
    if (
        not activity
        and not physics.get("control_interfaces")
        and not physics.get("control_interfaces_changed")
    ):
        return None
    if any(
        type(entry.get("last_command_age_s")) not in (int, float)
        or entry["last_command_age_s"] < QUIET_AFTER_COMMAND_S
        for entry in activity
    ):
        return None
    identity = tuple(
        sorted(
            (entry["workload_uuid"], entry["session_uuid"], entry["command_count"])
            for entry in activity
        )
    )
    # Retain material plant-derived evidence changes even when no controller
    # command counter changes. Contacts and orchestrator wrenches happen below
    # the command plane, so an identity-only signature otherwise freezes the
    # startup snapshot forever.
    evidence = (
        bool(physics.get("external_wrenches_seen")),
        bool(physics.get("unaccounted_external_wrenches_seen")),
        bool(physics.get("all_states_finite", True)),
        json.dumps(physics.get("warnings", {}), sort_keys=True),
        tuple(
            (
                tuple(pair.get("twins") or ()),
                round(float(pair.get("minimum_separation_m") or 0.0), 3),
            )
            for pair in physics.get("tracked_body_pairs") or ()
        ),
        tuple(
            (
                tuple(pair.get("geoms") or ()),
                min(int(pair.get("samples") or 0), 2),
                round(float(pair.get("max_normal_force_n") or 0.0), 1),
            )
            for pair in physics.get("contact_pairs") or ()
        ),
        # An externally controlled vehicle's response keeps evolving after its
        # last contact; a collision-response verdict reads the retained
        # trailing window, so it must keep being retained. Whole simulated
        # seconds bound how often that happens.
        tuple(
            (
                body.get("twin"),
                body.get("first_contact_time_s") is not None,
                body.get("disturbance_time_s") is not None,
                int(float(body.get("final_time_s") or 0.0)),
            )
            for body in physics.get("tracked_bodies") or ()
        ),
    )
    return (
        identity,
        bool(physics.get("finished")),
        json.dumps(physics.get("control_interfaces", {}), sort_keys=True),
        bool(physics.get("control_interfaces_changed")),
        evidence,
    )
