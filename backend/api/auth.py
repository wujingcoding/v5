"""账号认证与偏好。FastAPI 使用 HttpOnly 会话，注册自动创建隔离的个人组织。"""

import hashlib
import secrets
from datetime import timedelta
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from backend.database.connection import session
from backend.database.models import Login, Tenant, User, now

router = APIRouter()
hasher = PasswordHasher()
DB = Depends(session)
COOKIE = "atlas_session"


class Credentials(BaseModel):
    """只有用户身份和密码能建立会话。"""

    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class Registration(Credentials):
    """不允许从注册表单指定组织或权限。"""

    name: str = Field(min_length=1, max_length=60)


class Preferences(BaseModel):
    """用户显式保存的跨会话显示偏好。"""

    chart: Literal["auto", "bar", "line", "table"] = "auto"
    brands: list[str] = Field(default_factory=list, max_length=10)


class Member(Registration):
    """组织管理员只能分配本人已有的数据权限。"""

    role: Literal["viewer", "analyst"]
    markets: list[str] = Field(min_length=1, max_length=4)
    brands: list[str] = Field(min_length=1, max_length=3)


def digest(value):
    """数据库中不保存可直接使用的登录令牌。"""
    return hashlib.sha256(value.encode()).hexdigest()


def current(request: Request, db=DB):
    """从受保护的 Cookie 查有效用户，拒绝匿名请求。"""
    key = digest(request.cookies.get(COOKIE, ""))
    user = db.scalar(
        select(User).join(Login, Login.user_id == User.id).where(Login.digest == key, Login.expires > now())
    )
    if not user:
        raise HTTPException(401, "请重新登录")
    db.expunge(user)
    db.rollback()
    return user


Auth = Depends(current)


def profile(user, request):
    """返回客户端可见的身份、偏好和运行模式。"""
    return dict(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        tenant=user.tenant,
        preferences=user.preferences,
        markets=user.markets,
        brands=user.brands,
        mode=request.app.state.cfg.mode,
    )


def issue(db, user, request, response):
    """轮换凭据，12 小时后过期。"""
    token = secrets.token_urlsafe(32)
    old = digest(request.cookies.get(COOKIE, ""))
    db.execute(delete(Login).where((Login.digest == old) | (Login.expires < now())))
    db.add(Login(user_id=user.id, digest=digest(token), expires=now() + timedelta(hours=12)))
    db.commit()
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=request.app.state.cfg.secure_cookie,
        samesite="strict",
        max_age=43200,
    )
    return profile(user, request)


@router.post("/auth/register")
def register(body: Registration, request: Request, response: Response, db=DB):
    """开户仅能分析公共合成目录，无法加入已有组织。"""
    if not body.name.strip():
        raise HTTPException(422, "请输入姓名")
    tenant = Tenant(name=body.name.strip())
    db.add(tenant)
    db.flush()
    user = User(
        name=tenant.name,
        email=body.email.lower(),
        password=hasher.hash(body.password),
        tenant=tenant.id,
        role="owner",
        markets=["DE", "FR", "IT", "ES"],
        brands=["BYD", "MG", "VW"],
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "该邮箱无法注册") from None
    return issue(db, user, request, response)


@router.post("/auth/login")
def login(body: Credentials, request: Request, response: Response, db=DB):
    """校验邮箱和 Argon2 密码摘要。"""
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    try:
        if user and hasher.verify(user.password, body.password):
            return issue(db, user, request, response)
    except VerificationError:
        pass
    raise HTTPException(401, "邮箱或密码不正确")


@router.post("/auth/logout")
def logout(request: Request, response: Response, db=DB):
    """注销服务端凭据。"""
    db.execute(delete(Login).where(Login.digest == digest(request.cookies.get(COOKIE, ""))))
    db.commit()
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(request: Request, user=Auth):
    """页面刷新后重新获取登录态。"""
    return profile(user, request)


@router.put("/preferences")
def preferences(request: Request, body: Preferences, user=Auth, db=DB):
    """只允许在授权范围内选择默认品牌。"""
    if not set(body.brands) <= set(user.brands):
        raise HTTPException(403, "默认品牌超出权限范围")
    user.preferences = body.model_dump()
    db.add(user)
    db.commit()
    return profile(user, request)


@router.post("/members", status_code=201)
def add_member(body: Member, request: Request, user=Auth, db=DB):
    """通过 API 创建本组织的只读或分析账户，不改变当前登录身份。"""
    if (
        user.role != "owner"
        or not set(body.markets) <= set(user.markets)
        or not set(body.brands) <= set(user.brands)
    ):
        raise HTTPException(403, "无权分配这些权限")
    member = User(
        tenant=user.tenant,
        name=body.name,
        email=body.email.lower(),
        password=hasher.hash(body.password),
        markets=sorted(set(body.markets)),
        brands=sorted(set(body.brands)),
        role=body.role,
    )
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "该邮箱无法注册") from None
    return profile(member, request)
