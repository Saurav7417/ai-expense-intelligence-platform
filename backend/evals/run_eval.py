"""Reproducible categorization evaluation.

Usage (from backend/):
    python -m evals.run_eval --mode rules       # deterministic baseline, no network, no API key
    python -m evals.run_eval --mode pipeline    # full pipeline: LLM + validation + rules fallback
                                                # requires LLM_PROVIDER / LLM_API_KEY / LLM_MODEL in env

Writes evals/results/<mode>_<UTC timestamp>.json and .md. Numbers in the README must come from these files.
The dataset is SYNTHETIC and was written by the project author, so results are an optimistic
sanity check, not a measure of real-world accuracy.
"""
import argparse
import csv
import hashlib
import json
import platform
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from app.config import Settings, get_settings
from app.services.categorization.categorizer import CatInput, categorize_batch
from app.services.categorization.taxonomy import CategorySlug
from app.services.llm_client import get_llm_client
from app.services.sanitize import normalize_merchant

HERE = Path(__file__).parent
LABELS = [c.value for c in CategorySlug]


def load_dataset(path: Path) -> list[dict]:
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    for r in rows:
        assert r["expected_category"] in LABELS, f"bad label in row {r['id']}"
    return rows


def prf(y_true: list[str], y_pred: list[str]) -> dict:
    out = {}
    for lab in LABELS:
        tp = sum(t == lab and p == lab for t, p in zip(y_true, y_pred))
        fp = sum(t != lab and p == lab for t, p in zip(y_true, y_pred))
        fn = sum(t == lab and p != lab for t, p in zip(y_true, y_pred))
        prec = tp / (tp + fp) if tp + fp else None
        rec = tp / (tp + fn) if tp + fn else None
        f1 = 2 * prec * rec / (prec + rec) if prec and rec else (0.0 if (tp + fn) else None)
        out[lab] = {"precision": prec, "recall": rec, "f1": f1, "support": tp + fn, "predicted": tp + fp}
    return out


def evaluate(rows: list[dict], settings: Settings, mode: str) -> dict:
    llm = get_llm_client(settings) if mode == "pipeline" else None
    if mode == "pipeline" and llm is None:
        sys.exit("pipeline mode needs a configured LLM (set LLM_PROVIDER and LLM_API_KEY). "
                 "Nothing was run and no results were written.")
    items = [CatInput(r["merchant"], r["description"], float(r["amount"]), normalize_merchant(r["merchant"]))
             for r in rows]
    s2 = settings.model_copy(update={"llm_max_rows_per_import": 10_000})
    results = categorize_batch(items, s2, llm, {})
    y_true = [r["expected_category"] for r in rows]
    y_pred = [r.category for r in results]
    correct = [t == p for t, p in zip(y_true, y_pred)]

    by_kind = defaultdict(list)
    for r, ok in zip(rows, correct):
        by_kind[r["kind"]].append(ok)
    by_source = Counter(r.source for r in results)
    acc_by_source = {s: sum(ok for res, ok in zip(results, correct) if res.source == s) / n
                     for s, n in by_source.items()}
    errors = Counter((t, p) for t, p, ok in zip(y_true, y_pred, correct) if not ok)
    per_cat = prf(y_true, y_pred)
    f1s = [v["f1"] for v in per_cat.values() if v["f1"] is not None]

    report = {
        "n_examples": len(rows),
        "accuracy": sum(correct) / len(rows),
        "macro_f1": sum(f1s) / len(f1s),
        "accuracy_by_kind": {k: {"n": len(v), "accuracy": sum(v) / len(v)} for k, v in sorted(by_kind.items())},
        "predictions_by_source": dict(by_source),
        "accuracy_by_source": acc_by_source,
        "per_category": per_cat,
        "top_confusions": [{"expected": t, "predicted": p, "count": c} for (t, p), c in errors.most_common(8)],
        "misclassified": [{"id": r["id"], "merchant": r["merchant"], "description": r["description"][:60],
                           "kind": r["kind"], "expected": t, "predicted": p, "source": res.source}
                          for r, t, p, res, ok in zip(rows, y_true, y_pred, results, correct) if not ok],
    }
    if mode == "pipeline":
        llm_rows = [(res, ok) for res, ok in zip(results, correct) if res.source == "llm"]
        report["llm_fallback_rate"] = 1 - len(llm_rows) / len(rows)
        report["llm_errors_seen"] = sorted({r.llm_error for r in results if r.llm_error})
        bins = defaultdict(list)
        for res, ok in llm_rows:
            b = min(int((res.confidence or 0) * 5), 4)
            bins[f"{b/5:.1f}-{(b+1)/5:.1f}"].append(ok)
        report["measured_confidence_vs_accuracy"] = {
            k: {"n": len(v), "accuracy": sum(v) / len(v)} for k, v in sorted(bins.items())}
    return report


