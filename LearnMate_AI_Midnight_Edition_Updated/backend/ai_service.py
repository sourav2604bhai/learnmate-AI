import json
import os
import re
from pathlib import Path
from typing import Any

import httpx


def _load_dotenv() -> None:
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_dotenv()


def get_ai_status() -> dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    return {
        "provider": "gemini" if api_key else "demo_fallback",
        "gemini_configured": bool(api_key),
        "model": model,
    }


def _extract_json(text: str) -> Any:
    cleaned = text.strip()
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fenced:
        cleaned = fenced.group(1).strip()
    return json.loads(cleaned)


async def _call_gemini(prompt: str, expect_json: bool = False) -> str | None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload: dict[str, Any] = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4},
    }
    if expect_json:
        payload["generationConfig"]["responseMimeType"] = "application/json"

    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                return None
            parts = candidates[0].get("content", {}).get("parts") or []
            return "".join(p.get("text", "") for p in parts).strip() or None
    except Exception:
        return None


async def generate_learning_plan(topic: str, level: str, goal: str) -> dict[str, Any]:
    prompt = (
        f"Create a concise 4-module personalized learning plan for '{topic}' at '{level}' level. "
        f"Student goal: '{goal or 'Build strong understanding'}'. "
        "Return JSON with key 'modules': a list of 4 objects, each with "
        "'title' (short string), 'summary' (1 sentence), 'content' (3-4 clear sentences explaining the concept), "
        "and 'topic_tag' (short subtopic label)."
    )
    raw = await _call_gemini(prompt, expect_json=True)
    if raw:
        try:
            parsed = _extract_json(raw)
            modules = parsed.get("modules") if isinstance(parsed, dict) else parsed
            if isinstance(modules, list) and len(modules) >= 2:
                normalized = []
                for idx, m in enumerate(modules[:5]):
                    normalized.append(
                        {
                            "title": str(m.get("title", f"{topic} Part {idx + 1}")),
                            "summary": str(m.get("summary", f"Core concepts for {topic}.")),
                            "content": str(m.get("content", f"Study the fundamentals of {topic} at {level} level.")),
                            "topic_tag": str(m.get("topic_tag", m.get("title", topic))),
                        }
                    )
                return {"source": "gemini", "modules": normalized}
        except Exception:
            pass

    # Demo fallback
    return {
        "source": "demo_fallback",
        "modules": [
            {
                "title": f"Foundations of {topic}",
                "summary": f"Core terminology and mental models for {topic} ({level}).",
                "content": (
                    f"Start {topic} by mastering the foundational vocabulary and core principles. "
                    f"At the {level} level, focus on how key building blocks fit together rather than memorizing details. "
                    f"Keep your goal in mind: {goal or 'steady mastery through practice'}."
                ),
                "topic_tag": f"{topic} Foundations",
            },
            {
                "title": f"Core Techniques in {topic}",
                "summary": f"Apply essential patterns and methods used in {topic}.",
                "content": (
                    f"Once the basics are clear, practice applying standard {topic} techniques to small examples. "
                    "Break problems into smaller steps and check your assumptions at each stage. "
                    "Use the AI Tutor tab whenever a step feels unclear."
                ),
                "topic_tag": f"{topic} Core Techniques",
            },
            {
                "title": f"Common Pitfalls & Debugging",
                "summary": f"Spot and fix frequent mistakes learners make in {topic}.",
                "content": (
                    f"Every {level} learner runs into predictable edge cases in {topic}. "
                    "Identifying why an approach fails is one of the fastest ways to build intuition. "
                    "Review quiz feedback carefully to turn weak spots into strengths."
                ),
                "topic_tag": f"{topic} Pitfalls",
            },
            {
                "title": f"Mini Practice & Synthesis",
                "summary": f"Combine concepts from {topic} in a short applied challenge.",
                "content": (
                    f"Bring together everything you learned in {topic} by solving a multi-step exercise. "
                    "Test your recall in the Study Arena and schedule a quick review task in your Study Planner."
                ),
                "topic_tag": f"{topic} Synthesis",
            },
        ],
    }


async def generate_quiz(topic_tag: str, level: str = "Beginner", count: int = 3) -> dict[str, Any]:
    prompt = (
        f"Create {count} multiple-choice quiz questions on '{topic_tag}' for a '{level}' learner. "
        "Return JSON with key 'questions': a list of objects each having "
        "'question' (string), 'options' (array of 4 strings), 'correct_index' (0-3 int), "
        "and 'explanation' (1 concise sentence)."
    )
    raw = await _call_gemini(prompt, expect_json=True)
    if raw:
        try:
            parsed = _extract_json(raw)
            qs = parsed.get("questions") if isinstance(parsed, dict) else parsed
            if isinstance(qs, list) and len(qs) >= 1:
                valid = []
                for q in qs[:count]:
                    opts = q.get("options") or []
                    if len(opts) == 4 and isinstance(q.get("correct_index"), int):
                        valid.append(
                            {
                                "question": str(q["question"]),
                                "options": [str(o) for o in opts],
                                "correct_index": max(0, min(3, q["correct_index"])),
                                "explanation": str(q.get("explanation", "Review the lesson summary for details.")),
                            }
                        )
                if valid:
                    return {"source": "gemini", "questions": valid}
        except Exception:
            pass

    # Demo fallback questions tailored to topic_tag
    bank = [
        {
            "question": f"What is the best first step when learning {topic_tag}?",
            "options": [
                "Understand core concepts and test with small examples",
                "Skip fundamentals and memorize advanced edge cases",
                "Avoid practicing until reading everything twice",
                "Ignore feedback from mistakes",
            ],
            "correct_index": 0,
            "explanation": f"Building a clear mental model of {topic_tag} with small examples accelerates mastery.",
        },
        {
            "question": f"Which habit most effectively strengthens weak areas in {topic_tag}?",
            "options": [
                "Only repeating topics you already score 100% on",
                "Targeted practice quizzes paired with scheduled review",
                "Guessing without reading explanations",
                "Never tracking progress over time",
            ],
            "correct_index": 1,
            "explanation": "Targeted practice and spaced review directly address weak topics.",
        },
        {
            "question": f"When you miss a question on {topic_tag}, what should you do next?",
            "options": [
                "Read the explanation and ask the AI Tutor for a simpler example",
                "Delete the learning plan immediately",
                "Assume the topic cannot be learned",
                "Skip all remaining modules",
            ],
            "correct_index": 0,
            "explanation": "Reviewing explanations and asking targeted questions turns mistakes into retention.",
        },
    ]
    return {"source": "demo_fallback", "questions": bank[:count]}


async def generate_tutor_reply(topic: str, level: str, module_title: str, question: str) -> dict[str, Any]:
    prompt = (
        f"You are LearnMate AI, a friendly, concise tutor. Topic: {topic} ({level}). "
        f"Current lesson: {module_title}. Student asks: {question}\n"
        "Answer clearly in 3-5 sentences with one concrete example."
    )
    raw = await _call_gemini(prompt, expect_json=False)
    if raw:
        return {"source": "gemini", "reply": raw}

    return {
        "source": "demo_fallback",
        "reply": (
            f"Great question about **{module_title}** ({topic})! "
            f"At the {level} level, it helps to connect \"{question}\" to a simple step-by-step example: "
            "first identify the inputs or core rule, apply one small transformation at a time, and verify the output. "
            "Try a quick 3-question quiz in this module or Study Arena to lock it in."
        ),
    }
