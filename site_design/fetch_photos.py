"""클래스 주제별 사진 목록을 만든다 (서비스 사이트 시안용).

1) Openverse 공개 API(api.openverse.org, 키 불필요)에서 상업적 이용 가능 라이선스(CC BY, CC BY-SA, CC0 등)의
   가로 사진을 검색하고, 제목·태그에 주제 단어가 들어간 것만 후보로 남긴다 → photos_cand.json
2) 눈으로 검수해 뺄 사진의 주소를 photos_block.txt 에 한 줄씩 적는다 (review.html 로 한눈에 확인).
3) 후보에서 제외 목록을 뺀 앞 8장을 photos.js 로 저장한다.

사진 파일은 내려받지 않고 주소·촬영자·원본 페이지·라이선스만 저장한다. 화면에는 촬영자와 라이선스를 표시한다.

  python fetch_photos.py            # 후보가 없는 주제만 검색 후 photos.js 생성
  python fetch_photos.py --refetch  # 모든 주제 다시 검색
  python fetch_photos.py --build    # 검색 없이 photos.js·review.html 만 다시 생성
"""
import html, json, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
CAND, BLOCK = HERE / "photos_cand.json", HERE / "photos_block.txt"

# 주제: (검색어, 제목·태그에 하나라도 있어야 하는 단어)
Q = {
 "라탄 바구니": ("wicker basket", ["rattan", "wicker", "basket"]),
 "캔들": ("handmade candles", ["candle"]),
 "가죽지갑": ("leather wallet handmade", ["leather", "wallet"]),
 "은반지": ("silver ring handmade jewelry", ["ring", "silversmith", "jewel"]),
 "도자기 물레": ("pottery wheel throwing clay", ["pottery", "potter", "ceramic", "clay"]),
 "향수": ("perfume bottle", ["perfume", "fragrance"]),
 "오일파스텔": ("oil pastels", ["pastel"]),
 "인물 드로잉": ("pencil portrait drawing sketch", ["sketch", "drawing", "portrait"]),
 "아크릴 무드등": ("led night light lamp", ["lamp", "light"]),
 "수채화": ("watercolor painting paint brush", ["watercolor", "watercolour", "painting"]),
 "쿠키": ("chocolate chip cookies", ["cookie"]),
 "타르트": ("fruit tart pastry", ["tart"]),
 "휘낭시에": ("madeleines french pastry", ["madeleine", "financier", "pastry", "patisserie"]),
 "스콘": ("scones", ["scone"]),
 "마카롱": ("macarons", ["macaron", "macaroon"]),
 "레터링케이크": ("birthday cake decorated", ["cake"]),
 "이미지 컨설팅": ("clothing rack boutique fashion", ["clothing", "clothes", "boutique", "wardrobe", "fashion"]),
 "퍼스널컬러 진단": ("color swatches palette", ["swatch", "palette", "color", "colour"]),
 "메이크업 원포인트": ("makeup brushes cosmetics", ["makeup", "make-up", "cosmetic", "lipstick", "brush"]),
 "서핑": ("surfing surfer wave", ["surf"]),
 "승마 체험": ("horse riding", ["horse", "riding", "equestrian"]),
 "클라이밍": ("indoor bouldering climbing gym", ["climb", "boulder"]),
 "패들보드": ("stand up paddle board", ["paddle", "sup"]),
 "K-POP 댄스": ("dance studio dancers", ["dance", "dancer", "dancing"]),
 "우쿨렐레": ("ukulele", ["ukulele", "uke"]),
 "보컬 원데이": ("singer microphone stage", ["singer", "singing", "microphone", "vocal"]),
 "드럼 체험": ("drum kit drummer", ["drum"]),
 "파스타": ("homemade pasta fresh", ["pasta", "noodle", "ravioli", "tagliatelle"]),
 "한식 반찬": ("korean banchan side dishes", ["banchan", "korean", "kimchi"]),
 "핸드드립": ("pour over coffee", ["coffee", "pour", "drip"]),
 "수제청": ("fruit jam jars preserves", ["jam", "jar", "preserve", "marmalade"]),
 "와인페어링": ("wine tasting glasses", ["wine"]),
 "홈바텐딩": ("cocktail bartender", ["cocktail", "bartender", "mixolog"]),
 "테라리움": ("terrarium", ["terrarium"]),
 "드라이플라워 리스": ("dried flower wreath", ["wreath", "dried"]),
 "꽃다발": ("flower bouquet", ["bouquet"]),
 "센터피스": ("floral centerpiece table", ["centerpiece", "centrepiece", "arrangement", "floral"]),
 "_베이킹_디저트": ("pastries bakery display", ["pastry", "pastries", "bakery", "patisserie"]),
 "_공예_DIY": ("handmade crafts workshop", ["craft", "handmade", "workshop"]),
 "_쿠킹_음료": ("cooking class kitchen", ["cooking", "kitchen", "chef"]),
 "_플라워_가드닝": ("flower shop florist", ["flower", "florist"]),
 "_드로잉_미술": ("art studio paints canvas", ["art", "paint", "studio"]),
 "_뷰티_퍼스널컬러": ("makeup cosmetics", ["makeup", "make-up", "cosmetic"]),
 "_음악_댄스": ("music instruments studio", ["music", "guitar", "instrument", "studio"]),
 "_액티비티_스포츠": ("kayaking", ["kayak", "outdoor", "adventure", "hiking"]),
}

