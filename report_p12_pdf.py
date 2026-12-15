"""문제 1·2 심층 보고서 PDF (report_p12.py가 만든 차트와 numbers.json 사용)"""
import json, sys
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, Table,
                                TableStyle, PageBreak, KeepTogether, Image)
from reportlab.lib.utils import ImageReader

pdfmetrics.registerFont(TTFont("M", "C:/Windows/Fonts/malgun.ttf"))
pdfmetrics.registerFont(TTFont("MB", "C:/Windows/Fonts/malgunbd.ttf"))
registerFontFamily("M", normal="M", bold="MB", italic="M", boldItalic="MB")

D = "report_p12/"
N = json.load(open(D + "numbers.json", encoding="utf-8"))
V1 = {b["src"]: b for b in N["voc1"]}; V2 = {b["src"]: b for b in N["voc2"]}

INK = colors.HexColor("#1F2933"); SOFT = colors.HexColor("#52606D"); LINE = colors.HexColor("#D9DEE3")
ACC = colors.HexColor("#B4500F"); BLUE = colors.HexColor("#2F5D8A"); TINT = colors.HexColor("#F3F5F7")
ATINT = colors.HexColor("#FBF1EA"); BTINT = colors.HexColor("#EDF2F7")
S = {
 "title": ParagraphStyle("t", fontName="MB", fontSize=21, leading=29, textColor=INK, spaceAfter=4),
 "sub": ParagraphStyle("s", fontName="M", fontSize=10.5, leading=16, textColor=SOFT),
 "part": ParagraphStyle("pt", fontName="MB", fontSize=10, leading=14, textColor=ACC, spaceAfter=2),
 "h1": ParagraphStyle("h1", fontName="MB", fontSize=16, leading=23, textColor=INK, spaceAfter=8),
 "h2": ParagraphStyle("h2", fontName="MB", fontSize=12.5, leading=18, textColor=BLUE, spaceBefore=12, spaceAfter=5),
 "h3": ParagraphStyle("h3", fontName="MB", fontSize=10.5, leading=16, textColor=INK, spaceBefore=8, spaceAfter=3),
 "p": ParagraphStyle("p", fontName="M", fontSize=9.6, leading=15.5, textColor=INK, spaceAfter=3),
 "li": ParagraphStyle("li", fontName="M", fontSize=9.6, leading=15.5, textColor=INK, leftIndent=12, bulletIndent=2, spaceAfter=1.5),
 "def": ParagraphStyle("d", fontName="MB", fontSize=10.5, leading=17.5, textColor=INK),
 "td": ParagraphStyle("td", fontName="M", fontSize=8.8, leading=13.2, textColor=INK),
 "tdb": ParagraphStyle("tdb", fontName="MB", fontSize=8.8, leading=13.2, textColor=INK),
 "th": ParagraphStyle("th", fontName="MB", fontSize=8.8, leading=13.2, textColor=colors.white),
 "cap": ParagraphStyle("c", fontName="M", fontSize=8.3, leading=12.5, textColor=SOFT, spaceBefore=2, spaceAfter=6),
 "q": ParagraphStyle("q", fontName="M", fontSize=8.8, leading=13.5, textColor=INK),
}
W = A4[0] - 40*mm

def P(t, s="p"): return Paragraph(t, S[s])
def bl(items): return [Paragraph(i, S["li"], bulletText="•") for i in items]
def box(text, bg=ATINT, bar=ACC, style="def"):
    t = Table([[P(text, style)]], colWidths=[W])
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),bg),("LINEBEFORE",(0,0),(0,-1),3,bar),
        ("LEFTPADDING",(0,0),(-1,-1),10),("RIGHTPADDING",(0,0),(-1,-1),10),("TOPPADDING",(0,0),(-1,-1),8),("BOTTOMPADDING",(0,0),(-1,-1),8)]))
    return t
