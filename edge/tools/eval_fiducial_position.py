"""
Evaluate fiducial center localization error against ground-truth labels.

YOLO 라벨(정규화 cx cy w h)을 픽셀 좌표로 환산해
탐지 중심과의 거리(px) 통계를 계산한다.

Usage:
  python edge/tools/eval_fiducial_position.py \
    --model ./weights/best.pt \
    --data-yaml ./dataset/data.yaml \
    --fiducial-class 2 \
    --conf 0.25 \
    --tolerance 1.0
"""

from __future__ import annotations

import argparse
import csv
import math
import statistics
from pathlib import Path
from typing import Any

import cv2
import yaml
from ultralytics import YOLO


def load_val_dir(data_yaml: Path) -> Path:
    data = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid YAML: {data_yaml}")
    base = Path(str(data.get("path", ".")))
    if not base.is_absolute():
        base = (data_yaml.parent / base).resolve()
    val_rel = data.get("val")
    if not val_rel:
        raise ValueError("data.yaml must include 'val'")
    return (base / str(val_rel)).resolve()


def label_path_for(image_path: Path) -> Path:
    """images/val/x.jpg → labels/val/x.txt (YOLO 표준 레이아웃)"""
    parts = list(image_path.parts)
    try:
        idx = len(parts) - 1 - parts[::-1].index("images")
        parts[idx] = "labels"
    except ValueError:
        pass
    label = Path(*parts).with_suffix(".txt")
    return label


def read_gt_fiducial_centers(label_file: Path, img_w: int, img_h: int, fid_cls: int) -> list[tuple[float, float]]:
    """YOLO 라벨에서 fiducial 클래스 중심을 픽셀 좌표(float)로 반환."""
    if not label_file.exists():
        return []
    centers: list[tuple[float, float]] = []
    for line in label_file.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) < 5:
            continue
        try:
            cls = int(float(parts[0]))
            if cls != fid_cls:
                continue
            cx_n, cy_n = float(parts[1]), float(parts[2])
        except ValueError:
            continue
        centers.append((cx_n * img_w, cy_n * img_h))
    return centers


def match_centers(
    detections: list[tuple[float, float]],
    gts: list[tuple[float, float]],
) -> list[tuple[int, int, float]]:
    """
    그리디 최근접 매칭. 각 검출을 가장 가까운(아직 미매칭) GT와 짝짓는다.
    Returns: [(det_idx, gt_idx, distance_px), ...]
    """
    pairs: list[tuple[int, int, float]] = []
    used_gt: set[int] = set()

    candidates: list[tuple[float, int, int]] = []
    for di, (dx, dy) in enumerate(detections):
        for gi, (gx, gy) in enumerate(gts):
            d = math.hypot(dx - gx, dy - gy)
            candidates.append((d, di, gi))
    candidates.sort()
    used_det: set[int] = set()
    for d, di, gi in candidates:
        if di in used_det or gi in used_gt:
            continue
        used_det.add(di)
        used_gt.add(gi)
        pairs.append((di, gi, d))
    return pairs


def evaluate(
    model_path: Path,
    val_dir: Path,
    fid_cls: int,
    conf: float,
    tolerances: list[float],
) -> dict[str, Any]:
    model = YOLO(str(model_path))

    exts = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
    images = [p for p in sorted(val_dir.glob("*")) if p.suffix.lower() in exts]
    if not images:
        raise ValueError(f"No images in: {val_dir}")

    distances: list[float] = []
    total_gt = 0
    total_det = 0
    matched = 0
    per_image: list[dict[str, Any]] = []

    for img_path in images:
        img = cv2.imread(str(img_path))
        if img is None:
            continue
        h, w = img.shape[:2]
        label_file = label_path_for(img_path)
        gts = read_gt_fiducial_centers(label_file, w, h, fid_cls)
        total_gt += len(gts)

        results = model.predict(source=str(img_path), conf=conf, verbose=False)
        det_centers: list[tuple[float, float]] = []
        if results and results[0].boxes is not None and results[0].boxes.cls is not None:
            for cls_t, xywh in zip(results[0].boxes.cls.tolist(), results[0].boxes.xywh.tolist()):
                if int(cls_t) != fid_cls:
                    continue
                det_centers.append((float(xywh[0]), float(xywh[1])))
        total_det += len(det_centers)

        pairs = match_centers(det_centers, gts)
        matched += len(pairs)
        img_dists = [d for _, _, d in pairs]
        distances.extend(img_dists)
        per_image.append({
            "image": img_path.name,
            "gt": len(gts),
            "det": len(det_centers),
            "matched": len(pairs),
            "max_px": round(max(img_dists), 4) if img_dists else None,
            "mean_px": round(sum(img_dists) / len(img_dists), 4) if img_dists else None,
        })

    if not distances:
        return {
            "summary": {
                "images": len(images),
                "total_gt": total_gt,
                "total_det": total_det,
                "matched": 0,
                "note": "no matched fiducials",
            },
            "per_image": per_image,
        }

    sorted_d = sorted(distances)
    n = len(sorted_d)
    p95 = sorted_d[min(n - 1, int(round(0.95 * (n - 1))))]
    summary = {
        "images": len(images),
        "total_gt": total_gt,
        "total_det": total_det,
        "matched": matched,
        "recall": round(matched / total_gt, 4) if total_gt else 0.0,
        "precision": round(matched / total_det, 4) if total_det else 0.0,
        "mean_px": round(statistics.fmean(distances), 4),
        "median_px": round(statistics.median(distances), 4),
        "p95_px": round(p95, 4),
        "max_px": round(max(distances), 4),
    }
    for tol in tolerances:
        within = sum(1 for d in distances if d <= tol)
        summary[f"within_{tol}px_pct"] = round(100.0 * within / matched, 2)

    return {"summary": summary, "per_image": per_image}


def print_summary(summary: dict[str, Any]) -> None:
    print("\n=== Fiducial Position Error Report ===")
    for k, v in summary.items():
        print(f"  {k:24s}: {v}")


def write_csv(per_image: list[dict[str, Any]], out_csv: Path) -> None:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fields = ["image", "gt", "det", "matched", "mean_px", "max_px"]
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in per_image:
            w.writerow(row)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate fiducial center position error")
    parser.add_argument("--model", required=True, help=".pt model path")
    parser.add_argument("--data-yaml", required=True, help="data.yaml with val path")
    parser.add_argument("--fiducial-class", type=int, default=2, help="Fiducial class index")
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument(
        "--tolerance",
        type=float,
        nargs="+",
        default=[0.1, 0.5, 1.0, 2.0, 5.0],
        help="Tolerance bucket(s) in px",
    )
    parser.add_argument("--out-csv", default="edge/tools/fiducial_position_per_image.csv")
    args = parser.parse_args()

    model_path = Path(args.model).resolve()
    data_yaml = Path(args.data_yaml).resolve()
    out_csv = Path(args.out_csv).resolve()

    if not model_path.exists():
        raise FileNotFoundError(f"model not found: {model_path}")
    if not data_yaml.exists():
        raise FileNotFoundError(f"data.yaml not found: {data_yaml}")

    val_dir = load_val_dir(data_yaml)
    report = evaluate(model_path, val_dir, args.fiducial_class, args.conf, args.tolerance)
    print_summary(report["summary"])
    write_csv(report["per_image"], out_csv)
    print(f"\nPer-image CSV: {out_csv}")


if __name__ == "__main__":
    main()
