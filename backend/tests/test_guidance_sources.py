"""Source retrieval must be deterministic, primary-source-only and non-advisory."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class GuidanceSourceTests(unittest.TestCase):
    def test_approved_corpus_requires_current_matching_source_files(self):
        from app.modules.docs.approved_corpus import ApprovedCorpus

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            document = root / "protocol.md"
            document.write_text("# Referral routing\n\nSend the referral to the review queue.", encoding="utf-8")
            digest = hashlib.sha256(document.read_bytes()).hexdigest()
            source = {
                "id": "fixture", "status": "approved", "title": "Fictional referral protocol",
                "owner": "Fixture", "approval": "fixture-only", "revision": "2",
                "language": "en", "path": document.name, "sha256": digest,
            }
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"sources": [source]}), encoding="utf-8")
            corpus = ApprovedCorpus(manifest)
            result = corpus.search("referral routing")["citations"][0]
            self.assertEqual("2", result["revision"])
            self.assertEqual(digest, result["source_sha256"])
            self.assertEqual(3, result["first_line"])
            self.assertEqual("no_evidence", corpus.search("quantum gluons")["status"])
            document.write_text("Changed source", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Digest mismatch"):
                ApprovedCorpus(manifest)
            source["status"] = "draft"
            manifest.write_text(json.dumps({"sources": [source]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "approved"):
                ApprovedCorpus(manifest)

    def test_project_evidence_has_stable_line_citations_and_abstains(self):
        from app.modules.docs.project_evidence import find_project_evidence

        for query in ("backup restore", "ব্যাকআপ", "dataset provenance"):
            with self.subTest(query=query):
                results = find_project_evidence(query)
                self.assertTrue(results)
                self.assertEqual(results, find_project_evidence(query))
                self.assertRegex(results[0]["url"], r"^https://github\.com/.*#L\d+-L\d+$")
                self.assertLessEqual(len(results[0]["excerpt"]), 900)
        self.assertEqual([], find_project_evidence("random quantum mechanics quarks"))

    def test_reference_graph_only_returns_edges_incident_to_a_match(self):
        from app.ai.guidance_sources import related_guidance_sources

        links = related_guidance_sources({"who_dengue_primary_care"})
        self.assertEqual(1, len(links))
        self.assertEqual("who_arboviral_guideline", links[0]["to"]["id"])
        self.assertTrue(links[0]["to"]["url"].startswith("https://www.who.int/"))
        self.assertEqual([], related_guidance_sources({"unknown"}))

    def test_reference_search_ranks_allowlisted_sources_across_languages(self):
        from app.ai.guidance_sources import search_guidance_catalog

        for query in ("abdominal pain", "পেট ব্যথা", "pet betha"):
            with self.subTest(query=query):
                result = search_guidance_catalog(query)
                self.assertEqual("nhs_abdominal_pain", result[0]["id"])
                self.assertTrue(result[0]["url"].startswith("https://"))
        self.assertEqual([], search_guidance_catalog("quantum mechanics quarks"))
        self.assertEqual([], search_guidance_catalog("  "))

    def test_redacts_bangla_number_and_labelled_identity_fields(self):
        from app.ai.llm_extraction import redact_pii

        text = "নাম: পরীক্ষার ব্যক্তি\nঠিকানা: নমুনা ঠিকানা\nফোন ০১৭-১২৩৪৫৬৭৮\n৩ দিন ধরে কাশি"
        redacted = redact_pii(text)
        self.assertIn("[NAME]", redacted)
        self.assertIn("[ADDRESS]", redacted)
        self.assertIn("[PHONE]", redacted)
        self.assertIn("৩ দিন ধরে কাশি", redacted)
        self.assertNotIn("পরীক্ষার ব্যক্তি", redacted)
        self.assertNotIn("নমুনা ঠিকানা", redacted)

    def test_emergency_includes_basic_emergency_care(self):
        from app.ai.guidance_sources import retrieve_guidance_sources

        sources = retrieve_guidance_sources(
            symptoms=["shortness_of_breath"],
            safety_flags=["severe_respiratory_distress"],
        )
        self.assertEqual("who_basic_emergency_care", sources[0]["id"])
        self.assertTrue(all(source["url"].startswith("https://www.who.int/") for source in sources))

    def test_dengue_context_includes_regional_reference(self):
        from app.ai.guidance_sources import retrieve_guidance_sources

        ids = {source["id"] for source in retrieve_guidance_sources(
            symptoms=["fever", "rash"], safety_flags=[], possible_condition="Dengue"
        )}
        self.assertIn("who_dengue_primary_care", ids)
        self.assertIn("who_arboviral_guideline", ids)

    def test_every_card_says_it_is_not_treatment_advice(self):
        from app.ai.guidance_sources import retrieve_guidance_sources

        for source in retrieve_guidance_sources(symptoms=[], safety_flags=[]):
            self.assertIn("not patient-specific treatment advice", source["retrieval_note"])

    def test_fever_and_cough_do_not_surface_dengue_as_a_reference(self):
        from app.ai.guidance_sources import retrieve_guidance_sources

        sources = retrieve_guidance_sources(symptoms=["fever", "cough"], safety_flags=[])
        self.assertEqual([source["id"] for source in sources], ["nice_acute_respiratory_assessment"])

    def test_safety_graph_keeps_red_flags_before_ml_and_rag(self):
        from app.ai.care_pathway_graph import build_care_pathway_graph

        graph = build_care_pathway_graph(
            triage_level="EMERGENCY", safety_flags=["chest_pain"]
        )
        self.assertIn(["safety", "rag"], graph["edges"])
        self.assertNotIn("ml", {node["id"] for node in graph["nodes"]})
        self.assertEqual("emergency_referral", graph["nodes"][-1]["id"])

    def test_confirmed_emergency_bypasses_external_model_and_advisory_rankers(self):
        from unittest.mock import patch

        from app.modules.symptom_checker import service
        from app.schemas.triage import TriageLevel, TriageRequest

        with (
            patch.object(service, "llm_is_enabled", return_value=True),
            patch.object(service, "extract_with_llm", side_effect=AssertionError("provider called")),
            patch.object(service, "differential_with_provenance", side_effect=AssertionError("ranker called")),
            patch.object(service, "discovery_tier", side_effect=AssertionError("discovery called")),
        ):
            result = service.triage_symptoms(TriageRequest(symptoms="chest pain and difficulty breathing"))

        self.assertEqual(TriageLevel.EMERGENCY, result.triage_level)
        self.assertFalse(result.understanding["llm_used"])
        self.assertEqual("who_basic_emergency_care", result.evidence_sources[0]["id"])


if __name__ == "__main__":
    unittest.main()
