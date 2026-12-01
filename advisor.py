"""Choose a bounded repair from actual probe results."""
import json
import subprocess


def propose(failure, target, model=None):
    # Only this precise symptom is eligible for an inclusive-boundary edit.
    if (failure["stage"] != "test" or failure["mismatch_count"] != 1 or
            failure["examples"] != [{"bytes": target, "expected": target, "actual": 0}]):
        return "review"
    if model is None:
        return "include_limit"
    if not model or model.startswith("-"):
        raise ValueError("invalid model name")
    prompt = (
        "Diagnose a synthetic DMA regression. Return one JSON object with action "
        "include_limit (the maximum legal request must pass) or review. Evidence: "
        + json.dumps(failure)
    )
    reply = subprocess.run(["ollama", "run", model], input=prompt, text=True,
                           capture_output=True, check=True, timeout=120)
    decision = json.loads(reply.stdout)
    if not isinstance(decision, dict) or decision.get("action") not in ("include_limit", "review"):
        raise ValueError("unsupported repair decision")
    return decision["action"]
