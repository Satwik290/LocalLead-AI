"""A scripted stand-in for the AI, for browser tests and the public demo.

It reads the prompt the way the real provider would get it, so the whole pipeline runs for real.
"""

import re

from app.integrations.llm.base import LLMResponse
from app.modules.outreach.draft import DraftText
from app.modules.qualification.rubric import RubricAnswers
from app.modules.research.evidence import EvidenceDraft
from app.workflows.lead_workflow import AgentStep

_EVIDENCE = re.compile(r"\[([0-9a-f-]{36})\] (\w+) \| (\w+) \|")
# (text to look for on a page, the claim it supports)
_FACTS = [
    ("Call us to reserve your room", "Rooms are reserved by phone"),
    ("To book a room, telephone the front desk", "Bookings are taken by telephone"),
    ("Book and pay online", "Online booking is offered"),
    ("Send us an enquiry with the form below", "Enquiries are taken by a web form"),
]


class DemoLLM:
    def generate(self, *, system, prompt, schema, max_output_tokens) -> LLMResponse:
        answer = {AgentStep: self._step, DraftText: self._draft}.get(schema, self._judge)
        value = answer(prompt)
        return LLMResponse(value, len(prompt) // 4 + 1, 60, "demo")

    def _draft(self, prompt: str) -> DraftText:
        cited = [i for i, kind, _ in _EVIDENCE.findall(prompt) if kind != "missing"]
        return DraftText(
            subject="Booking online" if "Channel: email" in prompt else None,
            body="Hello. I did not see online booking on your website. Would it help?",
            evidence_ids=cited,
        )

    def _step(self, prompt: str) -> AgentStep:
        url = re.search(r'<untrusted_page url="([^"]+)">', prompt).group(1)
        page = prompt.split("<untrusted_page", 1)[1].split("</untrusted_page>")[0]
        fresh = [(text, claim) for text, claim in _FACTS if text in page and text not in
                 prompt.split("Evidence so far:", 1)[1]]  # fmt: skip
        if fresh:
            items = [
                EvidenceDraft(
                    kind="observation",
                    topic="online_booking",
                    claim=claim,
                    page_url=url,
                    excerpt=text,
                )  # fmt: skip
                for text, claim in fresh
            ]
            return AgentStep(action="record_evidence", items=items)
        rooms = re.search(r"Links not read yet:\n(?:.*\n)*?(\S+/rooms)\b", prompt)
        if rooms:
            return AgentStep(action="fetch_page", url=rooms.group(1))
        booked = "Online booking is offered" in prompt
        if "online_booking |" in prompt and "not seen" not in prompt and not booked:
            absent = EvidenceDraft(kind="absence", topic="online_booking", claim="")
            return AgentStep(action="record_evidence", items=[absent])
        return AgentStep(action="finish")

    def _judge(self, prompt: str) -> RubricAnswers:
        cited = [i for i, kind, _ in _EVIDENCE.findall(prompt) if kind != "missing"]
        choices = {
            "industry_match": "target",
            "size_match": "unclear",
            "need_visible": "strong",
            "current_solution": "none_seen",
            "service_match": "direct",
            "problem_match": "direct",
        }
        reasons = {
            "industry_match": "The category is one the service targets",
            "size_match": "The size is not stated",
            "need_visible": "Bookings depend on the telephone",
            "current_solution": "No online booking was seen",
            "service_match": "A booking website fits this business",
            "problem_match": "Booking only by phone is the problem solved",
        }
        if "Online booking is offered" in prompt:
            choices |= {"need_visible": "none", "current_solution": "strong",
                        "service_match": "weak", "problem_match": "weak"}  # fmt: skip
            reasons |= {"need_visible": "Customers can already book online",
                        "current_solution": "Online booking is offered",
                        "service_match": "The business already has what is sold",
                        "problem_match": "The problem solved was not found"}  # fmt: skip
        elif "Enquiries are taken by a web form" in prompt:
            choices |= {"need_visible": "some", "current_solution": "basic",
                        "service_match": "weak", "problem_match": "partial"}  # fmt: skip
            reasons |= {"need_visible": "Enquiries are possible, booking is not",
                        "current_solution": "A basic enquiry form exists"}  # fmt: skip
        return RubricAnswers(
            **{
                k: {"choice": v, "evidence_ids": cited, "reason": reasons[k]}
                for k, v in choices.items()
            }
        )
