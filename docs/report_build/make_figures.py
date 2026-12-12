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


def compose(indices: list[int], name: str, width: int = 540, gap: int = 28) -> None:
    """여러 화면을 같은 크기로 줄여 가로로 붙입니다."""
    panels = [panel(i).resize((width, int(width * 2340 / 1080)), Image.LANCZOS) for i in indices]
    h = panels[0].height
    canvas = Image.new("RGB", (width * len(panels) + gap * (len(panels) - 1), h), "white")
    for k, p in enumerate(panels):
        canvas.paste(p, (k * (width + gap), 0))
    canvas.save(OUT / name, optimize=True)
    print(name, canvas.size)


compose([0, 1], "fig1_first_vs_repeat.png")
compose([37, 66, 45], "fig2_badges.png")
compose([5, 40], "fig3_errors.png")
