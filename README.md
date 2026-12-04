# 📚 유아·청소년 인기도서 대시보드 v2

정보나루(국내 대출) · Open Library(해외) · NYT 주간 베스트셀러를 **출처별로 나눠 보고**,
책마다 **ISBN-13 서지 정보**(출판사·출판일·분류·갱신일)를 확인하고 CSV·클립보드·JSON으로 내보내는 대시보드입니다.

> **2026-12-04 GitHub Pages 정식 배포 완료** — https://indcrowness1-sys.github.io/book_dashboard/
> 저장소: `indcrowness1-sys/book_dashboard` (`main`·`gh-pages` 동일 내용, Pages 소스 `gh-pages`)

---

## 1. 지금 바로 보는 방법

| 경로 | 설명 |
| --- | --- |
| https://indcrowness1-sys.github.io/book_dashboard/ | **정식 배포 주소**(GitHub Pages). 브라우저·휴대폰에서 바로 열립니다. |
| `index.html` | 대시보드 화면. 같은 폴더의 `data/books_v2.js`(또는 `data/books_v2.json`)를 읽습니다. |
| `python3 scripts/serve.py` | 로컬에서 `http://localhost:8000` 으로 확인할 때. |

배포 후 라이브 점검 캡처: `downloads/book-dashboard-v2-live.png`(첫 화면),
`downloads/book-dashboard-v2-live-nyt.png`(NYT 탭), `downloads/book-dashboard-v2-live-detail.png`(상세 모달).

## 2. v1 → v2에서 달라진 점

| 구분 | v1 | v2 |
| --- | --- | --- |
| 출처 구분 | 전체 / 국내 / 해외(셀렉트) | **전체 / 🇰🇷 국내·정보나루 / 🌍 Open Library / 🇺🇸 NYT 베스트셀러** 탭 |
| NYT | 소스 칩에 "미연결"만 표시 | **이번 주 실제 베스트셀러 30권**(Picture Books · Middle Grade · Young Adult 각 10권, 순위·주 수·표지·소개 포함) |
| 카드 | 제목·저자·연도·평점·태그 | + **출처 배지**, **ISBN-13**, NYT 순위, (있을 때) 소개 2줄 |
| 상세 | 연도·평점·대출·출판사·KDC·ISBN | **서지 정보 표** — 값이 있는 항목만 표시(ISBN-13·ISBN-10 환산·출판사·출판일·대상 연령·분류·권차·갱신일), 소개·주제어·출처 링크 |
| 출처 현황 | 없음 | **출처별 수집 기준·권수 표 + 서지 정보 채움률 칩** |
| 언어 필터 | 없음 | **필터 바의 `언어` 셀렉트** — `전체 (구분 없음)` / `한국어 책 · 1,812권` / `영어 책 · 574권`, 카드마다 언어 태그 |
| Export | 16열 CSV | **22열 CSV**(출처·언어·ISBN-13·ISBN-10·책소개·NYT 열·갱신일), JSON `schema_version: 2` |
| 데이터 스키마 | `books.json` | `books_v2.json` (`lang`, `isbn13`, `isbn10`, `published_date`, `description`, `nyt_*`, `updated_at`, `coverage`, `counts.by_lang`) | |

v2 화면에는 **"미연결·예시·API 키 안내" 문구가 하나도 없습니다.** 값이 없는 항목은 화면에서 통째로 빠집니다.

## 3. 지금 데이터 상태 (2026-12-04)

- 총 **2,386권**
  - 국내 **1,813권** — 도서관 정보나루 인기대출도서(최근 1년, 연령 7 × 장르 7 조회)
  - 해외 **543권** — Open Library 주제별 인기 작품
  - **NYT 30권** — 2026-12-13 자 주간 베스트셀러 3개 목록(각 10권)
- 언어: **한국어 책 1,812권 · 영어 책 574권**
  - 영어 책 = Open Library 543 + NYT 30 + 정보나루 영문 서지 1(《Grammar cube: student book》)
  - 정보나루 《1984》(민음사, 정회성 옮김)은 제목이 숫자뿐이지만 국내 번역서라 **한국어 책**으로 둡니다.
- 서지 정보: ISBN-13 **2,383/2,386 (100%)** · 출판사 **1,841 (77%)**
- NYT는 공개 베스트셀러 페이지에서 받은 실제 순위이며, **API 키가 필요 없습니다**(`data/nyt_web_2026-12-13.json`).

