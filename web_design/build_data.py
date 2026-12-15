"""탐색형 대시보드 시안용 데이터: Supabase 원본을 열 단위 정수 배열로 줄여 data.js로 저장.
실제 웹에서는 이 집계를 서버(SQL)가 필터마다 계산한다."""
import sys, json
import pandas as pd
sys.path.insert(0, "db"); import load

def df(c, sql):
    cur = c.execute(sql); return pd.DataFrame(cur.fetchall(), columns=[d.name for d in cur.description])

with load.connect() as c:
    O = df(c, "select * from orders")
    S = df(c, "select * from sessions")
    K = df(c, "select * from classes order by class_id")
    F = df(c, "select to_char(date,'YYYY-MM') m, channel, device, sum(visits) visits, sum(detail_views) views, sum(checkout_starts) starts, sum(orders) orders from funnel_daily group by 1,2,3")
    MK = df(c, "select to_char(date,'YYYY-MM') m, channel, campaign, cost_type, sum(impressions) imp, sum(clicks) clk, sum(cost) cost from marketing_daily group by 1,2,3,4")
    V = df(c, "select * from voc order by written_date")

BASE = pd.Timestamp("2025-01-01")
months = [f"{y}-{m:02d}" for y in (2025, 2026) for m in range(1, 13)]
def codes(s, order=None):
    vals = order or sorted(s.dropna().unique().tolist())
    idx = {v: i for i, v in enumerate(vals)}
    return vals, [idx.get(v, -1) if pd.notna(v) else -1 for v in s]

DIM = {}
def enc(name, s, order=None):
    vals, c_ = codes(s, order); DIM[name] = vals; return c_

order_by = lambda col: O[col].value_counts().index.tolist()
CAT, REG, CH = order_by("category"), order_by("region"), order_by("channel")
WD = ["월", "화", "수", "목", "금", "토", "일"]
LT = ["0~3일", "4~7일", "8~14일", "15~30일", "31일 이상"]
lead = (pd.to_datetime(O.class_date) - pd.to_datetime(O.order_date)).dt.days
O["lead"] = pd.cut(lead, [-1, 3, 7, 14, 30, 10_000], labels=LT).astype(str)
O["m"] = pd.to_datetime(O.order_date).dt.strftime("%Y-%m")

