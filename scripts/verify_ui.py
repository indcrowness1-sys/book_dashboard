#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
index.html 자동 점검
====================

브라우저 없이 대시보드의 핵심 로직을 실제로 실행해 확인합니다.

  1) index.html 안의 자바스크립트 문법 (esprima)
  2) data/books.json 스키마·값 검증 (필수 필드, 연령/장르 키, 중복 ID, 표지 URL)
  3) QuickJS 로 대시보드 스크립트를 실행해
     - 연령대/장르/검색 필터가 실제로 걸러지는지
     - 정렬(인기·평점·연도)이 맞는지
     - CSV 셀 이스케이프, 내보내기 14개 열 구성이 맞는지
     - 엑셀용 BOM(\uFEFF)이 붙는지

실행: python3 scripts/verify_ui.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "index.html"
DATA = ROOT / "data" / "books.json"

REQUIRED_BOOK_FIELDS = [
    "id", "title", "author", "year", "origin", "ages", "genres",
    "popularity", "cover_url", "openlibrary_url", "kyobo_url", "yes24_url",
]

AGE_KEYS = {"baby", "toddler", "elem_low", "elem_mid", "elem_high", "middle", "high"}
GENRE_KEYS = {"literature", "picture", "science", "history", "math", "english", "arts"}

failures: list[str] = []
checks = 0


def check(cond: bool, label: str) -> None:
    global checks
    checks += 1
    if cond:
        print(f"  ✓ {label}")
    else:
        print(f"  ✗ {label}")
        failures.append(label)


