"""The gimbal module: the DJI driver's command semantics, as both simulators run them."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

from cyberwave_contracts import gimbal
from cyberwave_contracts.gimbal import (
    ATTITUDE_HEARTBEAT_S,
    ATTITUDE_PERIOD_S,
    GIMBAL_ATTITUDE_TOPIC,
    AttitudeReporter,
    GimbalCommand,
    GimbalCommandError,
    GimbalSpec,
    GimbalTilt,
    gimbal_attitude_payload,
    gimbal_spec,
    parse_gimbal_command,
)

MINI_GIMBAL = {
    "stabilized_axes": ["tilt", "roll", "pan"],
    "mechanical_range_degrees": {"tilt": [-135.0, 80.0]},
    "controllable_range_degrees": {"tilt": [-90.0, 30.0]},
    "max_control_speed_degrees_per_s": {"tilt": 100.0},
    "tilt_controllable": True,
}


def test_standard_library_only() -> None:
    tree = ast.parse(Path(gimbal.__file__).read_text())
    roots = {
        (node.module if isinstance(node, ast.ImportFrom) else alias.name).split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    assert roots <= set(sys.stdlib_module_names) | {"__future__"}


# -- the declaration ----------------------------------------------------------------


@pytest.mark.parametrize(
    "sensor",
    [
        {"gimbal": MINI_GIMBAL},  # twin capabilities
        {"parameters": {"gimbal": MINI_GIMBAL}},  # universal schema
        {"params": {"gimbal": MINI_GIMBAL}},  # scene bundle
    ],
)
def test_spec_is_read_wherever_the_source_put_it(sensor: dict) -> None:
    assert gimbal_spec(sensor) == GimbalSpec(-90.0, 30.0, 100.0)


def test_no_gimbal_or_no_controllable_tilt_is_no_spec() -> None:
    assert gimbal_spec({"parameters": {"fovy": 60}}) is None
    assert gimbal_spec({"gimbal": {**MINI_GIMBAL, "tilt_controllable": False}}) is None
    assert gimbal_spec({"gimbal": {"stabilized_axes": ["tilt"]}}) is None


def test_spec_without_a_controllable_range_is_the_driver_clamp_within_the_stops() -> (
    None
):
    wide = {
        "tilt_controllable": True,
        "mechanical_range_degrees": {"tilt": [-135, 80]},
    }
    assert gimbal_spec({"gimbal": wide}) == GimbalSpec(-90.0, 30.0, 100.0)
    narrow = {**wide, "mechanical_range_degrees": {"tilt": [-60, 20]}}
    assert gimbal_spec({"gimbal": narrow}) == GimbalSpec(-60.0, 20.0, 100.0)
    bare = {"tilt_controllable": True, "controllable_range_degrees": {"tilt": [5, -5]}}
    assert gimbal_spec({"gimbal": bare}) == GimbalSpec(-90.0, 30.0, 100.0)


# -- parsing --------------------------------------------------------------------------


def test_empty_rotate_recenters() -> None:
    assert parse_gimbal_command("gimbal_rotate", {}) == GimbalCommand(angle_deg=0.0)
    assert parse_gimbal_command("gimbal_rotate", None) == GimbalCommand(angle_deg=0.0)


def test_rotate_reads_mode_and_each_duration_alias() -> None:
    for key in ("time", "duration_sec", "duration"):
        cmd = parse_gimbal_command(
            "set_gimbal_pitch", {"pitch": -45, key: 2, "mode": "REL"}
        )
        assert cmd == GimbalCommand(angle_deg=-45.0, relative=True, duration_s=2.0)
    assert (
        parse_gimbal_command("gimbal_rotate", {"pitch": "10", "mode": "x"}).relative
        is False
    )


def test_speed_is_tenths_of_a_degree_and_bounded() -> None:
    assert (
        parse_gimbal_command("gimbal_rotate_speed", {"pitch": 150}).rate_deg_s == 15.0
    )
    assert (
        parse_gimbal_command("gimbal_rotate_speed", {"pitch": -9999}).rate_deg_s
        == -359.9
    )
    assert parse_gimbal_command("gimbal_rotate_speed", {}) == GimbalCommand()


def test_keyboard_keys_are_twenty_degrees_a_second() -> None:
    assert parse_gimbal_command("gimbal_pitch_up", {}).rate_deg_s == 20.0
    assert parse_gimbal_command("gimbal_pitch_down", {}).rate_deg_s == -20.0


def test_other_commands_are_not_gimbal_commands() -> None:
    assert parse_gimbal_command("takeoff", {"pitch": 1}) is None


@pytest.mark.parametrize("pitch", ["up", float("nan"), True, [1]])
def test_unreadable_pitch_is_refused(pitch: object) -> None:
    with pytest.raises(GimbalCommandError):
        parse_gimbal_command("gimbal_rotate", {"pitch": pitch})


# -- motion ---------------------------------------------------------------------------


def run(tilt: GimbalTilt, start: float, seconds: float, dt: float = 0.01) -> float:
    t = start
    while t < start + seconds - 1e-9:
        t += dt
        tilt.advance(t)
    return t


def test_absolute_move_slews_at_max_speed_and_stops_on_target() -> None:
    tilt = GimbalTilt(GimbalSpec())
    tilt.advance(0.0)
    tilt.command(parse_gimbal_command("gimbal_rotate", {"pitch": -45}), 0.0)
    tilt.advance(0.2)
    assert tilt.tilt_deg == pytest.approx(-20.0)  # 100 deg/s
    tilt.advance(1.0)
    assert tilt.tilt_deg == -45.0
    tilt.advance(5.0)
    assert tilt.tilt_deg == -45.0


def test_duration_sets_the_speed_and_targets_clamp() -> None:
    tilt = GimbalTilt(GimbalSpec())
    tilt.advance(0.0)
    tilt.command(GimbalCommand(angle_deg=-180.0, duration_s=3.0), 0.0)  # clamps to -90
    tilt.advance(1.5)
    assert tilt.tilt_deg == pytest.approx(-45.0)
    tilt.advance(3.0)
    assert tilt.tilt_deg == -90.0


def test_relative_is_from_the_current_pitch() -> None:
    tilt = GimbalTilt(GimbalSpec())
    tilt.advance(0.0)
    tilt.command(GimbalCommand(angle_deg=-30.0), 0.0)
    tilt.advance(1.0)
    tilt.command(GimbalCommand(angle_deg=10.0, relative=True), 1.0)
    tilt.advance(2.0)
    assert tilt.tilt_deg == -20.0


def test_held_key_turns_and_stops_shortly_after_the_last_refresh() -> None:
    tilt = GimbalTilt(GimbalSpec())
    tilt.advance(0.0)
    up = parse_gimbal_command("gimbal_pitch_up", {})
    for i in range(10):  # held 1 s at the keyboard's 10 Hz
        tilt.command(up, i * 0.1)
        run(tilt, i * 0.1, 0.1)
    assert tilt.tilt_deg == pytest.approx(20.0)
    run(tilt, 1.0, 2.0)
    assert tilt.tilt_deg == pytest.approx(20.0 + 20.0 * (gimbal.RATE_HOLD_S - 0.1))


def test_rate_stops_at_the_range_and_a_move_cancels_it() -> None:
    tilt = GimbalTilt(GimbalSpec())
    tilt.advance(0.0)
    tilt.command(GimbalCommand(rate_deg_s=359.9, hold_s=1.0), 0.0)
    tilt.advance(1.0)
    assert tilt.tilt_deg == 30.0
    tilt.command(GimbalCommand(rate_deg_s=-20.0), 1.0)
    tilt.command(GimbalCommand(angle_deg=0.0), 1.0)
    tilt.advance(2.0)
    assert tilt.tilt_deg == 0.0


def test_reset_levels_the_gimbal() -> None:
    tilt = GimbalTilt(GimbalSpec())
    tilt.advance(0.0)
    tilt.command(GimbalCommand(angle_deg=-60.0), 0.0)
    tilt.advance(2.0)
    tilt.reset()
    assert tilt.tilt_deg == 0.0
    tilt.advance(0.0)  # the sim clock restarts
    tilt.advance(1.0)
    assert tilt.tilt_deg == 0.0


def test_a_range_that_excludes_zero_rests_at_its_nearest_end() -> None:
    assert GimbalTilt(GimbalSpec(-90.0, -10.0)).tilt_deg == -10.0


def test_attitude_payload_is_the_driver_message():
    """TelemetryPublisher.publishGimbalAttitude's shape, which the backend reads."""
    assert GIMBAL_ATTITUDE_TOPIC == "gimbal/attitude"
    payload = gimbal_attitude_payload(
        -45.004, source_type="sim", source_subtype="mujoco", timestamp=12.5
    )
    assert payload == {
        "source_type": "sim",
        "source_subtype": "mujoco",
        "type": "gimbal_attitude",
        "attitude": {"pitch": -45.0, "roll": 0.0},
        "timestamp": 12.5,
    }


def test_attitude_reporter_sends_changes_at_5_hz_and_a_still_gimbal_every_second():
    reporter = AttitudeReporter()
    assert reporter.due("t", 0.0, 0.0)  # the first one at once
    assert not reporter.due("t", -5.0, ATTITUDE_PERIOD_S / 2)  # changed, but too soon
    assert reporter.due("t", -5.0, ATTITUDE_PERIOD_S)
    assert not reporter.due("t", -5.0, ATTITUDE_PERIOD_S + 0.5)  # still: waits
    assert reporter.due(
        "t", -5.0, ATTITUDE_PERIOD_S + ATTITUDE_HEARTBEAT_S
    )  # heartbeat
    assert reporter.due("u", 0.0, 0.1)  # per twin
    assert reporter.due("v", 0.0, 1.0)
    assert reporter.due("v", -1.0, 1.2)  # 1.2 - 1.0 < 0.2 in floats; still on time


def test_attitude_reporter_sends_at_once_after_the_clock_goes_back():
    reporter = AttitudeReporter()
    assert reporter.due("t", -30.0, 10.0)
    assert reporter.due("t", 0.0, 0.0)  # a scene reset rewinds the sim clock
    reporter.reset()
    assert reporter.due("t", 0.0, 0.05)
