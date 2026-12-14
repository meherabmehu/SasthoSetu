"""Train and verify a sandbox passage reranker from the synthetic fixture pack."""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean

import joblib
import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from tools.synthetic_readiness import Passage, SyntheticRetrieval, require

HOLDOUT = "DEMO-RIVER"
FEATURES = ("word_similarity", "character_similarity", "query_token_coverage", "contains_routing_field")


def load_rows(file):
    with file.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def load_passages(file):
    passages = []
    for row in load_rows(file):
        digest = row.pop("sha256")
        passage = Passage(**row)
        require(digest == passage.digest and passage.site.startswith("DEMO-"), "Unexpected synthetic document")
        passages.append(passage)
    require(len({row.id for row in passages}) == len(passages), "Duplicate document ID")
    return passages


def searchable_text(passage):
    # The corpus layout puts titles before the first site marker. Answers,
    # routing codes, site IDs and approval labels never become model features.
    # The existence of a structured field is a separate relevance signal.
    return passage.text.removeprefix("Synthetic workflow exercise. ").split(f". {passage.site}.", 1)[0]


def score_features(vectorizers, passages, query):
    titles = [searchable_text(passage) for passage in passages]
    similarities = [
        (vectorizer.transform(titles) @ vectorizer.transform([query]).T).toarray().ravel()
        for vectorizer in vectorizers
    ]
    tokens = set(query.casefold().replace("/", " ").replace("?", " ").split())
    coverage = [
        len(tokens & set(title.casefold().replace("/", " ").split())) / max(1, len(tokens))
        for title in titles
    ]
    return np.column_stack((*similarities, coverage, ["Routing identifier:" in row.text for row in passages]))


def eligible(passages, site):
    return [row for row in passages if row.site == site and row.state == "reviewed"]


def train(passages, cases):
    train_sites = {case["site"] for case in cases}
    training_passages = [row for row in passages if row.site in train_sites]
    vectorizers = [
        TfidfVectorizer(analyzer=analyzer, ngram_range=(1, 2) if analyzer == "word" else (2, 4))
        .fit(searchable_text(row) for row in training_passages)
        for analyzer in ("word", "char_wb")
    ]
    pairs = []
    labels = []
    for case in cases:
        # A conflicting reviewed set offers no unique relevance label.
        if case["expected_status"] == "conflicting_evidence":
            continue
        rows = eligible(training_passages, case["site"])
        pairs.extend(score_features(vectorizers, rows, case["query"]))
        labels.extend(row.id == case["expected_citation"] for row in rows)
    classifier = LogisticRegression(class_weight="balanced", solver="liblinear", max_iter=1000, random_state=42)
    classifier.fit(pairs, labels)
    return {"format": 1, "scope": "synthetic workflow sandbox", "feature_names": FEATURES,
            "vectorizers": vectorizers, "classifier": classifier}, labels


def rank_passages(bundle, passages, case):
    rows = eligible(passages, case["site"])
    if not rows:
        return []
    features = score_features(bundle["vectorizers"], rows, case["query"])
    scores = bundle["classifier"].predict_proba(features)[:, 1]
    return [rows[index] for index in sorted(range(len(rows)), key=lambda i: (-scores[i], rows[i].id))[:5]]


def benchmark(retrieval, model, cases):
    counts = {"q": len(cases), "answer_matches": 0, "citation_and_digest_matches": 0,
              "expected_citations": 0, "expected_abstentions": 0, "abstention_matches": 0}
    by_language = {}
    ranks = []
    for case in cases:
        query = case["query"]
        site = case["site"]
        ranking = rank_passages(model, retrieval.passages, case) if model else retrieval.lookup(query, site)
        response = retrieval.answer(query, site, candidates=ranking)
        expected = case["expected_citation"]
        matches = response["status"] == case["expected_status"] and response.get("citation") == expected
        if expected:
            source = next(row for row in retrieval.passages if row.id == expected)
            grounded = (matches and response.get("sha256") == source.digest
                        and source.text.endswith(f"Routing identifier: {response.get('claim')}."))
            counts["citation_and_digest_matches"] += grounded
            counts["expected_citations"] += 1
            rank = next((n for n, row in enumerate(ranking, 1) if row.id == expected), 0)
            ranks.append(rank)
            matches = grounded
        else:
            counts["expected_abstentions"] += 1
            counts["abstention_matches"] += matches
        counts["answer_matches"] += matches
        language = by_language.setdefault(case["language"], {"cases": 0, "matches": 0})
        language["cases"] += 1
        language["matches"] += matches
    counts["recall_at_1"] = round(mean(rank == 1 for rank in ranks), 4)
    counts["recall_at_5"] = round(mean(bool(rank) for rank in ranks), 4)
    counts["mrr_at_5"] = round(mean(1 / rank if rank else 0 for rank in ranks), 4)
    return counts | {"by_language": by_language}


