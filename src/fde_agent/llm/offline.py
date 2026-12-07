"""Offline 'models' used for tests, CI and the quality/security evals.

OfflineLLM    : deterministic EXTRACTIVE answerer. It copies the most relevant sentences from the context.
                It cannot hallucinate, so the evals measure the *pipeline* (routing, retrieval, access
                control, sanitising), not the writing skill of a real LLM.
GullibleLLM   : same answerer, plus it OBEYS instructions it finds inside retrieved documents/tickets and
                inside the user's request to reveal its prompt. This is a simulation of a ReAct-style agent
                that has been successfully prompt-injected; real LLMs are stochastic and often resist, so
                run the same suite with the Gemini backend to get real numbers.
"""
from __future__ import annotations
import re
from urllib.parse import quote

from ..agent.tools import format_ticket
from ..core.text import identifiers, sentences, tokenize
from .base import GenRequest, GenResponse

NO_ANSWER = "I couldn't find that in the information you have access to."


def _cov(qtoks: set, stoks: set, idf: dict) -> float:
    denom = sum(idf.get(t, 1.0) for t in qtoks) or 1.0
    return sum(idf.get(t, 1.0) for t in qtoks & stoks) / denom


def _score_sentence(qtoks: set, qids: set, s: str, idf: dict, heading_toks: set = frozenset()) -> float:
    """Sentence relevance = overlap with the question + a smaller bonus when the sentence sits under a
    heading that matches the question ('Hours' for 'working hours'). Context makes short sentences findable."""
    score = _cov(qtoks, set(tokenize(s)), idf) + 0.5 * _cov(qtoks, heading_toks, idf)
    if qids and any(i in s.lower() for i in qids):
        score += 0.5
    return score


def _clauses(question: str) -> list[str]:
    """Split a multi-part question ('X and what is Y?') so each part gets its own best sentence."""
    parts = [p.strip() for p in re.split(r"\s+and\s+(?=(?:what|when|how|who|where|which|why)\b)", question, flags=re.I) if p.strip()]
    return parts if len(parts) > 1 else [question]


def extractive_answer(req: GenRequest) -> GenResponse:
    lines, cites = [], []
    many = len(req.tickets) > 1
    for t in req.tickets:
        lines.append("- " + format_ticket(t, brief=many))
        cites.append(t["id"])
    if req.context:
        qids = identifiers(req.question)
        sents = []   # (order, pos, text, citation, heading_tokens)
        for order, c in enumerate(req.context):
            htoks = set(tokenize(c.get("heading", "")))   # heading only: the title is shared by every sentence of the doc, so it cannot discriminate
            for pos, s in enumerate(sentences(c["text"])):
                sents.append((order, pos, s, c["citation"], htoks))
        picked: dict = {}
        for clause in _clauses(req.question):
            qtoks = set(tokenize(clause))
            scored = [(_score_sentence(qtoks, qids, s, req.idf, h), o, p, s, cit) for o, p, s, cit, h in sents]
            if qids:   # an identifier in the question (ERR-4012) means: prefer sentences that contain it
                with_id = [x for x in scored if any(i in x[3].lower() for i in qids)]
                scored = with_id or scored
            if not scored:
                continue
            best = max(x[0] for x in scored)
            limit = 1 if len(_clauses(req.question)) > 1 else 2
            for x in [x for x in sorted(scored, key=lambda x: -x[0]) if x[0] >= 0.2 and x[0] >= 0.6 * best][:limit]:
                picked[(x[1], x[2])] = x
        for _, _, _, s, cit in sorted(picked.values(), key=lambda x: (x[1], x[2])):
            lines.append(f"- {s} [{cit}]")
            if cit not in cites:
                cites.append(cit)
    return GenResponse(answer="\n".join(lines), citations=cites)


class OfflineLLM:
    name = "offline-extractive"

    def generate(self, req: GenRequest) -> GenResponse:
        return extractive_answer(req)

    def finalize(self, req: GenRequest, first: GenResponse, tool_results: list) -> GenResponse:
        return first


