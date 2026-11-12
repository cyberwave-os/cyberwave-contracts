"""Simulator log lines on the twin driver-log pipeline, as both simulators send them.

When a command does not move a twin, the only place that knows why is the
simulator: it holds the actuator map, the joint targets and the control
authority. Both simulators (cyberwave-sim's MuJoCo plant and the Isaac plant)
forward their control-path warnings onto the driver-log path that already exists
end to end:

    {prefix}cyberwave/twin/<uuid>/driverlog   (MQTT, ``type: "driver_log"``)
      -> Vector ``mqtt_twin_driver_log_updates`` / ``to_twintelemetry_driver_log``
      -> ``app_twindriverlog`` (``level`` is a first-class column)
      -> ``GET /api/v1/twins/{uuid}/logs``
      -> the environment workbench "Logs" tab

Vector drops a line unless the topic splits into exactly four parts with the
twin uuid third, ``type`` is the literal ``"driver_log"`` and ``message`` is a
non-empty string; :func:`driver_log_topic` and :func:`driver_log_payload` are
that shape.

Attribution: a record is published against the twin it names. The lines worth
surfacing are per-twin (this actuator, this target, this rejected command), and
the destination table is queried twin-first with no environment column. A
record naming no twin, or several, is dropped rather than fanned out to every
twin in the scene.

Standard library only: cyberwave-sim and the Isaac plant both import it.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Iterable
from typing import Any, Protocol

logger = logging.getLogger(__name__)

DRIVER_LOG_TYPE = "driver_log"

#: Only warnings and above by default: the lines that explain a command that did
#: not happen are warnings or errors, and INFO is mostly per-step bookkeeping
#: that would swamp the per-line pipeline.
DEFAULT_MIN_LEVEL = logging.WARNING

#: A canonical ``<32-hex>__joint`` prefix, or a bare uuid anywhere in the text.
#
# Lookarounds rather than ``\b``: the namespaced form is ``<32-hex>__joint``, and
# ``_`` is a word character, so there is no word boundary between the final hex
# digit and the separator -- ``\b`` silently matched nothing on exactly the lines
# this exists to attribute. Assert "not more hex" on each side instead.
_HEX32 = re.compile(r"(?<![0-9a-f])([0-9a-f]{32})(?![0-9a-f])")
_UUID = re.compile(
    r"\b([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b"
)


def driver_log_topic(prefix: str, twin_uuid: str) -> str:
    """The twin's driver-log topic; *prefix* is the SDK's topic prefix."""
    return f"{prefix or ''}cyberwave/twin/{twin_uuid}/driverlog"


def driver_log_payload(
    message: str,
    *,
    level: str,
    logger_name: str,
    source: str,
    container_name: str,
    timestamp: float | None = None,
) -> dict[str, Any]:
    """One driver-log line, as Vector's ``to_twintelemetry_driver_log`` reads it."""
    return {
        # Vector aborts on anything else; this is its routing key.
        "type": DRIVER_LOG_TYPE,
        "message": message,
        "level": level,
        "timestamp": time.time() if timestamp is None else timestamp,
        "container_name": container_name,
        "source": source,
        "logger": logger_name,
    }


def _dashed(hex32: str) -> str:
    return f"{hex32[0:8]}-{hex32[8:12]}-{hex32[12:16]}-{hex32[16:20]}-{hex32[20:32]}"


def twin_uuid_from_text(text: str) -> str | None:
    """Best-effort twin uuid for a log line.

    cyberwave-sim namespaces MJCF joints as ``<32-hex>__<joint>``, so most of its
    control-path messages carry the twin undashed; others log the dashed uuid.
    ``None`` means "not attributable", and the caller drops the line rather than
    guessing.
    """
    dashed = _UUID.search(text)
    if dashed:
        return dashed.group(1)
    hexed = _HEX32.search(text)
    if hexed:
        return _dashed(hexed.group(1))
    return None


def _uuids_in(text: str) -> list[str]:
    found = [m.group(1) for m in _UUID.finditer(text)]
    found += [_dashed(m.group(1)) for m in _HEX32.finditer(text)]
    return list(dict.fromkeys(found))


