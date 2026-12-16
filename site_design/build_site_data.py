"""web_design/data.js(대시보드용 원본 추출본)에서 서비스 사이트 시안용 데이터를 뽑아 site_design/site_data.js 로 쓴다."""
import json, re, collections, datetime
from pathlib import Path
ROOT = Path(__file__).parent.parent
D = json.loads((ROOT / "web_design/data.js").read_text(encoding="utf-8")[12:-2])
dm, K, O, S = D["dim"], D["classes"], D["orders"], D["sessions"]
dec = lambda v: [ord(c) - 41 for c in v] if isinstance(v, str) else v
cls, rt, hc = dec(O["cls"]), dec(O["rt"]), dec(O["hc"])
n, ppl, rs = collections.Counter(cls), collections.Counter(), collections.defaultdict(list)
for c, r, h in zip(cls, rt, hc):
    ppl[c] += h
    if r: rs[c].append(r / 10)
clean = lambda s: re.sub(r"\s*#\d+$", "", re.sub(r"^\[[^\]]*\]\s*", "", s))
classes = []
for i, cid in enumerate(K["id"]):
    r = rs[i]
    classes.append([cid, clean(K["name"][i]), K["cat"][i], K["reg"][i], K["price"][i], K["cap"][i], n[i], ppl[i],
                    round(sum(r) / len(r), 2) if r else 0, len(r), K["ht"][i], K["host"][i]])
# 실제 행정구역(시·도 + 시·군·구) 부여.
# DB 지역은 8묶음뿐이고 '경기_인천'·'기타지방'은 여러 시·도가 섞여 있어, 시안용으로 묶음 안에서
# 클래스 ID 순서대로 아래 목록을 돌려 가며 배정한다(빌드할 때마다 같은 결과). 성수→성동구처럼 확실한 것은 그대로.
SIDO = ["서울", "경기", "인천", "부산", "대구", "광주", "대전", "울산", "세종", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]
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
seen = collections.Counter()
for row in sorted(classes, key=lambda x: x[0]):
    g = dm["region"][row[3]]; sido, sgg = PLACE[g][seen[g] % len(PLACE[g])].split(" ", 1); seen[g] += 1
    row += [SIDO.index(sido), sgg]
# 모집중 회차: 2026-12-16 이후
base = datetime.date(2025, 1, 1); start = (datetime.date(2026, 12, 16) - base).days
sc, sst, sd, sl, bk, wl, mn = map(dec, (S["cls"], S["st"], S["d"], S["sl"], S["bk"], S["wl"], S["min"]))
open_i = dm["sstatus"].index("모집중")
sess = collections.defaultdict(list)
for i in range(len(sc)):
    if sst[i] == open_i and sd[i] >= start:
        sess[K["id"][sc[i]]].append([sd[i] - start, sl[i], bk[i], wl[i], mn[i]])
for v in sess.values(): v.sort()
# 수강 후기 (클래스별 평점 높은 순 최대 4개)
rev = collections.defaultdict(list)
for v in D["voc"]:
    if v[1] == 0 and v[12] and v[8]:
        rev[v[12]].append([v[8], v[2], v[13]])
for k in rev: rev[k] = sorted(rev[k], key=lambda x: (-x[0], x[1]), reverse=False)[:4]
cats = [[c, sum(1 for x in classes if x[2] == i)] for i, c in enumerate(dm["category"])]
out = {"cats": cats, "regs": dm["region"], "sido": SIDO, "slots": dm["slot"], "htype": dm["htype"], "classes": classes,
       "sess": sess, "rev": rev, "start": "2026-12-16",
       "stats": {"orders": len(cls), "classes": len(classes), "members": len(set(dec(O["mem"]))),
                 "rating": round(sum(sum(v) for v in rs.values()) / sum(len(v) for v in rs.values()), 2)}}
txt = "window.SITE=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";"
(Path(__file__).parent / "site_data.js").write_text(txt, encoding="utf-8")
print(len(txt), "classes", len(classes), "classes w/ sessions", len(sess), "sessions", sum(map(len, sess.values())), "reviews", sum(map(len, rev.values())), out["stats"])
