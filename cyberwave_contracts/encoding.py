# Hand-written, not generated: the one encoder for every contracts payload,
# the telemetry_payloads and frame_states models alike. Those modules own
# their models' from_json (`Model.model_validate(json)`); this one is their
# to_json. The SDK publishes through its generated copy and the MuJoCo sim
# imports it.
#
# python-sdk-gen.sh strips these leading comment lines and copies the rest
# into cyberwave-python/cyberwave/encoding_contracts.py, so: pydantic and the
# standard library only (a copy cannot import the package it is a copy of),
# and Python 3.10 syntax (the SDK's floor).
"""Encode a contracts payload as the JSON object it is sent as."""

from typing import Any

from pydantic import BaseModel


def to_json(payload: BaseModel) -> dict[str, Any]:
    """A contracts payload as the JSON object it is sent as.

    The one encoder every publisher goes through, so the rule lives here once:
    JSON values (``mode="json"``) and the fields that are ``None`` left out.
    """
    return payload.model_dump(mode="json", exclude_none=True)