def lic(r):
    l, v = r["license"], r.get("license_version") or ""
    return "CC0" if l == "cc0" else "PDM" if l == "pdm" else f"CC {l.upper()} {v}".strip()

def search(q, must, seen=None):
    url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(
        {"q": q, "license_type": "commercial", "aspect_ratio": "wide", "mature": "false", "page_size": 20})
    req = urllib.request.Request(url, headers={"User-Agent": "theclass202-mockup/1.0"})
    d = json.load(urllib.request.urlopen(req, timeout=30))
    out, seen = [], set() if seen is None else seen
    for r in d["results"]:
        text = " ".join([r.get("title") or ""] + [t["name"] for t in (r.get("tags") or [])]).lower()
        if not r.get("url", "").startswith("https://") or (r.get("width") or 0) < 600: continue
        if not any(w in text for w in must) or r.get("creator") in seen: continue
        seen.add(r.get("creator"))  # 한 촬영자 사진이 몰리지 않게
        out.append([r["url"], r.get("creator") or "unknown", r.get("foreign_landing_url") or "", lic(r), (r.get("title") or "")[:60]])
    return out[:14]

cand = json.loads(CAND.read_text(encoding="utf-8")) if CAND.exists() else {}
if "--build" not in sys.argv:
    fail = []
    for k, (q, must) in Q.items():
        if len(cand.get(k) or []) >= 6 and "--refetch" not in sys.argv: continue
        try:
            got = search(q, must)
            if len(got) < 8:  # 결과가 적으면 핵심 단어 하나로 한 번 더
                time.sleep(2.0); seen = {p[1] for p in got}; urls = {p[0] for p in got}
                got += [p for p in search(must[0] if must[0] != "sup" else "paddleboard", must, seen) if p[0] not in urls]
            cand[k] = got[:14]; print(k, len(cand[k]))
        except urllib.error.HTTPError as e:
            fail.append(f"{k}: HTTP {e.code}")
            if e.code in (401, 429): break  # 한도 초과: 남은 주제는 다음 실행에서
        except (urllib.error.URLError, TimeoutError) as e: fail.append(f"{k}: {e}")
        time.sleep(2.0)
    CAND.write_text(json.dumps(cand, ensure_ascii=False, indent=0), encoding="utf-8")
    if fail: print("실패:", ", ".join(fail))

block = {l.strip() for l in BLOCK.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")} if BLOCK.exists() else set()
photos = {k: [p[:4] for p in v if p[0] not in block][:8] for k, v in cand.items()}
if not any(photos.values()): sys.exit("후보 사진이 없어 photos.js 를 그대로 둡니다")
(HERE / "photos.js").write_text("window.PHOTOS=" + json.dumps(photos, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")

# 검수용 한 장짜리 페이지: 주제별 후보 전체, 제외된 것은 흐리게
rows = []
for k, v in cand.items():
    cells = "".join(f'<figure class="{"x" if p[0] in block else ""}"><img src="{html.escape(p[0])}" loading="lazy" referrerpolicy="no-referrer"><figcaption>{i}</figcaption></figure>' for i, p in enumerate(v))
    rows.append(f'<h3>{html.escape(k)} <small>{len(photos[k])}장 사용</small></h3><div class="r">{cells}</div>')
(HERE / "review.html").write_text('<!doctype html><meta charset="utf-8"><title>사진 검수</title><style>body{font:13px sans-serif;margin:12px}h3{margin:14px 0 4px}small{color:#888}.r{display:flex;gap:4px;flex-wrap:wrap}figure{margin:0;position:relative}img{width:150px;height:96px;object-fit:cover;display:block}figcaption{position:absolute;left:2px;top:2px;background:#000c;color:#fff;padding:0 5px;font-weight:700}.x{opacity:.15}</style>' + "".join(rows), encoding="utf-8")
print(f"photos.js: 주제 {sum(1 for v in photos.values() if v)}/{len(Q)}개, 사진 {sum(map(len, photos.values()))}장 · 제외 {len(block)}장")
