"""Camera gimbal pitch: the command semantics both simulators run.

A drone's camera hangs on a stabilised gimbal. The real aircraft's driver (the
DJI Android node, ``DroneCommandManager``) takes these commands on
``cyberwave/twin/{uuid}/command``:

``gimbal_rotate`` / ``set_gimbal_pitch``
    Move to ``data.pitch`` degrees (positive up, 0 the horizon), ``mode``
    ``absolute`` (default) or ``relative`` (a delta from the current pitch),
    optionally over ``time`` / ``duration_sec`` / ``duration`` seconds. Empty
    data recenters: pitch 0, absolute -- the keyboard's recenter binding.
``gimbal_rotate_speed``
    Turn at ``data.pitch`` tenths of a degree per second, ``[-3599, 3599]``.
    A one-shot: it drives the gimbal for a short window, so sustained motion
    re-sends it. No ``pitch`` leaves the axis alone.
``gimbal_pitch_up`` / ``gimbal_pitch_down``
    The held J / N keys: 20 deg/s, refreshed at ~10 Hz by the keyboard.

Absolute targets clamp to the declared controllable tilt range. Stabilisation
is the simulator's half: the pitch here is relative to the horizon, never to
the airframe, so a banking or pitching drone does not swing the picture.

This module is the one place those rules live, so MuJoCo (cyberwave-sim) and
Isaac (cyberwave-isaac-sim) cannot drift apart. Standard library only.

The gimbal itself is declared on the camera sensor (``parameters.gimbal`` in
the universal schema, lifted to ``sensor["gimbal"]`` in twin capabilities), the
shape the DJI asset patches author::

    {"tilt_controllable": True,
     "controllable_range_degrees": {"tilt": [-90.0, 30.0]},
     "max_control_speed_degrees_per_s": {"tilt": 100.0}, ...}
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

GIMBAL_COMMANDS = frozenset(
    {
        "gimbal_rotate",
        "set_gimbal_pitch",
        "gimbal_rotate_speed",
        "gimbal_pitch_up",
        "gimbal_pitch_down",
    }
)

#: The driver's clamp until the aircraft reports its own range.
DEFAULT_TILT_RANGE_DEG = (-90.0, 30.0)
#: DJI's published maximum controllable gimbal speed.
DEFAULT_MAX_SPEED_DEG_S = 100.0
#: ``KEYBOARD_GIMBAL_PITCH_DECI_DEG_PER_SEC`` (200) in the Android driver.
KEYBOARD_PITCH_SPEED_DEG_S = 20.0
#: How long one speed command keeps the gimbal turning. The hardware halts
#: ~150 ms after the refresh stops; 0.2 s absorbs the keyboard's 10 Hz refresh
#: jitter over the network so a held key does not stutter.
RATE_HOLD_S = 0.2
#: MSDK ``KeyRotateBySpeed``'s bound, in 0.1 deg/s.
MAX_RATE_DECI_DEG_S = 3599.0

_RELATIVE_MODES = {"relative", "relative_angle", "rel"}
_DURATION_KEYS = ("time", "duration_sec", "duration")


class GimbalCommandError(ValueError):
    """Raised when a gimbal command's payload cannot be read."""


@dataclass(frozen=True)
class GimbalSpec:
    """The controllable tilt axis of one camera gimbal."""

    tilt_min_deg: float = DEFAULT_TILT_RANGE_DEG[0]
    tilt_max_deg: float = DEFAULT_TILT_RANGE_DEG[1]
    max_speed_deg_s: float = DEFAULT_MAX_SPEED_DEG_S

    def clamp(self, tilt_deg: float) -> float:
        return min(self.tilt_max_deg, max(self.tilt_min_deg, tilt_deg))


