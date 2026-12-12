"""실측용 요청 로그 — /capture·/detect 요청마다 한 줄씩 JSON Lines로 남깁니다.

실기기 테스트에서 Stage별 히트율·응답 시간·탐지 실패율·크로스앱 응답 수를 집계하는 데 씁니다
(`tools/summarize_log.py`). 정답 여부를 나중에 판정할 수 있도록 요소 크롭과 전체 스크린샷도
함께 저장합니다. 로그 폴더는 gitignore 처리되어 있습니다.
"""
import hashlib
import json
import logging
import threading
import uuid
from datetime import datetime
from pathlib import Path

LOG_DIR = Path(__file__).parent / "logs"
LOG_FILE = LOG_DIR / "requests.jsonl"

_lock = threading.Lock()
logger = logging.getLogger("bridgeui")


def write(event: str, record: dict, element_png: bytes | None = None,
          full_png: bytes | None = None) -> None:
    """요청 한 건을 로그 파일에 추가합니다. 실패해도 응답에 영향을 주지 않습니다.

    Args:
        event: "capture" 또는 "detect".
        record: 기록할 필드 (응답 값·단계별 소요 시간 등).
        element_png: 분석한 요소 이미지. 있으면 logs/crops/{id}.png로 저장합니다.
        full_png: 전체 스크린샷. 있으면 내용 해시 이름으로 logs/screens/에 한 번만 저장합니다.
    """
    try:
        req_id = uuid.uuid4().hex[:12]
        line = {"id": req_id, "event": event,
                "ts": datetime.now().isoformat(timespec="milliseconds"), **record}
        with _lock:
            LOG_DIR.mkdir(exist_ok=True)
            if element_png is not None:
                (LOG_DIR / "crops").mkdir(exist_ok=True)
                (LOG_DIR / "crops" / f"{req_id}.png").write_bytes(element_png)
            if full_png is not None:
                name = hashlib.sha1(full_png).hexdigest()[:12]
                (LOG_DIR / "screens").mkdir(exist_ok=True)
                path = LOG_DIR / "screens" / f"{name}.png"
                if not path.exists():
                    path.write_bytes(full_png)
                line["screen_file"] = path.name
            with LOG_FILE.open("a", encoding="utf-8") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception:
        logger.exception("[capture_log] 로그 기록 실패")
