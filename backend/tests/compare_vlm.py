"""Stage 3 후보 VLM 비교 — 같은 프롬프트·같은 이미지로 속도·실패·역할 일치·설명을 비교합니다.

tests/time_pipeline.py가 남긴 로그에서 캐시가 놓친(Stage 3까지 간) 박스를 골라
(역할 라벨 있는 것 절반, other 절반) 모델마다 1회씩 호출합니다. 재시도가 없으므로
원래 응답 시간과 실패(503·429 등)가 그대로 기록됩니다. DB에는 아무것도 쓰지 않습니다.

2026-12-12 결과는 tests/eval/vlm_compare/에 있고 REPORT.md §3.9에 정리했습니다.

사용법 (backend/ 에서):
    venv/bin/python3 tests/time_pipeline.py --out /tmp/t/timing.jsonl          # 먼저 1회
    venv/bin/python3 tests/compare_vlm.py run /tmp/t/timing.jsonl out.jsonl --boxes 24
    MODELS=claude venv/bin/python3 tests/compare_vlm.py run ... --list-hint   # 일부 모델·목록 안내 포함
    venv/bin/python3 tests/compare_vlm.py summary tests/eval/vlm_compare/*.jsonl
"""
import argparse
import base64
import io
import json
import os
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402
load_dotenv(BACKEND / ".env")

import anthropic  # noqa: E402
from google import genai  # noqa: E402
from google.genai import types  # noqa: E402
from PIL import Image  # noqa: E402

from eval_cache import EVAL_SCREENSHOTS  # noqa: E402
from pipeline.deep_track import _SYSTEM_INSTRUCTION, _build_prompt, _parse  # noqa: E402
from pipeline.roles import ALL_ROLES  # noqa: E402

GEMINI_SCHEMA = {
    "type": "OBJECT",
    "properties": {"description": {"type": "STRING"},
                   "role": {"type": "STRING", "enum": ALL_ROLES}},
    "required": ["description", "role"],
}
CLAUDE_SCHEMA = {
    "type": "object",
    "properties": {"description": {"type": "string"},
                   "role": {"type": "string", "enum": ALL_ROLES}},
    "required": ["description", "role"],
    "additionalProperties": False,
}


def gemini(model: str, thinking_budget: int | None = None, thinking_level: str | None = None):
    """Gemini 모델 호출 함수를 만듭니다.

    Args:
        model: Gemini 모델 이름.
        thinking_budget: 2.5 세대의 추론 토큰 한도 (0이면 추론 끔).
        thinking_level: 3.x 세대의 추론 단계 ("MINIMAL", "LOW" 등).

    Returns:
        (전체 화면, 요소 이미지, 프롬프트) → JSON 응답 원문을 돌려주는 함수.
    """
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    def call(full: bytes, elem: bytes, prompt: str) -> str:
        cfg = dict(system_instruction=_SYSTEM_INSTRUCTION, temperature=0.2, max_output_tokens=1024,
                   response_mime_type="application/json", response_schema=GEMINI_SCHEMA)
        if thinking_budget is not None:
            cfg["thinking_config"] = types.ThinkingConfig(thinking_budget=thinking_budget)
        if thinking_level is not None:
            cfg["thinking_config"] = types.ThinkingConfig(thinking_level=thinking_level)
        r = client.models.generate_content(
            model=model,
            contents=[Image.open(io.BytesIO(full)).convert("RGB"),
                      Image.open(io.BytesIO(elem)).convert("RGB"), prompt],
            config=types.GenerateContentConfig(**cfg))
        return r.text
    return call


def claude(model: str, effort: str):
    """Claude 모델 호출 함수를 만듭니다.

    Args:
        model: Claude 모델 ID.
        effort: 추론 강도 ("low" 등).

    Returns:
        (전체 화면, 요소 이미지, 프롬프트) → JSON 응답 원문을 돌려주는 함수.
    """
    client = anthropic.Anthropic(max_retries=0)

    def image_block(b: bytes) -> dict:
        # 평가 스크린샷은 확장자가 .png여도 실제로는 JPEG라 실제 형식으로 지정
        fmt = Image.open(io.BytesIO(b)).format.lower()
        return {"type": "image", "source": {"type": "base64", "media_type": f"image/{fmt}",
                                            "data": base64.standard_b64encode(b).decode()}}

    def call(full: bytes, elem: bytes, prompt: str) -> str:
        r = client.messages.create(
            model=model, max_tokens=1024, system=_SYSTEM_INSTRUCTION,
            output_config={"effort": effort,
                           "format": {"type": "json_schema", "schema": CLAUDE_SCHEMA}},
            messages=[{"role": "user", "content": [image_block(full), image_block(elem),
                                                   {"type": "text", "text": prompt}]}])
        if r.stop_reason == "refusal":
            raise RuntimeError("refusal")
        return next(b.text for b in r.content if b.type == "text")
    return call


