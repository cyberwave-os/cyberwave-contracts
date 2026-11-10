"""Whether a simulated aircraft is airborne: the ``flight_state`` report both
simulators publish.

The real aircraft's driver (the DJI Android node, ``TelemetryPublisher``)
reports ``is_flying`` on ``cyberwave/twin/{uuid}/flight_state``
(``twin.flight_state.v1``) every 2 s with no change guard, so a reader can
expire the value when the reports stop, and publishes nothing while the
airborne state is not known. A simulator reports its own flight controller's
verdict the same way, tagged ``source_type: sim``. The backend files it under
``metadata.simulation_telemetry.status`` while the environment simulates, never
over the real aircraft's state, and the controller's flight badge reads it in
Simulate mode.

This module is the one place the payload and the cadence live, so MuJoCo
(cyberwave-sim) and Isaac (cyberwave-isaac-sim) cannot drift apart. Standard
library only.
"""

from __future__ import annotations

from typing import Any

#: Where the driver reports it, under ``cyberwave/twin/{uuid}/``.
FLIGHT_STATE_TOPIC = "flight_state"
#: The driver's ``FLIGHT_STATE_INTERVAL_MS``: an unchanged state is re-sent this
#: often, which is what keeps a reader's copy fresh.
FLIGHT_STATE_PERIOD_S = 2.0

_CLOCK_EPSILON_S = 1e-9


def flight_state_payload(
    is_flying: bool, *, source_type: str, source_subtype: str, timestamp: float
) -> dict[str, Any]:
    """The ``twin.flight_state.v1`` message for an aircraft that is (not) airborne.

    ``source_subtype`` is the engine (``mujoco`` / ``isaac``), as every other
    simulator report carries it; the schema admits extra fields. No
    ``flight_mode``: a simulator has no autopilot mode to name.
    """
    return {
        "source_type": source_type,
        "source_subtype": source_subtype,
        "is_flying": bool(is_flying),
        "timestamp": float(timestamp),
    }


class FlightStateReporter:
    """When to send each twin's flight state, on the simulation clock.

    The first report and every change go out at once, so a takeoff or a
    touchdown reaches the UI on the step it happens. An unchanged state goes out
    every :data:`FLIGHT_STATE_PERIOD_S`, the driver's heartbeat. A twin whose
    state is unknown is simply not asked about, so it publishes nothing.
    """

    def __init__(self) -> None:
        self._sent: dict[str, tuple[float, bool]] = {}

    def due(self, twin_uuid: str, is_flying: bool, now: float) -> bool:
        """Whether to send *is_flying* for *twin_uuid* at *now*; records it if so."""
        flying = bool(is_flying)
        last = self._sent.get(twin_uuid)
        if (
            last is not None
            and now >= last[0]
            and flying == last[1]
            # Sim clocks sum float steps: 2.2 - 0.2 is 1.9999999999999998.
            and now - last[0] + _CLOCK_EPSILON_S < FLIGHT_STATE_PERIOD_S
        ):
            return False
        self._sent[twin_uuid] = (now, flying)
        return True

    def reset(self) -> None:
        """Forget what was sent (a scene reset): the next state goes out at once."""
        self._sent.clear()
