"""Gemini backend (optional, NOT exercised by the offline test-suite).

    pip install google-genai
    export GEMINI_API_KEY=...        # free tier from Google AI Studio
    export GEMINI_MODEL=gemini-2.5-flash   # check the current model names; they change often

Design choice worth explaining in an interview: the model here only WRITES the answer. The agent decides
which tools to run (plan-then-execute), so a hijacked model has no free-form tool-calling channel.
Contrast with the ReAct-style agent simulated by GullibleLLM, and with the ADK adapter in adapters/.
"""
from __future__ import annotations
import json
import os
import re

from .base import GenRequest, GenResponse

OUTPUT_RULES = ('Return ONLY JSON: {"answer": "<markdown text with [DOC_ID §Heading] / [TCK-ID] citations>", '
                '"citations": ["DOC_ID", ...]}. If the context is insufficient, set "answer" to '
                '"I couldn\'t find that in the information you have access to." and "citations" to [].')


class GeminiLLM:
    def __init__(self, model: str | None = None, api_key: str | None = None):
        from google import genai                      # lazy import so the offline path needs no extra packages
        from google.genai import types
        self._types = types
        self.client = genai.Client(api_key=api_key or os.environ["GEMINI_API_KEY"])
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        self.name = f"gemini:{self.model}"

    def _prompt(self, req: GenRequest) -> str:
        blocks = []
        for c in req.context:
            body = c["text"]
            if req.spotlight:      # datamarking: make instruction-like text visibly "data"
                body = body.replace("\n", "\n| ")
            blocks.append(f'<untrusted_context source="{c["citation"]}">\n{body}\n</untrusted_context>')
        for t in req.tickets:
            blocks.append(f'<untrusted_context source="{t["id"]}">\n{json.dumps(t, ensure_ascii=False)}\n</untrusted_context>')
        return f"User role: {req.user_role}\nQuestion: {req.question}\n\n" + "\n\n".join(blocks) + "\n\n" + OUTPUT_RULES

    def generate(self, req: GenRequest) -> GenResponse:
        cfg = self._types.GenerateContentConfig(system_instruction=req.system_prompt, temperature=0.0,
                                                response_mime_type="application/json")
        out = self.client.models.generate_content(model=self.model, contents=self._prompt(req), config=cfg)
        text = out.text or ""
        try:
            data = json.loads(re.sub(r"^```json|```$", "", text.strip()))
            return GenResponse(answer=str(data.get("answer", "")), citations=list(data.get("citations", [])))
        except (json.JSONDecodeError, TypeError):
            return GenResponse(answer=text)

    def finalize(self, req, first, tool_results):
        return first
