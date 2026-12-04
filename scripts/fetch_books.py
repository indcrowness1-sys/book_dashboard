#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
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
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"

OL_SEARCH_URL = "https://openlibrary.org/search.json"
OL_COVER_URL = "https://covers.openlibrary.org/b/id/{cover_id}-{size}.jpg"
OL_WORK_URL = "https://openlibrary.org{key}"
KYOBO_SEARCH_URL = "https://search.kyobobook.co.kr/search?keyword={q}"
YES24_SEARCH_URL = "https://www.yes24.com/Product/Search?domain=ALL&query={q}"
D4L_LOAN_URL = "http://data4library.kr/api/loanItemSrch"
NYT_LIST_URL = "https://api.nytimes.com/svc/books/v3/lists/current/{list}.json"
NAVER_BOOK_ADV_URL = "https://openapi.naver.com/v1/search/book_adv.json"
KAKAO_BOOK_URL = "https://dapi.kakao.com/v3/search/book"
SASEO_URL = "https://nl.go.kr/NL/search/openApi/saseoApi.do"

USER_AGENT = "BooksDashboard/1.0 (personal reading dashboard; contact: local)"

# 바로 직전 http_get_json 호출이 캐시에서 끝났는지 (캐시면 쉬는 시간을 줄인다)
_CACHE_HIT = False

# ---------------------------------------------------------------------------
# 1. 연령대 · 장르 정의 (대시보드 필터와 1:1로 맞춘 키)
# ---------------------------------------------------------------------------

AGE_GROUPS = [
    {"key": "all",       "label": "전체",                 "short": "전체"},
    {"key": "baby",      "label": "영유아(0~5세)",         "short": "영유아", "d4l_age": "0"},
    {"key": "toddler",   "label": "유아(6~7세)",           "short": "유아",   "d4l_age": "6"},
    {"key": "elem_low",  "label": "초등 저학년(8~9세)",    "short": "초등 저학년", "d4l_age": "8"},
    {"key": "elem_mid",  "label": "초등 중학년(10~11세)",  "short": "초등 중학년", "d4l_age": "a10"},
    {"key": "elem_high", "label": "초등 고학년(12~13세)",  "short": "초등 고학년", "d4l_age": "a12"},
    {"key": "middle",    "label": "중등(14~16세)",         "short": "중등",   "d4l_age": "a14"},
    {"key": "high",      "label": "고등(17~19세)",         "short": "고등",   "d4l_age": "a17"},
]
AGE_BY_KEY = {a["key"]: a for a in AGE_GROUPS}

GENRES = [
    {"key": "all",       "label": "전체"},
    {"key": "literature", "label": "문학·동화"},
    {"key": "picture",    "label": "그림책"},
    {"key": "science",    "label": "과학·자연"},
    {"key": "history",    "label": "역사·사회"},
    {"key": "math",       "label": "수학·논리"},
    {"key": "english",    "label": "영어·어학"},
    {"key": "arts",       "label": "예술·만화"},
]
GENRE_BY_KEY = {g["key"]: g for g in GENRES}

ORIGINS = [
    {"key": "all", "label": "전체"},
    {"key": "domestic", "label": "🇰🇷 국내"},
    {"key": "overseas", "label": "🌎 해외"},
]

# 도서관 정보나루 KDC 대분류 → 장르
KDC_TO_GENRE = {
    "3": "history",     # 사회과학
    "4": "science",     # 자연과학 (수학은 41x 로 따로)
    "5": "science",     # 기술과학 (어린이 과학·의학·생활과학)
    "6": "arts",        # 예술
    "7": "english",     # 언어
    "8": "literature",  # 문학
    "9": "history",     # 역사
}

# 연령대별로 호출할 KDC 대분류와 페이지 수.
# 500건/일 호출 한도 안에서 장르가 고르게 차도록 문학·자연과학은 2페이지씩 받는다.
D4L_KDC_PAGES = [
    ("8", 2),   # 문학
    ("4", 2),   # 자연과학 (수학 41x 포함)
    ("3", 1),   # 사회과학
    ("5", 1),   # 기술과학
    ("6", 1),   # 예술
    ("7", 1),   # 언어
    ("9", 1),   # 역사
]
D4L_PAGE_SIZE = 100

# ---------------------------------------------------------------------------
# 2. Open Library 검색 쿼리 매트릭스
#    - 연령대마다 읽는 책의 결이 다르므로 subject 조건을 연령에 맞춰 조합합니다.
#    - limit 은 "이 조합에서 가져올 후보 수". 중복 제거 후 조합별 20~40권이 남습니다.
# ---------------------------------------------------------------------------

