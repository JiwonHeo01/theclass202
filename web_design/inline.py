"""template.html + data.js -> index.html (데이터를 넣은 파일 하나)"""
from pathlib import Path
h = Path(__file__).parent
t = (h / "template.html").read_text(encoding="utf-8")
d = (h / "data.js").read_text(encoding="utf-8")
(h / "index.html").write_text(t.replace('<script src="data.js"></script>', "<script>\n" + d + "</script>"), encoding="utf-8")
print("index.html", len(t) + len(d))
