"""3월 프로모션 보고서용 데이터셋(JSON) 생성"""
import json, sys
from pathlib import Path
import pandas as pd
sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).parent; OUT = BASE / "report_data"; OUT.mkdir(exist_ok=True)
df = pd.read_csv(BASE / "theclass202.csv", parse_dates=["주문일자", "수강예정일"])
df["월"] = df["주문일자"].dt.to_period("M")
df["cn"] = df["주문상태"].isin(["취소", "노쇼"]).astype(float)
df.loc[df["주문상태"] == "예약확정", "cn"] = float("nan")
P = (df["주문일자"] >= "2026-03-01") & (df["주문일자"] <= "2026-03-31")
promo = df[P]

CODE = Path(__file__).read_text(encoding="utf-8")
META = [{"label": "report_data.py", "value": CODE, "type": "code", "lang": "python"},
        {"label": "Input", "value": "theclass202.csv"}]

def dump(name, rows):
    (OUT / f"{name}.json").write_text(json.dumps({"rows": rows, "meta": META}, ensure_ascii=False, indent=0), encoding="utf-8")
    print(name, len(rows))

# 1) 일별 (2026-02-01 ~ 2026-04-30)
d = df[(df["주문일자"] >= "2026-02-01") & (df["주문일자"] <= "2026-04-30")]
g = d.groupby("주문일자").agg(orders=("주문ID", "size"), sales=("실결제금액", "sum"), cm=("공헌이익", "sum"),
                             coupon_avg=("쿠폰할인액", "mean"), coupon_rate=("쿠폰할인액", lambda s: (s > 0).mean()))
dump("daily", [{"date": i.strftime("%Y-%m-%d"), "orders": int(r.orders), "sales": int(r.sales), "cm": int(r.cm),
                "coupon_avg": round(r.coupon_avg), "coupon_rate": round(r.coupon_rate * 100, 1),
                "promo": bool(pd.Timestamp("2026-03-01") <= i <= pd.Timestamp("2026-03-31"))} for i, r in g.iterrows()])

# 2) 월별 (2026-01 ~ 2026-05)
n = df[(df["월"] >= "2026-01") & (df["월"] <= "2026-05")]
rows = []
for m, x in n.groupby("월"):
    rows.append({"month": str(m), "orders": len(x), "daily_avg": round(len(x) / m.days_in_month, 1),
                 "coupon_avg": round(x["쿠폰할인액"].mean()), "cm": int(x["공헌이익"].sum()),
                 "cm_per_order": round(x["공헌이익"].mean()), "loss_pct": round((x["공헌이익"] < 0).mean() * 100, 1),
                 "new_pct": round((x["신규_재구매"] == "신규").mean() * 100, 1), "cancel_pct": round(x["cn"].mean() * 100, 1)})
dump("monthly", rows)

# 3) 증분 효과 (인접월 보간 baseline)
mon = df.groupby("월").agg(o=("주문ID", "size"), cm=("공헌이익", "sum"))
base = (mon.loc["2026-02", "o"] / 28 + mon.loc["2026-04", "o"] / 30) / 2 * 31
cmn = df[df["월"].isin([pd.Period("2026-02"), pd.Period("2026-04")])]["공헌이익"].mean()
act, acm, cost = int(mon.loc["2026-03", "o"]), int(mon.loc["2026-03", "cm"]), int(promo["쿠폰할인액"].sum())
dump("impact", [{"baseline_orders": round(base), "actual_orders": act, "incr_orders": round(act - base),
                 "incr_pct": round((act / base - 1) * 100, 1), "cm_per_order_normal": round(cmn),
                 "baseline_cm": round(base * cmn), "actual_cm": acm, "cm_gap": round(acm - base * cmn),
                 "coupon_cost": cost, "cost_per_incr": round(cost / (act - base)),
                 "coupon_avg": round(promo["쿠폰할인액"].mean()), "fee_avg_normal": round(df[df["월"] == pd.Period("2026-04")]["플랫폼수수료"].mean())}])

# 4) 쿠폰군
def arm(c):
    return {0: "쿠폰 없음", 10000: "1만 원", 12000: "1.2만 원", 15000: "1.5만 원"}.get(c, "35% 상한")
pr = promo.assign(arm=promo["쿠폰할인액"].map(arm))
order = ["쿠폰 없음", "1만 원", "1.2만 원", "1.5만 원", "35% 상한"]
dump("arms", [{"arm": a, "orders": len(x), "aov": round(x["정가총액"].mean()), "coupon_avg": round(x["쿠폰할인액"].mean()),
               "cm_per_order": round(x["공헌이익"].mean()), "loss_pct": round((x["공헌이익"] < 0).mean() * 100, 1),
               "cancel_pct": round(x["cn"].mean() * 100, 1), "new_pct": round((x["신규_재구매"] == "신규").mean() * 100, 1)}
              for a in order for x in [pr[pr["arm"] == a]]])

# 5) 세그먼트 증가율 (3월 vs 2·4월 평균)
ref = df[df["월"].isin([pd.Period("2026-02"), pd.Period("2026-04")])]
rows = []
for dim in ["신규_재구매", "유입채널"]:
    b = ref.groupby(dim).size() / 2; mm = promo.groupby(dim).size()
    for k in mm.sort_values(ascending=False).index:
        rows.append({"dim": dim, "segment": k, "base": round(b[k], 1), "march": int(mm[k]), "growth_pct": round((mm[k] / b[k] - 1) * 100, 1)})
dump("growth", rows)

# 6) 신규 코호트 90일 재구매
first = df.sort_values("주문일자").groupby("회원ID")["주문일자"].first().rename("f")
d2 = df.join(first, on="회원ID"); d2["e"] = (d2["주문일자"] - d2["f"]).dt.days
rep = d2[(d2["e"] > 0) & (d2["e"] <= 90)]
r90 = rep.groupby("회원ID").agg(n=("주문ID", "size"), cm=("공헌이익", "sum"))
f = first.to_frame(); f["c"] = f["f"].dt.to_period("M"); f = f.join(r90).fillna(0)
f = f[(f["c"] >= "2025-10") & (f["c"] <= "2026-08")]
dump("cohort", [{"cohort": str(c), "new_users": len(x), "repurchase_pct": round((x["n"] > 0).mean() * 100, 1),
                 "cm_90d": round(x["cm"].mean())} for c, x in f.groupby("c")])
