#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_books.py (v2) 생성 스크립트 — v1 수집기를 복사해 v2 기능을 덧붙입니다.

한 번만 실행하는 개발용 스크립트입니다(런타임 의존 없음).
  python3 scripts/make_v2_collector.py
"""

from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "books-dashboard" / "scripts" / "fetch_books.py"
DST = HERE / "fetch_books.py"

src = SRC.read_text(encoding="utf-8")

# ---------------------------------------------------------------- 1) 문서 머리말
old_doc_start = src.index('"""')
old_doc_end = src.index('"""', old_doc_start + 3) + 3
new_doc = '''"""
유아·청소년 인기도서 수집기 (v2)
================================

`data/books_v2.json` 을 만드는 스크립트입니다. 외부 라이브러리 없이 표준 라이브러리만 씁니다.

수집원(순위)
  1) Open Library      — 키 불필요. 연령대 × 장르별 인기 작품.
  2) 도서관 정보나루    — DATA4LIBRARY_API_KEY. 국내 공공도서관 인기대출도서.
  3) NYT Books         — NYT_API_KEY. 해외 베스트셀러(Picture Books·Middle Grade·Young Adult).

서지 보강(ISBN-13 기준, 비어 있는 값만 채움)
  4) 네이버 책 검색     — NAVER_CLIENT_ID / NAVER_CLIENT_SECRET. 소개·정가·출판일·출판사.
  5) 카카오 책 검색     — KAKAO_REST_API_KEY. 소개·정가·출판사(네이버 보조).
  6) 사서추천도서       — NL_SASEO_API_KEY(또는 DATA_GO_KR_API_KEY). 사서 추천 이유.

키가 없는 수집원은 건너뛰고 `sources` 에 "왜 비어 있는지"를 남깁니다.
대시보드는 이 값을 읽어 출처 탭과 데이터 현황 표를 보여 줍니다.

실행
  python3 scripts/fetch_books.py                 # 캐시 사용
  python3 scripts/fetch_books.py --refresh       # 캐시 무시
  python3 scripts/fetch_books.py --offline       # 캐시만으로 재생성
  python3 scripts/fetch_books.py --no-enrich     # 서지 보강 API 호출 생략
  python3 scripts/fetch_books.py --limit 60      # 조합별 요청 권수 조정(기본 40)

환경변수
  DATA4LIBRARY_API_KEY   도서관 정보나루 인증키
  NYT_API_KEY            New York Times Books API 키
  NAVER_CLIENT_ID        네이버 개발자센터 Client ID
  NAVER_CLIENT_SECRET    네이버 개발자센터 Client Secret
  KAKAO_REST_API_KEY     카카오 developers REST API 키
  NL_SASEO_API_KEY       국립중앙도서관 사서추천도서 API 인증키(=DATA_GO_KR_API_KEY 로도 인식)

키는 이 스크립트나 저장소에 적지 말고 환경변수(.env·GitHub Actions Secret)로만 넘기세요.
"""'''
src = src[:old_doc_start] + new_doc + src[old_doc_end:]

# ---------------------------------------------------------------- 2) URL 상수
anchor = 'NYT_LIST_URL = "https://api.nytimes.com/svc/books/v3/lists/current/{list}.json"'
assert anchor in src
src = src.replace(anchor, anchor + '''
NAVER_BOOK_ADV_URL = "https://openapi.naver.com/v1/search/book_adv.json"
KAKAO_BOOK_URL = "https://dapi.kakao.com/v3/search/book"
SASEO_URL = "https://nl.go.kr/NL/search/openApi/saseoApi.do"''', 1)

# ---------------------------------------------------------------- 3) http_get_json 에 헤더 지원
old_sig = '''def http_get_json(url: str, cache_name: str | None = None, refresh: bool = False,
                  offline: bool = False, retries: int = 4) -> dict | None:'''
