#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v2 대시보드(단일 HTML) 자동 검증
================================

`downloads/book-dashboard-v2-preview.html` 을 실제 Chromium(file://)으로 열어
  - 인라인 데이터 로드 / 첫 화면 렌더
  - 출처 탭 4개(전체·정보나루·Open Library·NYT) 전환과 권수
  - NYT 탭: 이번 주 실데이터(순위·표지·소개)
  - 연령·장르·검색·정렬
  - 언어 필터(구분 없음 · 한국어 책 · 영어 책)와 복합 필터·초기화
  - 상세 모달(서지 정보 / 값 없는 항목·안내 문구 없음)
  - 출처 현황 패널
  - CSV / JSON 내보내기 실제 다운로드
  - 콘솔 에러 0건, 금지 문구(미연결·예시·API 키 등) 0건
을 확인하고 스크린샷을 저장합니다.

실행:  python3 scripts/verify_preview.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parents[1]
HTML = WORKSPACE / "downloads" / "book-dashboard-v2-preview.html"
SHOT = WORKSPACE / "downloads" / "book-dashboard-v2-preview.png"
SHOT_DETAIL = WORKSPACE / "downloads" / "book-dashboard-v2-preview-detail.png"
SHOT_NYT = WORKSPACE / "downloads" / "book-dashboard-v2-preview-nyt.png"
TMP = WORKSPACE / "tmp"

BANNED = ["미연결", "예시", "준비할 것", "API 키", "연결하면", "배포하지"]

failures: list[str] = []
checks = 0


def check(cond: bool, label: str) -> None:
    global checks
    checks += 1
    print(("  ✓ " if cond else "  ✗ ") + label)
    if not cond:
        failures.append(label)


def main() -> int:
    if not HTML.exists():
        print(f"미리보기 파일이 없습니다: {HTML}")
        return 1
    TMP.mkdir(parents=True, exist_ok=True)
    data = json.loads((ROOT / "data" / "books_v2.json").read_text(encoding="utf-8"))
    total = data["total"]
    counts = data["source_counts"]

    print("\n[0] 파일 안 금지 문구")
    source_html = HTML.read_text(encoding="utf-8")
    for word in BANNED:
        check(word not in source_html, f"HTML 원본에 '{word}' 없음")
    check("NYT_API_KEY" not in source_html, "HTML 원본에 NYT_API_KEY 없음")

    console_errors: list[str] = []
    page_errors: list[str] = []
    failed_requests: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--font-render-hinting=none"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR", accept_downloads=True)
        page = ctx.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on("requestfailed", lambda r: failed_requests.append(f"{r.url} :: {r.failure}"))

        page.goto(HTML.as_uri(), wait_until="load")
        page.wait_for_selector("#grid .card", timeout=20000)

        print("\n[1] 로드·첫 화면")
        api_total = page.evaluate("window.__BOOKS_DATA__.total")
        check(api_total == total, f"인라인 데이터 {api_total}권 (기대 {total})")
        check(total == 2386, f"총 {total}권 = 1,813 + 543 + 30")
        cards = page.locator("#grid .card").count()
        check(cards == 60, f"첫 화면 카드 {cards}장 (페이지 단위 60)")
        check(page.locator("#grid .card .isbnline").count() >= 55, "카드에 ISBN-13 표기")
        meta = page.inner_text("#resultMeta")
        check(f"{total:,}" in meta, f"결과 요약에 총 권수 표시: {meta.splitlines()[0][:60]}")
        stats = page.inner_text("#stats")
        check("2,386" in stats and "1,813" in stats and "543" in stats and "30" in stats,
              f"상단 집계: {' / '.join(stats.split())}")
        srcs = page.inner_text("#sources")
        check("NYT 베스트셀러" in srcs and "12/13" in srcs, f"출처 칩: {' '.join(srcs.split())[:90]}")

        print("\n[2] 출처 탭")
        tabs = page.locator(".tab").count()
        check(tabs == 4, f"탭 {tabs}개 (전체·정보나루·Open Library·NYT)")
        check(page.locator(".tab .off").count() == 0, "탭에 미연결 배지 없음")

        page.click('.tab[data-source="data4library"]')
        page.wait_for_timeout(250)
        n_dom = page.evaluate("window.__BOOKS_DASHBOARD__.getView().length")
        check(n_dom == counts["data4library"], f"정보나루 탭 {n_dom}권 (기대 {counts['data4library']})")

        page.click('.tab[data-source="openlibrary"]')
        page.wait_for_timeout(250)
        n_ovs = page.evaluate("window.__BOOKS_DASHBOARD__.getView().length")
        check(n_ovs == counts["openlibrary"], f"Open Library 탭 {n_ovs}권 (기대 {counts['openlibrary']})")
        check(page.locator("#grid .card .src-badge.ol").count() == 60, "Open Library 탭 카드에 출처 배지")

        page.click('.tab[data-source="nyt"]')
        page.wait_for_timeout(300)
        n_nyt = page.evaluate("window.__BOOKS_DASHBOARD__.getView().length")
        check(n_nyt == 30, f"NYT 탭 {n_nyt}권 (3개 목록 × 10권)")
        check(page.locator("#grid .card .src-badge.nyt").count() == 30, "NYT 카드 30장 모두 NYT 배지")
        check(page.locator("#grid .card .tag.nyt").count() == 30, "NYT 카드에 순위 태그")
        first = page.locator("#grid .card").first
        first_title = first.locator(".title").inner_text()
        check(first_title.strip() == "The Bakery Dragon and the Giant Cookie", f"NYT 1위 카드: {first_title}")
        check(first.locator(".rank").inner_text().strip() == "1위", "NYT 1위 카드에 '1위' 순위 표시")
        check("그림책" in page.locator("#grid .card").first.inner_text(), "NYT 1위 카드 태그에 목록명(그림책)")
        nyt_meta = page.inner_text("#resultMeta")
        check("2026-12-13" in nyt_meta, f"NYT 탭에 목록 날짜: {nyt_meta.splitlines()[0][:70]}")
        titles = page.eval_on_selector_all("#grid .card .title", "els => els.map(e => e.textContent)")
        check(any("Kiki" in t for t in titles) and any("Heartless" in t for t in titles), "청소년 목록 책까지 표시")
        check(page.locator("#grid .card .desc").count() == 30, "NYT 카드에 책 소개 2줄")

        page.click('.tab[data-source="all"]')
        page.wait_for_timeout(250)
        check(page.evaluate("window.__BOOKS_DASHBOARD__.getView().length") == total, "전체 탭 복귀")

        print("\n[3] 필터·검색·정렬")
        page.select_option("#age", "middle")
        page.wait_for_timeout(200)
        expect_mid = sum(1 for b in data["books"] if "middle" in b["ages"])
        check(page.evaluate("window.__BOOKS_DASHBOARD__.getView().length") == expect_mid, f"중등 필터 {expect_mid}권")
        page.select_option("#age", "all")

        page.select_option("#genre", "science")
        page.wait_for_timeout(200)
        expect_sci = sum(1 for b in data["books"] if "science" in b["genres"])
        check(page.evaluate("window.__BOOKS_DASHBOARD__.getView().length") == expect_sci, f"과학·자연 필터 {expect_sci}권")
        page.select_option("#genre", "all")

        page.fill("#q", "해리")
        page.wait_for_timeout(400)
        n_harry = page.evaluate("window.__BOOKS_DASHBOARD__.getView().length")
        check(n_harry > 0, f"검색 '해리' → {n_harry}권")

        page.fill("#q", "Kiki")
        page.wait_for_timeout(400)
        check(page.evaluate("window.__BOOKS_DASHBOARD__.getView().length") == 1, "영문 제목 검색 'Kiki' → 1권")

        sample_isbn = next(b["isbn13"] for b in data["books"] if b["isbn13"])
        page.fill("#q", sample_isbn)
        page.wait_for_timeout(400)
        n_isbn = page.evaluate("window.__BOOKS_DASHBOARD__.getView().length")
        check(n_isbn >= 1, f"ISBN-13 검색({sample_isbn}) → {n_isbn}권")
        page.click("#clearQ")
        page.wait_for_timeout(250)

        page.select_option("#sort", "title")
        page.wait_for_timeout(250)
        first_title = page.locator("#grid .card .title").first.inner_text()
        check(first_title.strip() != "", f"제목순 정렬 첫 카드: {first_title[:24]}")
        page.select_option("#sort", "popularity")
        page.wait_for_timeout(250)

        print("\n[3b] 언어 필터 — 구분 없음 / 한국어 책 / 영어 책")
        by_lang = data["counts"]["by_lang"]
        check(by_lang["ko"] + by_lang["en"] == total, f"언어별 합계 {by_lang['ko']}+{by_lang['en']} = {total}권")
        lang_opts = page.eval_on_selector_all("#lang option", "els => els.map(e => [e.value, e.textContent.trim()])")
        check([o[0] for o in lang_opts] == ["all", "ko", "en"], f"언어 셀렉트 옵션 3개: {[o[1] for o in lang_opts]}")
        check("권" in lang_opts[1][1] and "권" in lang_opts[2][1], "한국어·영어 옵션에 건수 표시")

        page.select_option("#lang", "ko")
        page.wait_for_timeout(300)
        check(page.evaluate("window.__BOOKS_DASHBOARD__.getView().length") == by_lang["ko"],
              f"한국어 책 필터 {by_lang['ko']}권")
        check(page.locator('#grid .card[data-lang="ko"]').count() == 60, "한국어 필터 카드 60장 모두 data-lang=ko")
        check(page.locator('#grid .card[data-lang="en"]').count() == 0, "한국어 필터에 영어 카드 없음")
        check("한국어 책" in page.inner_text("#resultMeta"), f"결과 요약에 언어 표시: {page.inner_text('#resultMeta').splitlines()[0][:70]}")

        page.select_option("#lang", "en")
        page.wait_for_timeout(300)
        check(page.evaluate("window.__BOOKS_DASHBOARD__.getView().length") == by_lang["en"],
              f"영어 책 필터 {by_lang['en']}권")
        check(page.locator('#grid .card[data-lang="en"]').count() == 60, "영어 필터 카드 60장 모두 data-lang=en")
        first_lang_badge = page.locator("#grid .card .tag.lang").first.inner_text()
        check(first_lang_badge.strip() == "영어", f"카드 언어 태그: {first_lang_badge}")

        page.select_option("#age", "middle")
        page.wait_for_timeout(300)
        expect_mid_en = sum(1 for b in data["books"] if b["lang"] == "en" and "middle" in b["ages"])
        check(page.evaluate("window.__BOOKS_DASHBOARD__.getView().length") == expect_mid_en,
              f"영어 + 중등 복합 필터 {expect_mid_en}권")
        page.select_option("#genre", "literature")
        page.wait_for_timeout(300)
        expect_mid_lit_en = sum(1 for b in data["books"]
                                if b["lang"] == "en" and "middle" in b["ages"] and "literature" in b["genres"])
        check(page.evaluate("window.__BOOKS_DASHBOARD__.getView().length") == expect_mid_lit_en,
              f"영어 + 중등 + 문학·동화 복합 필터 {expect_mid_lit_en}권")
        meta3 = page.inner_text("#resultMeta")
        check("영어 책" in meta3 and "중등" in meta3 and "문학" in meta3, f"복합 필터 요약: {meta3.splitlines()[0][:90]}")

        page.click("#resetFilters")
        page.wait_for_timeout(350)
        check(page.evaluate("window.__BOOKS_DASHBOARD__.getView().length") == total, "초기화 후 전체 복귀")
        check(page.eval_on_selector("#lang", "el => el.value") == "all", "초기화로 언어 = 구분 없음")
        check(page.eval_on_selector("#age", "el => el.value") == "all", "초기화로 연령대 = 전체")

        page.evaluate("window.__BOOKS_DASHBOARD__.state.lang = 'en'; window.__BOOKS_DASHBOARD__.apply();")
        page.wait_for_timeout(250)
        check("?lang=en" in page.url, f"언어 필터 URL 반영: {page.url.split('?')[-1]}")
        page.select_option("#lang", "all")
        page.wait_for_timeout(250)

        print("\n[4] 상세 모달 — 국내 도서(값 없는 항목은 숨김)")
        page.click('.tab[data-source="data4library"]')
        page.wait_for_timeout(250)
        page.locator("#grid .card").first.click()
        page.wait_for_selector("#modal.open")
        page.wait_for_timeout(400)
        body = page.inner_text("#modalBody")
        check("ISBN-13" in body, "모달: ISBN-13 표기")
        check("서지 정보" in body, "모달: 서지 정보 영역")
        check("갱신일" in body, "모달: 갱신일 표기")
        check("책 소개" not in body, "모달: 값 없는 '책 소개' 영역 없음")
        check("사서 추천" not in body, "모달: 값 없는 '사서 추천' 영역 없음")
        check("정가" not in body, "모달: 값 없는 '정가' 없음")
        check(page.locator("#modalBody .empty-note").count() == 0, "모달: 빈 안내 박스 없음")
        page.screenshot(path=str(SHOT_DETAIL))
        page.click("#modalClose")
        page.wait_for_timeout(200)
        check(page.locator("#modal.open").count() == 0, "모달 닫기")

        print("\n[5] 상세 모달 — NYT 도서")
        page.click('.tab[data-source="nyt"]')
        page.wait_for_timeout(250)
        page.locator("#grid .card").first.click()
        page.wait_for_selector("#modal.open")
        page.wait_for_timeout(400)
        nyt_body = page.inner_text("#modalBody")
        check("NYT" in nyt_body and "1위" in nyt_body, "모달: NYT 순위 표기")
        check("책 소개" in nyt_body, "모달: NYT 책 소개 표시")
        check("대상 연령" in nyt_body and "Ages 4–8" in nyt_body, "모달: NYT 대상 연령 표시")
        check("Children" in nyt_body and "2026-12-13" in nyt_body, "모달: 목록 이름·날짜 표기")
        check("미연결" not in nyt_body, "모달: 보강 상태 문구 없음")
        page.click("#modalClose")
        page.wait_for_timeout(200)

        print("\n[6] 출처 현황 패널")
        page.click('.tab[data-source="all"]')
        page.wait_for_timeout(200)
        page.click("#toggleStatus")
        page.wait_for_timeout(250)
        status = page.inner_text("#statusPanel")
        check(status.count("권") >= 3, f"출처 3줄 표시: {' '.join(status.split())[:110]}")
        check("필요한 키" not in status, "현황 표에 '필요한 키' 열 없음")
        check("미연결" not in status, "현황 표에 '미연결' 없음")
        check("ISBN-13" in status and "출판사" in status, "현황: 서지 채움률 칩")
        page.click("#toggleStatus")
        page.wait_for_timeout(150)

        print("\n[7] 내보내기")
        with page.expect_download() as dl_info:
            page.click("#btnCsv")
        dl = dl_info.value
        csv_path = TMP / "verify_export.csv"
        dl.save_as(str(csv_path))
        raw = csv_path.read_bytes()
        lines = raw.decode("utf-8-sig").splitlines()
        check(len(lines) == total + 1, f"CSV {len(lines) - 1}행 (기대 {total}행) + 헤더")
        check("ISBN-13" in lines[0] and "출처" in lines[0] and "NYT" in lines[0], "CSV 헤더에 출처·ISBN-13·NYT")
        header = lines[0].split(",")
        check("언어" in header, f"CSV 헤더에 언어 열: {header[:4]}")
        lang_col = header.index("언어")
        lang_cells = [ln.split(",")[lang_col].strip() for ln in lines[1:]]
        check(set(lang_cells) <= {"한국어 책", "영어 책"}, f"CSV 언어 값: {sorted(set(lang_cells))}")
        check(lang_cells.count("영어 책") == by_lang["en"], f"CSV 영어 책 {lang_cells.count('영어 책')}행 = 데이터 {by_lang['en']}")
        check(raw[:3] == b"\xef\xbb\xbf", "CSV 엑셀용 BOM")

        with page.expect_download() as dl_json:
            page.click("#btnJson")
        json_path = TMP / "verify_export.json"
        dl_json.value.save_as(str(json_path))
        exported = json.loads(json_path.read_text(encoding="utf-8"))
        check(exported["count"] == total, f"JSON {exported['count']}건 (기대 {total})")
        check(bool(exported["books"][0].get("isbn13")), "JSON에 isbn13 필드")
        check(exported["books"][0].get("lang") in ("ko", "en"), f"JSON에 lang 필드: {exported['books'][0].get('lang')}")
        check(exported["filters"].get("lang") == "all", f"JSON 필터에 lang: {exported['filters']}")

        print("\n[8] 화면·반응형·다크모드")
        page.set_viewport_size({"width": 1440, "height": 1250})
        page.reload(wait_until="load")
        page.wait_for_selector("#grid .card")
        page.wait_for_function("() => [...document.querySelectorAll('#grid .card img')].slice(0, 12).every(i => i.complete)", timeout=15000)
        page.wait_for_timeout(1200)
        page.evaluate("window.scrollTo(0,0)")
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOT))
        check(SHOT.exists() and SHOT.stat().st_size > 60_000, f"스크린샷 저장 {SHOT.name} ({SHOT.stat().st_size//1024}KB)")

        page.click('.tab[data-source="nyt"]')
        page.wait_for_timeout(300)
        page.wait_for_function("() => [...document.querySelectorAll('#grid .card img')].every(i => i.complete)", timeout=15000)
        page.wait_for_timeout(700)
        page.evaluate("window.scrollTo(0,0)")
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOT_NYT))
        check(SHOT_NYT.exists() and SHOT_NYT.stat().st_size > 40_000, f"NYT 탭 스크린샷 {SHOT_NYT.name} ({SHOT_NYT.stat().st_size//1024}KB)")
        page.click('.tab[data-source="all"]')
        page.wait_for_timeout(300)

        page.emulate_media(color_scheme="dark")
        page.wait_for_timeout(200)
        dark_ok = page.evaluate("getComputedStyle(document.body).backgroundColor")
        check(dark_ok not in ("rgb(250, 247, 242)", ""), f"다크모드 배경 {dark_ok}")
        page.emulate_media(color_scheme="light")

        mobile = ctx.new_page()
        mobile.set_viewport_size({"width": 390, "height": 844})
        mobile.goto(HTML.as_uri(), wait_until="load")
        mobile.wait_for_selector("#grid .card")
        cols = mobile.evaluate("getComputedStyle(document.getElementById('grid')).gridTemplateColumns.split(' ').length")
        check(cols == 2, f"모바일 390px 그리드 {cols}열")
        fields = mobile.locator(".selects .field").count()
        check(fields == 4, f"모바일 필터 필드 {fields}개 (연령·장르·언어·정렬)")
        fcols = mobile.evaluate("getComputedStyle(document.querySelector('.selects')).gridTemplateColumns.split(' ').length")
        check(fcols == 2, f"모바일 필터 그리드 {fcols}열")
        lang_w = mobile.evaluate("document.getElementById('lang').getBoundingClientRect().width")
        check(lang_w > 120, f"모바일 언어 셀렉트 폭 {lang_w:.0f}px")
        check(mobile.locator("#lang").is_visible(), "모바일에서 언어 필터 노출")
        mobile.close()

        print("\n[9] 화면 전체 텍스트 금지 문구")
        page.click('.tab[data-source="all"]')
        page.wait_for_timeout(200)
        page_text = page.inner_text("body")
        for word in BANNED:
            check(word not in page_text, f"화면에 '{word}' 없음")

        ctx.close()
        browser.close()

    print("\n[10] 콘솔 로그")
    check(not console_errors, f"console error {len(console_errors)}건")
    check(not page_errors, f"page error {len(page_errors)}건")
    if console_errors:
        for e in console_errors[:5]:
            print("    -", e)
    if page_errors:
        for e in page_errors[:5]:
            print("    -", e)
    other_failed = [u for u in failed_requests if "favicon" not in u]
    print(f"  · 실패한 요청 {len(failed_requests)}건 (favicon 제외 {len(other_failed)})")
    for u in other_failed[:5]:
        print("    -", u[:160])

    print(f"\n결과: {checks - len(failures)}/{checks} 통과")
    if failures:
        print("실패 항목:")
        for f in failures:
            print("  -", f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
