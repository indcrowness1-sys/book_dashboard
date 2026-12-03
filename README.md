# 📚 유아·청소년 인기도서 대시보드

나이(0~19세)와 장르로 골라 보는 인기도서 대시보드입니다.
해외 도서는 **Open Library API 실데이터 543권**이 들어 있고, 국내 도서(도서관 정보나루)와 NYT 베스트셀러는 API 키를 연결하면 자동으로 채워지도록 만들어 두었습니다.

- 화면: `index.html` (반응형, 모바일·태블릿·PC)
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
| CSV | 엑셀에서 바로 열리는 UTF-8 BOM CSV (14개 열) |
| 클립보드 | 카톡·노션·메모에 붙여넣기 좋은 번호 목록 + 링크 |
| JSON | 필터 정보와 함께 구조화된 JSON |

**CSV 열**: 순위, 제목, 저자, 출간연도, 연령대, 장르, 구분, 평점, 평가수, ISBN, 표지URL, OpenLibrary, 교보문고, 예스24

필터 조건은 주소창(`?age=middle&genre=science`)에 남아서 그대로 공유할 수 있습니다.

## 3. 데이터 다시 받기

```bash
python3 scripts/fetch_books.py            # 캐시 사용, 새 쿼리만 요청 (약 70초)
python3 scripts/fetch_books.py --refresh  # 전부 새로 받기
python3 scripts/fetch_books.py --offline  # 저장된 응답만으로 재생성
python3 scripts/fetch_books.py --limit 0.5  # 조합별 요청량 절반
```

- Open Library는 API 키가 필요 없습니다. `data/cache/`에 응답을 저장해 두었다가 재사용합니다.
- 결과는 `data/books.json`, `data/books.js`, `data/fetch_stats.json`에 저장됩니다.

### 도서관 정보나루(국내) 연결

1. <https://data4library.kr> 에서 인증키 발급 (무료)
2. 아래처럼 실행:

```bash
DATA4LIBRARY_API_KEY=발급받은키 python3 scripts/fetch_books.py
```

연령 코드는 정보나루 기준 `6`(영유아) `8`(유아) `a8`(초1·2) `a10`(초3·4) `a12`(초5·6) `a14`(중등) `a17`(고등)을 쓰고, KDC 분류로 장르를 붙입니다(3 사회, 4 과학·수학, 6 예술, 7 언어, 8 문학, 9 역사).
키가 없으면 국내 탭은 "도서관 정보나루 API 키 연결 시 자동 업데이트됩니다" 안내를 보여 주고, 필터·내보내기 구조는 그대로 작동합니다.

### NYT 베스트셀러 연결

```bash
NYT_API_KEY=발급받은키 python3 scripts/fetch_books.py
```

`picture-books`, `childrens-middle-grade`, `young-adult-hardcover`, `graphic-books-and-manga` 목록을 받아 같은 책이면 Open Library 항목에 합치고, 카드에 `NYT n위` 배지를 답니다.

## 4. 수집 현황 (2026-12-04 기준)

| 연령대 | 문학·동화 | 그림책 | 과학·자연 | 역사·사회 | 수학·논리 | 영어·어학 | 예술·만화 | 합계(중복 포함) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 영유아(0~5) | 8 | 115 | 8 | 9 | 5 | 3 | 4 | 128 |
| 유아(6~7) | 12 | 74 | 12 | 7 | 7 | 11 | 7 | 126 |
| 초등 저(8~9) | 43 | 55 | 31 | 20 | 14 | 14 | 6 | 170 |
| 초등 중(10~11) | 78 | 22 | 26 | 23 | 35 | 13 | 10 | 193 |
| 초등 고(12~13) | 88 | 8 | 26 | 23 | 26 | 5 | 4 | 173 |
| 중등(14~16) | 68 | 0 | 7 | 28 | 2 | 4 | 9 | 106 |
| 고등(17~19) | 44 | 0 | 7 | 26 | 2 | 4 | 9 | 80 |
| **합계(고유 543권)** | | | | | | | | |

한 책이 여러 연령·장르에 걸릴 수 있어 행 합계가 전체 권수보다 큽니다.

### 알고 있어야 할 한계

- **중등·고등의 과학/수학/영어/예술은 얇습니다.** Open Library에 청소년 대상 정보책(YA nonfiction) 자체가 적고, 상당수가 교재·색인 레코드라 품질 필터에서 제외됩니다. 화면에는 해당 조합의 책 수가 그대로 나오고, 없으면 안내 문구가 뜹니다.
- **그림책은 중등·고등에 없습니다.** 연령 특성상 의도적으로 비워 둔 조합입니다.
- Open Library의 주제 태깅은 판본마다 달라서, 성인 고전이 아동 목록에 섞이는 문제를 막기 위해 ① 아동/청소년 주제어 비중, ② 저자·판본 수, ③ 출간연도 하한(1900년, 그림책 1930년) 필터를 넣었습니다. 그 결과 일부 실제 아동서가 빠질 수 있습니다.
- 평점은 Open Library 평점이 있는 264권만 표시되고, 나머지는 "평점 없음"입니다.

## 5. 검증

```bash
python3 scripts/verify_ui.py
```

브라우저 없이 38개 항목을 확인합니다.

- esprima로 인라인 JS 문법 검사
- 데이터 스키마(필수 필드, 연령/장르 키, 중복 ID, 연도 범위, 표지 URL 90% 이상)
- QuickJS로 대시보드 스크립트를 실제 실행: 연령·장르·검색 필터, 3가지 정렬, CSV 이스케이프·14개 열, BOM
- 가짜 DOM으로 `boot → 필터 → 렌더링`까지 실행: 첫 화면 60장, 중등 필터 106권, 국내 탭 빈 상태

## 6. GitHub에 올리기 (다음 단계)

저장소를 만든 뒤 이 폴더를 그대로 올리고, Settings → Pages에서 `main` 브랜치 루트를 지정하면 `index.html`이 바로 열립니다.

```bash
cd work/books-dashboard
git init
git add .
git commit -m "유아·청소년 인기도서 대시보드"
git branch -M main
git remote add origin https://github.com/<사용자>/<저장소>.git
git push -u origin main
```

`data/cache/`(7MB)는 `.gitignore`로 제외했습니다. 데이터를 갱신한 뒤에는 `data/books.json`, `data/books.js`를 함께 커밋하세요.

## 7. 폴더 구조

```
books-dashboard/
├── index.html              # 대시보드 (CSS/JS 포함, 외부 라이브러리 없음)
├── README.md
├── data/
│   ├── books.json          # 대시보드 데이터 (543권)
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
  "id": "olOL6027236W",
  "title": "The Maze Runner",
  "author": "James Dashner",
  "year": 2009,
  "origin": "overseas",
  "ages": ["middle"],
  "genres": ["literature"],
  "rating": 3.99,
  "rating_count": 168,
  "readinglog_count": 2506,
  "popularity": 11015.82,
  "cover_url": "https://covers.openlibrary.org/b/id/10464801-M.jpg",
  "isbn": "9780385385206",
  "subjects": ["Science fiction", "Amnesia"],
  "openlibrary_url": "https://openlibrary.org/works/OL6027236W",
  "kyobo_url": "https://search.kyobobook.co.kr/search?keyword=...",
  "yes24_url": "https://www.yes24.com/Product/Search?domain=ALL&query=..."
}
```

`popularity`는 읽는 중/읽고 싶어요/평점 수/판본 수를 합친 자체 점수입니다. `nyt_rank`, `description`, `publisher`, `loan_count`는 해당 출처가 연결됐을 때만 채워집니다.
