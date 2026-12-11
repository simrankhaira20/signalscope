"""Multi-label topic classification against the controlled taxonomy in
docs/data_model.md. Keyword-based, not a trained model — per
docs/architecture.md this is deliberately "lightweight NLP," not an ML
dependency, for a taxonomy this small and this literal (the topic names
themselves are close to their own keyword sets). A signal can match
zero, one, or several topics; zero matches is a valid, common outcome,
not an error.
"""
from __future__ import annotations

import re
from typing import Any

# Keyword lists are intentionally specific phrases/word-boundaries, not
# single generic words (avoiding the "AI" false-positive-everywhere
# problem found during entity-resolution testing).
TOPIC_KEYWORDS: dict[str, list[str]] = {
    "LLMs": ["large language model", "llm", "gpt-", "chatbot", "language model"],
    "AI Agents": ["ai agent", "autonomous agent", "agentic", "multi-agent"],
    "Multimodal AI": ["multimodal", "vision-language", "text-to-image", "text-to-video", "image generation"],
    "Generative AI": ["generative ai", "genai", "diffusion model", "text-to-speech"],
    "AI Infrastructure": ["gpu cluster", "ai chip", "ai infrastructure", "inference server", "data center"],
    "Model Training": ["pretraining", "fine-tun", "training run", "reinforcement learning", "rlhf"],
    "Inference": ["inference latency", "quantization", "model serving", "inference optimization"],
    "AI Coding Tools": ["ai coding", "code generation", "copilot", "coding assistant", "code completion"],
    "Robotics": ["robot", "robotics", "humanoid"],
    "Computer Vision": ["computer vision", "object detection", "image classification", "image recognition"],
    "AI Safety": ["ai safety", "alignment", "jailbreak", "red team", "existential risk"],
    "AI Regulation": ["ai regulation", "ai act", "ai policy", "ai law", "executive order"],
    "Open Source AI": ["open source", "open-source", "open weights"],
    "AI Research": ["research paper", "arxiv", "benchmark", "state-of-the-art", "sota"],
}

_COMPILED = {
    topic: [re.compile(rf"\b{re.escape(kw)}", re.IGNORECASE) for kw in keywords]
    for topic, keywords in TOPIC_KEYWORDS.items()
}


def classify_signal(signal: dict[str, Any]) -> list[str]:
    text = f"{signal.get('title', '')} {signal.get('description', '')}".lower()
    matched = []
    for topic, patterns in _COMPILED.items():
        if any(p.search(text) for p in patterns):
            matched.append(topic)
    return matched


def classify_signals(signals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Returns signal_topics rows: (signal_id, topic, confidence).
    Confidence is fixed at 1.0 for a keyword hit — this is a rule-based
    match, not a probabilistic one; there's no finer-grained score to
    report honestly."""
    rows = []
    for signal in signals:
        for topic in classify_signal(signal):
            rows.append({"signal_id": signal["signal_id"], "topic": topic, "confidence": 1.0})
    return rows
