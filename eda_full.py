"""전체 다방면 EDA: 보고서용 데이터셋(JSON) 생성"""
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd
sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).parent; OUT = BASE / "report_full"; OUT.mkdir(exist_ok=True)
df = pd.read_csv(BASE / "theclass202.csv", parse_dates=["주문일자", "수강예정일"])
df["월"] = df["주문일자"].dt.to_period("M").astype(str)
df["cn"] = df["주문상태"].isin(["취소", "노쇼"]).astype(float)
df.loc[df["주문상태"] == "예약확정", "cn"] = np.nan
df["주문요일"] = df["주문일자"].dt.day_of_week.map(dict(enumerate("월화수목금토일")))
df["리드타임"] = (df["수강예정일"] - df["주문일자"]).dt.days
df["리드타임구간"] = pd.cut(df["리드타임"], [-1, 3, 7, 14, 21, 30, 999],
                         labels=["0~3일", "4~7일", "8~14일", "15~21일", "22~30일", "31일+"]).astype(str)
df["인당가격"] = df["정가총액"] / df["수강인원"]
df["가격대"] = pd.cut(df["인당가격"], [0, 40000, 60000, 80000, 100000, 1e9],
                    labels=["4만 미만", "4~6만", "6~8만", "8~10만", "10만 이상"]).astype(str)
df["인원"] = df["수강인원"].astype(str) + "명"
df["수수료율"] = df["플랫폼수수료"] / df["실결제금액"]
done = df["주문상태"] == "수강완료"

CODE = Path(__file__).read_text(encoding="utf-8")
META = [{"label": "eda_full.py", "value": CODE, "type": "code", "lang": "python"},
        {"label": "Input", "value": "theclass202.csv"}]

def r1(v): return None if pd.isna(v) else round(float(v), 1)
def dump(name, rows):
    (OUT / f"{name}.json").write_text(json.dumps({"rows": rows, "meta": META}, ensure_ascii=False), encoding="utf-8")
    print(f"== {name} ({len(rows)})")
    for r in rows[:60]: print("  ", r)

# 1) 요약
first = df.groupby("회원ID")["주문일자"].min()
cnt = df.groupby("회원ID").size()
dump("summary", [{
    "orders": len(df), "members": df["회원ID"].nunique(), "classes": df["클래스ID"].nunique(),
    "start": df["주문일자"].min().strftime("%Y-%m-%d"), "end": df["주문일자"].max().strftime("%Y-%m-%d"),
    "gmv": int(df["실결제금액"].sum()), "fee": int(df["플랫폼수수료"].sum()), "cm": int(df["공헌이익"].sum()),
    "aov": round(df["실결제금액"].mean()), "fee_rate": r1(df["플랫폼수수료"].sum() / df["실결제금액"].sum() * 100),
    "cancel_pct": r1(df["cn"].mean() * 100), "rating": round(float(df["평점"].mean()), 2),
    "review_pct": r1(df.loc[done, "평점"].notna().mean() * 100),
    "repeat_member_pct": r1((cnt >= 2).mean() * 100), "orders_per_member": round(float(cnt.mean()), 2),
    "headcount": round(float(df["수강인원"].mean()), 2),
    "lead_median": int(df["리드타임"].median()),
}])

# 2) 월별
rows = []
for m, x in df.groupby("월"):
    xd = x[x["주문상태"] == "수강완료"]
    rows.append({"month": m, "orders": len(x), "members": x["회원ID"].nunique(), "gmv": int(x["실결제금액"].sum()),
                 "cm": int(x["공헌이익"].sum()), "aov": round(x["실결제금액"].mean()),
                 "new_pct": r1((x["신규_재구매"] == "신규").mean() * 100), "cancel_pct": r1(x["cn"].mean() * 100),
                 "rating": round(float(xd["평점"].mean()), 2), "coupon_avg": round(x["쿠폰할인액"].mean())})
dump("monthly", rows)

# 3) 세그먼트 (long)
DIMS = ["성별", "연령대", "신규_재구매", "유입채널", "디바이스", "카테고리", "지역", "주문요일", "수강요일",
        "인원", "리드타임구간", "가격대"]
ORDER = {"주문요일": list("월화수목금토일"), "수강요일": list("월화수목금토일"),
         "리드타임구간": ["0~3일", "4~7일", "8~14일", "15~21일", "22~30일", "31일+"],
         "가격대": ["4만 미만", "4~6만", "6~8만", "8~10만", "10만 이상"]}
