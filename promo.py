"""2026년 3월 쿠폰 프로모션 분석"""
import sys
from pathlib import Path

import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.stdout.reconfigure(encoding="utf-8")
pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 50)
plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False

BASE = Path(__file__).parent
OUT = BASE / "eda_output"
OUT.mkdir(exist_ok=True)

df = pd.read_csv(BASE / "theclass202.csv", parse_dates=["주문일자", "수강예정일"])
df["월"] = df["주문일자"].dt.to_period("M")
df["리드타임"] = (df["수강예정일"] - df["주문일자"]).dt.days
df["취소노쇼"] = df["주문상태"].isin(["취소", "노쇼"]).astype(float)
df.loc[df["주문상태"] == "예약확정", "취소노쇼"] = float("nan")
df["적자"] = (df["공헌이익"] < 0).astype(int)

P0, P1 = pd.Timestamp("2026-03-01"), pd.Timestamp("2026-03-31")
promo = df[(df["주문일자"] >= P0) & (df["주문일자"] <= P1)].copy()


def arm(c):
    if c == 0:
        return "0_쿠폰없음"
    if c in (10000, 12000, 15000):
        return f"{c // 1000}k"
    return "상한적용"


promo["쿠폰군"] = promo["쿠폰할인액"].map(arm)


def section(t):
    print(f"\n{'=' * 70}\n{t}\n{'=' * 70}")


def kpi(g):
    return pd.Series({
        "주문수": len(g),
        "객단가(정가)": g["정가총액"].mean(),
        "평균쿠폰": g["쿠폰할인액"].mean(),
        "실결제합": g["실결제금액"].sum(),
        "공헌이익합": g["공헌이익"].sum(),
        "주문당공헌이익": g["공헌이익"].mean(),
        "적자주문(%)": g["적자"].mean() * 100,
        "신규비중(%)": (g["신규_재구매"] == "신규").mean() * 100,
        "평균인원": g["수강인원"].mean(),
        "취소노쇼(%)": g["취소노쇼"].mean() * 100,
        "평균평점": g["평점"].mean(),
        "리드타임": g["리드타임"].mean(),
    })


# ---------------------------------------------------------------------------
section("1. 프로모션 구조")
print("기간:", promo["주문일자"].min().date(), "~", promo["주문일자"].max().date())
print(promo["쿠폰군"].value_counts().sort_index())
cap = promo[promo["쿠폰군"] == "상한적용"]
print("\n상한적용 건: 쿠폰/정가 비율 =", (cap["쿠폰할인액"] / cap["정가총액"]).round(3).unique())
print("-> 정액 쿠폰이 정가의 35%를 넘으면 35%로 제한된 것으로 보임")

# ---------------------------------------------------------------------------
section("2. 전후 비교 (2026-01 ~ 2026-05)")
near = df[(df["월"] >= "2026-01") & (df["월"] <= "2026-05")]
tbl = near.groupby("월").apply(kpi, include_groups=False)
tbl.insert(1, "일평균주문", near.groupby("월").size() / near.groupby("월")["주문일자"].apply(lambda s: s.dt.days_in_month.iloc[0]))
print(tbl.round(1).to_string())

# ---------------------------------------------------------------------------
section("3. 증분 효과 추정 (baseline 대비)")
mon = df.groupby("월").agg(주문=("주문ID", "size"), 공헌=("공헌이익", "sum"))
# 방법 A: 2026-02, 2026-04 일평균의 평균 x 31일
dA = (mon.loc["2026-02", "주문"] / 28 + mon.loc["2026-04", "주문"] / 30) / 2 * 31
# 방법 B: 2025년 계절성 (3월 / 2·4월 평균) 을 2026년 2·4월 평균에 적용
s25 = mon.loc["2025-03", "주문"] / ((mon.loc["2025-02", "주문"] + mon.loc["2025-04", "주문"]) / 2)
dB = (mon.loc["2026-02", "주문"] + mon.loc["2026-04", "주문"]) / 2 * s25
cm_normal = df[(df["월"].isin([pd.Period("2026-02"), pd.Period("2026-04")]))]["공헌이익"].mean()
actual_n, actual_cm = mon.loc["2026-03", "주문"], mon.loc["2026-03", "공헌"]
coupon_cost = promo["쿠폰할인액"].sum()
for name, base in [("A(인접월 보간)", dA), ("B(2025 계절성)", dB)]:
    base_cm = base * cm_normal
    print(f"\n[{name}] baseline 주문 {base:,.0f}건")
    print(f"  증분 주문: {actual_n - base:,.0f}건 (+{(actual_n / base - 1) * 100:.1f}%)")
    print(f"  baseline 공헌이익(평시 주문당 {cm_normal:,.0f}원): {base_cm:,.0f}원")
    print(f"  실제 공헌이익: {actual_cm:,.0f}원 -> 차이 {actual_cm - base_cm:,.0f}원")
    print(f"  증분 주문 1건당 쿠폰비용: {coupon_cost / (actual_n - base):,.0f}원")
print(f"\n총 쿠폰 비용: {coupon_cost:,.0f}원")
print(f"주문당 평시 수수료 {df[df['월'] == pd.Period('2026-04')]['플랫폼수수료'].mean():,.0f}원 vs 3월 평균 쿠폰 {promo['쿠폰할인액'].mean():,.0f}원")

