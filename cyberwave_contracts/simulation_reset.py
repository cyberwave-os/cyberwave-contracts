"""In-plant simulation reset: how the backend resets a running plant without replacing it.

Reset puts every twin back at its Design placement and joint state. MuJoCo does it
by replacing the run (a CPU plant boots in seconds). An Isaac run replaced the same
way pays a cold Kit start on a GPU node, so a plant that can reset in place says so,
and the backend asks it to instead.

The plant advertises the protocol in its readiness report to the workload endpoint:
``{IN_PLANT_RESET_KEY: IN_PLANT_RESET_VERSION}`` (the backend merges report keys into
the workload's metadata). A plant that never reported it (an older image) is reset by
replacing the run, as before.

The backend then publishes one message on :func:`simulation_reset_topic` (the SDK's
topic prefix applies, as on every plant topic), with :func:`simulation_reset_payload`.
The plant:

* ignores a message whose ``simulation_id`` is not its own run (its workload uuid,
  which can differ from the ``stream_instance_id`` it publishes under), or whose
  ``version`` it does not speak;
* otherwise queues the reset for its next tick, as ``POST /simulations/reset`` does on
  a MuJoCo plant: the reset epoch advances, queued commands are dropped, every twin
  goes back to the bundle's initial state (joints, base pose, a fixed base moved by
  ``base_pose_set`` included) at rest, in-plant controllers, flight and gimbal state
  start over;
* restarts its run-duration accounting from the reset, so the run gets its whole
  requested duration again, as the fresh run a replacement would have started: it
  exits once it has simulated its duration *since the reset*. Its reported progress
  (``simulation_progress_sim_time_s`` / ``_steps``) keeps counting from the run's
  start and never goes backwards, because the backend drops an Isaac progress
  report that moves backwards as a late one, and would then judge the plant
  stalled;
* ignores a repeated ``request_id`` (MQTT may deliver a message twice);
* once it has applied the reset, on the tick that applies it, reports
  :func:`reset_applied_payload` to its workload endpoint, as it reports readiness:
  the ``request_id`` of each of the last :data:`RESET_APPLIED_HISTORY` resets it
  applied, oldest first. Two resets can be in flight at once (two teammates, or a
  script beside the UI), and the plant applies both on consecutive ticks; a report
  of the last one alone would overwrite the first one's confirmation before its
  request read it, and that request would replace a run that was reset.

The backend answers the reset only on that confirmation. The message travels over
MQTT, which can lose it (a plant reconnecting, a full queue), and an unconfirmed
reset must not be reported as done. A reset not confirmed within the backend's wait
is made by replacing the run, as for a plant that cannot reset in place; a plant
that applies it late is stopped by that replacement anyway.

Everything around the plant (stopping and restarting the environment's controllers,
cancelling workflow runs on the plant) stays with the backend, as for a replacement.
Standard library only: the backend and the Isaac plant both import it.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

#: Workload-metadata key a plant that resets in place reports at readiness.
IN_PLANT_RESET_KEY = "in_plant_reset"
#: The protocol version this module describes.
IN_PLANT_RESET_VERSION = 1
#: Workload-metadata key a plant reports once it has applied a reset: the
#: ``request_id`` of each reset it applied lately, oldest first.
SIMULATION_RESET_APPLIED_KEY = "simulation_reset_applied"
#: How many applied ``request_id`` values the plant reports.
RESET_APPLIED_HISTORY = 8


def simulation_reset_topic(environment_uuid: str, prefix: str = "") -> str:
    """The environment's reset topic (*prefix* is the SDK's ``CYBERWAVE_TOPIC_PREFIX``)."""
    return f"{prefix}cyberwave/environment/{environment_uuid}/simulation/reset"


def simulation_reset_payload(simulation_id: str, request_id: str) -> dict[str, Any]:
    """The reset message for run *simulation_id*; *request_id* deduplicates it."""
    return {
        "version": IN_PLANT_RESET_VERSION,
        "simulation_id": str(simulation_id),
        "request_id": str(request_id),
    }


def reset_applied_payload(request_ids: Iterable[str]) -> dict[str, Any]:
    """The plant's workload report of the resets it applied, *request_ids* oldest first.

    Only the last :data:`RESET_APPLIED_HISTORY` are reported.
    """
    applied = [str(request_id) for request_id in request_ids]
    return {SIMULATION_RESET_APPLIED_KEY: applied[-RESET_APPLIED_HISTORY:]}


def reset_applied(workload_metadata: Any, request_id: str) -> bool:
    """Whether the plant that reported *workload_metadata* has applied *request_id*."""
    if not isinstance(workload_metadata, dict):
        return False
    applied = workload_metadata.get(SIMULATION_RESET_APPLIED_KEY)
    return isinstance(applied, list) and str(request_id) in applied


def supports_in_plant_reset(workload_metadata: Any) -> bool:
    """Whether the plant that reported *workload_metadata* resets in place."""
    if not isinstance(workload_metadata, dict):
        return False
    version = workload_metadata.get(IN_PLANT_RESET_KEY)
    return (
        isinstance(version, int)
        and not isinstance(version, bool)
        and version >= IN_PLANT_RESET_VERSION
    )


def parse_simulation_reset(payload: Any, simulation_id: str) -> str | None:
    """The ``request_id`` of a reset addressed to run *simulation_id*, else ``None``."""
    if not isinstance(payload, dict):
        return None
    if payload.get("version") != IN_PLANT_RESET_VERSION:
        return None
    if str(payload.get("simulation_id") or "") != str(simulation_id):
        return None
    request_id = payload.get("request_id")
    return str(request_id) if request_id else None
