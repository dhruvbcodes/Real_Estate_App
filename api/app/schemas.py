from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class FrontageIn(BaseModel):
    edge_indexes: list[int] = Field(max_length=200)
    road_id: str | None = Field(default=None, max_length=40)
    width_m: float | None = None


class RoadsRequest(BaseModel):
    plot: dict


class AnalyzeRequest(BaseModel):
    plot: dict
    building_type: Literal["condo", "office"]
    frontages: list[FrontageIn] = Field(default_factory=list, max_length=20)
    floor_height_m: float = Field(default=3.0, ge=2.4, le=6.0)
