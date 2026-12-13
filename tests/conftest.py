"""订单 3024 的 pytest 配置：数据库引擎、种子、替身应用与测试客户端。

测试库由环境变量 DATABASE_URL 指定；缺省使用 SQLite 内存库。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

FIXTURES_DIR = Path(__file__).parent / "fixtures"
if str(FIXTURES_DIR) not in sys.path:
    sys.path.insert(0, str(FIXTURES_DIR))

import probe_app  # noqa: E402
import probe_seed  # noqa: E402


@pytest.fixture(scope="session")
def engine():
    url = os.environ.get("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}, "poolclass": StaticPool}
    eng = create_engine(url, future=True, **kwargs)
    probe_app.Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def db_session(engine):
    conn = engine.connect()
    trans = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        trans.rollback()
        conn.close()


@pytest.fixture()
def matrix():
    return probe_seed.load_matrix()


@pytest.fixture()
def seed(db_session, matrix):
    return probe_seed.seed(db_session, matrix)


@pytest.fixture()
def client(db_session, seed):
    app = probe_app.create_app(lambda: db_session, close_session=False)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def headers(seed):
    def _make(site_code: str) -> dict:
        return {"X-Site-Id": site_code, "X-User-Id": str(seed.tester_id)}

    return _make
