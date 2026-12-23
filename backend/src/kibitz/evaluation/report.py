"""Turn evaluation outcomes into a JSON-ready report and a short text summary."""

from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from kibitz.domain.evaluation import (
    DEFAULT_THRESHOLDS,
    SampleOutcome,
    Scores,
    latency,
    precision_recall_curve,
    score,
    score_by_folder,
    score_by_service,
    total_cost,
)


def _scores(s: Scores) -> dict[str, Any]:
    return {**asdict(s), "precision": s.precision, "recall": s.recall}


def _sample(o: SampleOutcome) -> dict[str, Any]:
    return {
        "name": o.sample.name,
        "service": o.sample.service,
        "expected": sorted(o.sample.expected),
        "found": [
            {
                "imdb_id": t.imdb_id,
                "title": t.title,
                "confidence": t.confidence,
                "source_text": t.source_text,
                "box": asdict(t.box) if t.box else None,
            }
            for t in o.predicted
        ],
        "false_positives": sorted(o.false_positives()),
        "false_negatives": sorted(o.false_negatives()),
        "latency_ms": round(o.latency_ms, 2),
        "cost_usd": o.cost_usd,
        "error": o.error,
    }


def build_report(
    recognizer: str,
    dataset: str,
    outcomes: Sequence[SampleOutcome],
    unlabelled: Sequence[str] = (),
    git_sha: str = "unknown",
    thresholds: Sequence[float] = DEFAULT_THRESHOLDS,
) -> dict[str, Any]:
    lat = latency(outcomes)
    cost = total_cost(outcomes)
    return {
        "meta": {
            "recognizer": recognizer,
            "dataset": dataset,
            "frames": len(outcomes),
            "unlabelled_skipped": list(unlabelled),
            "git_sha": git_sha,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        },
        "overall": _scores(score(outcomes)),
        "latency": asdict(lat) if lat else None,
        "cost": {
            "total_usd": round(cost, 6),
            "per_frame_usd": round(cost / len(outcomes), 6) if outcomes else 0.0,
        },
        "by_service": {name: _scores(s) for name, s in score_by_service(outcomes).items()},
        "by_folder": {name: _scores(s) for name, s in score_by_folder(outcomes).items()},
        "threshold_sweep": [
            {"threshold": t, **_scores(s)} for t, s in precision_recall_curve(outcomes, thresholds)
        ],
        "samples": [_sample(o) for o in outcomes],
    }


def _pct(value: float | None) -> str:
    return "  n/a " if value is None else f"{value * 100:5.1f}%"


def _line(s: dict[str, Any]) -> str:
    return (
        f"precision {_pct(s['precision'])}  recall {_pct(s['recall'])}  "
        f"wrong {s['false_positives']:>3}  missed {s['false_negatives']:>3}"
    )


def format_text(report: dict[str, Any]) -> str:
    meta = report["meta"]
    lines = [
        f"Recognizer: {meta['recognizer']}    Dataset: {meta['dataset']}",
        f"Frames: {meta['frames']}"
        + (
            f" ({len(meta['unlabelled_skipped'])} unlabelled skipped)"
            if meta["unlabelled_skipped"]
            else ""
        ),
        "",
        f"Overall:  {_line(report['overall'])}  errors {report['overall']['errors']}",
    ]
    if report["latency"]:
        lat = report["latency"]
        lines.append(
            f"Latency:  p50 {lat['p50_ms']:.1f} ms  p95 {lat['p95_ms']:.1f} ms  "
            f"max {lat['max_ms']:.1f} ms"
        )
    cost = report["cost"]
    lines.append(
        f"Cost:     ${cost['total_usd']:.4f} total, ${cost['per_frame_usd']:.4f} per frame"
    )
    if report["by_service"]:
        lines += ["", "By service:"]
        lines += [
            f"  {name:<12} frames {s['frames']:>3}  {_line(s)}"
            for name, s in report["by_service"].items()
        ]
    # Folders add something only when services hold capture subfolders (netflix/2026-12-22_...).
    folders = report.get("by_folder", {})
    if any("/" in name for name in folders):
        lines += ["", "By folder (capture):"]
        lines += [
            f"  {name:<40} frames {s['frames']:>3}  {_line(s)}" for name, s in folders.items()
        ]
    lines += ["", "Confidence threshold sweep (keep titles at or above):"]
    lines += [f"  >= {row['threshold']:.2f}  {_line(row)}" for row in report["threshold_sweep"]]
    wrong = [
        (s, f)
        for s in report["samples"]
        for f in s["found"]
        if f["imdb_id"] in s["false_positives"]
    ]
    if wrong:
        lines += ["", "Wrong matches (a wrong title, or a title the label is missing?):"]
        for sample, found in wrong:
            source = f' from "{found["source_text"]}"' if found["source_text"] else ""
            lines.append(
                f"  {sample['name']}: {found['imdb_id']} {found['title']} "
                f"(confidence {found['confidence']:.2f}{source})"
            )
    errors = [s for s in report["samples"] if s["error"]]
    if errors:
        lines += ["", "Errors:"] + [f"  {s['name']}: {s['error']}" for s in errors]
    return "\n".join(lines)
