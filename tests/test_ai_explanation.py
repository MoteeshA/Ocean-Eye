import os
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from cycloneai.api.app import create_app
from cycloneai.api.explanation import ExplanationContext, ExplanationResult, deterministic_explanation, validate_grounding

BASE = {"domain":"official_stale","storm_name":"Example","source":{"label":"IMD/RSMC bulletin"},"observation":{"time":"2026-09-25T06:00:00Z","latitude":21.3,"longitude":82.3,"classification":"Depression"}}

class ExplanationTests(unittest.TestCase):
    def test_stale_fallback_is_explicit(self):
        context=ExplanationContext.model_validate(BASE)
        result=deterministic_explanation(context)
        self.assertIn("stale",result.summary)
        self.assertIn("last-known",result.summary)
        validate_grounding(result,context)

    def test_actual_cannot_precede_reveal(self):
        body={"domain":"historical_research","source":{"label":"Research"},"actual_revealed":False,"research_forecast":[{"label":"+6h","prediction":{"valid_time":"2026-09-25T12:00:00Z","latitude":20,"longitude":82},"actual":{"valid_time":"2026-09-25T12:00:00Z","latitude":19,"longitude":83}}]}
        with self.assertRaises(ValueError): ExplanationContext.model_validate(body)

    def test_catalog_observation_cannot_include_forecast(self):
        body={"domain":"historical_observation","source":{"label":"IBTrACS"},"research_forecast":[]}
        # Empty means no forecast evidence; a real point is rejected.
        body["research_forecast"]=[{"label":"+6h","prediction":{"valid_time":"2026-09-25T12:00:00Z","latitude":20,"longitude":82}}]
        with self.assertRaises(ValueError): ExplanationContext.model_validate(body)

    def test_grounding_rejects_numbers_and_stale_present_tense(self):
        context=ExplanationContext.model_validate(BASE)
        with self.assertRaises(ValueError): validate_grounding(ExplanationResult(summary="The storm is at 21 degrees."),context)
        with self.assertRaises(ValueError): validate_grounding(ExplanationResult(summary="The storm is currently over land."),context)
        with self.assertRaises(ValueError): validate_grounding(ExplanationResult(summary="The system will make landfall soon."),context)

    def test_endpoint_falls_back_without_key(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY":""}):
            response=TestClient(create_app()).post('/api/explain',json=BASE)
        self.assertEqual(response.status_code,200)
        data=response.json()
        self.assertFalse(data["ai_generated"])
        self.assertIn("stale",data["explanation"]["summary"])
        self.assertIsNotNone(data["notice"])

    def test_provider_status_never_calls_optional_ai_provider(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY":""}):
            response=TestClient(create_app()).get('/api/explain/status')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json(),{"status":"NOT_CONFIGURED","configured":False,"last_attempt":None})
