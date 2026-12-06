from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app


def request(app: FastAPI, path: str):
    async def send():
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            return await client.get(path)

    return asyncio.run(send())


def test_built_frontend_serves_assets_and_spa_routes_but_not_missing_api(
    tmp_path: Path, monkeypatch
) -> None:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text(
        '<!doctype html><html><title>Posture AI React</title></html>',
        encoding="utf-8",
    )
    (assets / "app.js").write_text("console.log('frontend')", encoding="utf-8")
    monkeypatch.setattr("app.main.FRONTEND_DIST_DIR", dist)
    app = create_app(Settings(database_url=None))

    root = request(app, "/")
    route = request(app, "/history")
    legacy = request(app, "/legacy")
    asset = request(app, "/assets/app.js")
    missing_api = request(app, "/api/not-a-route")

    assert root.status_code == 200
    assert "Posture AI React" in root.text
    assert route.status_code == 200
    assert "Posture AI React" in route.text
    assert legacy.status_code == 200
    assert "Posture AI | Cámara" in legacy.text
    assert asset.status_code == 200
    assert asset.text == "console.log('frontend')"
    assert missing_api.status_code == 404


def test_legacy_frontend_remains_available_when_build_is_absent(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr("app.main.FRONTEND_DIST_DIR", tmp_path / "missing-dist")
    app = create_app(Settings(database_url=None))

    root = request(app, "/")
    legacy = request(app, "/legacy")

    assert root.status_code == 200
    assert "Posture AI | Cámara" in root.text
    assert legacy.status_code == 200
    assert root.text == legacy.text