new_sig = '''def http_get_json(url: str, cache_name: str | None = None, refresh: bool = False,
                  offline: bool = False, retries: int = 4,
                  extra_headers: dict | None = None) -> dict | None:'''
assert old_sig in src
src = src.replace(old_sig, new_sig, 1)

old_req = '''        req = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
        })'''
new_req = '''        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
        }
        if extra_headers:
            headers.update(extra_headers)
        req = urllib.request.Request(url, headers=headers)'''
assert old_req in src
src = src.replace(old_req, new_req, 1)

# ---------------------------------------------------------------- 4) 보강 함수 삽입
insert_before = '''# ---------------------------------------------------------------------------
# 7. 병합 · 정리 · 저장
# ---------------------------------------------------------------------------'''
assert insert_before in src
enrich_block = '''# ---------------------------------------------------------------------------
# 7. 서지 보강 — ISBN-13 기준 (키가 있을 때만)
# ---------------------------------------------------------------------------

def isbn_digits(raw: str) -> str:
    return re.sub(r"[^0-9Xx]", "", str(raw or "")).upper()


def isbn13_check(first12: str) -> str:
    total = sum((1 if i % 2 == 0 else 3) * int(d) for i, d in enumerate(first12))
    return str((10 - total % 10) % 10)


def isbn13_of(raw: str) -> str:
    code = isbn_digits(raw)
    if len(code) == 13 and code.isdigit():
        return code
    if len(code) == 10:
        core = "978" + code[:9]
        return core + isbn13_check(core)
    return ""


def isbn10_of(isbn13: str) -> str:
    """978 접두 ISBN-13 → ISBN-10 환산(979는 ISBN-10이 없다)."""
    if len(isbn13) != 13 or not isbn13.startswith("978") or not isbn13.isdigit():
        return ""
    core = isbn13[3:12]
    total = sum((i + 1) * int(d) for i, d in enumerate(core))
    check = total % 11
    return core + ("X" if check == 10 else str(check))


def strip_tags(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", str(text or ""))
    text = (text.replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<")
                .replace("&gt;", ">").replace("&#39;", "'").replace("&apos;", "'"))
    return re.sub(r"\\s+", " ", text).strip()


def parse_yyyymmdd(value: str) -> str:
    digits = re.sub(r"[^0-9]", "", str(value or ""))
    if len(digits) >= 8:
        return f"{digits[0:4]}-{digits[4:6]}-{digits[6:8]}"
    return ""


def fetch_naver(client_id: str, client_secret: str, targets: list[str],
                refresh: bool, offline: bool) -> tuple[dict, str]:
    """네이버 책 상세검색(book_adv)으로 ISBN-13 서지 정보를 모은다."""
    print(f"네이버 책 검색: {len(targets)}권 서지 보강")
    rows: dict[str, dict] = {}
    headers = {"X-Naver-Client-Id": client_id, "X-Naver-Client-Secret": client_secret}
    for i, isbn in enumerate(targets, 1):
        params = urllib.parse.urlencode({"d_isbn": isbn, "display": 1})
        data = http_get_json(f"{NAVER_BOOK_ADV_URL}?{params}",
                             cache_name=cache_key("naver", isbn=isbn),
                             refresh=refresh, offline=offline, extra_headers=headers)
        if not data:
            continue
        items = data.get("items") or []
        if not items:
            continue
        item = items[0]
        rows[isbn] = {
            "source": "naver",
            "title": strip_tags(item.get("title")),
            "description": strip_tags(item.get("description")),
            "publisher": strip_tags(item.get("publisher")),
            "published_date": parse_yyyymmdd(item.get("pubdate")),
            "list_price": int(item.get("price") or 0) or None,
            "link": (item.get("link") or "").strip(),
        }
        if i % 50 == 0:
            print(f"  · 네이버 {i}/{len(targets)}")
    note = "" if rows else "응답을 받지 못했습니다. Client ID/Secret과 호출 한도를 확인하세요."
    print(f"네이버 책 검색 완료: {len(rows)}권")
    return rows, note


def fetch_kakao(rest_key: str, targets: list[str], refresh: bool, offline: bool) -> tuple[dict, str]:
    """카카오 책 검색(target=isbn)으로 비어 있는 서지 정보를 보조한다."""
    print(f"카카오 책 검색: {len(targets)}권 서지 보강")
    rows: dict[str, dict] = {}
    headers = {"Authorization": f"KakaoAK {rest_key}"}
    for i, isbn in enumerate(targets, 1):
        params = urllib.parse.urlencode({"target": "isbn", "query": isbn, "size": 1})
        data = http_get_json(f"{KAKAO_BOOK_URL}?{params}",
                             cache_name=cache_key("kakao", isbn=isbn),
                             refresh=refresh, offline=offline, extra_headers=headers)
        if not data:
            continue
        docs = data.get("documents") or []
        if not docs:
            continue
        doc = docs[0]
        rows[isbn] = {
            "source": "kakao",
            "title": strip_tags(doc.get("title")),
            "description": strip_tags(doc.get("contents")),
            "publisher": strip_tags(doc.get("publisher")),
            "published_date": parse_yyyymmdd(doc.get("datetime")),
            "list_price": int(doc.get("price") or 0) or None,
            "link": (doc.get("url") or "").strip(),
        }
        if i % 50 == 0:
            print(f"  · 카카오 {i}/{len(targets)}")
    note = "" if rows else "응답을 받지 못했습니다. REST API 키와 쿼터를 확인하세요."
    print(f"카카오 책 검색 완료: {len(rows)}권")
    return rows, note


def http_get_text(url: str, cache_name: str | None, refresh: bool, offline: bool,
                  retries: int = 3) -> str | None:
    """XML·텍스트 GET (사서추천도서 API용)."""
    if cache_name:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache_path = CACHE_DIR / cache_name
        if cache_path.exists() and not refresh:
            try:
                return cache_path.read_text(encoding="utf-8")
            except OSError:
                pass
        if offline:
            return None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                text = resp.read().decode("utf-8", errors="replace")
            if cache_name:
                try:
                    cache_path.write_text(text, encoding="utf-8")
                except OSError:
                    pass
            return text
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
            time.sleep(1.2 * attempt)
    return None


def fetch_saseo(api_key: str, days: int, refresh: bool, offline: bool,
                max_pages: int = 5) -> tuple[dict, str]:
    """국립중앙도서관 사서추천도서 Open API → ISBN별 추천 이유."""
    print("사서추천도서: 최근 추천 목록 조회")
    rows: dict[str, dict] = {}
    end = date.today()
    start = end - timedelta(days=days)
    ok = 0
    for dr_code in ("11", "6", "5", "4"):        # 문학·인문·사회·자연
        for page in range(max_pages):
            start_row = 1 + page * 100
            params = urllib.parse.urlencode({
                "key": api_key,
                "startRowNumApi": start_row,
                "endRowNumApi": start_row + 99,
                "start_date": start.strftime("%Y%m%d"),
                "end_date": end.strftime("%Y%m%d"),
                "drCode": dr_code,
            })
            cache_name = cache_key("saseo", dr=dr_code, page=page,
                                   s=start.isoformat(), e=end.isoformat())
            text = http_get_text(f"{SASEO_URL}?{params}", cache_name, refresh, offline)
            if not text:
                break
            try:
                root = ET.fromstring(text)
            except ET.ParseError:
                break
            records = []
            for el in root.iter():
                fields = {child.tag: (child.text or "").strip() for child in list(el)}
                if "recome_isbn" in fields or "recom_title" in fields:
                    records.append(fields)
            if not records:
                break
            ok += 1
            for rec in records:
                isbn = isbn_digits(rec.get("recome_isbn") or rec.get("recom_isbn") or "")
                isbn13 = isbn13_of(isbn)
                if not isbn13:
                    continue
                contents = strip_tags(rec.get("recom_contents") or rec.get("recom_mokcha") or "")
                rows[isbn13] = {
                    "source": "saseo",
                    "title": strip_tags(rec.get("recom_title") or ""),
                    "author": strip_tags(rec.get("recom_author") or ""),
                    "publisher": strip_tags(rec.get("recom_publisher") or ""),
                    "librarian_note": contents,
                    "recommend_year": rec.get("recom_year") or "",
                    "recommend_month": rec.get("recom_month") or "",
                    "class_nm": rec.get("decode") or "",
                }
            if len(records) < 100:
                break
    note = "" if rows else "추천 목록을 받지 못했습니다. 인증키와 검색 기간을 확인하세요."
    print(f"사서추천도서 완료: {len(rows)}권 (성공 호출 {ok}회)")
    return rows, note


def apply_enrichment(books: list, naver: dict, kakao: dict, saseo: dict) -> dict:
    """ISBN-13으로 서지 보강. 이미 값이 있는 필드는 덮어쓰지 않는다."""
    stats = {"naver": 0, "kakao": 0, "saseo": 0}
    for b in books:
        isbn = b.get("isbn13") or ""
        if not isbn:
            continue
        filled = b.setdefault("enrichment", [])
        for source, table in (("naver", naver), ("kakao", kakao)):
            row = table.get(isbn)
            if not row:
                continue
            used = False
            if not b.get("description") and row.get("description"):
                b["description"] = row["description"]
                used = True
            if not b.get("list_price") and row.get("list_price"):
                b["list_price"] = row["list_price"]
                used = True
            if not b.get("publisher") and row.get("publisher"):
                b["publisher"] = row["publisher"]
                used = True
            if not b.get("published_date") and row.get("published_date"):
                b["published_date"] = row["published_date"]
                used = True
            if used:
                if source not in filled:
                    filled.append(source)
                stats[source] += 1
        row = saseo.get(isbn)
        if row and not b.get("librarian_note") and row.get("librarian_note"):
            b["librarian_note"] = row["librarian_note"]
            if "saseo" not in filled:
                filled.append("saseo")
            stats["saseo"] += 1
    print(f"서지 보강 반영: 네이버 {stats['naver']} · 카카오 {stats['kakao']} · 사서추천 {stats['saseo']}")
    return stats


def fmt_isbn13(isbn13: str) -> str:
    if len(isbn13) != 13 or not isbn13.isdigit():
        return isbn13
    return f"{isbn13[:3]}-{isbn13[3:5]}-{isbn13[5:9]}-{isbn13[9:12]}-{isbn13[12]}"


def add_v2_fields(books: list) -> None:
    """v2 스키마 필드(ISBN-13·갱신일·보강 상태)를 모든 레코드에 채운다."""
    today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    for b in books:
        isbn13 = isbn13_of(b.get("isbn", ""))
        b["isbn13"] = isbn13
        b["isbn10"] = isbn10_of(isbn13)
        b["isbn_display"] = fmt_isbn13(isbn13)
        b["publisher"] = b.get("publisher", "") or ""
        b["published_date"] = b.get("published_date", "") or ""
        b.setdefault("list_price", None)
        b.setdefault("pages", None)
        b["description"] = b.get("description", "") or ""
        b.setdefault("librarian_note", "")
        b.setdefault("enrichment", [])
        b["updated_at"] = today
        b.pop("isbn", None)  # v1의 isbn은 isbn13으로 통일


''' + insert_before
src = src.replace(insert_before, enrich_block, 1)

