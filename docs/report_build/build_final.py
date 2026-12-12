"""제출한 중간보고서 docx에 최종 결과를 덧붙여 결과보고서 docx를 만듭니다.

사용법: python3 build_final.py [라벨 검토 결과 문장]
중간보고서 문장은 그대로 두고(오타 1곳만 수정), 칸마다 끝에 최종 결과를 추가합니다.
확인이 필요한 문장은 노란 형광으로 표시합니다.
"""
import shutil
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

BASE = Path(__file__).parent
SRC = BASE / "src"
OUT_DIR = BASE / "out"
OUT = BASE / "졸업논문_결과보고서_허준혁.docx"
REVIEW = sys.argv[1] if len(sys.argv) > 1 else None

FONT = '<w:rFonts w:ascii="맑은 고딕" w:eastAsia="맑은 고딕" w:hAnsi="맑은 고딕"/>'
FIG_DIR = BASE / "figures"
EMU = 914400  # 1인치
MEDIA: list[tuple[str, str]] = []  # (rId, 파일명) — main()에서 rels·media에 추가


def figure(fname: str, width_in: float, caption: str) -> str:
    """그림 문단(가운데 정렬, 원본 비율 유지) + 아래 캡션 문단."""
    from PIL import Image
    w, h = Image.open(FIG_DIR / fname).size
    cx, cy = int(width_in * EMU), int(width_in * EMU * h / w)
    n = len(MEDIA) + 1
    rid = f"rIdFig{n}"
    MEDIA.append((rid, fname))
    drawing = (
        f'<w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{1000 + n}" name="그림 {n}"/>'
        '<wp:cNvGraphicFramePr><a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/></wp:cNvGraphicFramePr>'
        '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:nvPicPr><pic:cNvPr id="{1000 + n}" name="{fname}"/><pic:cNvPicPr/></pic:nvPicPr>'
        f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
        '</a:graphicData></a:graphic></wp:inline></w:drawing>'
    )
    pic = f'<w:p><w:pPr><w:spacing w:before="120" w:after="40"/><w:jc w:val="center"/></w:pPr><w:r>{drawing}</w:r></w:p>'
    return pic + para(caption, bold=True, size=18, after=160, center=True)


def run(text: str, bold=False, size=None, highlight=False) -> str:
    rpr = FONT + ("<w:b/>" if bold else "")
    if highlight:
        rpr += '<w:highlight w:val="yellow"/>'
    if size:
        rpr += f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    return f'<w:r><w:rPr>{rpr}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def para(text: str, level=0, bold=False, size=None, highlight=False, after=None, center=False) -> str:
    """level 0: 제목줄, 1: ○ 항목, 2: - 하위 항목 (중간보고서와 같은 들여쓰기)."""
    ppr = ""
    if level == 1:
        ppr += '<w:ind w:left="200" w:hanging="200"/>'
    elif level == 2:
        ppr += '<w:ind w:left="600" w:hanging="200"/>'
    if after is not None:
        ppr = f'<w:spacing w:after="{after}"/>' + ppr
    if center:
        ppr += '<w:jc w:val="center"/>'
    return f'<w:p><w:pPr>{ppr}</w:pPr>{run(text, bold, size, highlight)}</w:p>'


