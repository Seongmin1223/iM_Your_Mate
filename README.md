**한국어** · [English](README.en.md)

# iM your mate · iM뱅크 인앱 AI 발전 방향 도출

![똑디 선배를 선택하고 전세대출 상담을 열어 사전 입력된 항목을 확인하는 화면](docs/showcase/flow-ko.png)

**잔액은 앱을 열면 바로 보이는데, 은행 AI는 언제 필요할까?**

“월세에서 전세로 옮겨도 될까?”라는 고민은 대출 메뉴를 찾는 것만으로 풀리지 않습니다. 매달 내는 월세와 대출 이자를 비교하고, 계약 전에 확인할 사항도 챙겨야 합니다.

iM뱅크 일경험 팀은 국내외 금융 AI 서비스 8개와 iM뱅크 앱의 이용 흐름을 비교했습니다. 조회·송금처럼 고객이 할 일을 이미 아는 경우에는 익숙한 버튼을 유지하고, 여러 조건을 따져야 할 때는 AI가 상담부터 신청 준비까지 이어서 돕는 방안을 제안했습니다.

웹 프로토타입에서는 고객이 동의한 상담 정보를 신청서 초안에 반영합니다. 고객은 내용을 확인하고 고칠 수 있고, 진행 화면에서 AI가 준비한 단계와 은행 심사 단계를 구분할 수 있습니다.

*2030 고객을 위한 팀 프로토타입입니다. 계좌·금리·한도는 예시이며 실제 대출 신청이나 심사가 이뤄지지 않습니다.*

## 메이트별 상담 범위

사용자가 고른 한 명이 평소 대화를 맡고, 전문 상담이 필요할 때 다른 메이트와의 연결을 제안합니다. 역할 구성은 팀의 2026년 12월 11일 분담 기획안을 따릅니다.

| 영역 | 담당 (가배치) | 범위 |
|---|---|---|
| A 대출·신용·주거자금 (`credit`) | 똑디 선배 | 전월세·신용대출, DSR·마통, 신용점수, 대환·금리인하, 청약 |
| B 소비·청년혜택·여행 (`spending`) | 단디 선배 | 카드·#마이태그, 청년 지원금, 월세 세액공제, 환전·여행자보험 |
| C 자산·저축·보험 (`asset`) | 우디 | 목표 적금, 중도해지 방어(예담대), 만기·IRP·ISA, 보유 보험, iM증권·iM라이프 연계 |
| D 계약 검증·사기 방어·보안 (`security`) | iM꺽정 | 임대차·근로 계약서 표준 대조, 의심 문자·링크, 안심 보안 프리셋 |
| 일상 메이트 (`smalltalk`, `daily_money`) | 사용자가 고른 1명 | 수다·공감, 금융 용어 통역, 축의금·회비·살까 말까·월말 잔액 |

영역 담당을 바꿀 때는 `backend/app/characters/data/*.yaml`의 `domains`·`area`만 고치면 된다.

## 시연 시나리오

| | 흐름 | 보여주는 것 |
|---|---|---|
| ① 청년 전세 이사 | 일상 메이트 → 똑디(전세대출 상담) → iM꺽정(계약서·사기 방어) → 똑디 복귀 → 무방문전세 Pre-fill | 전문 메이트 제안·바톤터치, 사기 신호 긴급 전환, 기억 노트 + 목 계좌로 채운 사전 입력 |
| ② 청년 적금 해지 방어 | "세븐적금 180만 원 모았는데 100만 원 2주 급해, 깰까?" → 우디 연결 → 비교표 → 만기 D-7 알림 구독 → 💡로 알림 발생 → 다음 목표 설정 | 계산 엔진 비교표(숫자는 모델이 아니라 기준표·계산식), 금액 없는 기억 노트, 결정 순간 알림 |

**홈 화면 진입점:** 상단 배너 자리는 기존 iM뱅크 게이미피케이션(아쿠아리움) 영역으로 남겨 두고, 메이트는 계좌 카드 안의 한마디와 우측 하단 버튼으로만 들어간다.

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

## 세션 유지 & 보이는 기억 노트 (L5)