def metadata(mode: str, dataset: Path, settings: Settings) -> dict:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                                cwd=HERE).stdout.strip() or None
    except OSError:
        commit = None
    meta = {"run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "mode": mode,
            "dataset": dataset.name, "dataset_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest()[:16],
            "python": platform.python_version(), "git_commit": commit,
            "review_confidence_threshold": settings.review_confidence_threshold}
    if mode == "pipeline":
        from app.services.llm_client import HttpLLMClient
        c = HttpLLMClient(settings)
        meta.update({"llm_provider": c.provider, "llm_model": c.model, "temperature": 0,
                     "batch_size": settings.llm_batch_size, "timeout_s": settings.llm_timeout_seconds,
                     "max_retries": settings.llm_max_retries})
    else:
        meta.update({"llm_provider": None, "llm_model": None})
    return meta


def pct(x) -> str:
    return "n/a" if x is None else f"{x*100:.1f}%"


def to_markdown(meta: dict, rep: dict) -> str:
    L = [f"# Categorization evaluation ({meta['mode']})", "",
         "Synthetic dataset written by the project author; optimistic by construction.", "",
         "| Field | Value |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in meta.items()]
    L += ["", f"**Examples:** {rep['n_examples']}  |  **Accuracy:** {pct(rep['accuracy'])}  |  "
          f"**Macro-F1:** {pct(rep['macro_f1'])}", "", "## Accuracy by slice", "| Slice | n | Accuracy |", "|---|---|---|"]
    L += [f"| {k} | {v['n']} | {pct(v['accuracy'])} |" for k, v in rep["accuracy_by_kind"].items()]
    L += ["", "## Per category", "| Category | Precision | Recall | F1 | Support |", "|---|---|---|---|---|"]
    L += [f"| {k} | {pct(v['precision'])} | {pct(v['recall'])} | {pct(v['f1'])} | {v['support']} |"
          for k, v in rep["per_category"].items()]
    L += ["", f"## Prediction sources: {rep['predictions_by_source']}", "", "## Top confusions"]
    L += [f"- expected `{c['expected']}` -> predicted `{c['predicted']}`: {c['count']}" for c in rep["top_confusions"]]
    if "measured_confidence_vs_accuracy" in rep:
        L += ["", "## Model-reported confidence vs measured accuracy (LLM rows only)", "| Confidence bin | n | Accuracy |", "|---|---|---|"]
        L += [f"| {k} | {v['n']} | {pct(v['accuracy'])} |" for k, v in rep["measured_confidence_vs_accuracy"].items()]
        L += ["", f"LLM fallback rate: {pct(rep['llm_fallback_rate'])}"]
    L += ["", f"## Misclassified ({len(rep['misclassified'])})", "| id | merchant | kind | expected | predicted | source |", "|---|---|---|---|---|---|"]
    L += [f"| {m['id']} | {m['merchant']} | {m['kind']} | {m['expected']} | {m['predicted']} | {m['source']} |"
          for m in rep["misclassified"]]
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["rules", "pipeline"], default="rules")
    ap.add_argument("--dataset", type=Path, default=HERE / "dataset.csv")
    args = ap.parse_args()
    settings = get_settings()
    rows = load_dataset(args.dataset)
    rep = evaluate(rows, settings, args.mode)
    meta = metadata(args.mode, args.dataset, settings)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    (out / f"{args.mode}_{stamp}.json").write_text(json.dumps({"metadata": meta, "report": rep}, indent=2))
    md = to_markdown(meta, rep)
    (out / f"{args.mode}_{stamp}.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