rows = []
for dim in DIMS:
    g = df.groupby(dim)
    keys = ORDER.get(dim) or (sorted(g.groups) if dim in ("연령대", "인원") else list(g.size().sort_values(ascending=False).index))
    for k in keys:
        if k not in g.groups: continue
        x = g.get_group(k); xd = x[x["주문상태"] == "수강완료"]
        rows.append({"dim": dim, "segment": k, "orders": len(x), "share": r1(len(x) / len(df) * 100),
                     "aov": round(x["실결제금액"].mean()), "cm_per_order": round(x["공헌이익"].mean()),
                     "fee_rate": r1(x["플랫폼수수료"].sum() / x["실결제금액"].sum() * 100),
                     "cancel_pct": r1(x["cn"].mean() * 100), "rating": round(float(xd["평점"].mean()), 2),
                     "review_pct": r1(xd["평점"].notna().mean() * 100),
                     "new_pct": r1((x["신규_재구매"] == "신규").mean() * 100)})
dump("seg", rows)

# 4) 교차표: 연령대 × 카테고리 (연령대 안에서의 비중), 성별 × 연령대
rows = []
ct = pd.crosstab(df["연령대"], df["카테고리"], normalize="index") * 100
for a in ct.index:
    for c in ct.columns:
        rows.append({"pair": "연령대×카테고리", "row": a, "col": c, "pct": r1(ct.loc[a, c])})
ct2 = pd.crosstab(df["유입채널"], df["연령대"], normalize="index") * 100
for a in ct2.index:
    for c in ct2.columns:
        rows.append({"pair": "유입채널×연령대", "row": a, "col": c, "pct": r1(ct2.loc[a, c])})
dump("cross", rows)

# 5) 분포 (long)
rows = []
def add(dim, s, order=None):
    vc = s.value_counts()
    idx = order or list(vc.index)
    for k in idx:
        rows.append({"dim": dim, "bucket": str(k), "count": int(vc.get(k, 0)), "pct": r1(vc.get(k, 0) / vc.sum() * 100)})
add("평점", df["평점"].dropna().map(lambda v: f"{v:.1f}"), sorted(df["평점"].dropna().map(lambda v: f"{v:.1f}").unique()))
pc = cnt.clip(upper=6).map(lambda v: "6회+" if v >= 6 else f"{v}회")
add("구매횟수", pc, ["1회", "2회", "3회", "4회", "5회", "6회+"])
add("주문상태", df["주문상태"])
add("취소사유", df["취소사유"].dropna())
add("유입채널(신규)", df.loc[df["신규_재구매"] == "신규", "유입채널"])
dump("dist", rows)

# 6) 재구매 간격 (2번째 주문까지 일수)
s = df.sort_values("주문일자").groupby("회원ID")["주문일자"].apply(lambda v: (v.iloc[1] - v.iloc[0]).days if len(v) > 1 else np.nan).dropna()
b = pd.cut(s, [-1, 30, 60, 90, 180, 365, 9999], labels=["30일 이내", "31~60일", "61~90일", "91~180일", "181~365일", "365일 초과"])
vc = b.value_counts().reindex(b.cat.categories)
dump("gap", [{"bucket": str(k), "members": int(v), "pct": r1(v / vc.sum() * 100)} for k, v in vc.items()])
print("  재구매 간격 중앙값", s.median())

# 7) 클래스 집중도 (파레토) + 상위 클래스
cg = df.groupby("클래스ID").agg(orders=("주문ID", "size"), gmv=("실결제금액", "sum"), cat=("카테고리", "first"),
                               region=("지역", "first"), cancel=("cn", "mean"))
cg["rating"] = df[done].groupby("클래스ID")["평점"].mean()
cg = cg.sort_values("gmv", ascending=False)
cs = cg["gmv"].cumsum() / cg["gmv"].sum() * 100
n = len(cg)
dump("pareto", [{"top_pct": p, "gmv_share": r1(cs.iloc[max(0, int(round(n * p / 100)) - 1)])} for p in [5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]])
top = cg.head(10).reset_index()
dump("topclass", [{"rank": i + 1, "class": r["클래스ID"], "cat": r["cat"], "region": r["region"], "orders": int(r["orders"]),
                   "gmv": int(r["gmv"]), "rating": round(float(r["rating"]), 2), "cancel_pct": r1(r["cancel"] * 100)} for i, r in top.iterrows()])
print("  클래스당 카테고리 수", df.groupby("클래스ID")["카테고리"].nunique().max(), "지역 수", df.groupby("클래스ID")["지역"].nunique().max())
print("  클래스 주문수 min/median/max", cg["orders"].min(), cg["orders"].median(), cg["orders"].max())

# 8) 평점 영향 요인 확인용
print("\n평점 vs 리드타임", df[done].groupby("리드타임구간")["평점"].mean().round(3).to_dict())
print("평점 vs 수강인원", df[done].groupby("인원")["평점"].mean().round(3).to_dict())
print("수수료율 분포", df["수수료율"].round(3).value_counts().head(10).to_dict())
print("카테고리별 수수료율", df.groupby("카테고리")["수수료율"].mean().round(3).to_dict())
print("리드타임 기술통계", df["리드타임"].describe().round(1).to_dict())
