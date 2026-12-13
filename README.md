# iM your mate

iM뱅크 2030 대상 캐릭터 금융 메이트. 사용자가 고른 1명이 **일상 메이트**로 평소 대화를 맡고, 전문 상담이 필요한 순간에만 **전문 메이트(A~D)** 연결을 부담 없이 제안한다. 역할 구조는 「04. 역할 정리 및 분담 기획안(2026.12.11)」을 따른다.

| 영역 | 담당 (가배치) | 범위 |
|---|---|---|
| A 대출·신용·주거자금 (`credit`) | 똑디 선배 | 전월세·신용대출, DSR·마통, 신용점수, 대환·금리인하, 청약 |
| B 소비·청년혜택·여행 (`spending`) | 단디 선배 | 카드·#마이태그, 청년 지원금, 월세 세액공제, 환전·여행자보험 |
| C 자산·저축·보험 (`asset`) | 우디 | 목표 적금, 중도해지 방어(예담대), 만기·IRP·ISA, 보유 보험, iM증권·iM라이프 연계 |
| D 계약 검증·사기 방어·보안 (`security`) | iM꺽정 | 임대차·근로 계약서 표준 대조, 의심 문자·링크, 안심 보안 프리셋 |
| 일상 메이트 (`smalltalk`, `daily_money`) | 사용자가 고른 1명 | 수다·공감, 금융 용어 통역, 축의금·회비·살까 말까·월말 잔액 |

영역 담당을 바꿀 때는 `backend/app/characters/data/*.yaml`의 `domains`·`area`만 고치면 된다.

## 대화 규칙

- **순수 수다에는 금융 버튼을 띄우지 않는다.** 생활 속 돈 고민은 일상 메이트가 직접 돕고, 실행이 필요할 때만 퀵이체·모임통장·비상금박스 같은 선택지를 붙인다.
- **전문 영역 신호가 오면 자동으로 넘기지 않고 제안만 한다.** 일상 메이트가 먼저 공감한 뒤 "똑디 선배랑 같이 볼래?" 같은 제안 카드를 띄운다.
  - 수락하면 나가는 메이트의 전환 대사 → 받는 메이트의 인사 + 본론 순서로 이어진다.
  - 거절하거나 무시하고 다른 말을 하면, 그 영역은 10턴 동안 다시 권하지 않는다.
- **서명·클릭 직전 신호**("링크 눌러도 돼?")는 쉬는 중인 영역이라도 긴급 제안(⚠)으로 띄운다.
- **이미 피해가 난 정황**("링크 눌렀어")은 제안 없이 바로 D로 넘기고 112·1332 안내를 붙인다.
- **일상 메이트는 언제든 바꿀 수 있다.** 상단 "메이트 변경" → 지금 메이트가 인수인계 한마디 → 새 메이트가 첫 인사.
- **전문 영역 모아보기**에서 1탭으로 바로 들어갈 수 있다.
- **바톤터치:** 전문끼리 넘어간 뒤에는 원래 메이트로 돌아가는 칩이 뜬다 (예: A 전세대출 → D 계약서 검사 → A).

## 세션 유지

- 세션은 `backend/data/sessions.db`(SQLite)에 저장된다. 서버를 재시작해도 대화·과업 보드·제안·복귀 상태가 그대로 이어진다. 30일 동안 안 쓴 세션은 서버가 켜질 때 정리된다.
- 화면은 `session_id`만 브라우저 localStorage에 기억한다. 새로고침하면 `GET /api/sessions/{id}/messages`로 이전 대화를 다시 그린다 (저장된 건 마스킹된 텍스트뿐).
- '메이트 변경' 시트 아래 **대화 새로 시작하기**로 처음부터 시작할 수 있다.
- DB 파일은 `.gitignore`에 들어 있어 git에 올라가지 않는다.

## 입력 중(...) 표시

`POST /api/chat/stream`(SSE)이 아래 순서로 이벤트를 보내고, 화면은 `typing`을 받으면 그 캐릭터의 "입력 중 …" 말풍선을 띄운다.

```
session → typing(나가는 메이트) → bridge → typing(받는 메이트) → turn → done   # 전환이 있을 때
session → typing → turn → done                                                # 일반 대화
```