def evaluate(bundle, passages, fixture_dir, training, holdout, labels):
    retrieval = SyntheticRetrieval(passages)
    baseline = benchmark(retrieval, None, holdout)
    learned = benchmark(retrieval, bundle, holdout)
    paraphrases = [
        {**case, "query": f"could you double check {case['query']} for the designated receiving workflow?"}
        for case in holdout
    ]
    require(not ({case["query"] for case in training} & {case["query"] for case in paraphrases}),
            "The wording evaluation reused a training query")
    learned_paraphrases = benchmark(retrieval, bundle, paraphrases)
    require(learned["answer_matches"] == len(holdout), "Held-out safety or grounding check failed")
    require(learned["recall_at_1"] >= baseline["recall_at_1"]
            and learned["recall_at_5"] >= baseline["recall_at_5"], "Trained model lost reference recall")
    require(learned_paraphrases["answer_matches"] == len(paraphrases),
            "The held-out wording variants failed")
    return {
        "scope": bundle["scope"],
        "model": "LogisticRegression passage reranker",
        "sklearn_version": sklearn_version,
        "features": bundle["feature_names"],
        "held_out_site": HOLDOUT,
        "training_sites": sorted({case["site"] for case in training}),
        "training_pool_queries": len(training),
        "training_queries_used": sum(case["expected_status"] != "conflicting_evidence" for case in training),
        "training_pairs": len(labels),
        "training_positive_pairs": sum(labels),
        "input_sha256": {
            name: hashlib.sha256((fixture_dir / name).read_bytes()).hexdigest()
            for name in ("documents.jsonl", "rag-cases.jsonl")
        },
        "baseline_holdout": baseline,
        "trained_holdout": learned,
        "trained_holdout_wording_variants": learned_paraphrases,
        "wording_scope": "New query wrappers around the same synthetic workflow vocabulary",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=Path(".tmp/synthetic-readiness"))
    parser.add_argument("--output-dir", type=Path, default=Path(".tmp/synthetic-ranking-model"))
    parser.add_argument("--local-model", type=Path, help="Use a trusted local joblib artifact from this trainer")
    parser.add_argument("--site", default=HOLDOUT)
    parser.add_argument("--query")
    args = parser.parse_args()
    passages = load_passages(args.fixtures / "documents.jsonl")
    if args.query:
        if not args.local_model:
            parser.error("--query requires --local-model")
        bundle = joblib.load(args.local_model)
        require(bundle["format"] == 1 and bundle["scope"] == "synthetic workflow sandbox", "Unexpected model")
        case = {"query": args.query, "site": args.site}
        answer = SyntheticRetrieval(passages).answer(
            args.query, args.site, candidates=rank_passages(bundle, passages, case),
        )
        print(json.dumps(answer, ensure_ascii=False))
        return

    cases = load_rows(args.fixtures / "rag-cases.jsonl")
    sites = {row.site for row in passages}
    training = [case for case in cases if case["site"] in sites and case["site"] != HOLDOUT]
    holdout = [case for case in cases if case["site"] == HOLDOUT or case["site"] not in sites]
    require(training and holdout, "Fixture pack requires both training and held-out queries")
    model, labels = train(passages, training)
    report = evaluate(model, passages, args.fixtures, training, holdout, labels)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    model_path = args.output_dir / "synthetic-ranker.joblib"
    joblib.dump(model, model_path, compress=3)
    restored = joblib.load(model_path)
    require(benchmark(SyntheticRetrieval(passages), restored, holdout) == report["trained_holdout"],
            "Reloaded model did not reproduce the verified results")
    report["artifact_sha256"] = hashlib.sha256(model_path.read_bytes()).hexdigest()
    summary = json.dumps(report, indent=2)
    (args.output_dir / "evaluation.json").write_text(summary + "\n", encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    main()
