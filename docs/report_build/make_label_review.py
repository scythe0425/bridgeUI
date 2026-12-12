"""오프라인 평가(구성 C) 응답 중 50건을 뽑아 라벨 2차 검토 시트를 만듭니다. backend/ 에서 실행.

1차 라벨(Claude 판정)은 시트에 보이지 않게 하고 answer_key.json에만 남깁니다.
"""
import html
import json
import random
import shutil
import sys
from pathlib import Path

sys.path.insert(0, "tests")
from eval_cache import EVAL_SCREENSHOTS  # noqa: E402

S = Path("/tmp/claude-1000/-home-scythe0425-projects-bridge-ui/2b7026e0-b6b5-4ca5-add2-2964b032f39e/scratchpad")
OUT = Path("logs/label_review")
OUT.mkdir(parents=True, exist_ok=True)

labels = json.loads(Path("tests/eval/labels.json").read_text(encoding="utf-8"))
roles = json.loads(Path("tests/eval/roles.json").read_text(encoding="utf-8"))
key_by_box = {}
for key in roles:
    shot, coords = key.rsplit(":", 1)
    key_by_box[(EVAL_SCREENSHOTS[shot], tuple(int(v) for v in coords.split(",")))] = key

rows = [json.loads(l) for l in (S / "timing_nogemini.jsonl").read_text(encoding="utf-8").splitlines()]
answered = [r for r in rows if r["event"] == "capture" and r["track"] in ("hash", "fast", "role")]
items = []
for r in answered:
    key = key_by_box[(r["app_package"], tuple(r["box"]))]
    if r["track"] == "role":
        first = roles[key] == r["role"]
    else:
        first = labels.get(key, {}).get(r["description"])
    items.append({"key": key, "id": r["id"], "track": r["track"], "app": r["app_name"],
                  "box": r["box"], "screen_file": r["screen_file"],
                  "description": r["description"], "first_label": first})
print("구성 C 응답", len(items), "| 1차 라벨 없음", sum(i["first_label"] is None for i in items))

random.seed(7)
sample = random.sample(items, 50)
(OUT / "answer_key.json").write_text(json.dumps(sample, ensure_ascii=False, indent=1), encoding="utf-8")

cards = []
for n, it in enumerate(sample):
    shutil.copy(S / "crops" / f"{it['id']}.png", OUT / f"{it['id']}.png")
    if not (OUT / it["screen_file"]).exists():
        shutil.copy(S / "screens" / it["screen_file"], OUT / it["screen_file"])
    x1, y1, x2, y2 = it["box"]
    W, H = 1080, 2340
    box_css = (f"left:{x1 / W * 100:.2f}%;top:{y1 / H * 100:.2f}%;"
               f"width:{(x2 - x1) / W * 100:.2f}%;height:{(y2 - y1) / H * 100:.2f}%")
    radios = "".join(
        f'<label class="v v{c}"><input type="radio" name="v{n}" value="{c}">{t}</label>'
        for c, t in (("o", "맞음"), ("x", "틀림"), ("q", "애매")))
    cards.append(f"""
<div class="card">
  <div class="imgs">
    <img class="crop" src="{it['id']}.png" alt="요소">
    <div class="shotwrap"><img class="shot" src="{it['screen_file']}" alt="화면"><div class="mark" style="{box_css}"></div></div>
  </div>
  <div class="body">
    <div class="head"><b>#{n}</b> {html.escape(it['app'])}</div>
    <p class="desc">{html.escape(it['description'])}</p>
    <div class="radios">{radios}</div>
  </div>
</div>""")

page = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>라벨 2차 검토</title>
<style>
body {{ margin:0; background:#f6f7f9; color:#202124; font:15px/1.5 system-ui,"Malgun Gothic",sans-serif; }}
header {{ position:sticky; top:0; background:#fff; border-bottom:1px solid #dadce0; padding:12px 16px; z-index:2; }}
header h1 {{ font-size:18px; margin:0 0 4px; }} header p {{ margin:0; color:#5f6368; font-size:13px; }}
main {{ max-width:900px; margin:0 auto; padding:16px; display:grid; gap:12px; }}
.card {{ background:#fff; border:1px solid #dadce0; border-radius:10px; padding:12px; display:flex; gap:14px; }}
.imgs {{ display:flex; gap:8px; align-items:flex-start; flex-shrink:0; }}
.crop {{ max-width:120px; max-height:120px; border:2px solid #ea4335; border-radius:4px; }}
.shotwrap {{ position:relative; width:170px; }} .shot {{ width:100%; display:block; border-radius:6px; }}
.mark {{ position:absolute; border:2px solid #ea4335; box-sizing:border-box; }}
.body {{ flex:1; min-width:0; }} .desc {{ font-size:16px; margin:8px 0; }}
.radios {{ display:flex; gap:8px; }}
.v {{ border:1px solid #dadce0; border-radius:8px; padding:6px 14px; cursor:pointer; }}
.vo:has(input:checked) {{ background:#e6f4ea; border-color:#34a853; }}
.vx:has(input:checked) {{ background:#fce8e6; border-color:#ea4335; }}
.vq:has(input:checked) {{ background:#fef7e0; border-color:#f9ab00; }}
footer {{ max-width:900px; margin:0 auto 40px; padding:0 16px; }}
textarea {{ width:100%; height:60px; font:13px monospace; box-sizing:border-box; }}
button {{ font-size:15px; padding:8px 16px; border-radius:8px; border:0; background:#1a73e8; color:#fff; cursor:pointer; }}
</style></head><body>
<header><h1>오프라인 평가 라벨 2차 검토 (50건)</h1>
<p>빨간 테두리 = 사용자가 탭한 요소. 설명이 그 요소를 눌렀을 때 일어나는 일을 맞게 말하면 "맞음", 기능이 틀리면 "틀림", 판단이 어려우면 "애매". <span id="cnt"></span></p></header>
<main>{''.join(cards)}</main>
<footer><p><button onclick="gen()">검토 결과 만들기</button> 아래 글을 채팅에 붙여 주세요.</p><textarea id="out" readonly></textarea></footer>
<script>
const N=50;
function gen(){{let s="";for(let i=0;i<N;i++){{const c=document.querySelector(`input[name=v${{i}}]:checked`);s+=c?c.value:"-";}}
document.getElementById("out").value="검토:"+s;}}
function upd(){{document.getElementById("cnt").textContent=` — ${{document.querySelectorAll("input:checked").length}}/${{N}}`;}}
document.addEventListener("change",upd);upd();
</script></body></html>"""
(OUT / "review.html").write_text(page, encoding="utf-8")
print("시트 완료", OUT / "review.html")