def main() -> int:
    if not HTML.exists() or not DATA.exists():
        print("index.html 또는 data/books.json 이 없습니다. 먼저 fetch_books.py 를 실행하세요.")
        return 1

    html = HTML.read_text(encoding="utf-8")
    data = json.loads(DATA.read_text(encoding="utf-8"))

    # ---------------------------------------------------------------- 1. 문법
    print("\n[1] 자바스크립트 문법")
    try:
        import esprima
    except ImportError:
        print("  ! esprima 가 없어 문법 검사를 건너뜁니다 (pip install esprima)")
        esprima = None

    scripts = re.findall(r"<script(?![^>]*src=)[^>]*>(.*?)</script>", html, re.S)
    check(len(scripts) == 1, f"인라인 스크립트 {len(scripts)}개 발견")
    if esprima and scripts:
        try:
            esprima.parseScript(scripts[0], {"tolerant": True})
            check(True, "esprima 파싱 통과 (문법 오류 없음)")
        except Exception as exc:  # noqa: BLE001
            check(False, f"문법 오류: {exc}")

    ids = set(re.findall(r'id="([^"]+)"', html))
    used = set(re.findall(r"\$\('([^']+)'\)", html))
    check(not (used - ids), f"참조하는 DOM id 누락 없음 (누락: {sorted(used - ids) or '없음'})")

    # ---------------------------------------------------------------- 2. 데이터
    print("\n[2] 데이터 스키마")
    books = data.get("books") or []
    check(len(books) > 300, f"도서 {len(books)}권 (300권 이상)")
    check(data.get("total") == len(books), "total 값과 books 길이 일치")

    missing = [f for b in books for f in REQUIRED_BOOK_FIELDS if f not in b]
    check(not missing, f"필수 필드 누락 없음 (누락: {sorted(set(missing)) or '없음'})")

    bad_age = sorted({a for b in books for a in b["ages"] if a not in AGE_KEYS})
    bad_genre = sorted({g for b in books for g in b["genres"] if g not in GENRE_KEYS})
    check(not bad_age, f"연령 키 정상 (이상값: {bad_age or '없음'})")
    check(not bad_genre, f"장르 키 정상 (이상값: {bad_genre or '없음'})")

    ids_list = [b["id"] for b in books]
    check(len(set(ids_list)) == len(ids_list), "도서 ID 중복 없음")
    check(all(b["title"].strip() for b in books), "제목 빈 값 없음")
    check(all(b["author"].strip() for b in books), "저자 빈 값 없음")
    check(all(isinstance(b["year"], int) and 1900 <= b["year"] <= 2027 for b in books), "출간연도 범위 정상(1900~2027)")

    cover_ok = sum(1 for b in books if b["cover_url"].startswith("https://"))
    check(cover_ok / len(books) > 0.9, f"표지 URL 보유 {cover_ok}/{len(books)} (90% 이상)")

    dom_books = [b for b in books if b["origin"] == "domestic"]
    check(len(dom_books) > 200, f"국내 도서 {len(dom_books)}권 수집")
    check(all(b.get("loan_count") for b in dom_books), "국내 도서 대출횟수 값 존재")
    check(all(b.get("cover_url", "").startswith("https://") for b in dom_books), "국내 도서 표지 URL 정상")
    check(data["sources"]["data4library"]["enabled"] and data["sources"]["data4library"]["books"] == len(dom_books),
          "소스 요약의 국내 권수 일치")

    labels_age = {a["key"]: a["label"] for a in data["ages"]}
    labels_genre = {g["key"]: g["label"] for g in data["genres"]}
    check(set(labels_age) == AGE_KEYS, "연령대 라벨 7종 정의")
    check(set(labels_genre) == GENRE_KEYS, "장르 라벨 7종 정의")

    # ---------------------------------------------------------------- 3. 실행
    print("\n[3] 대시보드 로직 실행 (QuickJS)")
    try:
        import quickjs
    except ImportError:
        print("  ! quickjs 가 없어 로직 실행 점검을 건너뜁니다 (pip install quickjs)")
        return report()

    ctx = quickjs.Context()

    stub = r"""
    var __listeners = {};
    function fakeEl(id){
      return {
        id: id || '', value: '', textContent: '', innerHTML: '', hidden: false, checked: false,
        style: {}, dataset: {},
        classList: { add: function(){}, remove: function(){}, toggle: function(){}, contains: function(){ return false; } },
        addEventListener: function(){}, removeEventListener: function(){},
        appendChild: function(){}, removeChild: function(){}, focus: function(){},
        querySelector: function(){ return null; }, querySelectorAll: function(){ return []; },
        setAttribute: function(){}, getAttribute: function(){ return null; },
        closest: function(){ return null; }
      };
    }
    var document = {
      body: fakeEl('body'),
      addEventListener: function(name, fn){ __listeners[name] = fn; },
      getElementById: function(id){ return fakeEl(id); },
      createElement: function(){ return fakeEl(''); },
      querySelector: function(){ return null; },
      querySelectorAll: function(){ return []; },
      execCommand: function(){ return true; }
    };
    var window = this;
    var navigator = { clipboard: null };
    var location = { search: '', pathname: '/' };
    var fetch = function(){ return Promise.reject(new Error('no fetch in test')); };
    var URL = { createObjectURL: function(){ return 'blob:test'; }, revokeObjectURL: function(){} };
    var Blob = function(){};
    var alert = function(){};
    """

    try:
        ctx.eval(stub)
        ctx.eval(scripts[0])
        check(True, "대시보드 스크립트 로드")
    except Exception as exc:  # noqa: BLE001
        check(False, f"스크립트 실행 실패: {exc}")
        return report()

    ctx.eval("var D = " + json.dumps(data, ensure_ascii=False) + ";")
    ctx.eval("window.__BOOKS_DASHBOARD__.setData(D);")
    ctx.eval("var H = window.__BOOKS_DASHBOARD__;")

    # 필터: 연령
    ctx.eval("H.state.age='middle'; H.state.genre='all'; H.state.origin='all'; H.state.q='';")
    n_middle = ctx.eval("D.books.filter(H.matches).length")
    expect_middle = sum(1 for b in books if "middle" in b["ages"])
    check(int(n_middle) == expect_middle and expect_middle > 0,
          f"연령 필터(중등) {int(n_middle)}권 = 기대값 {expect_middle}")

    # 필터: 장르
    ctx.eval("H.state.age='all'; H.state.genre='science';")
    n_science = int(ctx.eval("D.books.filter(H.matches).length"))
    expect_science = sum(1 for b in books if "science" in b["genres"])
    check(n_science == expect_science and n_science > 0,
          f"장르 필터(과학·자연) {n_science}권 = 기대값 {expect_science}")

    # 필터: 검색
    ctx.eval("H.state.genre='all'; H.state.q='harry';")
    n_harry = int(ctx.eval("D.books.filter(H.matches).length"))
    expect_harry = sum(1 for b in books
                       if "harry" in (b["title"] + " " + b["author"] + " " + " ".join(b["subjects"]) + " " + b["isbn"]).lower())
    check(n_harry == expect_harry, f"검색('harry') {n_harry}권 = 기대값 {expect_harry}")

    # 필터: 국내
    ctx.eval("H.state.q=''; H.state.origin='domestic'; H.state.sort='popularity';")
    n_dom = int(ctx.eval("D.books.filter(H.matches).length"))
    expect_dom = sum(1 for b in books if b["origin"] == "domestic")
    check(n_dom == expect_dom and n_dom > 0, f"국내 필터 {n_dom}권 = 기대값 {expect_dom}")

    # 필터: 국내 + 초등 저학년 + 과학
    ctx.eval("H.state.age='elem_low'; H.state.genre='science';")
    n_dom_cell = int(ctx.eval("D.books.filter(H.matches).length"))
    expect_dom_cell = sum(1 for b in books if b["origin"] == "domestic"
                          and "elem_low" in b["ages"] and "science" in b["genres"])
    check(n_dom_cell == expect_dom_cell and n_dom_cell > 0,
          f"국내·초등 저학년·과학 {n_dom_cell}권 = 기대값 {expect_dom_cell}")

    # 정렬: 연도
    ctx.eval("H.state.origin='all'; H.state.sort='year';")
    sorted_years = ctx.eval("JSON.stringify(H.sortList(D.books).slice(0,5).map(function(b){return b.year;}))")
    years = json.loads(sorted_years)
    check(years == sorted(years, reverse=True), f"연도 정렬 내림차순 {years}")

    # 정렬: 평점
    ctx.eval("H.state.sort='rating';")
    ratings = json.loads(ctx.eval("JSON.stringify(H.sortList(D.books).slice(0,5).map(function(b){return b.rating;}))"))
    check(all(r is not None for r in ratings) and ratings == sorted(ratings, reverse=True),
          f"평점 정렬 내림차순 {ratings}")

    # 정렬: 인기 (출처별 백분위 pop_norm 기준)
    ctx.eval("H.state.age='all'; H.state.genre='all'; H.state.origin='all'; H.state.sort='popularity';")
    norms = json.loads(ctx.eval("JSON.stringify(H.sortList(D.books).slice(0,8).map(function(b){return b.pop_norm;}))"))
    check(all(n is not None for n in norms) and norms == sorted(norms, reverse=True),
          f"인기 정렬(출처별 백분위) 내림차순 {norms[:3]}...")
    mixed = json.loads(ctx.eval("JSON.stringify(H.sortList(D.books).slice(0,30).map(function(b){return b.origin;}))"))
    check("domestic" in mixed and "overseas" in mixed, "인기 정렬에서 국내·해외가 함께 섞임")

    # CSV
    # CSV
    check(ctx.eval("H.csvCell('a,b')") == '"a,b"', "CSV: 쉼표 셀 따옴표 처리")
    check(ctx.eval('H.csvCell(\'he said "hi"\')') == '"he said ""hi"""', "CSV: 큰따옴표 이스케이프")
    check(ctx.eval("H.csvCell('line1'+String.fromCharCode(10)+'line2')") == '"line1\nline2"', "CSV: 줄바꿈 셀 따옴표 처리")
    cols = int(ctx.eval("H.rowFor(D.books[0], 0).length"))
    check(cols == 16, f"CSV 열 {cols}개 (순위·제목·저자·연도·연령·장르·구분·평점·평가수·ISBN·표지·OL·교보·예스24·출판사·대출횟수)")
    check("\\uFEFF" in html, "CSV에 UTF-8 BOM 추가 (엑셀 한글 깨짐 방지)")

    # 내보내기 문구/버튼
    for label in ("CSV", "클립보드", "JSON"):
        check(label in html, f"내보내기 UI에 '{label}' 포함")

    smoke_test(data, scripts[0])
    return report()


