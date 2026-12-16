"""클래스 주소(시안용 가상 주소)와 지도 좌표.

원본 데이터의 지역은 8묶음(서울_성수, 경기_인천, 기타지방 …)뿐이라, 묶음 안에서 클래스 ID 순서대로
아래 시·군·구 목록을 돌려 가며 배정한다. 도로명은 그 지역에 실제로 있는 큰길 이름을 쓰되
'n길 번지·층'은 만든 값이라 실제 공방 주소가 아니다. 좌표는 지역 중심 근처에서 ±300m 정도 흩뜨린다.
같은 클래스는 언제 돌려도 같은 결과가 나온다.

  python db/addresses.py            # classes 표에 sido·sigungu·address·lat·lng 컬럼을 만들고 채움
  (site_design/build_site_data.py 도 이 모듈로 사이트 데이터에 같은 주소를 넣는다)
"""
import random
import sys
from pathlib import Path

SIDO = ["서울", "경기", "인천", "부산", "대구", "광주", "대전", "울산", "세종", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]
SIDO_FULL = dict(zip(SIDO, ["서울특별시", "경기도", "인천광역시", "부산광역시", "대구광역시", "광주광역시", "대전광역시", "울산광역시",
                            "세종특별자치시", "강원특별자치도", "충청북도", "충청남도", "전북특별자치도", "전라남도", "경상북도", "경상남도",
                            "제주특별자치도"]))
PLACE = {
    "서울_성수": ["서울 성동구"],
    "서울_강남": ["서울 강남구", "서울 강남구", "서울 서초구"],
    "서울_홍대": ["서울 마포구"],
    "서울_기타": ["서울 종로구", "서울 용산구", "서울 송파구", "서울 영등포구", "서울 서대문구", "서울 광진구", "서울 중구"],
    "경기_인천": ["경기 성남시", "경기 수원시", "인천 연수구", "경기 고양시", "경기 용인시", "인천 부평구", "경기 파주시", "경기 하남시", "인천 중구", "경기 남양주시"],
    "부산": ["부산 해운대구", "부산 수영구", "부산 부산진구", "부산 기장군"],
    "기타지방": ["대구 중구", "대전 유성구", "광주 동구", "강원 강릉시", "충남 천안시", "경북 경주시", "전북 전주시", "경남 창원시", "울산 남구", "충북 청주시", "전남 여수시", "강원 춘천시", "세종 세종시", "경남 통영시"],
    "제주": ["제주 제주시", "제주 서귀포시"],
}
# 시·군·구 → (실제 큰길 이름, 중심 위도, 경도) : 공방이 모일 만한 동네 근처
SPOT = {
    "서울 성동구": ("성수이로", 37.5446, 127.0557), "서울 강남구": ("도산대로", 37.5235, 127.0300), "서울 서초구": ("서초대로", 37.4890, 127.0150),
    "서울 마포구": ("와우산로", 37.5530, 126.9240), "서울 종로구": ("수표로", 37.5735, 126.9897), "서울 용산구": ("이태원로", 37.5345, 126.9946),
    "서울 송파구": ("백제고분로", 37.5080, 127.1060), "서울 영등포구": ("도림로", 37.5160, 126.8960), "서울 서대문구": ("연희로", 37.5660, 126.9310),
    "서울 광진구": ("아차산로", 37.5420, 127.0690), "서울 중구": ("을지로", 37.5662, 126.9910),
    "경기 성남시": ("판교역로", 37.3948, 127.1112), "경기 수원시": ("정조로", 37.2830, 127.0150), "인천 연수구": ("컨벤시아대로", 37.3894, 126.6431),
    "경기 고양시": ("중앙로", 37.6584, 126.7700), "경기 용인시": ("포은대로", 37.3220, 127.0980), "인천 부평구": ("부평대로", 37.4895, 126.7240),
    "경기 파주시": ("헤이리마을길", 37.7880, 126.6990), "경기 하남시": ("미사대로", 37.5600, 127.1900), "인천 중구": ("신포로", 37.4725, 126.6240),
    "경기 남양주시": ("다산중앙로", 37.6230, 127.1500),
    "부산 해운대구": ("해운대로", 35.1631, 129.1636), "부산 수영구": ("광안해변로", 35.1570, 129.1130), "부산 부산진구": ("서전로", 35.1557, 129.0640),
    "부산 기장군": ("기장대로", 35.2445, 129.2222),
    "대구 중구": ("동성로", 35.8690, 128.5960), "대전 유성구": ("대학로", 36.3620, 127.3560), "광주 동구": ("동명로", 35.1460, 126.9230),
    "강원 강릉시": ("경강로", 37.7519, 128.8761), "충남 천안시": ("번영로", 36.8151, 127.1139), "경북 경주시": ("포석로", 35.8380, 129.2100),
    "전북 전주시": ("기린대로", 35.8150, 127.1530), "경남 창원시": ("중앙대로", 35.2280, 128.6810), "울산 남구": ("삼산로", 35.5390, 129.3380),
    "충북 청주시": ("상당로", 36.6350, 127.4890), "전남 여수시": ("좌수영로", 34.7604, 127.6622), "강원 춘천시": ("중앙로", 37.8813, 127.7300),
    "세종 세종시": ("한누리대로", 36.4800, 127.2890), "경남 통영시": ("통영해안로", 34.8500, 128.4300),
    "제주 제주시": ("중앙로", 33.5000, 126.5310), "제주 서귀포시": ("중정로", 33.2540, 126.5600),
}


