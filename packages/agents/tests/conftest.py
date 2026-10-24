import pytest

from nodaw_engines.mock import MockEngine

from nodaw_agents.events import EventBus
from nodaw_agents.jobs import JobQueue
from nodaw_agents.llm import MockLLM
from nodaw_agents.orchestrator import Orchestrator


@pytest.fixture
def make_orch(tmp_path):
    def make(llm=None, fail_on=None, latency=0.0):
        bus = EventBus()
        engine = MockEngine(workdir=str(tmp_path / "engine"), latency=latency, fail_on=fail_on, max_seconds=2)
        return Orchestrator({"mock": engine}, llm or MockLLM(), bus, JobQueue(bus, 2), tmp_path / "runs", dry_run=True)
    return make
