<div align="center">

# iM your mate

**금융 AI 내부에서 이루어지는 업무 분류와 전문 상담 전환을 고객도 직관적으로 이해할 수 있도록 설계한 멀티에이전트 기반 금융 서비스 프로토타입**

[![Tests & Coverage](https://github.com/Seongmin1223/iM_Your_Mate/actions/workflows/test.yml/badge.svg?branch=feat/public-portfolio-upgrade)](https://github.com/Seongmin1223/iM_Your_Mate/actions/workflows/test.yml)
![Python](https://img.shields.io/badge/Python-3.10%20%7C%203.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)
![Coverage](https://img.shields.io/badge/Code%20Coverage-91%25-00b49c)

<p>
  <img src="frontend/assets/avatars/ttokdi.jpg" width="82" alt="똑디 선배 (A)" />
  <img src="frontend/assets/avatars/dandi.jpg" width="82" alt="단디 선배 (B)" />
  <img src="frontend/assets/avatars/woody.jpg" width="82" alt="우디 (C)" />
  <img src="frontend/assets/avatars/kkeokjeong.jpg" width="82" alt="iM꺽정 (D)" />
</p>

[시연 영상 보기](https://youtu.be/mtNbv88frhQ) ·
[빠른 실행](#-quick-start) ·
[아키텍처](docs/03-architecture.md) ·
[의사결정 기록 (ADR)](docs/decisions/ADR-001.md) ·
[평가셋 · 비교 하니스](evaluation/results/latest_offline.md) ·
[검증·개선 사례](docs/08-validation.md) ·
[구현 범위·한계](docs/09-limitations.md)

</div>

> **안내:** 고용노동부·대한상공회의소 주관 **미래내일 일경험 지원사업(프로젝트형)** 수행 결과물 기반의 시연용 프로토타입입니다. 실제 iM뱅크 상용 서비스가 아니며, 계좌·금리·한도는 모두 목업/예시치입니다. 실제 개인정보 대신 **가상 금융정보**를 입력해 주세요.

---

## ⚡ Quick Start (복잡한 설정 없이 바로 실행)

```text
① ZIP 다운로드 또는 git clone  →  ② 압축 해제  →  ③ OS별 실행 파일 클릭
→  ④ 데모 체험 또는 본인 API 키 1개 입력  →  ⑤ 브라우저 자동 실행
```

- **Windows (권장 검증 환경):** 최상단 `START_WINDOWS.bat` 더블 클릭
- **macOS:** `START_MAC.command` 실행 *(최초 1회 우클릭 → 열기)*
- **Linux:** `./start.sh` 실행
- **사전 필요:** Python `3.10+` (`backend/.venv` 생성·패키지 설치·포트 `8000~8010` 충돌 탐색·`.env` 보호 생성 자동 처리, 관리자 권한 불필요)

### 실행 모드 선택 (`/setup`, 로컬 `127.0.0.1` 전용)

최초 실행 시 키가 설정되어 있지 않으면 `http://127.0.0.1:<포트>/setup` 화면이 자동으로 열립니다.

| 모드 | 설명 | 비용 |
|---|---|---|
| **Demo** | API 키 없이 모든 주요 화면과 대표 시나리오 체험 | 없음 (오프라인 목업) |
| **Live** | `Google Gemini` / `Upstage Solar` / `BAZE Gateway` 키 1개로 실시간 LLM 상담 | 사용자 본인 API 계정 |
| **Developer** | 시연 패널(💡)에서 `개발자 모드` 토글 시 6단계 AI 처리 과정·토큰·지연시간 확인 | 기존 모드에 종속 |

- API 키는 브라우저 저장소에 남기지 않으며, `이 컴퓨터에 설정 저장`을 **명시 체크**한 경우에만 `backend/.env`에 원자적으로 저장됩니다.
- 프록시 경유(`X-Forwarded-For` 등) 및 비로컬 `Host` 요청은 `/setup`·`/api/setup/*`에서 `403`으로 차단됩니다.
- **종료 / 재실행:** 콘솔 창에서 `Ctrl+C`로 종료 후 같은 실행 파일을 다시 열면 기존 `.venv`를 그대로 재사용합니다.
- **문제 해결:** Python 미설치 오류 시 [python.org](https://www.python.org/downloads/)에서 `Add Python to PATH` 체크 후 설치하세요. 포트 `8000` 사용 중이면 자동으로 `8001~8010`을 선택합니다.

<details>
<summary><b>개발자용 터미널 수동 실행 / 외부 공유(ngrok) 보기</b></summary>

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- 화면: `http://127.0.0.1:8000` · 설정: `http://127.0.0.1:8000/setup` · API 문서: `http://127.0.0.1:8000/docs`
- 실연결 점검: `python -m app.check_llm` · 오프라인 테스트: `pytest -m "not live" --cov=app`
- 외부 공유(선택): `.env`에 `ACCESS_CODE=...` 설정 시 접속 코드 인증·`noindex` 헤더 적용 (`backend/app/gateway/access.py`).

</details>

---

## 📊 프로젝트 핵심 성과 (발표 당시 vs 최신 GitHub 버전)

| 항목 | 내용 |
|---|---|
| 참여 인원 | 4명 (`iM파인땡큐`) |
| 전문 상담 역할 | **4개** (A 똑디 · B 단디 · C 우디 · D iM꺽정) + 일상 메이트 |
| 금융 지식 카드 | **17장** (`credit` 4 · `spending` 4 · `asset` 4 · `security` 4 · `daily_money` 1) |
| Pre-fill 도구 | **10종** (`quick_transfer`, `money_request`, `moim_account`, `emergency_box_save`, `balance_fill`, `set_goal`, `oneshot_limit_check`, `jeonse_loan_apply`, `deposit_collateral_loan`, `fx_exchange`) |
| 발표 당시 기준선 (`0963f2d`) | 자동화 테스트 **145건 통과** · 라이브 레드팀 **23개 시나리오 수행** |
| 최신 브랜치 실측 (`feat/kkeokjeong-checklist-guardrail` · `b3b8f9e`) | 오프라인 pytest **`206 passed, 1 warning`** (22개 파일, `2026-12-28` 실측) · 코드 커버리지 **`91%`** (`4,002 stmts · 342 miss`) · 합성 평가 시나리오 **`14건 자동 검증 통과`** (이 중 **7건은 추가 사람 평가 필요**) |

*코드 커버리지는 AI 답변 정확도·사용자 만족도와 별개 지표입니다. macOS·Linux 실기기 런처 기동과 실 API 키 온라인 점검은 추가 검증이 필요합니다.*

---

## 🎯 문제 정의 & 핵심 기능

2030 고객은 대출·적금 해지·계약서·생활비 고민을 어디서부터 물어야 할지 막막하고, 상담 후 신청서에 같은 조건을 다시 입력하는 마찰이 큽니다. `iM your mate`는 **인앱 금융 AI + 역할 분업 + 결정론적 계산 + 실행 경계 분리**로 접근성·편의성·신뢰성을 함께 다룹니다.

- **전문 상담 전환 & 인수인계 요약:** 자동 강제 전환 대신 opt-in 제안 카드에서 이동 역할·이유·전달 조건(기억 노트 vs `이번 대화 · 저장 안 함`)을 **수정·제외**한 뒤 연결 (`aa6b326`)
- **AI 답변 근거 확인:** `[어떤 정보를 참고했나요?]` 접이식 패널로 참조 지식 카드·기준일·주의사항·반영 기억 조건·계산 근거 투명 공개 (`6943c25`)
- **AI 처리 과정 시각화 (Developer 모드):** 마스킹 결과·의도 분류·역할 배정·지식 검색·L4 검수·호출 수/토큰(미제공 시 `측정 불가`)/지연시간 표시 (`ff50c05`)
- **보이는 기억 노트 & 소득 비저장:** PII 방화벽·상한 저장(12~20)·개별 삭제 지원, 소득·연봉·부채는 장기 저장 차단 (`c4ad3f4`)
- **적금 해지 방어 비교표:** 세븐적금 중도해지 vs 예적금담보대출 수치를 결정론적 코드 계산식으로 산출하고 LLM은 설명만 담당 (`c4ad3f4`)
- **L4 다크패턴 차단 6종 & 부정 발화 가드:** `confirmshaming`, `fake_urgency`, `parasocial`, `loss_aversion`, `sneak_bundle`, `gamified_financial_push` 결정론 차단 (`136acc3`)
- **금융 의사결정 시뮬레이터 (`/simulator`):** 월세 vs 전세(9개 변수)·적금 해지 vs 예담대(기준표 vs 사용자 변경 가정값 구분, 비권유 고지) 결정론 계산 UI (`fc8c23b`)
- **평가셋 & 공정 비교 하니스 (`evaluation/`):** 12개 영역 합성 14개 시나리오 자동 러너(`b3b8f9e` 기준 `14건 자동 검증 통과`, 이 중 `7건은 추가 사람 평가 필요`) + 동일 LLM·지식·분류·도구 조건의 통합형(Mode A) vs 전문형(Mode B) 비교 환경(`9728afb`, 사용자 실험 미수행)
- **사전 정의 알림 템플릿 & 거절·중단 재제안 유예 (`backend/app/triggers/`):** 금융 알림은 LLM 자유 생성을 제한한 **사전 정의된 고정 템플릿 + 상황별 정보 치환**(상용화 시 상품·준법 부서 심의 필요)으로 동작하며, 적금 만기 알림 문구를 중립적으로 유지한다. 최초 구독 거절 및 `[그만 알려줘]` 중단 시 동일 알림 유형의 자동 재제안을 `TRIGGER_REOFFER_COOLDOWN_TURNS=6`(전문 메이트 전환 쿨다운 `OFFER_COOLDOWN_TURNS=10`과 별도 관리; 단일 대화·시연 맥락의 반복 권유를 막되 후속 상담 재확인을 허용하는 기본값이며 상용 단계에서는 일·주 단위 유예로 확장) 동안 유예한다. 유예 종료만으로 자동 구독·발송되지 않으며, `[나중에]`는 구독을 유지한 채 현재 진행만 보류(자동 재알림 미약속), 고객의 명시적 재구독 요청은 유예 중에도 허용한다 (`b3b8f9e`).
- **여정 보드 시연 상태 구분:** 확인 완료·추가 필요·다음 단계·`시연 상태(실제 은행 심사 미연동)` 배지 표시 (`ba7cf9f`)

| 시연 시나리오 | 흐름 |
|---|---|
| ① 청년 전세 이사 | 일상 메이트 → 똑디(전세대출) → 인수인계 요약 확인/수정 → iM꺽정(계약서·사기 방어) → 똑디 복귀 → 무방문전세 Pre-fill |
| ② 청년 적금 해지 방어 | 급전 고민 발화 → 우디 연결 → 계산 엔진 비교표 → 만기 D-7 알림 구독 → 💡 결정 순간 시뮬레이션 → 다음 목표 설정 |

---

## 🏗 시스템 아키텍처

```mermaid
flowchart LR
    U[사용자 입력] --> PII[L2 PII 마스킹]
    PII --> RT[L2 의도·위험 분류]
    RT --> SW{전환·제안 판단}
    SW --> RAG[L3 지식 카드 1~2장<br/>1-hop 연계 힌트]
    RAG --> CALC[결정론적 계산식<br/>적금 vs 예담대]
    CALC --> LLM[TurnGenerator<br/>BAZE / Solar / Gemini / Demo]
    LLM --> GR[L4 규제·다크패턴<br/>가드레일 & 숫자 보정]
    GR --> MEM[L5 기억 노트<br/>소득 비저장]
    MEM --> PF[L6 Pre-fill 초안<br/>10종 · 목업]
    PF --> OUT[SSE 응답<br/>근거 패널 · 옵트인 Trace]
```

상세 계층 설명은 [03-architecture.md](docs/03-architecture.md), `LLM_PROVIDER=auto` 우선순위는 `baze` → `solar` → `gemini` → `demo`입니다.

---

## ⚖ 구현 범위 · 목업 · 향후 검증

| 실제 구현 | 시연용 목업 / 미연동 | 향후 검증 필요 |
|---|---|---|
| 멀티 LLM 라우팅·폴백 & 로컬 `/setup` | 실제 은행 계좌·잔액·원장 | 실제 고객 사용성·전문성 인식 |
| 전문 A~D 제안·전환·복귀·인수인계 요약 | 실제 여신 심사·한도·금리 산출 | 금융 답변 정확도(전문가·사람 평가) |
| 지식 카드 17장 검색 & 근거 패널 | 공식 상품 약관·실시간 금리 API | 통합형 vs 전문형 비교 사용자 실험(P2) |
| 적금 vs 예담대 계산식 & Pre-fill 10종 | 실제 이체·본인인증·전자약정 | 실운영 지연·비용·macOS/Linux 실기기 기동 |

전체 목록 및 의도적 제외 항목은 [09-limitations.md](docs/09-limitations.md)를 참고하세요.

---

## 📚 문서 & 의사결정 기록 (ADR)

| 기술 문서 | 설계 의사결정 기록 (ADR) |
|---|---|
| [01. 프로젝트 개요](docs/01-project-overview.md) | [ADR-001. 인앱 금융 AI 우선 선택](docs/decisions/ADR-001.md) |
| [02. 서비스 설계](docs/02-service-design.md) | [ADR-002. 전문 역할형 멀티에이전트](docs/decisions/ADR-002.md) |
| [03. 시스템 아키텍처](docs/03-architecture.md) | [ADR-003. 4개 전문 영역 분리 기준](docs/decisions/ADR-003.md) |
| [04. 멀티에이전트 오케스트레이션](docs/04-multi-agent.md) | [ADR-004. 키워드 기반 Mini-RAG](docs/decisions/ADR-004.md) |
| [05. 금융 지식 팩 & Mini-RAG](docs/05-knowledge-rag.md) | [ADR-005. 실행 권한과 상담의 분리](docs/decisions/ADR-005.md) |
| [06. 개인정보 · L4 가드레일 · 보안](docs/06-privacy-guardrails.md) | [ADR-006. PII 마스킹 & 소득 비저장](docs/decisions/ADR-006.md) |
| [07. Pre-fill & 은행 경계](docs/07-prefill.md) | [ADR-007. 금융 가입과 보상 분리](docs/decisions/ADR-007.md) |
| [08. 검증 결과 & 문제 해결 사례](docs/08-validation.md) | [ADR-008. 계산 로직과 생성 분리](docs/decisions/ADR-008.md) |
| [09. 구현 범위 · 한계](docs/09-limitations.md) | [ADR-009. iM꺽정 판정 차단 · OCR 분리](docs/decisions/ADR-009.md) |
| [CHANGELOG](CHANGELOG.md) | [CONTRIBUTING](CONTRIBUTING.md) |

---

## 👥 팀원 및 기여 내역 (`iM파인땡큐`)

| 이름 | GitHub | 주요 담당 (작업 기록·커밋 기준) |
|---|---|---|
| 김병조 (팀장) | `yf560` | 금융·AI 산업·규제 조사, 역할 구조·분류 기준·아키텍처 고도화, 멀티 LLM·지식 팩·기억 노트·Pre-fill·L4 가드레일·원클릭 실행/CI/문서 고도화 |
| 하성민 | `Seongmin1223` | 이원 UX·프로토타입 설계 및 개발 (초기 FastAPI/앱 화면, 적금 해지 비교표·만기 알림, 소득 비저장, 접속 코드, 겨울 테마 홈, PWA) |
| 이태훈 · 박샛별 | — | 세부 과업 압축, BM 구체화, 서비스 기획 및 발표·시연 협업 |

---

## 📁 저장소 구조

```text
iM_Your_Mate/
├── START_WINDOWS.bat / START_MAC.command / start.sh   # OS별 원클릭 실행 진입점
├── scripts/bootstrap.py                               # 공통 환경 점검·.venv·포트 탐색·브라우저 오픈
├── .github/workflows/test.yml                         # 오프라인 pytest + 커버리지 CI (Python 3.10·3.12)
├── docs/                                              # 기술 문서 01~09 & decisions/ADR-001~009
├── evaluation/                                        # 합성 평가셋 14건 · Mode A/B 비교 하니스 · 실행 결과
├── CHANGELOG.md · CONTRIBUTING.md · README.md
├── backend/
│   ├── app/                                           # main, setup, simulator, config, gateway, orchestration, llm, knowledge, memory, prefill, products, triggers, guardrail, security_checklist, shop, journeys
│   └── tests/                                         # 오프라인 테스트 22개 파일 (206건 통과)
└── frontend/
    ├── index.html, app.js, styles.css, setup.html, simulator.html, manifest.webmanifest
    └── assets/                                        # 아바타·스티커·코스튬·마스코트·아이콘
```