CANDIDATES = {
    "gemini-2.5-flash (현행)": lambda: gemini("gemini-2.5-flash"),
    "gemini-2.5-flash 추론끔": lambda: gemini("gemini-2.5-flash", thinking_budget=0),
    "gemini-3.1-flash-lite": lambda: gemini("gemini-3.1-flash-lite", thinking_level="MINIMAL"),
    "gemini-3.5-flash-lite": lambda: gemini("gemini-3.5-flash-lite", thinking_level="MINIMAL"),
    "gemini-3.8-flash (low)": lambda: gemini("gemini-3.8-flash", thinking_level="LOW"),
    "claude-haiku-5-5 (low)": lambda: claude("claude-haiku-5-5", "low"),
    "claude-sonnet-5-5 (low)": lambda: claude("claude-sonnet-5-5", "low"),
}


def pick_boxes(log: Path, n: int, seed: int) -> list[dict]:
    """로그의 미스 박스 중 역할 라벨이 있는 것 n/2개, other n/2개를 고릅니다."""
    roles = json.loads((BACKEND / "tests" / "eval" / "roles.json").read_text(encoding="utf-8"))
    key_by_box = {}
    for key in roles:
        shot, coords = key.rsplit(":", 1)
        key_by_box[(EVAL_SCREENSHOTS[shot], tuple(int(v) for v in coords.split(",")))] = key
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    misses = [r for r in rows if r["event"] == "capture" and r["track"] == "error"]
    for r in misses:
        r["key"] = key_by_box[(r["app_package"], tuple(r["box"]))]
        r["label"] = roles[r["key"]]
    rng = random.Random(seed)
    func = [r for r in misses if r["label"] != "other"]
    other = [r for r in misses if r["label"] == "other"]
    return rng.sample(func, min(n // 2, len(func))) + rng.sample(other, min(n - n // 2, len(other)))


def run(log: Path, out: Path, n: int, seed: int, list_hint: bool) -> None:
    """고른 박스마다 모든 후보 모델을 1회씩 호출해 out에 JSON Lines로 남깁니다.

    환경변수 MODELS="gemini,claude-sonnet"처럼 후보 이름 앞부분으로 일부만 고를 수 있습니다.
    """
    sel = os.environ.get("MODELS", "")
    models = {k: make() for k, make in CANDIDATES.items()
              if not sel or any(k.startswith(p) for p in sel.split(","))}
    picked = pick_boxes(log, n, seed)
    with out.open("w", encoding="utf-8") as f:
        for i, r in enumerate(picked):
            full = (log.parent / "screens" / r["screen_file"]).read_bytes()
            elem = (log.parent / "crops" / f"{r['id']}.png").read_bytes()
            prompt = _build_prompt(r["app_name"], r["element_type"], True, list_row_hint=list_hint)
            for name, call in models.items():
                rec = {"box": r["key"], "label": r["label"], "model": name}
                t = time.perf_counter()
                try:
                    res = _parse(call(full, elem, prompt))
                    rec.update(ok=True, role=res.role, description=res.description)
                except Exception as e:
                    rec.update(ok=False, error=f"{type(e).__name__}: {str(e)[:150]}")
                rec["ms"] = round((time.perf_counter() - t) * 1000)
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
            print(f"{i + 1}/{len(picked)}", flush=True)
    print("완료", out)


def summary(paths: list[Path]) -> None:
    """결과 파일들을 모델별로 집계합니다 (성공·응답 시간·라벨과 역할 일치)."""
    by_model: dict[str, list[dict]] = defaultdict(list)
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            by_model[f"{r['model']} [{path.stem}]"].append(r)
    for name, rows in by_model.items():
        ok = [r for r in rows if r["ok"]]
        ms = sorted(r["ms"] for r in ok) or [0]
        p90 = ms[min(len(ms) - 1, int(round(0.9 * (len(ms) - 1))))]
        func = [r for r in ok if r["label"] != "other"]
        other = [r for r in ok if r["label"] == "other"]
        errors = Counter(r["error"].split(".")[0] for r in rows if not r["ok"])
        print(f"{name:45s} 성공 {len(ok):2d}/{len(rows)}  중앙 {statistics.median(ms):6.0f}ms  "
              f"p90 {p90:6.0f}ms  역할 일치 {sum(r['role'] == r['label'] for r in ok):2d}/{len(ok)}  "
              f"(기능 {sum(r['role'] == r['label'] for r in func)}/{len(func)}, "
              f"other {sum(r['role'] == r['label'] for r in other)}/{len(other)})  {dict(errors)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_run = sub.add_parser("run", help="후보 모델 호출")
    p_run.add_argument("log", type=Path, help="tests/time_pipeline.py --out 로그")
    p_run.add_argument("out", type=Path)
    p_run.add_argument("--boxes", type=int, default=24)
    p_run.add_argument("--seed", type=int, default=1)
    p_run.add_argument("--list-hint", action="store_true", help="목록 한 줄 안내 문장을 넣음")
    p_sum = sub.add_parser("summary", help="결과 집계")
    p_sum.add_argument("paths", type=Path, nargs="+")
    args = parser.parse_args()
    if args.cmd == "run":
        run(args.log.resolve(), args.out, args.boxes, args.seed, args.list_hint)
    else:
        summary(args.paths)
