import base64
import io
import json
import logging
import os
import time
from typing import Callable, NamedTuple

import anthropic
from google import genai
from google.genai import types
from PIL import Image

from pipeline.roles import ALL_ROLES, ROLE_OTHER, ROLES

logger = logging.getLogger(__name__)

# 모델 선택 근거 (2026-12-12, 평가셋 미스 박스 24개 비교 — REPORT.md §3.9):
#   Claude Sonnet 5.5 — 역할 일치 22/24, 실패 0, 중앙 2.0초. 화면 속 글자를 구체적으로 읽고
#     누를 수 없는 글자·광고·알림줄을 정확히 걸러 냄. Stage 3 결과는 캐시에 저장돼 계속 재사용되므로
#     속도보다 정확도를 우선해 기본 모델로 씀.
#   Gemini 2.5 Flash (추론 끔) — 역할 일치 20/24, 중앙 1.6초. 다른 회사 서버라 Claude 장애와
#     함께 멈추지 않으므로 대체 모델로 씀. 추론을 켜면(기존 설정) 2.3초로 느려지고 정확도는 같았음.
CLAUDE_MODEL = "claude-sonnet-5-5"
GEMINI_MODEL = "gemini-2.5-flash"

_client: genai.Client | None = None
_claude_client: anthropic.Anthropic | None = None

_SYSTEM_INSTRUCTION = (
    "당신은 70대 어르신의 스마트폰 사용을 돕는 친절한 안내원입니다. "
    "어려운 단어 없이, 짧고 명확하게 설명합니다. "
    "description은 항상 2문장 이내로만 쓰세요."
)

# 설명과 기능적 역할을 함께 받습니다. 역할은 저장 후 role track의 이웃 투표 근거가 됩니다.
_GENERATE_CONFIG = types.GenerateContentConfig(
    system_instruction=_SYSTEM_INSTRUCTION,
    temperature=0.2,
    max_output_tokens=1024,
    # 내부 추론을 끄면 응답이 2.3초 → 1.6초로 빨라지고 정확도는 같았음 (비교 실험 24박스)
    thinking_config=types.ThinkingConfig(thinking_budget=0),
    response_mime_type="application/json",
    response_schema={
        "type": "OBJECT",
        "properties": {
            "description": {"type": "STRING"},
            "role": {"type": "STRING", "enum": ALL_ROLES},
        },
        "required": ["description", "role"],
    },
)

_CLAUDE_SCHEMA = {
    "type": "object",
    "properties": {
        "description": {"type": "string"},
        "role": {"type": "string", "enum": ALL_ROLES},
    },
    "required": ["description", "role"],
    "additionalProperties": False,
}

# Claude는 목록 한 줄 안의 글자(주소·시간 등)를 "누를 수 없는 글자"로 답하는 경향이 있어 보강함.
# 같은 24박스에서 Sonnet 역할 일치 20 → 22, 다른 판정 변화 없음. Gemini에서는 2건이 나빠져 넣지 않음.
_LIST_ROW_HINT = "목록이나 카드 한 줄 안에 있는 글자·그림은, 그 줄 전체를 누르는 것과 같다고 보고 설명하세요.\n"

_ROLE_GUIDE = "\n".join(f"- {key}: {role.name}" for key, role in ROLES.items())


class DeepResult(NamedTuple):
    """Deep Track 분석 결과."""

    description: str   # 노년층 친화적 설명 (2문장 이내)
    role: str          # pipeline/roles.py의 역할 키. 목록에 없는 기능이면 "other"
    model: str = ""    # 설명을 만든 모델 (실측 로그·DB 메타데이터용)

# 주요 앱 패키지명 → 한국어 앱 이름 매핑
_APP_NAMES: dict[str, str] = {
    "com.nhn.android.nmap": "네이버 지도",
    "net.daum.android.map": "카카오맵",
    "com.kakao.talk": "카카오톡",
    "com.nhn.android.search": "네이버",
    "com.nhn.android.naver": "네이버",
    "com.kakao.story": "카카오스토리",
    "com.samsung.android.messaging": "문자 메시지",
    "com.android.settings": "설정",
    "com.google.android.gm": "Gmail",
    "com.google.android.youtube": "유튜브",
    "kr.co.yogiyo.rookieDeveloper": "요기요",
    "com.baemin.android": "배달의민족",
    "com.coupang.mobile": "쿠팡",
    "mobi.korail.Talk": "코레일",
    "com.lotte.lotteon": "롯데온",
    "com.nhn.android.band": "네이버 밴드",
    "com.google.android.apps.maps": "구글 지도",
    "com.kakao.maps.open": "카카오맵",
    "com.tmap.app": "티맵",
}