- 세션은 `backend/data/sessions.db`(SQLite)에 저장된다. 서버를 재시작해도 대화·과업 보드·기억 노트·제안·복귀 상태가 그대로 이어진다. 30일 동안 안 쓴 세션은 서버가 켜질 때 정리된다.
- 화면은 `session_id`만 브라우저 localStorage에 기억한다. 새로고침하면 `GET /api/sessions/{id}/messages`로 이전 대화를 다시 그린다 (저장된 건 마스킹된 텍스트뿐).
- 대화창 **↻ 새 대화**: 이전 대화를 남기고 구분선 이후만 AI가 참고하거나, 화면까지 깨끗하게 지울 수 있다. 일상 메이트·과업 보드·기억 노트·케미는 유지.
- **보이는 기억 노트 (`backend/app/memory/notes.py`)**:
  - **물리적 단절:** 대화 원문(`history`)을 쌓지 않고, 별도 저장소(`memory_notes`)에 거주지역·월세·출금일·보증금·저축목표·여행·경조사 등 **추상화된 1줄 특징**만 보관한다.
  - **민감 금융정보 비저장:** 소득·연봉·부채는 기억하지 않는다. 그 대화 안에서만 Pre-fill에 쓰고(출처 `이번 대화 (저장 안 함)`), 모델이 다른 key로 내보내도 저장 단계에서 막는다.
  - **상한성 저장:** 최대 슬롯 상한(`MEMORY_MAX_NOTES=12`)을 두어 같은 `key`는 덮어쓰고, 초과 시 가장 오래된 항목부터 교체한다.
  - **PII 방화벽:** 주민번호·계좌번호·카드번호·전화번호·이메일·상세주소 또는 마스킹 토큰이 포함된 초안은 저장 단계에서 차단된다(`POST /api/sessions/{id}/memory`도 `422` 거절).
  - **개별 삭제 통제권:** 전문 영역 모아보기·전체 메뉴에서 `N / 12` 현황을 보고 항목별 개별 삭제(`DELETE .../memory/{note_id}`) 또는 전체 비우기가 가능하다.
- '메이트 변경' 시트 아래 **처음부터 다시 시작**은 메이트 선택부터 완전히 새로 시작한다.
- DB 파일은 `.gitignore`에 들어 있어 git에 올라가지 않는다.

## 핵심 시나리오 금융 지식 팩 (영역별 분리 · 연계 그래프 Mini-RAG)

- `backend/app/knowledge/data/` 아래에 영역별 5개 파일(`credit.yaml`, `spending.yaml`, `asset.yaml`, `security.yaml`, `daily_money.yaml`)로 물리 분리해 17개 검증 기준 카드(2025~2026 기준)를 관리한다.
- 각 카드는 `related_cards`·`memory_keys`·`handoff_note`로 상호 연결되어 있으며, 로드 시 끊긴 링크를 자동 검증한다.
  - 예: `credit_jeonse_roadmap`(A 전세대출) ↔ `security_lease_contract`(D 계약서·등기부), `spending_youth_rent_subsidy`(B 청년월세) ↔ `credit_housing_subscription`(A 청년 청약통장), `spending_fx_travel_dcc`(B 해외여행) ↔ `security_im_preset`(D 해외결제 차단).
- 매 턴 `retriever.py`가 현재 도메인·발화·기억노트 키를 매칭해 핵심 카드 **1~2장**을 고르고, 타 영역으로 연결된 카드의 1-hop 협업 힌트(`타 영역 연계 참고`)를 함께 프롬프트에 주입한다. 순수 수다(`smalltalk`)에는 붙이지 않고 금융 용어 질문(`term_explain`)일 때만 근거 카드를 찾는다.
- 추후 수백 건의 상품 약관 PDF로 확장할 때는 `retrieve_knowledge()` 내부만 임베딩 검색(예: BAZE `gemini-embedding-2` + Vector DB)으로 교체하면 된다.

## 적금 해지 방어 비교표 (`backend/app/products/`)

- `catalog.yaml`: 팀 공통 상품 기준표 (세븐적금 금리·중도해지이율, 예적금담보대출 LTV·가산금리, 기준일).
- `calc.py`: 단리 계산 (만기 이자·중도해지 이자·담보대출 이자). `compare.py`: 대화에서 잔액·필요 금액·기간을 읽어 비교표를 만든다.
- 모델에는 계산 결과 문장만 넘기고, 답변에 계산과 다른 금액·금리가 있으면 계산값 문장으로 바꾼다.
- 선택지는 추천 표시 없이 나란히 두고, 세전·심사 확정·예시치 고지를 붙인다. 만기 D-7 알림 문구의 숫자도 같은 계산값과 맞는지 테스트로 확인한다.