def table(rows, widths, hl=(), first_bold=False):
    data = [[P(c, "th") for c in rows[0]]] + [[P(c, "tdb" if (first_bold and j == 0) else "td") for j, c in enumerate(r)] for r in rows[1:]]
    t = Table(data, colWidths=[W*w for w in widths], repeatRows=1)
    st = [("BACKGROUND",(0,0),(-1,0),BLUE),("GRID",(0,0),(-1,-1),0.5,LINE),("VALIGN",(0,0),(-1,-1),"MIDDLE"),
          ("TOPPADDING",(0,0),(-1,-1),4),("BOTTOMPADDING",(0,0),(-1,-1),4),("LEFTPADDING",(0,0),(-1,-1),6),("RIGHTPADDING",(0,0),(-1,-1),6)]
    for i in range(1, len(data)):
        if i % 2 == 0: st.append(("BACKGROUND",(0,i),(-1,i),TINT))
    for i in hl: st.append(("BACKGROUND",(0,i),(-1,i),ATINT))
    t.setStyle(TableStyle(st)); return t
def img(name, width=W):
    ir = ImageReader(D + name); w, h = ir.getSize()
    return Image(D + name, width=width, height=width*h/w)
def fig(name, cap, width=W*0.9, head=None):
    parts=([P(head,"h3")] if head else [])+[img(name, width), P(cap, "cap")]
    return KeepTogether(parts)
def quotes(rows):
    """rows: (출처, 원문, 비슷한 글 수)"""
    data = [[P("출처", "th"), P("VoC 원문 (데이터의 '내용' 열 그대로)", "th"), P("같은 내용", "th")]]
    for src, text, n in rows: data.append([P(src, "td"), P("\u201c" + text + "\u201d", "q"), P(f"{n}건", "td")])
    t = Table(data, colWidths=[W*0.17, W*0.71, W*0.12], repeatRows=1)
    st = [("BACKGROUND",(0,0),(-1,0),BLUE),("LINEBELOW",(0,1),(-1,-1),0.5,LINE),("VALIGN",(0,0),(-1,-1),"MIDDLE"),
          ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),("LEFTPADDING",(0,0),(-1,-1),6)]
    t.setStyle(TableStyle(st)); return t
def q(blocks, src, label):
    b = blocks[src]; it = next(i for i in b["items"] if i["t"] == label)
    return (src.split(" (")[0], it["ex"], it["n"])
def solution(no, title, what, why, effect, kpi, head=None):
    rows = [[P(f"해결책 {no}", "th"), P(title, "th")],
            [P("무엇을", "tdb"), P(what, "td")], [P("근거", "tdb"), P(why, "td")],
            [P("기대 효과", "tdb"), P(effect, "td")], [P("확인할 지표", "tdb"), P(kpi, "td")]]
    t = Table(rows, colWidths=[W*0.16, W*0.84])
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),ACC),("BACKGROUND",(0,1),(0,-1),TINT),("GRID",(0,0),(-1,-1),0.5,LINE),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),("LEFTPADDING",(0,0),(-1,-1),7)]))
    return KeepTogether(([P(head, "h2")] if head else []) + [t, Spacer(1, 10)])

def footer(c, doc):
    c.saveState(); c.setFont("M", 8); c.setFillColor(SOFT)
    c.drawString(20*mm, 12*mm, "더클래스202 · 문제 1·2 심층 보고서")
    c.drawRightString(A4[0]-20*mm, 12*mm, f"{doc.page}")
    c.setStrokeColor(LINE); c.line(20*mm, 16*mm, A4[0]-20*mm, 16*mm); c.restoreState()

# ---------- 숫자 ----------
wait = N["p1_wait_total"]; waitw = N["p1_wait_weekend"]
fee_per_wait = N["p1_wait_value"] / wait * 0.135
s11_orders = wait * 0.3; s11_fee = s11_orders * fee_per_wait
iv = N["p2_iv_n"]; iv_fee = N["p2_iv_fee"]
tried = 148; s22_orders = iv * tried/202 * 0.5; s22_fee = s22_orders * N["p2_iv_avg_price"] * 0.135
def man(x): return f"{x/1e4:,.0f}만 원"
day = {r["요일"]: r for r in N["p1_day"]}; slot = {r["슬롯"]: r for r in N["p1_slot"]}
wd_share = sum(day[d]["회차비중"] for d in "월화수목금"); we_res = day["토"]["예약비중"] + day["일"]["예약비중"]

story = []
# ================= 표지 / 요약 =================
story += [P("더클래스202 · 문제 정의 심층 보고서", "part"),
          P("회차는 수요와 엇갈려 열리고,<br/>고객은 날짜를 못 바꿔 떠난다", "title"),
          P("문제 1(주말·평일 회차 불균형)과 문제 2(날짜 변경 불가로 인한 취소)의 근거 데이터, 고객·호스트 VoC, 구체적인 문제 정의, 해결책", "sub"),
          Spacer(1, 12)]
