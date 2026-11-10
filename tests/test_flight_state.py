"""The flight_state module: the report both simulators publish for a flying twin."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import jsonschema

from cyberwave_contracts import flight_state
from cyberwave_contracts.flight_state import (
    FLIGHT_STATE_PERIOD_S,
    FLIGHT_STATE_TOPIC,
    FlightStateReporter,
    flight_state_payload,
)

SCHEMA = json.loads(
    (
        Path(flight_state.__file__).parent / "schemas" / "twin.flight_state.v1.schema.json"
    ).read_text()
)


def test_standard_library_only() -> None:
    tree = ast.parse(Path(flight_state.__file__).read_text())
    roots = {
        (node.module if isinstance(node, ast.ImportFrom) else alias.name).split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    assert roots <= set(sys.stdlib_module_names) | {"__future__"}


def test_topic_is_the_contracts_topic() -> None:
    assert SCHEMA["x-mqtt-topic"] == f"cyberwave/twin/{{twin_uuid}}/{FLIGHT_STATE_TOPIC}"


def test_payload_is_a_valid_flight_state_report() -> None:
    for flying in (True, False):
        payload = flight_state_payload(
            flying, source_type="sim", source_subtype="mujoco", timestamp=1_700_000_000.5
        )
        jsonschema.validate(payload, SCHEMA)
        assert payload["is_flying"] is flying
        assert payload["source_type"] == "sim"


def test_is_flying_is_a_real_boolean() -> None:
    """The backend drops a non-boolean ``is_flying`` rather than coerce it."""
    payload = flight_state_payload(
        1,  # type: ignore[arg-type]
        source_type="sim",
        source_subtype="isaac",
        timestamp=0,
    )
    assert payload["is_flying"] is True
    assert isinstance(payload["timestamp"], float)


def test_reporter_sends_changes_at_once_and_heartbeats_at_the_driver_period() -> None:
    reporter = FlightStateReporter()
    assert reporter.due("t", False, 0.0)  # the first one at once
    assert not reporter.due("t", False, 0.5)  # unchanged: waits for the heartbeat
    assert reporter.due("t", True, 0.6)  # a takeoff goes out on the step it happens
    assert not reporter.due("t", True, 0.6 + FLIGHT_STATE_PERIOD_S / 2)
    assert reporter.due("t", True, 0.6 + FLIGHT_STATE_PERIOD_S)  # heartbeat
    assert reporter.due("u", True, 0.7)  # per twin
    assert reporter.due("v", False, 0.2)
    assert reporter.due("v", False, 2.2)  # 2.2 - 0.2 < 2.0 in floats; still on time


def test_reporter_sends_at_once_after_the_clock_goes_back() -> None:
    reporter = FlightStateReporter()
    assert reporter.due("t", True, 10.0)
    assert reporter.due("t", True, 0.0)  # a scene reset rewinds the sim clock
    reporter.reset()
    assert reporter.due("t", True, 0.05)