def table(caption: str, header: list[str], rows: list[list[str]], widths: list[int]) -> str:
    """중간보고서 표 1·2와 같은 서식의 표 (회색 머리행, 9pt)."""
    assert sum(widths) == 9500 and len(widths) == len(header)
    border = "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
                     for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    tblpr = (f'<w:tblPr><w:tblW w:w="9500" w:type="dxa"/><w:tblInd w:w="100" w:type="dxa"/>'
             f'<w:tblBorders>{border}</w:tblBorders><w:tblLayout w:type="fixed"/>'
             '<w:tblCellMar><w:left w:w="80" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar>'
             '<w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="1" w:lastColumn="0" w:noHBand="0" w:noVBand="1"/></w:tblPr>')
    grid = "<w:tblGrid>" + "".join(f'<w:gridCol w:w="{w}"/>' for w in widths) + "</w:tblGrid>"

    def cell(text, w, head, first):
        shd = '<w:shd w:val="clear" w:color="auto" w:fill="E7EBEF"/>' if head else ""
        jc = "" if ((first or len(text) > 25) and not head) else '<w:jc w:val="center"/>'
        return (f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{shd}<w:vAlign w:val="center"/></w:tcPr>'
                f'<w:p><w:pPr><w:spacing w:after="0"/>{jc}</w:pPr>{run(text, head, 18)}</w:p></w:tc>')

    trs = "<w:tr>" + "".join(cell(h, w, True, i == 0) for i, (h, w) in enumerate(zip(header, widths))) + "</w:tr>"
    for r in rows:
        trs += "<w:tr>" + "".join(cell(t, w, False, i == 0) for i, (t, w) in enumerate(zip(r, widths))) + "</w:tr>"
    return para(caption, bold=True, size=18, after=40) + f"<w:tbl>{tblpr}{grid}{trs}</w:tbl>" + para("", after=0)


# ── 1칸: 과제 주요 내용 ─────────────────────────────────────────
CELL1 = "".join([
    para(""),
    para("세부 내용별 최종 결과", bold=True),
    para("○ 오탐·누락 사례 수집·분석 — 완료", 1),
    para("- 오프라인 평가셋(스크린샷 12장, UI 박스 501개) 분석에 더해, 실기기(Galaxy S23)에서 지도 앱 3종을 72회 탭한 응답을 수집하고 72건 모두 연구자가 직접 정답 여부를 판정함.", 2),
    para("- 실기기 오답 7건의 원인은 CLIP 시각 유사도의 모양 착각(4건)과, 아이콘만으로 기능을 알기 어려운 UI(네이버 지도 로드뷰 버튼) 등으로 정리됨.", 2),
    para("○ 역할(role) 분류 체계 설계 — 완료 (중간보고서와 같음)", 1),
    para("○ 멀티모달 역할 매칭 스코어 및 임계값 재설계 — 완료", 1),
    para("- 실기기에서 처음 보는 UI 55회 중 8회를 역할 판정으로 응답함(정답 5, 부분 2, 오답 1). 역할 판정 결과는 저장하지 않으므로, 틀린 판정이 다음 응답으로 굳지 않음을 실측에서 확인함.", 2),
    para("○ 기존 방식과 역할 기반 매칭의 비교 실험 — 완료 (오프라인 구성 A/B/C, 실기기 역할 판정 유무 비교, 결과는 2항)", 1),
    para("○ 추가 수행: 설명 생성 모델(VLM) 비교·교체", 1),
    para("- 배경: VLM이 만든 설명과 역할은 캐시에 저장되어 같거나 비슷한 UI와 다른 앱 화면에 반복 제공되고 역할 판정의 근거가 되므로, 이 단계의 오답은 여러 번의 오답으로 이어짐. 따라서 VLM 단계는 응답 속도보다 정확도와 안정성을 우선해야 함.", 2),
    para("- 문제: 기존 Gemini 2.5 Flash 단일 구성에서 측정 중 서버 과부하(503)와 요청 한도 초과(429)가 반복되었고, 실패하면 재시도 끝에 약 14초 뒤 안내에 실패함. 같은 세대의 경량 모델은 이미 신규 제공이 중단되어 한 회사·한 모델 의존의 위험도 확인함.", 2),
    para("- 조치: 7개 구성을 같은 조건에서 비교해(2항) 역할 일치가 가장 높고 실패가 없던 Claude Sonnet 5.5를 기본으로, 다른 회사 모델인 Gemini 2.5 Flash(추론 끔)를 대체로 두는 이중 구조로 바꿈. 이 변경은 VLM 단계에만 해당하며 캐시·역할 판정 비교(구성 A/B/C) 결과에는 영향이 없음.", 2),
])

