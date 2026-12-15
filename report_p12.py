import pandas as pd, numpy as np, json, re
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
fm.fontManager.addfont("C:/Windows/Fonts/malgun.ttf"); fm.fontManager.addfont("C:/Windows/Fonts/malgunbd.ttf")
plt.rcParams.update({"font.family":"Malgun Gothic","axes.unicode_minus":False,"font.size":9,
  "axes.spines.top":False,"axes.spines.right":False,"axes.spines.left":False,"axes.edgecolor":"#9AA5B1",
  "axes.grid":True,"axes.grid.axis":"y","grid.color":"#E4E7EB","grid.linewidth":0.6,"axes.axisbelow":True,
  "xtick.color":"#3E4C59","ytick.color":"#7B8794","axes.labelcolor":"#52606D"})
BLUE="#2F5D8A"; ACC="#B4500F"; GRAY="#B8C2CC"; INK="#1F2933"
OUT="report_p12/"
o=pd.read_csv("TheClass202.csv",parse_dates=["주문일자","수강예정일"])
x=pd.read_excel("TheClass202_add.xlsx",sheet_name=None)
ss=x["04_클래스회차"]; cm=x["03_클래스마스터"]; ss["수강일"]=pd.to_datetime(ss.수강일)
v=pd.read_pickle("voc_core.pkl")
N={}
def save(fig,name): fig.savefig(OUT+name,dpi=220,bbox_inches="tight"); plt.close(fig)
def lab(ax,bars,fmt,color=INK,dy=0):
    for b in bars:
        h=b.get_height(); ax.annotate(fmt(h),(b.get_x()+b.get_width()/2,h),xytext=(0,2+dy),textcoords="offset points",ha="center",va="bottom",fontsize=8,color=color)

