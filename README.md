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
- 대화창 **↻ 새 대화**: 이전 대화를 남기고 구분선 이후만 AI가 참고하거나, 화면까지 깨끗하게 지울 수 있다. 일상 메이트·과업 보드·케미는 유지.
- '메이트 변경' 시트 아래 **처음부터 다시 시작**은 메이트 선택부터 완전히 새로 시작한다.
- DB 파일은 `.gitignore`에 들어 있어 git에 올라가지 않는다.

## 캐릭터 트리거 레이어 (1단계)

「대화 맥락 연동형 캐릭터 트리거 레이어 설계안」의 핵심 루프: **대화 내 구독 → 결정 순간 → 캐릭터 대화창 직행 → 1탭 행동**

- **① 대화 내 구독:** 대화에 여행·월세·신용점수·결혼식·회비 맥락이 나오면, 그 턴의 캐릭터가 "때 되면 알려줄까?" 카드를 붙인다. 사용자가 [응, 알려줘]를 눌러야만 구독이 생긴다. 거절한 종류는 다시 묻지 않는다.
- **② 결정 순간:** 시연에서는 홈 💡(또는 전체 > 🧪 시연용 상황 만들기)로 상황을 발생시킨다. **구독한 종류만** 알림이 간다.
- **③ 캐릭터 매핑:** 구독을 제안한 캐릭터가 알림을 보낸다.
- **⑤ 톤:** 좋은 소식은 수치를 숨기고, 위험 알림(잔액 부족)은 핵심 수치를 한 줄에 공개한다.
- **⑥ 대화창 직행:** 푸시 배너·홈 카드·🔔 알림함에서 누르면 그 캐릭터 대화창으로 바로 열리고 알림 문구가 첫 말풍선이 된다. [바로 진행]은 금액 등이 채워진 실행 카드, [나중에]는 무시 횟수 기록, [그만 알려줘]는 구독 해지.
- **기억 통제권:** 전체 > 내 메이트 알림에서 구독 끄기·전체 초기화.
- 시나리오·문구는 `backend/app/triggers/catalog.yaml` (캐릭터별 템플릿 + 슬롯). 1탭 행동(`action`)이 없는 종류는 로드 단계에서 거부된다.

## 비교표 카드 (상품 기준표 + 계산 엔진)

숫자가 필요한 순간에는 LLM 이 아니라 계산 엔진이 먼저 숫자를 만들고, 캐릭터는 그 결과를 말로만 옮긴다.

- `backend/app/products/catalog.yaml`: 팀 공통 상품 기준표(04-3). 대사·화면·발표 숫자는 모두 여기서 나온다.
- `backend/app/products/calc.py`: 단리·세전 기준의 결정론적 계산 (적금 중도해지 vs 예적금담보대출, 모임통장 우대금리)
- `backend/app/products/engine.py`: 대화에서 비교 순간을 감지해 비교표를 만들고, 답변에 계산과 다른 금액·금리가 있으면 계산값으로 바로잡는다.
- 선택지는 추천 표시 없이 나란히 보여주고, 세전 여부·우대 구간·심사 확정 같은 고지를 카드에 함께 붙인다.

| 상황 | 담당 | 비교표 |
|---|---|---|
| 적금 깰까 고민 | 우디 | 비상금박스·여유분 / 적금 중도해지 / 예적금담보대출(앱) |
| 모임·총무 통장 고르기 | 일상 메이트 누구나 | 기본 / 잔액 구간 우대 / 자동이체 멤버 우대 |
| 전월세 자금 마련 | 똑디 | 청년전용 버팀목 / 무방문전세(HF) / 무방문전세(SGI) |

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
| L2 진입 통제·라우팅 | `backend/app/gateway/`, `backend/app/signals/` | `quota.py` 한도, `pii.py` 개인정보 마스킹, `signals` 신호 추출, `router.py` 분야·위험 판별 |
| L3 AI 오케스트레이션 | `backend/app/orchestration/`, `backend/app/llm/` | 턴 파이프라인, 대화 상태 기계, 카드 정책, 전환 대사, 프롬프트, Gemini 구조화 출력(`MateTurn`) |
| L4 출력 가드레일 | `backend/app/guardrail/filters.py` | 규제 금칙어 교정, 본인 확인 강제, 공식 이관 버튼, 계산과 다른 숫자 교정 |
| L5 메모리 | `backend/app/session.py` | 최근 10턴, 과업 보드, 케미, 제안 쿨다운, 복귀 스택 (SQLite 저장) |
| L6 코어 뱅킹 연동 | (예정) | 현재 실행 버튼은 목업 |

