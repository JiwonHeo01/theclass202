"""더클래스202 대시보드 API (Vercel Python 함수)

GET  /api/data?part=meta|orders|sessions|voc   로그인한 사용자에게 데이터 조각을 돌려준다
POST /api/data?action=login                     {"password": "..."} 팀 비밀번호 확인 후 쿠키 발급
POST /api/data?action=logout                    쿠키 삭제

환경변수
  DATABASE_URL        Supabase Postgres 접속 주소 (Session pooler)
  DASHBOARD_PASSWORD  팀 공용 비밀번호
"""
import gzip
import hashlib
import hmac
import json
import os
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

import psycopg

COOKIE = "tc202"
CACHE_TTL = 600  # 초. 따뜻한 함수 인스턴스 안에서만 유지
_cache = {}

MONTHS = [f"{y}-{m:02d}" for y in (2025, 2026) for m in range(1, 13)]
WD = ["월", "화", "수", "목", "금", "토", "일"]
LEAD = ["0~3일", "4~7일", "8~14일", "15~30일", "31일 이상"]
SLOTS = ["10:30", "11:00", "14:00", "16:30", "19:00"]
DEV = ["iOS", "Android", "Web"]
CTYPE = ["신규", "재구매"]
GENDER = ["여성", "남성"]
AGE = ["10대", "20대", "30대", "40대", "50대 이상"]
OSTATUS = ["수강완료", "예약확정", "취소", "노쇼"]
SSTATUS = ["진행완료", "모집중", "폐강_인원미달", "폐강_호스트사정"]
HTYPE = ["개인공방", "전문학원", "프리랜서"]
VSRC = ["수강리뷰", "CS문의", "취소설문", "호스트피드백"]
MONTH_SQL = "((extract(year from {c})::int - 2025) * 12 + extract(month from {c})::int - 1)"


# ---------------- 인증 ----------------
def _token():
    pw = os.environ.get("DASHBOARD_PASSWORD", "")
    if not pw:
        return None
    return hmac.new(pw.encode(), b"theclass202-dashboard-v1", hashlib.sha256).hexdigest()


