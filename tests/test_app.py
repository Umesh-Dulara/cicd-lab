"""
Tests for the visitor-counter Flask app.

Unit tests mock the database and run anywhere.
Integration tests need a real PostgreSQL and are skipped unless RUN_INTEGRATION=1.
"""

import os
import threading
from unittest.mock import MagicMock, patch

import pg8000.dbapi
import pytest

import app as app_module

# ---------- fixtures ----------


@pytest.fixture
def client():
    return app_module.app.test_client()


@pytest.fixture
def mock_db():
    """Patch get_db_connection and return (conn, cursor) mocks."""
    conn, cur = MagicMock(), MagicMock()
    conn.cursor.return_value = cur
    cur.fetchone.return_value = (42,)
    with patch.object(app_module, "get_db_connection", return_value=conn):
        yield conn, cur


# ---------- /health ----------


def test_health_returns_200(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "healthy"}


def test_health_does_not_touch_db(client):
    with patch.object(app_module, "get_db_connection") as get_conn:
        client.get("/health")
    get_conn.assert_not_called()


# ---------- / (visit) ----------


def test_visit_returns_count_from_db(client, mock_db):
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.get_json() == {"message": "Welcome!", "total_visits": 42}


def test_visit_runs_atomic_update_returning(client, mock_db):
    _, cur = mock_db
    client.get("/")
    sql = " ".join(cur.execute.call_args[0][0].split()).upper()
    assert "UPDATE VISITOR_COUNT" in sql
    assert "COUNT = COUNT + 1" in sql
    assert "RETURNING COUNT" in sql


def test_visit_commits_and_cleans_up(client, mock_db):
    conn, cur = mock_db
    client.get("/")
    conn.commit.assert_called_once()
    cur.close.assert_called_once()
    conn.close.assert_called_once()


def test_visit_returns_500_when_counter_row_missing(client, mock_db):
    """If the id=1 row doesn't exist, fetchone() is None."""
    _, cur = mock_db
    cur.fetchone.return_value = None
    assert client.get("/").status_code == 500


def test_visit_returns_500_when_db_unavailable(client):
    with patch.object(
        app_module, "get_db_connection", side_effect=Exception("Could not connect")
    ):
        assert client.get("/").status_code == 500


@pytest.mark.xfail(strict=True, reason="BUG: conn/cursor leak if execute() raises")
def test_visit_closes_connection_on_query_error(client, mock_db):
    conn, cur = mock_db
    cur.execute.side_effect = pg8000.dbapi.ProgrammingError("relation does not exist")
    client.get("/")
    conn.close.assert_called_once()


def test_unknown_route_404(client):
    assert client.get("/nope").status_code == 404


def test_post_to_visit_not_allowed(client):
    assert client.post("/").status_code == 405


# ---------- get_db_connection retry logic ----------


def test_connect_succeeds_first_try():
    conn = MagicMock()
    with (
        patch.object(pg8000.dbapi, "connect", return_value=conn) as connect,
        patch.object(app_module.time, "sleep") as sleep,
    ):
        assert app_module.get_db_connection() is conn
    connect.assert_called_once()
    sleep.assert_not_called()


def test_connect_passes_config_and_int_port():
    with patch.object(pg8000.dbapi, "connect", return_value=MagicMock()) as connect:
        app_module.get_db_connection()
    kwargs = connect.call_args.kwargs
    assert kwargs["host"] == app_module.DB_HOST
    assert kwargs["database"] == app_module.DB_NAME
    assert kwargs["user"] == app_module.DB_USER
    assert kwargs["password"] == app_module.DB_PASS
    assert isinstance(kwargs["port"], int)


def test_connect_retries_then_succeeds():
    conn = MagicMock()
    err = pg8000.dbapi.OperationalError("not ready")
    with (
        patch.object(pg8000.dbapi, "connect", side_effect=[err, err, conn]) as connect,
        patch.object(app_module.time, "sleep") as sleep,
    ):
        assert app_module.get_db_connection() is conn
    assert connect.call_count == 3
    assert sleep.call_count == 2
    sleep.assert_called_with(2)


def test_connect_gives_up_after_5_retries():
    err = pg8000.dbapi.OperationalError("down")
    with (
        patch.object(pg8000.dbapi, "connect", side_effect=err) as connect,
        patch.object(app_module.time, "sleep"),
        pytest.raises(app_module.DatabaseUnavailableError, match="Could not connect"),
    ):
        app_module.get_db_connection()
    assert connect.call_count == 5


def test_connect_does_not_swallow_unrelated_errors():
    with (
        patch.object(pg8000.dbapi, "connect", side_effect=ValueError("bad")),
        patch.object(app_module.time, "sleep"),
        pytest.raises(ValueError, match="bad"),
    ):
        app_module.get_db_connection()


@pytest.mark.xfail(
    strict=True,
    reason=(
        "BUG: pg8000 raises InterfaceError (not OperationalError) when the DB "
        "isn't accepting connections yet, so no retry happens"
    ),
)
def test_connect_retries_on_connection_refused():
    conn = MagicMock()
    err = pg8000.dbapi.InterfaceError("Can't create a connection to host db")
    with (
        patch.object(pg8000.dbapi, "connect", side_effect=[err, conn]),
        patch.object(app_module.time, "sleep"),
    ):
        assert app_module.get_db_connection() is conn


# ---------- integration (real PostgreSQL) ----------

integration = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="set RUN_INTEGRATION=1 with a reachable PostgreSQL to run",
)


@pytest.fixture
def real_db():
    conn = app_module.get_db_connection()
    cur = conn.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS visitor_count "
        "(id INT PRIMARY KEY, count INT NOT NULL)"
    )
    cur.execute("DELETE FROM visitor_count")
    cur.execute("INSERT INTO visitor_count (id, count) VALUES (1, 0)")
    conn.commit()
    cur.close()
    conn.close()


@integration
def test_integration_counter_increments(client, real_db):
    counts = [client.get("/").get_json()["total_visits"] for _ in range(3)]
    assert counts == [1, 2, 3]


@integration
def test_integration_concurrent_visits_are_atomic(real_db):
    n = 20
    results, lock = [], threading.Lock()

    def hit():
        c = app_module.app.test_client()
        count = c.get("/").get_json()["total_visits"]
        with lock:
            results.append(count)

    threads = [threading.Thread(target=hit) for _ in range(n)]
    [t.start() for t in threads]
    [t.join() for t in threads]

    # No lost updates, no duplicates
    assert sorted(results) == list(range(1, n + 1))