- `typing`은 LLM 호출 **직전**에 나가므로, 실제 Gemini를 붙이면 응답을 기다리는 동안 그대로 "입력 중"이 보인다.
- 지금처럼 목업 응답이 즉시 오는 경우에도 답변 길이에 비례해 최소 0.7~2.2초는 입력 중으로 보이게 했다 (`TYPING_*` 설정).

## 아키텍처 매핑 (표준 아키텍처 v1.1 기준)

| 계층 | 구현 위치 | 내용 |
|---|---|---|
| L1 채널·UI | `frontend/` | 일상 대화창 ↔ 전문 영역 모아보기, 진행 중 과업 보드, 입력 중 표시 (빌드 없는 확인용 화면) |
| L2 진입 통제·라우팅 | `backend/app/gateway/` | `quota.py` 한도, `pii.py` 개인정보 마스킹, `router.py` 분야·위험 판별 |
| L3 AI 오케스트레이션 | `backend/app/orchestration/`, `backend/app/llm/` | 제안·전환·바톤터치 판단, 전환 대사, 프롬프트, Gemini 구조화 출력(`MateTurn`) |
| L4 출력 가드레일 | `backend/app/guardrail/filters.py` | 규제 금칙어 교정, 순수 수다 금융 버튼 제거, 본인 확인 강제, 공식 이관 CTA |
| L5 메모리 | `backend/app/session.py` | 최근 10턴, 과업 보드, 케미, 제안 쿨다운, 복귀 스택 (SQLite 저장) |
| L6 코어 뱅킹 연동 | (예정) | 현재 실행 버튼은 목업 |

## 실행

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env        # GEMINI_API_KEY 입력 (비우면 목업 응답)
uvicorn app.main:app --reload --port 8000
```

- 화면: http://localhost:8000
- API 문서: http://localhost:8000/docs
- 테스트: `pytest -q`

## API

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/health` | 동작 엔진 (`demo` / `gemini:모델명`) |
| GET | `/api/characters` | 캐릭터·영역·대표 과업 |
| POST | `/api/chat` | 대화 한 턴 (한 번에 응답) |
| POST | `/api/chat/stream` | 대화 한 턴 (SSE, 입력 중 표시용) |
| GET | `/api/sessions/{id}/messages` | 새로고침 후 대화창 복원용 메시지 목록 |
| GET | `/api/sessions/{id}` | 현재 모드·메이트, 과업 보드, 복귀 스택 |
| POST | `/api/sessions/{id}/share` | 공유 보상 (맛보기 웹 대화 +2회) |

요청 필드:

| 필드 | 쓰임 |
|---|---|
| `message` | 사용자 발화 |
| `daily_mate` | 새 세션의 일상 메이트 |
| `accept_offer` / `decline_offer` | 직전 제안 카드 응답 |
| `target_character` | 모아보기 직행·바톤터치 복귀·일상 대화창 복귀 (`daily_mate`를 넣으면 일상으로) |
| `change_daily_mate` | 일상 메이트 변경. 어느 화면에서든 새 메이트가 맞이하는 일상 대화창으로 이동 (대화 기록·과업 보드·케미 유지) |

응답의 주요 필드: `mode`(daily/specialist), `handoff`(전환 정보와 나가는 메이트 대사), `turn`(말풍선·스티커·제안 칩·실행 카드·CTA), `offer`(제안 카드), `return_to`(복귀 대상).

## 폴더 구조

```text
backend/
├── app/
│   ├── main.py                 # FastAPI 라우트, SSE, 정적 화면 서빙
│   ├── config.py               # 환경변수 설정
│   ├── schemas.py              # 영역(Domain), MateTurn, 요청/응답
│   ├── session.py              # L5 세션 상태 + SQLite/메모리 저장소
│   ├── characters/
│   │   ├── registry.py         # YAML 로더, 조사(이/가·랑/이랑) 처리
│   │   └── data/*.yaml         # 캐릭터별 페르소나·영역·스티커·제안/전환 대사·대표 과업
│   ├── gateway/                # L2 pii / quota / router
│   ├── orchestration/          # L3 orchestrator / prompts
│   ├── llm/                    # gemini / demo(목업) 생성기
│   └── guardrail/              # L4 filters
└── tests/
frontend/
├── index.html, app.js, styles.css
└── assets/                     # 캐릭터 프로필·리액션 스티커 (경량화본)
```
