from __future__ import annotations

import pytest

from cyberwave_contracts.simulation_base_pose import (
    FIXED_BASE_POSE_KEY,
    FIXED_BASE_POSE_VERSION,
    supports_fixed_base_pose,
)


def test_the_key_is_the_one_plants_report() -> None:
    assert FIXED_BASE_POSE_KEY == "fixed_base_pose"
    assert FIXED_BASE_POSE_VERSION == 1


@pytest.mark.parametrize(
    ("metadata", "supported"),
    [
        ({FIXED_BASE_POSE_KEY: 1}, True),
        ({FIXED_BASE_POSE_KEY: 2}, True),
        ({FIXED_BASE_POSE_KEY: 0}, False),
        ({FIXED_BASE_POSE_KEY: True}, False),
        ({FIXED_BASE_POSE_KEY: "1"}, False),
        ({}, False),
        (None, False),
        ([], False),
    ],
)
def test_supports_fixed_base_pose(metadata, supported) -> None:
    assert supports_fixed_base_pose(metadata) is supported
