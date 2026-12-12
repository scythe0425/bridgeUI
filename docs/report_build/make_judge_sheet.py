"""실기기 측정 로그로 판정 시트(HTML)를 만듭니다. logs/ 폴더에서 실행."""
import html
import json
from pathlib import Path

rows = [json.loads(l) for l in Path("requests.jsonl").read_text(encoding="utf-8").splitlines()
        if '"capture"' in l]
judg = json.loads(Path("judgments.json").read_text(encoding="utf-8"))
BADGE = {"hash": ("빠른 응답", "#34A853"), "fast": ("빠른 응답", "#34A853"),
         "role": ("기능 안내", "#8430CE"), "deep": ("AI 분석", "#1A73E8"), "error": ("오류", "#9AA0A6")}
APP = {"com.nhn.android.nmap": "네이버", "com.google.android.apps.maps": "구글", "net.daum.android.map": "카카오"}

cards = []
for i, r in enumerate(rows):
    label, color = BADGE[r["track"]]
    j = judg.get(r["id"], {})
    pre = {"correct": "o", "partial": "p", "wrong": "x"}.get(j.get("verdict"), "")
    sub = r["track"].upper() + (" · 다른 앱 정보" if r.get("cross_app") else "")
    radios = "".join(
        f'<label class="v v{c}"><input type="radio" name="v{i}" value="{c}"{" checked" if pre == c else ""}>{t}</label>'
        for c, t in (("o", "정답"), ("p", "부분"), ("x", "오답")))
    note = f'<div class="note">이미 판정: {html.escape(j["note"])}</div>' if j else ""
    cards.append(f"""
<div class="card" id="c{i}">
  <div class="imgs">
    <img class="crop" src="crops/{r['id']}.png" alt="탭한 요소">
    <a href="bubbles/{r['id']}_{r['track']}.png" target="_blank"><img class="shot" src="bubbles/{r['id']}_{r['track']}.png" alt="말풍선 화면"></a>
  </div>
  <div class="body">
    <div class="head"><b>#{i}</b> {APP.get(r['app_package'], r['app_package'])}
      <span class="badge" style="background:{color}">{label}</span><span class="sub">{sub}</span>
      <span class="ms">{r['timings']['total_ms']/1000:.1f}초</span></div>
    <p class="desc">{html.escape(r['description'])}</p>
    {note}
    <div class="radios">{radios}</div>
  </div>
</div>""")

page = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>실기기 응답 판정</title>
<style>
:root {{ --bg:#f6f7f9; --card:#fff; --fg:#202124; --muted:#5f6368; --line:#dadce0; }}
body {{ margin:0; background:var(--bg); color:var(--fg); font:15px/1.5 system-ui, "Malgun Gothic", sans-serif; }}
header {{ position:sticky; top:0; background:var(--card); border-bottom:1px solid var(--line); padding:12px 16px; z-index:1; }}
header h1 {{ font-size:18px; margin:0 0 4px; }}
header p {{ margin:0; color:var(--muted); font-size:13px; }}
main {{ max-width:900px; margin:0 auto; padding:16px; display:grid; gap:12px; }}
.card {{ background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px; display:flex; gap:14px; }}
.imgs {{ display:flex; gap:8px; align-items:flex-start; flex-shrink:0; }}
.crop {{ max-width:120px; max-height:120px; border:2px solid #ea4335; border-radius:4px; background:#fff; }}
.shot {{ width:150px; border-radius:8px; border:1px solid var(--line); }}
.body {{ min-width:0; flex:1; }}
.head {{ display:flex; flex-wrap:wrap; gap:6px; align-items:center; }}
.badge {{ color:#fff; border-radius:10px; padding:1px 8px; font-size:12px; }}
.sub, .ms {{ color:var(--muted); font-size:12px; }}
.desc {{ font-size:16px; margin:8px 0; }}
.note {{ font-size:12px; color:#b06000; margin-bottom:6px; }}
.radios {{ display:flex; gap:8px; }}
.v {{ border:1px solid var(--line); border-radius:8px; padding:6px 14px; cursor:pointer; user-select:none; }}
.v input {{ margin-right:4px; }}
.vo:has(input:checked) {{ background:#e6f4ea; border-color:#34a853; }}
.vp:has(input:checked) {{ background:#fef7e0; border-color:#f9ab00; }}
.vx:has(input:checked) {{ background:#fce8e6; border-color:#ea4335; }}
footer {{ max-width:900px; margin:0 auto 40px; padding:0 16px; }}
textarea {{ width:100%; height:70px; font:13px monospace; box-sizing:border-box; }}
button {{ font-size:15px; padding:8px 16px; border-radius:8px; border:1px solid #1a73e8; background:#1a73e8; color:#fff; cursor:pointer; }}
@media (max-width:600px) {{ .card {{ flex-direction:column; }} }}
</style></head><body>
<header><h1>실기기 응답 판정 ({len(rows)}건)</h1>
<p>빨간 테두리 = 탭한 요소, 오른쪽 = 그때 휴대폰 화면(클릭하면 크게). 설명이 그 요소의 기능을 맞게 말하면 정답, 기능은 맞지만 화면과 안 맞는 내용이 섞이면 부분, 기능이 틀리면 오답.
<span id="count"></span></p></header>
<main>{''.join(cards)}</main>
<footer>
<p><button onclick="gen()">판정 결과 만들기</button> 아래 글을 복사해 채팅에 붙여 주세요.</p>
<textarea id="out" readonly></textarea>
</footer>
<script>
const N = {len(rows)};
function gen() {{
  const parts = [];
  for (let i = 0; i < N; i++) {{
    const c = document.querySelector(`input[name=v${{i}}]:checked`);
    parts.push(c ? c.value : "-");
  }}
  document.getElementById("out").value = "판정:" + parts.join("");
  upd();
}}
function upd() {{
  const done = document.querySelectorAll("input[type=radio]:checked").length;
  document.getElementById("count").textContent = ` — 판정 ${{done}}/${{N}}`;
}}
document.addEventListener("change", upd); upd();
</script></body></html>"""
Path("judge.html").write_text(page, encoding="utf-8")
print("judge.html", len(rows), "건")
