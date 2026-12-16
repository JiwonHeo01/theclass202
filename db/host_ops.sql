-- 호스트 센터 운영 기능: 클래스·회차 개설, 사이트 대기 신청, 회원 알림
-- 여러 번 실행해도 안전 (if not exists)

-- 1) 원본 데이터와 호스트가 사이트에서 만든 것을 구분
alter table classes  add column if not exists source text not null default '원본';
alter table classes  add column if not exists created_at timestamptz;
alter table sessions add column if not exists source text not null default '원본';
alter table sessions add column if not exists created_at timestamptz;
comment on column classes.source  is '원본 = 원본 데이터 / 호스트개설 = 호스트 센터에서 새로 만든 클래스';
comment on column sessions.source is '원본 = 원본 데이터 / 호스트개설 = 호스트 센터에서 새로 연 회차';
create sequence if not exists class_seq start 321;   -- 원본은 CLS-001 ~ CLS-320

-- 2) 사이트 대기 신청 (마감된 회차). 원본 데이터의 sessions.waitlist 는 인원 수만 있고 명단이 없다
create table if not exists site_waitlist (
  waitlist_id  bigserial primary key,
  member_id    text not null references members(member_id) on delete cascade,
  class_id     text not null references classes(class_id),
  session_id   text not null references sessions(session_id),
  class_date   date not null,
  start_time   time not null,
  headcount    int  not null default 1 check (headcount between 1 and 6),
  status       text not null default '대기' check (status in ('대기', '취소', '예약전환')),
  created_at   timestamptz not null default now(),
  notified_at  timestamptz,
  closed_at    timestamptz
);
create unique index if not exists site_waitlist_one on site_waitlist (member_id, session_id) where status = '대기';
create index if not exists site_waitlist_day on site_waitlist (class_id, class_date) where status = '대기';
comment on table site_waitlist is '사이트 회원의 대기 신청. 같은 날 다른 시간 회차가 열리면 호스트가 알림을 보낼 수 있다';

-- 3) 회원 알림 (호스트가 보낸 새 회차 안내 등)
create table if not exists member_alerts (
  alert_id    bigserial primary key,
  member_id   text not null references members(member_id) on delete cascade,
  kind        text not null,                       -- 새회차_대기안내
  host_id     text references hosts(host_id),
  class_id    text references classes(class_id),
  session_id  text references sessions(session_id),
  class_date  date,
  start_time  time,
  title       text not null,
  body        text,
  created_at  timestamptz not null default now(),
  read_at     timestamptz
);
create unique index if not exists member_alerts_once on member_alerts (member_id, kind, session_id);
create index if not exists member_alerts_member on member_alerts (member_id, created_at desc);
comment on table member_alerts is '회원에게 보내는 사이트 안 알림 (🔔 알림 화면)';

alter table site_waitlist enable row level security;
alter table member_alerts enable row level security;
revoke all on site_waitlist, member_alerts from anon, authenticated;
revoke all on sequence site_waitlist_waitlist_id_seq, member_alerts_alert_id_seq, class_seq from anon, authenticated;