# ===== 문제 1 =====
s=ss[ss.회차상태!="모집중"].merge(cm[["클래스ID","카테고리","1인정가"]],on="클래스ID")
s["폐강"]=s.회차상태.str.startswith("폐강"); s["주말"]=s.요일.isin(["토","일"])
days=["월","화","수","목","금","토","일"]
d=s.groupby("요일").agg(회차=("회차ID","size"),좌석=("정원","sum"),예약=("예약인원","sum"),폐강=("폐강","mean"),대기=("대기신청수","sum")).reindex(days)
d["회차비중"]=d.회차/d.회차.sum()*100; d["예약비중"]=d.예약/d.예약.sum()*100; d["좌석점유"]=d.예약/d.좌석*100
N["p1_day"]=d.round(2).reset_index().to_dict("records")
# C1 회차 비중 vs 예약 비중
fig,ax=plt.subplots(figsize=(6.6,2.6)); xx=np.arange(7); w=0.38
b1=ax.bar(xx-w/2,d.회차비중,w,color=GRAY,label="열린 회차 비중"); b2=ax.bar(xx+w/2,d.예약비중,w,color=BLUE,label="실제 예약 인원 비중")
lab(ax,b1,lambda h:f"{h:.0f}%",color="#52606D"); lab(ax,b2,lambda h:f"{h:.0f}%")
ax.set_xticks(xx,[f"{a}요일" for a in days]); ax.set_ylabel("전체 대비 %"); ax.set_ylim(0,42)
ax.legend(frameon=False,loc="upper left",fontsize=8); save(fig,"c1_supply_demand.png")
# C2 시간대별 폐강률 & 대기
s["슬롯"]=np.where(s.주말,"주말 ","평일 ")+s.시작시간.astype(str)
order=["평일 10:30","평일 19:00","주말 11:00","주말 14:00","주말 16:30"]
t=s.groupby("슬롯").agg(회차=("회차ID","size"),폐강률=("폐강","mean"),대기=("대기신청수","sum"),만석=("예약인원",lambda q:0)).reindex(order)
t["만석률"]=s.assign(f=s.예약인원>=s.정원).groupby("슬롯").f.mean().reindex(order); t["폐강률"]*=100; t["만석률"]*=100
t["회차당대기"]=t.대기/t.회차
N["p1_slot"]=t.round(3).reset_index().to_dict("records")
fig,axs=plt.subplots(1,2,figsize=(6.6,2.6))
cols=[ACC if k.startswith("평일") else GRAY for k in order]
b=axs[0].bar(range(5),t.폐강률,color=cols); lab(axs[0],b,lambda h:f"{h:.0f}%"); axs[0].set_title("폐강률",fontsize=9.5,loc="left",color=INK)
axs[0].set_xticks(range(5),[k.replace(" ","\n") for k in order]); axs[0].set_ylim(0,52)
cols2=[BLUE if k.startswith("주말") else GRAY for k in order]
b=axs[1].bar(range(5),t.만석률,color=cols2); lab(axs[1],b,lambda h:f"{h:.0f}%"); axs[1].set_title("만석 비율 (정원이 다 찬 회차)",fontsize=9.5,loc="left",color=INK)
axs[1].set_xticks(range(5),[k.replace(" ","\n") for k in order]); axs[1].set_ylim(0,26)
fig.tight_layout(w_pad=2); save(fig,"c2_slot.png")
# C3 분기별 주말 대기 / 평일 폐강률
s["분기"]=s.수강일.dt.to_period("Q").astype(str)
q=s[s.분기<"2026Q4"].groupby(["분기","주말"]).agg(대기=("대기신청수","sum"),폐강=("폐강","mean")).unstack()
N["p1_q"]={"주말대기":q[("대기",True)].to_dict(),"평일폐강":(q[("폐강",False)]*100).round(1).to_dict()}
ql=[a.replace("20","",1).replace("Q","년 ")+"분기" for a in q.index]
fig,axs=plt.subplots(1,2,figsize=(6.6,2.5))
b=axs[0].bar(range(len(q)),q[("대기",True)],color=BLUE); lab(axs[0],b,lambda h:f"{h:,.0f}")
axs[0].set_title("주말 회차 대기 신청 (명)",fontsize=9.5,loc="left",color=INK); axs[0].set_xticks(range(len(q)),ql,rotation=45,ha="right",fontsize=7.5); axs[0].set_ylim(0,3000)
b=axs[1].bar(range(len(q)),q[("폐강",False)]*100,color=ACC); lab(axs[1],b,lambda h:f"{h:.0f}%")
axs[1].set_title("평일 회차 폐강률",fontsize=9.5,loc="left",color=INK); axs[1].set_xticks(range(len(q)),ql,rotation=45,ha="right",fontsize=7.5); axs[1].set_ylim(0,60)
fig.tight_layout(w_pad=2); save(fig,"c3_trend.png")
# 기타 숫자
cl=s.groupby(["클래스ID","주말"]).agg(대기=("대기신청수","sum"),폐강률=("폐강","mean")).unstack()
N["p1_both"]=int(((cl[("대기",True)]>0)&(cl[("폐강률",False)]>=0.3)).sum())
N["p1_wait_total"]=int(s.대기신청수.sum()); N["p1_wait_weekend"]=int(s[s.주말].대기신청수.sum())
N["p1_wait_value"]=float((s.대기신청수*s["1인정가"]).sum())
N["p1_closed"]=int(s.폐강.sum()); N["p1_closed_weekday"]=int(s[~s.주말].폐강.sum())
N["p1_wd_seats"]=int(s[~s.주말].정원.sum()); N["p1_wd_res"]=int(s[~s.주말].예약인원.sum())
c=o[o.주문상태=="취소"]; N["p1_supply_cancel"]=c.취소사유.isin(["인원미달","호스트사정"]).sum().item()

# ===== VoC 주제 집계 =====
def cnt(mask,pat): return int((mask & v.내용.str.contains(pat)).sum())
def ex(mask,pat):
    d=v[mask & v.내용.str.contains(pat)]; d=d.assign(L=d.내용.str.len()); pure=d[d.내용.str.strip()==d.core]
    return (pure if len(pure) else d).내용.value_counts().index[0]
CS=v.출처.eq("CS문의"); RV=v.출처.eq("수강리뷰"); HF=v.출처.eq("호스트피드백"); SV=v.출처.eq("취소설문")
T1=[("CS 대기·마감",CS&v.문의유형.eq("대기·마감"),[("순번 안내가 없어 다른 곳 예약","순번"),("빈자리 알림이 늦음","알림이 너무 늦|알림이 넘 늦"),("주말 반은 항상 마감","주말 반이 항상 마감"),("토요일 오후 반 증설 요청","증설")]),
    ("CS 폐강안내",CS&v.문의유형.eq("폐강안내"),[("폐강 통보가 하루 전","하루 전에 연락"),("다른 날짜로 자동으로 옮겨 달라","자동으로 옮겨"),("평일 반은 맨날 폐강","평일 반은 맨날"),("폐강 기준을 미리 알려 달라","기준이 몇 명")]),
    ("수강리뷰",RV,[("주말 예약 경쟁이 치열","예약 경쟁"),("토요일 오전 말고 자리가 없음","토요일 오전 말고"),("평일 반이 폐강돼 주말에 옴","평일 반은 자꾸 폐강"),("평일 저녁 시간대가 없음","평일 저녁")]),
    ("호스트피드백",HF,[("평일은 폐강 반복, 주말 반 더 열고 싶음","평일 반은 열어도"),("주말 대기 많은데 공간이 좁음","주말 반 대기자가 많은데"),("최소 2명 기준에 1명 신청자 취소","최소 개설 인원"),("폐강 결정이 이틀 전이라 불만","이틀 전에 정해야"),("평일 저녁 수요 데이터 요청","직장인 수요")])]
