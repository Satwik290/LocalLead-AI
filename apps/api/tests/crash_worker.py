"""A slow worker for the recovery test to kill. Uses the database URLs it inherits."""

import time

from app.core.config import get_settings
from app.integrations.llm.demo import DemoLLM
from app.modules.research.fetcher import FixtureFetcher
from app.workers.worker import run_once
from app.workflows.lead_workflow import Deps
from tests.test_workflow import SITES


class SlowLLM(DemoLLM):
    def generate(self, **request):
        time.sleep(1)
        return super().generate(**request)


if __name__ == "__main__":
    assert get_settings().worker_database_url.endswith("_test")
    deps = Deps(llm=SlowLLM(), fetcher=FixtureFetcher(SITES))
    while run_once(deps, "doomed"):
        pass
