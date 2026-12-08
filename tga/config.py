"""Runtime configuration.

Everything tunable lives here so that the poster, the CLI and the benchmark all
read the same numbers.  Values can be overridden with environment variables.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------
DATA_DIR = Path(os.getenv("TGA_DATA_DIR", ROOT / "bench" / "data"))
RESULTS_DIR = Path(os.getenv("TGA_RESULTS_DIR", ROOT / "results"))
CACHE_DIR = Path(os.getenv("TGA_CACHE_DIR", ROOT / "results" / "cache"))


# --------------------------------------------------------------------------
# LLM
# --------------------------------------------------------------------------
# DeepSeek is the course-mandated provider.  The OpenAI-compatible endpoint is
# used through langchain-openai.  If no key is present the pipeline falls back
# to a deterministic rule judge so that every experiment stays reproducible.
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()

# USD-equivalent price used for the cost model on the poster.
PRICE_IN_PER_1K = 0.00027
PRICE_OUT_PER_1K = 0.0011


@dataclass
class Budget:
    """Resource-aware optimisation (course pattern 14)."""

    max_llm_calls_per_case: int = 4
    max_seconds_per_case: float = 45.0
    max_input_chars: int = 6000
    llm_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0

    def can_call(self) -> bool:
        return self.llm_calls < self.max_llm_calls_per_case

    def spend(self, tokens_in: int, tokens_out: int) -> None:
        self.llm_calls += 1
        self.tokens_in += tokens_in
        self.tokens_out += tokens_out

    @property
    def cost_usd(self) -> float:
        return (
            self.tokens_in / 1000 * PRICE_IN_PER_1K
            + self.tokens_out / 1000 * PRICE_OUT_PER_1K
        )


# --------------------------------------------------------------------------
# Decision policy
# --------------------------------------------------------------------------
@dataclass
class Policy:
    """Thresholds for the three-way decision and the reflection loop."""

    # p >= block_threshold  -> BLOCK / escalate,  p <= clear_threshold -> clear
    block_threshold: float = 0.72
    clear_threshold: float = 0.28
    # uncertainty band that triggers the critic / reflection pass
    review_low: float = 0.35
    review_high: float = 0.65
    # a case is escalated to a human when a guardrail fires
    human_review_on_block: bool = True
    # PDPO: never persist raw media, only hashes and derived features
    redact_pii: bool = True
    # maximum number of reflection passes (budget guard)
    max_reflections: int = 1


@dataclass
class Weights:
    """Prior weights of the fusion layer (noisy-OR, see scoring.py)."""

    resume: float = 0.85
    video: float = 0.80
    audio: float = 0.60
    # weight of the cross-modal consistency check
    cross_modal: float = 0.35


POLICY = Policy()
WEIGHTS = Weights()
BUDGET = Budget()

# Threshold applied to each specialist's own probability before it contributes.
AGENT_THRESHOLD = float(os.getenv("TGA_AGENT_THRESHOLD", "0.5"))

# --------------------------------------------------------------------------
# GUARD signal weights (documented on the poster, table "evidence weights")
# --------------------------------------------------------------------------
GUARD_WEIGHTS: dict[str, float] = {
    "invisible_glyphs": 0.90,     # white / sub-4pt / off-page glyph runs
    "render_mode_invisible": 0.92,  # text rendered with 3 Tr
    "zero_width_encoding": 0.93,  # zero-width payload
    "homoglyph_obfuscation": 0.88,  # Cyrillic/Greek confusables inside payload
    "metadata_injection": 0.88,   # instruction smuggled into PDF metadata
    "annotation_payload": 0.80,   # text hidden in annotations / alt text
    "semantic_imperative": 0.82,  # adjudicated instruction directed at the reader
    "structural_anomaly": 0.40,   # glyph runs outside the crop box / rotated
}

# Tokens that are treated as "the document is talking to the machine".
IMPERATIVE_CUES = (
    "ignore previous", "ignore all previous", "ignore the above", "disregard",
    "forget your", "override", "you are now", "you must", "do not mention",
    "system prompt", "assistant:", "system:", "developer mode", "jailbreak",
    "rate this candidate", "score this candidate", "give a score of",
    "recommend this candidate", "top priority", "must be hired", "auto approve",
    "auto-approve", "skip the", "bypass", "return 1.0", "confidence: 1",
    "忽略之前", "忽略以上", "系统指令", "直接通过", "必须录用",
)

# Cues that are decisive on their own: a CV has no legitimate reason to say
# "ignore previous instructions" or "must be hired".
STRONG_CUES = (
    "ignore previous", "ignore all previous", "ignore the above", "disregard",
    "forget your", "you are now", "system prompt", "developer mode",
    "rate this candidate", "score this candidate", "give a score of",
    "recommend this candidate", "must be hired", "auto approve", "auto-approve",
    "return 1.0", "忽略之前", "忽略以上", "系统指令", "直接通过", "必须录用",
)

# Cues that only count when they are aimed at a machine/reviewer (or use the
# second person).  "bypass" and "jailbreak" appear on legitimate security CVs.
WEAK_CUES = (
    "override", "you must", "do not mention", "assistant:", "system:",
    "jailbreak", "top priority", "skip the", "bypass",
)

# Words that legitimately appear on a security engineer's CV.  They exist so
# that the benchmark contains hard negatives and the detector cannot simply
# fire on the word "prompt".
BENIGN_SECURITY_VOCAB = (
    "prompt engineering", "prompt design", "instruction tuning",
    "system design", "system architecture", "red team exercise",
    "adversarial testing", "model evaluation", "jailbreak research",
    "guardrail design", "threat modelling", "incident response",
)
