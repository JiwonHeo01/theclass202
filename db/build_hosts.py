"""클래스 표의 호스트ID로 hosts 표(호스트 1명 1행)를 만든다. 호스트 센터 로그인·대시보드용.

  python db/build_hosts.py

원본에 있는 값: 호스트ID, 호스트 유형, 입점일(가장 이른 클래스 입점일), 평균 응답시간, 주 카테고리·지역
만든 값(가상): 공방 이름, 대표자 이름, 이메일(hst112@example.com), 연락처(070-0xxx-xxxx, 배정되지 않는 번호대)
  - 같은 호스트는 언제 다시 돌려도 같은 값이 나온다 (호스트ID로 난수 시드).
  - 비밀번호는 비워 둔다 (로그인 불가). 테스트 계정 비밀번호는 따로 정해 git에 올라가지 않는 파일에 둔다.
  - 이미 정한 비밀번호와 사이트에서 바꾼 값은 건드리지 않는다.
"""
import collections
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from load import connect  # noqa: E402
from build_members import SUR_N, SUR_W, GIVEN  # noqa: E402

DEMO_HOST = "HST-045"   # 오픈 회차에 신청자가 있는 호스트 (명단 화면 체험용)
DEMO_EMAIL = "host-demo@theclass202.example"
WORD = {
    "베이킹_디저트": "오븐 버터 슈가 브레드 크럼블 바닐라 머랭", "공예_DIY": "라탄 도예 캔들 우드 실버 클레이 니트",
    "쿠킹_음료": "키친 테이블 와인 브루 쿡 티하우스 그릴", "플라워_가드닝": "플로라 가든 블룸 그린 리프 테라리움 꽃길",
    "드로잉_미술": "캔버스 팔레트 드로잉 아트 컬러 스케치 수채", "뷰티_퍼스널컬러": "뷰티 컬러 무드 글로우 톤 스타일 퍼퓸",
    "음악_댄스": "리듬 비트 하모니 스텝 멜로디 그루브 보이스", "액티비티_스포츠": "무브 클라임 서프 라이드 핏 트레일 패들",
}
SUFFIX = {"개인공방": ["공방", "아틀리에", "하우스"], "전문학원": ["아카데미", "클래스룸", "스쿨"], "프리랜서": ["스튜디오", "랩", "살롱"]}

SQL = """
create table if not exists hosts (
  host_id         text primary key,
  studio_name     text not null,
  owner_name      text not null,
  email           text not null unique,
  password_hash   text,
  phone           text,
  host_type       text,
  main_category   text,
  main_region     text,
  onboard_date    date,
  response_hours  numeric(5,1),
  created_at      timestamptz not null default now(),
  last_login_at   timestamptz
);
comment on table hosts is '호스트 1명 1행. 공방 이름·대표자·이메일·연락처는 만든 가상 값 (원본에는 호스트ID와 유형만 있음)';
alter table hosts enable row level security;
revoke all on hosts from anon, authenticated;
"""
FK = """do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'classes_host_fk') then
    alter table classes add constraint classes_host_fk foreign key (host_id) references hosts(host_id);
  end if;
end $$;"""


def main():
    with connect() as conn, conn.cursor() as cur:
        cur.execute(SQL)
        cur.execute("select host_id, host_type, category, sigungu, onboard_date, host_response_hours from classes order by class_id")
        by = collections.defaultdict(list)
        for r in cur.fetchall():
            by[r[0]].append(r)
        rows, used = [], set()
        for hid, rs in sorted(by.items()):
            rnd = random.Random(f"tc202-host-{hid}")
            cat = collections.Counter(r[2] for r in rs).most_common(1)[0][0]
            sgg = collections.Counter(r[3] for r in rs).most_common(1)[0][0]
            name = f"{rnd.choice(WORD[cat].split())} {rnd.choice(SUFFIX[rs[0][1]])}"
            if name in used:
                name += f" {sgg}점"
            used.add(name)
            g = rnd.choice(["여성", "여성", "남성"])
            owner = rnd.choices(SUR_N, SUR_W)[0] + rnd.choice(GIVEN[(g, rnd.choice([0, 1]))].split())
            n = int(hid[4:])
            email = DEMO_EMAIL if hid == DEMO_HOST else f"hst{n:03d}@example.com"
            v = n * 7919 % 10_000_000
            rows.append((hid, name, owner, email, f"070-0{v // 10000:03d}-{v % 10000:04d}", rs[0][1], cat, sgg,
                         min(r[4] for r in rs), round(sum(float(r[5]) for r in rs) / len(rs), 1)))
        cur.executemany("""insert into hosts (host_id, studio_name, owner_name, email, phone, host_type, main_category, main_region,
                           onboard_date, response_hours) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                           on conflict (host_id) do update set studio_name = excluded.studio_name, owner_name = excluded.owner_name,
                           email = excluded.email, phone = excluded.phone, host_type = excluded.host_type,
                           main_category = excluded.main_category, main_region = excluded.main_region,
                           onboard_date = excluded.onboard_date, response_hours = excluded.response_hours""", rows)
        cur.execute(FK)
        conn.commit()
        cur.execute("select host_id, studio_name, owner_name, email, host_type, main_category, onboard_date from hosts order by host_id limit 3")
        for r in cur.fetchall(): print(r)
        cur.execute("select count(*) from hosts"); print("호스트", cur.fetchone()[0])


if __name__ == "__main__":
    main()
