# 📚 유아·청소년 인기도서 대시보드

나이(0~19세)와 장르로 골라 보는 인기도서 대시보드입니다.
**국내 도서 1,813권**(도서관 정보나루 공공도서관 인기대출도서)과 **해외 도서 543권**(Open Library)을 합쳐 **2,356권**이 들어 있습니다. (2026-12-04 수집)

- 화면: `index.html` (반응형, 모바일·태블릿·PC)
- 배포: <https://indcrowness1-sys.github.io/book_dashboard/>
- 데이터: `data/books.json` (대시보드가 읽는 파일) · `data/books.js` (파일을 직접 열 때 쓰는 백업)
- 수집: `scripts/fetch_books.py` · 검증: `scripts/verify_ui.py`

---

## 1. 바로 보기

```bash
cd work/books-dashboard
python3 scripts/serve.py
# → http://localhost:8000/
```

`index.html` 파일을 더블클릭해도 됩니다. (인터넷이 없어도 `data/books.js`에 들어 있는 데이터로 화면이 뜹니다. 단, 최신 데이터는 서버로 열 때 반영됩니다.)

## 2. 대시보드 기능

| 기능 | 설명 |
|---|---|
| 검색 | 제목·저자·주제어·ISBN을 한 번에 검색 (여러 단어는 AND) |
| 연령대 | 전체 / 영유아(0~5) / 유아(6~7) / 초등 저(8~9) / 초등 중(10~11) / 초등 고(12~13) / 중등(14~16) / 고등(17~19) |
| 장르 | 전체 / 문학·동화 / 그림책 / 과학·자연 / 역사·사회 / 수학·논리 / 영어·어학 / 예술·만화 |
| 구분 | 전체 / 🇰🇷 국내 / 🌎 해외 |
| 정렬 | 인기순 / 평점순 / 출간연도순 / 제목순 |
| 상세 | 카드를 누르면 표지·주제어·소개·ISBN·서점 링크가 열립니다 |
| 선택 내보내기 | 카드 오른쪽 위 체크박스로 담은 책만 내보냅니다 |
| CSV | 엑셀에서 바로 열리는 UTF-8 BOM CSV (16개 열) |
| 클립보드 | 카톡·노션·메모에 붙여넣기 좋은 번호 목록 + 링크 |
| JSON | 필터 정보와 함께 구조화된 JSON |

**CSV 열**: 순위, 제목, 저자, 출간연도, 연령대, 장르, 구분, 평점, 평가수, ISBN, 표지URL, OpenLibrary, 교보문고, 예스24, 출판사, 대출횟수

필터 조건은 주소창(`?age=middle&genre=science&origin=domestic`)에 남아서 그대로 공유할 수 있습니다.

## 3. 데이터 다시 받기

```bash
# 도서관 정보나루 인증키는 환경변수로만 넘깁니다 (저장소에 키를 커밋하지 않습니다)
DATA4LIBRARY_API_KEY=발급받은키 python3 scripts/fetch_books.py

python3 scripts/fetch_books.py            # 캐시 사용, 새 요청만 받기
python3 scripts/fetch_books.py --refresh  # 전부 새로 받기
python3 scripts/fetch_books.py --offline  # 저장된 응답만으로 재생성
python3 scripts/fetch_books.py --only-domestic  # Open Library는 캐시만 쓰고 국내만 갱신
```

- Open Library는 API 키가 필요 없습니다. 모든 응답은 `data/cache/`에 저장해 두었다가 재사용하므로, 두 번째 실행부터는 거의 네트워크를 쓰지 않습니다.
- 결과는 `data/books.json`, `data/books.js`, `data/fetch_stats.json`에 저장됩니다.

### 도서관 정보나루(국내) 연동 방식

1. <https://data4library.kr> 에서 인증키 발급 (무료, 일일 호출 한도 500회)
2. `loanItemSrch`(인기대출도서)를 **연령 7 × KDC 대분류 7, 총 63회** 호출해 최근 1년 인기대출도서를 모읍니다.

