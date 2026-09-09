"""Real captured omissions versus synthetic representability; no NLI attestation."""

import copy
import json
import unittest

import completeness_comparison_offline as offline
from app.services.research_evidence import Catalog
from app.services.research_generation import generation_schema, to_semantic
from pydantic import ValidationError


class CompletenessContract(unittest.TestCase):
    def setUp(self):
        path = (offline.probe.ROOT /
                "evaluation/opportunity-research/v0/captured-completeness-v3.json")
        self.capture = json.loads(path.read_text())
        self.catalog = Catalog.model_validate(self.capture["catalog"])
        self.schema = generation_schema(self.catalog)

    def test_real_v3_still_passes_structure_without_proving_completeness(self):
        draft = self.schema.model_validate(self.capture["draft"])
        self.assertEqual(len(draft.opportunities[0].facts), 13)
        self.assertFalse(any(f.kind == "relevance" for f in draft.opportunities[0].facts))
        facts = draft.model_dump(mode="json")["opportunities"][0]["facts"]
        support = next(f for f in facts if f["kind"] == "support")
        entries = {e.evidence_id: e for e in self.catalog.entries}
        self.assertIn("100%", support["text"])
        self.assertNotIn("100%", entries[support["evidence_ids"][0]].quote)
        self.assertTrue(any("100%" in e.quote for e in self.catalog.entries))
        self.assertTrue(any("DNSH" in e.quote for e in self.catalog.entries))
        self.assertFalse(any("DNSH" in f.get("text", "") for f in facts))
        # These are observations of THIS capture, not a general entailment detector.
        to_semantic(draft)

    def test_synthetic_decisive_comparison_and_explicit_gaps_fit_unchanged_schema(self):
        raw = offline.synthetic_draft(self.capture["catalog"])
        draft = self.schema.model_validate(raw)
        semantic = to_semantic(draft)
        self.assertEqual(len(draft.opportunities[0].facts), 14)
        self.assertEqual(semantic.opportunities[0].beneficiaries.coverage, "INCOMPLETE")
        self.assertTrue(all(
            q.startswith("Da verificare") for q in draft.opportunities[0].questions))
        relevance = next(c for c in semantic.opportunities[0].claims if c.field == "relevance")
        self.assertEqual(relevance.nature, "INFERENCE")
        self.assertIn("40.000 EUR", relevance.text)
        self.assertIn("50.000 EUR", relevance.text)
        self.assertIn("IVA", relevance.text)
        before = draft.model_dump(mode="json")
        to_semantic(draft)
        self.assertEqual(draft.model_dump(mode="json"), before)
        over = copy.deepcopy(raw)
        over["opportunities"][0]["facts"].append(raw["opportunities"][0]["facts"][0])
        with self.assertRaises(ValidationError):
            self.schema.model_validate(over)
        bad = copy.deepcopy(raw)
        bad["opportunities"][0]["facts"][1]["evidence_ids"] = ["ev_invented"]
        with self.assertRaises(ValidationError):
            self.schema.model_validate(bad)


if __name__ == "__main__":
    unittest.main()