# XML 파서 import
src = src.replace("import urllib.request\n", "import urllib.request\nimport xml.etree.ElementTree as ET\n", 1)

# ---------------------------------------------------------------- 5) write_outputs 교체
w_start = src.index("def write_outputs(books: list, sources: dict, query_stats: list) -> None:")
w_end = src.index("\n\ndef main() -> int:")
new_write = '''def write_outputs(books: list, sources: dict, query_stats: list, enrich_stats: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).astimezone()
    per_age, per_genre = {}, {}
    for b in books:
        for a in b["ages"]:
            per_age[a] = per_age.get(a, 0) + 1
        for g in b["genres"]:
            per_genre[g] = per_genre.get(g, 0) + 1

    total = len(books)

    def filled(field: str, numeric: bool = False) -> int:
        if numeric:
            return sum(1 for b in books if b.get(field))
        return sum(1 for b in books if str(b.get(field) or "").strip())

    coverage = {
        "isbn13": {"filled": filled("isbn13"), "total": total},
        "publisher": {"filled": filled("publisher"), "total": total},
        "published_date": {"filled": filled("published_date"), "total": total},
        "list_price": {"filled": filled("list_price", True), "total": total},
        "description": {"filled": filled("description"), "total": total},
        "librarian_note": {"filled": filled("librarian_note"), "total": total},
    }
    source_counts: dict[str, int] = {}
    for b in books:
        key = b.get("source") or "openlibrary"
        if key.startswith("openlibrary"):
            key = "openlibrary"
        source_counts[key] = source_counts.get(key, 0) + 1

    payload = {
        "schema_version": 2,
        "generated_at": now.isoformat(timespec="seconds"),
        "generated_at_label": now.strftime("%Y-%m-%d %H:%M"),
        "updated_at": now.strftime("%Y-%m-%d"),
        "total": total,
        "ages": [a for a in AGE_GROUPS if a["key"] != "all"],
        "genres": [g for g in GENRES if g["key"] != "all"],
        "sources": sources,
        "source_counts": source_counts,
        "coverage": coverage,
        "enrich_stats": enrich_stats,
        "counts": {"by_age": per_age, "by_genre": per_genre},
        "books": books,
    }

    json_path = DATA_DIR / "books_v2.json"
    with json_path.open("w", encoding="utf-8") as fp:
        json.dump(payload, fp, ensure_ascii=False, separators=(",", ":"))
    js_path = DATA_DIR / "books_v2.js"
    with js_path.open("w", encoding="utf-8") as fp:
        fp.write("/* 자동 생성: scripts/fetch_books.py — 직접 수정하지 마세요. */\\n")
        fp.write("window.__BOOKS_DATA__ = ")
        json.dump(payload, fp, ensure_ascii=False, separators=(",", ":"))
        fp.write(";\\n")

    print("\\n저장 완료")
    print(f"  · {json_path.relative_to(ROOT)}  ({json_path.stat().st_size / 1024 / 1024:.2f} MB, {total}권)")
    print(f"  · {js_path.relative_to(ROOT)}  ({js_path.stat().st_size / 1024 / 1024:.2f} MB)")
    print("\\n서지 보강 커버리지")
    for key, val in coverage.items():
        pct = (val["filled"] / max(1, val["total"])) * 100
        print(f"  {key:<15} {val['filled']:>5} / {val['total']}  ({pct:.1f}%)")
    print("\\n연령대별 권수")
    for a in AGE_GROUPS:
        if a["key"] != "all":
            print(f"  {a['label']:<18} {per_age.get(a['key'], 0):>4}권")


def build_sources(d4l_note: str, nyt_note: str, notes: dict, books: list,
                  keys: dict) -> dict:
    """대시보드가 읽는 출처 메타(연결 여부·기준·필요한 키)."""
    counts: dict[str, int] = {}
    for b in books:
        key = b.get("source") or "openlibrary"
        if key.startswith("openlibrary"):
            key = "openlibrary"
        counts[key] = counts.get(key, 0) + 1

    def item(key, label, basis, info, url, key_env, kind="rank"):
        return {
            "label": label, "basis": basis, "info": info, "url": url,
            "key_env": key_env, "kind": kind,
            "enabled": bool(counts.get(key)) or bool(keys.get(key)),
            "books": counts.get(key, 0),
        }

    return {
        "data4library": item(
            "data4library", "도서관 정보나루", "국내 공공도서관 대출·인기 기준(최근 1년)",
            d4l_note or "공공도서관 인기대출도서를 연령·주제별로 모았습니다.",
            "https://data4library.kr", "DATA4LIBRARY_API_KEY"),
        "openlibrary": item(
            "openlibrary", "Open Library", "해외 인기도서(트렌딩·평점)",
            "Open Library 주제별 인기 작품. API 키가 필요 없습니다.",
            "https://openlibrary.org", None),
        "nyt": item(
            "nyt", "NYT 베스트셀러", "뉴욕타임스 주간 베스트셀러",
            nyt_note or "Picture Books · Middle Grade · Young Adult 목록을 받아옵니다.",
            "https://developer.nytimes.com/docs/books-product/1/overview", "NYT_API_KEY"),
        "naver": item(
            "naver", "네이버 책 검색", "ISBN 기준 서지 보강",
            notes.get("naver") or "ISBN-13으로 소개·정가·출판일을 채웁니다.",
            "https://developers.naver.com/docs/serviceapi/search/book/book.md",
            "NAVER_CLIENT_ID / NAVER_CLIENT_SECRET", "enrich"),
        "kakao": item(
            "kakao", "카카오 책 검색", "ISBN 기준 서지 보강",
            notes.get("kakao") or "ISBN으로 소개·정가·출판사를 채웁니다(네이버 보조).",
            "https://developers.kakao.com/docs/ko/daum-search/dev-guide",
            "KAKAO_REST_API_KEY", "enrich"),
        "saseo": item(
            "saseo", "사서추천도서", "국립중앙도서관 사서 추천·추천 이유",
            notes.get("saseo") or "ISBN으로 사서 추천 이유를 붙입니다.",
            "https://www.nl.go.kr/NL/contents/N31101030900.do",
            "NL_SASEO_API_KEY (data.go.kr 활용신청)", "enrich"),
        "generated_at": datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M"),
    }
'''
src = src[:w_start] + new_write + src[w_end:]

