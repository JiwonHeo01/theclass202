"""template.html → web/index.html (배포용)

시안은 data.js를 통째로 넣지만, 배포판은 데이터를 넣지 않는다.
로그인 화면을 먼저 띄우고, 로그인하면 /api/data 에서 데이터 조각 4개를 받아 대시보드를 시작한다.
"""
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE.parent / "web" / "index.html"
t = (HERE / "template.html").read_text(encoding="utf-8")


def rep(a, b):
    global t
    assert t.count(a) == 1, a[:60]
    t = t.replace(a, b)


rep("<title>더클래스202 운영 대시보드 · 디자인 시안</title>", "<title>더클래스202 운영 대시보드</title>")
rep('<span>디자인 시안</span></div>',
    '<span id="loaded-at"></span><button class="lnk" id="logout" type="button">로그아웃</button></div>')

GATE_CSS = """
/* ---- 로그인·불러오기 ---- */
.gate{position:fixed;inset:0;z-index:100;display:grid;place-items:center;background:var(--bg);
  background-image:radial-gradient(60% 50% at 50% 0%,rgba(26,155,255,.16),transparent 70%)}
.gate[hidden]{display:none}
.gbox{width:min(380px,90vw);padding:36px 32px;border-radius:16px;background:var(--card);border:1px solid var(--line);box-shadow:var(--glow);text-align:center}
.gbox .logo{justify-content:center;margin-bottom:6px}
.gbox p{color:var(--ink2);font-size:13px;margin:4px 0 22px}
.gbox input{width:100%;box-sizing:border-box;height:42px;padding:0 14px;border-radius:10px;border:1px solid var(--line);background:var(--card2);color:var(--ink);font:inherit;font-size:14px}
.gbox input:focus{outline:none;border-color:var(--cyan);box-shadow:var(--glow-acc)}
.gbox button{width:100%;height:42px;margin-top:12px;border:0;border-radius:10px;background:var(--grad);color:var(--onacc);font:inherit;font-weight:700;font-size:14px;cursor:pointer}
.gbox button:disabled{opacity:.5;cursor:default}
.gerr{min-height:18px;margin-top:10px;font-size:12.5px;color:var(--down)}
.gbar{height:6px;border-radius:3px;background:var(--card2);overflow:hidden;margin-top:6px}
.gbar i{display:block;height:100%;width:0;background:var(--grad);transition:width .3s}
.gstep{font-size:12.5px;color:var(--soft);margin-top:10px}
.lnk{background:none;border:0;padding:0;color:var(--ink2);font:inherit;font-size:inherit;cursor:pointer;text-decoration:underline;text-underline-offset:3px}
.lnk:hover{color:var(--ink)}
"""
rep("</style>", GATE_CSS + "</style>")

GATE_HTML = """<div class="gate" id="gate">
  <div class="gbox">
    <div class="logo"><i>202</i><span>더클래스<span class="g202">202</span> 운영 대시보드</span></div>
    <form id="login" hidden>
      <p>팀 비밀번호를 입력하세요</p>
      <input type="password" id="pw" autocomplete="current-password" aria-label="팀 비밀번호" required>
      <button type="submit">들어가기</button>
      <div class="gerr" id="gerr" role="alert"></div>
    </form>
    <div id="loading">
      <p>데이터를 불러오는 중</p>
      <div class="gbar"><i id="gbar"></i></div>
      <div class="gstep" id="gstep">연결 중</div>
    </div>
  </div>
</div>
"""
rep('<header class="top">', GATE_HTML + '<header class="top">')

LOADER = """<script>
(() => {
  const $g = id => document.getElementById(id);
  const PARTS = [["meta", "기준 정보"], ["orders", "주문 10만 건"], ["sessions", "회차 8만 건"], ["voc", "고객의 목소리"]];
  const showLogin = msg => { $g("loading").hidden = true; $g("login").hidden = false; $g("gerr").textContent = msg || ""; $g("pw").focus(); };
  async function load() {
    $g("login").hidden = true; $g("loading").hidden = false;
    const D = {}; let done = 0;
    $g("gstep").textContent = PARTS.map(p => p[1]).join(" · ");
    const get = async ([p, label]) => {
      const r = await fetch("/api/data?part=" + p, {credentials: "same-origin"});
      if (r.status === 401) throw {login: true};
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.status);
      Object.assign(D, await r.json());
      done++; $g("gbar").style.width = (done / PARTS.length * 100) + "%";
    };
    try { await get(PARTS[0]); await Promise.all(PARTS.slice(1).map(get)); }
    catch (e) { if (e.login) return showLogin(); $g("gstep").textContent = "불러오지 못했습니다: " + e.message; return; }
    window.DATA = D;
    const t = new Date(D.loaded_at);
    $g("loaded-at").textContent = "불러온 시각 " + t.toLocaleString("ko-KR", {month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit"});
    const s = document.createElement("script"); s.textContent = $g("app-js").textContent; document.body.appendChild(s);
    $g("gate").hidden = true;
  }
  $g("login").addEventListener("submit", async e => {
    e.preventDefault(); const b = e.target.querySelector("button"); b.disabled = true; $g("gerr").textContent = "";
    try {
      const r = await fetch("/api/data?action=login", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({password: $g("pw").value})});
      if (r.ok) { $g("pw").value = ""; load(); } else showLogin((await r.json().catch(() => ({}))).error || "로그인하지 못했습니다");
    } catch { showLogin("서버에 연결하지 못했습니다"); }
    b.disabled = false;
  });
  $g("logout").addEventListener("click", async () => { await fetch("/api/data?action=logout", {method: "POST"}); location.reload(); });
  load();
})();
</script>
<script type="text/plain" id="app-js">"""
rep('<script src="data.js"></script>\n<script>', LOADER)

OUT.parent.mkdir(exist_ok=True)
OUT.write_text(t, encoding="utf-8")
print(OUT, len(t.encode()))
