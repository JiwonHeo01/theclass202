-- 회원·사이트 예약 테이블 (서비스 사이트용). schema.sql 의 원본 표와 따로 관리한다.
-- 여러 번 실행해도 기존 회원가입·예약을 지우지 않는다 (create ... if not exists).
-- 원본 주문(orders)에서 뽑은 회원 34,734명 + 사이트에서 새로 가입한 회원이 같은 표에 들어간다.

create sequence if not exists member_seq start 46000;   -- 원본 회원ID는 USR-00001 ~ USR-45999

create table if not exists members (
  member_id        text primary key default ('USR-' || lpad(nextval('member_seq')::text, 5, '0')),
  email            text not null unique,              -- 소문자로 저장
  password_hash    text,                              -- pbkdf2-sha256. 원본 회원은 비어 있음(로그인 불가)
  name             text not null,
  gender           text check (gender in ('여성', '남성')),
  birth_date       date,
  age_group        text,                              -- 10대, 20대, 30대, 40대, 50대 이상
  phone            text,
  join_date        date not null default current_date,
  join_channel     text,                              -- 원본: 첫 주문 유입채널 / 사이트가입
  main_device      text,                              -- 원본: 가장 많이 쓴 디바이스
  main_region      text,                              -- 원본: 가장 많이 수강한 지역
  marketing_agree  boolean not null default false,
  source           text not null check (source in ('원본추출', '사이트가입')),
  created_at       timestamptz not null default now(),
  last_login_at    timestamptz
);
comment on table members is '회원 1명 1행. 원본추출 회원의 이름·생년월일·연락처·이메일·가입일·마케팅동의는 성별·연령대·첫 주문일을 바탕으로 만든 가상 값';
comment on column members.email is '원본추출 회원은 usr00001@example.com 형식의 가상 주소';
comment on column members.phone is '원본추출 회원은 010-0xxx-xxxx 형식의 가상 번호 (실제로 배정되지 않는 번호대)';

create table if not exists site_bookings (
  booking_id        text primary key,
  member_id         text not null references members(member_id) on delete cascade,
  class_id          text not null references classes(class_id),
  session_id        text references sessions(session_id) on delete set null,
  class_date        date not null,
  start_time        time not null,
  headcount         integer not null check (headcount between 1 and 6),
  list_amount       integer not null,
  weekday_discount  integer not null default 0,
  coupon_id         text,
  coupon_discount   integer not null default 0,
  paid_amount       integer not null,
  pay_method        text,
  status            text not null default '예약확정' check (status in ('예약확정', '취소')),
  date_changed      boolean not null default false,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now(),
  cancelled_at      timestamptz
);
comment on table site_bookings is '서비스 사이트에서 회원이 신청한 예약 1건 1행 (원본 주문은 orders)';
alter table site_bookings add column if not exists free_change_used boolean not null default false;
comment on column site_bookings.free_change_used is '최소 인원 미달 알림(수업 3일 전부터)으로 한 무료 일정 변경. date_changed(1회 일반 변경)와 따로 센다';
create index if not exists site_bookings_member on site_bookings (member_id);
create index if not exists site_bookings_session on site_bookings (class_id, class_date, start_time);

-- 원본 주문·VoC의 회원ID가 회원 표를 가리키도록 연결 (load.py --reset 으로 원본 표를 새로 만들면 다시 실행)
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'orders_member_fk') then
    alter table orders add constraint orders_member_fk foreign key (member_id) references members(member_id);
  end if;
  if not exists (select 1 from pg_constraint where conname = 'voc_member_fk') then
    alter table voc add constraint voc_member_fk foreign key (member_id) references members(member_id);
  end if;
end $$;

-- 회원별 활동 내역: 원본 주문 + 사이트 예약을 한 번에 보기
create or replace view member_activity with (security_invoker = true) as
  select o.member_id, '원본주문'::text as source, o.order_id as ref_id, o.class_id, c.class_name, o.order_date,
         o.class_date, s.start_time, o.headcount, o.paid_amount, o.status, o.rating
  from orders o join classes c using (class_id)
  left join order_sessions os using (order_id) left join sessions s on s.session_id = os.session_id
  union all
  select b.member_id, '사이트예약', b.booking_id, b.class_id, c.class_name, b.created_at::date,
         b.class_date, b.start_time, b.headcount, b.paid_amount, b.status, null
  from site_bookings b join classes c using (class_id);
comment on view member_activity is '회원별 수강·신청 내역 (원본 주문 + 사이트 예약)';

-- 회원별 요약
create or replace view member_summary with (security_invoker = true) as
  select m.member_id, m.name, m.source, m.join_date,
         count(a.ref_id) filter (where a.status = '수강완료')                       as completed,
         count(a.ref_id) filter (where a.status = '예약확정')                       as upcoming,
         count(a.ref_id) filter (where a.status = '취소')                           as cancelled,
         coalesce(sum(a.paid_amount) filter (where a.status <> '취소'), 0)          as total_paid,
         max(a.class_date)                                                        as last_class_date
  from members m left join member_activity a using (member_id)
  group by m.member_id;

-- 공개 키(anon)로는 읽지 못하게: RLS만 켜고 정책은 두지 않는다. 사이트 API가 서버에서 DB 접속 정보로 읽고 쓴다.
alter table members enable row level security;
alter table site_bookings enable row level security;
revoke all on members, site_bookings, member_activity, member_summary from anon, authenticated;
revoke all on sequence member_seq from anon, authenticated;