# ── 2칸: 과제 수행 결과 ─────────────────────────────────────────
review_line = REVIEW or "- 오프라인 평가셋 라벨 표본 50건 2차 검토 결과: (검토 후 기입)"
CELL2 = "".join([
    para(""),
    para("최종 결과", bold=True),
    para("○ 실기기 측정 — 완료", 1),
    para("- 환경: Galaxy S23(Android 16, 1080×2340)을 개발 PC 서버(CPU)에 USB로 연결함. 네이버 지도·구글 지도·카카오맵에서 홈·검색·길찾기·장소 상세 화면의 UI를 앱마다 15곳 내외 탭하고, 그중 일부를 다시 탭함(총 72회).", 2),
    para("- 계측: 서버는 요청마다 처리 단계, 단계별 소요 시간, 선택된 요소 이미지, 전체 화면을 기록하고, 앱은 휴대폰 기준 왕복 시간을 기록하도록 계측 코드를 추가함. 응답 72건은 연구자가 판정 시트에서 직접 판정함(정답 / 부분: 기능은 맞으나 화면과 맞지 않는 내용 포함 / 오답).", 2),
    para("- 측정 중 결함 발견·수정: 첫 측정 20건 중 10건에서 직전 앱이 지도 앱이 아닌 홈 화면(런처)으로 감지됨. 안드로이드 사용 통계의 '마지막 사용 시각'이 실행 중인 앱에서는 갱신되지 않기 때문이었으며, 사용 이벤트 기반으로 고친 뒤 데이터베이스를 측정 전 상태로 되돌려 다시 측정함(수정 후 72/72 정상).", 2),
    table("표 3. 실기기 응답 시간 (휴대폰 기준 왕복, 72회)",
          ["처리 단계", "건수", "중앙값", "상위 10%"],
          [["HASH (이미지 해시)", "24", "1.00초", "1.10초"],
           ["FAST (CLIP 유사도)", "20", "1.10초", "1.20초"],
           ["ROLE (역할 판정)", "8", "1.22초", "1.47초"],
           ["DEEP (VLM 분석)", "20", "3.78초", "5.54초"]],
          [3100, 2100, 2100, 2200]),
    figure("fig2_badges.png", 6.2,
           "그림 1. 처리 단계별 말풍선 (가) 빠른 응답: 네이버 지도 현위치 버튼, 사전 구축 데이터와 일치 "
           "(나) 기능 안내: 카카오맵 자동차 탭, 역할 판정 (다) AI 분석: 구글 지도 경로 조건 버튼, VLM 분석. "
           "빨간 테두리는 사용자가 탭한 요소이며, 개인 위치가 드러나는 영역은 모자이크 처리함."),
    para("- 처음 보는 UI 55회 중 35회(64%)를 VLM 호출 없이 응답했고, 한 번 분석한 UI를 다시 탭한 17회는 모두 약 1초에 응답함. 오류 응답, UI 탐지 실패, 해상도 불일치는 모두 0회였음.", 2),
    figure("fig1_first_vs_repeat.png", 4.0,
           "그림 2. 같은 버튼의 첫 탭과 다시 탭 (네이버 지도 길찾기 버튼) "
           "(가) 첫 탭: VLM 분석, 5.5초 (나) 다시 탭: 저장된 설명을 이미지 해시로 찾아 1.2초"),
    para("- 캐시 응답에도 약 1초가 걸리는 것은 매 요청 서버에서 YOLO로 화면을 다시 탐지하기 때문이며(약 0.94초), 캐시가 줄이는 시간은 VLM 호출(중앙값 약 2.3초)임.", 2),
    table("표 4. 실기기 응답 정확도 (연구자 판정, 72회)",
          ["구분", "건수", "정답", "부분", "오답"],
          [["전체", "72", "56 (78%)", "9 (13%)", "7 (10%)"],
           ["HASH", "24", "22", "1", "1"],
           ["DEEP (VLM)", "20", "16", "3", "1"],
           ["FAST", "20", "13", "3", "4"],
           ["ROLE", "8", "5", "2", "1"],
           ["다른 앱 캐시로 응답", "8", "4", "4", "0"]],
          [3100, 1400, 1700, 1600, 1700]),
    para("- 전체 정답률은 78%(95% 신뢰구간 67~86%), 부분 정답을 포함하면 90%임.", 2),
    table("표 5. 실기기 역할 판정 유무 비교 (처음 보는 UI 55회)",
          ["구성", "VLM 없이 응답", "VLM 호출", "캐시 응답 중 정답"],
          [["역할 판정 없음", "27회 (49%)", "28회", "21"],
           ["역할 판정 있음", "35회 (64%)", "20회", "26"]],
          [3100, 2100, 2100, 2200]),
    para("- 역할 판정이 VLM 호출을 28회에서 20회로 29% 줄임. 역할 판정은 캐시 다음 단계이므로, 끈 경우는 같은 측정에서 역할 판정 응답을 VLM 호출로 바꿔 계산함.", 2),
    para("○ 세 지도 앱의 길찾기 버튼 비교", 1),
    para("- 세 앱의 길찾기 버튼은 모두 화살표가 들어간 버튼이지만 모양(파란 원, 청록 마름모, 파란 사각형)과 위치(오른쪽 위, 오른쪽 아래)가 조금씩 다름. 처음 탭한 세 버튼 모두 캐시에 맞는 항목이 없어 VLM이 분석했고, 세 버튼을 모두 길찾기 역할(directions)로 판정하고 같은 뜻의 설명을 만들었음(그림 3, 표 6).", 2),
    figure("fig4_directions.png", 6.2,
           "그림 3. 세 지도 앱의 길찾기 버튼 (가) 네이버 지도: 오른쪽 위 파란 원 (나) 구글 지도: 오른쪽 아래 청록 마름모 "
           "(다) 카카오맵: 오른쪽 위 파란 사각형. 말풍선이 뜨기 전 서버로 보낸 화면이며, 개인 위치가 드러나는 영역은 모자이크 처리함."),
    table("표 6. 길찾기 버튼에 대한 VLM 설명",
          ["앱", "버튼", "VLM 설명 (역할: directions)", "서버 처리"],
          [["네이버 지도", "오른쪽 위 파란 원", "가고 싶은 곳까지 가는 길을 찾아주는 파란 버튼이에요. 누르면 출발지와 도착지를 정하는 화면으로 넘어갑니다.", "5.5초"],
           ["구글 지도", "오른쪽 아래 청록 마름모", "가고 싶은 곳까지 가는 길을 찾아주는 버튼이에요. 누르면 출발지와 도착지를 정하는 화면으로 넘어갑니다.", "4.0초"],
           ["카카오맵", "오른쪽 위 파란 사각형", "길찾기 버튼이에요. 누르면 출발하는 곳과 가는 곳을 정해서 가는 길을 알려줍니다.", "5.1초"]],
          [1300, 1900, 5100, 1200]),
    para("- 모양이 서로 다른 같은 기능의 버튼을 앱마다 같은 역할로 인식해 설명할 수 있음을 보여 줌. 판정된 역할은 설명과 함께 저장되어 이후 역할 판정(이웃 투표)의 근거가 됨. 반대로 시각 유사도(CLIP)는 네이버 경로 화면의 뒤로가기 버튼을 홈의 길찾기 버튼과 비슷하다고 보고 '길 안내'로 잘못 안내한 경우가 있어(오답 사례), 모양만으로 기능을 판단하는 방식의 한계도 함께 확인됨.", 2),
    para("○ 설명 생성 모델(VLM) 비교·교체 — 완료", 1),
    para("- 기존 Gemini 2.5 Flash는 과부하 오류(503)가 반복되어, 실패하면 재시도 3회에 약 14초가 걸린 뒤 안내 실패로 끝나는 경우가 있었음. 캐시가 놓친 평가 박스 24개로 7개 구성을 같은 프롬프트·이미지로 1회씩 비교함.", 2),
    table("표 7. VLM 구성 비교 (평가 박스 24개)",
          ["모델", "성공", "응답 중앙값", "역할 일치"],
          [["Gemini 2.5 Flash (기존)", "23/24", "2.26초", "19/23"],
           ["Gemini 2.5 Flash (추론 끔)", "24/24", "1.57초", "20/24"],
           ["Gemini 3.5 Flash-Lite", "24/24", "1.60초", "19/24"],
           ["Claude Haiku 5.5", "24/24", "1.85초", "19/24"],
           ["Claude Sonnet 5.5 (프롬프트 보강)", "24/24", "1.99초", "22/24"]],
          [3700, 1800, 2000, 2000]),
    para("- 그 밖의 2개 구성(Gemini 3.1 Flash-Lite, Gemini 3.8 Flash)은 응답이 느리거나(3.7초, 22초) 실패가 잦아 제외함.", 2),
    para("- VLM 결과는 캐시에 저장되어 이후 같거나 비슷한 UI에 계속 재사용되므로, 속도보다 정확도를 우선해 Claude Sonnet 5.5를 기본으로 두고, 다른 회사 모델인 Gemini 2.5 Flash(추론 끔)를 장애 대비 대체 모델로 둠. 실기기 측정에서 VLM 호출 20회는 모두 기본 모델이 응답함.", 2),
    para("- Claude는 목록 한 줄 안의 주소·시간 글자를 '누를 수 없는 글자'로 답하는 경향이 있어, 프롬프트에 '목록 한 줄 안의 글자는 그 줄 전체를 누르는 것과 같다고 보고 설명하라'는 문장을 넣었고 역할 일치가 20/24에서 22/24로 올라감.", 2),
    para("○ 화면 맥락 신호(같은 그림·다른 뜻) — 일부 수행", 1),
    para("- 오프라인 오답 27건을 화면 배치로 나눠 보니 키보드 영역 안 응답(4건, 정답 0)과 목록처럼 세로로 반복되는 요소(오답 13건)에 오답이 몰림. 서버는 요소를 고를 때 화면 전체 UI 박스를 이미 찾으므로, 이 배치를 추가 연산 없이 맥락 신호로 활용함.", 2),
    para("- 키보드 자판(아래쪽에 자판 줄이 2줄 이상)은 캐시·VLM 없이 '글자를 입력하는 자판'으로 바로 안내하고, 목록의 줄마다 반복되는 X는 '닫기'가 아니라 '목록 항목 지우기'로 판정하도록 함.", 2),
    table("표 8. 화면 맥락 신호 적용 전후 (오프라인 평가 501박스)",
          ["구분", "적용 전", "적용 후"],
          [["틀린 응답", "27", "18"],
           ["틀린 응답 비율 (키보드 제외)", "23.3%", "16.1%"],
           ["VLM 호출", "385", "271"]],
          [4300, 2600, 2600]),
    para("- 실기기에서 최근 검색 목록의 X 3회는 모두 '목록 항목 지우기'로, 같은 화면의 진짜 닫기 X는 닫기로 안내됨. 기존 실기기 측정 72건에 다시 적용해도 바뀌는 응답이 없어 기존 정답을 해치지 않음을 확인함.", 2),
    para("- '매칭된 항목과 화면 위치가 많이 다르면 보류' 같은 절대 좌표 규칙은 오프라인에서는 오답을 줄였으나, 실기기에서 하단 시트 높이에 따라 위치가 바뀌는 현위치 버튼 정답 3건을 잃어 적용하지 않음.", 2),
    para("○ 확인된 한계와 향후 과제", 1),
    para("- 아이콘만으로 기능을 알기 어려운 UI: 네이버 지도 로드뷰 버튼(핀에 빼기 표시)은 CLIP과 VLM이 모두 틀렸고, 틀린 설명이 캐시로 반복됨. 이런 UI는 정답을 사전 구축 데이터(seed)에 넣는 것이 가장 확실한 대응임.", 2),
    para("- 다른 앱과 캐시를 공유할 때 화면 의존 내용이 섞임: 다른 앱 캐시 응답 8회 중 오답은 없었으나 4회는 다른 화면의 장소 이름 등이 섞여 부분 정답이었음. 공유용으로 화면에 의존하지 않는 일반 설명을 따로 두는 구조가 필요함.", 2),
    figure("fig3_errors.png", 4.0,
           "그림 4. 오답·부분 정답 사례 (가) 오답: 네이버 지도 로드뷰 버튼을 '내 장소 저장'으로 안내(CLIP 모양 착각) "
           "(나) 부분 정답: 구글 지도 출발·도착 바꾸기 버튼에 네이버 화면에서 만든 설명이 다른 앱 캐시로 나와 장소 이름이 맞지 않음"),
    para("- 응답 시간: 캐시 응답의 대부분이 YOLO 재탐지이므로, 사용자가 UI를 고르는 단계에서 이미 탐지한 결과를 재사용하면 약 1초를 줄일 수 있음.", 2),
    para("- 표본: 연구자 1명이 기기 1대로 72회 측정·판정함. 지도 앱 외 카테고리(배달·교통) 평가와 노년층 사용성 테스트는 수행하지 못해 향후 과제로 남김.", 2),
    para(review_line, 2, highlight=REVIEW is None),
    para("- 화면 맥락: 위치는 절대 좌표가 아니라 상대적 레이아웃 영역(오른쪽 버튼 열, 상단 바 좌·우 등)으로 비교하는 방식이 필요하며, 키보드 외의 시스템 요소(스크롤 창 등) 처리도 남은 과제임. 키보드·목록 X 평가 라벨은 규칙을 만든 뒤 붙여 독립 검증이 아님.", 2),
    para("○ 결론", 1),
    para("- 역할 기반 매칭으로 모양이 다른 같은 기능의 UI를 다른 앱 화면에서도 찾아내기 시작했으며(오프라인 평가 맞는 응답 30 → 89), 실기기에서 처음 보는 UI의 64%를 VLM 호출 없이 약 1초에 안내하고 연구자 판정 정답률 78%(부분 정답 포함 90%)를 확인함.", 2),
    para("- 이는 노년층을 위한 UI 안내 도구에서 다단계 캐시와 역할 기반 매칭이 응답 시간과 분석 비용을 줄이면서도 실사용 가능한 정확도를 유지할 수 있다는 실증 근거임.", 2),
])