story.append(table([["", "문제 1. 회차 불균형", "문제 2. 날짜 변경 불가"],
    ["한 줄 정의", "주말엔 대기자가 쌓이고 평일엔 열린 회차의 35%가 폐강된다", "날짜만 바꾸면 남았을 예약이 취소로 끝난다"],
    ["핵심 숫자", f"주말 대기 {waitw:,}명, 평일 폐강 {N['p1_closed_weekday']:,}회차", f"일정변경 취소 {iv:,}건 (취소 사유 1위, 41%)"],
    ["놓친 돈 (추정)", "수수료 약 1.4억 원", f"수수료 약 {man(iv_fee)}"],
    ["가장 강한 근거", f"클래스 320개 중 {N['p1_both']}개가 주말엔 대기, 평일엔 30% 이상 폐강", "일정변경 취소자의 73%는 날짜를 옮기려다 실패"],
    ["해결책", "① 수요 기반 회차 재배치<br/>② 대기 시스템 개선<br/>③ 평일 '모이면 개설' 방식",
              "① 웹 날짜 변경 기능<br/>② 취소 전에 변경 먼저 제안<br/>③ 수업 전 알림에 변경 링크"]],
    [0.18, 0.41, 0.41], first_bold=True))
story += [Spacer(1, 10), P("두 문제는 이어져 있습니다", "h3")]
story += bl([f"일정변경으로 취소한 고객 중 57명은 \"옮기려 했는데 원하는 날짜가 다 마감\"이었다고 답했습니다. 주말 회차가 모자라면(문제 1) 변경 기능을 만들어도(문제 2) 옮길 곳이 없습니다.",
             "반대로 날짜 변경이 쉬워지면, 취소로 생긴 주말 빈자리를 대기자에게 넘길 수 있습니다. 두 문제의 해결책은 함께 설계하는 것이 좋습니다."])
story += [Spacer(1, 6), P("데이터", "h3"),
          P("주문 100,000건(2025.1~2026.11), 클래스 회차 80,430개, 클래스 320개, 일별 퍼널 로그, VoC 3,991건(수강리뷰 2,394, CS문의 1,000, 취소설문 447, 호스트피드백 150). "
            "금액은 모두 데이터로 계산한 추정치이고, 계산 방법은 마지막 쪽에 있습니다.", "p")]
story.append(PageBreak())

# ================= 문제 1 =================
story += [P("문제 1", "part"), P("주말엔 자리가 없어 못 팔고, 평일엔 열어도 사람이 안 온다", "h1"),
          P("1-1. 데이터로 본 근거", "h2"),
          fig(head=f"근거 ① 회차는 평일에 {wd_share:.0f}% 열리는데, 예약은 주말에 {we_res:.0f}% 몰린다", name="c1_supply_demand.png", cap=f"요일별 열린 회차 비중(회색)과 실제 예약 인원 비중(파랑). 월~목은 회차가 각각 10%씩 열리지만 예약은 6%씩이다. "
              f"좌석이 찬 비율은 평일 {N['p1_wd_res']/N['p1_wd_seats']*100:.0f}%, 토·일 {day['토']['좌석점유']:.0f}%다."),
          fig(head="근거 ② 평일 회차는 35~43%가 폐강되고, 주말 오후 회차는 만석이 가장 많다", name="c2_slot.png", cap=f"시간대별 폐강률(왼쪽)과 만석 비율(오른쪽). 평일 19:00 회차는 {slot['평일 19:00']['회차']:,}개가 열렸는데, "
              f"40%는 예약이 0명, 25%는 1명이었다. 주말 오후(14:00, 16:30)는 회차당 대기 신청이 {slot['주말 14:00']['회차당대기']:.1f}~{slot['주말 16:30']['회차당대기']:.1f}명으로 "
              f"오전(11:00, {slot['주말 11:00']['회차당대기']:.1f}명)의 2~3배지만, 회차 수는 주말 회차의 12%뿐이다.")]