T2=[("CS 일정변경 (모두 웹)",CS&v.문의유형.eq("일정변경"),[("PC 웹에 변경 메뉴가 안 보임","메뉴가 안 보여"),("변경 누르면 오류 페이지","오류 페이지"),("방법을 모름 (앱에서만 되나요?)","방법을 모르겠"),("예약 내역 찾기가 어려움","예약 내역 찾기")]),
    ("취소설문 (일정변경 사유)",SV&v.문의유형.eq("일정변경"),[("원하는 날짜가 다 마감","다 마감"),("변경이 안 돼서 취소","변경이 안 돼서"),("웹에서 변경을 못 찾음","못 찾아서"),("친구 일정이 바뀜 (변경 시도 없음)","친구 일정")]),
    ("CS 노쇼환불",CS&v.문의유형.eq("노쇼환불"),[("다른 날로 옮길 수 없나요","옮길 수 없나요"),("하루 전 알림을 달라","하루 전에 알림"),("리마인드 알림이 없었음","리마인드")]),
    ("취소설문 (인원미달)",SV&v.문의유형.eq("인원미달"),[("대체 날짜가 마땅치 않음","대체 날짜"),("폐강돼서 어쩔 수 없이 취소","어쩔 수 없이")]),
    ("CS 호스트취소",CS&v.문의유형.eq("호스트취소"),[("대체 일정 안내가 없음","대체 일정 안내"),("이틀 전 문자 한 통으로 취소","이틀 전에 강사"),("비슷한 클래스 추천 요청","비슷한 클래스")])]
def theme(T):
    out=[]
    for src,m,items in T:
        out.append({"src":src,"n":int(m.sum()),"items":[{"t":t,"n":cnt(m,p),"ex":ex(m,p)} for t,p in items]})
    return out
N["voc1"]=theme(T1); N["voc2"]=theme(T2)
for blk in N["voc1"]+N["voc2"]:
    print(blk["src"],blk["n"],[(i["t"],i["n"]) for i in blk["items"]])

def voc_chart(blocks,name,hl):
    rows=[(f'{b["src"]}  |  {i["t"]}',i["n"],i["t"] in hl) for b in blocks for i in b["items"]][::-1]
    fig,ax=plt.subplots(figsize=(6.6,0.27*len(rows)+0.4))
    bars=ax.barh(range(len(rows)),[r[1] for r in rows],color=[ACC if r[2] else GRAY for r in rows],height=0.7)
    ax.set_yticks(range(len(rows)),[r[0] for r in rows],fontsize=7.8); ax.grid(axis="x"); ax.grid(axis="y",visible=False)
    for b_,r in zip(bars,rows): ax.text(b_.get_width()+0.6,b_.get_y()+b_.get_height()/2,f"{r[1]}건",va="center",fontsize=7.8,color=INK)
    ax.set_xlabel("VoC 건수"); ax.tick_params(axis="y",length=0); save(fig,name)
voc_chart(N["voc1"],"c4_voc1.png",{"주말 반은 항상 마감","토요일 오후 반 증설 요청","평일 반은 맨날 폐강","주말 예약 경쟁이 치열","평일은 폐강 반복, 주말 반 더 열고 싶음","주말 대기 많은데 공간이 좁음","평일 반이 폐강돼 주말에 옴"})

