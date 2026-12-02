# !! GENERATED from environment.settings.camera_fps.v1.schema.json -- do not edit.

from __future__ import annotations

from typing import Annotated

from pydantic import Field, RootModel

from cyberwave_contracts.models._scalars import Integer


class EnvironmentSettingsCameraFpsV1(RootModel[Annotated[Integer, Field(ge=1, le=30)]]):
    """Environment camera frame rate

    Frames per simulated second an Isaac run renders every camera and the viewport at, whatever rate they declare, when the start request sets no timing.rendering_dt. Unset, each camera keeps its own rate, capped at the plant's default (15). Stored as a bare integer.
    """