def _authed(cookie_header):
    tok = _token()
    if not tok:
        return False
    for part in (cookie_header or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE and hmac.compare_digest(v, tok):
            return True
    return False


# ---------------- 데이터 ----------------
def _connect():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL 환경변수가 없습니다")
    return psycopg.connect(url, prepare_threshold=None, connect_timeout=10)


def _by_count(cur, table, col):
    cur.execute(f"select {col} from {table} where {col} is not null group by 1 order by count(*) desc, 1")
    return [r[0] for r in cur.fetchall()]


def _dims(cur):
    """주문 수가 많은 순서로 정한 항목 순서. 모든 조각이 같은 순서를 쓴다"""
    return {
        "category": _by_count(cur, "orders", "category"),
        "region": _by_count(cur, "orders", "region"),
        "channel": _by_count(cur, "orders", "channel"),
        "reason": _by_count(cur, "orders", "cancel_reason"),
    }


def _class_ids(cur):
    cur.execute("select class_id from classes order by class_id")
    return [r[0] for r in cur.fetchall()]


def _idx(values):
    m = {v: i for i, v in enumerate(values)}
    return lambda v: m.get(v, -1) if v is not None else -1


def _pack(col):
    """0~80 범위 정수 열은 한 글자씩 문자열로 줄인다 (값 + 41)"""
    if col and min(col) >= -1 and max(col) <= 80:
        return "".join(chr(41 + v) for v in col)
    return col


def part_meta(cur):
    d = _dims(cur)
    dim = {"month": MONTHS, "category": d["category"], "region": d["region"], "channel": d["channel"], "device": DEV,
           "ctype": CTYPE, "gender": GENDER, "age": AGE, "ostatus": OSTATUS, "reason": d["reason"], "weekday": WD,
           "lead": LEAD, "slot": SLOTS, "sstatus": SSTATUS, "htype": HTYPE, "vsrc": VSRC, "cpn_unit": [1]}
    cat, reg, ch = _idx(d["category"]), _idx(d["region"]), _idx(d["channel"])
    cur.execute("select class_id, class_name, category, region, host_type, host_id, price_per_person, capacity, host_response_hours from classes order by class_id")
    K = cur.fetchall()
    classes = {"id": [r[0] for r in K], "name": [r[1] for r in K], "cat": [cat(r[2]) for r in K], "reg": [reg(r[3]) for r in K],
               "ht": [HTYPE.index(r[4]) for r in K], "host": [r[5] for r in K], "price": [r[6] for r in K], "cap": [r[7] for r in K],
               "resp": [float(r[8]) for r in K]}
    cur.execute(f"select {MONTH_SQL.format(c='date')}, channel, device, sum(visits), sum(detail_views), sum(checkout_starts), sum(orders) from funnel_daily group by 1, 2, 3 order by 1, 2, 3")
    funnel = [[r[0], ch(r[1]), DEV.index(r[2]), int(r[3]), int(r[4]), int(r[5]), int(r[6])] for r in cur.fetchall()]
    cur.execute(f"select {MONTH_SQL.format(c='date')}, channel, campaign, cost_type, sum(impressions), sum(clicks), sum(cost) from marketing_daily group by 1, 2, 3, 4 order by 1, 2, 3")
    marketing = [[r[0], ch(r[1]), r[2], r[3], int(r[4]), int(r[5]), int(r[6])] for r in cur.fetchall()]
    cur.execute("select now()")
    return {"dim": dim, "classes": classes, "funnel": funnel, "marketing": marketing, "loaded_at": cur.fetchone()[0].isoformat()}


def part_orders(cur):
    d = _dims(cur)
    ch, rs, cls = _idx(d["channel"]), _idx(d["reason"]), _idx(_class_ids(cur))
    dev, ct, g, age, st, wd = _idx(DEV), _idx(CTYPE), _idx(GENDER), _idx(AGE), _idx(OSTATUS), _idx(WD)
    cur.execute(f"""select {MONTH_SQL.format(c='order_date')}, channel, device, customer_type, gender, age_group, status, cancel_reason,
        class_weekday, class_date - order_date, headcount, class_id, member_id, coupon_discount, platform_fee, rating,
        order_date - date '2025-01-01', class_date - date '2025-01-01'
        from orders order by order_id""")
    rows = cur.fetchall()
    mem = {}
    lead = lambda x: 0 if x <= 3 else 1 if x <= 7 else 2 if x <= 14 else 3 if x <= 30 else 4
    cols = {
        "m": [r[0] for r in rows], "ch": [ch(r[1]) for r in rows], "dev": [dev(r[2]) for r in rows], "ct": [ct(r[3]) for r in rows],
        "g": [g(r[4]) for r in rows], "age": [age(r[5]) for r in rows], "st": [st(r[6]) for r in rows], "rs": [rs(r[7]) for r in rows],
        "wd": [wd(r[8]) for r in rows], "lt": [lead(r[9]) for r in rows], "hc": [r[10] for r in rows], "cls": [cls(r[11]) for r in rows],
        "mem": [mem.setdefault(r[12], len(mem)) for r in rows], "cpn": [r[13] for r in rows], "fee": [r[14] for r in rows],
        "rt": [int(float(r[15]) * 10) if r[15] is not None else 0 for r in rows], "od": [r[16] for r in rows], "cd": [r[17] for r in rows],
    }
    return {"orders": {k: _pack(v) for k, v in cols.items()}}


def part_sessions(cur):
    cls = _idx(_class_ids(cur))
    wd, sl, st = _idx(WD), _idx(SLOTS), _idx(SSTATUS)
    cur.execute(f"""select {MONTH_SQL.format(c='class_date')}, class_date - date '2025-01-01', class_id, weekday, to_char(start_time, 'HH24:MI'),
        status, min_size, booked, cancelled, no_show, attended, waitlist from sessions order by session_id""")
    rows = cur.fetchall()
    cols = {"m": [r[0] for r in rows], "d": [r[1] for r in rows], "cls": [cls(r[2]) for r in rows], "wd": [wd(r[3]) for r in rows],
            "sl": [sl(r[4]) for r in rows], "st": [st(r[5]) for r in rows], "min": [r[6] for r in rows], "bk": [r[7] for r in rows],
            "cx": [r[8] for r in rows], "ns": [r[9] for r in rows], "att": [r[10] for r in rows], "wl": [r[11] for r in rows]}
    return {"sessions": {k: _pack(v) for k, v in cols.items()}}


def part_voc(cur):
    d = _dims(cur)
    cat, reg, ch, dev = _idx(d["category"]), _idx(d["region"]), _idx(d["channel"]), _idx(DEV)
    cur.execute(f"""select voc_id, source, written_date::text, {MONTH_SQL.format(c='written_date')}, category, region, channel, device,
        rating, inquiry_type, resolution_status, first_response_hours, class_id, content from voc order by written_date, voc_id""")
    voc = [[r[0], VSRC.index(r[1]), r[2], r[3], cat(r[4]), reg(r[5]), ch(r[6]), dev(r[7]),
            float(r[8]) if r[8] is not None else None, r[9], r[10], float(r[11]) if r[11] is not None else None, r[12], r[13]]
           for r in cur.fetchall()]
    return {"voc": voc}


PARTS = {"meta": part_meta, "orders": part_orders, "sessions": part_sessions, "voc": part_voc}


def build(part):
    hit = _cache.get(part)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1]
    with _connect() as conn, conn.cursor() as cur:
        body = json.dumps(PARTS[part](cur), ensure_ascii=False, separators=(",", ":")).encode()
    _cache[part] = (time.time(), body)
    return body


