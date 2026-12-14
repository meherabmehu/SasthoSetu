"""Explainable directed graph for the AI-assisted care pathway.

The graph shows which branches can run after the deterministic safety check.
"""
from __future__ import annotations


def build_care_pathway_graph(*, triage_level: str, safety_flags: list[str]) -> dict:
    emergency = bool(safety_flags) or triage_level == "EMERGENCY"
    route = "emergency_referral" if emergency else "clinician_or_self_care"
    nodes = [
        {"id": "input", "label": "Bangla/Banglish/English input", "kind": "input"},
        {"id": "normalise", "label": "Lexicon normalisation and optional language extraction", "kind": "llm"},
        {"id": "safety", "label": "Deterministic red-flag safety rules", "kind": "safety"},
    ]
    edges = [["input", "normalise"], ["normalise", "safety"]]
    if not safety_flags:
        nodes.append({"id": "ml", "label": "Advisory ML ranking", "kind": "ml"})
        edges.append(["safety", "ml"])
    nodes.extend([
        {"id": "rag", "label": "Curated clinical reference retrieval", "kind": "rag"},
        {"id": route, "label": "Emergency referral" if emergency else "Care pathway and clinician handoff", "kind": "outcome"},
    ])
    edges.extend([["safety" if safety_flags else "ml", "rag"], ["rag", route]])
    return {
        "nodes": nodes,
        "edges": edges,
        "invariant": "The ML and RAG nodes may add explanation, never reduce a red-flag escalation.",
        "safety_flags": safety_flags,
    }
