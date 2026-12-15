import pandas as pd, numpy as np
o=pd.read_csv("TheClass202.csv",parse_dates=["주문일자","수강예정일"])
o["리드타임"]=(o.수강예정일-o.주문일자).dt.days
x=pd.read_excel("TheClass202_add.xlsx",sheet_name=None)
fn=x["01_퍼널로그_일별"]; mk=x["02_마케팅비_일별캠페인"]; ss=x["04_클래스회차"]; mp=x["05_주문_회차매핑"]; cm=x["03_클래스마스터"]
voc=pd.read_excel("TheClass202_VoC.xlsx",sheet_name="06_VOC_정성데이터")
for d,c in [(fn,"일자"),(mk,"일자"),(ss,"수강일"),(voc,"작성일")]: d[c]=pd.to_datetime(d[c])
import sys
if 0: pass
print("### 2 일정변경")
d=o[o.주문상태!="예약확정"]; cc=o[o.주문상태=="취소"]
iv=cc[cc.취소사유=="일정변경"]; print("일정변경 취소",len(iv),"취소 중",round(len(iv)/len(cc),3),"전체주문 중",round(len(iv)/len(d),4))
print("놓친 수수료(정가*수수료율 추정)",(iv.정가총액*0.135).sum().round(0), "정가합",iv.정가총액.sum())
print(iv.groupby("디바이스").size(), (iv.groupby("디바이스").size()/d.groupby("디바이스").size()).round(4))
print("리드타임",iv.리드타임.describe().round(1)); print("전체 리드타임 중앙",d.리드타임.median())
cs=voc[voc.출처=="취소설문"]; iv2=cs[cs.문의유형=="일정변경"]
print("설문 일정변경",len(iv2),"변경 안돼서",iv2.내용.str.contains("변경|바꾸|옮기").sum(), "웹 언급",iv2.내용.str.contains("웹").sum(),"앱 깔기",iv2.내용.str.contains("앱").sum())
q=voc[(voc.출처=="CS문의")&(voc.문의유형=="일정변경")]; print("CS 일정변경",len(q),q.디바이스.value_counts().to_dict(),"웹 메뉴/방법 언급",q.내용.str.contains("웹|메뉴|방법|앱에서만").sum(),"응답중앙",q.첫응답시간_시간.median(),"미해결",(q.처리상태=="미해결").mean().round(3))
print(q.내용.sample(6,random_state=3).tolist()); print(iv2.내용.drop_duplicates().head(8).tolist())
# 노쇼도? 노쇼 리드타임
print("노쇼",(d.주문상태=="노쇼").sum(), "노쇼 VoC", voc[voc.문의유형=="노쇼환불"].내용.head(4).tolist())
# 기기별 취소율 월별
print(d.assign(일변=(d.취소사유=="일정변경")).groupby("디바이스").일변.mean().round(4))
print("### 3 마케팅")
mk["월"]=mk.일자.dt.to_period("M"); o["월"]=o.주문일자.dt.to_period("M")
print(mk.groupby(["유입채널","캠페인명"]).집행비용.sum())
y=mk.assign(연=mk.일자.dt.year).groupby(["연","유입채널"]).집행비용.sum().unstack(); print(y); print((y.T/y.sum(1)).T.round(3))
oy=o.assign(연=o.주문일자.dt.year)
n=oy[oy.신규_재구매=="신규"].groupby(["연","유입채널"]).size().unstack(); print(n)
print((y/n).round(0))
nc=oy[oy.주문상태!="취소"].groupby(["연","유입채널"]).공헌이익.sum().unstack(); print((nc/y).round(2))
# 신규 고객 90일 공헌(채널별)로 LTV 대비 비용
f=o.sort_values("주문일자").groupby("회원ID").first()[["주문일자","유입채널"]]
oo=o.merge(f.rename(columns={"주문일자":"첫","유입채널":"첫채널"}),on="회원ID")
oo=oo[(oo.주문일자-oo.첫).dt.days<=180]
ltv=oo[oo.주문상태!="취소"].groupby("첫채널").공헌이익.sum()/f.groupby("유입채널").size()
cac=mk.groupby("유입채널").집행비용.sum()/o[o.신규_재구매=="신규"].groupby("유입채널").size()
print(pd.DataFrame({"신규당180일공헌":ltv.round(0),"신규당비용":cac.round(0)}))
print("인스타 쿠폰사용률",o[o.유입채널=="인스타그램"].쿠폰할인액.gt(0).mean().round(3))
print("### 4 안드로이드")
a=fn[fn.디바이스=="Android"].groupby("일자")[["예약시작","주문완료"]].sum(); a["율"]=a.주문완료/a.예약시작
r=a.율.rolling(1).mean(); bad=a[(a.index>="2026-05-15")&(a.index<="2026-09-15")]
print(bad.율.resample("W").mean().round(3))
lo=a[a.율<0.45]; print("결제율 45% 미만 첫날/마지막날",lo.index.min(),lo.index.max(),"일수",len(lo))
w=fn[(fn.일자>=lo.index.min())&(fn.일자<=lo.index.max())]
print(w.groupby("디바이스")[["방문수","예약시작","주문완료"]].sum())
z=voc[(voc.문의유형=="결제오류")]; print(z.작성일.min(),z.작성일.max(),z.디바이스.value_counts().to_dict(),z.처리상태.value_counts().to_dict(),z.첫응답시간_시간.median())
print(z.내용.drop_duplicates().head(8).tolist())
print("다른 유형 미해결률",voc[(voc.출처=="CS문의")&(voc.문의유형!="결제오류")].처리상태.eq("미해결").mean().round(3),"결제오류 미해결",z.처리상태.eq("미해결").mean().round(3))
ao=o[(o.디바이스=="Android")]; print(ao.groupby("월").size().loc["2026-04":"2026-10"])
print(o[o.월.astype(str).isin(["2026-06","2026-07","2026-08"])].groupby("디바이스").size())
