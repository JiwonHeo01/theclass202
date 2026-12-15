"""더클래스202 원본 데이터를 Supabase(PostgreSQL)에 넣는다.

사용법 (theclass202 폴더에서):
  python db/load.py --dry-run   # DB 없이 변환과 키 검사만
  python db/load.py --reset     # 표를 새로 만들고 전부 넣기
  python db/load.py --check     # DB에 들어간 건수만 확인

접속 정보는 db/.env 의 DATABASE_URL 에서 읽는다 (대화창이나 코드에 적지 않는다).
"""
import io, sys, os
from pathlib import Path
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

# 원본 한글 열 -> DB 영문 열 (순서 = 표의 열 순서)
MAP = {
 "classes": ("03_클래스마스터", {
   "클래스ID":"class_id","클래스명":"class_name","카테고리":"category","지역":"region","1인정가":"price_per_person",
   "정원":"capacity","최소개설인원":"min_size","소요시간_분":"duration_min","호스트ID":"host_id","호스트유형":"host_type",
   "호스트평균응답시간_시간":"host_response_hours","입점일":"onboard_date","운영상태":"status"}),
 "sessions": ("04_클래스회차", {
   "회차ID":"session_id","클래스ID":"class_id","수강일":"class_date","요일":"weekday","시작시간":"start_time","정원":"capacity",
   "최소개설인원":"min_size","예약인원":"booked","취소인원":"cancelled","노쇼인원":"no_show","수강인원":"attended",
   "대기신청수":"waitlist","회차상태":"status","호스트ID":"host_id"}),
 "orders": ("TheClass202.csv", {
   "주문ID":"order_id","주문일자":"order_date","수강예정일":"class_date","수강요일":"class_weekday","회원ID":"member_id",
   "성별":"gender","연령대":"age_group","신규_재구매":"customer_type","유입채널":"channel","디바이스":"device",
   "클래스ID":"class_id","카테고리":"category","지역":"region","수강인원":"headcount","정가총액":"list_price",
   "쿠폰할인액":"coupon_discount","실결제금액":"paid_amount","플랫폼수수료":"platform_fee","공헌이익":"contribution_margin",
   "주문상태":"status","취소사유":"cancel_reason","평점":"rating"}),
 "order_sessions": ("05_주문_회차매핑", {"주문ID":"order_id","회차ID":"session_id"}),
 "funnel_daily": ("01_퍼널로그_일별", {
   "일자":"date","유입채널":"channel","디바이스":"device","방문수":"visits","클래스상세조회":"detail_views",
   "예약시작":"checkout_starts","주문완료":"orders"}),
 "marketing_daily": ("02_마케팅비_일별캠페인", {
   "일자":"date","유입채널":"channel","캠페인명":"campaign","비용유형":"cost_type","노출수":"impressions",
   "클릭수":"clicks","집행비용":"cost"}),
 "voc": ("06_VOC_정성데이터", {
   "VOC_ID":"voc_id","출처":"source","작성일":"written_date","주문ID":"order_id","회원ID":"member_id","클래스ID":"class_id",
   "호스트ID":"host_id","카테고리":"category","지역":"region","유입채널":"channel","디바이스":"device","평점":"rating",
   "문의유형":"inquiry_type","처리상태":"resolution_status","첫응답시간_시간":"first_response_hours","내용":"content"}),
}
ORDER = ["classes", "sessions", "orders", "order_sessions", "funnel_daily", "marketing_daily", "voc", "data_dictionary"]


def read_all():
    add = pd.read_excel(ROOT / "TheClass202_add.xlsx", sheet_name=None, dtype=str)
    voc = pd.read_excel(ROOT / "TheClass202_VoC.xlsx", sheet_name=None, dtype=str)
    src = {**add, **voc, "TheClass202.csv": pd.read_csv(ROOT / "TheClass202.csv", dtype=str, keep_default_na=False, na_values=[""])}
    out = {}
    for table, (sheet, cols) in MAP.items():
        df = src[sheet]
        assert list(df.columns) == list(cols), f"{sheet} 열이 예상과 다름: {list(df.columns)}"
        out[table] = df.rename(columns=cols)
    dd1 = add["00_데이터사전"].rename(columns={"시트": "sheet", "항목": "item", "설명": "description"}).assign(file="TheClass202_add.xlsx")
    dd2 = voc["00_데이터사전"].rename(columns={"항목": "item", "설명": "description"}).assign(file="TheClass202_VoC.xlsx", sheet="06_VOC_정성데이터")
    out["data_dictionary"] = pd.concat([dd1, dd2])[["file", "sheet", "item", "description"]]
    return out


