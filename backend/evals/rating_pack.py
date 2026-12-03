"""Blinded rating pack for the explanation study (RQ2b): do engineers rate the Copilot's explanation above the
detector's rule output and a plain one-call LLM answer?

    python -m evals.rating_pack          # writes paper/explanation_study/{rating_sheet,answer_key,context}.csv

Needs Postgres with the campaign incidents (the rule output is rebuilt from the stored detector result). The LLM
answers are the recorded gemini-2.5-flash drafts in evals/data/rq2. For each of the 30 frozen incidents the three
answers are shuffled (fixed seed) into options A/B/C with identical formatting and no evidence ids, model names or
system names. The mapping from option to system is written to a separate answer_key.csv that raters must not see.

It only prepares the pack. It records no ratings; the sheet's score columns are left blank for the raters.
"""

import csv
import itertools
import random
from pathlib import Path

from evals.rq2 import DATA, load_set, read_jsonl
from kubesage.copilot.context import load_context
from kubesage.copilot.graph import fallback_draft
from kubesage.copilot.tools import timeline_result
from kubesage.db.session import session_scope

OUT = Path(__file__).resolve().parents[2] / "paper" / "explanation_study"
MODEL = "gemini-2.5-flash"
SEED = 20261126
SYSTEMS = ("rules", "llm_only", "copilot")
RULES_TAG = "(Deterministic detector result; no validated AI diagnosis was produced.)"
COLUMNS = [
    "usefulness_1to5",
    "correctness_1to5",
    "actionability_1to5",
    "would_trust_without_checking_yes_no",
    "comment",
]


def render(d: dict) -> str:
    """One text layout for every system, so formatting does not reveal which one wrote it."""
    summary = d["summary"].replace(RULES_TAG, "").strip()  # the fallback text names itself; raters must not see that
    lines = [f"Diagnosis: {d['category']} (confidence: {d['confidence']})", f"Summary: {summary}", "Findings:"]
    lines += [f"  - {f['statement']}" for f in d.get("findings", [])]
    if d.get("ruled_out"):
        lines.append("Ruled out:")
        lines += [f"  - {r['category']}: {r['reason']}" for r in d["ruled_out"]]
    if d.get("recommendations"):
        lines.append("Recommendations:")
        lines += [f"  - {r['action']}: {r['rationale']}" for r in d["recommendations"]]
    return "\n".join(lines)


def context_line(ctx) -> str:
    t = timeline_result(ctx)
    phases = "; ".join(f"{p['name']} {p['duration_s']:.1f} s" for p in t["phases"] if not p.get("parent"))
    return f"Start-up took {t['total_s']:.1f} s against an SLO of {t['slo_s']:.1f} s. Phases: {phases}."


def main() -> None:
    stored = {
        s: {r["row_id"]: r for r in read_jsonl(DATA / "rq2" / f"{s}__{MODEL}.jsonl") if r["status"] == "ok"}
        for s in ("llm_only", "copilot")
    }
    rng = random.Random(SEED)
    OUT.mkdir(parents=True, exist_ok=True)
    sheet, key, context = [], [], []
    entries = load_set("rq2")
    orders = list(itertools.permutations(SYSTEMS))
    shuffled = list(range(len(entries)))
    rng.shuffle(shuffled)
    order_of = {i: orders[pos % len(orders)] for pos, i in enumerate(shuffled)}  # balanced Latin-style assignment
    for i, entry in enumerate(entries):
        row_id = entry["row_id"]
        with session_scope() as session:
            ctx = load_context(session, entry["incident_id"])
        ctx.history, ctx.past_incidents = [], []
        answers = {
            "rules": fallback_draft(ctx).model_dump(),
            "llm_only": stored["llm_only"][row_id]["draft"],
            "copilot": stored["copilot"][row_id]["draft"],
        }
        order = order_of[i]
        context.append({"incident": row_id, "what_the_raters_see": context_line(ctx)})
        for option, system in zip("ABC", order, strict=True):
            sheet.append(
                {"incident": row_id, "option": option, "answer": render(answers[system]), **dict.fromkeys(COLUMNS, "")}
            )
            key.append({"incident": row_id, "option": option, "system": system})
    for name, rows in (("rating_sheet.csv", sheet), ("answer_key.csv", key), ("context.csv", context)):
        with (OUT / name).open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    print(f"{len(context)} incidents, {len(sheet)} answers -> {OUT}")


if __name__ == "__main__":
    main()
