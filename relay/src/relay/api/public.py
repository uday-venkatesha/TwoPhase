"""Publish only allowlisted aggregate measurements from a saved real-model report."""

import json
from pathlib import Path

from relay.llm.types import JsonObject


def summary(project: Path) -> JsonObject:
    """Keep scripted measurements, transcripts and private provenance out of the public view."""
    try:
        report = json.loads((project / "evals/results/latest.json").read_text())
        provenance = report["provenance"]
        if provenance["backend"] != "openai" or provenance["measurement"] != "model-evaluation":
            raise ValueError("No measured report")
        result: JsonObject = {"available": True, "backend": "openai"}
        for name in (
            "trial_count",
            "task_successes",
            "compliant_successes",
            "failed_trials",
            "pass1_exact",
            "pass4_exact",
        ):
            value = report[name]
            if value is not None and type(value) not in (str, int):
                raise ValueError("Invalid aggregate")
            result[name] = value
        for name in ("started_at", "config", "selection"):
            value = provenance[name]
            if not isinstance(value, str):
                raise ValueError("Invalid provenance")
            result[name] = value
        result["note"] = (
            "Saved finite evaluation; pass4 is unavailable with fewer than four trials per task. Not a general safety guarantee."
        )
        return result
    except (OSError, ValueError, KeyError, TypeError):
        return {"available": False}