# ===== 문제 2 =====
d2=o[o.주문상태!="예약확정"]
r=c.취소사유.value_counts(); N["p2_reason"]=r.to_dict(); N["p2_cancel_total"]=int(len(c))
fig,ax=plt.subplots(figsize=(6.6,2.2))
rr=r.sort_values(); bars=ax.barh(range(len(rr)),rr.values,color=[ACC if k=="일정변경" else GRAY for k in rr.index],height=0.65)
ax.set_yticks(range(len(rr)),rr.index); ax.grid(axis="x"); ax.grid(axis="y",visible=False); ax.tick_params(axis="y",length=0)
for b_,(k,val) in zip(bars,rr.items()): ax.text(val+40,b_.get_y()+b_.get_height()/2,f"{val:,}건 ({val/len(c)*100:.0f}%)",va="center",fontsize=8)
ax.set_xlim(0,5400); ax.set_xlabel("취소 건수 (2025.1~2026.11)"); save(fig,"c5_reason.png")
# C6 기기별 일정변경 취소율 + 퍼널 예약시작율
dv=d2.groupby("디바이스").apply(lambda q:(q.취소사유=="일정변경").mean()*100).reindex(["iOS","Android","Web"])
N["p2_dev"]=dv.round(2).to_dict()
fn=x["01_퍼널로그_일별"]; f=fn.groupby("디바이스")[["클래스상세조회","예약시작"]].sum(); f=(f.예약시작/f.클래스상세조회*100).reindex(["iOS","Android","Web"]); N["p2_funnel_dev"]=f.round(2).to_dict()
fig,axs=plt.subplots(1,2,figsize=(6.6,2.3))
b=axs[0].bar(range(3),dv.values,color=[GRAY,GRAY,ACC],width=0.55); lab(axs[0],b,lambda h:f"{h:.1f}%")
axs[0].set_xticks(range(3),["iOS 앱","Android 앱","웹"]); axs[0].set_ylim(0,7.5); axs[0].set_title("일정변경으로 취소된 비율",fontsize=9.5,loc="left",color=INK)
b=axs[1].bar(range(3),f.values,color=[GRAY,GRAY,ACC],width=0.55); lab(axs[1],b,lambda h:f"{h:.1f}%")
axs[1].set_xticks(range(3),["iOS 앱","Android 앱","웹"]); axs[1].set_ylim(0,14.5); axs[1].set_title("상세 페이지 본 뒤 예약을 시작한 비율",fontsize=9.5,loc="left",color=INK)
fig.tight_layout(w_pad=2); save(fig,"c6_device.png")
# C7 월별 일정변경 취소 건수 / 비율
c2=d2.assign(월=d2.주문일자.dt.to_period("M")).groupby("월").apply(lambda q:pd.Series({"n":(q.취소사유=="일정변경").sum(),"r":(q.취소사유=="일정변경").mean()*100}))
N["p2_month_r"]=[round(c2.r.min(),2),round(c2.r.max(),2)]
fig,ax=plt.subplots(figsize=(6.6,2.1))
b=ax.bar(range(len(c2)),c2.r,color=BLUE,width=0.65)
ax.set_xticks(range(len(c2)),[str(m)[2:].replace("-",".") if i%2==0 else "" for i,m in enumerate(c2.index)],fontsize=7.5)
ax.set_ylim(0,6.5); ax.set_ylabel("주문 대비 %"); ax.axhline(c2.r.mean(),color=ACC,lw=1,ls="--"); ax.text(-0.4,c2.r.mean()+0.55,f"평균 {c2.r.mean():.1f}%",ha="left",fontsize=8,color=ACC,bbox=dict(fc="white",ec="none",pad=1))
save(fig,"c7_month.png")
voc_chart(N["voc2"],"c8_voc2.png",{"PC 웹에 변경 메뉴가 안 보임","변경 누르면 오류 페이지","방법을 모름 (앱에서만 되나요?)","예약 내역 찾기가 어려움","원하는 날짜가 다 마감","변경이 안 돼서 취소","웹에서 변경을 못 찾음","다른 날로 옮길 수 없나요","대체 날짜가 마땅치 않음","대체 일정 안내가 없음"})
iv=c[c.취소사유=="일정변경"]
N["p2_iv_n"]=int(len(iv)); N["p2_iv_fee"]=float((iv.정가총액*0.135).sum()); N["p2_iv_avg_price"]=float(iv.정가총액.mean())
N["p2_iv_lead_med"]=float((iv.수강예정일-iv.주문일자).dt.days.median())
N["p2_web_excess"]=float(len(iv[iv.디바이스=="Web"]) - (d2.디바이스=="Web").sum()*((iv.디바이스!="Web").sum()/(d2.디바이스!="Web").sum()))
N["p2_noshow"]=int((d2.주문상태=="노쇼").sum())
json.dump(N,open(OUT+"numbers.json","w",encoding="utf-8"),ensure_ascii=False,indent=1,default=str)
print({k:v_ for k,v_ in N.items() if not k.startswith("voc")})