def assign(class_regions):
    """{class_id: DB 지역묶음} → {class_id: dict(sido, sigungu, address, lat, lng)}"""
    seen, out = {}, {}
    for cid in sorted(class_regions):
        g = class_regions[cid]
        k = seen.get(g, 0); seen[g] = k + 1
        place = PLACE[g][k % len(PLACE[g])]
        sido, sgg = place.split(" ", 1)
        road, lat, lng = SPOT[place]
        rnd = random.Random(f"tc202-addr-{cid}")
        gil, no, fl = rnd.randint(1, 18), rnd.randint(3, 88), rnd.choice([1, 1, 2, 2, 2, 3, 3, 4])
        head = SIDO_FULL[sido] + ("" if sido == "세종" else " " + sgg)
        out[cid] = dict(sido=sido, sigungu=sgg, address=f"{head} {road}{gil}길 {no}, {fl}층",
                        lat=round(lat + rnd.uniform(-.003, .003), 6), lng=round(lng + rnd.uniform(-.0035, .0035), 6))
    return out


def main():
    sys.path.insert(0, str(Path(__file__).parent))
    from load import connect
    from psycopg import sql
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""alter table classes add column if not exists sido text, add column if not exists sigungu text,
                       add column if not exists address text, add column if not exists lat double precision,
                       add column if not exists lng double precision""")
        for col, txt in [("sido", "시·도 (원본 지역묶음을 실제 행정구역으로 나눈 값)"), ("sigungu", "시·군·구"),
                         ("address", "시안용 가상 주소: 도로명은 그 지역 실제 큰길, 길·번지·층은 만든 값"),
                         ("lat", "지도 표시용 위도 (가상)"), ("lng", "지도 표시용 경도 (가상)")]:
            cur.execute(sql.SQL("comment on column classes.{} is {}").format(sql.Identifier(col), sql.Literal(txt)))
        cur.execute("select class_id, region from classes")
        A = assign(dict(cur.fetchall()))
        cur.executemany("update classes set sido=%(sido)s, sigungu=%(sigungu)s, address=%(address)s, lat=%(lat)s, lng=%(lng)s where class_id=%(id)s",
                        [dict(v, id=k) for k, v in A.items()])
        conn.commit()
        cur.execute("select class_id, region, address, lat, lng from classes order by class_id limit 3")
        for r in cur.fetchall(): print(r)
        cur.execute("select count(*) filter (where address is not null), count(*) from classes"); print("주소 채운 클래스", cur.fetchone())


if __name__ == "__main__":
    main()
