"""The prompt library must describe the code as it is, not as it was planned."""
import hashlib
import importlib
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent


class PromptLibraryTests(unittest.TestCase):
    def test_live_prompt_digest_matches_its_declared_version(self):
        from app.ai import llm_extraction
        from app.ai.prompt_library import PROMPTS

        record = PROMPTS[llm_extraction.PROMPT_ID]
        self.assertEqual(hashlib.sha256(llm_extraction.SYSTEM_PROMPT.encode("utf-8")).hexdigest(), record.sha256)
        # Edit SYSTEM_PROMPT -> bump PROMPT_VERSION and update this pin together.
        self.assertEqual(("2026.12.1", "b350fad6facf9f44c9f94bf971235428c9837360da5ff99522d7dd9767e6fbcd"),
                         (record.version, record.sha256))

    def test_every_named_module_and_test_exists(self):
        from app.ai.prompt_library import PROMPTS, SUBMITTED_ENTRIES

        modules = {record.module for record in PROMPTS.values()}
        tests = {name for record in PROMPTS.values() for name in record.evaluated_by}
        for entry in SUBMITTED_ENTRIES:
            modules.update(entry.implementation)
            tests.update(entry.evaluated_by)
        for module in sorted(modules):
            with self.subTest(module=module):
                importlib.import_module(module)
        for test in sorted(tests):
            with self.subTest(test=test):
                self.assertTrue((TESTS / f"{test.split('.', 1)[1]}.py").is_file(), test)

    def test_status_is_honest(self):
        from app.ai.prompt_library import PROMPTS, SUBMITTED_ENTRIES

        self.assertEqual(6, len(SUBMITTED_ENTRIES))
        for entry in SUBMITTED_ENTRIES:
            self.assertIn(entry.status, {"prompt", "deterministic", "not_implemented"})
            self.assertEqual(entry.status == "not_implemented", not entry.implementation, entry.name)
        # Only one prompt is sent to a model; a "prompt" entry must point at it.
        self.assertEqual(1, len(PROMPTS))
        for entry in SUBMITTED_ENTRIES:
            if entry.status == "prompt":
                self.assertIn("app.ai.llm_extraction", entry.implementation)

    def test_provenance_carries_the_prompt_version(self):
        from app.ai.llm_extraction import PROMPT_VERSION, extract_with_llm

        _, provenance = extract_with_llm("jor ar matha betha")
        self.assertEqual(PROMPT_VERSION, provenance["prompt"]["version"])


if __name__ == "__main__":
    unittest.main()