# ---------------------------------------------------------------------------
section("4. 쿠폰 금액군별 비교 (3월 내부)")
arms = promo.groupby("쿠폰군").apply(kpi, include_groups=False)
print(arms.round(1).to_string())
print("\n쿠폰군별 카테고리 비중(%):")
print((pd.crosstab(promo["쿠폰군"], promo["카테고리"], normalize="index") * 100).round(1).to_string())
print("\n쿠폰군별 유입채널 비중(%):")
print((pd.crosstab(promo["쿠폰군"], promo["유입채널"], normalize="index") * 100).round(1).to_string())

# ---------------------------------------------------------------------------
section("5. 누가 늘었나 (3월 vs 2·4월 평균, 세그먼트별 주문수 증가율)")
ref = df[df["월"].isin([pd.Period("2026-02"), pd.Period("2026-04")])]
for c in ["신규_재구매", "유입채널", "카테고리", "연령대", "디바이스"]:
    t = pd.DataFrame({"2·4월평균": ref.groupby(c).size() / 2, "3월": promo.groupby(c).size()})
    t["증가율(%)"] = (t["3월"] / t["2·4월평균"] - 1) * 100
    t["3월 비중(%)"] = t["3월"] / t["3월"].sum() * 100
    print(f"\n[{c}]")
    print(t.sort_values("증가율(%)", ascending=False).round(1).to_string())

# ---------------------------------------------------------------------------
section("6. 신규 고객 코호트 잔존 (첫 주문 후 90일 내 재구매)")
first = df.sort_values("주문일자").groupby("회원ID").first()[["주문일자", "쿠폰할인액"]]
first.columns = ["첫주문일", "첫쿠폰"]
d2 = df.merge(first, left_on="회원ID", right_index=True)
d2["경과일"] = (d2["주문일자"] - d2["첫주문일"]).dt.days
rep = d2[(d2["경과일"] > 0) & (d2["경과일"] <= 90)]
first["90일재구매"] = first.index.isin(rep["회원ID"])
first["90일주문수"] = rep.groupby("회원ID").size().reindex(first.index).fillna(0)
first["90일공헌이익"] = rep.groupby("회원ID")["공헌이익"].sum().reindex(first.index).fillna(0)
first["코호트"] = first["첫주문일"].dt.to_period("M")
coh = first[(first["코호트"] >= "2025-10") & (first["코호트"] <= "2026-08")]
ct = coh.groupby("코호트").agg(신규수=("첫주문일", "size"), 재구매율=("90일재구매", "mean"),
                              인당추가주문=("90일주문수", "mean"), 인당추가공헌=("90일공헌이익", "mean"))
ct["재구매율"] *= 100
print(ct.round(2).to_string())

mc = first[first["코호트"] == "2026-03"].copy()
mc["쿠폰군"] = mc["첫쿠폰"].map(arm)
print("\n3월 신규의 첫 주문 쿠폰군별 90일 재구매:")
print(mc.groupby("쿠폰군").agg(신규수=("첫주문일", "size"), 재구매율=("90일재구매", "mean"),
                              인당추가주문=("90일주문수", "mean"), 인당추가공헌=("90일공헌이익", "mean")).round(3).to_string())

# ---------------------------------------------------------------------------
section("7. 기존 고객 수요 당겨쓰기 여부")
# 1~2월에 구매 이력이 있는 기존 고객의 월별 주문 빈도
old = df[df["주문일자"] < P0].groupby("회원ID").size().index
o = df[df["회원ID"].isin(old) & (df["월"] >= "2025-12") & (df["월"] <= "2026-06")]
print("기존 고객(3월 이전 구매자) 월별 주문수:")
print(o.groupby("월").size().to_string())
print("\n3월 주문의 수강예정월 분포:")
print(promo["수강예정일"].dt.to_period("M").value_counts().sort_index().to_string())

# ---------------------------------------------------------------------------
# 차트
daily = df[(df["주문일자"] >= "2026-01-15") & (df["주문일자"] <= "2026-04-30")].groupby("주문일자").agg(
    주문=("주문ID", "size"), 공헌=("공헌이익", "sum"))
fig, ax = plt.subplots(2, 1, figsize=(13, 7), sharex=True)
daily["주문"].rolling(7, center=True).mean().plot(ax=ax[0], title="일별 주문수 (7일 이동평균)")
(daily["공헌"] / 1e6).rolling(7, center=True).mean().plot(ax=ax[1], color="C3", title="일별 공헌이익 (백만원, 7일 이동평균)")
for a in ax:
    a.axvspan(P0, P1, color="orange", alpha=0.15, label="프로모션")
    a.legend()
plt.tight_layout(); plt.savefig(OUT / "05_프로모션_일별추이.png", dpi=120); plt.close()

a4 = arms.drop(index="상한적용", errors="ignore")
fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
a4["주문당공헌이익"].plot.bar(ax=axes[0], title="쿠폰군별 주문당 공헌이익(원)", color="C0")
a4["적자주문(%)"].plot.bar(ax=axes[1], title="쿠폰군별 적자주문 비율(%)", color="C3")
a4["신규비중(%)"].plot.bar(ax=axes[2], title="쿠폰군별 신규 비중(%)", color="C2")
for a in axes:
    a.tick_params(axis="x", rotation=0)
plt.tight_layout(); plt.savefig(OUT / "06_쿠폰군비교.png", dpi=120); plt.close()

ct["재구매율"].plot.bar(figsize=(10, 4), title="신규 코호트별 90일 재구매율(%)",
                       color=["C1" if str(i) == "2026-03" else "C0" for i in ct.index])
plt.tight_layout(); plt.savefig(OUT / "07_코호트재구매.png", dpi=120); plt.close()
print(f"\n차트 저장: {OUT}")
