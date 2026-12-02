import re


def normalize_text(value: str) -> str:
    """Normalize punctuation, case, and whitespace for deterministic comparison."""

    return " ".join(re.sub(r"[^a-z0-9.%]+", " ", value.lower()).split())


def extract_number(value: str) -> str | None:
    """Return the first integer or decimal in an answer."""

    match = re.search(r"-?\d+(?:\.\d+)?", value.replace(",", ""))
    return match.group(0) if match else None


def extract_boolean(value: str) -> str | None:
    """Return a leading true/false or yes/no answer in canonical form."""

    match = re.match(r"\s*(true|false|yes|no)\b", value, flags=re.IGNORECASE)
    first_word = match.group(1).lower() if match else ""
    if first_word in {"true", "yes"}:
        return "true"
    if first_word in {"false", "no"}:
        return "false"
    return None


def answer_matches(case: dict, actual_answer: str) -> bool:
    """Score one answer according to the case's declared answer type."""

    expected = case["expected_answer"]
    answer_type = case["answer_type"]
    if answer_type == "number":
        return extract_number(actual_answer) == extract_number(expected)
    if answer_type == "boolean":
        return extract_boolean(actual_answer) == extract_boolean(expected)

    acceptable = [expected, *case.get("accepted_answers", [])]
    actual = normalize_text(actual_answer)
    return any(normalize_text(answer) in actual for answer in acceptable)


REFUSAL_CATEGORIES = {"unanswerable", "near_miss"}


def is_refusal(answer: str, supported: bool) -> bool:
    """True when the system declined to answer (unsupported or 'Not enough information')."""

    return not supported or normalize_text(answer).startswith("not enough information")


def reciprocal_rank(retrieved_source_ids: list[str], expected_source_id: str, k: int = 5) -> float:
    """1/rank of the first citation from the expected article within the top k, else 0."""

    for rank, source_id in enumerate(retrieved_source_ids[:k], start=1):
        if source_id == expected_source_id:
            return 1.0 / rank
    return 0.0


def recall_at_k(retrieved_source_ids: list[str], expected_source_id: str, k: int = 5) -> float:
    """1.0 if the expected article is cited in the top k, else 0.0 (one relevant article per case)."""

    return float(expected_source_id in retrieved_source_ids[:k])


def summarize(results: list[dict], k: int = 5) -> dict:
    """Aggregate per-case results into retrieval, answer and refusal metrics.

    Each result: {"case": dict, "retrieved_source_ids": list[str], "answer": str, "supported": bool}.
    Retrieval and false-refusal metrics use answerable cases; correct-refusal uses
    unanswerable and near-miss cases. A rate is None when its group is empty.
    """

    answerable = [r for r in results if r["case"].get("category", "answerable") == "answerable"]
    should_refuse = [r for r in results if r["case"].get("category") in REFUSAL_CATEGORIES]

    def mean(values: list[float]) -> float | None:
        return sum(values) / len(values) if values else None

    def refused(r: dict) -> bool:
        return is_refusal(r["answer"], r["supported"])

    return {
        "recall_at_k": mean(
            [recall_at_k(r["retrieved_source_ids"], r["case"]["source_id"], k) for r in answerable]
        ),
        "mrr": mean(
            [reciprocal_rank(r["retrieved_source_ids"], r["case"]["source_id"], k) for r in answerable]
        ),
        "answer_accuracy": mean(
            [float(not refused(r) and answer_matches(r["case"], r["answer"])) for r in answerable]
        ),
        "correct_refusal_rate": mean([float(refused(r)) for r in should_refuse]),
        "false_refusal_rate": mean([float(refused(r)) for r in answerable]),
        "answerable": len(answerable),
        "should_refuse": len(should_refuse),
    }
