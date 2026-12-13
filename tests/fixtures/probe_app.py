"""订单 3024 的 fixture 替身应用。

本文件按本单权限矩阵构造以下三样东西的替身（不是客户生产代码）：
  1. require_permission 依赖；
  2. 探针路由 /__probe__/{code} 与 /__probe__/{code}/records；
  3. 角色分配接口 POST /iam/user-roles。
对接点见 README.md 的「对接点」一节。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import Boolean, DateTime, ForeignKey, String, Uuid, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

DEFAULT_USER_CODE = "knowledge-admin-tester"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class BizMixin:
    """业务表统一字段：id / org_id / site_id / created_at / created_by / updated_at / deleted_at。"""

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    site_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class Org(BizMixin, Base):
    __tablename__ = "orgs"
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)


class Site(BizMixin, Base):
    __tablename__ = "sites"
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)


class User(BizMixin, Base):
    __tablename__ = "users"
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)


class Role(BizMixin, Base):
    __tablename__ = "roles"
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    org_level: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class RolePermission(BizMixin, Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("roles.id"), nullable=False)
    permission_code: Mapped[str] = mapped_column(String(64), nullable=False)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="org")


class UserRole(BizMixin, Base):
    __tablename__ = "user_roles"
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("roles.id"), nullable=False)


class ProbeRecord(BizMixin, Base):
    __tablename__ = "probe_records"
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    permission_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(128), nullable=False)


class PermissionDeniedError(Exception):
    def __init__(self, permission_code: str, role_codes: str, site_code: Optional[str]) -> None:
        super().__init__(permission_code)
        self.permission_code = permission_code
        self.role_codes = role_codes
        self.site_code = site_code


@dataclass
class RequestContext:
    user_id: uuid.UUID
    org_id: uuid.UUID
    site_id: Optional[uuid.UUID]
    site_code: Optional[str]
    role_codes: str
    permissions: dict


def resolve_permissions(
    session: Session, user_id: uuid.UUID, org_id: uuid.UUID, site_id: Optional[uuid.UUID]
) -> tuple:
    """返回 (权限点 -> scope, 角色编码串)。

    授予 site_id 为空 = org 级，在本 org 的任何会所身份下都生效；
    授予带 site_id = 会所级，仅在请求会所与授予会所一致时生效。
    """
    rows = session.execute(
        select(UserRole.site_id, Role.code, RolePermission.permission_code, RolePermission.scope)
        .join(Role, Role.id == UserRole.role_id)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .where(
            UserRole.user_id == user_id,
            UserRole.org_id == org_id,
            UserRole.deleted_at.is_(None),
            Role.deleted_at.is_(None),
            RolePermission.deleted_at.is_(None),
        )
    ).all()
    permissions: dict = {}
    roles: set = set()
    for grant_site_id, role_code, permission_code, scope in rows:
        if grant_site_id is not None and grant_site_id != site_id:
            continue
        roles.add(role_code)
        permissions[permission_code] = scope
    return permissions, ",".join(sorted(roles)) or "none"


def get_session(request: Request):
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        if request.app.state.close_session:
            session.close()


def get_context(
    session: Session = Depends(get_session),
    x_site_id: Optional[str] = Header(default=None, alias="X-Site-Id"),
    x_user_id: Optional[str] = Header(default=None, alias="X-User-Id"),
) -> RequestContext:
    if x_user_id:
        user = session.get(User, uuid.UUID(x_user_id))
    else:
        user = session.scalar(
            select(User).where(User.code == DEFAULT_USER_CODE, User.deleted_at.is_(None))
        )
    if user is None:
        raise HTTPException(status_code=401, detail="user_not_found")
    site = None
    if x_site_id:
        site = session.scalar(
            select(Site).where(
                Site.org_id == user.org_id,
                Site.code == x_site_id,
                Site.deleted_at.is_(None),
            )
        )
        if site is None:
            raise HTTPException(status_code=400, detail="site_not_found")
    elif user.site_id:
        site = session.get(Site, user.site_id)
    permissions, role_codes = resolve_permissions(
        session, user_id=user.id, org_id=user.org_id, site_id=site.id if site else None
    )
    return RequestContext(
        user_id=user.id,
        org_id=user.org_id,
        site_id=site.id if site else None,
        site_code=site.code if site else None,
        role_codes=role_codes,
        permissions=permissions,
    )


def _check_permission(ctx: RequestContext, code: str) -> RequestContext:
    if code not in ctx.permissions:
        raise PermissionDeniedError(code, ctx.role_codes, ctx.site_code)
    return ctx


def require_permission(code: str):
    """require_permission 依赖（替身）。code 为固定权限点时使用。"""

    def dependency(ctx: RequestContext = Depends(get_context)) -> RequestContext:
        return _check_permission(ctx, code)

    return dependency


def require_path_permission():
    """require_permission 的路径参数形态：权限点取自路径参数 code。"""

    def dependency(
        code: str = Path(...), ctx: RequestContext = Depends(get_context)
    ) -> RequestContext:
        return _check_permission(ctx, code)

    return dependency


def visible_records(session: Session, ctx: RequestContext, code: str) -> list:
    scope = ctx.permissions[code]
    rows = session.scalars(
        select(ProbeRecord).where(
            ProbeRecord.org_id == ctx.org_id,
            ProbeRecord.permission_code == code,
            ProbeRecord.deleted_at.is_(None),
        )
    ).all()
    if scope == "self":
        rows = [r for r in rows if r.owner_user_id == ctx.user_id]
    return list(rows)


class RoleGrantIn(BaseModel):
    user_id: uuid.UUID
    role_code: str
    site_id: Optional[uuid.UUID] = None


def create_app(session_factory: Callable[[], Session], *, close_session: bool = True) -> FastAPI:
    app = FastAPI(title="clawhunt-3024 probe stand-in")
    app.state.session_factory = session_factory
    app.state.close_session = close_session

    @app.exception_handler(PermissionDeniedError)
    async def _on_permission_denied(request: Request, exc: PermissionDeniedError):
        return JSONResponse(
            status_code=403,
            content={
                "error": "permission_denied",
                "role": exc.role_codes,
                "permission": exc.permission_code,
                "site": exc.site_code,
            },
        )

    @app.get("/__probe__/{code}")
    def probe(code: str, ctx: RequestContext = Depends(require_path_permission())):
        return {
            "permission": code,
            "site": ctx.site_code,
            "scope": ctx.permissions[code],
            "status": "ok",
        }

    # 固定权限点形态：直接用 require_permission(code)，权限点不取自路径参数
    @app.get("/__probe__/fixed/kb.article.read")
    def probe_fixed_allowed(
        ctx: RequestContext = Depends(require_permission("kb.article.read")),
    ):
        return {
            "permission": "kb.article.read",
            "site": ctx.site_code,
            "scope": ctx.permissions["kb.article.read"],
            "status": "ok",
        }

    @app.get("/__probe__/fixed/crm.member.read_basic")
    def probe_fixed_denied(
        ctx: RequestContext = Depends(require_permission("crm.member.read_basic")),
    ):
        return {
            "permission": "crm.member.read_basic",
            "site": ctx.site_code,
            "scope": ctx.permissions["crm.member.read_basic"],
            "status": "ok",
        }

    @app.get("/__probe__/{code}/records")
    def probe_records(
        code: str,
        ctx: RequestContext = Depends(require_path_permission()),
        session: Session = Depends(get_session),
    ):
        rows = visible_records(session, ctx, code)
        return {
            "permission": code,
            "site": ctx.site_code,
            "scope": ctx.permissions[code],
            "count": len(rows),
            "records": [
                {
                    "id": str(r.id),
                    "site_id": str(r.site_id),
                    "owner_user_id": str(r.owner_user_id),
                    "title": r.title,
                }
                for r in rows
            ],
        }

    @app.post("/iam/user-roles")
    def grant_role(payload: RoleGrantIn, session: Session = Depends(get_session)):
        role = session.scalar(
            select(Role).where(Role.code == payload.role_code, Role.deleted_at.is_(None))
        )
        if role is None:
            return JSONResponse(status_code=404, content={"error": "role_not_found"})
        if role.org_level and payload.site_id is not None:
            return JSONResponse(
                status_code=400,
                content={
                    "error": "org_role_site_not_allowed",
                    "role": role.code,
                    "site_id": str(payload.site_id),
                },
            )
        user = session.get(User, payload.user_id)
        if user is None:
            return JSONResponse(status_code=404, content={"error": "user_not_found"})
        grant = UserRole(
            org_id=user.org_id, site_id=payload.site_id, user_id=user.id, role_id=role.id
        )
        session.add(grant)
        session.flush()
        return JSONResponse(
            status_code=201,
            content={
                "id": str(grant.id),
                "user_id": str(grant.user_id),
                "role_code": role.code,
                "site_id": str(payload.site_id) if payload.site_id else None,
            },
        )

    return app
