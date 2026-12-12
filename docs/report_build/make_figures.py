"""결과보고서 그림 3장을 만듭니다: 말풍선 캡처를 나란히 붙이고, 탭한 요소에 빨간 테두리,
개인 위치가 드러나는 영역은 모자이크합니다. backend venv의 python으로 실행."""
import json
from pathlib import Path

from PIL import Image, ImageDraw

LOGS = Path("/home/scythe0425/projects/bridge-ui/backend/logs")
OUT = Path(__file__).parent / "figures"
OUT.mkdir(exist_ok=True)
rows = [json.loads(l) for l in (LOGS / "requests.jsonl").read_text(encoding="utf-8").splitlines()
        if '"capture"' in l]

# 모자이크 영역 (1080×2340 기준). 카카오 출발 주소, 구글 거리 사진 썸네일.
MOSAIC = {
    66: [(60, 280, 940, 385)],
    45: [(40, 985, 315, 1150)],
    40: [(40, 985, 315, 1150)],
}


def pixelate(img: Image.Image, box: tuple, block: int = 28) -> None:
    """box 영역을 큰 블록으로 뭉개 글자·사진을 알아볼 수 없게 합니다."""
    region = img.crop(box)
    w, h = region.size
    small = region.resize((max(1, w // block), max(1, h // block)), Image.BILINEAR)
    img.paste(small.resize((w, h), Image.NEAREST), box[:2])


def panel(i: int) -> Image.Image:
    """i번 응답의 말풍선 화면에 요소 테두리·모자이크를 적용해 돌려줍니다."""
    r = rows[i]
    img = Image.open(LOGS / "bubbles" / f"{r['id']}_{r['track']}.png").convert("RGB")
    for box in MOSAIC.get(i, []):
        pixelate(img, box)
    x1, y1, x2, y2 = r["box"]
    ImageDraw.Draw(img).rectangle((x1 - 4, y1 - 4, x2 + 4, y2 + 4), outline=(234, 67, 53), width=10)
    return img


# 말풍선 없는 원본 화면(서버로 보낸 화면)용: 화면 전체를 모자이크한 뒤 UI 영역만 되살립니다.
# (모자이크할 큰 영역들, 되살릴 UI 영역들, 되살린 뒤 다시 가릴 작은 영역들)
SCREEN_MASK = {
    25: ([(0, 0, 1080, 2340)],   # 구글 홈: 집 주변 지도, 프로필, 동네 이름, 사진
         [(0, 0, 1080, 115), (35, 120, 900, 265), (35, 300, 1080, 410), (918, 465, 1038, 585),
          (888, 1208, 1032, 1352), (888, 1400, 1032, 1545), (0, 2105, 1080, 2340)],
         []),
    0: ([], [], [(0, 1900, 1080, 2110)]),   # 네이버 홈: 현위치 기준 거리가 붙은 주변 장소 목록
    48: ([(0, 0, 1080, 1245), (150, 1320, 300, 1400)],   # 카카오 홈: 집 주변 지도, 이름
         [(50, 120, 870, 262), (893, 120, 1033, 262),
          (45, 285, 1080, 385), (912, 415, 1032, 535), (912, 560, 1032, 680), (912, 1075, 1032, 1195)],
         [(170, 150, 620, 235)]),   # 검색창의 동네 주소
}


def screen_panel(i: int) -> Image.Image:
    """i번 요청의 원본 화면(말풍선 없음)에 모자이크·요소 테두리를 적용합니다."""
    r = rows[i]
    orig = Image.open(LOGS / "screens" / r["screen_file"]).convert("RGB")
    img = orig.copy()
    big, keep, small = SCREEN_MASK.get(i, ([], [], []))
    for box in big:
        pixelate(img, box, block=36)
    for box in keep:
        img.paste(orig.crop(box), box[:2])
    for box in small:
        pixelate(img, box)
    x1, y1, x2, y2 = r["box"]
    ImageDraw.Draw(img).rectangle((x1 - 4, y1 - 4, x2 + 4, y2 + 4), outline=(234, 67, 53), width=10)
    return img


def compose(indices: list[int], name: str, width: int = 540, gap: int = 28, screens: bool = False) -> None:
    """여러 화면을 같은 크기로 줄여 가로로 붙입니다. screens=True면 말풍선 없는 원본 화면을 씁니다."""
    make = screen_panel if screens else panel
    panels = [make(i).resize((width, int(width * 2340 / 1080)), Image.LANCZOS) for i in indices]
    h = panels[0].height
    canvas = Image.new("RGB", (width * len(panels) + gap * (len(panels) - 1), h), "white")
    for k, p in enumerate(panels):
        canvas.paste(p, (k * (width + gap), 0))
    canvas.save(OUT / name, optimize=True)
    print(name, canvas.size)


compose([0, 1], "fig1_first_vs_repeat.png")
compose([7, 66, 45], "fig2_badges.png")   # 첫 칸: 네이버 현위치(빠른 응답). 구글 저장(#37)은 캡처가 흔들려 교체
compose([5, 40], "fig3_errors.png")
compose([0, 25, 48], "fig4_directions.png", screens=True)   # 세 앱의 길찾기 버튼 (네이버·구글·카카오)
