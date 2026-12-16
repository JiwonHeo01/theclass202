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
POST /api/member?a=waitlist {class_id, class_date, time, headcount}   마감된 회차에 대기 신청
POST /api/member?a=waitlist_cancel {waitlist_id}
GET  /api/member?a=alerts   호스트가 보낸 알림 + 내 대기 신청
GET  /api/member?a=live     호스트가 새로 연 클래스·회차, 취소된 회차·종료된 클래스 (로그인 불필요, 사이트 목록에 반영)
GET  /api/member?a=threads  내 문의·대화 목록
GET  /api/member?a=thread&class_id=CLS-xxx   대화 내용 (읽음 처리)
POST /api/member?a=send     {class_id, body}   호스트에게 메시지

호스트 센터 (쿠키 tc202h, 회원 로그인과 따로)
POST /api/member?a=host_login  {email, password}
POST /api/member?a=host_demo   체험용 호스트(HST-045)로 로그인
POST /api/member?a=host_logout
GET  /api/member?a=host_dash&period=3m|12m|all   내 클래스 실적·회차·후기·문의·수강생 구성
GET  /api/member?a=host_classes                  내 클래스 목록 (오픈 회차 수·예약·대기 합계)
GET  /api/member?a=host_class&id=CLS-xxx          클래스 1개: 오픈 회차별 신청자 명단(이름·연락처 가림)·대기 인원, 최근 진행 회차
POST /api/member?a=host_new_class   {name, category, price, capacity, min_size, duration}   새 클래스 (장소는 기존 공방 주소)
POST /api/member?a=host_new_session {class_id, date, time, capacity, min_size}             새 회차 (같은 날 사이트 대기자 수를 돌려준다)
POST /api/member?a=host_notify      {session_id}   같은 날 다른 시간에 대기 중인 회원에게 이 회차가 열렸다고 알림
POST /api/member?a=host_cancel_session {session_id, reason}   회차 취소: 신청자 예약 취소(전액 환불)·알림, 대기 신청 정리
POST /api/member?a=host_cancel_class   {class_id, reason}     클래스 운영 종료: 모집 중 회차 모두 취소
GET  /api/member?a=host_threads    문의함 목록
GET  /api/member?a=host_thread&id=N   대화 내용 (읽음 처리)
POST /api/member?a=host_reply      {thread_id, body}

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
import threading
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

import psycopg

COOKIE = "tc202m"
HOST_COOKIE = "tc202h"
HOST_DEMO_EMAIL = "host-demo@theclass202.example"
ITER = 210_000
DEMO_EMAIL = "demo@theclass202.example"
SLOTS = ("10:30", "11:00", "14:00", "16:30", "19:00")   # 사이트 회차 시간 (원본 데이터와 같음)
CATEGORIES = ("베이킹_디저트", "공예_DIY", "쿠킹_음료", "플라워_가드닝", "드로잉_미술", "뷰티_퍼스널컬러", "음악_댄스", "액티비티_스포츠")
WD_KO = "월화수목금토일"
OPEN_DAYS = 60   # 오늘부터 60일 안의 회차만 열 수 있다
CLOSE_HOURS = 24  # 수업 시작 24시간 전까지 최소 인원이 안 차면 자동 폐강(인원 미달)
_AUTO_AT = 0.0    # 자동 폐강 확인을 마지막으로 돌린 시각 (함수 인스턴스마다 1분에 한 번)
_AUTO_LOCK = threading.Lock()   # 동시에 들어온 요청은 확인이 끝날 때까지 기다린다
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


