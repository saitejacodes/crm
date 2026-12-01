"""Who may call what: every API route is public, needs any signed-in user, or names its roles. Owner-only
routes refuse staff and trainers; staff never see money."""
import re

import pytest
from fastapi.routing import APIRoute

from app.auth import current_user
from app.main import app
from conftest import login

PUBLIC = {
    ("GET", "/api/health"), ("POST", "/api/auth/login"), ("POST", "/api/auth/refresh"), ("POST", "/api/auth/logout"),
    ("POST", "/api/auth/recover"), ("POST", "/api/cron/sweep"),  # guarded by CRON_SECRET, not a sign-in
}


def _who(route: APIRoute):
    found: list = []

    def walk(dep):
        for d in dep.dependencies:
            if getattr(d.call, "roles", None):
                found.append(tuple(d.call.roles))
            elif d.call is current_user:
                found.append("any")
            walk(d)
    walk(route.dependant)
    roles = [f for f in found if f != "any"]
    return roles[0] if roles else ("any" if found else "public")


def _api_routes(rs):
    for r in rs:
        inner = getattr(r, "original_router", None)  # newer FastAPI wraps included routers
        if inner is not None:
            yield from _api_routes(inner.routes)
        elif isinstance(r, APIRoute):
            yield r


def routes():
    for r in _api_routes(app.routes):
        if r.path.startswith("/api"):
            for m in r.methods:
                yield m, r.path, _who(r)


def test_public_routes_are_exactly_these():
    public = {(m, p) for m, p, w in routes() if w == "public" and not p.startswith("/api/public/")}
    assert public == PUBLIC


OWNER_ONLY = sorted((m, p) for m, p, w in routes() if w == ("owner",))


def test_there_are_owner_only_routes():
    assert len(OWNER_ONLY) > 20 and ("PUT", "/api/messages/templates/{kind}/{lang}") in OWNER_ONLY


@pytest.fixture()
def desk(client, owner):
    for phone, role in (("9111111111", "staff"), ("9222222222", "trainer")):
        assert client.post("/api/users", headers=owner, json={"name": role, "phone": phone, "password": f"{role}-pass-77",
                                                              "role": role}).status_code == 201
    return login(client, "9111111111", "staff-pass-77"), login(client, "9222222222", "trainer-pass-77")


def test_owner_only_routes_refuse_staff_and_trainer(client, desk):
    for m, p in OWNER_ONLY:
        url = re.sub(r"\{[^}]+\}", "1", p)
        for h in desk:
            r = client.request(m, url, headers=h, json={})
            assert r.status_code == 403, (m, p, r.status_code)


def test_staff_never_gets_money(client, desk):
    staff, trainer = desk
    body = client.get("/api/dashboard", headers=staff).json()
    assert not [k for k in body if "revenue" in k or "collected" in k]
    for url in ("/api/payments/summary", "/api/payments/export.csv", "/api/payments/export.xlsx", "/api/audit"):
        for h in desk:
            assert client.get(url, headers=h).status_code == 403, url


def test_every_signed_in_route_refuses_no_sign_in(client, member_app):
    for m, p, w in routes():
        if w == "public" or p.startswith("/api/public/"):
            continue
        r = client.request(m, re.sub(r"\{[^}]+\}", "1", p), json={})
        assert r.status_code == 401, (m, p, r.status_code)


def test_desk_routes_refuse_trainers(client, desk):
    _, trainer = desk
    for m, p, w in routes():
        if w == ("owner", "staff"):
            r = client.request(m, re.sub(r"\{[^}]+\}", "1", p), headers=trainer, json={})
            assert r.status_code == 403, (m, p, r.status_code)