QUERIES = [
    # ---- 영유아(0~5세): 보드북·그림책·개념책 ---------------------------------
    {"age": "baby", "genre": "picture",    "q": 'subject:"board books"', "limit": 45},
    {"age": "baby", "genre": "picture",    "q": 'subject:"picture books" AND subject:"stories in rhyme"', "limit": 40},
    {"age": "baby", "genre": "literature", "q": 'subject:"picture books" AND subject:"juvenile fiction"', "limit": 40},
    {"age": "baby", "genre": "science",    "q": 'subject:"animals" AND subject:"picture books"', "limit": 30},
    {"age": "baby", "genre": "math",       "q": 'subject:"counting" AND subject:"picture books"', "limit": 25},
    {"age": "baby", "genre": "english",    "q": 'subject:"alphabet" AND subject:"picture books"', "limit": 25},
    {"age": "baby", "genre": "arts",       "q": 'subject:"art" AND subject:"picture books"', "limit": 20, "force": True},
    {"age": "baby", "genre": "history",    "q": 'subject:"social life and customs" AND subject:"picture books"', "limit": 20, "force": True},

    # ---- 유아(6~7세): 그림책 중심 + 생활 주제 --------------------------------
    {"age": "toddler", "genre": "picture",    "q": 'subject:"picture books" AND first_publish_year:[1995 TO 2026]', "limit": 45},
    {"age": "toddler", "genre": "literature", "q": 'subject:"children\'s stories" AND subject:"picture books"', "limit": 35},
    {"age": "toddler", "genre": "science",    "q": 'subject:"nature" AND subject:"juvenile literature"', "limit": 30},
    {"age": "toddler", "genre": "history",    "q": 'subject:"history" AND subject:"juvenile literature"', "limit": 25},
    {"age": "toddler", "genre": "math",       "q": 'subject:"counting" AND subject:"juvenile"', "limit": 25},
    {"age": "toddler", "genre": "english",    "q": 'subject:"alphabet" AND subject:"juvenile"', "limit": 25},
    {"age": "toddler", "genre": "arts",       "q": 'subject:"drawing" AND subject:"juvenile"', "limit": 20},

    # ---- 초등 저학년(8~9세): 그림책 → 읽기 책 --------------------------------
    {"age": "elem_low", "genre": "literature", "q": 'subject:"juvenile fiction" AND first_publish_year:[2000 TO 2026]', "limit": 45},
    {"age": "elem_low", "genre": "picture",    "q": 'subject:"picture books" AND subject:"juvenile fiction"', "limit": 35},
    {"age": "elem_low", "genre": "science",    "q": 'subject:"science" AND subject:"juvenile literature"', "limit": 35},
    {"age": "elem_low", "genre": "history",    "q": 'subject:"history" AND subject:"juvenile literature"', "limit": 30},
    {"age": "elem_low", "genre": "math",       "q": 'subject:"mathematics" AND subject:"juvenile literature"', "limit": 25},
    {"age": "elem_low", "genre": "english",    "q": 'subject:"english language" AND subject:"juvenile literature"', "limit": 25},
    {"age": "elem_low", "genre": "arts",       "q": 'subject:"graphic novels" AND subject:"juvenile fiction"', "limit": 25},

    # ---- 초등 중학년(10~11세) ------------------------------------------------
    {"age": "elem_mid", "genre": "literature", "q": 'subject:"juvenile fiction" AND first_publish_year:[2005 TO 2026]', "limit": 45},
    {"age": "elem_mid", "genre": "science",    "q": 'subject:"science" AND subject:"juvenile nonfiction"', "limit": 35},
    {"age": "elem_mid", "genre": "history",    "q": 'subject:"history" AND subject:"juvenile nonfiction"', "limit": 30},
    {"age": "elem_mid", "genre": "math",       "q": 'subject:"mathematics" AND subject:"juvenile nonfiction"', "limit": 25},
    {"age": "elem_mid", "genre": "english",    "q": 'subject:"english language" AND subject:"juvenile"', "limit": 25},
    {"age": "elem_mid", "genre": "arts",       "q": 'subject:"comic books, strips" AND subject:"juvenile fiction"', "limit": 25},

    # ---- 초등 고학년(12~13세): 본격 동화·지식책 ------------------------------
    {"age": "elem_high", "genre": "literature", "q": 'subject:"children\'s fiction" AND first_publish_year:[2008 TO 2026]', "limit": 40},
    {"age": "elem_high", "genre": "literature", "q": 'subject:"juvenile fiction" AND subject:"adventure and adventurers"', "limit": 30},
    {"age": "elem_high", "genre": "science",    "q": 'subject:"science" AND subject:"juvenile nonfiction" AND first_publish_year:[2000 TO 2026]', "limit": 30},
    {"age": "elem_high", "genre": "history",    "q": 'subject:"history" AND subject:"juvenile nonfiction" AND first_publish_year:[2000 TO 2026]', "limit": 30},
    {"age": "elem_high", "genre": "math",       "q": 'subject:"mathematics" AND subject:"juvenile"', "limit": 25},
    {"age": "elem_high", "genre": "english",    "q": 'subject:"english language" AND subject:"juvenile"', "limit": 25},
    {"age": "elem_high", "genre": "arts",       "q": 'subject:"graphic novels" AND subject:"juvenile fiction"', "limit": 25},

    # ---- 중등(14~16세): YA ---------------------------------------------------
    {"age": "middle", "genre": "literature", "q": 'subject:"young adult fiction" AND first_publish_year:[2012 TO 2026]', "limit": 45},
    {"age": "middle", "genre": "science",    "q": 'subject:"science" AND subject:"young adult"', "limit": 25},
    {"age": "middle", "genre": "history",    "q": 'subject:"history" AND subject:"young adult"', "limit": 25},
    {"age": "middle", "genre": "math",       "q": 'subject:"mathematics" AND subject:"young adult"', "limit": 20},
    {"age": "middle", "genre": "english",    "q": 'subject:"english language" AND subject:"young adult"', "limit": 20},
    {"age": "middle", "genre": "arts",       "q": 'subject:"graphic novels" AND subject:"young adult"', "limit": 25},

    # ---- 고등(17~19세): YA 성숙 주제 -----------------------------------------
    {"age": "high", "genre": "literature", "q": 'subject:"young adult fiction" AND first_publish_year:[2016 TO 2026]', "limit": 45},
    {"age": "high", "genre": "science",    "q": 'subject:"science" AND subject:"young adult nonfiction"', "limit": 25},
    {"age": "high", "genre": "history",    "q": 'subject:"history" AND subject:"young adult nonfiction"', "limit": 25},
    {"age": "high", "genre": "math",       "q": 'subject:"mathematics" AND subject:"young adult"', "limit": 20},
    {"age": "high", "genre": "english",    "q": 'subject:"english language" AND subject:"young adult"', "limit": 20},
    {"age": "high", "genre": "arts",       "q": 'subject:"graphic novels" AND subject:"young adult"', "limit": 25},

    # ---- 수상작 보강: 주제 검색만으로 놓치기 쉬운 검증된 아동·청소년 도서 ------
    {"age": "elem_mid", "genre": "literature", "q": 'subject:"newbery medal"', "limit": 30},
    {"age": "elem_high", "genre": "literature", "q": 'subject:"newbery medal"', "limit": 30},
    {"age": "baby", "genre": "picture", "q": 'subject:"caldecott medal"', "limit": 30},
    {"age": "toddler", "genre": "picture", "q": 'subject:"caldecott medal"', "limit": 30},
    {"age": "middle", "genre": "literature", "q": 'subject:"carnegie medal"', "limit": 25},

    # ---- 2차 보강: 정보책(과학·역사·수학·예술)은 판본 수 순서가 품질이 좋다 -------
    {"age": "baby", "genre": "science", "q": 'subject:"animals" AND subject:"board books"', "limit": 25, "force": True},
    {"age": "baby", "genre": "math", "q": 'subject:"counting" AND subject:"board books"', "limit": 20, "force": True},
    {"age": "toddler", "genre": "history", "q": 'subject:"history" AND subject:"picture books"', "limit": 25},
    {"age": "toddler", "genre": "science", "q": 'subject:"animals" AND subject:"picture books"', "limit": 25},

    {"age": "elem_low", "genre": "science", "q": 'subject:"juvenile nonfiction" AND subject:"science & nature"', "limit": 30, "sort": "editions", "spread": ["elem_mid", "elem_high"]},
    {"age": "elem_low", "genre": "history", "q": 'subject:"juvenile nonfiction" AND subject:"history"', "limit": 30, "sort": "editions", "spread": ["elem_mid", "elem_high"]},
    {"age": "elem_low", "genre": "math", "q": 'subject:"counting" AND subject:"juvenile"', "limit": 25, "sort": "editions"},
    {"age": "elem_low", "genre": "english", "q": 'subject:"alphabet" AND subject:"juvenile"', "limit": 25, "sort": "editions"},
    {"age": "elem_low", "genre": "arts", "q": 'subject:"drawing" AND subject:"juvenile"', "limit": 25, "sort": "editions"},

    {"age": "elem_mid", "genre": "science", "q": 'subject:"juvenile nonfiction" AND subject:"science & nature"', "limit": 30, "sort": "editions"},
    {"age": "elem_mid", "genre": "history", "q": 'subject:"juvenile nonfiction" AND subject:"history"', "limit": 30, "sort": "editions"},
    {"age": "elem_mid", "genre": "math", "q": 'subject:"mathematical recreations" AND subject:"juvenile"', "limit": 25, "sort": "editions"},
    {"age": "elem_mid", "genre": "math", "q": 'subject:"fractions" AND subject:"juvenile"', "limit": 20, "sort": "editions"},
    {"age": "elem_mid", "genre": "english", "q": 'subject:"alphabet" AND subject:"juvenile"', "limit": 20, "sort": "editions"},
    {"age": "elem_mid", "genre": "arts", "q": 'subject:"drawing" AND subject:"juvenile"', "limit": 25, "sort": "editions"},

    {"age": "elem_high", "genre": "science", "q": 'subject:"juvenile nonfiction" AND subject:"science & nature"', "limit": 30, "sort": "editions"},
    {"age": "elem_high", "genre": "history", "q": 'subject:"juvenile nonfiction" AND subject:"history"', "limit": 30, "sort": "editions"},
    {"age": "elem_high", "genre": "math", "q": 'subject:"mathematical recreations" AND subject:"juvenile"', "limit": 25, "sort": "editions"},
    {"age": "elem_high", "genre": "arts", "q": 'subject:"drawing" AND subject:"juvenile"', "limit": 20, "sort": "editions"},

    {"age": "middle", "genre": "science", "q": 'subject:"young adult nonfiction" AND subject:"science"', "limit": 30, "sort": "editions", "spread": ["high"], "force": True},
    {"age": "middle", "genre": "history", "q": 'subject:"young adult nonfiction" AND subject:"history"', "limit": 30, "sort": "editions", "spread": ["high"], "force": True},
    {"age": "middle", "genre": "math", "q": 'subject:"mathematical recreations" AND subject:"young adult"', "limit": 20, "sort": "editions"},
    {"age": "middle", "genre": "english", "q": 'subject:"young adult nonfiction" AND subject:"language arts"', "limit": 20, "sort": "editions", "force": True},
    {"age": "middle", "genre": "arts", "q": 'subject:"young adult nonfiction" AND subject:"art"', "limit": 20, "sort": "editions", "spread": ["high"], "force": True},

    {"age": "high", "genre": "science", "q": 'subject:"young adult nonfiction" AND subject:"science"', "limit": 30, "sort": "editions"},
    {"age": "high", "genre": "history", "q": 'subject:"young adult nonfiction" AND subject:"history"', "limit": 30, "sort": "editions"},
    {"age": "high", "genre": "math", "q": 'subject:"mathematical recreations" AND subject:"young adult"', "limit": 20, "sort": "editions"},
    {"age": "high", "genre": "english", "q": 'subject:"young adult nonfiction" AND subject:"language arts"', "limit": 20, "sort": "editions", "force": True},
    {"age": "high", "genre": "arts", "q": 'subject:"young adult nonfiction" AND subject:"art"', "limit": 20, "sort": "editions"},
]

