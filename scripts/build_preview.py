#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
유아·청소년 인기도서 대시보드 v2 — 데이터 정리 + 단일 HTML 빌드
================================================================

1) 기존 `work/books-dashboard/data/books.json`(v1)을 읽어 v2 스키마로 정리합니다.
   - ISBN-13 정규화(+ ISBN-10 환산), 출처 키 분리, 서지 보강 상태, 갱신일(updated_at)
   - 줄거리·정가·사서 추천 이유는 아직 비어 있습니다(네이버/카카오/사서추천 API 미연결).
     값이 없으면 UI에서 생략되거나 "서지 보강 연결 시 표시"로만 안내됩니다.
2) `data/nyt_web_YYYY-MM-DD.json`(NYT 공개 베스트셀러 페이지에서 받은 이번 주 목록)이 있으면
   NYT 어린이·청소년 베스트셀러 3개 목록(Picture Books · Middle Grade · Young Adult)을
   `source="nyt"` 도서로 병합합니다. API 키가 필요 없습니다.
   - 그 아래 기존 2), 3) 단계는 번호가 하나씩 밀립니다.
3) `index.html` 의 외부 데이터 태그를 인라인 데이터로 바꿔
   `downloads/book-dashboard-v2-preview.html` (단일 파일, file:// 더블클릭용)을 만듭니다.

실행:  python3 scripts/build_preview.py
"""

from __future__ import annotations

import json
import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # work/books-dashboard-v2
WORKSPACE = ROOT.parents[1]                          # 저장소 루트
V1_DATA = WORKSPACE / "work" / "books-dashboard" / "data" / "books.json"
DATA_DIR = ROOT / "data"
OUT_JSON = DATA_DIR / "books_v2.json"
OUT_JS = DATA_DIR / "books_v2.js"
TEMPLATE = ROOT / "index.html"
STANDALONE = WORKSPACE / "downloads" / "book-dashboard-v2-preview.html"

DATA_TAG = '<script src="data/books_v2.js"></script>'

SOURCE_META = {
    "data4library": {
        "label": "도서관 정보나루",
        "short": "🇰🇷 정보나루",
        "enabled": True,
        "basis": "국내 공공도서관 대출·인기 기준(최근 1년)",
        "info": "전국 공공도서관 인기대출도서. 나이·KDC 주제로 조회한 실제 대출 기록입니다.",
        "url": "https://data4library.kr",
        "key_env": "DATA4LIBRARY_API_KEY",
        "kind": "rank",
    },
    "openlibrary": {
        "label": "Open Library",
        "short": "🌍 Open Library",
        "enabled": True,
        "basis": "해외 인기도서(트렌딩·평점·읽은 사람 수)",
        "info": "Open Library의 주제별 인기 작품. 평점·읽은 사람 수로 정렬합니다.",
        "url": "https://openlibrary.org",
        "key_env": None,
        "kind": "rank",
    },
    "nyt": {
        "label": "NYT 베스트셀러",
        "short": "🇺🇸 NYT",
        "enabled": True,
        "basis": "뉴욕타임스 주간 베스트셀러 (Picture Books · Middle Grade · Young Adult)",
        "info": "뉴욕타임스 책장 베스트셀러 공개 페이지의 주간 목록(Picture Books · Middle Grade · Young Adult)을 "
                "그대로 가져옵니다. 순위·주 수·출판사·대상 연령·소개·표지가 함께 들어옵니다.",
        "url": "https://www.nytimes.com/books/best-sellers/",
        "key_env": None,
        "kind": "rank",
    },
    "naver": {
        "label": "네이버 책 검색",
        "short": "네이버",
        "enabled": False,
        "basis": "ISBN 기준 서지 보강",
        "info": "ISBN-13으로 조회해 책 소개(줄거리)·정가·출판일·쪽수를 채웁니다.",
        "url": "https://developers.naver.com/docs/serviceapi/search/book/book.md",
        "key_env": "NAVER_CLIENT_ID / NAVER_CLIENT_SECRET",
        "kind": "enrich",
    },
    "kakao": {
        "label": "카카오 책 검색",
        "short": "카카오",
        "enabled": False,
        "basis": "ISBN 기준 서지 보강",
        "info": "ISBN으로 조회해 책 소개·정가·출판사를 채웁니다(네이버 보조).",
        "url": "https://developers.kakao.com/docs/ko/daum-search/dev-guide",
        "key_env": "KAKAO_REST_API_KEY",
        "kind": "enrich",
    },
    "saseo": {
        "label": "사서추천도서",
        "short": "사서추천",
        "enabled": False,
        "basis": "국립중앙도서관 사서 추천·추천 이유",
        "info": "국립중앙도서관 사서추천도서 API. ISBN으로 연결해 '사서 추천 이유'를 붙입니다.",
        "url": "https://www.nl.go.kr/NL/contents/N31101030900.do",
        "key_env": "NL_SASEO_API_KEY (data.go.kr 활용신청)",
        "kind": "enrich",
    },
}


HANGUL_RE = re.compile(r"[가-힣]")
LATIN_RE = re.compile(r"[A-Za-z]")

LANG_META = {
    "ko": {"label": "한국어 책", "short": "한국어", "flag": "🇰🇷"},
    "en": {"label": "영어 책", "short": "영어", "flag": "🇺🇸"},
}


def detect_lang(book: dict) -> str:
    """책 제목 표기로 한국어 책(ko) / 영어 책(en)을 가른다.

    - 제목에 한글이 한 글자라도 있으면 한국어 책(번역서 포함).
    - 한글 없이 영문 알파벳이 있으면 영어 책(정보나루의 원서·영문 교재 포함).
    - 숫자·기호만 있는 제목('1984')은 국내 출판·번역 서지(지음/옮김)가 붙은 정보나루
      도서이므로 한국어 책으로 둔다.
    """
    title = book.get("title") or ""
    if HANGUL_RE.search(title):
        return "ko"
    if LATIN_RE.search(title):
        return "en"
    return "en" if book.get("source") in ("openlibrary", "nyt") else "ko"


def isbn13_of(raw: str) -> str:
    digits = re.sub(r"[^0-9Xx]", "", (raw or "")).upper()
    if len(digits) == 13 and digits.isdigit():
        return digits
    if len(digits) == 10:
        core = "978" + digits[:9]
        return core + isbn13_check(core)
    return ""


def isbn13_check(first12: str) -> str:
    total = sum((1 if i % 2 == 0 else 3) * int(d) for i, d in enumerate(first12))
    return str((10 - total % 10) % 10)


def isbn10_of(isbn13: str) -> str:
    """978 접두 ISBN-13 → ISBN-10 환산(979는 ISBN-10이 존재하지 않음)."""
    if len(isbn13) != 13 or not isbn13.startswith("978") or not isbn13.isdigit():
        return ""
    core = isbn13[3:12]
    total = sum((i + 1) * int(d) for i, d in enumerate(core))
    check = total % 11
    return core + ("X" if check == 10 else str(check))


def fmt_isbn13(isbn13: str) -> str:
    if len(isbn13) != 13:
        return isbn13
    return f"{isbn13[:3]}-{isbn13[3:5]}-{isbn13[5:9]}-{isbn13[9:12]}-{isbn13[12]}"


def build_v2(v1: dict) -> dict:
    gen = v1.get("generated_at", "")
    try:
        updated_at = datetime.fromisoformat(gen).astimezone().strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001
        updated_at = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")

    books = []
    for b in v1.get("books", []):
        src = b.get("source") or ("data4library" if b.get("origin") == "domestic" else "openlibrary")
        if src.startswith("openlibrary"):
            src = "openlibrary"
        isbn13 = isbn13_of(b.get("isbn", ""))
        rec = {
            "id": b["id"],
            "source": src,
            "origin": b.get("origin", "overseas"),
            "title": b.get("title", ""),
            "author": b.get("author", ""),
            "publisher": b.get("publisher", ""),
            "year": b.get("year"),
            "published_date": "",
            "isbn13": isbn13,
            "isbn10": isbn10_of(isbn13),
            "isbn_display": fmt_isbn13(isbn13),
            "list_price": None,
            "pages": None,
            "description": b.get("description") or "",
            "librarian_note": "",
            "enrichment": [],
            "cover_url": b.get("cover_url", ""),
            "ages": b.get("ages", []),
            "genres": b.get("genres", []),
            "subjects": b.get("subjects", []),
            "rating": b.get("rating"),
            "rating_count": b.get("rating_count") or 0,
            "readinglog_count": b.get("readinglog_count") or 0,
            "want_to_read_count": b.get("want_to_read_count") or 0,
            "loan_count": b.get("loan_count") or 0,
            "class_no": b.get("class_no", ""),
            "class_nm": b.get("class_nm", ""),
            "vol": b.get("vol", ""),
            "edition_count": b.get("edition_count") or 0,
            "nyt_rank": b.get("nyt_rank"),
            "nyt_list": b.get("nyt_list", ""),
            "nyt_weeks_on_list": b.get("nyt_weeks_on_list") or 0,
            "popularity": b.get("popularity", 0),
            "pop_norm": b.get("pop_norm", 0),
            "popularity_rank": b.get("popularity_rank"),
            "d4l_url": b.get("d4l_url", ""),
            "openlibrary_url": b.get("openlibrary_url", ""),
            "kyobo_url": b.get("kyobo_url", ""),
            "yes24_url": b.get("yes24_url", ""),
            "updated_at": updated_at,
        }
        books.append(rec)

    # 정렬·순위·집계는 merge_nyt_web 병합 뒤 refresh_aggregates()에서 한 번만 계산한다.
    return {
        "schema_version": 2,
        "generated_at": v1.get("generated_at", ""),
        "generated_at_label": v1.get("generated_at_label", ""),
        "updated_at": updated_at,
        "total": len(books),
        "ages": v1.get("ages", []),
        "genres": v1.get("genres", []),
        "sources": {},
        "source_counts": {},
        "coverage": {},
        "counts": {},
        "books": books,
    }


# ---------------------------------------------------------------------------
# NYT 공개 베스트셀러 페이지 캡처 병합 (API 키 불필요)
# ---------------------------------------------------------------------------

NYT_SMALL_WORDS = {
    "a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "into",
    "nor", "of", "on", "or", "over", "per", "the", "to", "up", "via", "with",
}


def _title_word(word: str) -> str:
    low = word.lower()
    for i, ch in enumerate(low):
        if ch.isalpha():
            return low[:i] + ch.upper() + low[i + 1:]
    return low


def title_case(raw: str) -> str:
    """NYT 페이지의 전부 대문자 제목을 책 제목 표기로 바꾼다."""
    words = (raw or "").split()
    out = []
    for i, w in enumerate(words):
        if w.lower() in NYT_SMALL_WORDS and i > 0 and not out[-1].endswith((":", ".", "!", "?")):
            out.append(w.lower())
        else:
            out.append(_title_word(w))
    text = " ".join(out)
    return text[:1].upper() + text[1:] if text else text


def clean_author(raw: str) -> str:
    a = re.sub(r"^\s*by\s+", "", (raw or "").strip(), flags=re.I)
    a = a.replace(". Illustrated by ", " · illustrated by ")
    a = a.replace(". Translated by ", " · translated by ")
    return a.rstrip(".")


def split_age_note(desc: str) -> tuple[str, str]:
    """소개 끝의 '(Ages 4 to 8)'를 떼어내 표시용 문구로 만든다."""
    text = (desc or "").strip()
    m = re.search(r"\s*\(Ages?\s+([^)]+)\)\s*$", text, flags=re.I)
    if not m:
        return text, ""
    note = m.group(1).strip()
    note = re.sub(r"\s+to\s+", "–", note, flags=re.I)
    note = re.sub(r"\s+and\s+up$", "+", note, flags=re.I)
    return text[: m.start()].strip(), ("Ages " + note)


def latest_nyt_capture() -> Path | None:
    found = sorted(DATA_DIR.glob("nyt_web_*.json"))
    return found[-1] if found else None


def merge_nyt_web(payload: dict, capture_path: Path) -> tuple[int, str]:
    cap = json.loads(capture_path.read_text(encoding="utf-8"))
    list_date = cap.get("list_date", "")
    updated = payload.get("updated_at") or datetime.now().strftime("%Y-%m-%d")

    books = [b for b in payload.get("books", []) if b.get("source") != "nyt"]
    added: list[dict] = []
    list_meta: list[dict] = []

    for li, lst in enumerate(cap.get("lists", [])):
        list_meta.append({
            "list": lst.get("list", ""),
            "name": lst.get("name", ""),
            "name_ko": lst.get("name_ko", ""),
            "url": lst.get("url", ""),
            "books": len(lst.get("books", [])),
        })
        for item in lst.get("books", []):
            isbn13 = isbn13_of(item.get("isbn13", ""))
            title = title_case(item.get("title", ""))
            if not title:
                continue
            desc, age_note = split_age_note(item.get("description", ""))
            rank = int(item.get("rank") or 0)
            q = urllib.parse.quote_plus(title)
            added.append({
                "id": "nyt-" + (isbn13 or urllib.parse.quote(title, safe="")),
                "source": "nyt",
                "origin": "overseas",
                "title": title,
                "author": clean_author(item.get("author", "")),
                "publisher": (item.get("publisher") or "").strip(),
                "year": None,
                "published_date": "",
                "isbn13": isbn13,
                "isbn10": isbn10_of(isbn13),
                "isbn_display": fmt_isbn13(isbn13),
                "list_price": None,
                "pages": None,
                "description": desc,
                "librarian_note": "",
                "enrichment": [],
                "cover_url": (item.get("cover_url") or "").strip(),
                "ages": list(lst.get("ages", [])),
                "genres": list(lst.get("genres", [])),
                "subjects": [],
                "rating": None,
                "rating_count": 0,
                "readinglog_count": 0,
                "want_to_read_count": 0,
                "loan_count": 0,
                "class_no": "",
                "class_nm": "",
                "vol": "",
                "edition_count": 0,
                "nyt_rank": rank,
                "nyt_list": lst.get("name", ""),
                "nyt_list_ko": lst.get("name_ko", ""),
                "nyt_list_url": lst.get("url", ""),
                "nyt_list_date": list_date,
                "nyt_weeks_on_list": int(item.get("weeks") or 0),
                "nyt_age_note": age_note,
                "nyt_url": item.get("url", "") or lst.get("url", ""),
                "popularity": float(1000 - li * 100 - rank),
                "pop_norm": None,
                "d4l_url": "",
                "openlibrary_url": "",
                "kyobo_url": "https://search.kyobobook.co.kr/search?keyword=" + q,
                "yes24_url": "https://www.yes24.com/Product/Search?domain=ALL&query=" + q,
                "updated_at": updated,
            })

    payload["books"] = books + added
    payload["nyt"] = {
        "list_date": list_date,
        "captured_at": cap.get("captured_at", ""),
        "source": cap.get("source", ""),
        "lists": list_meta,
    }
    return len(added), list_date


def refresh_aggregates(payload: dict) -> None:
    """정렬·순위·출처 집계·커버리지를 다시 계산한다(병합 후 공통)."""
    books = payload["books"]
    books.sort(key=lambda x: (
        x.get("pop_norm") is None,
        -(x.get("pop_norm") or 0),
        -(x.get("popularity") or 0),
        x["title"],
    ))
    for rank, b in enumerate(books, 1):
        b["rank"] = rank

    total = len(books)
    by_src: dict[str, int] = {}
    for b in books:
        by_src[b["source"]] = by_src.get(b["source"], 0) + 1

    sources = {}
    for key, meta in SOURCE_META.items():
        if meta["kind"] != "rank" and not by_src.get(key):
            continue
        item = dict(meta)
        item["books"] = by_src.get(key, 0)
        item["enabled"] = bool(item["books"]) or meta["enabled"]
        sources[key] = item

    def filled(field: str) -> int:
        return sum(1 for b in books if str(b.get(field) or "").strip())

    per_age, per_genre, per_lang = {}, {}, {}
    for b in books:
        b["lang"] = detect_lang(b)
        per_lang[b["lang"]] = per_lang.get(b["lang"], 0) + 1
        for a in b["ages"]:
            per_age[a] = per_age.get(a, 0) + 1
        for g in b["genres"]:
            per_genre[g] = per_genre.get(g, 0) + 1

    payload["total"] = total
    payload["sources"] = sources
    payload["source_counts"] = by_src
    payload["coverage"] = {
        "isbn13": {"filled": filled("isbn13"), "total": total},
        "publisher": {"filled": filled("publisher"), "total": total},
        "description": {"filled": filled("description"), "total": total},
        "published_date": {"filled": filled("published_date"), "total": total},
        "list_price": {"filled": sum(1 for b in books if b.get("list_price")), "total": total},
        "librarian_note": {"filled": filled("librarian_note"), "total": total},
    }
    payload["counts"] = {"by_age": per_age, "by_genre": per_genre, "by_lang": per_lang}
    payload["languages"] = [dict(key=k, **v) for k, v in LANG_META.items()]



def write_data(payload: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    OUT_JSON.write_text(text, encoding="utf-8")
    OUT_JS.write_text(
        "/* 자동 생성: scripts/build_preview.py — 직접 수정하지 마세요. */\n"
        "window.__BOOKS_DATA__ = " + text + ";\n",
        encoding="utf-8",
    )
    print(f"  · {OUT_JSON.relative_to(WORKSPACE)} ({OUT_JSON.stat().st_size/1024/1024:.2f} MB, {payload['total']}권)")
    print(f"  · {OUT_JS.relative_to(WORKSPACE)} ({OUT_JS.stat().st_size/1024/1024:.2f} MB)")


def build_standalone(payload: dict) -> None:
    html = TEMPLATE.read_text(encoding="utf-8")
    if DATA_TAG not in html:
        raise SystemExit(f"index.html 에서 데이터 태그를 찾지 못했습니다: {DATA_TAG}")

    data_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    # </script> 로 스크립트가 끊기지 않게 '<' 를 이스케이프한다.
    data_json = data_json.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    inline = (
        "<script>/* 빌드 시 데이터 인라인: scripts/build_preview.py */\n"
        "window.__BOOKS_DATA__ = " + data_json + "; window.__BOOKS_INLINE__ = true;</script>"
    )
    out = html.replace(DATA_TAG, inline)
    STANDALONE.parent.mkdir(parents=True, exist_ok=True)
    STANDALONE.write_text(out, encoding="utf-8")
    print(f"  · {STANDALONE.relative_to(WORKSPACE)} ({STANDALONE.stat().st_size/1024/1024:.2f} MB)")


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="v2 데이터 확인 + 단일 HTML 빌드")
    parser.add_argument("--from-v1", action="store_true",
                        help="기존 v1 books.json을 v2 스키마로 변환해 data/books_v2.json 을 다시 만듭니다")
    parser.add_argument("--no-nyt", action="store_true",
                        help="NYT 웹 캡처(data/nyt_web_*.json)를 병합하지 않습니다")
    args = parser.parse_args()

    if args.from_v1 or not OUT_JSON.exists():
        if not V1_DATA.exists():
            raise SystemExit(f"v1 데이터가 없습니다: {V1_DATA}")
        v1 = json.loads(V1_DATA.read_text(encoding="utf-8"))
        payload = build_v2(v1)
        print("v2 데이터 생성 (v1 → v2 변환)")
    else:
        payload = json.loads(OUT_JSON.read_text(encoding="utf-8"))
        print(f"기존 v2 데이터 사용: {OUT_JSON.relative_to(WORKSPACE)} ({payload['total']}권)")

    if not args.no_nyt:
        capture = latest_nyt_capture()
        if capture:
            n, list_date = merge_nyt_web(payload, capture)
            print(f"NYT 베스트셀러 병합: {n}권 · {list_date} 목록 ({capture.name})")
        else:
            print("NYT 웹 캡처 파일이 없어 병합을 건너뜁니다 (data/nyt_web_*.json)")

    refresh_aggregates(payload)
    write_data(payload)

    print("단일 HTML 빌드")
    build_standalone(payload)
    print("\n출처별 권수")
    for k, n in payload["source_counts"].items():
        print(f"  {k:<15} {n:>5}권")
    print("\n언어별 권수")
    for k, v in (payload["counts"].get("by_lang") or {}).items():
        print(f"  {LANG_META.get(k, {}).get('label', k):<10} {v:>5}권")
    print("\n서지 정보 채움률")
    for k, v in payload["coverage"].items():
        print(f"  {k:<15} {v['filled']:>5} / {v['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
