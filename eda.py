"""theclass202.csv 탐색적 데이터 분석(EDA)"""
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
df["리드타임"] = (df["수강예정일"] - df["주문일자"]).dt.days
df["주문월"] = df["주문일자"].dt.to_period("M")
# 예약확정(미래 수강)은 결과 미확정이므로 취소율 분모에서 제외
df["취소노쇼"] = df["주문상태"].isin(["취소", "노쇼"]).astype(float)
df.loc[df["주문상태"] == "예약확정", "취소노쇼"] = float("nan")


def section(t):
    print(f"\n{'=' * 70}\n{t}\n{'=' * 70}")


section("1. 기본 정보")
print("shape:", df.shape)
print(df.dtypes)
print("\n기간:", df["주문일자"].min().date(), "~", df["주문일자"].max().date())
print("주문ID 중복:", df["주문ID"].duplicated().sum())
print("고유 회원:", df["회원ID"].nunique(), "/ 고유 클래스:", df["클래스ID"].nunique())

section("2. 결측치")
na = df.isna().sum()
print(pd.DataFrame({"결측수": na, "비율(%)": (na / len(df) * 100).round(2)})[na > 0])

section("3. 수치형 요약")
num = ["수강인원", "정가총액", "쿠폰할인액", "실결제금액", "플랫폼수수료", "공헌이익", "평점", "리드타임"]
print(df[num].describe().T.round(1))

section("4. 범주형 분포")
cats = ["성별", "연령대", "신규_재구매", "유입채널", "디바이스", "카테고리", "지역", "수강요일", "주문상태", "취소사유"]
for c in cats:
    vc = df[c].value_counts(dropna=False)
    print(f"\n[{c}]")
    print(pd.DataFrame({"건수": vc, "비율(%)": (vc / len(df) * 100).round(1)}).to_string())

section("5. 데이터 정합성 체크")
print("정가-쿠폰 != 실결제:", (df["정가총액"] - df["쿠폰할인액"] != df["실결제금액"]).sum())
print("실결제 <= 0:", (df["실결제금액"] <= 0).sum())
print("공헌이익 < 0:", (df["공헌이익"] < 0).sum())
print("수강예정일 < 주문일자:", (df["리드타임"] < 0).sum())
print("수수료율 분포:\n", (df["플랫폼수수료"] / df["실결제금액"]).round(3).value_counts().head(10))
print("공헌이익 == 수수료 - 쿠폰:", (df["공헌이익"] == df["플랫폼수수료"] - df["쿠폰할인액"]).mean().round(4))
print("취소인데 취소사유 없음:", ((df["주문상태"] != "수강완료") & df["취소사유"].isna()).sum())
print("수강완료인데 취소사유 있음:", ((df["주문상태"] == "수강완료") & df["취소사유"].notna()).sum())
print("취소 건 공헌이익==0:", (df.loc[df["주문상태"] == "취소", "공헌이익"] == 0).mean().round(4))
nc = df["주문상태"] != "취소"
print("비취소 건 공헌이익 == 수수료 - 쿠폰:", (df.loc[nc, "공헌이익"] == df.loc[nc, "플랫폼수수료"] - df.loc[nc, "쿠폰할인액"]).mean().round(4))
print("공헌이익<0 상태별:\n", df.loc[df["공헌이익"] < 0, "주문상태"].value_counts())
print("평점 있는 주문 상태:\n", df.loc[df["평점"].notna(), "주문상태"].value_counts())

section("6. 월별 추이")
m = df.groupby("주문월").agg(주문수=("주문ID", "count"), 매출=("실결제금액", "sum"),
                            공헌이익=("공헌이익", "sum"), 평균객단가=("실결제금액", "mean"))
m["취소율(%)"] = (df.groupby("주문월")["취소노쇼"].mean() * 100).round(1)
m["평균쿠폰"] = df.groupby("주문월")["쿠폰할인액"].mean().round(0)
print(m.round(0))

section("7. 세그먼트별 핵심 지표")
def seg(col):
    g = df.groupby(col).agg(주문수=("주문ID", "count"), 매출합=("실결제금액", "sum"),
                            객단가=("실결제금액", "mean"), 공헌이익합=("공헌이익", "sum"),
                            평균평점=("평점", "mean"), 쿠폰사용률=("쿠폰할인액", lambda s: (s > 0).mean() * 100))
    g["이익률(%)"] = g["공헌이익합"] / g["매출합"] * 100
    g["취소율(%)"] = df.groupby(col)["취소노쇼"].mean() * 100
    return g.sort_values("매출합", ascending=False).round(1)

for c in ["카테고리", "유입채널", "연령대", "지역", "신규_재구매", "디바이스"]:
    print(f"\n[{c}]")
    print(seg(c).to_string())

section("8. 회원 구매 빈도")
uc = df.groupby("회원ID").size()
print(uc.describe().round(2))
print("2회 이상 구매 회원 비율(%):", round((uc >= 2).mean() * 100, 1))

section("9. 클래스 집중도")
cs = df.groupby("클래스ID")["실결제금액"].sum().sort_values(ascending=False)
print("상위 10% 클래스 매출 비중(%):", round(cs.head(int(len(cs) * 0.1)).sum() / cs.sum() * 100, 1))
print(cs.head(10))

section("10. 수치형 상관관계")
print(df[num].corr().round(2))

# ---------- 시각화 ----------
fig, ax = plt.subplots(2, 1, figsize=(12, 7), sharex=True)
m["주문수"].plot(ax=ax[0], marker="o", title="월별 주문수")
(m["매출"] / 1e6).plot(ax=ax[1], marker="o", color="C1", title="월별 매출 (백만원)")
plt.tight_layout(); plt.savefig(OUT / "01_월별추이.png", dpi=120); plt.close()

fig, axes = plt.subplots(2, 3, figsize=(16, 9))
for a, c in zip(axes.flat, ["카테고리", "유입채널", "연령대", "지역", "디바이스", "주문상태"]):
    df[c].value_counts().sort_values().plot.barh(ax=a, title=c)
plt.tight_layout(); plt.savefig(OUT / "02_범주형분포.png", dpi=120); plt.close()

fig, axes = plt.subplots(1, 3, figsize=(16, 4.5))
df["실결제금액"].plot.hist(bins=60, ax=axes[0], title="실결제금액 분포")
df["평점"].dropna().value_counts().sort_index().plot.bar(ax=axes[1], title="평점 분포")
df["리드타임"].plot.hist(bins=40, ax=axes[2], title="리드타임(일) 분포")
plt.tight_layout(); plt.savefig(OUT / "03_수치형분포.png", dpi=120); plt.close()

cat = seg("카테고리")
fig, axes = plt.subplots(1, 2, figsize=(15, 5))
(cat["매출합"] / 1e6).sort_values().plot.barh(ax=axes[0], title="카테고리별 매출 (백만원)")
cat["취소율(%)"].sort_values().plot.barh(ax=axes[1], color="C3", title="카테고리별 취소율(%)")
plt.tight_layout(); plt.savefig(OUT / "04_카테고리.png", dpi=120); plt.close()

print(f"\n차트 저장 위치: {OUT}")