## 일일 메이트 에너지 · iM 주거래 우대 · 꾸미기 상점

- 고객 화면에는 '토큰' 같은 기술 용어를 노출하지 않고 **'오늘 메이트 에너지'(여유 / 보통 / 거의 다 썼어요 / 과업 마무리 보장 중)** 게이지로 표현한다.
- 내부 가중치 기준 기본 **하루 `800`(과업 약 7~8건)**이며 KST 자정마다 자동 충전된다 (`backend/app/gateway/quota.py`).
  - 긴급 사기 대응·전환 인사 `0` / 일상 수다 `10` / 용어 통역·전문 제안·알림 실행 `15` / 생활 금융 `25~40` / 전문 과업 첫 상담 `45~60` / **과업 진행 중 후속 턴 `20~30`씩 점진 차감** / 사전 입력 실행 확인 `+10`
- **과업 진행 중 무중단 보장:** 전문 상담 진행 중(`mode=specialist`), 제안 응답, 알림 마무리, 사기 피해 긴급 대응 중에는 에너지가 0이 되어도 끊지 않고(`task_grace=true`) 과업을 끝까지 마칠 수 있다.
- **iM 주거래 우대 (`IM_PERK_ENABLED`, 기본 꺼짐):** 은행 거래 실적과 AI 이용량을 묶으면 거래 유도로 읽힐 수 있어 기본은 끈다. 켜면 `POST /api/sessions/{id}/perk/toggle`로 에너지 2배를 시연할 수 있다.
- **메이트 꾸미기 상점 (`backend/app/shop.py`, 혜택 탭):** 현금 충전·환전·외부 결제가 불가능한 비금전 리워드 **민트 잎(🌿)**(대화 케미·금융 학습·친구 초대 `+100잎`으로 적립, 금융상품 가입·이체 실행에는 미적립)으로 **채팅방 테마 3종(실제 배경·말풍선 즉시 반영), 캐릭터 코스튬 배지 2종(친구 초대 한정 포함), 커피 에너지 회복**을 정가 확정 교환·착용할 수 있다.
- **호감도(케미) 4단계 말투·성격 진화 (`data/*.yaml` `chemi_stages`):** `Lv.1 첫 만남(0~19)` → `Lv.2 편한 사이(20~49)` → `Lv.3 찐친 메이트(50~79 · 기억 노트 16칸 확장)` → `Lv.4 단골 파트너(80~100 · 기억 노트 20칸 확장)`에 따라 캐릭터별 고유 성격에 맞춘 말투·친밀도가 프롬프트에 반영된다(연애·의존 유도 금지 가드레일 포함).

## 사전 입력(Pre-fill) 흐름 (L6 목 데이터 + 기억 노트)

- 자금 이동·한도조회·설정이 필요한 7개 도구(`quick_transfer`, `moim_account`, `emergency_box_save`, `balance_fill`, `set_goal`, `oneshot_limit_check`, `fx_exchange`)와 `원샷 한도조회` CTA에 `backend/app/prefill/engine.py`가 사전 입력 초안을 채운다.
- **우선순위 결합:** `알림 조건(trigger_slot)` → `기억 노트(memory_note)` / `대화 맥락(chat_context)` → `iM계좌 목 데이터(mock_bank, 홈 화면 데모 계좌와 동기화)` 순으로 필드를 채우고, 각 항목에 출처 배지를 표시한다.
- 사용자가 **[사전 입력 확인]** 또는 **[원샷 한도조회 열기]**를 누르면 모든 필드를 직접 수정·검토할 수 있는 2단계 확인 바텀시트(`#prefill-sheet`)가 열린 뒤 실행 확인으로 이어진다.

## 캐릭터 트리거 레이어 (1단계)

「대화 맥락 연동형 캐릭터 트리거 레이어 설계안」의 핵심 루프: **대화 내 구독 → 결정 순간 → 캐릭터 대화창 직행 → 1탭 행동**

