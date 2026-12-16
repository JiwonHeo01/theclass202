"""더클래스202 서비스 사이트 회원 API (Vercel Python 함수)

POST /api/member?a=signup   {email, password, name, birth_date, gender, phone, marketing, terms}  가입 후 로그인
POST /api/member?a=login    {email, password, keep}
POST /api/member?a=demo     체험 계정으로 로그인 (원본 데이터 회원 1명)
POST /api/member?a=logout
GET  /api/member?a=me       내 정보·등급·요약·사용한 쿠폰
GET  /api/member?a=history  수강·신청 내역 (원본 주문 + 사이트 예약)
GET  /api/member?a=taken    회차별 사이트 예약 인원 (로그인 불필요, 합계만)
POST /api/member?a=book     {class_id, class_date, time, headcount, coupon_id, pay_method}
POST /api/member?a=move     {booking_id, class_date, time, free}   일반 변경은 예약당 1번.
                            free=true: 수업 3일 전부터 최소 인원 미달인 예약의 무료 변경(1번, 일반 횟수와 별도)
POST /api/member?a=cancel   {booking_id}

호스트 센터 (쿠키 tc202h, 회원 로그인과 따로)
POST /api/member?a=host_login  {email, password}
POST /api/member?a=host_demo   체험용 호스트(HST-112)로 로그인
POST /api/member?a=host_logout
GET  /api/member?a=host_dash&period=3m|12m|all   내 클래스 실적·회차·후기·문의·수강생 구성
GET  /api/member?a=host_classes                  내 클래스 목록 (오픈 회차 수·예약·대기 합계)
GET  /api/member?a=host_class&id=CLS-xxx          클래스 1개: 오픈 회차별 신청자 명단(이름·연락처 가림)·대기 인원, 최근 진행 회차

환경변수: DATABASE_URL (Supabase Postgres). 세션 서명 키는 DATABASE_URL 에서 파생한다.
비밀번호는 pbkdf2-sha256(21만 회)로만 저장하고, 응답·로그에 남기지 않는다.
"""
import collections
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

import psycopg

COOKIE = "tc202m"
HOST_COOKIE = "tc202h"
HOST_DEMO_EMAIL = "host-demo@theclass202.example"
ITER = 210_000
DEMO_EMAIL = "demo@theclass202.example"
COUPONS = {  # 화면의 쿠폰과 같은 조건 (금액은 서버에서 다시 계산)
    "welcome": dict(v=3000, min=35000), "weekend": dict(v=5000, min=50000, weekend=True),
    "duo": dict(v=8000, min=80000, ppl=2), "vip": dict(v=10000, min=100000), "special": dict(v=15000, min=150000)}
EMAIL_RE = re.compile(r"^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,}$")
PHONE_RE = re.compile(r"^01[016789]-?\d{3,4}-?\d{4}$")


# ---------------- 공통 ----------------
def _connect():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL 환경변수가 없습니다")
    return psycopg.connect(url, prepare_threshold=None, connect_timeout=10)


def _key():
    return hashlib.sha256(b"theclass202-site-session-v1|" + os.environ.get("DATABASE_URL", "").encode()).digest()


def _sign(mid, days, role=""):
    exp = int(time.time()) + days * 86400
    msg = f"{mid}.{exp}"
    return msg + "." + hmac.new(_key(), (role + msg).encode(), hashlib.sha256).hexdigest()


def _who(cookie_header, name=COOKIE, role=""):
    for part in (cookie_header or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k != name:
            continue
        mid, _, rest = v.partition(".")
        exp, _, sig = rest.partition(".")
        good = hmac.new(_key(), (role + f"{mid}.{exp}").encode(), hashlib.sha256).hexdigest()
        if exp.isdigit() and int(exp) > time.time() and hmac.compare_digest(sig, good):
            return mid
    return None


def _hash(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return f"pbkdf2${ITER}${salt}$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), ITER).hex()


def _check(pw, stored):
    try:
        _, it, salt, h = stored.split("$")
        return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(it)).hex(), h)
    except (ValueError, AttributeError):
        return False


def _age_group(birth, today):
    age = today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
    return "10대" if age < 20 else "20대" if age < 30 else "30대" if age < 40 else "40대" if age < 50 else "50대 이상"


def _grade(done):
    return "VIP" if done >= 10 else "골드" if done >= 5 else "실버" if done >= 2 else "일반"


def _mask_phone(p):
    return re.sub(r"^(\d{3})-?(\d{3,4})-?(\d{4})$", r"\1-****-\3", p) if p else None