FALLBACK_MESSAGE = "정보를 찾는 중입니다"


def is_valid_description(text: str | None) -> bool:
    """캐시에 저장해도 되는 완결된 설명인지 판정합니다.

    중계 메시지("정보를 찾는 중입니다")나 잘린 응답이 캐시에 들어가면
    이후 같은 UI를 탭할 때마다 그 문장이 정상 결과처럼 반환되므로 저장 전에 거릅니다.

    Args:
        text: 검사할 설명 문장.

    Returns:
        20자 이상이고 '.', '요', '다' 중 하나로 끝나며 중계 메시지가 아니면 True.
    """
    if not text:
        return False
    text = text.strip()
    return (
        text != FALLBACK_MESSAGE
        and len(text) >= 20
        and text[-1] in ".요다"
    )


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    return _client


def _get_claude_client() -> anthropic.Anthropic:
    """Claude 클라이언트 싱글턴. 재시도는 analyze()가 모델을 바꿔 가며 하므로 SDK 재시도는 끕니다."""
    global _claude_client
    if _claude_client is None:
        _claude_client = anthropic.Anthropic(max_retries=0, timeout=20.0)
    return _claude_client


def _resolve_app_name(app_package: str, app_name: str) -> str:
    """패키지명 또는 앱 이름으로 사용자 친화적 앱 이름을 반환합니다."""
    if app_name:
        return app_name
    return _APP_NAMES.get(app_package, "모바일 앱")


def _role_request() -> str:
    """프롬프트 끝에 붙일 역할 선택 안내문을 만듭니다."""
    return (
        "\n\n설명은 description에 쓰고, 이 요소의 기능을 아래 목록에서 하나 골라 role에 쓰세요.\n"
        "목록에 맞는 기능이 없거나 누를 수 없는 글자·그림이면 other를 쓰세요.\n"
        f"{_ROLE_GUIDE}"
    )


def _parse(text: str) -> DeepResult:
    """Gemini JSON 응답을 검증해 DeepResult로 바꿉니다.

    Args:
        text: 응답 원문 (JSON).

    Returns:
        DeepResult. 역할이 목록에 없으면 "other"로 바꿉니다.

    Raises:
        ValueError: JSON이 깨졌거나 설명이 불완전한 경우 (호출부에서 재시도).
    """
    data = json.loads(text)
    description = str(data.get("description", "")).strip()
    if not is_valid_description(description):
        raise ValueError(f"응답이 불완전함: '{description}'")
    role = data.get("role")
    return DeepResult(description, role if role in ALL_ROLES else ROLE_OTHER)


def _call_gemini(images: list[bytes], prompt: str) -> str:
    """Gemini에 이미지와 프롬프트를 보내 JSON 응답 원문을 받습니다."""
    contents = [Image.open(io.BytesIO(b)).convert("RGB") for b in images] + [prompt]
    response = _get_client().models.generate_content(
        model=GEMINI_MODEL, contents=contents, config=_GENERATE_CONFIG,
    )
    return response.text


