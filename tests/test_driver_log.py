"""The driver-log line both simulators publish, against Vector's contract.

``to_twintelemetry_driver_log`` (``cyberwave-backend/compose/vector/vector.yaml``)
aborts a line unless the topic splits into exactly four parts with the twin uuid
third, ``type`` is ``"driver_log"`` and ``message`` is a non-empty string, and
nothing says why. cyberwave-sim's own tests (``tests/test_log_egress.py``) cover
its labels and wiring; these cover the shared shape.
"""

from __future__ import annotations

import ast
import logging
from pathlib import Path

from cyberwave_contracts import driver_log
from cyberwave_contracts.driver_log import (
    DriverLogHandler,
    driver_log_payload,
    driver_log_topic,
    install_driver_log_forwarding,
    twin_uuid_from_record,
)

TWIN = "a50b37be-742d-4724-8397-a97f92ba467c"
OTHER = "0a1b2c3d-0000-4000-8000-000000000000"


class FakeMqtt:
    def __init__(self, prefix: str = "local") -> None:
        self.topic_prefix = prefix
        self.sent: list[tuple[str, dict]] = []

    def publish(self, topic: str, payload: dict) -> bool:
        self.sent.append((topic, payload))
        return True


def _record(msg: str, *args: object) -> logging.LogRecord:
    return logging.LogRecord("plant", logging.WARNING, __file__, 1, msg, args, None)


def test_standard_library_only() -> None:
    tree = ast.parse(Path(driver_log.__file__).read_text())
    roots = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    assert roots <= {"__future__", "collections", "logging", "re", "time", "typing"}


def test_topic_and_payload_are_what_vector_accepts() -> None:
    topic = driver_log_topic("", TWIN)
    assert topic.split("/") == ["cyberwave", "twin", TWIN, "driverlog"]
    assert driver_log_topic("dev", TWIN) == f"devcyberwave/twin/{TWIN}/driverlog"
    payload = driver_log_payload(
        "trouble",
        level="WARNING",
        logger_name="plant",
        source="isaac",
        container_name="cyberwave-isaac-sim",
        timestamp=12.5,
    )
    assert payload == {
        "type": "driver_log",
        "message": "trouble",
        "level": "WARNING",
        "timestamp": 12.5,
        "container_name": "cyberwave-isaac-sim",
        "source": "isaac",
        "logger": "plant",
    }


def test_handler_labels_lines_with_its_simulator() -> None:
    mqtt = FakeMqtt()
    handler = DriverLogHandler(
        mqtt, source="isaac", container_name="cyberwave-isaac-sim"
    )
    log = logging.getLogger("cyberwave_contracts.tests.labels")
    log.handlers[:] = [handler]
    log.setLevel(logging.DEBUG)
    log.propagate = False
    log.warning("twin %s: target out of range", TWIN)
    # Below the handler's level: not forwarded.
    log.info("routine tick for %s", TWIN)
    log.handlers.clear()
    [(topic, payload)] = mqtt.sent
    assert payload["logger"] == "cyberwave_contracts.tests.labels"
    assert topic == f"localcyberwave/twin/{TWIN}/driverlog"
    assert payload["source"] == "isaac"
    assert payload["container_name"] == "cyberwave-isaac-sim"
    assert payload["message"] == f"twin {TWIN}: target out of range"


def test_only_known_twins_are_subjects() -> None:
    known = {TWIN}.__contains__
    record = _record("REJECTED twin=%s wl=%s", TWIN, OTHER)
    assert twin_uuid_from_record(record, known) == TWIN
    assert twin_uuid_from_record(_record("workload %s stopped", OTHER), known) is None
    # Two twins named in one argument: not attributable.
    assert twin_uuid_from_record(_record("%s", f"{TWIN} {OTHER}")) is None


def test_install_is_idempotent_and_detach_removes_it() -> None:
    name = "cyberwave_contracts.tests.driver_log"
    target = logging.getLogger(name)
    target.handlers.clear()
    first = install_driver_log_forwarding(
        FakeMqtt(), loggers=(name,), source="isaac", container_name="c"
    )
    second = install_driver_log_forwarding(
        FakeMqtt(), loggers=(name,), source="isaac", container_name="c"
    )
    assert first is not None and second is not None
    assert target.handlers == [first]
    first.detach()
    assert target.handlers == []
    # Once detached, the next simulator's handler goes on.
    third = install_driver_log_forwarding(
        FakeMqtt(), loggers=(name,), source="isaac", container_name="c"
    )
    assert target.handlers == [third]
    assert third is not None
    third.detach()
    assert (
        install_driver_log_forwarding(
            None, loggers=(name,), source="isaac", container_name="c"
        )
        is None
    )
