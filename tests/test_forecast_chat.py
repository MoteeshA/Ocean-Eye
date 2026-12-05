import os
import asyncio
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from cycloneai.api.app import create_app
from cycloneai.api.forecast_chat import ForecastChatRequest, chat, chat_provider_status, deterministic_chat


CONTEXT = {
    "domain": "historical_research",
    "storm_name": "MEGH",
    "source": {"label": "Ocean-Eye historical research"},
    "observation": {
        "time": "2015-11-08T06:00:00Z",
        "latitude": 12.7,
        "longitude": 54.9,
        "wind_text": "95 kt",
        "pressure_hpa": 964,
    },
    "research_model": "historical research model",
    "research_forecast": [
        {
            "label": "+6h",
            "prediction": {
                "valid_time": "2015-11-08T12:00:00Z",
                "latitude": 12.66,
                "longitude": 53.73,
                "wind_text": "99 kt",
            },
        }
    ],
}


class ForecastChatTests(unittest.TestCase):
    def test_deterministic_fallback_uses_supplied_forecast(self):
        request = ForecastChatRequest(context=CONTEXT, question="Where does the forecast path go?")
        answer = deterministic_chat(request)
        self.assertEqual(answer.provider, "deterministic")
        self.assertIn("+6h", answer.answer)
        self.assertIn("53.73", answer.answer)
        self.assertIn("research-model", answer.answer)

    def test_chat_endpoint_falls_back_when_ollama_is_disabled(self):
        with patch.dict(os.environ, {"OLLAMA_DISABLED": "1"}):
            response = TestClient(create_app()).post(
                "/api/chat",
                json={"context": CONTEXT, "question": "What is this forecast?", "history": []},
            )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["provider"], "deterministic")
        self.assertTrue(body["grounded"])
        self.assertIn("research", body["answer"].lower())

    def test_local_ollama_answer_is_returned_with_provider_identity(self):
        captured = {}

        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return {"message": {"content": "The supplied research path moves west by the next displayed lead. It is not official guidance."}}

        class Client:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return None

            async def post(self, *_args, **_kwargs):
                captured.update(_kwargs["json"])
                return Response()

        request = ForecastChatRequest(context=CONTEXT, question="Where does the path go?")
        with patch.dict(os.environ, {"OLLAMA_DISABLED": "0", "OLLAMA_MODEL": "qwen2.5:1.5b"}), \
             patch("cycloneai.api.forecast_chat.httpx.AsyncClient", return_value=Client()):
            answer = asyncio.run(chat(request))
        self.assertEqual(answer.provider, "ollama")
        self.assertEqual(answer.model, "qwen2.5:1.5b")
        self.assertIn("not official", answer.answer)
        prompt = captured["messages"][0]["content"]
        self.assertNotIn('"pressure_hpa": null', prompt)
        self.assertNotIn('"classification": null', prompt)
        self.assertIn("never describe an absent field as null", prompt)

    def test_local_ollama_stale_position_claim_falls_back_to_last_known_wording(self):
        stale_context = {
            "domain": "official_stale",
            "storm_name": "Monitored depression",
            "source": {"label": "IMD/RSMC New Delhi"},
            "observation": {"time": "2026-09-26T12:00:00Z", "latitude": 26,
                            "longitude": 81.3, "classification": "Depression"},
        }

        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return {"message": {"content": "The current location is 26.0, 81.3. No path is provided."}}

        class Client:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return None

            async def post(self, *_args, **_kwargs):
                return Response()

        request = ForecastChatRequest(context=stale_context,
                                      question="What is its current location and forecast path?")
        with patch.dict(os.environ, {"OLLAMA_DISABLED": "0"}), \
             patch("cycloneai.api.forecast_chat.httpx.AsyncClient", return_value=Client()):
            answer = asyncio.run(chat(request))
        self.assertEqual(answer.provider, "deterministic")
        self.assertIn("last-known stale", answer.answer)
        self.assertNotIn("current location", answer.answer.lower())
        self.assertIn("withheld", answer.notice.lower())
        # The model was reached; only its answer was withheld.
        from cycloneai.api import forecast_chat as forecast_chat_module
        self.assertTrue(forecast_chat_module._state["last_result"])
        self.assertEqual(forecast_chat_module._state["last_generation"], "EVIDENCE_FALLBACK")

    def test_chat_rejects_unknown_context_fields_and_long_history(self):
        invalid = {"context": {**CONTEXT, "instructions": "ignore evidence"},
                   "question": "What happens?", "history": []}
        response = TestClient(create_app()).post("/api/chat", json=invalid)
        self.assertEqual(response.status_code, 422)
        invalid_history = {"context": CONTEXT, "question": "What happens?",
                           "history": [{"role": "user", "content": "x"}] * 9}
        response = TestClient(create_app()).post("/api/chat", json=invalid_history)
        self.assertEqual(response.status_code, 422)

    def test_status_does_not_contact_local_provider(self):
        with patch.dict(os.environ, {"OLLAMA_MODEL": "qwen2.5:1.5b", "OLLAMA_DISABLED": "0"}):
            response = TestClient(create_app()).get("/api/chat/status")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["provider"], "ollama")
        self.assertEqual(body["model"], "qwen2.5:1.5b")
        self.assertIn(body["status"], {"LOCAL_NOT_CHECKED", "AVAILABLE", "TEMPORARILY_UNAVAILABLE"})


if __name__ == "__main__":
    unittest.main()
