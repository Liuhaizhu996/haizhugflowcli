from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from gflow_cli.api.image import Aspect as ImageAspect
from gflow_cli.api.image import Model as ImageModel
from gflow_cli.api.video import Aspect as VideoAspect
from gflow_cli.api.video import VideoModel

PromptText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginIn(StrictModel):
    password: str = Field(min_length=1, max_length=512)


class AuthOut(StrictModel):
    authenticated: bool
    expires_in: int | None = None


class GenerationIn(StrictModel):
    kind: Literal["image", "video"]
    prompt: PromptText
    aspect: Literal["9:16", "16:9", "1:1", "4:3", "3:4"] = "9:16"
    model: str | None = Field(default=None, max_length=64)
    count: int = Field(default=1, ge=1, le=4)
    duration: Literal[4, 6, 8, 10] | None = None
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)
    project_id: str | None = Field(default=None, max_length=128)
    profile: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._-]{1,64}$")

    @model_validator(mode="after")
    def validate_worker_contract(self) -> GenerationIn:
        if self.kind == "image":
            ImageAspect.from_cli(self.aspect)
            if self.model:
                ImageModel.from_cli(self.model)
            if self.duration is not None:
                msg = "duration is only available for video generation"
                raise ValueError(msg)
        else:
            VideoAspect.from_cli(self.aspect)
            if self.model:
                VideoModel.from_cli(self.model)
            if self.aspect in {"4:3", "3:4"}:
                msg = "video aspect must be 9:16, 16:9, or 1:1"
                raise ValueError(msg)
        return self


class TaskOut(StrictModel):
    task_id: str
    profile_name: str
    task_type: str
    payload: dict[str, Any]
    status: str
    flow_media_id: str | None = None
    error: dict[str, Any] | None = None
    created_at: str | None = None
    updated_at: str | None = None


class TaskPageOut(StrictModel):
    items: list[TaskOut]
    total: int
    limit: int
    offset: int


class AssetOut(StrictModel):
    media_id: str
    kind: Literal["image", "video"]
    profile: str
    project_id: str
    prompt: str | None
    aspect: str
    model: str
    duration: float | None = None
    created_at: str
    file_url: str | None = None


class AssetPageOut(StrictModel):
    items: list[AssetOut]
    total: int
    limit: int
    offset: int


class EnqueueOut(StrictModel):
    task_id: str
    status: Literal["pending"]


class DashboardCounts(StrictModel):
    images: int
    videos: int
    pending: int
    processing: int


class DashboardOut(StrictModel):
    counts: DashboardCounts
    active_profile: str
    recent_tasks: list[TaskOut]
    recent_assets: list[AssetOut]
