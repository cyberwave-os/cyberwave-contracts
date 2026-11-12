"""Fixed-base pose: whether a running plant can move a fixed-base twin's root.

A ``base_pose_set`` command for a fixed-base (welded) twin moves its root and keeps
it welded there; a reset puts it back. cyberwave-sim (MuJoCo) has always done this.
An Isaac plant built before it could rejects the command when it applies it, after
the backend has answered the request, so the twin silently stays put.

A plant that can do it says so in its readiness report to the workload endpoint:
``{FIXED_BASE_POSE_KEY: FIXED_BASE_POSE_VERSION}`` (the backend merges report keys
into the workload's metadata). The backend sends a fixed-base ``base_pose_set`` to an
Isaac run only when that run reported it, and otherwise refuses the request (409)
before anything is sent. Standard library only: the backend and the Isaac plant both
import it.
"""

from __future__ import annotations

from typing import Any

#: Workload-metadata key a plant that moves a fixed base reports at readiness.
FIXED_BASE_POSE_KEY = "fixed_base_pose"
#: The behaviour this module describes.
FIXED_BASE_POSE_VERSION = 1


def supports_fixed_base_pose(workload_metadata: Any) -> bool:
    """Whether the plant that reported *workload_metadata* moves a fixed base."""
    if not isinstance(workload_metadata, dict):
        return False
    version = workload_metadata.get(FIXED_BASE_POSE_KEY)
    return (
        isinstance(version, int)
        and not isinstance(version, bool)
        and version >= FIXED_BASE_POSE_VERSION
    )
