"""평가셋 박스로 /capture를 재현해 단계별 서버 소요 시간을 측정합니다.

tests/eval/boxes.json의 박스마다 실제 /capture 엔드포인트를 호출하고, 응답과 단계별 시간을
logs/requests.jsonl 대신 지정한 로그 파일에 남깁니다. Gemini(Stage 3)는 호출하지 않고 미스로
집계하므로 ChromaDB는 바뀌지 않습니다. Gemini 응답 시간은 --gemini N으로 미스 박스 N개만
analyze()를 직접 호출해 따로 잽니다 (저장 없음).

사용법 (backend/ 에서):
    venv/bin/python3 tests/time_pipeline.py --out /tmp/timing.jsonl
    venv/bin/python3 tests/time_pipeline.py --out /tmp/timing.jsonl --gemini-only 10
    venv/bin/python3 tools/summarize_log.py --file /tmp/timing.jsonl
"""
import argparse
import io
import json
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import capture_log  # noqa: E402
import main  # noqa: E402
from eval_cache import EVAL_SCREENSHOTS, APP_LABELS  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent
SCREENSHOTS = BACKEND / "db" / "screenshots"
BOXES = BACKEND / "tests" / "eval" / "boxes.json"


def run(out: Path, gemini: int, seed: int) -> None:
    """모든 평가 박스로 /capture를 호출하고, 그중 gemini개는 Stage 3까지 실제로 실행합니다.

    Args:
        out: 요청 로그를 쓸 JSON Lines 파일.
        gemini: Gemini를 실제로 호출할 미스 박스 수 (0이면 호출하지 않음).
        seed: Gemini 호출 박스를 고를 난수 시드.
    """
    capture_log.LOG_DIR = out.parent
    capture_log.LOG_FILE = out
    out.unlink(missing_ok=True)

    real_deep = main.deep_analyze
    main.deep_analyze = lambda *a, **k: None  # Stage 3는 미스로 집계 (Gemini 호출·DB 저장 없음)

    boxes = json.loads(BOXES.read_text(encoding="utf-8"))
    screens: dict[str, bytes] = {}
    with TestClient(main.app) as client:
        for i, b in enumerate(boxes):
            shot = b["screenshot"]
            if shot not in screens:
                screens[shot] = (SCREENSHOTS / shot).read_bytes()
            package = EVAL_SCREENSHOTS[shot]
            x1, y1, x2, y2 = b["box"]
            client.post("/capture", files={"full_image": ("s.png", io.BytesIO(screens[shot]), "image/png")},
                        data={"crop_x1": x1, "crop_y1": y1, "crop_x2": x2, "crop_y2": y2,
                              "app_package": package, "app_name": APP_LABELS[package]})
            if (i + 1) % 50 == 0:
                print(f"{i + 1}/{len(boxes)}", flush=True)
        for shot, data in screens.items():
            client.post("/detect", files={"full_image": ("s.png", io.BytesIO(data), "image/png")})
    print(f"완료: {out}")
    if gemini:
        time_gemini(out, gemini, seed, real_deep)


def time_gemini(log: Path, n: int, seed: int, analyze) -> None:
    """로그에서 미스 박스 n개를 골라 Gemini(Stage 3)를 직접 호출해 소요 시간을 잽니다.

    analyze()만 부르므로 DB에는 저장하지 않습니다. 결과는 log 옆 gemini_timing.jsonl에 남깁니다.

    Args:
        log: run()이 쓴 요청 로그.
        n: 호출할 박스 수.
        seed: 박스를 고를 난수 시드.
        analyze: 실제 deep_track.analyze 함수.
    """
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    misses = [r for r in rows if r["event"] == "capture" and r["track"] == "error"]
    picked = random.Random(seed).sample(misses, min(n, len(misses)))
    result_file = log.parent / "gemini_timing.jsonl"
    times = []
    with result_file.open("w", encoding="utf-8") as f:
        for r in picked:
            element = (log.parent / "crops" / f"{r['id']}.png").read_bytes()
            full = (log.parent / "screens" / r["screen_file"]).read_bytes()
            t = time.perf_counter()
            deep = analyze(element, element_type=r["element_type"], app_package=r["app_package"],
                           app_name=r["app_name"], full_image_bytes=full)
            ms = round((time.perf_counter() - t) * 1000, 1)
            times.append(ms)
            f.write(json.dumps({"id": r["id"], "ms": ms, "ok": deep is not None,
                                "description": deep.description if deep else None,
                                "role": deep.role if deep else None}, ensure_ascii=False) + "\n")
            print(f"  {ms:8.1f}ms  {deep.role if deep else '실패'}", flush=True)
    times.sort()
    print(f"Gemini {len(times)}회: 중앙 {statistics.median(times):.0f}ms  "
          f"최소 {times[0]:.0f}  최대 {times[-1]:.0f}  → {result_file}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--gemini", type=int, default=0, help="재현 후 Gemini를 직접 호출할 미스 박스 수")
    parser.add_argument("--gemini-only", type=int, default=0,
                        help="재현 없이 기존 --out 로그의 미스 박스로 Gemini만 측정")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    if args.gemini_only:
        time_gemini(args.out.resolve(), args.gemini_only, args.seed, main.deep_analyze)
    else:
        run(args.out.resolve(), args.gemini, args.seed)