def _now():
    return dt.datetime.utcnow() + dt.timedelta(hours=9)  # 한국 시각 (시간대 정보 없음, DB 의 date+time 과 비교)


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
                          case when o.status = '예약확정' and s.cancelled_at is not null then '취소' else o.status end,
                          o.rating, false, null, o.order_date, false, case when o.status = '예약확정' and s.cancelled_at is not null then s.status end, s.cancel_reason
                   from orders o left join order_sessions os using (order_id) left join sessions s on s.session_id = os.session_id
                   where o.member_id = %s
                   union all
                   select 'site', b.booking_id, b.class_id, b.class_date, to_char(b.start_time, 'HH24:MI'), b.headcount, b.paid_amount,
                          b.status, null, b.date_changed, b.coupon_id, b.created_at::date, b.free_change_used,
                          case b.cancel_reason when '호스트취소' then '폐강_호스트사정' when '인원미달폐강' then '폐강_인원미달' end, s.cancel_reason
                   from site_bookings b left join sessions s on s.session_id = b.session_id where b.member_id = %s
                   order by 4 desc, 2 desc""", (mid, mid))
    rows, risk = cur.fetchall(), _risk(cur, mid)
    return {"today": _today().isoformat(), "items": [
        {"kind": r[0], "no": r[1], "class_id": r[2], "date": r[3].isoformat(), "time": r[4], "ppl": r[5], "amt": r[6],
         "status": r[7], "rating": float(r[8]) if r[8] is not None else None, "moved": r[9], "coupon": r[10],
         "ordered": r[11].isoformat(), "free_used": r[12], "risk": risk.get(r[1]), "host_cx": r[13] == "폐강_호스트사정", "min_cx": r[13] == "폐강_인원미달",
         "cx_reason": r[14] if r[13] == "폐강_호스트사정" else None}
        for r in rows]}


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
    cur.execute("""select s.session_id, s.status, s.capacity - s.booked, c.price_per_person, s.booked, s.min_size from sessions s join classes c using (class_id)
                   where s.class_id = %s and s.class_date = %s and s.start_time = %s""", (class_id, d, t))
    r = cur.fetchone()
    if not r or r[1] != "모집중":
        raise Fail(400, "신청할 수 없는 회차예요")
    cur.execute("""select coalesce(sum(headcount), 0) from site_bookings where class_id = %s and class_date = %s and start_time = %s
                   and status = '예약확정' and booking_id is distinct from %s""", (class_id, d, t, exclude))
    site = cur.fetchone()[0]
    if r[2] - site < ppl:
        raise Fail(409, "남은 자리가 부족해요")
    if dt.datetime.combine(d, t) <= _now() + dt.timedelta(hours=CLOSE_HOURS) and r[4] + site + ppl < r[5]:
        raise Fail(409, f"수업 {CLOSE_HOURS}시간 전까지 최소 인원({r[5]}명)이 모이지 않아 폐강되는 회차예요. 다른 회차를 골라 주세요")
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
    # 같은 클래스·같은 날 대기 신청은 예약으로 바뀐 것으로 정리
    cur.execute("""update site_waitlist set status = '예약전환', closed_at = now()
                   where member_id = %s and class_id = %s and class_date = %s and status = '대기'""", (mid, class_id, d))
    return {"booking_id": no, "paid_amount": paid, "coupon_id": coupon}


def _int(b, k, lo, hi, msg, default=None):
    try:
        v = int(b.get(k, default))
    except (TypeError, ValueError):
        raise Fail(400, msg)
    if not lo <= v <= hi:
        raise Fail(400, msg)
    return v


def waitlist(cur, mid, b):
    class_id = str(b.get("class_id", ""))[:20]
    ppl = _int(b, "headcount", 1, 6, "인원은 1~6명이에요", 1)
    try:
        d, t = dt.date.fromisoformat(str(b.get("class_date"))), dt.time.fromisoformat(str(b.get("time")))
    except ValueError:
        raise Fail(400, "회차 날짜·시간을 확인해 주세요")
    cur.execute("""select s.session_id, s.status, s.capacity - s.booked - coalesce((select sum(headcount) from site_bookings x
                     where x.class_id = s.class_id and x.class_date = s.class_date and x.start_time = s.start_time and x.status = '예약확정'), 0)
                   from sessions s where s.class_id = %s and s.class_date = %s and s.start_time = %s""", (class_id, d, t))
    r = cur.fetchone()
    if not r or r[1] != "모집중" or d < _today():
        raise Fail(400, "대기 신청할 수 없는 회차예요")
    if r[2] >= ppl:
        raise Fail(409, "아직 자리가 있어요. 바로 신청해 주세요")
    cur.execute("select 1 from site_bookings where member_id = %s and session_id = %s and status = '예약확정'", (mid, r[0]))
    if cur.fetchone():
        raise Fail(409, "이미 신청한 회차예요")
    cur.execute("""insert into site_waitlist (member_id, class_id, session_id, class_date, start_time, headcount)
                   values (%s,%s,%s,%s,%s,%s) on conflict do nothing returning waitlist_id""", (mid, class_id, r[0], d, t, ppl))
    w = cur.fetchone()
    if not w:
        raise Fail(409, "이미 대기 신청한 회차예요")
    return {"waitlist_id": w[0]}


def waitlist_cancel(cur, mid, b):
    cur.execute("""update site_waitlist set status = '취소', closed_at = now() where waitlist_id = %s and member_id = %s and status = '대기'
                   returning waitlist_id""", (_int(b, "waitlist_id", 1, 10**12, "대기 신청을 찾을 수 없어요"), mid))
    if not cur.fetchone():
        raise Fail(404, "대기 신청을 찾을 수 없어요")
    return {"ok": True}


def alerts(cur, mid):
    al = _rows(cur, """select a.alert_id id, a.kind, a.class_id, a.class_date d, to_char(a.start_time, 'HH24:MI') t, a.title, a.body, a.created_at::date sent,
                  h.studio_name studio, s.status = '모집중' and s.class_date >= %s open
               from member_alerts a left join hosts h using (host_id) left join sessions s using (session_id)
               where a.member_id = %s order by a.created_at desc limit 30""", (_today(), mid))
    cur.execute("update member_alerts set read_at = now() where member_id = %s and read_at is null", (mid,))
    waits = _rows(cur, """select w.waitlist_id id, w.class_id, w.class_date d, to_char(w.start_time, 'HH24:MI') t, w.headcount ppl, w.created_at::date since, w.notified_at is not null notified
               from site_waitlist w where w.member_id = %s and w.status = '대기' and w.class_date >= %s order by w.class_date, w.start_time""", (mid, _today()))
    cur.execute("select count(*), coalesce(sum(member_unread), 0) from class_threads where member_id = %s and member_unread > 0", (mid,))
    t, n = cur.fetchone()
    return {"alerts": al, "waits": waits, "unread_threads": t, "unread_msgs": int(n)}


def live(cur):
    """호스트가 사이트에서 만든 클래스·회차. 사이트 목록(site_data.js)은 원본 데이터라서 여기서 더한다"""
    today = _today()
    classes = _rows(cur, """select c.class_id, c.class_name, c.category, c.region, c.price_per_person price, c.capacity, c.min_size, c.duration_min,
               c.host_id, c.host_type, c.sido, c.sigungu, c.address, c.lat, c.lng from classes c where c.source = '호스트개설' order by c.class_id""", ())
    sess = _rows(cur, """select class_id, class_date d, to_char(start_time, 'HH24:MI') t, booked, waitlist wl, min_size mn, capacity cap
               from sessions where source = '호스트개설' and status = '모집중' and class_date >= %s order by class_date, start_time""", (today,))
    gone = _rows(cur, """select class_id, class_date d, to_char(start_time, 'HH24:MI') t from sessions
               where source = '원본' and cancelled_at is not null and class_date >= %s""", (today,))
    closed = [x["class_id"] for x in _rows(cur, "select class_id from classes where status = '운영종료'", ())]
    return {"classes": [c for c in classes if c["class_id"] not in closed], "sessions": sess, "gone": gone, "closed": closed}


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
                      s.booked + coalesce(x.n, 0) booked, coalesce(x.n, 0) site, s.waitlist + coalesce(w.n, 0) wl, coalesce(w.n, 0) swl,
                      s.waitlist owl, s.source
               from sessions s join classes c using (class_id)
               left join (select class_id, class_date, start_time, sum(headcount) n from site_bookings where status = '예약확정' group by 1, 2, 3) x
                 on x.class_id = s.class_id and x.class_date = s.class_date and x.start_time = s.start_time
               left join (select session_id, sum(headcount) n from site_waitlist where status = '대기' group by 1) w on w.session_id = s.session_id
               where c.host_id = %s and s.status = '모집중' and s.class_date >= %s {extra} order by s.class_date, s.start_time"""


