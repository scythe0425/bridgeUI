"""
screen_context.py — 화면 맥락 신호

같은 그림이라도 화면 어디에, 어떤 배치 속에 있는지에 따라 뜻이 달라집니다.
/capture가 요소를 고를 때 이미 찾은 화면 전체의 YOLO 박스 배치로 다음을 판별합니다 (추가 연산 없음).

  - 시스템 영역: 키보드 자판 → 앱의 버튼이 아님
    (상태 표시줄은 앱의 선택 화면에서 고를 수 없어 다루지 않음. 평가셋에서도 스크롤 막대는 잡히지 않아 뺌)
  - 목록 반복: 같은 열에 비슷한 크기의 박스가 세로로 반복 → 목록의 줄 (예: 기록 삭제 X)

절대 좌표 규칙(예: "seed와 세로 위치가 15% 이상 다르면 보류")은 하단 시트 높이에 따라 버튼이
움직이는 실기기 화면에서 정답을 잃었으므로 쓰지 않습니다 (REPORT.md §3.11).
"""

CONTEXT_CONF = 0.3        # 맥락 계산에 쓰는 박스 신뢰도 하한 (/detect와 같은 기준)
LIST_CONF = 0.1           # 목록 반복 판별용 신뢰도 하한. 실기기에서 0.3은 줄의 머리 아이콘·다른 줄 X를 놓쳤고,
                          # 0.05는 진짜 닫기 버튼을 목록으로 오판함 (REPORT.md §3.11)
KEYBOARD_TOP = 0.55       # 키보드는 화면 아래쪽(이보다 아래)에서 시작
KEYBOARD_KEY_W = 0.14     # 자판 한 칸의 최대 너비 (화면 너비 대비)
KEYBOARD_KEY_H = 0.08     # 자판 한 칸의 최대 높이 (화면 높이 대비)
KEYBOARD_MIN_KEYS = 15    # 이만큼 작은 박스가 아래쪽에 모여 있어야 키보드 후보
KEYBOARD_ROW_TOL = 0.015  # 같은 줄로 보는 윗변 높이 차 (화면 높이 대비)
KEYBOARD_ROW_KEYS = 5     # 자판 한 줄의 최소 칸 수
KEYBOARD_MIN_ROWS = 2     # 이만큼 자판 줄이 있어야 키보드 (YOLO가 자판을 일부 놓치므로 2줄)
LIST_MIN_REPEATS = 2      # 같은 열에 비슷한 박스가 이만큼 더 있으면 목록의 줄
ROW_TEXT_MIN_W = 0.35     # 목록 항목 글자 박스의 최소 너비 (화면 너비 대비)

Box = tuple[float, float, float, float]


def keyboard_top(boxes: list[Box], screen: tuple[int, int]) -> float | None:
    """화면 아래쪽에 자판처럼 작은 박스가 모여 있으면 키보드 윗변의 y를 돌려줍니다.

    Args:
        boxes: 화면의 UI 박스 목록 (x1, y1, x2, y2).
        screen: (너비, 높이).

    Returns:
        키보드 윗변 y (물리 픽셀). 키보드가 없으면 None.
    """
    w, h = screen
    keys = [b for b in boxes
            if b[1] > KEYBOARD_TOP * h and (b[2] - b[0]) < KEYBOARD_KEY_W * w and (b[3] - b[1]) < KEYBOARD_KEY_H * h]
    if len(keys) < KEYBOARD_MIN_KEYS:
        return None
    # 자판은 같은 높이에 여러 칸이 나란한 줄이 여러 개입니다. 작은 박스가 많기만 한 화면
    # (예: 버스 노선 목록)을 키보드로 오인하지 않도록 줄 단위로 확인합니다.
    rows: list[list[Box]] = []
    for b in sorted(keys, key=lambda b: b[1]):
        if rows and abs(b[1] - rows[-1][0][1]) < KEYBOARD_ROW_TOL * h:
            rows[-1].append(b)
        else:
            rows.append([b])
    key_rows = [r for r in rows
                if len(r) >= KEYBOARD_ROW_KEYS and (max(b[2] for b in r) - min(b[0] for b in r)) > 0.6 * w]
    if len(key_rows) < KEYBOARD_MIN_ROWS:
        return None
    return min(r[0][1] for r in key_rows)


def system_area(box: Box, boxes: list[Box], screen: tuple[int, int]) -> str | None:
    """요소가 앱이 아닌 휴대폰 시스템 영역에 있으면 그 역할을 돌려줍니다.

    Args:
        box: 사용자가 고른 요소의 박스.
        boxes: 화면의 UI 박스 목록.
        screen: (너비, 높이).

    Returns:
        "keyboard_key" (pipeline/roles.py SYSTEM_ROLES), 아니면 None.
    """
    top = keyboard_top(boxes, screen)
    if top is not None and box[1] >= top - 10:
        return "keyboard_key"
    return None


def repeats(box: Box, boxes: list[Box]) -> tuple[int, int]:
    """같은 열에서 세로로, 같은 행에서 가로로 반복되는 비슷한 크기의 박스 수를 셉니다.

    Args:
        box: 기준 박스.
        boxes: 화면의 UI 박스 목록.

    Returns:
        (세로 반복 수, 가로 반복 수). 기준 박스 자신은 세지 않습니다.
    """
    w, h = box[2] - box[0], box[3] - box[1]
    vertical = horizontal = 0
    for o in boxes:
        if o == box:
            continue
        ow, oh = o[2] - o[0], o[3] - o[1]
        same_height = abs(oh - h) < 0.35 * h
        if same_height and abs(ow - w) < 0.35 * w and abs(o[0] - box[0]) < 25 and abs(o[1] - box[1]) > h * 0.8:
            vertical += 1
        if same_height and abs(o[1] - box[1]) < 25 and abs(o[0] - box[0]) > w * 0.8:
            horizontal += 1
    return vertical, horizontal


def has_row_content(box: Box, boxes: list[Box], screen_w: float) -> bool:
    """같은 줄에 목록 항목의 내용이 있는지.

    지도 위 오른쪽에 떠 있는 버튼 열(레이어·현위치·닫기)도 같은 크기로 세로 반복되지만
    왼쪽은 지도입니다. 목록의 줄에는 (a) 줄 전체를 덮는 넓은 박스나 (b) 왼쪽에 줄마다 반복되는
    머리 아이콘이 있습니다. YOLO는 글자를 박스로 잘 잡지 않아 두 경우를 모두 봅니다.
    """
    cy0, cy1 = box[1], box[3]
    for o in boxes:
        if o == box or min(cy1, o[3]) - max(cy0, o[1]) <= 0.5 * (cy1 - cy0):
            continue
        if (o[2] - o[0]) > ROW_TEXT_MIN_W * screen_w and o[0] < box[0]:
            return True   # (a) 줄 전체를 덮는 넓은 박스
        if o[2] < 0.5 * screen_w and repeats(o, boxes)[0] >= LIST_MIN_REPEATS:
            return True   # (b) 줄마다 반복되는 왼쪽 머리 아이콘
    return False


def in_list(box: Box, boxes: list[Box], screen_w: float) -> bool:
    """요소가 세로로 반복되는 목록의 한 줄에 속하는지 (세로 반복 + 같은 줄에 항목 내용)."""
    return repeats(box, boxes)[0] >= LIST_MIN_REPEATS and has_row_content(box, boxes, screen_w)