q1 = N["p1_q"]
story += [fig(head="근거 ③ 시간이 지나도 풀리지 않는다", name="c3_trend.png", cap=f"분기별 주말 대기 신청은 {q1['주말대기']['2025Q1']:,}명에서 {q1['주말대기']['2026Q2']:,}명으로 4.7배가 됐다. "
              f"평일 폐강률은 {q1['평일폐강']['2025Q1']:.0f}%에서 낮아졌지만 2026년에도 30% 수준이다. (2026년 4분기는 기간이 짧아 제외)"),
          P("근거 ④ 같은 클래스 안에서 생기는 불균형이다", "h3")]
story += bl([f"클래스 320개 중 <b>{N['p1_both']}개(70%)</b>는 주말 회차엔 대기자가 있으면서, 평일 회차는 30% 이상 폐강됐다. 인기 클래스와 비인기 클래스의 차이가 아니라, 한 클래스의 시간표가 수요와 엇갈린 것이다.",
             f"폐강 회차에 예약했던 고객 <b>{N['p1_supply_cancel']:,}건</b>이 취소 통보를 받았다(인원미달 1,290건, 호스트사정 910건).",
             f"대기 신청 {wait:,}명이 모두 수업을 들었다면 정가 기준 약 10.2억 원, 수수료로 약 <b>1.4억 원</b>이다."])


story += [P("1-2. 고객과 호스트의 목소리", "h2"),
          fig(width=W*0.95, name="c4_voc1.png", cap= "주제별 VoC 건수. 주황색은 주말 수요 초과나 평일 폐강을 직접 말한 글이다. 같은 문장을 쓴 글을 묶어서 셌다.")]
story.append(quotes([
    q(V1, "CS 대기·마감", "토요일 오후 반 증설 요청"),
    q(V1, "CS 대기·마감", "주말 반은 항상 마감"),
    q(V1, "CS 대기·마감", "순번 안내가 없어 다른 곳 예약"),
    q(V1, "CS 대기·마감", "빈자리 알림이 늦음"),
    q(V1, "CS 폐강안내", "평일 반은 맨날 폐강"),
    q(V1, "CS 폐강안내", "폐강 통보가 하루 전"),
    q(V1, "CS 폐강안내", "다른 날짜로 자동으로 옮겨 달라"),
    q(V1, "호스트피드백", "평일은 폐강 반복, 주말 반 더 열고 싶음"),
    q(V1, "호스트피드백", "주말 대기 많은데 공간이 좁음"),
    q(V1, "호스트피드백", "폐강 결정이 이틀 전이라 불만"),
]))
story += [Spacer(1, 6), P("VoC에서 새로 보인 것", "h3")]
story += bl([f"수강리뷰 {V1['수강리뷰']['items'][3]['n']}건이 \"퇴근하고 들을 수 있는 평일 저녁 시간대가 거의 없다\"고 말한다. 그런데 평일 19:00 회차는 {slot['평일 19:00']['회차']:,}개나 열렸다. "
             "평일 저녁 수요는 있지만 클래스마다 회차가 흩어져 있어 최소 인원을 못 채우고 폐강되고, 고객 눈에는 \"갈 수 있는 평일 저녁 수업이 없다\"로 보인다.",
             "대기 신청이 있어도 순번을 모르고, 빈자리 알림이 늦게 와서 결국 다른 곳을 예약한다. 쌓인 대기 수요가 실제 예약으로 이어지지 않는다.",
             "호스트도 같은 문제를 알고 있다. 주말 반을 늘리고 싶어 하고, 공간이 좁으면 오전 반 추가를 고민한다. 평일 저녁 수요 데이터를 달라는 요청도 있다."])