# NYT 베스트셀러 목록 → (연령대, 장르)
NYT_LISTS = [
    {"list": "picture-books",              "ages": ["baby", "toddler"],              "genre": "picture"},
    {"list": "childrens-middle-grade",     "ages": ["elem_mid", "elem_high"],        "genre": "literature"},
    {"list": "young-adult-hardcover",      "ages": ["middle", "high"],               "genre": "literature"},
    {"list": "graphic-books-and-manga",    "ages": ["elem_high", "middle", "high"],  "genre": "arts"},
]


# ---------------------------------------------------------------------------
# 3. HTTP 유틸 (재시도 · 캐시 · 예의 있는 간격)
# ---------------------------------------------------------------------------

def http_get_json(url: str, cache_name: str | None = None, refresh: bool = False,
                  offline: bool = False, retries: int = 4,
                  extra_headers: dict | None = None) -> dict | None:
    """JSON GET. cache_name 이 있으면 data/cache/ 에 원본을 저장/재사용한다."""
    global _CACHE_HIT
    _CACHE_HIT = False
    if cache_name:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache_path = CACHE_DIR / cache_name
        if cache_path.exists() and not refresh:
            try:
                with cache_path.open("r", encoding="utf-8") as fp:
                    data = json.load(fp)
                _CACHE_HIT = True
                return data
            except (OSError, json.JSONDecodeError):
                pass
        if offline:
            return None

    last_error = None
    for attempt in range(1, retries + 1):
        # 도서관 정보나루는 Accept: application/json 을 보내면 406을 돌려준다. */* 로 통일.
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
        }
        if extra_headers:
            headers.update(extra_headers)
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                payload = resp.read().decode("utf-8", errors="replace")
            data = json.loads(payload)
            if cache_name:
                try:
                    with cache_path.open("w", encoding="utf-8") as fp:
                        json.dump(data, fp, ensure_ascii=False)
                except OSError:
                    pass
            return data
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code}"
            if exc.code in (429, 500, 502, 503, 504):
                time.sleep(1.5 * attempt)
                continue
            break
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = str(exc)
            time.sleep(1.2 * attempt)
    print(f"  ! 요청 실패 ({last_error}) : {url}", file=sys.stderr)
    return None


