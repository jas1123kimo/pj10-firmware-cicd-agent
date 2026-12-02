"""Choose a bounded repair from actual probe results."""
import json
import os


def propose(failure, target, model=None):
    # Only this precise symptom is eligible for an inclusive-boundary edit.
    if (failure["stage"] != "test" or failure["mismatch_count"] != 1 or
            failure["examples"] != [{"bytes": target, "expected": target, "actual": 0}]):
        return "review"
    if model is None:
        return "include_limit"
    if not model.strip():
        raise ValueError("an OpenAI model name is required")
    if not os.environ.get("OPENAI_API_KEY", "").strip():
        raise ValueError("OpenAI mode requires OPENAI_API_KEY")
    try:
        from openai import OpenAI, OpenAIError
    except ImportError:
        raise ValueError("install the OpenAI SDK with python3 -m pip install -r requirements.txt") from None

    schema = {
        "type": "object",
        "properties": {"action": {"type": "string", "enum": ["include_limit", "review"]}},
        "required": ["action"],
        "additionalProperties": False,
    }
    try:
        with OpenAI(timeout=30.0, max_retries=0) as client:
            response = client.responses.create(
                model=model,
                instructions=(
                    "Diagnose a synthetic DMA boundary regression. Requests from 1 through "
                    "target_bytes inclusive should transfer their full length. Choose "
                    "include_limit when the evidence supports an exclusive upper-bound error. "
                    "Choose review if the evidence is insufficient."
                ),
                input=json.dumps({"target_bytes": target, "probe_result": failure}),
                text={"format": {"type": "json_schema", "name": "dma_repair", "strict": True,
                                 "schema": schema}},
                store=False,
            )
    except OpenAIError as exc:
        # API errors may contain request details. Keep the trace safe to share.
        raise ValueError(f"OpenAI request failed ({type(exc).__name__})") from None
    if response.status != "completed" or not response.output_text:
        raise ValueError("OpenAI returned no completed repair decision")
    decision = json.loads(response.output_text)
    if not isinstance(decision, dict) or decision.get("action") not in ("include_limit", "review"):
        raise ValueError("unsupported repair decision")
    return decision["action"]
