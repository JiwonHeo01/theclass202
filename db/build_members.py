"""원본 주문(orders)에서 회원을 뽑아 members 표를 채운다.

사용법 (theclass202 폴더에서):
  python db/build_members.py --dry-run   # DB에 쓰지 않고 만든 회원 몇 명만 보여 주기
  python db/build_members.py             # members.sql 실행 후 원본추출 회원 넣기/갱신

원본에 있는 값: 회원ID, 성별, 연령대, 첫 주문일, 유입채널, 디바이스, 지역
만든 값(가상): 이름, 생년월일, 연락처, 이메일, 가입일, 마케팅 수신 동의
  - 같은 회원은 언제 다시 돌려도 같은 값이 나온다 (회원ID로 난수 시드).
  - 이메일은 example.com(예시 전용 도메인), 연락처는 실제로 배정되지 않는 010-0xxx 번호대를 쓴다.
사이트에서 가입한 회원(source='사이트가입')과 사이트 예약은 건드리지 않는다.
"""
import collections, datetime as dt, io, random, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from load import connect, HERE  # noqa: E402

REF = dt.date(2026, 12, 16)  # 나이 기준일
DEMO_EMAIL = "demo@theclass202.example"

SUR = ("김 21|이 14|박 8|최 5|정 4|강 2.3|조 2.1|윤 2|장 2|임 1.6|한 1.5|오 1.4|서 1.4|신 1.4|권 1.3|황 1.2|안 1.2|송 1.2|"
       "류 1|전 1|홍 1|고 .9|문 .9|양 .9|손 .9|배 .8|백 .7|허 .6|유 .6|남 .5|심 .5|노 .5")
SUR_N, SUR_W = zip(*[(a, float(b)) for a, b in (x.split() for x in SUR.split("|"))])
GIVEN = {
    ("여성", 0): "서연 서윤 지우 하은 민서 지민 수빈 예린 채원 지아 하린 유진 다은 윤서 소율 예은 수아 지원 서현 민지 나연 가은 채은 지현",
    ("여성", 1): "지영 수진 현정 은지 혜진 미영 지은 선영 은영 주연 소영 민정 지혜 수정 보람 유리 정민 혜원 다혜 아름",
    ("여성", 2): "미숙 영희 정희 경희 순영 미경 은숙 혜숙 정숙 영미 미정 경숙 현숙 명숙",
    ("남성", 0): "민준 서준 도윤 예준 시우 하준 지호 주원 지훈 준서 건우 현우 우진 선우 민재 승현 태윤 동현 성민 재원",
    ("남성", 1): "성호 준혁 동욱 상훈 재현 영진 민수 정훈 성진 현수 승우 태호 진우 대현 형준 경민 준영",
    ("남성", 2): "영수 정호 성수 상철 영호 광수 동수 재민 병철 정남 종훈 기현 용석 성철",
}
GEN = {"10대": 0, "20대": 0, "30대": 1, "40대": 1, "50대 이상": 2}
AGE = {"10대": (15, 19), "20대": (20, 29), "30대": (30, 39), "40대": (40, 49), "50대 이상": (50, 66)}


def mode(xs):
    return collections.Counter(xs).most_common(1)[0][0]


def make(rows):
    by = collections.defaultdict(list)
    for r in rows:
        by[r[0]].append(r)
    out = []
    for mid, rs in sorted(by.items()):
        n = int(mid[4:])
        rnd = random.Random(f"tc202-{mid}")
        g, ag = rs[0][1], rs[0][2]
        first = min(r[3] for r in rs)
        name = rnd.choices(SUR_N, SUR_W)[0] + rnd.choice(GIVEN[(g, GEN[ag])].split())
        lo, hi = AGE[ag]
        age = rnd.randint(lo, hi)
        birth = REF.replace(year=REF.year - age - 1) + dt.timedelta(days=rnd.randint(1, 364))  # 기준일에 만 age세
        v = n * 7919 % 10_000_000                       # 회원마다 다른 7자리 (1:1 대응)
        phone = f"010-0{v // 10000:03d}-{v % 10000:04d}"
        join = max(dt.date(2024, 12, 1), first - dt.timedelta(days=rnd.randint(0, 30)))
        first_ch = min(rs, key=lambda r: r[3])[4]
        out.append(dict(member_id=mid, email=f"usr{n:05d}@example.com", name=name, gender=g, birth_date=birth, age_group=ag,
                        phone=phone, join_date=join, join_channel=first_ch, main_device=mode(r[5] for r in rs),
                        main_region=mode(r[6] for r in rs), marketing_agree=rnd.random() < .55))
    return out


def pick_demo(cur):
    """체험 계정: 다가오는 예약이 있고 수강 이력이 많은 회원"""
    cur.execute("""select member_id from orders group by member_id
                   having bool_or(status = '예약확정' and class_date >= %s) and count(*) filter (where status = '수강완료') >= 6
                   order by count(*) desc, member_id limit 1""", (REF,))
    r = cur.fetchone()
    if not r:
        cur.execute("select member_id from orders group by 1 order by count(*) desc, 1 limit 1"); r = cur.fetchone()
    return r[0]


def main():
    dry = "--dry-run" in sys.argv
    with connect() as conn, conn.cursor() as cur:
        cur.execute("select member_id, gender, age_group, order_date, channel, device, region from orders")
        M = make(cur.fetchall())
        demo = pick_demo(cur)
        print(f"회원 {len(M):,}명 · 체험 계정 {demo}")
        for m in M[:3]: print("  ", m)
        assert len({m["email"] for m in M}) == len(M) and len({m["phone"] for m in M}) == len(M)
        if dry:
            return
        cur.execute((HERE / "members.sql").read_text(encoding="utf-8").split("-- 원본 주문·VoC의 회원ID가")[0])  # 표 먼저
        cols = list(M[0])
        cur.execute(f"create temp table m_in on commit drop as select {','.join(cols)} from members limit 0")
        buf = io.StringIO()
        for m in M:
            m = dict(m, email=DEMO_EMAIL if m["member_id"] == demo else m["email"])
            buf.write("\t".join(str(m[c]).lower() if isinstance(m[c], bool) else str(m[c]) for c in cols) + "\n")
        buf.seek(0)
        with cur.copy(f"copy m_in ({','.join(cols)}) from stdin") as cp:
            cp.write(buf.read())
        upd = ", ".join(f"{c} = excluded.{c}" for c in cols if c != "member_id")
        cur.execute(f"""insert into members ({','.join(cols)}, source) select {','.join(cols)}, '원본추출' from m_in
                        on conflict (member_id) do update set {upd} where members.source = '원본추출'""")
        print("넣거나 갱신한 회원:", cur.rowcount)
        cur.execute((HERE / "members.sql").read_text(encoding="utf-8"))  # 연결·뷰·권한까지
        conn.commit()
        cur.execute("select source, count(*) from members group by 1"); print(cur.fetchall())
        cur.execute("select * from member_summary where member_id = %s", (demo,)); print("체험 계정 요약:", cur.fetchone())


if __name__ == "__main__":
    main()