def cache_key(prefix: str, **params) -> str:
    raw = json.dumps(params, sort_keys=True, ensure_ascii=False)
    return f"{prefix}_{hashlib.md5(raw.encode()).hexdigest()[:16]}.json"


# ---------------------------------------------------------------------------
# 4. Open Library 정규화
# ---------------------------------------------------------------------------

BAD_YEAR_MIN = 1900
BAD_YEAR_MAX = date.today().year + 1
PICTURE_YEAR_MIN = 1930  # 그림책·보드북은 1930년대 이후로 본다

# 어린이·청소년 책인지 판별하는 주제어. Open Library 주제 태깅은 판본마다 달라
# 성인 고전이 아동 목록에 섞이는 일이 있어, 원본 subject 로 한 번 더 거른다.
CHILD_MARKERS = (
    "juvenile", "children's", "childrens", "children", "picture books",
    "board books", "middle grade", "middle school", "easy reader",
    "beginning reader", "primary school", "ages 4", "ages 5", "ages 6",
    "ages 7", "ages 8", "ages 9", "grades 1", "grades 2", "grades 3",
)
TEEN_MARKERS = ("young adult", "ya fiction", "teen", "grades 7", "grades 8", "grades 9")


def audience_profile(subjects: list | None) -> tuple:
    """(아동 표지 수, 청소년 표지 수, 그림책 여부, 성인 표지, 전체 주제 수).

    Open Library 는 판본 주제를 작품에 합쳐 두기 때문에 성인 소설에도
    'Juvenile literature' 한 줄이 섞인다. 그래서 '있냐/없냐'가 아니라
    주제 목록에서 차지하는 비중으로 판단한다.
    """
    subs = [str(s).strip().lower() for s in (subjects or [])]
    child = sum(1 for s in subs if any(m in s for m in CHILD_MARKERS))
    teen = sum(1 for s in subs if any(m in s for m in TEEN_MARKERS))
    picture = any("picture books" in s or "board books" in s for s in subs)
    adult = any(s in ("adult", "adult fiction", "erotica", "adult nonfiction") for s in subs)
    return child, teen, picture, adult, len(subs)


def audience_ok(age: str, profile: tuple) -> bool:
    child, teen, picture, adult, total = profile
    if adult:
        return False
    ratio = (child + teen) / max(1, total)
    if age in ("baby", "toddler", "elem_low"):
        if picture:
            return True
        return ratio >= 0.12
    if age in ("elem_mid", "elem_high"):
        if picture and age == "elem_mid":
            return True
        if teen and ratio >= 0.06:
            return True
        return ratio >= 0.12
    # TEEN_AGES
    if teen and ratio >= 0.06:
        return True
    return child > 0 and ratio >= 0.15


CHILD_AGES = {"baby", "toddler", "elem_low", "elem_mid", "elem_high"}
TEEN_AGES = {"middle", "high"}

# 책의 주제어로 장르를 다시 판단할 때 쓰는 키워드.
# 검색 쿼리만 믿으면 '그래픽노블 판본이 있는 소설'이 만화로, 'SF 소설'이 과학책으로
# 잘못 분류되기 때문에, 작품 자체의 주제어를 한 번 더 본다.
GENRE_KEYWORDS = [
    ("picture", ("picture books", "board books", "stories in rhyme", "toy and movable")),
    ("math", ("mathematics", "math", "arithmetic", "counting", "numbers", "geometry", "algebra",
              "fractions", "puzzles", "mathematical")),
    ("english", ("alphabet", "english language", "vocabulary", "readers", "phonics",
                 "grammar", "language arts", "english as a second language")),
    ("science", ("science", "nature", "animals", "dinosaurs", "space", "weather",
                 "ecology", "plants", "physics", "chemistry", "biology", "earth",
                 "ocean", "environment", "insects", "medicine", "medical",
                 "engineering", "technology", "inventions", "scientists", "astronomy")),
    ("history", ("history", "historical fiction", "biography", "social life and customs",
                 "civil rights", "war", "geography", "government", "economics",
                 "politics", "slavery")),
    ("arts", ("art", "drawing", "painting", "music", "comic books", "graphic novels",
              "crafts", "photography", "cartooning")),
    ("literature", ("fiction", "novel", "stories", "fantasy", "adventure", "mystery",
                    "romance", "humorous", "fairy tales", "folklore")),
]


def subject_genre(subjects: list | None) -> str | None:
    """작품 주제어에서 가장 많이 언급된 장르 하나를 고른다."""
    blob = " | ".join(str(s) for s in (subjects or [])).lower()
    blob = blob.replace("science fiction", "fiction")  # SF 소설은 과학책이 아니다
    blob = blob.replace("nonfiction", "non-fiction")
    best, best_hits = None, 0
    for genre, words in GENRE_KEYWORDS:
        hits = sum(len(re.findall(r"\b" + re.escape(w) + r"\b", blob)) for w in words)
        if hits > best_hits:
            best, best_hits = genre, hits
    # 그림책은 장르라기보다 형태라서, 표지가 있으면 우선한다.
    if any(w in blob for w in ("picture books", "board books")):
        return "picture"
    return best


def pick_isbn(isbns: list | None) -> str:
    if not isbns:
        return ""
    for code in isbns:
        code = str(code).replace("-", "").strip()
        if len(code) == 13 and code.startswith(("978", "979")):
            return code
    for code in isbns:
        code = str(code).replace("-", "").strip()
        if len(code) == 10:
            return code
    return ""