story += [P("1-3. 문제 정의", "h2"), box(f"회차 시간표가 수요와 상관없이 고정되어 있고 대기와 폐강을 관리하는 장치가 없다. 그래서 주말 회차에는 대기자가 쌓이고({waitw:,}명), "
              f"평일 회차는 35%가 폐강된다({N['p1_closed_weekday']:,}회차). 고객은 원하는 시간에 예약하지 못하거나 예약했다가 폐강 통보를 받고, "
              "호스트는 빈 회차를 운영하며, 플랫폼은 수수료 약 1.4억 원을 놓치고 있다."),
          Spacer(1, 8),
          table([["항목", "내용"],
                 ["누가 겪나", "주말에 예약하려는 고객(대기 14,365명), 평일 회차 예약 고객(폐강 취소 2,200건), 회차를 운영하는 호스트(클래스 223개)"],
                 ["어디서", "주말 오후(14:00, 16:30)는 회차당 대기가 가장 많고, 평일 19:00은 회차의 40%가 예약 0명"],
                 ["얼마나", "평일 회차 비중 46% vs 예약 비중 30%. 평일 폐강률 35%, 주말 5%. 주말 대기 1년 반 만에 4.7배"],
                 ["왜 생기나 (가설)", "① 회차를 호스트의 고정 시간표대로 연다<br/>② 대기 수요를 회차 추가나 빈자리 판매로 연결하는 장치가 없다<br/>③ 평일 수요가 여러 회차로 흩어져 최소 인원을 못 채운다"],
                 ["해결하면", "주말 대기 수요를 예약으로 전환, 폐강으로 인한 취소 감소, 호스트의 빈 회차 운영 감소"]],
                [0.18, 0.82], first_bold=True)]
story.append(solution(1, "수요 기반 회차 재배치",
    "클래스별로 최근 8주간의 대기 신청과 폐강률을 보고, 호스트에게 \"평일 OO시 회차를 주말 OO시로 옮기세요\" 같은 추천을 매달 보낸다. 공간이 좁아 정원을 못 늘리는 호스트에게는 주말 오전이나 늦은 오후 회차 추가를 권한다.",
    f"클래스 {N['p1_both']}개가 주말엔 대기, 평일엔 폐강이다. 주말 오후는 회차당 대기가 0.6~0.9명인데 회차 수는 주말의 12%뿐이다. 호스트 VoC: \"주말 반을 하나 더 열고 싶어요\", \"오전 반 추가를 고민 중입니다\".",
    f"대기자의 30%가 예약으로 이어진다고 가정하면 약 {s11_orders:,.0f}명, 수수료 약 {man(s11_fee)} (23개월 기준).",
    "주말 대기 신청 수, 평일 폐강률, 회차를 옮긴 클래스의 좌석 점유율", head="1-4. 해결책"))
story.append(solution(2, "대기 시스템 개선",
    "대기 순번을 보여주고, 빈자리가 생기면 1순위 대기자에게 바로 알려 30분 우선 결제권을 준다. 같은 회차에 대기가 일정 수 이상 쌓이면 호스트에게 회차 추가를 제안한다.",
    f"CS 대기·마감 문의 110건 중 순번 안내 요청 {V1['CS 대기·마감']['items'][0]['n']}건, 빈자리 알림이 늦다 {V1['CS 대기·마감']['items'][1]['n']}건, 알림이 안 온다 {V1['CS 대기·마감']['items'][2]['n']}건. "
    "대기자가 있던 주말 회차에서도 취소 1,078석과 노쇼 595석이 빈자리로 남았다.",
    "취소로 생긴 주말 빈자리를 대기자에게 바로 판매. 대기자가 다른 곳으로 떠나는 것 감소.",
    "대기 신청 후 실제 예약 비율, 빈자리 알림 후 결제까지 걸린 시간, 대기가 있던 회차의 빈 좌석 수"))
story.append(solution(3, "평일은 '모이면 개설' 방식",
    "평일 회차를 미리 확정해 열지 않고, 예약을 받다가 최소 인원이 모이면 확정한다. 확정 여부는 수업 3일 전까지 알리고, 예약할 때 \"최소 2명이 모이면 진행\"을 보여준다. 폐강되면 같은 클래스의 다른 날짜를 자동으로 제안한다.",
    f"평일 19:00 회차의 40%가 예약 0명, 25%가 1명이다. CS VoC: 폐강 통보가 하루 전 {V1['CS 폐강안내']['items'][0]['n']}건, 다른 날짜로 자동으로 옮겨 달라 {V1['CS 폐강안내']['items'][1]['n']}건, 폐강 기준을 미리 알려 달라 {V1['CS 폐강안내']['items'][3]['n']}건. "
    "호스트 VoC: \"폐강 여부를 이틀 전에 정해야 해서 고객 불만이 많아요\".",
    "흩어진 평일 수요를 적은 회차에 모아 폐강을 줄이고, 고객이 \"평일 저녁 수업이 없다\"고 느끼는 문제를 줄인다. 폐강 고객의 재예약도 늘어난다.",
    "평일 폐강률, 폐강 통보 시점(수업 며칠 전), 폐강 후 다른 날짜로 재예약한 비율"))
