"""실측 요청 로그(logs/requests.jsonl)를 앱·트랙별로 집계합니다.

사용법 (backend/ 에서):
    venv/bin/python3 tools/summarize_log.py                         # 전체 로그
    venv/bin/python3 tools/summarize_log.py --since 2026-12-13T10:00 # 이 시각 이후만
    venv/bin/python3 tools/summarize_log.py --logcat logcat.txt      # 기기 측 왕복 시간도 집계
    venv/bin/python3 tools/summarize_log.py --file other.jsonl       # 다른 로그 파일 집계

--logcat 파일은 `adb logcat -s flutter > logcat.txt`로 받은 것으로,
capture_sender.dart가 남기는 "[bridgeui-timing]" 줄을 읽습니다.
"""
import argparse
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

LOG_FILE = Path(__file__).resolve().parent.parent / "logs" / "requests.jsonl"
TRACKS = ["hash", "fast", "role", "deep", "error"]
STAGE_KEYS = ["detect_ms", "hash_ms", "embed_ms", "fast_ms", "role_ms", "deep_ms", "total_ms"]


def _stats(values: list[float]) -> str:
    """중앙값·90백분위·최대값을 한 줄로 만듭니다."""
    if not values:
        return "-"
    values = sorted(values)
    p90 = values[min(len(values) - 1, int(round(0.9 * (len(values) - 1))))]
    return (f"n={len(values):3d}  중앙 {statistics.median(values):7.1f}  "
            f"p90 {p90:7.1f}  최대 {values[-1]:7.1f}")


def load(path: Path, since: str | None) -> list[dict]:
    """로그를 읽어 since(ISO 시각 문자열) 이후 기록만 반환합니다."""
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [r for r in rows if not since or r["ts"] >= since]


def summarize_captures(rows: list[dict]) -> None:
    """앱별 트랙 분포·fallback·크로스앱, 트랙별 단계 소요 시간을 출력합니다."""
    caps = [r for r in rows if r["event"] == "capture"]
    print(f"=== /capture {len(caps)}건 ===")
    by_app: dict[str, list[dict]] = defaultdict(list)
    for r in caps:
        by_app[r.get("app_name") or r.get("app_package") or "(앱 정보 없음)"].append(r)
    for app, items in sorted(by_app.items()):
        tracks = Counter(r["track"] for r in items)
        n = len(items)
        dist = "  ".join(f"{t} {tracks[t]}({tracks[t] / n:.0%})" for t in TRACKS if tracks[t])
        print(f"[{app}] {n}건  {dist}")
        print(f"   YOLO 후보 없음(fallback) {sum(bool(r.get('fallback')) for r in items)}"
              f"  /  크로스앱 응답 {sum(bool(r.get('cross_app')) for r in items)}"
              f"  /  패키지 {dict(Counter(r.get('app_package', '') for r in items))}")

    print("\n=== 트랙별 소요 시간 (서버, ms) ===")
    for track in TRACKS:
        items = [r for r in caps if r["track"] == track]
        if not items:
            continue
        print(f"[{track}]")
        for key in STAGE_KEYS:
            vals = [r["timings"][key] for r in items if key in r.get("timings", {})]
            if vals:
                print(f"   {key:10s} {_stats(vals)}")

    sizes = Counter(tuple(r["screen"]) for r in caps if r.get("screen"))
    print(f"\n스크린샷 해상도: {dict(sizes)}")


def summarize_detects(rows: list[dict]) -> None:
    """/detect 소요 시간과 탐지 개수를 출력합니다."""
    dets = [r for r in rows if r["event"] == "detect"]
    if not dets:
        return
    print(f"\n=== /detect {len(dets)}건 ===")
    print(f"   total_ms   {_stats([r['timings']['total_ms'] for r in dets])}")
    print(f"   탐지 개수  {_stats([r['count'] for r in dets])}  (0개 {sum(r['count'] == 0 for r in dets)}건)")


_TIMING = re.compile(r"\[bridgeui-timing\] (capture|detect) (\d+)ms (\S+)")


def summarize_logcat(path: Path) -> None:
    """기기에서 잰 왕복 시간(업로드·서버 처리·응답 수신 포함)을 출력합니다."""
    capture: dict[str, list[float]] = defaultdict(list)
    detect: list[float] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = _TIMING.search(line)
        if not m:
            continue
        kind, ms, rest = m.group(1), float(m.group(2)), m.group(3)
        if kind == "detect":
            detect.append(ms)
        else:
            capture[rest.removeprefix("track=")].append(ms)
    print("\n=== 기기 측 왕복 시간 (ms) ===")
    for track, vals in capture.items():
        print(f"   capture {track:12s} {_stats(vals)}")
    if detect:
        print(f"   detect               {_stats(detect)}")


def main() -> None:
    """명령행 인자를 읽어 집계를 실행합니다."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", help="이 ISO 시각 이후 기록만 집계 (예: 2026-12-13T10:00)")
    parser.add_argument("--logcat", type=Path, help="adb logcat -s flutter 출력 파일")
    parser.add_argument("--file", type=Path, default=LOG_FILE, help="집계할 로그 파일")
    args = parser.parse_args()

    rows = load(args.file, args.since)
    if not rows:
        print(f"로그 없음: {args.file}")
    else:
        summarize_captures(rows)
        summarize_detects(rows)
    if args.logcat:
        summarize_logcat(args.logcat)


if __name__ == "__main__":
    main()
