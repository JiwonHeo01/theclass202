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
# 실제 행정구역·가상 주소·지도 좌표: db/addresses.py 에서 (DB classes 표와 같은 값)
import sys; sys.path.insert(0, str(ROOT / "db"))
from addresses import SIDO, assign
ADDR = assign({row[0]: dm["region"][row[3]] for row in classes})
for row in classes:
    a = ADDR[row[0]]
    row += [SIDO.index(a["sido"]), a["sigungu"], a["address"], a["lat"], a["lng"]]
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