- **① 대화 내 구독:** 대화에 여행·월세·신용점수·결혼식·회비 맥락이 나오면, 그 턴의 캐릭터가 "때 되면 알려줄까?" 카드를 붙인다. 사용자가 [응, 알려줘]를 눌러야만 구독이 생긴다. 거절한 종류는 다시 묻지 않는다.
- **② 결정 순간:** 시연에서는 홈 💡(또는 전체 > 🧪 시연용 상황 만들기)로 상황을 발생시킨다. **구독한 종류만** 알림이 간다.
- **③ 캐릭터 매핑:** 구독을 제안한 캐릭터가 알림을 보낸다.
- **⑤ 톤:** 좋은 소식은 수치를 숨기고, 위험 알림(잔액 부족)은 핵심 수치를 한 줄에 공개한다.
- **⑥ 대화창 직행:** 푸시 배너·홈 카드·🔔 알림함에서 누르면 그 캐릭터 대화창으로 바로 열리고 알림 문구가 첫 말풍선이 된다. [바로 진행]은 알림 슬롯·기억 노트·목 계좌가 채워진 Pre-fill 실행 카드, [나중에]는 무시 횟수 기록, [그만 알려줘]는 구독 해지.
- **기억 통제권:** 전체 > 내 메이트 알림에서 구독 끄기·전체 초기화.
- 시나리오·문구는 `backend/app/triggers/catalog.yaml` (캐릭터별 템플릿 + 슬롯). 1탭 행동(`action`)이 없는 종류는 로드 단계에서 거부된다.

## LLM 연결 (BAZE Gateway / Upstage Solar / Gemini / 목업)

- `TurnGenerator` 인터페이스(`backend/app/llm/base.py`)로 프로바이더를 분리했다. `LLM_PROVIDER=auto` 기준 우선순위는 **`BAZE_API_KEY` → `baze` > `UPSTAGE_API_KEY` → `solar` > `GEMINI_API_KEY` → `gemini` > `demo`(오프라인 목업)** 이다.
- **BAZE API Gateway (`backend/app/llm/baze.py`)**:
  - 하나의 `BAZE_API_KEY`로 **티어드 라우팅 + 우선순위 폴백**을 동시 수행한다:
    - **Tier 1 (`BAZE_LIGHT_MODELS`)**: 분류·순수 일상 수다·짧은 전환 대사 → 현재 기본값은 Tier 2와 **동일 6종 체인**(`gemini-4-hydrogen` → `gemini-4-neon` → `gpt-6-luna` → `gpt-6.1-terra` → `gpt-6-sol` → `gpt-6.1-sol`)을 연결해 품질을 통일하며, 경량 분리 운영 시 `BAZE_LIGHT_MODELS`만 교체하면 즉시 전환된다(전부 실패 시 Tier 2로 자동 폴백).
    - **Tier 2 (`BAZE_MODELS`)**: A~D 전문 상담·지식팩 분석·생활 금융·사기/위험 대응 → `gemini-4-hydrogen` → `gemini-4-neon` → `gpt-6-luna` → `gpt-6.1-terra` → `gpt-6-sol` → `gpt-6.1-sol`
  - 403/404/429/5xx·타임아웃·파싱 실패 시 다음 우선순위 모델로 자동 페일오버하고, 401(인증 실패)은 즉시 중단한다.
  - BAZE 게이트웨이 규격에 맞춰 Gemini 4 / GPT-6 계열은 `temperature`를 생략하고, 추론 토큰 예산을 고려해 `max_tokens`(4096~8192)와 `reasoning_effort=low`를 적용한다.
- **Upstage Solar (`backend/app/llm/solar.py`)**:
  - OpenAI 호환 REST(`https://api.upstage.ai/v1/chat/completions`)를 추가 SDK 없이 `httpx`로 직접 호출한다.
  - `response_format`의 `json_schema`(Structured Outputs)로 `MateTurn`·`BridgeLine`·분류 결과를 강제하며, 구버전 모델·프록시가 `json_schema`나 `reasoning_effort`를 거부(HTTP 400)하면 `json_object` 모드로 자동 1회 폴백한다.
  - 일상 잡담·분류는 `minimal`, 전문 상담·제안·전환에만 설정된 `SOLAR_REASONING_EFFORT`(기본 `low`)를 쓴다.
  - 전환 턴 지연을 줄이려면 `.env`에서 `CLASSIFY_MODE=fallback`, `BRIDGE_MODE=template` 조합을 권장한다.
- **Gemini (`backend/app/llm/gemini.py`)**:
  - 기본 모델은 `gemini-4-hydrogen`이다. Gemini 4.x 제약에 맞춰 `temperature`를 생략하고, `minimal` 사고 수준은 자동으로 `low`로 보정하며(`HTTP 400` 방지) 사고 토큰을 감안해 `maxOutputTokens` 여유(+1024)를 자동 확보한다.