orders = {
  "m": enc("month", O.m, months), "_c": enc("category", O.category, CAT), "_r": enc("region", O.region, REG),
  "ch": enc("channel", O.channel, CH), "dev": enc("device", O.device, ["iOS", "Android", "Web"]),
  "ct": enc("ctype", O.customer_type, ["신규", "재구매"]), "g": enc("gender", O.gender, ["여성", "남성"]),
  "age": enc("age", O.age_group, ["10대", "20대", "30대", "40대", "50대 이상"]),
  "st": enc("ostatus", O.status, ["수강완료", "예약확정", "취소", "노쇼"]),
  "rs": enc("reason", O.cancel_reason, O.cancel_reason.value_counts().index.tolist()),
  "wd": enc("weekday", O.class_weekday, WD), "lt": enc("lead", O["lead"], LT),
  "hc": O.headcount.astype(int).tolist(),
  "cls": enc("class", O.class_id, K.class_id.tolist()),
  "mem": pd.factorize(O.member_id)[0].tolist(),
  "od": (pd.to_datetime(O.order_date) - BASE).dt.days.tolist(), "cd": (pd.to_datetime(O.class_date) - BASE).dt.days.tolist(),
  "cpn": (O.coupon_discount.astype(int) // 100).tolist(), "fee": O.platform_fee.astype(int).tolist(),
  "rt": [int(float(r) * 10) if pd.notna(r) else 0 for r in O.rating],
}
SLOTS = ["10:30", "11:00", "14:00", "16:30", "19:00"]
S["m"] = pd.to_datetime(S.class_date).dt.strftime("%Y-%m")
sessions = {
  "m": [months.index(x) for x in S.m], "d": (pd.to_datetime(S.class_date) - BASE).dt.days.tolist(), "cls": [K.class_id.tolist().index(x) for x in S.class_id],
  "wd": [WD.index(x) for x in S.weekday], "sl": enc("slot", S.start_time.astype(str).str[:5], SLOTS),
  "st": enc("sstatus", S.status, ["진행완료", "모집중", "폐강_인원미달", "폐강_호스트사정"]),
  **{k: S[col].astype(int).tolist() for k, col in [("min", "min_size"), ("bk", "booked"), ("cx", "cancelled"), ("ns", "no_show"), ("att", "attended"), ("wl", "waitlist")]},
}
HT = ["개인공방", "전문학원", "프리랜서"]
classes = {"id": K.class_id.tolist(), "name": K.class_name.tolist(), "cat": [CAT.index(x) for x in K.category],
           "reg": [REG.index(x) for x in K.region], "ht": [HT.index(x) for x in K.host_type], "host": K.host_id.tolist(),
           "price": K.price_per_person.astype(int).tolist(), "cap": K.capacity.astype(int).tolist(),
           "resp": [float(x) for x in K.host_response_hours]}
DIM["htype"] = HT
funnel = [[months.index(r.m), CH.index(r.channel) if r.channel in CH else -1, ["iOS", "Android", "Web"].index(r.device), int(r.visits), int(r.views), int(r.starts), int(r.orders)] for r in F.itertuples()]
DIM["funnel_ch"] = sorted(F.channel.unique().tolist())
mk = [[months.index(r.m), CH.index(r.channel), r.campaign, r.cost_type, int(r.imp), int(r.clk), int(r.cost)] for r in MK.itertuples()]
SRC = ["수강리뷰", "CS문의", "취소설문", "호스트피드백"]
V["m"] = pd.to_datetime(V.written_date).dt.strftime("%Y-%m")
voc = [[r.voc_id, SRC.index(r.source), str(r.written_date), months.index(r.m), CAT.index(r.category), REG.index(r.region),
        CH.index(r.channel) if pd.notna(r.channel) and r.channel in CH else -1,
        ["iOS", "Android", "Web"].index(r.device) if pd.notna(r.device) else -1,
        float(r.rating) if pd.notna(r.rating) else None, r.inquiry_type if pd.notna(r.inquiry_type) else None,
        r.resolution_status if pd.notna(r.resolution_status) else None,
        float(r.first_response_hours) if pd.notna(r.first_response_hours) else None, r.class_id, r.content] for r in V.itertuples()]
DIM["vsrc"] = SRC
assert (O.coupon_discount % 100 == 0).sum() < len(O)  # 쿠폰 100원 단위 확인용
bad = (O.coupon_discount % 100 != 0).sum()
if bad: print("100원 단위가 아닌 쿠폰", bad, "건 -> 원 단위 유지"); orders["cpn"] = O.coupon_discount.astype(int).tolist(); DIM["cpn_unit"] = [1]
else: DIM["cpn_unit"] = [100]
del orders["_c"], orders["_r"]
def pack(col):
    """0~80 범위 정수 열은 한 글자씩 문자열로 (값+1+40)"""
    if min(col) >= -1 and max(col) <= 80: return "".join(chr(41 + v) for v in col)
    return col
orders = {k: pack(v) for k, v in orders.items()}
sessions = {k: pack(v) for k, v in sessions.items()}
D = {"dim": DIM, "orders": orders, "sessions": sessions, "classes": classes, "funnel": funnel, "marketing": mk, "voc": voc,
     "funnel_channels": F.channel.unique().tolist()}
s = json.dumps(D, ensure_ascii=False, separators=(",", ":"))
open("web_design/data.js", "w", encoding="utf-8").write("window.DATA=" + s + ";\n")
print(f"data.js {len(s)/1e6:.1f}MB", {k: len(v) for k, v in DIM.items() if k != "class"}, "funnel ch", D["funnel_channels"])
