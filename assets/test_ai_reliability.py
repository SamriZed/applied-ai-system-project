"""Automated reliability checks for PawPal AI.

Run with:
    python -m pytest assets/test_ai_reliability.py -v
"""

# pyright: reportMissingImports=false

import importlib.util
from pathlib import Path
import sys

import pytest

pytest.importorskip("sklearn")

PROJECT_ROOT = Path(__file__).resolve().parents[1] / "ai110-module2show-pawpal-starter"
AI_MODULE_PATH = PROJECT_ROOT / "pawpal_ai.py"

_spec = importlib.util.spec_from_file_location("pawpal_ai", AI_MODULE_PATH)
if _spec is None or _spec.loader is None:
    raise RuntimeError(f"Could not load module from {AI_MODULE_PATH}")

pawpal_ai = importlib.util.module_from_spec(_spec)
sys.modules["pawpal_ai"] = pawpal_ai
_spec.loader.exec_module(pawpal_ai)

PawPalAI = pawpal_ai.PawPalAI


def test_ai_confidence_is_bounded() -> None:
    """Confidence should always be a valid probability-like score."""
    ai = PawPalAI()
    _, score = ai.respond("how often should i walk my dog")
    assert 0.0 <= score <= 1.0


def test_known_question_meets_threshold() -> None:
    """A covered training-domain question should clear the confidence threshold."""
    ai = PawPalAI()
    answer, score = ai.respond("how often should i walk my dog")
    assert score >= ai.CONFIDENCE_THRESHOLD
    assert "not sure" not in answer.lower()


def test_unknown_question_uses_fallback() -> None:
    """Out-of-domain input should return a fallback and low confidence."""
    ai = PawPalAI()
    answer, score = ai.respond("explain quantum entanglement for satellites")
    assert score < ai.CONFIDENCE_THRESHOLD
    fallback_markers = ["not sure", "outside what i know", "don't have a great answer"]
    assert any(marker in answer.lower() for marker in fallback_markers)