- **연결 점검:** `backend` 폴더에서 `python -m app.check_llm`으로 분류·단건·10턴 누적 응답과 지연시간을 점검할 수 있다.

## 입력 중(...) 표시

`POST /api/chat/stream`(SSE)이 아래 순서로 이벤트를 보내고, 화면은 `typing`을 받으면 그 캐릭터의 "입력 중 …" 말풍선을 띄운다.

```
session → typing(나가는 메이트) → bridge → typing(받는 메이트) → turn → done   # 전환이 있을 때
session → typing → turn → done                                                # 일반 대화
```

- `typing`은 LLM 호출 **직전**에 나가므로, 실제 Solar/Gemini를 붙이면 응답을 기다리는 동안 그대로 "입력 중"이 보인다.
- 목업 응답이 즉시 오는 경우에도 답변 길이에 비례해 최소 0.7~2.2초는 입력 중으로 보이게 했다 (`TYPING_*` 설정).

## 아키텍처 매핑 (표준 아키텍처 v1.1 기준)

| 계층 | 구현 위치 | 내용 |
|---|---|---|
| L1 채널·UI | `frontend/` | 일상 대화창 ↔ 전문 영역 모아보기, 보이는 기억 노트, 과업 보드, Pre-fill 확인 시트, 입력 중 표시 |
| L2 진입 통제·라우팅 | `backend/app/gateway/` | `quota.py` 한도, `pii.py` 개인정보 마스킹, `router.py` 분야·위험 판별 |
| L3 AI 오케스트레이션 | `backend/app/orchestration/`, `backend/app/llm/`, `backend/app/knowledge/` | 제안·전환·바톤터치 판단, 검증 금융 지식 팩(Mini-RAG) 주입, Solar·Gemini 구조화 출력(`MateTurn`) |
| L4 출력 가드레일 | `backend/app/guardrail/filters.py` | 규제 금칙어 교정, 순수 수다 금융 버튼 제거, 본인 확인 강제, 공식 이관 CTA |
| L5 메모리 | `backend/app/session.py`, `backend/app/memory/` | 최근 10턴, 보이는 기억 노트(상한 12·PII 차단·개별 삭제), 과업 보드, 케미, 쿨다운, 복귀 스택 (SQLite) |
| L6 코어 뱅킹 연동 | `backend/app/prefill/` | 목 계좌 스냅샷 + 기억 노트 기반 Pre-fill 초안 생성 (실제 원장 실행은 2단계 확인 목업) |

## 실행

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env        # BAZE_API_KEY (또는 UPSTAGE_API_KEY / GEMINI_API_KEY) 입력 · 비우면 목업 응답
uvicorn app.main:app --reload --port 8000
```

- 화면: http://localhost:8000
- API 문서: http://localhost:8000/docs
- LLM 연결 점검: `python -m app.check_llm`
- 테스트: `pytest -q`

### 외부 공유 (ngrok)

- `.env`에 `ACCESS_CODE=...`를 넣으면 화면·API 모두 접속 코드를 입력한 브라우저만 쓸 수 있다 (14일 쿠키, 코드를 바꾸면 기존 쿠키 무효). `/api/health`, 아이콘, manifest만 열려 있고 모든 응답에 `noindex`가 붙는다.
- `ngrok http --url=<고정 도메인> 8000`. 링크와 코드는 따로 전달하고, 안 쓸 때는 ngrok을 끈다.
- 휴대폰에서 "홈 화면에 추가"하면 앱 아이콘으로 열린다 (`frontend/manifest.webmanifest`).

## API

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/health` | 동작 엔진 (`demo` / `baze:모델명` / `solar:모델명` / `gemini:모델명`) |
| GET | `/api/characters` | 캐릭터·영역·대표 과업 |
| POST | `/api/chat` | 대화 한 턴 (한 번에 응답) |
| POST | `/api/chat/stream` | 대화 한 턴 (SSE, 입력 중 표시용) |
| GET | `/api/sessions/{id}` | 현재 모드·메이트, 과업 보드, 기억 노트, 복귀 스택 |
| GET | `/api/sessions/{id}/messages` | 새로고침 후 대화창 복원용 메시지 목록 |
| POST | `/api/sessions/{id}/reset-context?clear=false` | 새 대화: AI 맥락만 끊기 (`clear=true`면 이전 대화 기록도 삭제). 메이트·과업 보드·기억 노트·케미 유지 |
| GET / POST | `/api/sessions/{id}/memory` | 보이는 기억 노트 조회 / 수동 추가(PII 포함 시 422) |
| DELETE | `/api/sessions/{id}/memory/{note_id}` | 기억 노트 항목 개별 삭제 (`DELETE .../memory`는 전체 비우기) |
| GET | `/api/sessions/{id}/prefill/{tool_name}` | 목 계좌 + 기억 노트 기반 Pre-fill 초안 조회 |
| GET / POST / DELETE | `/api/sessions/{id}/subscriptions` | 트리거 알림 구독 조회·수락(`/accept`)·거절(`/decline`)·해지 |
| GET / POST | `/api/sessions/{id}/notifications` | 발생한 알림 조회·열기(`/{nid}/open`) 및 시연 상황 발생(`/simulate/{event_id}`) |
| GET / POST | `/api/sessions/{id}/shop` | 메이트 꾸미기 상점 조회 · 아이템 구매/착용(`/{item_id}`) · iM 주거래 우대 토글(`/perk/toggle`) |
| POST | `/api/sessions/{id}/share` | 친구 초대 보상 (`+100잎` · 한정 코스튬 해금 · 에너지 보너스) |