class Fail(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


def _today():
    return (dt.datetime.utcnow() + dt.timedelta(hours=9)).date()  # 한국 날짜


# ---------------- 기능 ----------------
def signup(cur, b):
    email = str(b.get("email", "")).strip().lower()
    pw, name = str(b.get("password", "")), str(b.get("name", "")).strip()
    phone, gender = str(b.get("phone", "")).strip(), b.get("gender") or None
    if not EMAIL_RE.match(email):
        raise Fail(400, "이메일 형식을 확인해 주세요")
    if len(pw) < 8 or len(pw) > 72 or not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        raise Fail(400, "비밀번호는 영문과 숫자를 섞어 8자 이상으로 정해 주세요")
    if not 1 <= len(name) <= 20:
        raise Fail(400, "이름을 확인해 주세요")
    if gender not in (None, "여성", "남성"):
        raise Fail(400, "성별 값이 올바르지 않습니다")
    if phone and not PHONE_RE.match(phone):
        raise Fail(400, "휴대폰 번호 형식을 확인해 주세요")
    try:
        birth = dt.date.fromisoformat(str(b.get("birth_date", "")))
    except ValueError:
        raise Fail(400, "생년월일을 확인해 주세요")
    today = _today()
    if not dt.date(1920, 1, 1) <= birth <= today.replace(year=today.year - 14):
        raise Fail(400, "만 14세 이상만 가입할 수 있어요")
    if not b.get("terms"):
        raise Fail(400, "필수 약관에 동의해 주세요")
    cur.execute("select 1 from members where email = %s", (email,))
    if cur.fetchone():
        raise Fail(409, "이미 가입된 이메일이에요. 로그인해 주세요")
    cur.execute("""insert into members (email, password_hash, name, gender, birth_date, age_group, phone, join_channel,
                   marketing_agree, source, last_login_at) values (%s,%s,%s,%s,%s,%s,%s,'사이트가입',%s,'사이트가입', now())
                   returning member_id""",
                (email, _hash(pw), name, gender, birth, _age_group(birth, today),
                 re.sub(r"^(\d{3})-?(\d{3,4})-?(\d{4})$", r"\1-\2-\3", phone) or None, bool(b.get("marketing"))))
    return cur.fetchone()[0]


def login(cur, b):
    email, pw = str(b.get("email", "")).strip().lower(), str(b.get("password", ""))
    cur.execute("select member_id, password_hash from members where email = %s", (email,))
    r = cur.fetchone()
    if not r or not r[1] or not _check(pw, r[1]):
        time.sleep(0.6)  # 무작위 대입을 느리게
        raise Fail(401, "이메일 또는 비밀번호가 맞지 않아요")
    cur.execute("update members set last_login_at = now() where member_id = %s", (r[0],))
    return r[0]


def me(cur, mid):
    cur.execute("""select member_id, email, name, gender, birth_date, age_group, phone, join_date, source, marketing_agree
                   from members where member_id = %s""", (mid,))
    r = cur.fetchone()
    if not r:
        raise Fail(401, "회원 정보를 찾을 수 없어요. 다시 로그인해 주세요")
    cur.execute("select completed, upcoming, cancelled, total_paid from member_summary where member_id = %s", (mid,))
    s = cur.fetchone()
    cur.execute("select count(*) from orders where member_id = %s and rating is not null", (mid,))
    reviews = cur.fetchone()[0]
    cur.execute("select distinct coupon_id from site_bookings where member_id = %s and status = '예약확정' and coupon_id is not null", (mid,))
    used = [x[0] for x in cur.fetchall()]
    return {"member": {"id": r[0], "email": r[1], "name": r[2], "gender": r[3], "birth_date": r[4].isoformat() if r[4] else None,
                       "age_group": r[5], "phone": _mask_phone(r[6]), "join_date": r[7].isoformat(), "source": r[8],
                       "marketing": r[9], "demo": r[1] == DEMO_EMAIL, "grade": _grade(s[0])},
            "stats": {"completed": s[0], "upcoming": s[1], "cancelled": s[2], "total_paid": int(s[3]), "reviews": reviews},
            "used_coupons": used}


RISK_DAYS = 3  # 수업 며칠 전부터 최소 인원 미달 알림


def _risk(cur, mid, booking_id=None):
    """수업 3일 전부터 아직 최소 인원이 안 찬 내 예약 → {booking_id: dict(booked, min, days)}"""
    today = _today()
    cur.execute("""select b.booking_id, s.booked + coalesce(x.n, 0), s.min_size, b.class_date - %s
                   from site_bookings b
                   join sessions s on s.class_id = b.class_id and s.class_date = b.class_date and s.start_time = b.start_time
                   left join (select class_id, class_date, start_time, sum(headcount) n from site_bookings where status = '예약확정'
                              group by 1, 2, 3) x on x.class_id = b.class_id and x.class_date = b.class_date and x.start_time = b.start_time
                   where b.member_id = %s and b.status = '예약확정' and b.class_date between %s and %s
                     and (%s::text is null or b.booking_id = %s)""",
                (today, mid, today, today + dt.timedelta(days=RISK_DAYS), booking_id, booking_id))
    return {r[0]: {"booked": int(r[1]), "min": int(r[2]), "days": int(r[3])} for r in cur.fetchall() if r[1] < r[2]}


def history(cur, mid):
    cur.execute("""select 'order', o.order_id, o.class_id, o.class_date, to_char(s.start_time, 'HH24:MI'), o.headcount, o.paid_amount,
                          o.status, o.rating, false, null, o.order_date, false
                   from orders o left join order_sessions os using (order_id) left join sessions s on s.session_id = os.session_id
                   where o.member_id = %s
                   union all
                   select 'site', booking_id, class_id, class_date, to_char(start_time, 'HH24:MI'), headcount, paid_amount,
                          status, null, date_changed, coupon_id, created_at::date, free_change_used
                   from site_bookings where member_id = %s
                   order by 4 desc, 2 desc""", (mid, mid))
    rows, risk = cur.fetchall(), _risk(cur, mid)
    return {"today": _today().isoformat(), "items": [
        {"kind": r[0], "no": r[1], "class_id": r[2], "date": r[3].isoformat(), "time": r[4], "ppl": r[5], "amt": r[6],
         "status": r[7], "rating": float(r[8]) if r[8] is not None else None, "moved": r[9], "coupon": r[10],
         "ordered": r[11].isoformat(), "free_used": r[12], "risk": risk.get(r[1])} for r in rows]}


def taken(cur):
    cur.execute("""select class_id, class_date, to_char(start_time, 'HH24:MI'), sum(headcount) from site_bookings
                   where status = '예약확정' and class_date >= %s group by 1, 2, 3""", (_today(),))
    return {"taken": [[r[0], r[1].isoformat(), r[2], int(r[3])] for r in cur.fetchall()]}


def _session(cur, class_id, date_s, time_s, ppl, exclude=None):
    try:
        d, t = dt.date.fromisoformat(str(date_s)), dt.time.fromisoformat(str(time_s))
    except ValueError:
        raise Fail(400, "회차 날짜·시간을 확인해 주세요")
    if d < _today():
        raise Fail(400, "이미 지난 회차예요")
    cur.execute("""select s.session_id, s.status, s.capacity - s.booked, c.price_per_person from sessions s join classes c using (class_id)
                   where s.class_id = %s and s.class_date = %s and s.start_time = %s""", (class_id, d, t))
    r = cur.fetchone()
    if not r or r[1] != "모집중":
        raise Fail(400, "신청할 수 없는 회차예요")
    cur.execute("""select coalesce(sum(headcount), 0) from site_bookings where class_id = %s and class_date = %s and start_time = %s
                   and status = '예약확정' and booking_id is distinct from %s""", (class_id, d, t, exclude))
    if r[2] - cur.fetchone()[0] < ppl:
        raise Fail(409, "남은 자리가 부족해요")
    return r[0], d, t, r[3]


def _amounts(price, ppl, d, coupon_id):
    base = price * ppl
    wd = round(base * 0.08 / 10) * 10 if d.weekday() <= 3 else 0  # 월~목 8%
    cv = 0
    cp = COUPONS.get(coupon_id or "")
    if cp and base - wd >= cp["min"] and ppl >= cp.get("ppl", 1) and (not cp.get("weekend") or d.weekday() >= 5):
        cv = cp["v"]
    return base, wd, (coupon_id if cv else None), cv, base - wd - cv


def book(cur, mid, b):
    class_id = str(b.get("class_id", ""))
    try:
        ppl = int(b.get("headcount", 1))
    except (TypeError, ValueError):
        ppl = 0
    if not 1 <= ppl <= 6:
        raise Fail(400, "인원은 1~6명이에요")
    sid, d, t, price = _session(cur, class_id, b.get("class_date"), b.get("time"), ppl)
    coupon = b.get("coupon_id") or None
    if coupon:
        cur.execute("select 1 from site_bookings where member_id = %s and coupon_id = %s and status = '예약확정'", (mid, coupon))
        if cur.fetchone():
            coupon = None  # 이미 쓴 쿠폰
    base, wd, coupon, cv, paid = _amounts(price, ppl, d, coupon)
    no = "TC-" + _today().strftime("%y%m%d") + "-" + secrets.token_hex(3).upper()
    cur.execute("""insert into site_bookings (booking_id, member_id, class_id, session_id, class_date, start_time, headcount, list_amount,
                   weekday_discount, coupon_id, coupon_discount, paid_amount, pay_method) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (no, mid, class_id, sid, d, t, ppl, base, wd, coupon, cv, paid, str(b.get("pay_method", ""))[:20]))
    return {"booking_id": no, "paid_amount": paid, "coupon_id": coupon}


def _mine(cur, mid, booking_id):
    cur.execute("""select class_id, headcount, coupon_id, paid_amount, status, date_changed, free_change_used from site_bookings
                   where booking_id = %s and member_id = %s for update""", (booking_id, mid))
    r = cur.fetchone()
    if not r:
        raise Fail(404, "예약을 찾을 수 없어요")
    if r[4] != "예약확정":
        raise Fail(400, "이미 취소된 예약이에요")
    return r


def move(cur, mid, b):
    bid = str(b.get("booking_id", ""))
    class_id, ppl, coupon, old, _, changed, free_used = _mine(cur, mid, bid)
    free = bool(b.get("free"))
    if free:  # 최소 인원 미달 알림으로 하는 변경: 조건을 서버에서 다시 확인하고, 일반 1회 횟수는 쓰지 않는다
        if free_used:
            raise Fail(409, "최소 인원 미달로 인한 무료 변경은 이미 사용했어요")
        if not _risk(cur, mid, bid):
            raise Fail(409, "이 예약은 무료 일정 변경 대상이 아니에요")
    elif changed:
        raise Fail(409, "날짜 변경은 예약당 1번만 할 수 있어요. 이미 변경한 예약이에요")
    sid, d, t, price = _session(cur, class_id, b.get("class_date"), b.get("time"), ppl, exclude=bid)
    base, wd, coupon, cv, paid = _amounts(price, ppl, d, coupon)
    cur.execute("""update site_bookings set session_id = %s, class_date = %s, start_time = %s, list_amount = %s, weekday_discount = %s,
                   coupon_id = %s, coupon_discount = %s, paid_amount = %s, date_changed = date_changed or %s,
                   free_change_used = free_change_used or %s, updated_at = now() where booking_id = %s""",
                (sid, d, t, base, wd, coupon, cv, paid, not free, free, bid))
    return {"paid_amount": paid, "diff": paid - old, "free": free}


def cancel(cur, mid, b):
    bid = str(b.get("booking_id", ""))
    _mine(cur, mid, bid)
    cur.execute("update site_bookings set status = '취소', cancelled_at = now(), updated_at = now() where booking_id = %s", (bid,))
    return {"ok": True}


# ---------------- 호스트 센터 ----------------
def host_login(cur, b, demo=False):
    if demo:
        cur.execute("select host_id from hosts where email = %s", (HOST_DEMO_EMAIL,))
        r = cur.fetchone()
        if not r:
            raise Fail(503, "체험용 호스트 계정이 준비되지 않았어요")
        return r[0]
    email, pw = str(b.get("email", "")).strip().lower(), str(b.get("password", ""))
    cur.execute("select host_id, password_hash from hosts where email = %s", (email,))
    r = cur.fetchone()
    if not r or not r[1] or not _check(pw, r[1]):
        time.sleep(0.6)
        raise Fail(401, "이메일 또는 비밀번호가 맞지 않아요")
    cur.execute("update hosts set last_login_at = now() where host_id = %s", (r[0],))
    return r[0]


def _rows(cur, sql, args):
    cur.execute(sql, args)
    cols = [c.name for c in cur.description]
    out = []
    for r in cur.fetchall():
        row = {}
        for k, v in zip(cols, r):
            row[k] = v.isoformat() if isinstance(v, (dt.date, dt.time)) else float(v) if hasattr(v, "as_integer_ratio") and not isinstance(v, (int, bool)) else v
        out.append(row)
    return out


def _mask_name(n):
    n = n or ""
    return n[:1] + "*" if len(n) <= 2 else n[:1] + "*" * (len(n) - 2) + n[-1:]


_OPEN_SQL = """select s.class_id, s.session_id, s.class_date d, to_char(s.start_time, 'HH24:MI') t, s.capacity cap, s.min_size mn,
                      s.booked + coalesce(x.n, 0) booked, coalesce(x.n, 0) site, s.waitlist wl
               from sessions s join classes c using (class_id)
               left join (select class_id, class_date, start_time, sum(headcount) n from site_bookings where status = '예약확정' group by 1, 2, 3) x
                 on x.class_id = s.class_id and x.class_date = s.class_date and x.start_time = s.start_time
               where c.host_id = %s and s.status = '모집중' and s.class_date >= %s {extra} order by s.class_date, s.start_time"""


def _host_head(cur, hid):
    return _rows(cur, "select host_id, studio_name, owner_name, host_type, main_category, main_region from hosts where host_id = %s", (hid,))[0]


def host_classes(cur, hid):
    today = _today()
    rows = _rows(cur, """select c.class_id, c.class_name, c.category, c.price_per_person price, c.capacity, c.min_size, c.duration_min,
               c.sido, c.sigungu, c.address, c.onboard_date,
               (select round(avg(o.rating), 2) from orders o where o.class_id = c.class_id) rating,
               (select count(*) from sessions s where s.class_id = c.class_id and s.status = '진행완료') done
            from classes c where c.host_id = %s order by c.class_id""", (hid,))
    opens = collections.defaultdict(list)
    for s in _rows(cur, _OPEN_SQL.format(extra=""), (hid, today)):
        opens[s["class_id"]].append(s)
    for c in rows:
        ss = opens.get(c["class_id"], [])
        c.update(open=len(ss), next=ss[0]["d"] + " " + ss[0]["t"] if ss else None, booked=sum(s["booked"] for s in ss),
                 seats=sum(s["cap"] for s in ss), wl=sum(s["wl"] for s in ss),
                 confirmed=sum(1 for s in ss if s["booked"] >= s["mn"]), risk=sum(1 for s in ss if s["booked"] < s["mn"]
                                                                                   and (dt.date.fromisoformat(s["d"]) - today).days <= 3))
    rows.sort(key=lambda c: (-c["open"], c["class_id"]))
    return {"today": today.isoformat(), "host": _host_head(cur, hid), "classes": rows}


def host_class(cur, hid, class_id):
    today = _today()
    info = _rows(cur, """select class_id, class_name, category, price_per_person price, capacity, min_size, duration_min, sido, sigungu, address
                         from classes where class_id = %s and host_id = %s""", (class_id, hid))
    if not info:
        raise Fail(404, "내 클래스가 아니거나 없는 클래스예요")
    sessions = _rows(cur, _OPEN_SQL.format(extra="and s.class_id = %s"), (hid, today, class_id))
    # 신청자: 원본 예약(주문) + 사이트 예약. 체험 계정은 누구나 볼 수 있으니 이름·연락처는 가린다
    people = _rows(cur, """select os.session_id, '원본' src, o.order_id no, o.member_id, m.name, m.gender, m.age_group, m.phone,
               o.headcount ppl, o.order_date booked_on, o.paid_amount amt, o.channel
            from order_sessions os join orders o using (order_id) join members m using (member_id)
            join sessions s on s.session_id = os.session_id
            where s.class_id = %s and s.status = '모집중' and s.class_date >= %s and o.status = '예약확정'
            union all
            select s.session_id, '사이트', b.booking_id, b.member_id, m.name, m.gender, m.age_group, m.phone,
               b.headcount, b.created_at::date, b.paid_amount, '사이트'
            from site_bookings b join members m using (member_id)
            join sessions s on s.class_id = b.class_id and s.class_date = b.class_date and s.start_time = b.start_time
            where b.class_id = %s and b.class_date >= %s and b.status = '예약확정'
            order by 1, 10""", (class_id, today, class_id, today))
    cur.execute("""select o.member_id, count(*) from orders o join classes c using (class_id)
                   where c.host_id = %s and o.status = '수강완료' group by 1""", (hid,))
    visits = dict(cur.fetchall())
    by = collections.defaultdict(list)
    for p in people:
        by[p["session_id"]].append({"src": p["src"], "no": p["no"], "name": _mask_name(p["name"]), "gender": p["gender"],
                                    "age": p["age_group"], "phone": _mask_phone(p["phone"]), "ppl": p["ppl"], "on": p["booked_on"],
                                    "amt": p["amt"], "channel": p["channel"], "visits": visits.get(p["member_id"], 0)})
    for s in sessions:
        s["people"] = by.get(s["session_id"], [])
    recent = _rows(cur, """select s.class_date d, to_char(s.start_time, 'HH24:MI') t, s.status, s.booked, s.capacity cap, s.attended, s.no_show, s.cancelled
            from sessions s where s.class_id = %s and s.status <> '모집중' and s.class_date < %s order by s.class_date desc, s.start_time desc limit 8""",
                   (class_id, today))
    return {"today": today.isoformat(), "host": _host_head(cur, hid), "cls": info[0], "sessions": sessions, "recent": recent}


def host_dash(cur, hid, period):
    today = _today()
    # 실적은 원본 데이터가 끝나는 날(마지막 수강일)까지를 기준으로 기간을 자른다. 다가오는 회차만 오늘 기준.
    cur.execute("select max(class_date) from orders where status in ('수강완료','노쇼') and class_date <= %s", (today,))
    end = cur.fetchone()[0] or today
    days = {"3m": 91, "12m": 365}.get(period)
    start = end - dt.timedelta(days=days - 1) if days else dt.date(2000, 1, 1)
    prev = (start - dt.timedelta(days=days), start - dt.timedelta(days=1)) if days else None
    one = lambda sql, a: _rows(cur, sql, a)[0]
    host = one("""select host_id, studio_name, owner_name, email, host_type, main_category, main_region, onboard_date, response_hours
                  from hosts where host_id = %s""", (hid,))
    classes = _rows(cur, """select class_id, class_name, category, price_per_person price, capacity, min_size, sido, sigungu
                            from classes where host_id = %s order by class_id""", (hid,))
    ok_sql = """select coalesce(sum(o.paid_amount) filter (where o.status in ('수강완료','노쇼')), 0) revenue,
                       coalesce(sum(o.paid_amount - o.platform_fee) filter (where o.status in ('수강완료','노쇼')), 0) settle,
                       coalesce(sum(o.headcount) filter (where o.status = '수강완료'), 0) students,
                       count(*) orders, count(*) filter (where o.status = '취소') cancelled,
                       count(*) filter (where o.status = '노쇼') noshow, count(*) filter (where o.status in ('수강완료','노쇼')) attended,
                       round(avg(o.rating), 2) rating, count(o.rating) ratings, count(distinct o.member_id) members
                from orders o join classes c using (class_id) where c.host_id = %s and o.class_date between %s and %s"""
    kpi = one(ok_sql, (hid, start, end))
    kpi["prev"] = one(ok_sql, (hid, *prev)) if prev else None
    rep = one("""select count(*) filter (where n >= 2) repeaters, count(*) members from (
                   select o.member_id, count(*) n from orders o join classes c using (class_id)
                   where c.host_id = %s and o.status <> '취소' and o.class_date between %s and %s group by 1) x""", (hid, start, end))
    kpi.update(rep)
    ses_sql = """select count(*) sessions, count(*) filter (where s.status = '진행완료') done,
                        count(*) filter (where s.status = '폐강_인원미달') closed_min, count(*) filter (where s.status = '폐강_호스트사정') closed_host,
                        round(sum(s.booked) filter (where s.status = '진행완료')::numeric / nullif(sum(s.capacity) filter (where s.status = '진행완료'), 0), 4) fill
                 from sessions s join classes c using (class_id) where {w} and s.status <> '모집중' and s.class_date between %s and %s"""
    kpi["ses"] = one(ses_sql.format(w="c.host_id = %s"), (hid, start, end))
    bench = one(ses_sql.format(w="c.category = %s"), (host["main_category"], start, end))
    bench.update(one("""select round(avg(o.rating), 2) rating, round(count(*) filter (where o.status = '취소')::numeric / nullif(count(*), 0), 4) cancel_rate
                        from orders o where o.category = %s and o.class_date between %s and %s""", (host["main_category"], start, end)))
    monthly = _rows(cur, """select to_char(date_trunc('month', o.class_date), 'YYYY-MM') m,
                              coalesce(sum(o.paid_amount) filter (where o.status in ('수강완료','노쇼')), 0) revenue,
                              coalesce(sum(o.headcount) filter (where o.status = '수강완료'), 0) students
                            from orders o join classes c using (class_id) where c.host_id = %s and o.class_date <= %s group by 1 order by 1""", (hid, end))
    msess = {r["m"]: r for r in _rows(cur, """select to_char(date_trunc('month', s.class_date), 'YYYY-MM') m, count(*) filter (where s.status = '진행완료') done,
                              count(*) filter (where s.status like '폐강%%') closed from sessions s join classes c using (class_id)
                              where c.host_id = %s and s.class_date <= %s group by 1""", (hid, end))}
    for r in monthly:
        r.update({k: msess.get(r["m"], {}).get(k, 0) for k in ("done", "closed")})
    per_class = _rows(cur, """select c.class_id,
               coalesce(sum(o.paid_amount) filter (where o.status in ('수강완료','노쇼')), 0) revenue,
               coalesce(sum(o.headcount) filter (where o.status = '수강완료'), 0) students,
               round(avg(o.rating), 2) rating, count(o.rating) ratings,
               round(count(*) filter (where o.status = '취소')::numeric / nullif(count(o.*), 0), 4) cancel_rate
            from classes c left join orders o on o.class_id = c.class_id and o.class_date between %s and %s
            where c.host_id = %s group by 1 order by 2 desc""", (start, end, hid))
    pses = {r["class_id"]: r for r in _rows(cur, """select s.class_id, count(*) sessions,
               round(sum(s.booked) filter (where s.status = '진행완료')::numeric / nullif(sum(s.capacity) filter (where s.status = '진행완료'), 0), 4) fill,
               round(count(*) filter (where s.status = '폐강_인원미달')::numeric / nullif(count(*), 0), 4) close_rate
            from sessions s join classes c using (class_id) where c.host_id = %s and s.status <> '모집중' and s.class_date between %s and %s
            group by 1""", (hid, start, end))}
    for r in per_class:
        r.update({k: pses.get(r["class_id"], {}).get(k) for k in ("sessions", "fill", "close_rate")})
    upcoming = _rows(cur, """select s.class_id, s.class_date d, to_char(s.start_time, 'HH24:MI') t, s.capacity cap, s.min_size mn,
               s.booked + coalesce(x.n, 0) booked, coalesce(x.n, 0) site, s.waitlist wl
            from sessions s join classes c using (class_id)
            left join (select class_id, class_date, start_time, sum(headcount) n from site_bookings where status = '예약확정' group by 1, 2, 3) x
              on x.class_id = s.class_id and x.class_date = s.class_date and x.start_time = s.start_time
            where c.host_id = %s and s.status = '모집중' and s.class_date >= %s order by s.class_date, s.start_time limit 40""", (hid, today))
    reviews = _rows(cur, """select v.written_date d, v.class_id, v.rating, v.content from voc v join classes c using (class_id)
            where c.host_id = %s and v.source = '수강리뷰' order by v.written_date desc, v.voc_id desc limit 6""", (hid,))
    rdist = _rows(cur, """select round(o.rating)::int star, count(*) n from orders o join classes c using (class_id)
            where c.host_id = %s and o.rating is not null and o.class_date between %s and %s group by 1 order by 1 desc""", (hid, start, end))
    cs = _rows(cur, """select v.inquiry_type k, count(*) n, count(*) filter (where v.resolution_status = '미해결') open,
               round(avg(v.first_response_hours), 1) hours
            from voc v join classes c using (class_id) where c.host_id = %s and v.source = 'CS문의' and v.written_date between %s and %s
            group by 1 order by 2 desc""", (hid, start, end))
    reasons = _rows(cur, """select v.inquiry_type k, count(*) n from voc v join classes c using (class_id)
            where c.host_id = %s and v.source = '취소설문' and v.written_date between %s and %s group by 1 order by 2 desc""", (hid, start, end))
    mix = {}
    for col in ("age_group", "gender", "channel", "customer_type"):
        mix[col] = _rows(cur, f"""select o.{col} k, sum(o.headcount) n from orders o join classes c using (class_id)
            where c.host_id = %s and o.status = '수강완료' and o.class_date between %s and %s group by 1 order by 2 desc""", (hid, start, end))
    return {"today": today.isoformat(), "end": end.isoformat(), "period": period if days else "all", "start": start.isoformat() if days else None,
            "host": host, "classes": classes, "kpi": kpi, "bench": bench, "monthly": monthly, "per_class": per_class,
            "upcoming": upcoming, "reviews": reviews, "rdist": rdist, "cs": cs, "reasons": reasons, "mix": mix}


# ---------------- 요청 처리 ----------------
def _json(status, obj, extra=()):
    return status, [("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store"), *extra], \
        json.dumps(obj, ensure_ascii=False).encode()


def handle(method, path, headers, body):
    a = parse_qs(urlparse(path).query).get("a", [""])[0]
    host = headers.get("host", "")
    local = host.startswith(("localhost", "127.0.0.1"))
    flags = "Path=/; HttpOnly; SameSite=Lax" + ("" if local else "; Secure")
    if method == "POST":
        origin = headers.get("origin")
        if origin and urlparse(origin).netloc != host:  # 다른 사이트에서 보낸 요청 막기
            return _json(403, {"error": "허용되지 않은 요청이에요"})
        try:
            b = json.loads(body or b"{}")
            assert isinstance(b, dict)
        except (ValueError, AssertionError):
            return _json(400, {"error": "요청 형식이 올바르지 않아요"})
    else:
        b = {}
    if a == "logout":
        return _json(200, {"ok": True}, [("Set-Cookie", f"{COOKIE}=; {flags}; Max-Age=0")])
    if a == "host_logout":
        return _json(200, {"ok": True}, [("Set-Cookie", f"{HOST_COOKIE}=; {flags}; Max-Age=0")])
    if a in ("host_login", "host_demo", "host_dash", "host_classes", "host_class"):
        if (a.startswith("host_dash") or a in ("host_classes", "host_class")) == (method == "POST"):
            return _json(400, {"error": "알 수 없는 요청이에요"})
        hid = _who(headers.get("cookie"), HOST_COOKIE, "host|")
        if a not in ("host_login", "host_demo") and not hid:
            return _json(401, {"error": "호스트 로그인이 필요해요"})
        try:
            with _connect() as conn, conn.cursor() as cur:
                qs = parse_qs(urlparse(path).query)
                if a == "host_dash":
                    period = qs.get("period", ["12m"])[0]
                    return _json(200, host_dash(cur, hid, period if period in ("3m", "12m", "all") else "12m"))
                if a == "host_classes":
                    return _json(200, host_classes(cur, hid))
                if a == "host_class":
                    return _json(200, host_class(cur, hid, qs.get("id", [""])[0][:20]))
                hid = host_login(cur, b, demo=(a == "host_demo"))
                conn.commit()
                return _json(200, {"host_id": hid}, [("Set-Cookie", f"{HOST_COOKIE}={_sign(hid, 1, 'host|')}; {flags}; Max-Age=86400")])
        except Fail as e:
            extra = [("Set-Cookie", f"{HOST_COOKIE}=; {flags}; Max-Age=0")] if e.status == 401 and a not in ("host_login", "host_demo") else []
            return _json(e.status, {"error": e.msg}, extra)
        except Exception as e:  # 접속 정보·입력값은 로그에 남기지 않는다
            print("host api error", a, type(e).__name__, str(e)[:200].split("@")[-1])
            return _json(502, {"error": "잠시 후 다시 시도해 주세요"})
    need_post = {"signup", "login", "demo", "book", "move", "cancel"}
    if (a in need_post) != (method == "POST") or a not in need_post | {"me", "history", "taken"}:
        return _json(400, {"error": "알 수 없는 요청이에요"})
    mid = _who(headers.get("cookie"))
    if a not in {"signup", "login", "demo", "taken"} and not mid:
        return _json(401, {"error": "로그인이 필요해요"})
    try:
        with _connect() as conn, conn.cursor() as cur:
            if a in {"signup", "login", "demo"}:
                if a == "signup":
                    mid = signup(cur, b)
                elif a == "login":
                    mid = login(cur, b)
                else:
                    cur.execute("select member_id from members where email = %s", (DEMO_EMAIL,))
                    r = cur.fetchone()
                    if not r:
                        raise Fail(503, "체험 계정이 준비되지 않았어요")
                    mid = r[0]
                out = me(cur, mid)
                conn.commit()
                days = 30 if b.get("keep", True) and a != "demo" else 1
                return _json(200, out, [("Set-Cookie", f"{COOKIE}={_sign(mid, days)}; {flags}; Max-Age={days * 86400}")])
            out = {"me": lambda: me(cur, mid), "history": lambda: history(cur, mid), "taken": lambda: taken(cur),
                   "book": lambda: book(cur, mid, b), "move": lambda: move(cur, mid, b), "cancel": lambda: cancel(cur, mid, b)}[a]()
            conn.commit()
            return _json(200, out)
    except Fail as e:
        extra = [("Set-Cookie", f"{COOKIE}=; {flags}; Max-Age=0")] if e.status == 401 and a == "me" else []
        return _json(e.status, {"error": e.msg}, extra)
    except Exception as e:  # 접속 정보·입력값은 로그에 남기지 않는다
        print("member api error", a, type(e).__name__, str(e)[:200].split("@")[-1])
        return _json(502, {"error": "잠시 후 다시 시도해 주세요"})


class handler(BaseHTTPRequestHandler):
    def _run(self, method):
        n = min(int(self.headers.get("content-length") or 0), 20_000)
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
