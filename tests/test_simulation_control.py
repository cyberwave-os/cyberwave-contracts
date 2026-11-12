"""Live external force and timestep requests for a running plant, on the wire."""

from __future__ import annotations

import ast
import math
import re
from pathlib import Path

import pytest

from cyberwave_contracts import simulation_control
from cyberwave_contracts.simulation import TIMING_DT_RANGE
from cyberwave_contracts.simulation_control import (
    IN_PLANT_CONTROL_KEY,
    IN_PLANT_CONTROL_VERSION,
    ForceRequest,
    ParamsRequest,
    SimulationControlError,
    parse_simulation_force,
    parse_simulation_params,
    simulation_force_payload,
    simulation_force_topic,
    simulation_params_payload,
    simulation_params_topic,
    supports_in_plant_control,
)

ENV = "99999999-9999-4999-8999-999999999999"
RUN = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
TWIN = "55555555-5555-4555-8555-555555555555"


def test_standard_library_and_contracts_only() -> None:
    tree = ast.parse(Path(simulation_control.__file__).read_text())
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
    assert roots <= {
        "__future__",
        "collections",
        "cyberwave_contracts",
        "dataclasses",
        "math",
        "typing",
    }


def test_topics_are_environment_scoped_and_take_the_prefix() -> None:
    assert (
        simulation_force_topic(ENV) == f"cyberwave/environment/{ENV}/simulation/force"
    )
    assert (
        simulation_params_topic(ENV) == f"cyberwave/environment/{ENV}/simulation/params"
    )
    assert (
        simulation_force_topic(ENV, "dev/")
        == f"dev/cyberwave/environment/{ENV}/simulation/force"
    )
    assert simulation_params_topic(ENV, "dev/").startswith("dev/cyberwave/")


def test_force_round_trip_with_missing_axes_as_zero() -> None:
    payload = simulation_force_payload(RUN, "f-1", TWIN, {"x": 12, "z": -3.5})
    assert payload == {
        "version": IN_PLANT_CONTROL_VERSION,
        "simulation_id": RUN,
        "request_id": "f-1",
        "twin_uuid": TWIN,
        "force": {"x": 12.0, "y": 0.0, "z": -3.5},
    }
    assert parse_simulation_force(payload, RUN) == ForceRequest(
        "f-1", TWIN, (12.0, 0.0, -3.5)
    )
    # MuJoCo's route reads an axis left out as 0.
    sparse = {**payload, "force": {"y": 2}}
    assert parse_simulation_force(sparse, RUN) == ForceRequest(
        "f-1", TWIN, (0.0, 2.0, 0.0)
    )


def test_params_round_trip() -> None:
    payload = simulation_params_payload(RUN, "p-1", dt=0.002)
    assert payload == {
        "version": IN_PLANT_CONTROL_VERSION,
        "simulation_id": RUN,
        "request_id": "p-1",
        "dt": 0.002,
    }
    assert parse_simulation_params(payload, RUN) == ParamsRequest("p-1", 0.002)


@pytest.mark.parametrize(
    "payload",
    [
        "not a dict",
        None,
        {"version": 2, "simulation_id": RUN, "request_id": "x"},
        {"version": 1, "simulation_id": "another-run", "request_id": "x"},
        {"version": 1, "simulation_id": RUN},
        {"version": 1, "simulation_id": RUN, "request_id": ""},
    ],
)
def test_messages_not_addressed_to_this_run_are_ignored(payload) -> None:
    assert parse_simulation_force(payload, RUN) is None
    assert parse_simulation_params(payload, RUN) is None


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({"twin_uuid": None}, "twin_uuid"),
        ({"twin_uuid": ""}, "twin_uuid"),
        ({"force": [1, 2, 3]}, "object"),
        ({"force": {"x": 1, "w": 2}}, re.escape("unknown axes ['w']")),
        ({"force": {"x": "1"}}, "force.x"),
        ({"force": {"y": True}}, "force.y"),
        ({"force": {"z": math.inf}}, "force.z"),
        ({"force": {"x": math.nan}}, "force.x"),
    ],
)
def test_malformed_force_is_refused_with_the_reason(change, detail) -> None:
    payload = {**simulation_force_payload(RUN, "f-1", TWIN, {"x": 1.0}), **change}
    with pytest.raises(SimulationControlError, match=detail):
        parse_simulation_force(payload, RUN)


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({"dt": None}, "dt must be"),
        ({"dt": "0.01"}, "dt must be"),
        ({"dt": math.nan}, "dt must be"),
        ({"dt": TIMING_DT_RANGE[1] * 2}, "dt must be"),
        ({"dt": 0.0}, "dt must be"),
        ({"gravity": -9.81}, "unknown live parameters"),
    ],
)
def test_malformed_params_are_refused_with_the_reason(change, detail) -> None:
    payload = {**simulation_params_payload(RUN, "p-1", dt=0.01), **change}
    with pytest.raises(SimulationControlError, match=detail):
        parse_simulation_params(payload, RUN)


def test_dt_range_ends_are_accepted() -> None:
    low, high = TIMING_DT_RANGE
    for dt in (low, high):
        assert (
            parse_simulation_params(simulation_params_payload(RUN, "p", dt=dt), RUN).dt
            == dt
        )


def test_supports_in_plant_control() -> None:
    assert supports_in_plant_control({IN_PLANT_CONTROL_KEY: IN_PLANT_CONTROL_VERSION})
    assert supports_in_plant_control(
        {IN_PLANT_CONTROL_KEY: IN_PLANT_CONTROL_VERSION + 1}
    )
    assert not supports_in_plant_control({IN_PLANT_CONTROL_KEY: True})
    assert not supports_in_plant_control({IN_PLANT_CONTROL_KEY: "1"})
    assert not supports_in_plant_control({})
    assert not supports_in_plant_control(None)