def _host_head(cur, hid):
    h = _rows(cur, "select host_id, studio_name, owner_name, host_type, main_category, main_region from hosts where host_id = %s", (hid,))[0]
    cur.execute("select count(*) from class_threads where host_id = %s and host_unread > 0", (hid,))
    h["unread"] = cur.fetchone()[0]
    return h


def host_classes(cur, hid):
    today = _today()
    rows = _rows(cur, """select c.class_id, c.class_name, c.category, c.price_per_person price, c.capacity, c.min_size, c.duration_min, c.source, c.status, c.closed_at,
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
    rows.sort(key=lambda c: (c["status"] == "운영종료", -c["open"], c["class_id"]))
    return {"today": today.isoformat(), "host": _host_head(cur, hid), "classes": rows}


def host_class(cur, hid, class_id):
    today = _today()
    info = _rows(cur, """select class_id, class_name, category, price_per_person price, capacity, min_size, duration_min, sido, sigungu, address, status, closed_at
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
    waiters = collections.defaultdict(list)
    for w in _rows(cur, """select w.session_id, w.member_id, m.name, m.phone, w.headcount ppl, w.created_at::date since, w.notified_at is not null notified
               from site_waitlist w join members m using (member_id) where w.class_id = %s and w.status = '대기' and w.class_date >= %s
               order by w.created_at""", (class_id, today)):
        waiters[w["session_id"]].append(w)
    cur.execute("select member_id, session_id from member_alerts where class_id = %s and kind = '새회차_대기안내'", (class_id,))
    sent = set(cur.fetchall())
    for s in sessions:
        s["people"] = by.get(s["session_id"], [])
        s["waiters"] = [{"name": _mask_name(w["name"]), "phone": _mask_phone(w["phone"]), "ppl": w["ppl"], "since": w["since"], "notified": w["notified"]}
                        for w in waiters.get(s["session_id"], [])]
        # 같은 날 다른 회차에서 기다리는 사이트 회원 중 이 회차 안내를 아직 못 받은 사람
        same_day = [w for o in sessions if o["d"] == s["d"] and o["session_id"] != s["session_id"] for w in waiters.get(o["session_id"], [])]
        s["notify_n"] = len({w["member_id"] for w in same_day if (w["member_id"], s["session_id"]) not in sent}) if s["booked"] < s["cap"] else 0
        s["notified_n"] = len({w["member_id"] for w in same_day if (w["member_id"], s["session_id"]) in sent})
        s["owl_day"] = sum(o["owl"] for o in sessions if o["d"] == s["d"] and o["session_id"] != s["session_id"])
    recent = _rows(cur, """select s.class_date d, to_char(s.start_time, 'HH24:MI') t, s.status, s.booked, s.capacity cap, s.attended, s.no_show, s.cancelled,
                   s.cancelled_at is not null and s.status = '폐강_호스트사정' host_cx, s.cancelled_at is not null and s.status = '폐강_인원미달' auto_cx, s.cancel_reason reason
            from sessions s where s.class_id = %s and ((s.status <> '모집중' and s.class_date < %s) or s.cancelled_at is not null)
            order by s.cancelled_at is not null desc, s.class_date desc, s.start_time desc limit 10""", (class_id, today))
    busy = _rows(cur, """select s.class_id, c.class_name n, s.class_date d, to_char(s.start_time, 'HH24:MI') t, c.duration_min dur
               from sessions s join classes c using (class_id)
               where c.host_id = %s and s.class_date between %s and %s and s.status not like '폐강%%'""",
                 (hid, today, today + dt.timedelta(days=OPEN_DAYS)))
    return {"today": today.isoformat(), "host": _host_head(cur, hid), "cls": info[0], "sessions": sessions, "recent": recent,
            "slots": SLOTS, "open_days": OPEN_DAYS, "busy": busy}


def _own_class(cur, hid, class_id):
    cur.execute("select class_id, capacity, min_size, class_name, status from classes where class_id = %s and host_id = %s", (class_id, hid))
    r = cur.fetchone()
    if not r:
        raise Fail(404, "내 클래스가 아니거나 없는 클래스예요")
    if r[4] == "운영종료":
        raise Fail(400, "운영을 종료한 클래스예요")
    return r[:4]


def _clean_name(n):
    return re.sub(r"^\[[^\]]+\]\s*|\s*#\d+$", "", n or "")


def _reason(b):
    return re.sub(r"\s+", " ", str(b.get("reason", "") or "")).strip()[:100]


def _cancel_session(cur, hid, sid, reason, auto=False):
    """회차 1개 폐강: 회차 상태 변경 → 사이트 예약 취소(전액 환불) → 신청자·대기자에게 알림. 신청자 수를 돌려준다
    auto=False: 호스트가 취소 (폐강_호스트사정) / auto=True: 24시간 전 최소 인원 미달 자동 폐강 (폐강_인원미달)"""
    cur.execute("""select s.class_id, s.class_date, s.start_time, s.status, c.class_name, h.studio_name, c.host_id from sessions s
                   join classes c using (class_id) join hosts h on h.host_id = c.host_id
                   where s.session_id = %s and (%s::text is null or c.host_id = %s) for update of s""", (sid, hid, hid))
    r = cur.fetchone()
    if not r:
        raise Fail(404, "내 회차가 아니거나 없는 회차예요")
    class_id, d, t, status, cname, studio, hid = r
    if status != "모집중" or d < _today():
        raise Fail(400, "모집 중인 회차만 취소할 수 있어요")
    cur.execute("""update sessions set status = %s, cancelled_at = now(), cancel_reason = %s where session_id = %s""",
                ("폐강_인원미달" if auto else "폐강_호스트사정", reason or None, sid))
    cur.execute("""update site_bookings set status = '취소', cancel_reason = %s, cancelled_at = now(), updated_at = now()
                   where session_id = %s and status = '예약확정' returning member_id, paid_amount""", ("인원미달폐강" if auto else "호스트취소", sid))
    paid = collections.Counter()
    for m, amt in cur.fetchall():
        paid[m] += amt
    cur.execute("""select o.member_id, sum(o.paid_amount) from order_sessions os join orders o using (order_id)
                   where os.session_id = %s and o.status = '예약확정' group by 1""", (sid,))
    for m, amt in cur.fetchall():
        paid[m] += amt
    cur.execute("""update site_waitlist set status = '취소', closed_at = now() where session_id = %s and status = '대기' returning member_id""", (sid,))
    waiters = {x[0] for x in cur.fetchall()} - set(paid)
    day, hm, cn = f"{d.month}/{d.day}({'월화수목금토일'[d.weekday()]})", t.strftime("%H:%M"), _clean_name(cname)
    why = f" 사유: {reason}." if reason and not auto else ""
    if auto:
        kind, title = "인원미달폐강", "최소 인원이 모이지 않아 회차가 폐강됐습니다"
        rows = [(m, f"{cn} {day} {hm} 회차가 수업 {CLOSE_HOURS}시간 전까지 최소 인원이 모이지 않아 폐강됐어요. 결제하신 {amt:,}원은 전액 환불돼요. 다른 회차를 골라 보세요.") for m, amt in paid.items()]
        rows += [(m, f"대기 신청하신 {cn} {day} {hm} 회차가 최소 인원 미달로 폐강됐어요. 다른 회차를 확인해 보세요.") for m in waiters]
    else:
        kind, title = "회차취소", "호스트가 해당 회차를 취소했습니다"
        rows = [(m, f"{studio}에서 {cn} {day} {hm} 회차를 취소했어요.{why} 결제하신 {amt:,}원은 전액 환불돼요. 다른 회차를 고르거나 호스트에게 문의할 수 있어요.") for m, amt in paid.items()]
        rows += [(m, f"{studio}에서 대기 신청하신 {cn} {day} {hm} 회차를 취소했어요.{why} 다른 회차를 확인해 보세요.") for m in waiters]
    for m, body in rows:
        cur.execute("""insert into member_alerts (member_id, kind, host_id, class_id, session_id, class_date, start_time, title, body)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict do nothing""",
                    (m, kind, hid, class_id, sid, d, t, title, body))
    return {"people": len(paid), "waiters": len(waiters)}


def auto_close(cur):
    """수업 시작 24시간 전이 됐는데 최소 인원이 안 찬 모집 중 회차를 폐강한다 (오늘 이후 회차만).
    따로 예약 작업(cron) 없이, API 요청이 들어올 때 1분에 한 번씩 확인한다"""
    cur.execute("""select s.session_id from sessions s
                   left join (select class_id, class_date, start_time, sum(headcount) n from site_bookings where status = '예약확정' group by 1, 2, 3) x
                     on x.class_id = s.class_id and x.class_date = s.class_date and x.start_time = s.start_time
                   where s.status = '모집중' and s.class_date >= %s and s.class_date + s.start_time <= %s
                     and s.booked + coalesce(x.n, 0) < s.min_size
                   order by s.class_date, s.start_time for update of s skip locked""", (_today(), _now() + dt.timedelta(hours=CLOSE_HOURS)))
    n = 0
    for (sid,) in cur.fetchall():
        _cancel_session(cur, None, sid, f"최소 인원 미달 (수업 {CLOSE_HOURS}시간 전 자동 폐강)", auto=True)
        n += 1
    return n


def host_cancel_session(cur, hid, b):
    out = _cancel_session(cur, hid, str(b.get("session_id", ""))[:40], _reason(b))
    return {"sessions": 1, **out}


def host_cancel_class(cur, hid, b):
    class_id = _own_class(cur, hid, str(b.get("class_id", ""))[:20])[0]
    reason = _reason(b)
    cur.execute("select session_id from sessions where class_id = %s and status = '모집중' and class_date >= %s", (class_id, _today()))
    total = collections.Counter()
    for (sid,) in cur.fetchall():
        total.update(_cancel_session(cur, hid, sid, reason or "클래스 운영 종료"))
        total["sessions"] += 1
    cur.execute("update classes set status = '운영종료', closed_at = now() where class_id = %s", (class_id,))
    return {"sessions": total["sessions"], "people": total["people"], "waiters": total["waiters"]}


# ---------------- 문의·대화 ----------------
def _body(b):
    s = str(b.get("body", "") or "").strip()
    if not s:
        raise Fail(400, "메시지를 입력해 주세요")
    if len(s) > 1000:
        raise Fail(400, "메시지는 1,000자까지 보낼 수 있어요")
    return s


def threads(cur, mid):
    return {"threads": _rows(cur, """select t.thread_id id, t.class_id, c.class_name, h.studio_name studio, t.last_at, t.last_from, t.member_unread unread,
               (select body from class_messages x where x.thread_id = t.thread_id order by msg_id desc limit 1) last
            from class_threads t join classes c using (class_id) join hosts h on h.host_id = t.host_id
            where t.member_id = %s order by t.last_at desc""", (mid,))}


def thread(cur, mid, class_id):
    info = _rows(cur, """select c.class_id, c.class_name, c.status, h.studio_name studio, h.owner_name owner, h.response_hours
                         from classes c join hosts h on h.host_id = c.host_id where c.class_id = %s""", (class_id,))
    if not info:
        raise Fail(404, "없는 클래스예요")
    cur.execute("update class_threads set member_unread = 0 where member_id = %s and class_id = %s returning thread_id", (mid, class_id))
    t = cur.fetchone()
    msgs = _rows(cur, "select msg_id id, sender, body, created_at at from class_messages where thread_id = %s order by msg_id", (t[0],)) if t else []
    return {"cls": info[0], "thread_id": t[0] if t else None, "msgs": msgs}


def send(cur, mid, b):
    class_id, body = str(b.get("class_id", ""))[:20], _body(b)
    cur.execute("select host_id, status from classes where class_id = %s", (class_id,))
    r = cur.fetchone()
    if not r:
        raise Fail(404, "없는 클래스예요")
    cur.execute("""insert into class_threads (member_id, host_id, class_id) values (%s, %s, %s)
                   on conflict (member_id, class_id) do update set member_id = excluded.member_id returning thread_id""", (mid, r[0], class_id))
    tid = cur.fetchone()[0]
    cur.execute("select count(*) from class_messages where thread_id = %s and sender = 'member' and created_at > now() - interval '1 minute'", (tid,))
    if cur.fetchone()[0] >= 10:
        raise Fail(429, "메시지를 너무 빨리 보내고 있어요. 잠시 후 다시 보내 주세요")
    cur.execute("insert into class_messages (thread_id, sender, body) values (%s, 'member', %s)", (tid, body))
    cur.execute("update class_threads set last_at = now(), last_from = 'member', host_unread = host_unread + 1 where thread_id = %s", (tid,))
    return {"thread_id": tid}


def host_threads(cur, hid):
    rows = _rows(cur, """select t.thread_id id, t.class_id, c.class_name, m.name, t.last_at, t.last_from, t.host_unread unread,
               (select body from class_messages x where x.thread_id = t.thread_id order by msg_id desc limit 1) last
            from class_threads t join classes c using (class_id) join members m using (member_id)
            where t.host_id = %s order by t.host_unread > 0 desc, t.last_at desc""", (hid,))
    for x in rows:
        x["name"] = _mask_name(x["name"])
    return {"host": _host_head(cur, hid), "threads": rows}


def host_thread(cur, hid, tid):
    info = _rows(cur, """select t.thread_id id, t.class_id, c.class_name, t.member_id, m.name, m.gender, m.age_group age
               from class_threads t join classes c using (class_id) join members m using (member_id)
               where t.thread_id = %s and t.host_id = %s""", (tid, hid))
    if not info:
        raise Fail(404, "내 문의가 아니거나 없는 문의예요")
    t = info[0]
    cur.execute("update class_threads set host_unread = 0 where thread_id = %s", (tid,))
    # 이 회원의 이 클래스 예약 (다가오는 것)
    bk = _rows(cur, """select b.class_date d, to_char(b.start_time, 'HH24:MI') t, b.headcount ppl, '사이트' src from site_bookings b
                       where b.member_id = %s and b.class_id = %s and b.status = '예약확정' and b.class_date >= %s
                       union all
                       select o.class_date, to_char(s.start_time, 'HH24:MI'), o.headcount, '원본' from orders o
                         join order_sessions os using (order_id) join sessions s on s.session_id = os.session_id
                       where o.member_id = %s and o.class_id = %s and o.status = '예약확정' and o.class_date >= %s and s.cancelled_at is null
                       order by 1""", (t["member_id"], t["class_id"], _today(), t["member_id"], t["class_id"], _today()))
    cur.execute("select count(*) from orders where member_id = %s and class_id = %s and status = '수강완료'", (t["member_id"], t["class_id"]))
    done = cur.fetchone()[0]
    msgs = _rows(cur, "select msg_id id, sender, body, created_at at from class_messages where thread_id = %s order by msg_id", (tid,))
    return {"host": _host_head(cur, hid), "thread": {"id": tid, "class_id": t["class_id"], "class_name": t["class_name"], "name": _mask_name(t["name"]),
            "gender": t["gender"], "age": t["age"], "bookings": bk, "done": done}, "msgs": msgs}


def host_reply(cur, hid, b):
    tid, body = _int(b, "thread_id", 1, 10**12, "문의를 찾을 수 없어요"), _body(b)
    cur.execute("select 1 from class_threads where thread_id = %s and host_id = %s", (tid, hid))
    if not cur.fetchone():
        raise Fail(404, "내 문의가 아니거나 없는 문의예요")
    cur.execute("insert into class_messages (thread_id, sender, body) values (%s, 'host', %s)", (tid, body))
    cur.execute("update class_threads set last_at = now(), last_from = 'host', member_unread = member_unread + 1 where thread_id = %s", (tid,))
    return {"ok": True}


def host_new_class(cur, hid, b):
    name = re.sub(r"\s+", " ", str(b.get("name", ""))).strip()
    if not 2 <= len(name) <= 30 or re.search(r"[<>\[\]#]", name):
        raise Fail(400, "클래스 이름은 2~30자로 적어 주세요 (<, >, [, ], # 제외)")
    cat = str(b.get("category", ""))
    if cat not in CATEGORIES:
        raise Fail(400, "카테고리를 골라 주세요")
    price = _int(b, "price", 10_000, 500_000, "1인 가격은 10,000원 ~ 500,000원이에요")
    if price % 1000:
        raise Fail(400, "가격은 1,000원 단위로 적어 주세요")
    cap = _int(b, "capacity", 2, 20, "정원은 2~20명이에요")
    mn = _int(b, "min_size", 1, cap, "최소 인원은 1명 이상, 정원 이하예요")
    dur = _int(b, "duration", 30, 360, "소요 시간은 30~360분이에요")
    # 장소·지역은 이 호스트의 기존 공방(가장 최근 클래스)과 같게
    cur.execute("""select region, host_type, host_response_hours, sido, sigungu, address, lat, lng, class_name from classes
                   where host_id = %s order by onboard_date desc, class_id desc limit 1""", (hid,))
    base = cur.fetchone()
    if not base:
        raise Fail(400, "공방 주소가 없어 클래스를 만들 수 없어요")
    label = (re.match(r"\[[^\]]+\]", base[8]) or [""])[0]
    cur.execute("select nextval('class_seq')")
    n = cur.fetchone()[0]
    cid = f"CLS-{n:03d}"
    cur.execute("""insert into classes (class_id, class_name, category, region, price_per_person, capacity, min_size, duration_min, host_id, host_type,
                     host_response_hours, onboard_date, status, sido, sigungu, address, lat, lng, source, created_at)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'운영중',%s,%s,%s,%s,%s,'호스트개설',now())""",
                (cid, f"{label} {name} #{n:03d}".strip(), cat, base[0], price, cap, mn, dur, hid, base[1], base[2], _today(), *base[3:8]))
    return {"class_id": cid}


def host_new_session(cur, hid, b):
    class_id, cap0, mn0, _ = _own_class(cur, hid, str(b.get("class_id", ""))[:20])
    try:
        d = dt.date.fromisoformat(str(b.get("date")))
    except ValueError:
        raise Fail(400, "날짜를 골라 주세요")
    today = _today()
    if not today <= d <= today + dt.timedelta(days=OPEN_DAYS):
        raise Fail(400, f"오늘부터 {OPEN_DAYS}일 안의 날짜만 열 수 있어요")
    t = str(b.get("time", ""))
    if t not in SLOTS:
        raise Fail(400, "시간을 골라 주세요")
    cap = _int(b, "capacity", 2, 20, "정원은 2~20명이에요", cap0)
    mn = _int(b, "min_size", 1, cap, "최소 인원은 1명 이상, 정원 이하예요", min(mn0, cap))
    cur.execute("select 1 from sessions where class_id = %s and class_date = %s and start_time = %s", (class_id, d, t))
    if cur.fetchone():
        raise Fail(409, "그 날짜·시간에는 이미 이 클래스 회차가 있어요")
    # 같은 호스트(같은 공방)의 다른 회차와 수업 시간이 겹치면 열 수 없다. 폐강된 회차는 빼고 센다
    cur.execute("select duration_min from classes where class_id = %s", (class_id,))
    dur = cur.fetchone()[0]
    start = dt.datetime.combine(d, dt.time.fromisoformat(t))
    cur.execute("""select c.class_name, s.start_time, c.duration_min from sessions s join classes c using (class_id)
                   where c.host_id = %s and s.class_date = %s and s.status not like '폐강%%'
                     and s.start_time < %s and s.start_time + make_interval(mins => c.duration_min) > %s
                   order by s.start_time limit 1""", (hid, d, (start + dt.timedelta(minutes=dur)).time(), start.time()))
    hit = cur.fetchone()
    if hit:
        end = (dt.datetime.combine(d, hit[1]) + dt.timedelta(minutes=hit[2])).strftime("%H:%M")
        name = re.sub(r"^\[[^\]]+\]\s*|\s*#\d+$", "", hit[0])
        raise Fail(409, f"그 시간에는 이미 '{name}' 회차({hit[1]:%H:%M}~{end})가 있어서 열 수 없어요")
    cur.execute("select count(*) from sessions where class_id = %s and class_date = %s", (class_id, d))
    sid = f"SES-{class_id[4:]}-{d:%y%m%d}-H{cur.fetchone()[0] + 1}"
    cur.execute("""insert into sessions (session_id, class_id, class_date, weekday, start_time, capacity, min_size, booked, cancelled, no_show, attended,
                     waitlist, status, host_id, source, created_at) values (%s,%s,%s,%s,%s,%s,%s,0,0,0,0,0,'모집중',%s,'호스트개설',now())""",
                (sid, class_id, d, WD_KO[d.weekday()], t, cap, mn, hid))
    cur.execute("""select count(distinct member_id) from site_waitlist where class_id = %s and class_date = %s and status = '대기'""", (class_id, d))
    waiters = cur.fetchone()[0]
    cur.execute("select coalesce(sum(waitlist), 0) from sessions where class_id = %s and class_date = %s and session_id <> %s", (class_id, d, sid))
    return {"session_id": sid, "date": d.isoformat(), "time": t, "waiters": waiters, "orig_waitlist": int(cur.fetchone()[0])}


def host_notify(cur, hid, b):
    sid = str(b.get("session_id", ""))[:40]
    cur.execute("""select s.class_id, s.class_date, s.start_time, s.status, s.capacity - s.booked, c.class_name, h.studio_name
                   from sessions s join classes c using (class_id) join hosts h on h.host_id = c.host_id where s.session_id = %s and c.host_id = %s""", (sid, hid))
    r = cur.fetchone()
    if not r:
        raise Fail(404, "내 회차가 아니거나 없는 회차예요")
    class_id, d, t, status, left, cname, studio = r
    if status != "모집중" or d < _today():
        raise Fail(400, "모집 중인 회차만 안내할 수 있어요")
    cname = re.sub(r"^\[[^\]]+\]\s*|\s*#\d+$", "", cname)
    hm = t.strftime("%H:%M")
    day = f"{d.month}/{d.day}({'월화수목금토일'[d.weekday()]})"
    cur.execute("""insert into member_alerts (member_id, kind, host_id, class_id, session_id, class_date, start_time, title, body)
                   select distinct w.member_id, '새회차_대기안내', %s, %s, %s, %s, %s, %s, %s
                   from site_waitlist w where w.class_id = %s and w.class_date = %s and w.session_id <> %s and w.status = '대기'
                   on conflict do nothing returning member_id""",
                (hid, class_id, sid, d, t, f"대기 중이던 클래스에 {day} {hm} 회차가 열렸어요",
                 f"{studio}에서 보낸 안내예요. 대기하시던 {cname} 수업이 같은 날 {hm}에 새로 열렸어요. 남은 자리 {left}자리, 먼저 신청하는 순서대로 마감돼요.",
                 class_id, d, sid))
    got = [x[0] for x in cur.fetchall()]
    if got:
        cur.execute("""update site_waitlist set notified_at = now() where class_id = %s and class_date = %s and status = '대기'
                       and member_id = any(%s)""", (class_id, d, got))
    return {"sent": len(got)}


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
            "host": {**host, "unread": _host_head(cur, hid)["unread"]}, "inbox": [{**x, "name": _mask_name(x["name"])} for x in _rows(cur, """select t.thread_id id, t.class_id, c.class_name, m.name,
                 (select body from class_messages x where x.thread_id = t.thread_id order by msg_id desc limit 1) last, t.last_at, t.host_unread
               from class_threads t join classes c using (class_id) join members m using (member_id)
               where t.host_id = %s and t.host_unread > 0 order by t.last_at desc limit 3""", (hid,))], "classes": classes, "kpi": kpi, "bench": bench, "monthly": monthly, "per_class": per_class,
            "upcoming": upcoming, "reviews": reviews, "rdist": rdist, "cs": cs, "reasons": reasons, "mix": mix}