## 4. 폴더 구성

```
work/books-dashboard/
├── index.html                  # 대시보드 화면(데이터는 data/books_v2.js)
├── data/
│   ├── books_v2.json           # v2 데이터(2,386권) — 화면이 fetch로 읽는 원본
│   ├── books_v2.js             # 같은 데이터의 window.__BOOKS_DATA__ 형태(file://·스크립트 폴백)
│   ├── nyt_web_2026-12-13.json # NYT 공개 페이지에서 받은 이번 주 베스트셀러 캡처
│   ├── books.json / books.js   # v1 데이터(예전 캐시된 화면용으로 남겨 둠, 화면에서는 쓰지 않음)
│   ├── fetch_stats.json        # v1 수집 통계
│   └── cache/                  # 수집 응답 캐시(재수집용, 배포 대상 아님·git 제외)
└── scripts/
    ├── fetch_books.py          # 수집기(v2): 정보나루·Open Library (+네이버·카카오·사서추천 보강 옵션)
    ├── build_preview.py        # NYT 병합 + 데이터 확인 + 단일 HTML 빌드
    ├── verify_preview.py       # 실제 Chromium(file://) 자동 점검 + 스크린샷
    ├── test_enrichment.py      # 보강 파서 단위 점검(네트워크 없이)
    ├── make_v2_collector.py    # v1 수집기에서 fetch_books.py를 만들어 내는 개발용 스크립트
    ├── serve.py                # 로컬 정적 서버
    └── verify_ui.py            # v1 시절 브라우저 점검 스크립트(지금은 verify_preview.py 사용)
```

### 배포 방법 (GitHub Pages)

```bash
# main 과 gh-pages 를 같은 내용으로 올린다. Pages 소스는 gh-pages(/) 이다.
git add -A && git commit -m "..."
git push origin main
git push origin main:gh-pages
gh api repos/indcrowness1-sys/book_dashboard/pages/builds/latest   # status: built 확인
```

## 5. 실행

```bash
# 1) (선택) 국내·해외 데이터 다시 수집 — 정보나루 인증키는 fetch_books.py 쪽에서만 사용
DATA4LIBRARY_API_KEY=... python3 scripts/fetch_books.py

# 2) NYT 병합 + 단일 HTML 다시 만들기 → downloads/book-dashboard-v2-preview.html
python3 scripts/build_preview.py

# 3) 실제 브라우저로 점검 + 스크린샷
python3 scripts/verify_preview.py
```

- `build_preview.py`는 `data/books_v2.json`이 있으면 그것을 쓰고, `data/nyt_web_*.json`(가장 최근 파일)이 있으면
  NYT 30권을 병합합니다. NYT 없이 빌드하려면 `--no-nyt`, v1에서 새로 변환하려면 `--from-v1`.
- NYT 목록을 새 주차로 바꾸려면 `data/nyt_web_YYYY-MM-DD.json`을 새로 넣고 2)를 다시 실행합니다.
  파일 형식은 기존 캡처와 같습니다(`lists[].books[]`에 rank·title·author·publisher·description·weeks·isbn13·cover_url·url).

## 6. 선택: 서지 보강(수집기 쪽, 이 화면에는 쓰지 않음)

| 환경변수 | 발급 | 채우는 것 |
| --- | --- | --- |
| `DATA4LIBRARY_API_KEY` | data4library.kr (승인 1~2일) | 국내 인기대출도서(이미 연결됨) |
| `NAVER_CLIENT_ID` / `NAVER_CLIENT_SECRET` | developers.naver.com → 검색 API(책) | 소개·정가·출판일·출판사 |
| `KAKAO_REST_API_KEY` | developers.kakao.com → REST API 키 | 소개·정가·출판사(네이버 보조) |
| `NL_SASEO_API_KEY` (또는 `DATA_GO_KR_API_KEY`) | 국립중앙도서관 사서추천도서 Open API | 사서 추천 이유 |

- **키는 코드·데이터·HTML에 넣지 않습니다.** 환경변수로만 넘기고, 대시보드에는 가공된 JSON만 담깁니다.
- 보강은 **ISBN-13 기준**이며, 이미 값이 있는 필드는 덮어쓰지 않습니다(빈 값만 채움).
- 보강 값을 채우고 다시 빌드하면 화면에는 그 값이 그대로 나타나고, 없는 항목은 계속 숨겨집니다.
- 알라딘 Open API는 2026-10-30 서비스 종료라 연동 대상에서 제외했습니다.

