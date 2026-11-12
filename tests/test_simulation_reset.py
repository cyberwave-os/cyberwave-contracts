"""The in-place reset contract the backend and the Isaac plant share."""

from __future__ import annotations

import pytest

from cyberwave_contracts.simulation_reset import (
    IN_PLANT_RESET_KEY,
    IN_PLANT_RESET_VERSION,
    RESET_APPLIED_HISTORY,
    SIMULATION_RESET_APPLIED_KEY,
    parse_simulation_reset,
    reset_applied,
    reset_applied_payload,
    simulation_reset_payload,
    simulation_reset_topic,
    supports_in_plant_reset,
)

RUN = "6f1c1f9e-0000-4000-8000-000000000001"


def test_topic_is_per_environment_and_takes_the_sdk_prefix() -> None:
    assert (
        simulation_reset_topic("env-1")
        == "cyberwave/environment/env-1/simulation/reset"
    )
    assert (
        simulation_reset_topic("env-1", prefix="dev/")
        == "dev/cyberwave/environment/env-1/simulation/reset"
    )


def test_a_payload_round_trips_to_its_request_id() -> None:
    payload = simulation_reset_payload(RUN, "req-1")

    assert payload == {
        "version": IN_PLANT_RESET_VERSION,
        "simulation_id": RUN,
        "request_id": "req-1",
    }
    assert parse_simulation_reset(payload, RUN) == "req-1"


@pytest.mark.parametrize(
    "payload",
    [
        None,
        "reset",
        {"version": 2, "simulation_id": RUN, "request_id": "req-1"},
        {"version": 1, "simulation_id": "another-run", "request_id": "req-1"},
        {"version": 1, "simulation_id": RUN},
        {"version": 1, "simulation_id": RUN, "request_id": ""},
    ],
)
def test_a_reset_for_another_run_or_version_is_ignored(payload) -> None:
    assert parse_simulation_reset(payload, RUN) is None


@pytest.mark.parametrize(
    ("metadata", "supported"),
    [
        ({IN_PLANT_RESET_KEY: 1}, True),
        ({IN_PLANT_RESET_KEY: 2}, True),
        ({IN_PLANT_RESET_KEY: 0}, False),
        ({IN_PLANT_RESET_KEY: True}, False),
        ({IN_PLANT_RESET_KEY: "1"}, False),
        ({}, False),
        (None, False),
    ],
)
def test_support_is_what_the_plant_reported(metadata, supported) -> None:
    assert supports_in_plant_reset(metadata) is supported


def test_the_plant_confirms_a_reset_by_its_request_id() -> None:
    report = reset_applied_payload(["req-2"])
    assert report == {SIMULATION_RESET_APPLIED_KEY: ["req-2"]}
    assert reset_applied({"in_plant_reset": 1, **report}, "req-2")
    # A confirmation of an earlier reset is not one of this reset.
    assert not reset_applied(reset_applied_payload(["req-1"]), "req-2")
    assert not reset_applied({SIMULATION_RESET_APPLIED_KEY: "req-2"}, "req-2")
    assert not reset_applied({}, "req-2")
    assert not reset_applied(None, "req-2")


def test_a_later_reset_does_not_hide_an_earlier_ones_confirmation() -> None:
    """Two resets in flight at once: each request finds its own id."""
    report = reset_applied_payload(["req-1", "req-2"])
    assert reset_applied(report, "req-1")
    assert reset_applied(report, "req-2")


def test_the_report_keeps_only_the_latest_resets() -> None:
    ids = [f"req-{n}" for n in range(RESET_APPLIED_HISTORY + 3)]
    report = reset_applied_payload(ids)
    assert report[SIMULATION_RESET_APPLIED_KEY] == ids[-RESET_APPLIED_HISTORY:]
    assert not reset_applied(report, "req-0")