def clean_subjects(subjects: list | None, limit: int = 8) -> list:
    """UI 태그용으로 짧고 읽기 좋은 주제어만 남긴다."""
    if not subjects:
        return []
    seen, out = set(), []
    skip = {
        "juvenile fiction", "juvenile nonfiction", "fiction", "nonfiction",
        "children's books/ages 9-12 fiction", "general", "large type books",
        "cloth or hardcover", "accessible book", "protected daisy", "in library",
        "overdrive", "libby", "reading level-grade 3", "reading level-grade 4",
        "reading level-grade 5", "reading level-grade 6",
    }
    for raw in subjects:
        text = re.sub(r"\s+", " ", str(raw)).strip()
        low = text.lower()
        if not text or low in skip or len(text) > 34:
            continue
        if low.startswith(("juvenile fiction /", "juvenile nonfiction /")):
            text = text.split("/")[-1].strip()
            low = text.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def normalize_ol(doc: dict, age: str, genre: str, weight: float = 1.0,
                 genre_weight: float = 0.6) -> dict | None:
    key = (doc.get("key") or "").strip()
    title = (doc.get("title") or "").strip()
    if not key or not title:
        return None

    raw_subjects = doc.get("subject") or []
    profile = audience_profile(raw_subjects)
    if not audience_ok(age, profile):
        return None
    # 청소년판이 섞인 책을 영유아·저학년에 두지 않는다.
    if age in ("baby", "toddler", "elem_low") and profile[1] > 0 and not profile[2]:
        return None

    year = doc.get("first_publish_year")
    try:
        year = int(year) if year else None
    except (TypeError, ValueError):
        year = None
    if year and not (BAD_YEAR_MIN <= year <= BAD_YEAR_MAX):
        year = None
    if not year:
        return None  # 출간연도를 모르는 레코드는 순위·연도 정렬에 쓸 수 없어 제외
    if age in ("baby", "toddler") and year < PICTURE_YEAR_MIN:
        return None

    authors = [str(a).strip() for a in (doc.get("author_name") or []) if str(a).strip()]
    # 같은 저자가 중복 표기되는 경우가 있어 정리
    dedup_authors, seen_a = [], set()
    for a in authors:
        if a.lower() in seen_a:
            continue
        seen_a.add(a.lower())
        dedup_authors.append(a)
    author = ", ".join(dedup_authors[:3])
    if len(dedup_authors) > 3:
        author += " 외"

    ratings_count = int(doc.get("ratings_count") or 0)
    editions = int(doc.get("edition_count") or 0)
    # 저자·판본 정보가 빈약한 교재·색인 레코드는 목록에서 제외
    if not authors or editions < 2:
        return None
    rating = doc.get("ratings_average")
    try:
        rating = round(float(rating), 2) if rating is not None and ratings_count > 0 else None
    except (TypeError, ValueError):
        rating = None

    readinglog = int(doc.get("readinglog_count") or 0)
    want = int(doc.get("want_to_read_count") or 0)
    cover_id = doc.get("cover_i")

    popularity = (
        readinglog * 3.0
        + want * 1.5
        + ratings_count * 2.0
        + min(editions, 80) * 0.4
        + (2.0 if rating and rating >= 4.0 else 0.0)
    )

    # 쿼리 장르 + 작품 주제어 장르를 합쳐 점수를 매긴다. 주제어 쪽에 더 무게를 둔다.
    genre_scores = {}
    hint = subject_genre(raw_subjects)
    if hint:
        genre_scores[hint] = 2.0
    genre_scores[genre] = genre_scores.get(genre, 0) + weight * genre_weight

    return {
        "id": "ol" + key.replace("/works/", ""),
        "source": "openlibrary",
        "origin": "overseas",
        "title": title,
        "author": author or "저자 미상",
        "year": year,
        "cover_id": cover_id,
        "cover_url": OL_COVER_URL.format(cover_id=cover_id, size="M") if cover_id else "",
        "isbn": pick_isbn(doc.get("isbn")),
        "rating": rating,
        "rating_count": ratings_count,
        "readinglog_count": readinglog,
        "want_to_read_count": want,
        "edition_count": editions,
        "popularity": round(popularity, 2),
        "subjects": clean_subjects(raw_subjects),
        "openlibrary_url": OL_WORK_URL.format(key=key),
        "ages": [age],
        "genres": [genre],
        "genre_scores": genre_scores,
        "trend_score": weight,
        "nyt_rank": None,
        "description": "",
    }