story.append(PageBreak())

# ================= 문제 2 =================
story += [P("문제 2", "part"), P("날짜를 못 바꿔서 취소한다", "h1"),
          P("2-1. 데이터로 본 근거", "h2"),
          fig(head=f"근거 ① 취소 사유 1위는 일정변경이다", name="c5_reason.png", cap=f"취소 {N['p2_cancel_total']:,}건의 사유. 일정변경이 {iv:,}건(41%)으로 가장 많다. 일정변경과 단순변심, 고객 쪽 사유가 75%다."),
          fig(head="근거 ② 매달 꾸준히 생긴다", name="c7_month.png", cap=f"월별 주문 대비 일정변경 취소 비율. 23개월 내내 {N['p2_month_r'][0]:.1f}~{N['p2_month_r'][1]:.1f}% 사이로, 특정 시기의 일이 아니다. "
              f"일정변경으로 취소된 주문은 수업 {N['p2_iv_lead_med']:.0f}일 전쯤 예약된 건으로, 다른 주문과 같다."),
          fig(head="근거 ③ 웹에서 더 많이 생긴다", name="c6_device.png", cap=f"기기별 비교. 웹은 일정변경 취소 비율이 {N['p2_dev']['Web']:.1f}%로 앱({N['p2_dev']['iOS']:.1f}%)의 1.4배다(왼쪽). "
              f"상세 페이지를 본 뒤 예약을 시작하는 비율도 웹은 {N['p2_funnel_dev']['Web']:.1f}%로 앱({N['p2_funnel_dev']['iOS']:.1f}%)보다 낮다(오른쪽). 웹은 예약과 예약 관리 모두 불편하다.")]
story += bl([f"일정변경 취소로 놓친 수수료는 약 <b>{man(iv_fee)}</b>다. 이 주문의 평균 결제 금액은 {N['p2_iv_avg_price']:,.0f}원이다."])


story += [P("2-2. 고객의 목소리", "h2"),
          fig(width=W*0.95, name="c8_voc2.png", cap= "주제별 VoC 건수. 주황색은 \"날짜를 옮기고 싶었는데 못 옮겼다\"는 글이다. 같은 문장을 쓴 글을 묶어서 셌다.")]
sv = V2["취소설문 (일정변경 사유)"]["items"]
story += [box(f"일정변경으로 취소한 고객 설문 202건 중 <b>{tried}건(73%)</b>은 취소가 아니라 날짜를 옮기고 싶었다. "
              f"변경 기능 문제로 실패 {sv[1]['n'] + sv[2]['n']}건(변경이 안 됨 {sv[1]['n']}, 웹에서 못 찾음 {sv[2]['n']}), 원하는 날짜가 마감 {sv[0]['n']}건. "
              f"처음부터 변경할 생각이 없던 경우(친구 일정 변경)는 {sv[3]['n']}건뿐이다.", bg=BTINT, bar=BLUE, style="p"),
          Spacer(1, 6)]
story.append(quotes([
    q(V2, "취소설문 (일정변경 사유)", "변경이 안 돼서 취소"),
    q(V2, "취소설문 (일정변경 사유)", "웹에서 변경을 못 찾음"),
    q(V2, "취소설문 (일정변경 사유)", "원하는 날짜가 다 마감"),
    q(V2, "CS 일정변경 (모두 웹)", "PC 웹에 변경 메뉴가 안 보임"),
    q(V2, "CS 일정변경 (모두 웹)", "변경 누르면 오류 페이지"),
    q(V2, "CS 일정변경 (모두 웹)", "방법을 모름 (앱에서만 되나요?)"),
    q(V2, "CS 일정변경 (모두 웹)", "예약 내역 찾기가 어려움"),
    q(V2, "CS 노쇼환불", "다른 날로 옮길 수 없나요"),
    q(V2, "CS 노쇼환불", "하루 전 알림을 달라"),
    q(V2, "취소설문 (인원미달)", "대체 날짜가 마땅치 않음"),
    q(V2, "CS 호스트취소", "대체 일정 안내가 없음"),
]))
story += [Spacer(1, 6), P("VoC에서 새로 보인 것", "h3")]
story += bl(["일정변경 CS 문의 160건은 <b>모두 웹 사용자</b>다. 웹에는 변경 메뉴가 안 보이거나, 눌러도 오류가 나거나, 예약 내역을 찾기 어렵다. 앱에만 기능이 있는 것으로 보인다.",
             "날짜를 바꾸고 싶은 고객은 일정변경 취소자만이 아니다. 노쇼 고객(\"다른 날로 옮길 수 없나요?\"), 폐강 고객(\"대체 날짜가 마땅치 않았어요\"), 호스트 취소 고객(\"대체 일정 안내가 전혀 없어요\")도 같은 것을 원한다.",
             "노쇼 문의의 절반 이상이 \"알림이 없었다\"고 말한다. 수업 전에 일정을 다시 확인할 기회가 없어서, 변경할 수 있었던 예약이 노쇼로 끝난다."])


