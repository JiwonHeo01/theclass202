import pandas as pd, re
v=pd.read_excel("TheClass202_VoC.xlsx",sheet_name="06_VOC_정성데이터")
P=[r"^주문번호 \S+ 문의드려요[.!~ㅜㅠ]*\s*", r"^[\d,]+원 결제한 건이에요[.!~ㅜㅠ]*\s*", r"^\S+(?: \S+)? 클래스 \d+/\d+ 수업 건입니다[.!~]*\s*",
   r"^\d+/\d+ \S+(?: \S+)? 예약했는데요,\s*", r"^안녕하세요[.!~ㅜㅠ ]*(?:\S+(?: \S+)? 예약자입니다[.!~]*)?\s*", r"^\S+(?: \S+)? 클래스였는데\s*",
   r"^\d+월 \d+일 수업이었어요[.!]*\s*", r"^\S+(?: \S+)? 클래스 운영 중입니다[.!~]*\s*", r"^\S+에서 공방 하고 있어요[.!~]*\s*",
   r"^\S+(?: \S+)? 클래스 다녀왔어요[.!~]*\s*"]
F=r"\b(근데|솔직히|참고로|음|그리고|다만)\s"
def core(t):
    t=str(t)
    for _ in range(3):
        for p in P: t=re.sub(p,"",t)
    t=re.sub(F,"",t); t=re.sub(r"\s*(ㅜㅜ|ㅠㅠ|ㅜ|ㅠ|ㅎㅎ|:\)|!!|~)+","",t); t=re.sub(r"[.!]{2,}",".",t); t=re.sub(r"!", ".", t)
    return t.strip()
v["core"]=v.내용.map(core)
v.to_pickle("voc_core.pkl")
import sys
def show(mask,title,n=25):
    d=v[mask]; print(f"\n##### {title} ({len(d)})")
    for t,c in d.core.value_counts().head(n).items(): print(c,"|",t)
show(v.문의유형.eq("대기·마감"),"CS 대기·마감")
show(v.문의유형.eq("폐강안내"),"CS 폐강안내")
show(v.문의유형.eq("호스트취소"),"CS 호스트취소")
show(v.출처.eq("호스트피드백"),"호스트피드백",40)
show(v.출처.eq("수강리뷰")&v.내용.str.contains("주말|대기|예약 경쟁|마감|평일|자리"),"리뷰 주말/대기")
show(v.출처.eq("CS문의")&v.문의유형.eq("일정변경"),"CS 일정변경")
show(v.출처.eq("취소설문")&v.문의유형.eq("일정변경"),"설문 일정변경")
show(v.문의유형.eq("노쇼환불"),"노쇼환불")
show(v.출처.eq("취소설문")&v.문의유형.eq("인원미달"),"설문 인원미달")