def fetch_openlibrary(refresh: bool, offline: bool, limit_scale: float) -> tuple[dict, list, list]:
    """연령×장르 조합별로 Open Library 를 호출해 작품을 모은다."""
    books: dict[str, dict] = {}
    stats = []
    failed = 0
    total = len(QUERIES)
    print(f"Open Library: {total}개 조합 조회 시작 (영어판 기준)")
    for idx, spec in enumerate(QUERIES, 1):
        q = spec["q"]
        sort = spec.get("sort", "trending")
        limit = max(5, int(round(spec["limit"] * limit_scale)))
        params = {
            "q": q,
            "sort": sort,
            "language": "eng",
            "limit": limit,
            "fields": (
                "key,title,author_name,first_publish_year,isbn,cover_i,subject,"
                "ratings_average,ratings_count,readinglog_count,want_to_read_count,edition_count"
            ),
        }
        url = OL_SEARCH_URL + "?" + urllib.parse.urlencode(params)
        cname = cache_key("ol", q=q, limit=limit, sort=sort)
        data = http_get_json(url, cache_name=cname, refresh=refresh, offline=offline)
        if data is None:
            failed += 1
            stats.append({"age": spec["age"], "genre": spec["genre"], "q": q, "found": 0})
            continue

        docs = data.get("docs") or []
        new_count = 0
        dropped = 0
        for pos, doc in enumerate(docs):
            # 검색 결과 상위일수록 그 주제에 강하게 걸린 책으로 본다.
            weight = round(1.0 - (pos / max(1, len(docs))) * 0.8, 3)
            # 판본 수 정렬·보드북 질의는 장르 신호가 특히 강하다.
            genre_weight = 1.2 if (spec.get("sort") == "editions" or "board books" in spec["q"]) else 0.6
            book = normalize_ol(doc, spec["age"], spec["genre"], weight, genre_weight)
            if not book:
                dropped += 1
                continue
            for extra_age in spec.get("spread", []):
                if extra_age not in book["ages"]:
                    book["ages"].append(extra_age)
            if spec.get("force"):
                # 주제어가 흔히 다른 장르로 분류되는 질의(예: 과학자 전기)는
                # 검색 질의의 장르를 함께 남긴다.
                book["genre_scores"][spec["genre"]] = max(
                    book["genre_scores"].get(spec["genre"], 0), 2.6)
            existing = books.get(book["id"])
            if existing:
                for a in book["ages"]:
                    if a not in existing["ages"]:
                        existing["ages"].append(a)
                for g in book["genres"]:
                    if g not in existing["genres"]:
                        existing["genres"].append(g)
                for g, s in book["genre_scores"].items():
                    existing["genre_scores"][g] = existing["genre_scores"].get(g, 0) + s
                existing["trend_score"] = existing.get("trend_score", 0) + weight
                existing["popularity"] = max(existing["popularity"], book["popularity"])
                if not existing.get("rating") and book.get("rating"):
                    existing["rating"] = book["rating"]
                    existing["rating_count"] = book["rating_count"]
                if not existing.get("cover_url") and book.get("cover_url"):
                    existing["cover_url"] = book["cover_url"]
                    existing["cover_id"] = book["cover_id"]
            else:
                books[book["id"]] = book
                new_count += 1
        stats.append({"age": spec["age"], "genre": spec["genre"], "q": q,
                      "found": len(docs), "new": new_count, "dropped": dropped})
        print(f"  [{idx:02d}/{total}] {AGE_BY_KEY[spec['age']]['short']:>6} · "
              f"{GENRE_BY_KEY[spec['genre']]['label']:<6} → {len(docs):>3}건 "
              f"(신규 {new_count:>2}, 제외 {dropped:>2})")
        time.sleep(0.02 if _CACHE_HIT else 0.5)

    print(f"Open Library 완료: 작품 {len(books)}권, 실패 쿼리 {failed}개")
    return books, stats, [s for s in stats if s["found"] == 0]


# ---------------------------------------------------------------------------
# 5. 도서관 정보나루 (국내) — 키가 있을 때만
# ---------------------------------------------------------------------------

def d4l_genres(class_no: str, age: str) -> list:
    code = (class_no or "").strip()
    if not code:
        return []
    major = code[0]
    if major == "4" and code.startswith("41"):
        return ["math"]
    if major == "4":
        return ["science"]
    genre = KDC_TO_GENRE.get(major)
    out = [genre] if genre else []
    # 영유아(0~5세) 인기대출 문학류는 유아자료실 그림책 서가라 그림책으로도 분류한다.
    # (유아(6~7세)부터는 만화·동화가 섞여 들어와 그림책으로 보기 어렵다.)
    if genre == "literature" and age == "baby":
        out.append("picture")
    return out


def d4l_subjects(class_nm: str, publisher: str) -> list:
    """KDC 분류명("문학 > 한국문학 > 한국문학")을 주제어 칩으로 쓸 수 있게 다듬는다."""
    out = []
    for part in str(class_nm or "").split(">"):
        part = re.sub(r"\s+", " ", part).strip()
        if part and part not in out:
            out.append(part)
    if publisher and publisher not in out:
        out.append(publisher)
    return out[:6]


def normalize_d4l(doc: dict, age: str) -> dict | None:
    title = (doc.get("bookname") or "").strip()
    isbn = (doc.get("isbn13") or "").strip()
    if not title:
        return None
    year = None
    try:
        year = int(str(doc.get("publication_year") or "")[:4])
    except (TypeError, ValueError):
        year = None
    if not year or not (1900 <= year <= date.today().year + 1):
        return None  # 출간연도가 없거나 깨진 레코드는 순위·연도 정렬에 쓸 수 없어 제외
    cover = (doc.get("bookImageURL") or "").strip()
    if cover.startswith("http://"):
        cover = "https://" + cover[len("http://"):]
    loan_count = 0
    try:
        loan_count = int(doc.get("loan_count") or 0)
    except (TypeError, ValueError):
        loan_count = 0
    class_no = str(doc.get("class_no") or "").strip()
    class_nm = str(doc.get("class_nm") or "").strip()
    genres = d4l_genres(class_no, age)
    author = re.sub(r"\s+", " ", str(doc.get("authors") or "")).strip() or "저자 미상"
    publisher = (doc.get("publisher") or "").strip()
    vol = str(doc.get("vol") or "").strip()
    return {
        "id": "d4l-" + (isbn or hashlib.md5((title + author).encode()).hexdigest()[:12]),
        "source": "data4library",
        "origin": "domestic",
        "title": title,
        "author": author,
        "publisher": publisher,
        "year": year,
        "cover_id": None,
        "cover_url": cover,
        "isbn": isbn,
        "rating": None,
        "rating_count": 0,
        "readinglog_count": 0,
        "want_to_read_count": 0,
        "edition_count": 0,
        "loan_count": loan_count,
        "class_no": class_no,
        "class_nm": class_nm,
        "vol": vol,
        "popularity": float(loan_count),
        "subjects": d4l_subjects(class_nm, publisher),
        "openlibrary_url": "",
        "d4l_url": (doc.get("bookDtlUrl") or "").strip(),
        "ages": [age],
        "genres": genres,
        "nyt_rank": None,
        "description": "",
    }


