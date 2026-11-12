"""Live external force and timestep for a running plant, as MuJoCo's runner routes.

cyberwave-sim takes both on its runner HTTP API:

* ``POST /simulations/{id}/force`` (``{"twin_uuid", "force": {"x", "y", "z"}}``)
  adds a sustained world-frame force at the twin's root body origin. It is
  additive and persists every step until a later request cancels it with the
  opposite force (``runtime.session.apply_force``); a reset clears it.
* ``PATCH /simulations/{id}/params`` (``{"dt": float}``) changes the physics
  timestep after the next step (``runtime.session.update_sim_params``).

An Isaac plant has no HTTP API: it runs on the ``isaac-sim`` cloud node and its
only ingress is MQTT. It takes the same two requests on the environment topics
:func:`simulation_force_topic` and :func:`simulation_params_topic` (the SDK's
topic prefix applies, as on every plant topic), with :func:`simulation_force_payload`
and :func:`simulation_params_payload`, and reports ``{IN_PLANT_CONTROL_KEY:
IN_PLANT_CONTROL_VERSION}`` at readiness so a caller knows the plant takes them.

The plant ignores a message whose ``simulation_id`` is not its run (its workload
uuid), whose ``version`` it does not speak, or whose ``request_id`` it already
took (MQTT may deliver a message twice: a redelivered force would double it).

A message addressed to the plant that it cannot take (an unknown twin axis, a
non-finite component, a ``dt`` outside the start request's ``TIMING_DT_RANGE``)
raises :class:`SimulationControlError`: the plant refuses it and says why rather
than clamping it or dropping it unseen.

Standard library only: callers and the Isaac plant both import it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from cyberwave_contracts.simulation import TIMING_DT_RANGE

#: Workload-metadata key a plant that takes these requests reports at readiness.
IN_PLANT_CONTROL_KEY = "in_plant_control"
#: The protocol version this module describes.
IN_PLANT_CONTROL_VERSION = 1

_AXES = ("x", "y", "z")


class SimulationControlError(ValueError):
    """A request addressed to this run that cannot be taken; the message says why."""


@dataclass(frozen=True)
class ForceRequest:
    """Add *force* (N, world frame) at *twin_uuid*'s root body origin, until cancelled."""

    request_id: str
    twin_uuid: str
    force: tuple[float, float, float]


@dataclass(frozen=True)
class ParamsRequest:
    """Step at *dt* seconds from the step after the next."""

    request_id: str
    dt: float


def simulation_force_topic(environment_uuid: str, prefix: str = "") -> str:
    """The environment's external-force topic (*prefix*: ``CYBERWAVE_TOPIC_PREFIX``)."""
    return f"{prefix}cyberwave/environment/{environment_uuid}/simulation/force"


def simulation_params_topic(environment_uuid: str, prefix: str = "") -> str:
    """The environment's live-parameters topic (*prefix*: ``CYBERWAVE_TOPIC_PREFIX``)."""
    return f"{prefix}cyberwave/environment/{environment_uuid}/simulation/params"


def simulation_force_payload(
    simulation_id: str, request_id: str, twin_uuid: str, force: Mapping[str, float]
) -> dict[str, Any]:
    """The force request for run *simulation_id* (``force``: MuJoCo's ``{"x", "y", "z"}``)."""
    return {
        "version": IN_PLANT_CONTROL_VERSION,
        "simulation_id": str(simulation_id),
        "request_id": str(request_id),
        "twin_uuid": str(twin_uuid),
        "force": {axis: float(force.get(axis, 0.0)) for axis in _AXES},
    }


def simulation_params_payload(
    simulation_id: str, request_id: str, *, dt: float
) -> dict[str, Any]:
    """The live-parameters request for run *simulation_id*."""
    return {
        "version": IN_PLANT_CONTROL_VERSION,
        "simulation_id": str(simulation_id),
        "request_id": str(request_id),
        "dt": float(dt),
    }


def supports_in_plant_control(workload_metadata: Any) -> bool:
    """Whether the plant that reported *workload_metadata* takes these requests."""
    if not isinstance(workload_metadata, dict):
        return False
    version = workload_metadata.get(IN_PLANT_CONTROL_KEY)
    return (
        isinstance(version, int)
        and not isinstance(version, bool)
        and version >= IN_PLANT_CONTROL_VERSION
    )


def _addressed(payload: Any, simulation_id: str) -> str | None:
    """The ``request_id`` of a message of this version for run *simulation_id*."""
    if not isinstance(payload, dict):
        return None
    if payload.get("version") != IN_PLANT_CONTROL_VERSION:
        return None
    if str(payload.get("simulation_id") or "") != str(simulation_id):
        return None
    request_id = payload.get("request_id")
    return str(request_id) if request_id else None


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def parse_simulation_force(payload: Any, simulation_id: str) -> ForceRequest | None:
    """The force request addressed to run *simulation_id*; ``None`` when not addressed to it.

    An axis left out is 0, as MuJoCo's route reads it. A missing twin, an
    unknown axis or a non-numeric or non-finite component raises
    :class:`SimulationControlError`.
    """
    request_id = _addressed(payload, simulation_id)
    if request_id is None:
        return None
    twin_uuid = payload.get("twin_uuid")
    force = payload.get("force")
    if not isinstance(twin_uuid, str) or not twin_uuid:
        raise SimulationControlError("force request names no twin_uuid")
    if not isinstance(force, dict):
        raise SimulationControlError("force must be an object of x, y, z newtons")
    unknown = sorted(set(force) - set(_AXES))
    if unknown:
        raise SimulationControlError(f"force has unknown axes {unknown}")
    components: list[float] = []
    for axis in _AXES:
        value = _finite(force.get(axis, 0.0))
        if value is None:
            raise SimulationControlError(f"force.{axis} must be a finite number")
        components.append(value)
    return ForceRequest(
        request_id, twin_uuid, (components[0], components[1], components[2])
    )


def parse_simulation_params(payload: Any, simulation_id: str) -> ParamsRequest | None:
    """The live-parameters request addressed to run *simulation_id*; ``None`` when not
    addressed to it.

    ``dt`` is the one live parameter, as on MuJoCo, and the request must carry it
    within ``TIMING_DT_RANGE``, else :class:`SimulationControlError`.
    """
    request_id = _addressed(payload, simulation_id)
    if request_id is None:
        return None
    unknown = sorted(set(payload) - {"version", "simulation_id", "request_id", "dt"})
    if unknown:
        raise SimulationControlError(f"unknown live parameters {unknown}")
    dt = _finite(payload.get("dt"))
    low, high = TIMING_DT_RANGE
    if dt is None or not low <= dt <= high:
        raise SimulationControlError(
            f"dt must be a number between {low:g} and {high:g}, got {payload.get('dt')!r}"
        )
    return ParamsRequest(request_id, dt)
