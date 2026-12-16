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

-- 4) 호스트의 회차 취소·클래스 운영 종료
alter table sessions      add column if not exists cancelled_at timestamptz;
alter table sessions      add column if not exists cancel_reason text;
alter table classes       add column if not exists closed_at timestamptz;
alter table site_bookings add column if not exists cancel_reason text;
comment on column sessions.cancelled_at is '호스트가 호스트 센터에서 취소한 시각 (status = 폐강_호스트사정)';
comment on column classes.closed_at     is '호스트가 운영을 종료한 시각 (status = 운영종료)';
comment on column site_bookings.cancel_reason is '회원취소(null) / 호스트취소';

-- 5) 클래스별 수강생 ↔ 호스트 대화 (회원 1명 × 클래스 1개 = 대화방 1개)
create table if not exists class_threads (
  thread_id      bigserial primary key,
  member_id      text not null references members(member_id) on delete cascade,
  host_id        text not null references hosts(host_id),
  class_id       text not null references classes(class_id),
  created_at     timestamptz not null default now(),
  last_at        timestamptz not null default now(),
  last_from      text,
  member_unread  int not null default 0,
  host_unread    int not null default 0,
  unique (member_id, class_id)
);
create index if not exists class_threads_host on class_threads (host_id, last_at desc);
create table if not exists class_messages (
  msg_id      bigserial primary key,
  thread_id   bigint not null references class_threads(thread_id) on delete cascade,
  sender      text not null check (sender in ('member', 'host')),
  body        text not null check (char_length(body) between 1 and 1000),
  created_at  timestamptz not null default now()
);
create index if not exists class_messages_thread on class_messages (thread_id, msg_id);
comment on table class_threads  is '클래스 문의·대화방. 회원은 마이페이지, 호스트는 호스트 센터 문의함에서 본다';
comment on table class_messages is '대화 메시지 (회원·호스트)';
alter table class_threads  enable row level security;
alter table class_messages enable row level security;
revoke all on class_threads, class_messages from anon, authenticated;
revoke all on sequence class_threads_thread_id_seq, class_messages_msg_id_seq from anon, authenticated;