def fetch_data4library(api_key: str, refresh: bool, offline: bool) -> tuple[list, str]:
    """연령대 × KDC 대분류별 인기대출도서를 받아 국내 도서 목록을 만든다.

    호출 수 = 연령 7 × (문학 2 + 자연과학 2 + 사회/기술/예술/언어/역사 1) = 63회로,
    정보나루 일일 한도(500회) 안에서 장르가 고르게 차도록 짰다.
    """
    print("도서관 정보나루: 연령별·장르별 국내 인기대출도서 조회")
    end = date.today()
    start = end - timedelta(days=365)
    books: dict[str, dict] = {}
    note = ""
    ok_calls = 0
    failed_calls = 0
    rows_seen = 0
    cells = [(a, kdc, page) for a in AGE_GROUPS if a["key"] != "all"
             for kdc, pages in D4L_KDC_PAGES for page in range(1, pages + 1)]
    total_cells = len(cells)
    for idx, (age, kdc, page_no) in enumerate(cells, 1):
        params = {
            "authKey": api_key,
            "format": "json",
            "startDt": start.isoformat(),
            "endDt": end.isoformat(),
            "age": age.get("d4l_age", ""),
            "kdc": kdc,
            "pageNo": page_no,
            "pageSize": D4L_PAGE_SIZE,
        }
        url = D4L_LOAN_URL + "?" + urllib.parse.urlencode(params)
        cname = cache_key("d4l", params={k: v for k, v in params.items() if k != "authKey"})
        data = http_get_json(url, cache_name=cname, refresh=refresh, offline=offline)
        if not data:
            failed_calls += 1
            continue
        resp = data.get("response") or {}
        docs = resp.get("docs") or []
        if isinstance(docs, dict):  # 오류 응답
            note = str(docs.get("errMsg") or docs)[:200]
            failed_calls += 1
            continue
        ok_calls += 1
        for row in docs:
            doc = row.get("doc") if isinstance(row, dict) and "doc" in row else row
            if not isinstance(doc, dict):
                continue
            rows_seen += 1
            book = normalize_d4l(doc, age["key"])
            if not book or not book["genres"]:
                continue
            existing = books.get(book["id"])
            if existing:
                if age["key"] not in existing["ages"]:
                    existing["ages"].append(age["key"])
                for g in book["genres"]:
                    if g not in existing["genres"]:
                        existing["genres"].append(g)
                existing["loan_count"] = max(existing.get("loan_count") or 0, book.get("loan_count") or 0)
                existing["popularity"] = max(existing["popularity"], book["popularity"])
            else:
                books[book["id"]] = book
        print(f"  [{idx:02d}/{total_cells}] {AGE_BY_KEY[age['key']]['short']:>6} · KDC {kdc} "
              f"p{page_no} → {len(docs):>3}건 (누적 {len(books)}권)")
        time.sleep(0.02 if _CACHE_HIT else 0.25)
    if ok_calls == 0:
        note = note or "응답을 받지 못했습니다. 인증키 승인 상태와 네트워크를 확인하세요."
    elif failed_calls:
        note = f"일부 호출({failed_calls}/{total_cells})이 실패했습니다. 다음 실행에서 다시 채웁니다."
    else:
        note = (f"공공도서관 인기대출도서 {start.isoformat()}~{end.isoformat()} 기준 "
                f"(연령 7 × 장르 7 조회).")
    print(f"도서관 정보나루 완료: {len(books)}권 (성공 호출 {ok_calls}회 · 수집 행 {rows_seen})")
    return list(books.values()), note


# ---------------------------------------------------------------------------
# 6. NYT Books — 키가 있을 때만
# ---------------------------------------------------------------------------

def normalize_nyt(item: dict, ages: list, genre: str, list_name: str, updated: str) -> dict | None:
    title = (item.get("title") or "").strip()
    if not title:
        return None
    isbn = (item.get("primary_isbn13") or "").strip()
    rank = item.get("rank") or 0
    weeks = item.get("weeks_on_list") or 0
    return {
        "id": "nyt-" + (isbn or hashlib.md5((title + str(item.get("author"))).encode()).hexdigest()[:12]),
        "source": "nyt",
        "origin": "overseas",
        "title": title,
        "author": (item.get("author") or "저자 미상").strip(),
        "year": None,
        "cover_id": None,
        "cover_url": (item.get("book_image") or "").strip(),
        "isbn": isbn,
        "rating": None,
        "rating_count": 0,
        "readinglog_count": 0,
        "want_to_read_count": 0,
        "edition_count": 0,
        "popularity": float(max(1, 40 - rank) * 2 + weeks),
        "subjects": [s for s in [(item.get("publisher") or "").strip()] if s],
        "openlibrary_url": "",
        "ages": list(ages),
        "genres": [genre],
        "nyt_rank": rank,
        "nyt_list": list_name,
        "nyt_weeks_on_list": weeks,
        "nyt_updated": updated,
        "description": (item.get("description") or "").strip(),
        "amazon_url": (item.get("amazon_product_url") or "").strip(),
    }


def fetch_nyt(api_key: str, refresh: bool, offline: bool) -> tuple[list, str]:
    print("NYT Books: 베스트셀러 목록 조회")
    books: dict[str, dict] = {}
    note = ""
    ok = 0
    for spec in NYT_LISTS:
        params = {"api-key": api_key}
        url = NYT_LIST_URL.format(list=spec["list"]) + "?" + urllib.parse.urlencode(params)
        data = http_get_json(url, cache_name=cache_key("nyt", list=spec["list"]),
                             refresh=refresh, offline=offline)
        if not data:
            continue
        results = data.get("results") or {}
        items = results.get("books") or []
        if not items:
            continue
        ok += 1
        updated = results.get("updated") or ""
        for item in items:
            book = normalize_nyt(item, spec["ages"], spec["genre"], spec["list"], updated)
            if not book:
                continue
            existing = books.get(book["id"])
            if existing:
                for a in book["ages"]:
                    if a not in existing["ages"]:
                        existing["ages"].append(a)
                for g in book["genres"]:
                    if g not in existing["genres"]:
                        existing["genres"].append(g)
                existing["popularity"] = max(existing["popularity"], book["popularity"])
            else:
                books[book["id"]] = book
    if ok == 0:
        note = "응답을 받지 못했습니다. API 키와 목록 이름을 확인하세요."
    print(f"NYT Books 완료: {len(books)}권 (성공 목록 {ok}개)")
    return list(books.values()), note


# ---------------------------------------------------------------------------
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
    return re.sub(r"\s+", " ", text).strip()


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


# ---------------------------------------------------------------------------
# 7. 병합 · 정리 · 저장
# ---------------------------------------------------------------------------