| 대시보드 연령대 | 정보나루 `age` 코드 |
|---|---|
| 영유아(0~5세) | `0` |
| 유아(6~7세) | `6` |
| 초등 저학년(8~9세) | `8` |
| 초등 중학년(10~11세) | `a10` |
| 초등 고학년(12~13세) | `a12` |
| 중등(14~16세) | `a14` |
| 고등(17~19세) | `a17` |

| KDC 대분류 | 대시보드 장르 | 페이지 |
|---|---|---|
| 8 문학 | 문학·동화 (+ 영유아는 그림책) | 2 |
| 4 자연과학 | 과학·자연, 41x는 수학·논리 | 2 |
| 3 사회과학 | 역사·사회 | 1 |
| 5 기술과학 | 과학·자연 | 1 |
| 6 예술 | 예술·만화 | 1 |
| 7 언어 | 영어·어학 | 1 |
| 9 역사 | 역사·사회 | 1 |

- 인증키가 없으면 국내 탭은 안내 문구를 보여 주고, 필터·내보내기 구조는 그대로 작동합니다.
- 인증키는 코드·데이터·캐시 어디에도 남지 않습니다. 캐시 파일 이름은 키를 뺀 요청 파라미터의 해시입니다.
- 참고: 정보나루 서버는 `Accept: application/json` 헤더를 보내면 406을 돌려줍니다. 수집기는 `Accept: */*`로 호출합니다.

### NYT 베스트셀러 연결 (선택)

```bash
NYT_API_KEY=발급받은키 python3 scripts/fetch_books.py
```

`picture-books`, `childrens-middle-grade`, `young-adult-hardcover`, `graphic-books-and-manga` 목록을 받아 같은 책이면 Open Library 항목에 합치고, 카드에 `NYT n위` 배지를 답니다.

## 4. 수집 현황 (2026-12-04 기준)

| 연령대 | 문학·동화 | 그림책 | 과학·자연 | 역사·사회 | 수학·논리 | 영어·어학 | 예술·만화 | 합계(중복 포함) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 영유아(0~5) | 198 | 305 | 178 | 90 | 9 | 38 | 81 | 685 |
| 유아(6~7) | 128 | 162 | 87 | 82 | 14 | 34 | 75 | 490 |
| 초등 저(8~9) | 103 | 58 | 70 | 82 | 19 | 39 | 71 | 426 |
| 초등 중(10~11) | 142 | 25 | 62 | 89 | 39 | 45 | 77 | 462 |
| 초등 고(12~13) | 201 | 11 | 62 | 107 | 30 | 36 | 69 | 506 |
| 중등(14~16) | 249 | 1 | 108 | 136 | 33 | 31 | 96 | 641 |
| 고등(17~19) | 238 | 0 | 221 | 162 | 80 | 65 | 101 | 855 |
| **고유 2,356권** | | | | | | | | |

한 책이 여러 연령·장르에 걸릴 수 있어 행 합계가 전체 권수보다 큽니다.

### 알고 있어야 할 한계

- **그림책 구분은 근사값입니다.** 국내 도서는 정보나루 응답에 그림책 여부가 따로 없어, 영유아(0~5) 인기대출 문학류를 그림책으로 분류합니다. 이 연령대 목록에는 가족이 함께 빌린 동화·만화도 섞여 들어옵니다.
- **연령 구분은 대출자 연령 기준입니다.** 부모 카드로 형제 책을 빌리는 경우가 있어 영유아 목록에도 초등 인기책(예: 흔한남매)이 보입니다. 정보나루 원자료 그대로입니다.
- **중등·고등 목록에는 성인 인기소설이 섞입니다.** 해당 연령대에서 실제로 많이 빌린 책(예: 한강 소설)이라 걸러 내지 않았습니다.
- **시리즈 권별 항목은 한 줄로 합칩니다.** 같은 제목·저자의 여러 권은 가장 많이 빌린 권 하나로 표시해 목록이 권수로 도배되지 않게 했습니다.
- **국내 도서에는 평점이 없습니다.** 카드에는 대신 최근 1년 대출 횟수를 보여 주고, 평점순 정렬에서는 뒤로 갑니다. 해외 도서 평점은 Open Library 값입니다.
- **인기순은 출처별 백분위로 섞습니다.** 국내(대출 횟수)와 해외(자체 인기 점수)는 단위가 달라, 각 출처 안에서의 순위 백분위(`pop_norm`)로 번갈아 배치합니다. 같은 출처 안의 순서는 그대로입니다.
- 출간연도를 확인할 수 없는 국내 레코드는 연도 정렬·표시가 어긋나 제외했습니다.

