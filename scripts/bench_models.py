#!/usr/bin/env python3
"""Đo thời gian chạy các model AI trên NEO One — tất cả trong MỘT phiên.

Kết quả và cách đọc: `docs/BENCHMARK-NEO-ONE.md`.

Model KHÔNG nằm trong repo (~90 MB). Cách lấy:

  NanoDet (Apache-2.0) — tải bản ONNX chính thức:
      curl -LO https://github.com/RangiLyu/nanodet/releases/download/v1.0.0-alpha-1/nanodet-plus-m_320.onnx
      curl -LO https://github.com/RangiLyu/nanodet/releases/download/v1.0.0-alpha-1/nanodet-plus-m_416.onnx
      curl -LO https://github.com/RangiLyu/nanodet/releases/download/v1.0.0-alpha-1/nanodet-plus-m-1.5x_320.onnx

  YOLO26 (AGPL-3.0 — chỉ để ĐỐI CHIẾU, không dùng trong sản phẩm):
      from ultralytics import YOLO
      YOLO("yolo26n-pose.pt").export(format="onnx", imgsz=320, simplify=True, opset=13)

  Bản int8: lượng tử hoá TĨNH (QDQ, per-channel), activation QUInt8 / weight QInt8.
  ⚠️ Với YOLO26 phải `nodes_to_exclude` ~10% node cuối, nếu không model CHẾT IM LẶNG
     (conf 0.000) mà vẫn chạy đủ tốc độ — xem §5 của tài liệu.

  TinyGlyphNet: bộ phân loại thẻ của NeoPaperPlay, đưa vào đây để đối chiếu tầm chi phí.

Chạy:  python3 scripts/bench_models.py [--dir /tmp] [--threads 4]
"""
from __future__ import annotations

import argparse
import os
import resource
import statistics as st
import time

import numpy as np
import onnxruntime as ort

MODELS = [
    ("YOLO26", "pose 640  fp32", "yolo26n-pose-640.onnx", 3),
    ("YOLO26", "pose 320  fp32", "yolo26n-pose-320.onnx", 6),
    ("YOLO26", "pose 320  int8", "pose320-int8ok.onnx", 10),
    ("YOLO26", "pose 192  int8", "pose192-int8ok.onnx", 14),
    ("YOLO26", "detect 320 fp32", "yolo26n-det-320.onnx", 6),
    ("YOLO26", "detect 320 int8", "det320-int8ok.onnx", 12),
    ("NanoDet", "Plus-m 320  fp32", "nanodet-plus-m_320.onnx", 8),
    ("NanoDet", "Plus-m 320  int8", "nanodet-m320-int8.onnx", 14),
    ("NanoDet", "Plus-m 416  fp32", "nanodet-plus-m_416.onnx", 6),
    ("NanoDet", "Plus-m 416  int8", "nanodet-m416-int8.onnx", 10),
    ("NanoDet", "Plus-m-1.5x 320 fp32", "nanodet-plus-m-1.5x_320.onnx", 5),
    ("NanoDet", "Plus-m-1.5x 320 int8", "nanodet-m15x320-int8.onnx", 10),
    ("TinyGlyphNet", "1 thẻ  fp32", "tg-b1.onnx", 40),
    ("TinyGlyphNet", "1 thẻ  int8", "tg-b1-int8.onnx", 40),
    ("TinyGlyphNet", "8 thẻ 1 lô  fp32", "tg-b8.onnx", 25),
    ("TinyGlyphNet", "8 thẻ 1 lô  int8", "tg-b8-int8.onnx", 25),
]


def measure(path: str, n: int, threads: int) -> tuple[float, float, list[int]]:
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.log_severity_level = 4
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    t0 = time.perf_counter()
    sess = ort.InferenceSession(path, opts, providers=["CPUExecutionProvider"])
    load = time.perf_counter() - t0
    inp = sess.get_inputs()[0]
    shape = [d if isinstance(d, int) else 1 for d in inp.shape]
    x = np.random.rand(*shape).astype(np.float32)
    sess.run(None, {inp.name: x})                    # chạy ấm
    times = []
    for _ in range(n):
        a = time.perf_counter()
        sess.run(None, {inp.name: x})
        times.append(time.perf_counter() - a)
    return st.median(times), load, shape


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", default="/tmp", help="thư mục chứa các file .onnx")
    ap.add_argument("--threads", type=int, nargs="+", default=[4, 2],
                    help="các mức số luồng cần đo (2 = đúng cấu hình ghim core khi chạy game)")
    args = ap.parse_args()
    ort.set_default_logger_severity(4)

    print("NEO One — Cortex-A53 ×4 @1,512 GHz | ONNX Runtime", ort.__version__)
    for threads in args.threads:
        if threads == 2:
            try:
                os.sched_setaffinity(0, {2, 3})
            except (AttributeError, OSError):
                pass
        print("\n" + "=" * 78)
        print(f"  {threads} LUỒNG" + ("  (ghim core 2-3 — đúng cấu hình chạy game)" if threads == 2 else ""))
        print("=" * 78)
        print(f"  {'họ':<13} {'cấu hình':<22} {'MB':>5} {'nạp':>7} {'ms':>8} {'fps':>7}")
        for family, label, name, n in MODELS:
            path = os.path.join(args.dir, name)
            if not os.path.exists(path):
                print(f"  {family:<13} {label:<22}  (thiếu {name})")
                continue
            ms, load, shape = measure(path, n, threads)
            mb = os.path.getsize(path) / 1048576
            extra = f"  ({ms / shape[0] * 1000:.2f} ms/thẻ)" if shape[0] > 1 else ""
            print(f"  {family:<13} {label:<22} {mb:5.1f} {load:6.2f}s {ms * 1000:7.1f} {1 / ms:7.2f}{extra}")
    print(f"\nRSS đỉnh: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