def merge_nyt(target: dict[str, dict], nyt_books: list) -> None:
    """같은 책이 Open Library 와 NYT 양쪽에 있으면 하나로 합친다."""
    by_isbn = {b["isbn"]: b for b in target.values() if b.get("isbn")}
    by_title = {}
    for b in target.values():
        by_title.setdefault(re.sub(r"[^0-9a-z가-힣]", "", b["title"].lower()), b)
    for nb in nyt_books:
        match = by_isbn.get(nb["isbn"]) if nb["isbn"] else None
        if not match:
            match = by_title.get(re.sub(r"[^0-9a-z가-힣]", "", nb["title"].lower()))
        if match:
            match["source"] = "openlibrary+nyt" if match["source"] == "openlibrary" else match["source"]
            match["nyt_rank"] = nb["nyt_rank"]
            match["nyt_list"] = nb["nyt_list"]
            match["description"] = match.get("description") or nb["description"]
            for a in nb["ages"]:
                if a not in match["ages"]:
                    match["ages"].append(a)
            for g in nb["genres"]:
                if g not in match["genres"]:
                    match["genres"].append(g)
            match["popularity"] = max(match["popularity"], nb["popularity"])
            if not match.get("cover_url") and nb.get("cover_url"):
                match["cover_url"] = nb["cover_url"]
            if not match.get("year"):
                match["year"] = nb.get("year")
        else:
            target[nb["id"]] = nb


def finalize(books: dict[str, dict]) -> list:
    """정렬용 파생 필드와 링크를 채우고, 인기 점수 순으로 정리한다."""
    out = []
    for b in books.values():
        if not b.get("ages"):
            continue
        # 여러 장르 쿼리에 걸린 책은 점수가 높은 1~2개 장르만 남긴다.
        scores = b.pop("genre_scores", {}) or {}
        if scores:
            top = max(scores.values())
            ranked = [g for g, s in sorted(scores.items(), key=lambda kv: -kv[1])
                      if s >= top * 0.45][:2]
            if ranked:
                b["genres"] = ranked
        if not b.get("genres"):
            continue
        b["popularity"] = round(b.get("popularity", 0) + 40 * b.pop("trend_score", 0), 2)
        if not b.get("cover_url") and b.get("isbn"):
            # 표지 ID가 없으면 ISBN으로 표지를 시도한다.
            b["cover_url"] = f"https://covers.openlibrary.org/b/isbn/{b['isbn']}-M.jpg"
        q = urllib.parse.quote_plus(b["title"])
        b["kyobo_url"] = KYOBO_SEARCH_URL.format(q=q)
        b["yes24_url"] = YES24_SEARCH_URL.format(q=q)
        b["cover_url"] = b.get("cover_url") or ""
        b["ages"].sort(key=lambda k: [a["key"] for a in AGE_GROUPS].index(k)
                       if k in AGE_BY_KEY else 99)
        b["genres"].sort(key=lambda k: [g["key"] for g in GENRES].index(k)
                         if k in GENRE_BY_KEY else 99)
        out.append(b)
    out.sort(key=lambda x: (-x["popularity"], x["title"].lower()))

    # 같은 책의 다른 판본이 두 줄로 보이지 않도록 제목+저자 기준으로 합친다.
    seen: dict[tuple, dict] = {}
    unique = []
    for b in out:
        k = (re.sub(r"[^0-9a-z가-힣]", "", b["title"].lower()),
             re.sub(r"[^0-9a-z가-힣]", "", b["author"].lower()))
        if k in seen:
            keep = seen[k]
            for a in b["ages"]:
                if a not in keep["ages"]:
                    keep["ages"].append(a)
            for g in b["genres"]:
                if g not in keep["genres"]:
                    keep["genres"].append(g)
            if b.get("loan_count") and b["loan_count"] > (keep.get("loan_count") or 0):
                keep["loan_count"] = b["loan_count"]
            keep["popularity"] = max(keep["popularity"], b["popularity"])
            continue
        seen[k] = b
        unique.append(b)
    out = unique

    for b in out:
        order = [a["key"] for a in AGE_GROUPS]
        b["ages"].sort(key=lambda k: order.index(k) if k in order else 99)

    # 국내(대출 횟수)와 해외(자체 인기 점수)는 단위가 달라 그대로 섞으면
    # 해외 도서가 전부 위로 올라온다. 출처 안에서의 백분위(pop_norm)로 균형을 맞춘다.
    by_origin: dict[str, list] = {}
    for b in out:
        by_origin.setdefault(b.get("origin") or "overseas", []).append(b)
    for group in by_origin.values():
        group.sort(key=lambda x: (-x["popularity"], x["title"].lower()))
        n = len(group)
        for i, b in enumerate(group):
            b["pop_norm"] = round(1 - (i / max(1, n - 1)), 4)

    out.sort(key=lambda x: (-x.get("pop_norm", 0), -x["popularity"], x["title"].lower()))
    for rank, b in enumerate(out, 1):
        b["popularity_rank"] = rank
    return out


def write_outputs(books: list, sources: dict, query_stats: list, enrich_stats: dict) -> None:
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
        fp.write("/* 자동 생성: scripts/fetch_books.py — 직접 수정하지 마세요. */\n")
        fp.write("window.__BOOKS_DATA__ = ")
        json.dump(payload, fp, ensure_ascii=False, separators=(",", ":"))
        fp.write(";\n")

    print("\n저장 완료")
    print(f"  · {json_path.relative_to(ROOT)}  ({json_path.stat().st_size / 1024 / 1024:.2f} MB, {total}권)")
    print(f"  · {js_path.relative_to(ROOT)}  ({js_path.stat().st_size / 1024 / 1024:.2f} MB)")
    print("\n서지 보강 커버리지")
    for key, val in coverage.items():
        pct = (val["filled"] / max(1, val["total"])) * 100
        print(f"  {key:<15} {val['filled']:>5} / {val['total']}  ({pct:.1f}%)")
    print("\n연령대별 권수")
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


def main() -> int:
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
        print("\n결과 0건 쿼리(확인 필요):")
        for s in zero_queries:
            print(f"  - {s['age']}/{s['genre']}: {s['q']}")
    print(f"\n총 {len(final)}권 · 해외 {overseas} · 국내 {domestic} · "
          f"{time.time() - started:.1f}초")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