### 한 턴의 흐름 (`orchestration/orchestrator.py`)

① 직전 제안 처리 → ② 마스킹·신호 추출·라우팅 → ③ 대화 상태 기계(전환) → ④ 연결 제안·비교표 계산
→ ⑤ 답변 생성 → ⑥ 가드레일 → ⑦ 카드 정책 → ⑧ 세션 저장

### 정의는 한 곳에만

| 무엇 | 파일 | 쓰는 곳 |
|---|---|---|
| 사용자 의도 (적금 해지 고민, 모임통장 고르기 …) | `signals/intents.yaml` | 알림 구독 제안, 비교표 |
| 영역 키워드 가중치 | `signals/domain_keywords.py` | 라우터 |
| 실행 카드·공식 이관 버튼 | `tools/registry.yaml` | 응답 검증, LLM 프롬프트·응답 스키마, 화면 라벨 |
| 상품 스펙·비교표 | `products/catalog.yaml` | 계산 엔진, 비교표 카드 |
| 알림 종류 | `triggers/catalog.yaml` | 트리거 레이어 |
| 대화 전환 규칙 | `orchestration/flow.py` (전이 표) | 일상 ↔ 전문 ↔ 바톤 복귀 |
| 카드 우선순위 | `orchestration/cards.py` | 말풍선 아래 카드 |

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
| POST | `/api/sessions/{id}/reset-context?clear=false` | 새 대화: AI 맥락만 끊기 (`clear=true`면 이전 대화 기록도 삭제). 메이트·과업 보드·케미 유지 |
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

응답의 주요 필드: `mode`(daily/specialist), `handoff`(전환 정보와 나가는 메이트 대사), `turn`(말풍선·스티커·제안 칩), `cards`(말풍선 아래 카드, 순서대로: `tool` 실행 · `link` 공식 이관 · `offer` 연결 제안 · `subscription` 알림 구독 제안 · `comparison` 비교표), `return_to`(복귀 대상).

## 폴더 구조

```text
backend/
├── app/
│   ├── main.py                 # FastAPI 라우트, SSE, 정적 화면 서빙
│   ├── config.py               # 환경변수 설정
│   ├── schemas.py              # 영역(Domain), MateTurn, 카드(Card), 요청/응답
│   ├── session.py              # L5 세션 상태(pydantic) + SQLite/메모리 저장소
│   ├── characters/             # 캐릭터 YAML 로더 + data/*.yaml
│   ├── signals/                # 신호 추출: intents.yaml, domain_keywords.py, extract.py
│   ├── gateway/                # L2 pii / quota / router
│   ├── orchestration/          # L3 orchestrator(파이프라인) / flow(상태 기계) / cards(카드 정책) / prompts
│   ├── llm/                    # gemini / demo(목업) 생성기
│   ├── guardrail/              # L4 filters
│   ├── tools/                  # 실행 카드·이관 버튼 레지스트리 (registry.yaml)
│   ├── products/               # 상품 기준표·계산 엔진·비교표
│   └── triggers/               # 알림 트리거 레이어
└── tests/
frontend/
├── index.html, app.js, styles.css
└── assets/                     # 캐릭터 프로필·리액션 스티커 (경량화본)
```