story += [P("2-3. 문제 정의", "h2"), box(f"고객이 예약 날짜를 바꾸려 할 때 ① 웹에는 변경 기능이 없거나 오류가 나고 ② 옮길 날짜가 마감이며 ③ 취소 화면과 수업 전 알림에서 변경을 안내하지 않는다. "
              f"그래서 날짜만 바꾸면 남았을 예약이 취소로 끝난다. 일정변경 취소는 {iv:,}건으로 전체 취소의 41%이고, 놓친 수수료는 약 {man(iv_fee)}다."),
          Spacer(1, 8),
          table([["항목", "내용"],
                 ["누가 겪나", "갑자기 일정이 생긴 고객. 특히 웹으로 예약한 고객(일정변경 취소 6.1%, 앱 4.3%). 노쇼·폐강·호스트 취소를 겪은 고객도 대체 날짜를 원함"],
                 ["언제", "23개월 내내, 매달 주문의 3.8~5.7%. 시기와 상관없이 생김"],
                 ["얼마나", f"일정변경 취소 {iv:,}건, 놓친 수수료 약 {man(iv_fee)}. 이 가운데 73%는 날짜를 옮기려다 실패"],
                 ["왜 생기나", "① 웹에 날짜 변경 기능이 없거나 오류가 남 (CS 160건 모두 웹)<br/>② 옮길 날짜가 마감 (설문 57건, 문제 1과 연결)<br/>③ 취소 전에 변경을 권하지 않고, 수업 전 알림이 없음"],
                 ["해결하면", "취소 대신 변경으로 매출 유지, 웹 CS 문의 감소, 노쇼 감소"]],
                [0.18, 0.82], first_bold=True)]
story.append(solution(1, "웹에서도 날짜 변경",
    "웹 예약 내역에 \"날짜 변경\" 버튼을 앱과 같게 넣고, 변경 오류 페이지를 고친다. 예약 내역 메뉴를 첫 화면에서 바로 찾을 수 있게 한다.",
    "일정변경 CS 문의 160건이 모두 웹이다(메뉴 안 보임 45, 오류 43, 방법 모름 37, 내역 찾기 어려움 35). 웹의 일정변경 취소 비율은 앱의 1.4배다.",
    f"웹 일정변경 취소 비율이 앱 수준(4.3%)으로 내려가면 약 {N['p2_web_excess']:,.0f}건이 덜 취소된다. 웹 일정변경 CS 문의도 줄어든다.",
    "웹 일정변경 취소 비율, 웹 날짜 변경 건수, 일정변경 CS 문의 수", head="2-4. 해결책"))
story.append(solution(2, "취소하기 전에 날짜 변경을 먼저 제안",
    "취소 버튼을 누르면 \"다른 날짜로 바꾸시겠어요?\"와 함께 같은 클래스의 예약 가능한 날짜를 바로 보여준다. 원하는 날짜가 마감이면 그 날짜의 대기 신청으로 연결한다(문제 1 해결책 2와 연계). "
    "폐강이나 호스트 취소 때도 같은 화면으로 대체 날짜를 제안한다.",
    f"일정변경 취소 설문의 73%가 날짜를 옮기고 싶었다. 원하는 날짜가 마감이라 취소한 경우가 {sv[0]['n']}건이다. 폐강·호스트 취소 고객도 대체 날짜를 원했다(대체 날짜가 마땅치 않음 32건, 대체 일정 안내 없음 40건).",
    f"날짜를 옮기려던 고객의 절반이 변경에 성공한다고 가정하면 약 {s22_orders:,.0f}건, 수수료 약 {man(s22_fee)}를 지킨다 (23개월 기준).",
    "취소 화면에서 변경으로 바꾼 비율, 일정변경 취소 건수, 폐강 후 재예약 비율"))
