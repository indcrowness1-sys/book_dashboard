#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
배포된(또는 로컬 서버의) v2 대시보드를 실제 Chromium으로 열어 점검한다.

사용:
    python3 scripts/verify_live.py https://indcrowness1-sys.github.io/book_dashboard/
    python3 scripts/verify_live.py http://127.0.0.1:8811/ --local

점검 항목
  - index.html / data/books_v2.json / data/books_v2.js 응답 200
  - 총 2,386권 (정보나루 1,813 · Open Library 543 · NYT 30) 로드, 첫 화면 60장
  - 언어 필터: 전체(구분 없음) / 한국어 책 1,812권 / 영어 책 574권
  - NYT 탭 30권 · 1위 카드 · 상세 모달
  - console error 0, pageerror 0, 요청 실패 0, 404 응답 0
  - 스크린샷 downloads/book-dashboard-v2-live*.png
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parents[1]
OUT = WORKSPACE / "downloads"

SHOT_MAIN = OUT / "book-dashboard-v2-live.png"
SHOT_EN = OUT / "book-dashboard-v2-live-lang-en.png"
SHOT_NYT = OUT / "book-dashboard-v2-live-nyt.png"
SHOT_DETAIL = OUT / "book-dashboard-v2-live-detail.png"

failures: list[str] = []
checks = 0


