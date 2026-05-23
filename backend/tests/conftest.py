import os
import sys

# Force test database before any app imports
os.environ["DATABASE_URL"] = "sqlite:///./test.db"

# Disable background retry worker so tests remain deterministic
import services.retry_worker as rw

rw.worker.start = lambda: None
rw.worker.stop = lambda: None

from database import Base, engine
import pytest


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
