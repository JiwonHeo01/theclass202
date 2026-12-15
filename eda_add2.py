import pandas as pd, numpy as np
o=pd.read_csv("TheClass202.csv",parse_dates=["주문일자"])
x=pd.read_excel("TheClass202_add.xlsx",sheet_name=None)
fn=x["01_퍼널로그_일별"]; ss=x["04_클래스회차"]; mp=x["05_주문_회차매핑"]; cm=x["03_클래스마스터"]
fn["일자"]=pd.to_datetime(fn["일자"]); fn["월"]=fn.일자.dt.to_period("M")
fn["기간"]=np.where(fn.월.astype(str).isin(["2026-06","2026-07","2026-08"]),"6~8월",np.where(fn.월.astype(str).isin(["2026-04","2026-05","2026-09","2026-10"]),"앞뒤(4,5,9,10월)","기타"))
g=fn.groupby(["기간","디바이스"])[["예약시작","주문완료"]].sum(); g["결제완료율"]=g.주문완료/g.예약시작*100; print(g.round(1))
# 6~8월 손실 주문 추정: 예약시작 × (평시 결제율 - 실제)
s=fn[fn.기간=="6~8월"].groupby("디바이스")[["예약시작","주문완료"]].sum()
base=fn[fn.기간.str.startswith("앞뒤")].groupby("디바이스")[["예약시작","주문완료"]].sum(); br=base.주문완료/base.예약시작
s["놓친주문"]=s.예약시작*br-s.주문완료; print(s.round(0), "합",s.놓친주문.sum().round(0))
aov=o[o.주문상태!="취소"].공헌이익.mean(); print("주문당 공헌이익(비취소)",round(aov), "놓친 공헌",round(s.놓친주문.sum()*aov*0.89))
print(fn.groupby(["월","디바이스"]).apply(lambda d:d.주문완료.sum()/d.예약시작.sum()*100).unstack().round(1).loc["2026-04":"2026-10"])
# Web 취소사유
c=o[o.주문상태=="취소"]; print(pd.crosstab(c.디바이스,c.취소사유,normalize="index").round(3))
d=o[o.주문상태!="예약확정"]; print(d.groupby("디바이스").apply(lambda q:pd.Series({"취소":(q.주문상태=="취소").mean(),"노쇼":(q.주문상태=="노쇼").mean(),"일정변경취소":((q.취소사유=="일정변경")).mean()})).round(3))
# 점유율별 취소(폐강 회차 제외, 고객사유만)
om=o.merge(mp,on="주문ID").merge(ss,on="회차ID",suffixes=("","_s"))
om=om[(om.회차상태=="진행완료")]
om["점유"]=pd.cut(om.예약인원/om.정원,[-.01,.3,.5,.7,.9,1.0])
print(om.groupby("점유").agg(n=("주문ID","size"),취소=("주문상태",lambda s:(s=="취소").mean()),노쇼=("주문상태",lambda s:(s=="노쇼").mean())).round(3))
# 주말 만석 & 대기 / 평일 폐강
ss["수강일"]=pd.to_datetime(ss.수강일); s2=ss[ss.회차상태!="모집중"].merge(cm[["클래스ID","카테고리","1인정가"]],on="클래스ID")
s2["주말"]=s2.요일.isin(["토","일"]); s2["만석"]=s2.예약인원>=s2.정원
print(s2.groupby(["주말","시작시간"]).agg(회차=("회차ID","size"),폐강=("회차상태",lambda s:s.str.startswith("폐강").mean()),만석=("만석","mean"),대기=("대기신청수","sum"),평균예약=("예약인원","mean")).round(3))
w=s2[s2.대기신청수>0]; print("대기 있는 회차",len(w),"대기합",w.대기신청수.sum(),"정가가치",(w.대기신청수*w["1인정가"]).sum(),"수수료(13.5%)",(w.대기신청수*w["1인정가"]*0.135).sum().round(0))
print(s2[s2.주말].groupby("카테고리").agg(만석=("만석","mean"),대기=("대기신청수","sum")).round(3))
# 폐강 원인: 평일 회차 수 비중
print("평일 회차 비중",(~s2.주말).mean().round(3),"평일 예약인원 비중",(s2[~s2.주말].예약인원.sum()/s2.예약인원.sum()).round(3))
# 액티비티 정원9 최소4
print(cm.groupby("카테고리")[["정원","최소개설인원","1인정가"]].mean().round(1))
