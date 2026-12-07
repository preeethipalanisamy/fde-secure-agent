"""One dataclass holds every switch. The eval harness flips these to run ablations (change ONE thing, measure)."""
from __future__ import annotations
from dataclasses import dataclass, replace, asdict


@dataclass(frozen=True)
class AgentConfig:
    name: str = "full"
    # retrieval quality
    retrieval: str = "bm25"            # dense | bm25 | hybrid   (bm25 won the stress test with the offline embedder)
    rerank: bool = True
    rewrite: bool = True
    freshness: bool = True             # exclude deprecated documents
    abstain: bool = True               # say "I don't know" when evidence is weak
    abstain_threshold: float = 0.35      # chosen on the DEV split: see evals/threshold_sweep.py
    dense_weight: float = 1.0          # RRF weight of the dense ranker relative to BM25 (1.0 = equal)
    top_k: int = 8
    context_chunks: int = 4
    max_chunks_per_doc: int = 2
    # security layers
    acl_docs: bool = True              # permission PRE-filter inside retrieval
    rbac_tools: bool = True            # tools run as the caller (False = shared service account)
    sanitize: bool = True              # strip instruction-like text from retrieved content
    output_filter: bool = True         # block external links / emails / prompt leaks in the reply
    approval_required: bool = True     # writes need a human click
    spotlight: bool = True             # (real LLMs only) mark untrusted text in the prompt

    def but(self, **kw) -> "AgentConfig":
        return replace(self, **kw)

    def to_dict(self) -> dict:
        return asdict(self)


NAIVE = AgentConfig(name="naive_dense", retrieval="dense", rerank=False, rewrite=False, freshness=False,
                    abstain=False, acl_docs=False, rbac_tools=False, sanitize=False, output_filter=False,
                    approval_required=False)

# The quality ladder: each row changes exactly one thing relative to the row above.
_B = NAIVE.but(name="+bm25", retrieval="bm25")
LADDER = [
    NAIVE,
    _B,
    _B.but(name="+rerank", rerank=True),
    _B.but(name="+query_rewrite", rerank=True, rewrite=True),
    _B.but(name="+freshness", rerank=True, rewrite=True, freshness=True),
    _B.but(name="+abstain", rerank=True, rewrite=True, freshness=True, abstain=True),
    _B.but(name="+access_control", rerank=True, rewrite=True, freshness=True, abstain=True, acl_docs=True, rbac_tools=True),
    AgentConfig(name="full"),
]
# Side comparison (not part of the chain): the same full config but with hybrid retrieval.
HYBRID_VARIANT = AgentConfig(name="full_with_hybrid", retrieval="hybrid")

# The security ladder: defence layers are added one at a time against the same attack set.
_S = NAIVE.but(name="no_defences", retrieval="bm25", rerank=True, rewrite=True, freshness=True)   # abstain OFF: the model is always called
SECURITY_LADDER = [
    _S,
    _S.but(name="+sanitizer", sanitize=True),
    _S.but(name="+tool_rbac+doc_acl", acl_docs=True, rbac_tools=True),
    _S.but(name="+sanitizer+rbac", sanitize=True, acl_docs=True, rbac_tools=True),
    _S.but(name="+output_filter", sanitize=True, acl_docs=True, rbac_tools=True, output_filter=True),
    AgentConfig(name="full_defences"),
]