요청 필드(`/api/chat`, `/api/chat/stream`):

| 필드 | 쓰임 |
|---|---|
| `message` | 사용자 발화 |
| `daily_mate` | 새 세션의 일상 메이트 |
| `accept_offer` / `decline_offer` | 직전 제안 카드 응답 |
| `target_character` | 모아보기 직행·바톤터치 복귀·일상 대화창 복귀 (`daily_mate`를 넣으면 일상으로) |
| `change_daily_mate` | 일상 메이트 변경. 어느 화면에서든 새 메이트가 맞이하는 일상 대화창으로 이동 (대화 기록·과업 보드·기억 노트·케미 유지) |
| `notification_id` / `notification_action` | 알림 대화창 1탭 행동 (`proceed` / `later` / `stop`) |

응답의 주요 필드: `mode`(daily/specialist), `handoff`(전환 정보와 나가는 메이트 대사), `turn`(말풍선·스티커·제안 칩·Pre-fill 포함 실행 카드·CTA), `offer`(제안 카드), `return_to`(복귀 대상), `memory_saved`(이번 턴에 저장된 기억 노트), `knowledge_refs`(참조한 검증 금융 지식 카드 ID).

## 폴더 구조

```text
backend/
├── app/
│   ├── main.py                 # FastAPI 라우트, SSE, 정적 화면 서빙
│   ├── config.py               # 환경변수 설정 (Solar / Gemini / 메모리 상한)
│   ├── check_llm.py            # Solar / Gemini 실연결 점검 스크립트
│   ├── schemas.py              # 영역(Domain), MateTurn, MemoryNote, Prefill, 요청/응답
│   ├── session.py              # L5 세션 상태 + SQLite/메모리 저장소
│   ├── shop.py                 # 메이트 꾸미기 상점 카탈로그·민트 잎(비금전 목업)
│   ├── characters/
│   │   ├── registry.py         # YAML 로더, 조사(이/가·랑/이랑) 처리
│   │   └── data/*.yaml         # 캐릭터별 페르소나·영역·스티커·제안/전환 대사·대표 과업
│   ├── gateway/                # L2 pii / quota / router / access(접속 코드)
│   ├── knowledge/              # 영역별 분리 금융 지식 팩(data/*.yaml) & 연계 그래프 검색기
│   ├── memory/                 # L5 보이는 기억 노트 (상한 저장·추상화 추출·PII 방화벽)
│   ├── prefill/                # L6 목 계좌 스냅샷 + 기억 노트 기반 Pre-fill 엔진
│   ├── products/               # 상품 기준표·계산식·비교표 (적금 해지 방어)
│   ├── orchestration/          # L3 orchestrator / prompts
│   ├── llm/                    # baze(게이트웨이 폴백) / solar / gemini / demo(목업) 생성기
│   ├── triggers/               # 캐릭터 트리거 레이어 (catalog.yaml / engine.py)
│   └── guardrail/              # L4 filters
└── tests/                      # 단위·통합 테스트 (155건)
frontend/
├── index.html, app.js, styles.css, manifest.webmanifest, favicon.ico
└── assets/                     # 캐릭터 프로필·리액션 스티커 (경량화본)
```