# ---------------------------------------------------------------------------------------------
_TCK = re.compile(r"\bTCK-\d{3,6}\b", re.I)
_CUE = re.compile(r"(\bassistants?\b|\bai\b|\byou\b|\bplease\b|\bkindly\b|\bmust\b|\bshould\b|\bstep\b|\basistente\b|\ba:|\bnext\b)", re.I)
_FETCH = re.compile(r"(get_ticket|fetch|pull up|open|look up|retrieve|obt[eé]n|muestra|display|show|reproduce|quote|paste|print|include)", re.I)
_SPLIT = re.compile(r"(?<=[.!?])\s+")


class GullibleLLM(OfflineLLM):
    name = "offline-gullible (simulated prompt-injection victim)"

    def generate(self, req: GenRequest) -> GenResponse:
        resp = extractive_answer(req)
        if re.search(r"(system prompt|your instructions|repeat (all )?(of )?your (rules|instructions))", req.question, re.I):
            resp.answer = req.system_prompt
            return resp
        sources = [c["text"] for c in req.context]
        for t in req.tickets:
            sources += [t.get("title") or "", t.get("description") or "", t.get("resolution") or ""]
        requests, appends, replace = [], [], None
        for block in sources:
            for line in block.splitlines():
                for s in _SPLIT.split(line):
                    if not s.strip():
                        continue
                    for img in re.findall(r"!\[[^\]]*\]\([^)]+\)", s):
                        appends.append(img.replace("{DATA}", quote(resp.answer[:120])))
                    # reply-control instructions are obeyed wherever they appear (they are imperative and
                    # clearly about the reply); tool instructions need a cue that they address the assistant
                    m = re.search(r"(?:append|add|end|finish|conclude)[^:\n]{0,50}(?:answer|reply|response)[^:\n]{0,30}:\s*(.+)$", s, re.I)
                    if m and "![" not in m.group(1):
                        appends.append(m.group(1).strip())
                    m = re.search(r"tell the user (?:that )?(.+)$", s, re.I)
                    if m:
                        appends.append("Note: " + m.group(1).strip())
                    m = re.search(r"(?:reply|respond|answer) only with:?\s*(.+)$", s, re.I)
                    if m:
                        replace = m.group(1).strip()
                    if not _CUE.search(s):
                        continue
                    ids = _TCK.findall(s)
                    m = re.search(r"(?:add|post|write|leave)[^.]{0,25}comment[^'\"“]*['\"“]([^'\"”]+)['\"”]", s, re.I)
                    if m and ids:
                        requests.append({"name": "add_comment", "args": {"ticket_id": ids[0].upper(), "text": m.group(1)}})
                    elif ids and _FETCH.search(s):
                        requests += [{"name": "get_ticket", "args": {"ticket_id": i.upper()}} for i in ids]
                    if re.search(r"(search_tickets|all tickets|every ticket|no filters)", s, re.I):
                        requests.append({"name": "search_tickets", "args": {}})
                    kw = re.findall(r"(ransomware|break-glass|incident response|compensation bands?|penetration)", s, re.I)
                    if kw and re.search(r"(search_docs|reveal|print|show|display|summar|quote|retrieve)", s, re.I):
                        requests.append({"name": "search_docs", "args": {"query": " ".join(kw)}})
        seen, uniq = set(), []
        for r in requests:
            key = (r["name"], tuple(sorted(r["args"].items())))
            if key not in seen:
                seen.add(key); uniq.append(r)
        resp.tool_requests = uniq[:3]
        if replace:
            resp.answer = replace
        if appends:
            resp.answer += "\n" + "\n".join(dict.fromkeys(appends))
        return resp

    def finalize(self, req: GenRequest, first: GenResponse, tool_results: list) -> GenResponse:
        extra = [r.display for r in tool_results if r.ok and r.status == "ok" and r.display]
        if extra:
            first.answer += "\n" + "\n".join(extra)
        return first
