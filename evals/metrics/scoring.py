from __future__ import annotations

from backend.schemas.kestrel import DetectorBenchmarkSchema


def compute_detector_metrics(
    tp: int, fp: int, fn: int, tn: int, name: str
) -> DetectorBenchmarkSchema:
    prec = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    return DetectorBenchmarkSchema(
        detector=name,
        true_positives=tp,
        false_positives=fp,
        false_negatives=fn,
        true_negatives=tn,
        precision=round(prec, 4),
        recall=round(rec, 4),
        f1=round(f1, 4),
    )
