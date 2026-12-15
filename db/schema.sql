-- 더클래스202 원본 데이터 스키마 (Supabase / PostgreSQL)
-- 원본 파일의 모든 행과 열을 그대로 담는다. 열 이름은 웹 개발용 영문, 원래 한글 이름은 COMMENT에 남긴다.
-- 다시 실행하면 표를 지우고 새로 만든다 (load.py --reset).

drop table if exists voc, order_sessions, orders, sessions, classes, funnel_daily, marketing_daily, data_dictionary cascade;

-- 03_클래스마스터 (320행)
create table classes (
  class_id             text primary key,
  class_name           text not null,
  category             text not null,
  region               text not null,
  price_per_person     integer not null,
  capacity             integer not null,
  min_size             integer not null,
  duration_min         integer not null,
  host_id              text not null,
  host_type            text not null,
  host_response_hours  numeric(5,1) not null,
  onboard_date         date not null,
  status               text not null
);
comment on table classes is '03_클래스마스터: 클래스 1개 1행';

-- 04_클래스회차 (80,430행)
create table sessions (
  session_id   text primary key,
  class_id     text not null references classes(class_id),
  class_date   date not null,
  weekday      text not null,
  start_time   time not null,
  capacity     integer not null,
  min_size     integer not null,
  booked       integer not null,
  cancelled    integer not null,
  no_show      integer not null,
  attended     integer not null,
  waitlist     integer not null,
  status       text not null,
  host_id      text not null
);
comment on table sessions is '04_클래스회차: 클래스 x 수강일 x 시간대 1회차 1행';

-- TheClass202.csv 주문 원본 (100,000행)
create table orders (
  order_id            text primary key,
  order_date          date not null,
  class_date          date not null,
  class_weekday       text not null,
  member_id           text not null,
  gender              text not null,
  age_group           text not null,
  customer_type       text not null,
  channel             text not null,
  device              text not null,
  class_id            text not null references classes(class_id),
  category            text not null,
  region              text not null,
  headcount           integer not null,
  list_price          integer not null,
  coupon_discount     integer not null,
  paid_amount         integer not null,
  platform_fee        integer not null,
  contribution_margin integer not null,
  status              text not null,
  cancel_reason       text,
  rating              numeric(2,1)
);
comment on table orders is 'TheClass202.csv: 주문 1건 1행';

-- 05_주문_회차매핑 (100,000행)
create table order_sessions (
  order_id    text primary key references orders(order_id),
  session_id  text not null references sessions(session_id)
);
comment on table order_sessions is '05_주문_회차매핑: 주문ID -> 회차ID';

-- 01_퍼널로그_일별 (12,582행)
create table funnel_daily (
  date             date not null,
  channel          text not null,
  device           text not null,
  visits           integer not null,
  detail_views     integer not null,
  checkout_starts  integer not null,
  orders           integer not null,
  primary key (date, channel, device)
);
comment on table funnel_daily is '01_퍼널로그_일별: 일자 x 유입채널 x 디바이스 1행';

-- 02_마케팅비_일별캠페인 (7,689행)
create table marketing_daily (
  date         date not null,
  channel      text not null,
  campaign     text not null,
  cost_type    text not null,
  impressions  integer not null,
  clicks       integer not null,
  cost         integer not null,
  primary key (date, campaign)
);
comment on table marketing_daily is '02_마케팅비_일별캠페인: 일자 x 캠페인 1행';

-- 06_VOC_정성데이터 (3,991행)
create table voc (
  voc_id                text primary key,
  source                text not null,
  written_date          date not null,
  order_id              text references orders(order_id),
  member_id             text,
  class_id              text not null references classes(class_id),
  host_id               text not null,
  category              text not null,
  region                text not null,
  channel               text,
  device                text,
  rating                numeric(2,1),
  inquiry_type          text,
  resolution_status     text,
  first_response_hours  numeric(5,1),
  content               text not null
);
comment on table voc is '06_VOC_정성데이터: VoC 1건 1행 (호스트피드백은 주문ID 없음)';

-- 두 엑셀 파일의 00_데이터사전
create table data_dictionary (
  id           serial primary key,
  file         text not null,
  sheet        text,
  item         text not null,
  description  text not null
);

-- 자주 쓰는 조회용 인덱스
create index on orders (order_date);
create index on orders (class_id);
create index on orders (member_id);
create index on orders (status);
create index on sessions (class_id);
create index on sessions (class_date);
create index on order_sessions (session_id);
create index on voc (source);
create index on voc (order_id);
create index on marketing_daily (channel);

-- Supabase는 public 스키마의 표를 API로 열어 둔다.
-- 정책 없이 RLS만 켜서, 공개 키(anon)로는 아무것도 읽을 수 없게 막는다.
-- 웹 서비스는 나중에 서버 쪽에서 DB 접속 정보로 읽는다.
alter table classes          enable row level security;
alter table sessions         enable row level security;
alter table orders           enable row level security;
alter table order_sessions   enable row level security;
alter table funnel_daily     enable row level security;
alter table marketing_daily  enable row level security;
alter table voc              enable row level security;
alter table data_dictionary  enable row level security;
