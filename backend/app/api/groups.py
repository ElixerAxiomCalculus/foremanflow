from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import Svc
from app.repository.groups import all_groups, files_in, group_named

router = APIRouter(prefix="/peer-groups", tags=["imports"])


class GroupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    synthetic: bool = False


class GroupView(BaseModel):
    group_id: str
    name: str
    synthetic: bool
    files: int
    companies: list[str]


class GroupList(BaseModel):
    groups: list[GroupView]


def views(svc: Svc) -> list[GroupView]:
    files, users = files_in(svc.store), svc.store.companies_by_group()
    return [
        GroupView(
            group_id=g.id, name=g.name, synthetic=g.synthetic, files=files.get(g.id, 0), companies=users.get(g.id, [])
        )
        for g in all_groups(svc.store)
    ]


@router.get("")
def list_groups(svc: Svc) -> GroupList:
    """Every named set of peer files, with the companies that use it."""
    return GroupList(groups=views(svc))


@router.post("", status_code=201)
def save_group(body: GroupIn, svc: Svc) -> GroupView:
    """A new peer group, or the one that already has this name."""
    group = group_named(svc.store, body.name, body.synthetic)
    return next(v for v in views(svc) if v.group_id == group.id)