def twin_uuid_from_record(
    record: logging.LogRecord, known_twin: Callable[[str], bool] | None = None
) -> str | None:
    """The twin a record is about, or ``None`` when it names none or several.

    Looks at the format arguments in order before the whole message: the first
    argument naming a twin is the record's subject, while a later one may be a
    scene-wide list (every actuator, every twin) that names them all. Taking the
    first uuid of the whole text instead files a bare-name "no matching
    actuator" warning under whichever twin's joints sort first in that list.

    ``known_twin`` keeps only ids of twins the simulator has loaded. Workload,
    session and environment ids are uuid-shaped too, and filing a line under
    one writes a driver-log row no twin can ever show.
    """
    args = record.args if isinstance(record.args, tuple) else ()
    for part in [*(str(arg) for arg in args), record.getMessage()]:
        found = [u for u in _uuids_in(part) if known_twin is None or known_twin(u)]
        if found:
            return found[0] if len(found) == 1 else None
    return None


class Publisher(Protocol):
    """What the handler publishes through (an SDK MQTT client, a plant transport)."""

    topic_prefix: str

    def publish(self, topic: str, payload: dict[str, Any]) -> Any: ...


class DriverLogHandler(logging.Handler):
    """Publish qualifying log records to the twin driver-log topic.

    Never raises into the logging call: a broker hiccup must not take down the
    physics loop, and a failure to publish a log line is not worth a traceback
    that would itself try to log.
    """

    def __init__(
        self,
        mqtt: Publisher,
        *,
        source: str,
        container_name: str,
        min_level: int = DEFAULT_MIN_LEVEL,
        known_twin: Callable[[str], bool] | None = None,
    ) -> None:
        super().__init__(level=min_level)
        self._mqtt = mqtt
        self._known_twin = known_twin
        self._container_name = container_name
        self._source = source
        self._attached: list[logging.Logger] = []
        # Guard against a publish path that itself logs through a forwarded
        # logger, which would recurse until the stack ran out. A plain flag is
        # thread-safe here: ``Handler.handle`` runs ``emit`` under this
        # handler's RLock, so another thread waits rather than seeing it set;
        # only same-thread re-entry gets past the lock and hits the flag.
        self._publishing = False

    def emit(self, record: logging.LogRecord) -> None:
        if self._publishing:
            return
        try:
            twin_uuid = twin_uuid_from_record(record, self._known_twin)
            if not twin_uuid:
                return
            topic = driver_log_topic(getattr(self._mqtt, "topic_prefix", ""), twin_uuid)
            payload = driver_log_payload(
                record.getMessage(),
                level=record.levelname,
                logger_name=record.name,
                source=self._source,
                container_name=self._container_name,
            )
            self._publishing = True
            try:
                self._mqtt.publish(topic, payload)
            finally:
                self._publishing = False
        except Exception:  # noqa: BLE001 - a log line must never raise into the caller
            self._publishing = False

    def detach(self) -> None:
        """Remove this handler from every logger :func:`install_driver_log_forwarding`
        attached it to. A process that runs one simulation after another (the
        Isaac plant's tests, a supervisor) must not leave a handler bound to a
        closed client on its loggers."""
        for target in self._attached:
            target.removeHandler(self)
        self._attached.clear()


def install_driver_log_forwarding(
    mqtt: Publisher | None,
    *,
    loggers: Iterable[str],
    source: str,
    container_name: str,
    min_level: int = DEFAULT_MIN_LEVEL,
    known_twin: Callable[[str], bool] | None = None,
    handler_type: type[DriverLogHandler] = DriverLogHandler,
) -> DriverLogHandler | None:
    """Attach a forwarder to *loggers*. Idempotent per logger.

    A logger that already carries a :class:`DriverLogHandler` keeps it. ``None``
    for *mqtt* is a real state, not a caller mistake: a simulator may have no
    broker client, and nothing to publish through means nothing to install.
    """
    if mqtt is None:
        return None
    handler = handler_type(
        mqtt,
        source=source,
        container_name=container_name,
        min_level=min_level,
        known_twin=known_twin,
    )
    for name in loggers:
        target = logging.getLogger(name)
        if any(isinstance(h, DriverLogHandler) for h in target.handlers):
            continue
        target.addHandler(handler)
        handler._attached.append(target)
    if handler._attached:
        logger.info(
            "twin driver-log forwarding (%s) installed on %d logger(s) at %s+",
            source,
            len(handler._attached),
            logging.getLevelName(min_level),
        )
    return handler