def check(cond: bool, label: str) -> None:
    global checks
    checks += 1
    print(("  OK  " if cond else "  FAIL") + " " + label)
    if not cond:
        failures.append(label)


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print("사용: python3 scripts/verify_live.py <URL>")
        return 2
    url = args[0] if args[0].endswith("/") else args[0] + "/"
    bust = str(int(__import__("time").time()))
    OUT.mkdir(parents=True, exist_ok=True)

    console_errors: list[str] = []
    page_errors: list[str] = []
    failed_requests: list[str] = []
    bad_responses: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--font-render-hinting=none"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR", accept_downloads=True)
        page = ctx.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on("requestfailed", lambda r: failed_requests.append(f"{r.url} :: {r.failure}"))
        page.on("response", lambda r: bad_responses.append(f"{r.status} {r.url}") if r.status >= 400 else None)

        print(f"\n[0] URL {url}?v={bust}")
        resp = page.goto(url + "?v=" + bust, wait_until="load")
        check(resp is not None and resp.status == 200, f"index.html HTTP {resp.status if resp else 'no response'}")
        for path, label in (("data/books_v2.json", "books_v2.json"), ("data/books_v2.js", "books_v2.js")):
            r = ctx.request.get(url + path + "?v=" + bust)
            check(r.status == 200, f"{label} HTTP {r.status}")

        page.wait_for_selector("#grid .card", timeout=30000)
        page.wait_for_timeout(600)

        print("\n[1] v2 화면 로드")
        total = page.evaluate("window.__BOOKS_DATA__.total")
        check(total == 2386, f"데이터 총 {total}권 (기대 2386)")
        counts = page.evaluate("window.__BOOKS_DATA__.source_counts")
        check(counts.get("data4library") == 1813 and counts.get("openlibrary") == 543 and counts.get("nyt") == 30,
              f"출처별 {counts}")
        stats = page.inner_text("#stats")
        check("2,386" in stats and "1,813" in stats and "543" in stats and "30" in stats,
              "상단 집계 2,386 / 1,813 / 543 / 30")
        cards = page.locator("#grid .card").count()
        check(cards == 60, f"첫 화면 카드 {cards}장")
        srcs = page.inner_text("#sources")
        check("NYT 베스트셀러" in srcs and "12/13" in srcs, "출처 칩에 NYT 12/13 표기")
        shots_ok = True
        try:
            page.screenshot(path=str(SHOT_MAIN))
        except Exception as exc:  # noqa: BLE001
            shots_ok = False
            print("  screenshot error:", exc)
        check(shots_ok and SHOT_MAIN.exists(), f"스크린샷 {SHOT_MAIN}")

        print("\n[2] 언어 필터")
        opts = page.eval_on_selector_all("#lang option", "els => els.map(e => [e.value, e.textContent.trim()])")
        labels = [o[1] for o in opts]
        check([o[0] for o in opts] == ["all", "ko", "en"], f"언어 옵션 값 {[o[0] for o in opts]}")
        check("전체" in labels[0] and "구분 없음" in labels[0], f"전체 옵션: {labels[0]}")
        check("1,812" in labels[1] and "한국어" in labels[1], f"한국어 옵션: {labels[1]}")
        check("574" in labels[2] and "영어" in labels[2], f"영어 옵션: {labels[2]}")

        page.select_option("#lang", "ko")
        page.wait_for_timeout(350)
        n_ko = page.evaluate("window.__BOOKS_DASHBOARD__.getView().length")
        check(n_ko == 1812, f"한국어 책 필터 {n_ko}권 (기대 1812)")
        page.select_option("#lang", "en")
        page.wait_for_timeout(350)
        n_en = page.evaluate("window.__BOOKS_DASHBOARD__.getView().length")
        check(n_en == 574, f"영어 책 필터 {n_en}권 (기대 574)")
        page.screenshot(path=str(SHOT_EN))
        check(SHOT_EN.exists(), f"스크린샷 {SHOT_EN}")
        page.select_option("#lang", "all")
        page.wait_for_timeout(300)
        check(page.evaluate("window.__BOOKS_DASHBOARD__.getView().length") == 2386, "전체 복귀 2,386권")

        print("\n[3] NYT 탭 30권")
        page.click('.tab[data-source="nyt"]')
        page.wait_for_timeout(400)
        n_nyt = page.evaluate("window.__BOOKS_DASHBOARD__.getView().length")
        check(n_nyt == 30, f"NYT 탭 {n_nyt}권")
        check(page.locator("#grid .card .src-badge.nyt").count() == 30, "NYT 배지 30장")
        first = page.locator("#grid .card").first
        first_title = first.locator(".title").inner_text().strip()
        check(first_title == "The Bakery Dragon and the Giant Cookie", f"NYT 1위 카드: {first_title}")
        check("1위" in first.inner_text(), "NYT 1위 순위 표시")
        check("2026-12-13" in page.inner_text("#resultMeta"), "NYT 목록 날짜 2026-12-13")
        page.screenshot(path=str(SHOT_NYT))
        check(SHOT_NYT.exists(), f"스크린샷 {SHOT_NYT}")

        print("\n[4] 상세 모달")
        first.click()
        page.wait_for_selector("#modal.open", timeout=10000)
        page.wait_for_timeout(500)
        body = page.inner_text("#modalBody")
        check("NYT" in body and "1위" in body, "모달에 NYT 순위")
        check("책 소개" in body, "모달에 책 소개")
        page.screenshot(path=str(SHOT_DETAIL))
        check(SHOT_DETAIL.exists(), f"스크린샷 {SHOT_DETAIL}")
        page.click("#modalClose")
        page.wait_for_timeout(200)
        check(page.locator("#modal.open").count() == 0, "모달 닫기")

        print("\n[5] 네트워크·콘솔")
        page.wait_for_timeout(800)
        check(len(console_errors) == 0, f"console error {len(console_errors)}건 {console_errors[:3]}")
        check(len(page_errors) == 0, f"pageerror {len(page_errors)}건 {page_errors[:3]}")
        check(len(failed_requests) == 0, f"요청 실패 {len(failed_requests)}건 {failed_requests[:3]}")
        check(len(bad_responses) == 0, f"4xx/5xx 응답 {len(bad_responses)}건 {bad_responses[:5]}")

        browser.close()

    print(f"\n결과: {checks - len(failures)}/{checks} 통과")
    if failures:
        print("실패:")
        for f in failures:
            print("  -", f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
