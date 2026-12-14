"""Run a bounded LangGraph reference review on public topics."""

import argparse
import json
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from backend.app.ai.extraction import extract, normalize
from backend.app.ai.guidance_sources import search_guidance_catalog

_TOPIC_BY_SYMPTOM = {
    "abdominal_pain": "abdominal pain",
    "cough": "respiratory infection",
    "diarrhea": "diarrhea dehydration",
}


class ReviewState(TypedDict, total=False):
    query: str
    attempts: int
    sources: list[dict]
    outcome: str


def initial_search(state: ReviewState) -> ReviewState:
    return {"sources": search_guidance_catalog(normalize(state["query"])), "attempts": 1}


def search_decision(state: ReviewState) -> str:
    return "finish" if state["sources"] else "topic_fallback"


def topic_fallback(state: ReviewState) -> ReviewState:
    symptoms = extract(state["query"]).symptoms
    expanded = " ".join(dict.fromkeys(_TOPIC_BY_SYMPTOM[item] for item in symptoms if item in _TOPIC_BY_SYMPTOM))
    if not expanded:
        return {"sources": []}
    return {"sources": search_guidance_catalog(expanded), "attempts": 2}


def finish(state: ReviewState) -> ReviewState:
    return {"outcome": "matched" if state["sources"] else "no_approved_source"}


builder = StateGraph(ReviewState)
builder.add_node("initial_search", initial_search)
builder.add_node("topic_fallback", topic_fallback)
builder.add_node("finish", finish)
builder.add_edge(START, "initial_search")
builder.add_conditional_edges("initial_search", search_decision, ["finish", "topic_fallback"])
builder.add_edge("topic_fallback", "finish")
builder.add_edge("finish", END)
review = builder.compile()


def run_review(topic: str) -> dict:
    with tracing_context(enabled=False):
        outcome = review.invoke({"query": topic})
    return {key: outcome[key] for key in ("outcome", "attempts", "sources")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("topic", help="Enter a public reference topic. Do not include patient details.")
    arguments = parser.parse_args()
    if not 2 <= len(arguments.topic.strip()) <= 160:
        parser.error("Enter a topic containing 2 to 160 characters.")
    print(json.dumps(run_review(arguments.topic), indent=2))