## 5. 검증

```bash
python3 scripts/verify_ui.py
```

브라우저 없이 44개 항목을 확인합니다.

- esprima로 인라인 JS 문법 검사
- 데이터 스키마(필수 필드, 연령/장르 키, 중복 ID, 연도 범위, 표지 URL 90% 이상, 국내 대출횟수·표지)
- QuickJS로 대시보드 스크립트를 실제 실행: 연령·장르·검색·국내 필터, 국내×연령×장르 교차 필터, 3가지 정렬, CSV 이스케이프·16개 열, BOM
- 가짜 DOM으로 `boot → 필터 → 렌더링`까지 실행: 첫 화면 60장, 국내 탭 카드·국내 배지

## 6. 배포

`indcrowness1-sys/book_dashboard` 저장소의 **`main`과 `gh-pages` 두 브랜치**에 같은 내용을 올립니다. GitHub Pages 소스가 `gh-pages`이므로 두 브랜치를 모두 갱신해야 라이브 사이트에 반영됩니다.

```bash
cd work/books-dashboard
git add -A
git commit -m "국내 공공도서관 인기대출도서 반영"
git push origin main
git push origin main:gh-pages
```

`data/cache/`(약 8MB)는 `.gitignore`로 제외했습니다. 데이터를 갱신한 뒤에는 `data/books.json`, `data/books.js`를 함께 커밋하세요.

## 7. 폴더 구조

```
books-dashboard/
├── index.html              # 대시보드 (CSS/JS 포함, 외부 라이브러리 없음)
├── README.md
├── data/
│   ├── books.json          # 대시보드 데이터 (2,356권)
│   ├── books.js            # file:// 로 열 때 쓰는 백업 (window.BOOKS_DATA)
│   ├── fetch_stats.json    # 쿼리별 수집 결과 (디버깅용)
│   └── cache/              # Open Library·정보나루·NYT 원본 응답 캐시 (git 제외)
└── scripts/
    ├── fetch_books.py      # 수집·정제·병합
    ├── verify_ui.py        # 문법·데이터·렌더링 자동 점검
    └── serve.py            # 로컬 미리보기 서버
```

## 8. 데이터 필드

```json
{
  "id": "d4l-9791168418011",
  "title": "흔한남매",
  "author": "원작: 흔한남매 ;그림: 유난희",
  "publisher": "미래엔",
  "year": 2019,
  "origin": "domestic",
  "ages": ["toddler", "elem_low"],
  "genres": ["literature"],
  "loan_count": 8367,
  "class_no": "810",
  "class_nm": "문학 > 한국문학 > 한국문학",
  "popularity": 8367.0,
  "pop_norm": 1.0,
  "cover_url": "https://image.aladin.co.kr/product/33815/12/cover200/k832930683_1.jpg",
  "isbn": "9791168418011",
  "d4l_url": "https://data4library.kr/bookV?seq=6863020",
  "kyobo_url": "https://search.kyobobook.co.kr/search?keyword=...",
  "yes24_url": "https://www.yes24.com/Product/Search?domain=ALL&query=..."
}
```

해외 도서는 `rating`, `rating_count`, `readinglog_count`, `openlibrary_url`이 채워지고, `popularity`는 읽는 중/읽고 싶어요/평점 수/판본 수를 합친 자체 점수입니다. `pop_norm`은 출처 안에서의 인기 백분위(0~1)로, 인기순 정렬에 씁니다.