# ── 3칸: 논문 제출 계획 및 추진 일정 ─────────────────────────────
CELL3 = "".join([
    para(""),
    para("4) 최종 추진 결과", 1, bold=True),
    para("○ 12월 1~2주 수행", 1),
    para("- 측정 계측 코드 추가 및 서버 단계별 응답 시간 측정(평가셋 501박스)", 2),
    para("- 설명 생성 모델 7개 구성 비교 후 Claude Sonnet 5.5 기본 + Gemini 2.5 Flash 대체 구조로 교체", 2),
    para("- 실기기 72회 측정, 직전 앱 감지 결함 수정, 응답 72건 연구자 판정", 2),
    para("- 오프라인 평가 라벨 표본 50건 2차 검토, 결과 정리 및 결과보고서 작성", 2),
    para("- 화면 맥락 신호(키보드 자판 안내, 목록 항목 지우기) 구현 및 오프라인·실기기 검증", 2),
    para("○ 논문 제출: 별도 학술 논문은 제출하지 않았으며, 본 결과보고서를 최종 결과물로 제출함.", 1),
])


def insert_before_cell_end(xml: str, anchor: str, content: str) -> str:
    """anchor 문장이 들어 있는 표 칸의 끝(</w:tc>) 바로 앞에 content를 넣습니다."""
    i = xml.find(anchor)
    assert i >= 0, anchor
    j = xml.find("</w:tc>", i)
    return xml[:j] + content + xml[j:]