def smoke_test(data: dict, script: str) -> None:
    """가짜 DOM으로 boot→렌더링까지 실제 실행해 런타임 오류와 화면 구성을 확인한다."""
    print("\n[4] 화면 렌더링 스모크 테스트 (가짜 DOM)")
    import quickjs

    ctx = quickjs.Context()
    ctx.eval(r"""
    var __els = {};
    function makeEl(id){
      return { id:id||'', value:'', textContent:'', innerHTML:'', hidden:false, checked:false,
        style:{}, dataset:{}, children:[],
        classList:{add:function(){},remove:function(){},toggle:function(){},contains:function(){return false;}},
        addEventListener:function(){}, removeEventListener:function(){},
        appendChild:function(c){this.children.push(c);}, removeChild:function(){}, focus:function(){},
        querySelector:function(){return null;}, querySelectorAll:function(){return [];},
        setAttribute:function(){}, getAttribute:function(){return null;}, closest:function(){return null;} };
    }
    var document = {
      body: makeEl('body'),
      addEventListener:function(){},
      getElementById:function(id){ if(!__els[id]) __els[id]=makeEl(id); return __els[id]; },
      createElement:function(){ return makeEl(''); },
      querySelector:function(){return null;}, querySelectorAll:function(){return [];},
      execCommand:function(){return true;}
    };
    var window = this;
    var navigator = { clipboard:null };
    var location = { search:'', pathname:'/' };
    var history = { replaceState:function(){} };
    var fetch = function(){ return Promise.reject(new Error('no fetch')); };
    function URL(){} URL.createObjectURL=function(){return 'blob:x';}; URL.revokeObjectURL=function(){};
    function Blob(){}
    function URLSearchParams(){}
    URLSearchParams.prototype.get=function(){return null;};
    URLSearchParams.prototype.set=function(){};
    URLSearchParams.prototype.toString=function(){return '';};
    """)
    try:
        ctx.eval(script)
        ctx.eval("var D = " + json.dumps(data, ensure_ascii=False) + ";")
        ctx.eval("window.__BOOKS_DASHBOARD__.boot(D);")
        cards = int(ctx.eval("(function(){var h=document.getElementById('grid').innerHTML;return h.split('class=\"card').length-1;})()"))
        meta = ctx.eval("document.getElementById('resultMeta').innerHTML")
        check(cards == 60, f"첫 화면 카드 {cards}개 렌더링 (한 페이지 60개)")
        check(str(data["total"]) in str(meta), f"결과 요약에 전체 권수 표시 → {str(meta)[:40]}…")
        check('class="rank"' in ctx.eval("document.getElementById('grid').innerHTML"), "카드에 순위 배지 포함")
        check('교보문고' in ctx.eval("document.getElementById('grid').innerHTML"), "카드에 교보문고 링크 포함")

        ctx.eval("var H=window.__BOOKS_DASHBOARD__; H.state.age='middle'; H.state.origin='all'; H.state.q=''; H.apply();")
        n = int(ctx.eval("(function(){var h=document.getElementById('grid').innerHTML;return h.split('class=\"card').length-1;})()"))
        meta2 = ctx.eval("document.getElementById('resultMeta').innerHTML")
        expect = sum(1 for b in data["books"] if "middle" in b["ages"])
        check(n == min(60, expect) and str(expect) in str(meta2), f"연령 필터 후 {n}개 카드 · 요약 '{str(meta2)[:30]}'")

        ctx.eval("H.state.age='all'; H.state.origin='domestic'; H.apply();")
        empty_hidden = ctx.eval("document.getElementById('empty').hidden")
        grid_hidden = ctx.eval("document.getElementById('grid').hidden")
        dom_cards = int(ctx.eval("(function(){var h=document.getElementById('grid').innerHTML;return h.split('class=\"card').length-1;})()"))
        check(empty_hidden is True and grid_hidden is False and dom_cards > 0,
              f"국내 탭: 카드 {dom_cards}개 렌더링 (빈 상태 아님)")
        check('🇰🇷 국내' in ctx.eval("document.getElementById('grid').innerHTML"), "국내 카드에 국내 배지 표시")
    except Exception as exc:  # noqa: BLE001
        check(False, f"렌더링 실행 실패: {exc}")


def report() -> int:
    print(f"\n총 {checks}개 점검 · 실패 {len(failures)}개")
    if failures:
        print("실패 항목:")
        for f in failures:
            print("  -", f)
        return 1
    print("모든 점검 통과 ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())