# ---------------------------------------------------------------- 6) main 교체
m_start = src.index("def main() -> int:")
m_end = src.index('\n\nif __name__ == "__main__":')
new_main = '''def main() -> int:
    parser = argparse.ArgumentParser(description="유아·청소년 인기도서 데이터 수집 (v2)")
    parser.add_argument("--refresh", action="store_true", help="캐시를 무시하고 새로 받기")
    parser.add_argument("--offline", action="store_true", help="캐시만 사용")
    parser.add_argument("--limit", type=float, default=1.0, help="쿼리별 limit 배율 (기본 1.0)")
    parser.add_argument("--only-domestic", action="store_true",
                        help="Open Library는 캐시만 쓰고 도서관 정보나루만 새로 받기")
    parser.add_argument("--no-enrich", action="store_true", help="서지 보강 API는 호출하지 않기")
    parser.add_argument("--saseo-days", type=int, default=730,
                        help="사서추천도서를 훑을 최근 일수 (기본 730)")
    args = parser.parse_args()

    d4l_key = os.environ.get("DATA4LIBRARY_API_KEY", "").strip()
    nyt_key = os.environ.get("NYT_API_KEY", "").strip()
    naver_id = os.environ.get("NAVER_CLIENT_ID", "").strip()
    naver_secret = os.environ.get("NAVER_CLIENT_SECRET", "").strip()
    kakao_key = os.environ.get("KAKAO_REST_API_KEY", "").strip()
    saseo_key = (os.environ.get("NL_SASEO_API_KEY")
                 or os.environ.get("DATA_GO_KR_API_KEY") or "").strip()

    started = time.time()
    ol_books, query_stats, zero_queries = fetch_openlibrary(
        refresh=args.refresh, offline=args.offline or args.only_domestic,
        limit_scale=args.limit)
    books = dict(ol_books)

    d4l_books, d4l_note = ([],
        "도서관 정보나루 API 키가 없어 국내 도서는 비어 있습니다. "
        "(DATA4LIBRARY_API_KEY 환경변수를 설정하고 다시 실행하세요.)")
    if d4l_key:
        d4l_books, d4l_note = fetch_data4library(d4l_key, args.refresh, args.offline)
        for b in d4l_books:
            books[b["id"]] = b

    nyt_books, nyt_note = ([],
        "NYT_API_KEY가 없어 뉴욕타임스 베스트셀러는 아직 비어 있습니다. "
        "키를 연결하고 다시 실행하면 자동으로 채워집니다.")
    if nyt_key and not args.only_domestic:
        nyt_books, nyt_note = fetch_nyt(nyt_key, args.refresh, args.offline)
        merge_nyt(books, nyt_books)

    final = finalize(books)
    if not final:
        print("수집된 도서가 없습니다. 네트워크와 쿼리를 확인하세요.", file=sys.stderr)
        return 1

    add_v2_fields(final)

    # ---- 서지 보강 (ISBN-13 기준) ----
    enrich_stats = {"naver": 0, "kakao": 0, "saseo": 0}
    notes: dict[str, str] = {}
    if args.no_enrich:
        for k in enrich_stats:
            notes[k] = "스크립트 옵션(--no-enrich)으로 이번 실행에서 건너뛰었습니다."
    else:
        targets = [b["isbn13"] for b in final if b.get("isbn13")]
        naver_rows: dict = {}
        if naver_id and naver_secret:
            naver_rows, naver_note = fetch_naver(
                naver_id, naver_secret, targets, args.refresh, args.offline)
            notes["naver"] = naver_note or "네이버 책 검색으로 소개·정가·출판일을 보강했습니다."
        else:
            notes["naver"] = ("NAVER_CLIENT_ID·NAVER_CLIENT_SECRET이 없어 비어 있습니다. "
                              "키를 연결하면 ISBN-13 기준으로 소개·정가가 채워집니다.")

        kakao_rows: dict = {}
        if kakao_key:
            kakao_rows, kakao_note = fetch_kakao(kakao_key, targets, args.refresh, args.offline)
            notes["kakao"] = kakao_note or "카카오 책 검색으로 비어 있는 서지를 보조했습니다."
        else:
            notes["kakao"] = ("KAKAO_REST_API_KEY가 없어 비어 있습니다. "
                              "네이버 키가 있으면 카카오는 없어도 됩니다.")

        saseo_rows: dict = {}
        if saseo_key:
            saseo_rows, saseo_note = fetch_saseo(
                saseo_key, args.saseo_days, args.refresh, args.offline)
            notes["saseo"] = saseo_note or "사서추천도서의 추천 이유를 붙였습니다."
        else:
            notes["saseo"] = ("NL_SASEO_API_KEY가 없어 비어 있습니다. "
                              "국립중앙도서관 사서추천도서 API 신청 후 연결하세요.")

        enrich_stats = apply_enrichment(final, naver_rows, kakao_rows, saseo_rows)

    keys = {"data4library": d4l_key, "nyt": nyt_key, "naver": bool(naver_id and naver_secret),
            "kakao": kakao_key, "saseo": saseo_key, "openlibrary": True}
    sources = build_sources(d4l_note, nyt_note, notes, final, keys)

    write_outputs(final, sources, query_stats, enrich_stats)

    overseas = sum(1 for b in final if b["origin"] == "overseas")
    domestic = sum(1 for b in final if b["origin"] == "domestic")
    if zero_queries:
        print("\\n결과 0건 쿼리(확인 필요):")
        for s in zero_queries:
            print(f"  - {s['age']}/{s['genre']}: {s['q']}")
    print(f"\\n총 {len(final)}권 · 해외 {overseas} · 국내 {domestic} · "
          f"{time.time() - started:.1f}초")
    return 0'''
src = src[:m_start] + new_main + src[m_end:]

DST.write_text(src, encoding="utf-8")
print(f"작성: {DST} ({len(src.splitlines())}줄)")
