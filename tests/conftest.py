"""Tests run fully offline with the mock model and a temporary vector DB."""
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="arena-test-")
os.environ["LLM_PROVIDER"] = "mock"
os.environ["VECTOR_DB_DIR"] = os.path.join(_tmp, "vector_db")
os.environ["RUNS_DIR"] = os.path.join(_tmp, "runs")
os.environ["ARENA_VERBOSE"] = "0"

import pytest  # noqa: E402

from arena import rag  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def vector_db():
    rag.build_vector_db(reset=True)
    yield