# ---------------- 요청 처리 ----------------
def _json(status, obj, extra=()):
    return status, [("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store"), *extra], \
        json.dumps(obj, ensure_ascii=False).encode()


def _maybe_auto_close():
    global _AUTO_AT
    with _AUTO_LOCK:
        if time.time() - _AUTO_AT < 60:
            return
        _AUTO_AT = time.time()
        _auto_close_once()


def _auto_close_once():
    try:
        with _connect() as conn, conn.cursor() as cur:
            n = auto_close(cur)
            conn.commit()
        if n:
            print("auto close", n)
    except Exception as e:  # 접속 정보는 로그에 남기지 않는다
        print("auto close error", type(e).__name__, str(e)[:200].split("@")[-1])


def handle(method, path, headers, body):
    a = parse_qs(urlparse(path).query).get("a", [""])[0]
    if a not in ("logout", "host_logout"):
        _maybe_auto_close()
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
    host_get = {"host_dash", "host_classes", "host_class", "host_threads", "host_thread"}
    host_post = {"host_login", "host_demo", "host_new_class", "host_new_session", "host_notify", "host_cancel_session", "host_cancel_class", "host_reply"}
    if a in host_get | host_post:
        if (a in host_post) != (method == "POST"):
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
                if a == "host_threads":
                    return _json(200, host_threads(cur, hid))
                if a == "host_thread":
                    out = host_thread(cur, hid, _int({"v": qs.get("id", [""])[0]}, "v", 1, 10**12, "문의를 찾을 수 없어요"))
                    conn.commit()
                    return _json(200, out)
                if a in host_post - {"host_login", "host_demo"}:
                    out = {"host_new_class": host_new_class, "host_new_session": host_new_session, "host_notify": host_notify,
                           "host_cancel_session": host_cancel_session, "host_cancel_class": host_cancel_class, "host_reply": host_reply}[a](cur, hid, b)
                    conn.commit()
                    return _json(200, out)
                hid = host_login(cur, b, demo=(a == "host_demo"))
                conn.commit()
                return _json(200, {"host_id": hid}, [("Set-Cookie", f"{HOST_COOKIE}={_sign(hid, 1, 'host|')}; {flags}; Max-Age=86400")])
        except Fail as e:
            extra = [("Set-Cookie", f"{HOST_COOKIE}=; {flags}; Max-Age=0")] if e.status == 401 and a not in ("host_login", "host_demo") else []
            return _json(e.status, {"error": e.msg}, extra)
        except Exception as e:  # 접속 정보·입력값은 로그에 남기지 않는다
            print("host api error", a, type(e).__name__, str(e)[:200].split("@")[-1])
            return _json(502, {"error": "잠시 후 다시 시도해 주세요"})
    need_post = {"signup", "login", "demo", "book", "move", "cancel", "waitlist", "waitlist_cancel", "send"}
    if (a in need_post) != (method == "POST") or a not in need_post | {"me", "history", "taken", "alerts", "live", "threads", "thread"}:
        return _json(400, {"error": "알 수 없는 요청이에요"})
    mid = _who(headers.get("cookie"))
    if a not in {"signup", "login", "demo", "taken", "live"} and not mid:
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
                   "book": lambda: book(cur, mid, b), "move": lambda: move(cur, mid, b), "cancel": lambda: cancel(cur, mid, b),
                   "waitlist": lambda: waitlist(cur, mid, b), "waitlist_cancel": lambda: waitlist_cancel(cur, mid, b),
                   "alerts": lambda: alerts(cur, mid), "live": lambda: live(cur), "threads": lambda: threads(cur, mid),
                   "thread": lambda: thread(cur, mid, parse_qs(urlparse(path).query).get("class_id", [""])[0][:20]), "send": lambda: send(cur, mid, b)}[a]()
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
