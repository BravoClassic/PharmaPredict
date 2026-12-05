"""run_with_retry: repeat a whole transaction after a MySQL lock wait timeout or a deadlock."""
import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

from app import db
from app.db import is_retryable, run_with_retry


class FakeSession:
    def __init__(self, log):
        self.log = log

    def commit(self):
        self.log.append("commit")

    def rollback(self):
        self.log.append("rollback")

    def close(self):
        self.log.append("close")


class FakeFactory:
    def __init__(self):
        self.log = []
        self.sessions = []

    def __call__(self):
        session = FakeSession(self.log)
        self.sessions.append(session)
        return session


def mysql_error(code, message="x"):
    return OperationalError("stmt", {}, Exception(code, message))


@pytest.fixture
def sleeps(monkeypatch):
    waited = []
    monkeypatch.setattr(db.time, "sleep", waited.append)
    return waited


def test_a_successful_transaction_runs_once_and_is_committed():
    factory = FakeFactory()
    assert run_with_retry(factory, lambda session: "done") == "done"
    assert factory.log == ["commit", "close"] and len(factory.sessions) == 1


@pytest.mark.parametrize("code", [1213, 1205])
def test_a_deadlock_or_lock_timeout_is_repeated_from_the_start_with_a_new_session(code, sleeps):
    factory = FakeFactory()
    calls = []

    def work(session):
        calls.append(session)
        if len(calls) == 1:
            raise mysql_error(code)
        return "done"

    assert run_with_retry(factory, work) == "done"
    assert len(calls) == 2 and calls[0] is not calls[1]
    assert factory.log == ["rollback", "close", "commit", "close"]  # the failed attempt left nothing behind
    assert len(sleeps) == 1


def test_it_gives_up_after_the_allowed_attempts(sleeps):
    factory = FakeFactory()

    def work(session):
        raise mysql_error(1213, "Deadlock found")

    with pytest.raises(OperationalError):
        run_with_retry(factory, work, attempts=3)
    assert len(factory.sessions) == 3 and len(sleeps) == 2  # no wait after the last attempt
    assert factory.log.count("rollback") == 3 and "commit" not in factory.log


def test_the_wait_grows_between_attempts(sleeps):
    def work(session):
        raise mysql_error(1205)

    with pytest.raises(OperationalError):
        run_with_retry(FakeFactory(), work, attempts=3, base_delay=1.0)
    assert 1.0 <= sleeps[0] < 2.0 and 2.0 <= sleeps[1] < 4.0


@pytest.mark.parametrize("error", [IntegrityError("stmt", {}, Exception(1062, "dup")), mysql_error(1644), ValueError("no")])
def test_other_errors_are_raised_at_once(error, sleeps):
    factory = FakeFactory()

    def work(session):
        raise error

    with pytest.raises(type(error)):
        run_with_retry(factory, work)
    assert len(factory.sessions) == 1 and sleeps == []


def test_is_retryable():
    assert is_retryable(mysql_error(1213)) and is_retryable(mysql_error(1205))
    assert not is_retryable(mysql_error(1644)) and not is_retryable(ValueError("x"))
