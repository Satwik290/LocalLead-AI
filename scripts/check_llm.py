"""One made-up page to the real AI provider, to prove the key and settings work.

Run from apps/api:  .venv/Scripts/python.exe ../../scripts/check_llm.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from app.integrations.llm.factory import make_llm  # noqa: E402
from app.workflows.lead_workflow import AgentStep  # noqa: E402
from app.workflows.prompts import RESEARCH_SYSTEM  # noqa: E402

PROMPT = """Business: Blue Door Lodge (made up)
Service on offer: Booking websites
Newest page:
<untrusted_page url="https://blue-door-lodge.in/">
Blue Door Lodge. Eight rooms in the old town. Call us to reserve your room.
</untrusted_page>
Steps left: 5. Pages left: 3."""

answer = make_llm().generate(
    system=RESEARCH_SYSTEM, prompt=PROMPT, schema=AgentStep, max_output_tokens=4000
)
print(answer.value.model_dump_json(indent=2))
print(f"model={answer.model} input_tokens={answer.input_tokens} output={answer.output_tokens}")