def gimbal_declaration(sensor: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The sensor's gimbal block, wherever the source put it.

    Twin capabilities lift it to ``sensor["gimbal"]``; the universal schema
    keeps it under ``parameters``; an exported scene bundle under ``params``.
    """
    candidates = [sensor.get("gimbal")]
    for key in ("parameters", "params"):
        nested = sensor.get(key)
        if isinstance(nested, Mapping):
            candidates.append(nested.get("gimbal"))
    for candidate in candidates:
        if isinstance(candidate, Mapping):
            return candidate
    return None


def gimbal_spec(sensor: Mapping[str, Any]) -> GimbalSpec | None:
    """The sensor's controllable tilt, or None when it has none to drive."""
    declaration = gimbal_declaration(sensor)
    if declaration is None:
        return None
    controllable = declaration.get("controllable_range_degrees")
    controllable = controllable if isinstance(controllable, Mapping) else {}
    tilt_controllable = declaration.get("tilt_controllable")
    if tilt_controllable is False or (
        tilt_controllable is None and "tilt" not in controllable
    ):
        return None
    mechanical = declaration.get("mechanical_range_degrees")
    mechanical = mechanical if isinstance(mechanical, Mapping) else {}
    declared = _range(controllable.get("tilt"))
    if declared is not None:
        low, high = declared
    else:
        # No controllable range: the driver's clamp, never wider than the hardware.
        low, high = DEFAULT_TILT_RANGE_DEG
        stops = _range(mechanical.get("tilt"))
        if stops is not None and max(low, stops[0]) < min(high, stops[1]):
            low, high = max(low, stops[0]), min(high, stops[1])
    speeds = declaration.get("max_control_speed_degrees_per_s")
    speed = _number(speeds.get("tilt")) if isinstance(speeds, Mapping) else None
    if speed is None or speed <= 0.0:
        speed = DEFAULT_MAX_SPEED_DEG_S
    return GimbalSpec(tilt_min_deg=low, tilt_max_deg=high, max_speed_deg_s=speed)


@dataclass(frozen=True)
class GimbalCommand:
    """One parsed gimbal command. All fields None is a no-op the sim accepts."""

    angle_deg: float | None = None
    relative: bool = False
    duration_s: float | None = None
    rate_deg_s: float | None = None
    hold_s: float = RATE_HOLD_S


def parse_gimbal_command(
    command: str, data: Mapping[str, Any] | None
) -> GimbalCommand | None:
    """The command as the driver reads it; None when *command* is not a gimbal one.

    Raises :class:`GimbalCommandError` for a pitch that is present but not a
    finite number: the driver would silently recenter, and a simulator should
    say what it refused instead.
    """
    if command not in GIMBAL_COMMANDS:
        return None
    data = data if isinstance(data, Mapping) else {}
    if command in ("gimbal_pitch_up", "gimbal_pitch_down"):
        sign = 1.0 if command == "gimbal_pitch_up" else -1.0
        return GimbalCommand(rate_deg_s=sign * KEYBOARD_PITCH_SPEED_DEG_S)
    if command == "gimbal_rotate_speed":
        deci = _field(data, "pitch")
        if deci is None:
            return GimbalCommand()
        deci = min(MAX_RATE_DECI_DEG_S, max(-MAX_RATE_DECI_DEG_S, deci))
        return GimbalCommand(rate_deg_s=deci / 10.0)
    pitch = _field(data, "pitch")
    duration = next(
        (value for key in _DURATION_KEYS if (value := _field(data, key)) is not None),
        None,
    )
    mode = str(data.get("mode") or "absolute").strip().lower()
    return GimbalCommand(
        angle_deg=0.0 if pitch is None else pitch,
        relative=mode in _RELATIVE_MODES,
        duration_s=duration if duration is not None and duration > 0.0 else None,
    )


class GimbalTilt:
    """One gimbal's pitch over simulation time.

    :meth:`command` on the ingress thread's schedule, :meth:`advance` from the
    physics step with the sim clock; not thread-safe on its own -- the caller
    holds its lock around both.
    """

    def __init__(self, spec: GimbalSpec) -> None:
        self.spec = spec
        self.reset()

    def reset(self) -> None:
        """Level, still: where the gimbal is at power-on."""
        self._tilt = self.spec.clamp(0.0)
        self._target: float | None = None
        self._speed = self.spec.max_speed_deg_s
        self._rate = 0.0
        self._rate_until = -math.inf
        self._last: float | None = None

    @property
    def tilt_deg(self) -> float:
        return self._tilt

    def command(self, command: GimbalCommand, now: float) -> None:
        self.advance(now)
        if command.rate_deg_s is not None:
            self._target = None
            self._rate = command.rate_deg_s
            self._rate_until = now + command.hold_s
        elif command.angle_deg is not None:
            base = self._tilt if command.relative else 0.0
            target = self.spec.clamp(base + command.angle_deg)
            self._rate_until = -math.inf
            self._target = target
            speed = self.spec.max_speed_deg_s
            if command.duration_s is not None:
                speed = min(speed, abs(target - self._tilt) / command.duration_s)
            self._speed = speed

    def advance(self, now: float) -> float:
        """Move to *now* (sim seconds) and return the pitch in degrees."""
        last, self._last = self._last, now
        if last is None or now <= last:
            return self._tilt
        if self._rate_until > last:
            turning = min(now, self._rate_until) - last
            self._tilt = self.spec.clamp(self._tilt + self._rate * turning)
        elif self._target is not None:
            step = self._speed * (now - last)
            error = self._target - self._tilt
            if abs(error) <= step:
                self._tilt, self._target = self._target, None
            else:
                self._tilt += math.copysign(step, error)
        return self._tilt


#: Where the real driver reports the gimbal (``TelemetryPublisher``), under
#: ``cyberwave/twin/{uuid}/``. The frontend forwards the latest one to control
#: plans as ``current_sensor_states``; the backend reads the pitch from it to
#: decide whether a nadir scan still has to tilt the camera.
GIMBAL_ATTITUDE_TOPIC = "gimbal/attitude"
#: The driver's telemetry rate (5 Hz): a changing pitch goes out no faster.
ATTITUDE_PERIOD_S = 0.2
#: A still gimbal is re-sent this often, so a client that subscribes later (the
#: topic is not retained) still learns where the camera points.
ATTITUDE_HEARTBEAT_S = 1.0


def gimbal_attitude_payload(
    pitch_deg: float, *, source_type: str, source_subtype: str, timestamp: float
) -> dict[str, Any]:
    """The driver's ``gimbal_attitude`` message for a stabilised gimbal at *pitch_deg*.

    Roll is 0: the gimbal holds the horizon. Yaw is left out. The driver sends
    the aircraft's compass yaw there, which the twin's own pose already carries
    in the simulator's frame, and no consumer reads it.
    """
    return {
        "source_type": source_type,
        "source_subtype": source_subtype,
        "type": "gimbal_attitude",
        "attitude": {"pitch": round(float(pitch_deg), 2), "roll": 0.0},
        "timestamp": timestamp,
    }


_CLOCK_EPSILON_S = 1e-9


class AttitudeReporter:
    """When to send each twin's gimbal attitude, on the simulation clock.

    A changed pitch goes out at most every :data:`ATTITUDE_PERIOD_S`, an unchanged
    one every :data:`ATTITUDE_HEARTBEAT_S`, and the first one at once.
    """

    def __init__(self) -> None:
        self._sent: dict[str, tuple[float, float]] = {}

    def due(self, twin_uuid: str, pitch_deg: float, now: float) -> bool:
        """Whether to send *pitch_deg* for *twin_uuid* at *now*; records it if so."""
        pitch = round(float(pitch_deg), 2)
        last = self._sent.get(twin_uuid)
        if last is not None and now >= last[0]:
            # Sim clocks sum float steps: 1.2 - 1.0 is 0.19999999999999996.
            elapsed = now - last[0] + _CLOCK_EPSILON_S
            if elapsed < ATTITUDE_PERIOD_S or (
                pitch == last[1] and elapsed < ATTITUDE_HEARTBEAT_S
            ):
                return False
        self._sent[twin_uuid] = (now, pitch)
        return True

    def reset(self) -> None:
        """Forget what was sent (a scene reset): the next pitch goes out at once."""
        self._sent.clear()


def _field(data: Mapping[str, Any], key: str) -> float | None:
    if key not in data or data[key] is None:
        return None
    value = _number(data[key])
    if value is None:
        raise GimbalCommandError(
            f"gimbal {key} must be a finite number, got {data[key]!r}"
        )
    return value


def _number(raw: Any) -> float | None:
    if isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _range(raw: Any) -> tuple[float, float] | None:
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        return None
    low, high = _number(raw[0]), _number(raw[1])
    if low is None or high is None or low >= high:
        return None
    return low, high
