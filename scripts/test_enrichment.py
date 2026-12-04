#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
서지 보강 파서 단위 점검 (네트워크 없이)
========================================

실제 키 없이도 다음이 맞게 동작하는지 확인합니다.
  - 네이버/카카오 응답 → 소개·정가·출판일·출판사 매핑
  - 사서추천도서 XML → ISBN별 추천 이유
  - apply_enrichment: 비어 있는 값만 채우고, 이미 있는 값은 유지

실행: python3 scripts/test_enrichment.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_books as fb  # noqa: E402

failures: list[str] = []


def check(cond: bool, label: str) -> None:
    print(("  ✓ " if cond else "  ✗ ") + label)
    if not cond:
        failures.append(label)


NAVER = {
    "items": [{
        "title": "<b>해리 포터</b>와 마법사의 돌",
        "description": "해리 포터 시리즈의 <b>첫 권</b>. &quot;마법&quot; 학교 이야기.",
        "publisher": "문학수첩",
        "pubdate": "20191204",
        "price": "15000",
        "link": "https://search.shopping.naver.com/book/catalog/1",
    }]
}
KAKAO = {
    "documents": [{
        "title": "해리 포터와 마법사의 돌",
        "contents": "카카오가 준 소개",
        "publisher": "문학수첩",
        "datetime": "2019-12-04T00:00:00.000+09:00",
        "price": 15000,
        "url": "https://search.daum.net/search?w=bookpage&bookId=1",
    }]
}
SASEO_XML = """<?xml version="1.0" encoding="UTF-8"?>
<response>
  <totalCount>1</totalCount>
  <recomList>
    <recom>
      <recom_no>1</recom_no>
      <recom_title>해리 포터와 마법사의 돌</recom_title>
      <recom_author>J.K. 롤링</recom_author>
      <recom_publisher>문학수첩</recom_publisher>
      <recome_isbn>9788983920775</recome_isbn>
      <recom_contents>마법 학교에 입학한 소년의 성장을 그린 판타지의 고전.</recom_contents>
      <recom_year>2024</recom_year>
      <recom_month>5</recom_month>
      <decode>문학</decode>
      <publish_year>2019</publish_year>
    </recom>
  </recomList>
</response>"""

ISBN = "9788983920775"
BOOK = [{
    "id": "t1", "source": "data4library", "isbn13": ISBN,
    "publisher": "문학수첩",          # 이미 있음 → 보강이 덮어쓰면 안 됨
    "published_date": "", "list_price": None,
    "description": "", "librarian_note": "", "enrichment": [],
}]


def main() -> int:
    print("[1] ISBN 정규화")
    check(fb.isbn13_of("8983920775") == ISBN, "ISBN-10 → ISBN-13 변환")
    check(fb.isbn10_of(ISBN) == "8983920777", "ISBN-13 → ISBN-10 환산")
    check(fb.isbn10_of("9780306406157") == "0306406152", "ISBN-10 환산(검증값 0306406152)")
    check(fb.isbn10_of("9791100000000") == "", "979 접두는 ISBN-10 없음")
    check(fb.fmt_isbn13(ISBN) == "978-89-8392-077-5", "ISBN-13 표기 형식")
    check(fb.isbn13_of("9791100000000")[0:3] == "979", "979 접두 유지")

    print("\n[2] 네이버 응답 파싱")
    fb.http_get_json = lambda *a, **k: NAVER          # 네트워크 대체
    rows, note = fb.fetch_naver("id", "secret", [ISBN], False, False)
    row = rows.get(ISBN, {})
    check(row.get("title") == "해리 포터와 마법사의 돌", "HTML 태그·엔티티 제거")
    check(row.get("published_date") == "2019-12-04", "pubdate → YYYY-MM-DD")
    check(row.get("list_price") == 15000, "정가(price) 숫자 변환")
    check(row.get("publisher") == "문학수첩", "출판사")

    print("\n[3] 카카오 응답 파싱")
    fb.http_get_json = lambda *a, **k: KAKAO
    krows, _ = fb.fetch_kakao("key", [ISBN], False, False)
    krow = krows.get(ISBN, {})
    check(krow.get("description") == "카카오가 준 소개", "도서 소개(contents)")
    check(krow.get("published_date") == "2019-12-04", "datetime → YYYY-MM-DD")

    print("\n[4] 사서추천도서 XML 파싱")
    fb.http_get_text = lambda *a, **k: SASEO_XML
    srows, _ = fb.fetch_saseo("key", 30, False, False, max_pages=1)
    srow = srows.get(ISBN, {})
    check("판타지의 고전" in srow.get("librarian_note", ""), "추천 이유(자료내용)")
    check(srow.get("author") == "J.K. 롤링", "추천도서 저자")

    print("\n[5] 병합 규칙")
    stats = fb.apply_enrichment(BOOK, rows, krows, srows)
    b = BOOK[0]
    check(b["description"].startswith("해리 포터 시리즈의 첫 권"), "소개 채움(네이버 우선)")
    check(b["list_price"] == 15000, "정가 채움")
    check(b["publisher"] == "문학수첩", "기존 출판사 유지")
    check(b["published_date"] == "2019-12-04", "출판일 채움")
    check("판타지의 고전" in b["librarian_note"], "사서 추천 이유 채움")
    check(sorted(b["enrichment"]) == ["naver", "saseo"], f"출처 배지 {b['enrichment']}")
    check(stats["naver"] == 1 and stats["saseo"] == 1 and stats["kakao"] == 0,
          f"보강 통계 {stats}")

    print(f"\n결과: {'전체 통과' if not failures else str(len(failures)) + '건 실패'}")
    for f in failures:
        print("  -", f)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