def _call_claude(images: list[bytes], prompt: str) -> str:
    """Claude에 이미지와 프롬프트를 보내 JSON 응답 원문을 받습니다.

    Raises:
        RuntimeError: 안전 정책으로 답을 거절한 경우 (호출부에서 Gemini로 넘어감).
    """
    def image_block(b: bytes) -> dict:
        # 실제 형식으로 지정해야 함 (확장자가 .png여도 JPEG인 스크린샷이 있음)
        fmt = (Image.open(io.BytesIO(b)).format or "PNG").lower()
        return {"type": "image", "source": {"type": "base64", "media_type": f"image/{fmt}",
                                            "data": base64.standard_b64encode(b).decode()}}

    response = _get_claude_client().beta.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=_SYSTEM_INSTRUCTION,
        output_config={"effort": "low",
                       "format": {"type": "json_schema", "schema": _CLAUDE_SCHEMA}},
        # 거절 시 서버가 다른 Claude 모델로 다시 시도 (SDK 0.100에 인자가 없어 본문으로 전달)
        betas=["server-side-fallback-2026-07-01"],
        extra_body={"fallbacks": "default"},
        messages=[{"role": "user",
                   "content": [image_block(b) for b in images] + [{"type": "text", "text": prompt}]}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude가 답을 거절함")
    return next(b.text for b in response.content if b.type == "text")


def _attempt_plan() -> list[tuple[str, Callable[[list[bytes], str], str]]]:
    """시도할 (모델 이름, 호출 함수) 순서. Claude 키가 없으면 Gemini만 3번 시도합니다."""
    claude = (CLAUDE_MODEL, _call_claude)
    gemini = (GEMINI_MODEL, _call_gemini)
    if os.environ.get("ANTHROPIC_API_KEY"):
        return [claude, gemini, claude]
    return [gemini, gemini, gemini]


def analyze(
    image_bytes: bytes,
    element_type: str = "unknown",
    app_package: str = "",
    app_name: str = "",
    full_image_bytes: bytes | None = None,
) -> DeepResult | None:
    """VLM으로 UI 요소의 노년층 친화적 설명과 기능적 역할을 생성합니다.

    전체 스크린샷(full_image_bytes)이 제공되면 화면 맥락을 함께 전달하여
    동일한 아이콘이라도 현재 화면에서의 정확한 역할을 파악합니다.
    Claude Sonnet 5.5 → (실패 시) Gemini 2.5 Flash → Claude 순으로 최대 3번 시도합니다.
    ANTHROPIC_API_KEY가 없으면 Gemini만 3번 시도합니다.

    Args:
        image_bytes: YOLO로 추출된 UI 요소 PNG 바이트.
        element_type: 탐지된 요소 유형 (프롬프트 컨텍스트로 활용).
        app_package: 캡처 앱의 패키지명.
        app_name: 캡처 앱의 사용자 표시 이름.
        full_image_bytes: 전체 스크린샷 PNG 바이트 (맥락 파악용, 선택).

    Returns:
        DeepResult(설명, 역할, 모델). 실패 시 None — 호출부에서 DB 저장을 건너뜁니다.
    """
    resolved_name = _resolve_app_name(app_package, app_name)
    if full_image_bytes:
        images = [full_image_bytes, image_bytes]
    else:
        images = [image_bytes]

    plan = _attempt_plan()
    for attempt, (model, call) in enumerate(plan):
        # 같은 모델을 연달아 다시 부를 때만 기다림 (다른 회사 모델로 넘어갈 때는 바로 시도)
        if attempt and plan[attempt - 1][0] == model:
            time.sleep(3 * attempt)
        prompt = _build_prompt(resolved_name, element_type, bool(full_image_bytes),
                               list_row_hint=(model == CLAUDE_MODEL))
        try:
            # 깨진 JSON이나 잘린 설명(마침표/요/다로 끝나지 않음)은 다음 시도로
            return _parse(call(images, prompt))._replace(model=model)
        except Exception as e:
            logger.error("[deep_track] %s 호출 실패 (시도 %d/%d): %s",
                         model, attempt + 1, len(plan), e)
    return None


def _build_prompt(app_name: str, element_type: str, has_full: bool, list_row_hint: bool) -> str:
    """VLM 프롬프트를 만듭니다.

    Args:
        app_name: 사용자에게 보이는 앱 이름.
        element_type: 요소 유형 (전체 스크린샷이 없을 때만 씀).
        has_full: 전체 스크린샷을 첫 번째 이미지로 함께 보내는지.
        list_row_hint: 목록 한 줄 안의 글자 처리 안내를 넣을지 (Claude만).
    """
    hint = _LIST_ROW_HINT if list_row_hint else ""
    examples = (
        "예시:\n"
        "- 홈 버튼: 처음 화면으로 돌아가는 버튼이에요. 길을 잃었을 때 여기를 누르면 됩니다.\n"
        "- 검색창: 가고 싶은 곳의 이름을 입력하는 곳이에요. 글자를 쓰면 장소를 찾아줍니다."
    )
    if has_full:
        return (
            f"이것은 {app_name} 앱 화면입니다.\n"
            "첫 번째 이미지는 전체 화면이고, 두 번째 이미지는 사용자가 선택한 UI 요소입니다.\n"
            "70대 사용자가 두 번째 이미지의 요소를 눌렀을 때 어떤 일이 일어나는지,\n"
            "전체 화면 맥락을 참고하여 쉬운 말로 2문장 이내로 설명하세요.\n"
            f"{hint}\n{examples}{_role_request()}"
        )
    return (
        f"이것은 {app_name} 앱의 {element_type}입니다.\n"
        "이것을 눌렀을 때 어떤 일이 일어나는지 설명하세요.\n"
        f"{hint}\n{examples}\n\n"
        "위 예시처럼 쉬운 말로 2문장 이내로 설명하세요."
        f"{_role_request()}"
    )