def main() -> None:
    shutil.rmtree(OUT_DIR, ignore_errors=True)
    shutil.copytree(SRC, OUT_DIR)
    doc = OUT_DIR / "word" / "document.xml"
    x = doc.read_text(encoding="utf-8")

    assert x.count("[졸업논문 중간보고서]") == 1
    x = x.replace("[졸업논문 중간보고서]", "[졸업논문 결과보고서]")
    # 제출본 오타 "5장씩" → "2장씩" (숫자만 별도 런으로 나뉘어 있음)
    typo = '<w:t>5</w:t></w:r><w:r><w:rPr><w:rFonts w:ascii="맑은 고딕" w:eastAsia="맑은 고딕" w:hAnsi="맑은 고딕"/></w:rPr><w:t>장씩이라'
    assert x.count(typo) == 1
    x = x.replace(typo, typo.replace("<w:t>5</w:t>", "<w:t>2</w:t>"))

    x = insert_before_cell_end(x, "○ 기존 방식과 역할 기반 매칭의 비교 실험 설계 — 완료", CELL1)
    x = insert_before_cell_end(x, "○ 실기기 실측 — 미착수", CELL2)
    x = insert_before_cell_end(x, "3) 추진 현황", CELL3)

    # 일정의 "논문 작성"을 "결과보고서 작성"으로 (별도 논문 없이 결과보고서를 최종 결과물로 제출)
    for old in ("결과 정리 및 논문 작성", "결과 분석 및 논문 작성"):
        assert x.count(old) == 1, old
        x = x.replace(old, old.replace("논문 작성", "결과보고서 작성"))

    # 중간보고서 제목줄의 기준 날짜 표기 제거 (사용자 요청)
    assert x.count("중간 결과 (2026. 11. 2. 기준)") == 1
    x = x.replace("중간 결과 (2026. 11. 2. 기준)", "중간 결과")
    i = x.find("3) 추진 현황 (2026. 11. ")
    j = x.find("</w:p>", i)
    para_xml = x[i:j]
    assert para_xml.count("<w:t>1</w:t>") == 1 and para_xml.count("<w:t>. 기준)</w:t>") == 1
    para_xml = (para_xml.replace("3) 추진 현황 (2026. 11. ", "3) 추진 현황")
                .replace("<w:t>1</w:t>", "<w:t></w:t>").replace("<w:t>. 기준)</w:t>", "<w:t></w:t>"))
    x = x[:i] + para_xml + x[j:]
    doc.write_text(x, encoding="utf-8")

    # 그림 파일·관계·형식 등록
    media = OUT_DIR / "word" / "media"
    media.mkdir(exist_ok=True)
    rels_path = OUT_DIR / "word" / "_rels" / "document.xml.rels"
    rels = rels_path.read_text(encoding="utf-8")
    for rid, fname in MEDIA:
        shutil.copy(FIG_DIR / fname, media / fname)
        rels = rels.replace("</Relationships>",
                            f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/{fname}"/></Relationships>')
    rels_path.write_text(rels, encoding="utf-8")
    ct_path = OUT_DIR / "[Content_Types].xml"
    ct = ct_path.read_text(encoding="utf-8")
    if 'Extension="png"' not in ct:
        ct = ct.replace('<Default Extension="xml"', '<Default Extension="png" ContentType="image/png"/><Default Extension="xml"')
    ct_path.write_text(ct, encoding="utf-8")

    OUT.unlink(missing_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(OUT_DIR.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(OUT_DIR).as_posix())
    print("완료:", OUT)


if __name__ == "__main__":
    main()