# ---------------- 요청 처리 ----------------
def _json(status, obj, extra=()):
    return status, [("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store"), *extra], \
        json.dumps(obj, ensure_ascii=False).encode()


def handle(method, path, headers, body):
    q = parse_qs(urlparse(path).query)
    action, part = q.get("action", [""])[0], q.get("part", [""])[0]
    secure = "" if headers.get("host", "").startswith(("localhost", "127.0.0.1")) else " Secure;"
    if action == "login" and method == "POST":
        if not _token():
            return _json(500, {"error": "서버에 DASHBOARD_PASSWORD가 설정되지 않았습니다"})
        try:
            pw = json.loads(body or b"{}").get("password", "")
        except ValueError:
            pw = ""
        if not hmac.compare_digest(str(pw).encode(), os.environ["DASHBOARD_PASSWORD"].encode()):
            time.sleep(1)  # 무작위 대입을 느리게
            return _json(401, {"error": "비밀번호가 맞지 않습니다"})
        return _json(200, {"ok": True}, [("Set-Cookie", f"{COOKIE}={_token()}; Path=/; HttpOnly;{secure} SameSite=Lax; Max-Age=604800")])
    if action == "logout":
        return _json(200, {"ok": True}, [("Set-Cookie", f"{COOKIE}=; Path=/; HttpOnly;{secure} SameSite=Lax; Max-Age=0")])
    if not _authed(headers.get("cookie")):
        return _json(401, {"error": "로그인이 필요합니다"})
    if part not in PARTS:
        return _json(400, {"error": "part는 meta, orders, sessions, voc 중 하나입니다"})
    try:
        out = build(part)
    except Exception as e:  # 접속 정보는 응답에 넣지 않는다
        print("build error", part, type(e).__name__, str(e)[:300].split("@")[-1])
        return _json(502, {"error": "데이터베이스에서 데이터를 읽지 못했습니다"})
    hd = [("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "private, max-age=300")]
    if "gzip" in (headers.get("accept-encoding") or ""):
        out = gzip.compress(out, 6)
        hd.append(("Content-Encoding", "gzip"))
    return 200, hd, out


class handler(BaseHTTPRequestHandler):
    def _run(self, method):
        n = int(self.headers.get("content-length") or 0)
        status, hd, out = handle(method, self.path, {k.lower(): v for k, v in self.headers.items()}, self.rfile.read(n) if n else b"")
        self.send_response(status)
        for k, v in hd:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):
        self._run("GET")

    def do_POST(self):
        self._run("POST")