story.append(solution(3, "수업 전 알림에 변경 링크",
    "수업 3일 전과 1일 전에 알림을 보내고, 알림 안에 \"참석 확인\"과 \"날짜 변경\" 버튼을 넣는다. 일정이 바뀐 고객이 취소나 노쇼 대신 미리 변경하게 한다.",
    f"노쇼 문의 50건 중 \"알림이 없었다\" 35건, \"다른 날로 옮길 수 없나요\" 15건. 노쇼는 {N['p2_noshow']:,}건(2.7%)이다.",
    "노쇼 감소, 빈자리가 미리 생겨 대기자에게 넘길 수 있음(문제 1 해결책 2와 연계).",
    "노쇼율, 알림을 통한 날짜 변경 건수, 수업 직전 취소 건수"))
story.append(PageBreak())

# ================= 실행 순서 / 부록 =================
story += [P("실행 순서 제안", "h1"),
          table([["순서", "해결책", "이유"],
                 ["1단계 (바로)", "문제 2-1 웹 날짜 변경<br/>문제 2-3 수업 전 알림", "기능 추가라 정책 결정이 필요 없고, CS 문의를 바로 줄인다"],
                 ["2단계 (정책 결정 후)", "문제 2-2 취소 전 변경 제안<br/>문제 1-2 대기 시스템 개선", "변경 규정(무료 변경 횟수 등)과 대기자 우선권 규칙을 먼저 정해야 한다. 두 기능은 같은 화면에서 이어진다"],
                 ["3단계 (호스트 협의)", "문제 1-1 회차 재배치<br/>문제 1-3 '모이면 개설' 방식", "호스트의 공간·일정 협의가 필요하다. 일부 클래스에서 먼저 시험한다"]],
                [0.2, 0.32, 0.48], first_bold=True),
          Spacer(1, 14), P("확인이 필요한 것", "h2")]
story += bl(["지금 앱의 날짜 변경 기능과 취소·변경 규정(수수료, 변경 가능 기한)",
             "호스트가 주말 회차를 더 열 수 있는지 (공간, 강사 일정)",
             "대기 신청자 중 실제로 결제할 사람의 비율 (해결책 기대 효과의 가정 확인)"])
story += [P("계산 방법과 가정", "h2")]
story += bl(["<b>폐강률</b>: 수강일이 지난 회차 중 '폐강_인원미달' 또는 '폐강_호스트사정'인 회차 비율. 12월 모집중 회차는 제외.",
             "<b>좌석이 찬 비율</b>: 예약 인원(취소 제외) ÷ 정원.",
             f"<b>대기 수요의 가치</b>: 대기 신청 수 × 해당 클래스 1인 정가 = 약 10.2억 원. 수수료는 평균 수수료율 13.5%를 곱했다(약 1.4억 원).",
             "<b>놓친 수수료(일정변경)</b>: 일정변경 취소 주문의 정가 × 13.5%.",
             "<b>기대 효과</b>: 대기자 30% 전환, 날짜를 옮기려던 고객의 50% 변경 성공은 설명을 위한 가정이다. 실제 수치는 시험 운영으로 확인해야 한다.",
             "<b>VoC 분류</b>: 같은 문장을 쓴 글을 핵심 문구로 묶어 셌다. 표의 원문은 데이터 '내용' 열을 그대로 옮겼고, 같은 내용의 글 중 가장 흔한 표현을 골랐다."])

doc = BaseDocTemplate(sys.argv[1], pagesize=A4, leftMargin=20*mm, rightMargin=20*mm, topMargin=18*mm, bottomMargin=22*mm,
                      title="더클래스202 문제 1·2 심층 보고서", author="더클래스202 분석팀")
doc.addPageTemplates([PageTemplate(frames=[Frame(20*mm, 22*mm, W, A4[1]-40*mm, id="f")], onPage=footer)])
doc.build(story)
print("done")