def check(d):
    """원본끼리의 연결 키가 맞는지 확인 (DB 외래키와 같은 조건)."""
    ok = True
    def need(cond, msg):
        nonlocal ok
        print(("  OK  " if cond else "  실패 ") + msg); ok &= bool(cond)
    need(d["orders"].order_id.is_unique, "주문ID 중복 없음")
    need(d["sessions"].session_id.is_unique, "회차ID 중복 없음")
    need(d["orders"].class_id.isin(d["classes"].class_id).all(), "주문의 클래스ID가 모두 클래스마스터에 있음")
    need(d["sessions"].class_id.isin(d["classes"].class_id).all(), "회차의 클래스ID가 모두 클래스마스터에 있음")
    need(d["order_sessions"].order_id.isin(d["orders"].order_id).all(), "매핑의 주문ID가 모두 주문에 있음")
    need(d["order_sessions"].session_id.isin(d["sessions"].session_id).all(), "매핑의 회차ID가 모두 회차에 있음")
    need(d["voc"].order_id.dropna().isin(d["orders"].order_id).all(), "VoC의 주문ID가 모두 주문에 있음")
    need(not d["funnel_daily"].duplicated(["date", "channel", "device"]).any(), "퍼널 (일자, 채널, 기기) 중복 없음")
    need(not d["marketing_daily"].duplicated(["date", "campaign"]).any(), "마케팅비 (일자, 캠페인) 중복 없음")
    for t in ORDER: print(f"  {t:16s} {len(d[t]):>7,}행")
    return ok


def copy(cur, table, df):
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False, na_rep="\\N")
    buf.seek(0)
    cols = ",".join(df.columns)
    with cur.copy(f"copy {table} ({cols}) from stdin with (format csv, null '\\N')") as cp:
        while chunk := buf.read(1 << 20):
            cp.write(chunk)


def connect():
    from dotenv import load_dotenv
    import psycopg
    load_dotenv(HERE / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url or "[YOUR-PASSWORD]" in url:
        sys.exit("db/.env 에 DATABASE_URL 이 없습니다. db/.env.example 을 참고하세요.")
    return psycopg.connect(url, prepare_threshold=None)


def counts(conn):
    with conn.cursor() as cur:
        for t in ORDER:
            cur.execute(f"select count(*) from {t}")
            print(f"  {t:16s} {cur.fetchone()[0]:>7,}행")


def main():
    args = set(sys.argv[1:])
    if "--check" in args:
        with connect() as conn: counts(conn)
        return
    print("원본 읽는 중..."); d = read_all()
    print("연결 키 검사"); ok = check(d)
    if not ok: sys.exit("키 검사 실패: DB에 넣지 않습니다.")
    if "--dry-run" in args or "--reset" not in args:
        print("검사만 했습니다. 실제로 넣으려면 --reset 을 붙이세요."); return
    from psycopg import sql
    with connect() as conn:
        with conn.cursor() as cur:
            print("표 만드는 중..."); cur.execute((HERE / "schema.sql").read_text(encoding="utf-8"))
            for t in ORDER:
                print(f"  넣는 중: {t} ({len(d[t]):,}행)"); copy(cur, t, d[t])
            # 열 설명에 원래 한글 열 이름 남기기
            for t, (sheet, cols) in MAP.items():
                for ko, en in cols.items():
                    cur.execute(sql.SQL("comment on column {}.{} is {}").format(
                        sql.Identifier(t), sql.Identifier(en), sql.Literal(f"원본: {sheet} / {ko}")))
        conn.commit()
        print("완료. DB 건수:"); counts(conn)


if __name__ == "__main__":
    main()