## 7. 알려진 한계

- **그림책 분류는 근사값**: 정보나루에 그림책 플래그가 없어, 영유아(0~5세) 인기대출 문학류를 그림책으로 분류합니다.
  이 목록에는 가족이 함께 빌린 동화·만화(예: 흔한남매)가 섞여 있습니다.
- **해외 도서 출판사**: Open Library 검색 응답에서 출판사를 받아오지 않아 비어 있습니다(NYT 30권은 출판사가 있습니다).
- **책 소개·정가·사서 추천**: NYT 30권은 NYT가 주는 소개가 들어 있고, 나머지는 보강 수집 전까지 비어 있어 화면에 나오지 않습니다.
- **인기 지표 혼합**: 국내(대출 횟수)와 해외(트렌딩·평점)는 단위가 달라, 출처 안에서 백분위(`pop_norm`)로 정규화한 뒤 섞습니다.
  NYT 30권은 순위 기반이라 "전체" 탭 인기순에서는 다른 출처 뒤에 붙습니다(NYT 탭에서는 순위순).
- **NYT 표지는 정사각형에 가까워** 2:3 카드 틀에서 잘리지 않도록 `object-fit: contain`으로 표시합니다.
- **언어 구분은 제목 표기 기준**: 제목에 한글이 있으면 한국어 책, 없이 영문이면 영어 책입니다(번역서도 제목이 한글이면 한국어 책).
  영문 제목을 쓴 국내 영어 교재(정보나루)는 영어 책으로 잡힙니다. 언어 메타데이터가 아니라 제목 기반 추정입니다.

## 8. 점검 결과 (자동)

`scripts/verify_preview.py` — 실제 Chromium으로 `file://` 열기: **95/95 통과**
- 2,386권 로드, 첫 화면 60장, 출처 탭 권수(1,813 / 543 / 30)
- 언어 필터: 구분 없음 2,386 · 한국어 1,812 · 영어 574, 영어+중등 116 · 영어+중등+문학 78, 초기화·URL(`?lang=en`) 반영
- NYT 탭 30장·1위 카드·목록 날짜(2026-12-13)·청소년 목록까지 표시
- 연령(중등 651권)·장르(과학 515권)·검색("해리" 1권, "Kiki" 1권)·ISBN 검색·정렬
- 상세 모달: 국내 도서는 서지 정보만(빈 항목·안내 문구 없음), NYT 도서는 순위·대상 연령·소개
- 출처 현황 패널 3줄, CSV 2,386행(BOM·22열·언어 열 값 일치)·JSON 2,386건(`lang` 포함)
- 모바일 390px: 카드 2열·필터 2×2열(연령·장르·언어·정렬), 다크모드, **console error 0건 · page error 0건**
- 화면과 HTML 원본에 `미연결`·`예시`·`준비할 것`·`API 키`·`연결하면` **0건**

`scripts/test_enrichment.py` — 보강 파서 단위 점검: **전체 통과**
(네이버/카카오 응답 매핑, 사서추천 XML, 비어 있는 값만 채우는 병합 규칙)

### 배포 후 라이브 점검 (2026-12-04)

`scripts/verify_live.py https://indcrowness1-sys.github.io/book_dashboard/` — 실제 배포본을 Chromium으로 열어 **31/31 통과**

- `index.html`·`data/books_v2.json`·`data/books_v2.js` 모두 HTTP 200 (6.1KB / 3.2MB / 3.2MB)
- 2,386권(정보나루 1,813 · Open Library 543 · NYT 30) 로드, 첫 화면 카드 60장
- 언어 필터: 전체(구분 없음) / 한국어 책 · 1,812권 / 영어 책 · 574권 — 각각 1,812 · 574권으로 정확히 분리
- NYT 탭 30권, 1위 《The Bakery Dragon and the Giant Cookie》, 목록 날짜 2026-12-13, 상세 모달(순위·대상 연령·소개)
- console error 0 · pageerror 0 · 요청 실패 0 · 4xx/5xx 응답 0
- 스크린샷: `downloads/book-dashboard-v2-live.png`(첫 화면), `-live-lang-en.png`, `-live-nyt.png`, `-live-detail.png`
