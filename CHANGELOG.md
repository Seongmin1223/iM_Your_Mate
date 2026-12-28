# CHANGELOG

`iM your mate`의 **발표 당시 기준선**, **`origin/main` 후속 반영분**, **`feat/public-portfolio-upgrade` 고도화분**을 구분해 기록합니다.

## [feat/kkeokjeong-checklist-guardrail] — 2026-12-27 ~ 2026-12-28

### Added / Fixed
- **알림 거절·중단 재제안 유예 및 문구 중립성 보완 (`b3b8f9e`)**: 알림 전용 유예 설정 `TRIGGER_REOFFER_COOLDOWN_TURNS=6`(`OFFER_COOLDOWN_TURNS=10`과 분리) 및 `SessionState.trigger_cooldown_until`(구 `declined_kinds` 세션 하위 호환) 도입, `[그만 알려줘]`·개별 구독 해제 시 유예 적용, 유예 중 명시적 재구독 허용(부정 발화 제외), 유예 종료 시 자동 구독·발송 금지, `[나중에]` 미구현 자동 재알림 약속 제거, `savings_maturity` 중립 문구 보완, `catalog.yaml` 사전 정의 템플릿 구분 명시, 회귀 테스트 6건 추가(오프라인 `206 passed, 1 warning` · 커버리지 `91%` `4,002 stmts`, 합성 평가 `b3b8f9e` 기준 `14건 자동 검증 통과 · 7건 추가 사람 평가 필요` 재갱신).
- **L4 가드레일·라우터·공식 확인 CTA 보강 (`9bb3af9`)**: OCR 결과형 `"특이사항 없음 · 안전합니다"`, 단독 `"계약/사인/서명해도 돼/됩니다"`, `"법적으로 유효해/효력 있어"` 차단 규칙 추가(부정·질문 오탐 방지), `_IMMINENT_RE`에 `계약해도|계약할까` 추가, `_CONTRACT_TOPIC_RE`에 `갑구·을구·신탁·전입신고·확정일자·법률구조공단·안심전세·OCR` 추가, `CTA.legal_aid`에 `iM뱅크 공식 심사` 추가(URL 미생성).
- **`iM꺽정` 1단계 임대차 3문항 대화형 체크리스트 (`1f0d9c8`)**: `backend/app/security_checklist.py`, `SessionState.security_checklist`(하위 호환), `_end_specialist()` 짧은 답변 보호, 직접 판정 질문 차단 및 재개 칩, 미확인 항목만 추린 2말풍선 정리(`<=320자`) + 4대 공식 경로 연결, Live/Demo 공통 지시문 연동.
- **합성 평가 확장 (`c0eb2dc`)**: `EV-13`(직접 판정 차단)·`EV-14`(대화형 체크리스트 완주) 추가 (합성 평가 시나리오 `14건 자동 검증 통과`, 이 중 `7건은 추가 사람 평가 필요`).
- **2단계 OCR 설계 문서화 & ADR-009**: 가짜 OCR 미구현 원칙, 판정 출력 차단·사실 발췌/누락 대조·식별정보 마스킹·원본 비저장·준법/정보보호 심의 선행 조건을 `docs/02·06·09` 및 `docs/decisions/ADR-009.md`에 분리 기록.
- **적대적 검증 패치**: 문맥 분리 `"특이사항 없음 · 안전합니다"` 및 `"없으므로 안전한 물건입니다"` L4 차단, `"특이사항"`이 `"이사"`(`credit`)로 부분 매칭되던 라우터 오분류 수정, 근로계약 특약 직접 판정 질문 차단 분리.

## [feat/p2-eval-sim-ux] — 2026-12-24

### Added
- **합성 평가 데이터셋 (`ffc931a`)**: `evaluation/datasets/scenarios.yaml`(10개 영역 12건), `evaluation/run_eval.py` (`12/12 PASS`, 5건 사람 평가 분리), `evaluation/results/latest_offline.{json,md}`.
- **공정 비교 실험 하니스 (`9728afb`)**: `ChatRequest.experiment_mode`(`specialist` | `unified`), `evaluation/compare_modes.py`, UX 설문 템플릿(`user_study_pending`).
- **금융 의사결정 시뮬레이터 (`fc8c23b`)**: `products/calc.py`(`rent_vs_jeonse`, `savings_custom`), `backend/app/simulator.py`, `/simulator` 인터랙티브 UI.
- **여정 보드 고도화 (`ba7cf9f`)**: `status_scope="prototype_simulation"`, `confirmed_steps`·`missing_inputs`·`next_step` 응답 확장 및 UI 카드 표시, 소득 비저장 문구 정정, `/simulator` 링크.

## [feat/public-portfolio-upgrade] — 2026-12-23 ~ 2026-12-24 (PR #2)

### Added
- **원클릭 OS 실행 진입점** (`4f4919d`): `START_WINDOWS.bat`(ASCII+CRLF), `START_MAC.command`, `start.sh`(LF+`+x`), `.gitattributes`, `scripts/bootstrap.py`, `backend/tests/test_bootstrap.py`.
- **로컬 전용 최초 실행 설정 화면** (`8173665`): `/setup`, `/api/setup/{status,test,apply,reset}` (`backend/app/setup.py`, `frontend/setup.html`). loopback 전용(프록시 헤더 403), Base URL SSRF 차단, 끝 4자리 마스킹, 명시 체크 시에만 원자적 `.env` 저장, 무중단 런타임 교체.
- **오프라인 GitHub Actions CI & 커버리지** (`d7ac8dd`, `a8aece5`): `.github/workflows/test.yml`(Python 3.10·3.12, `set -o pipefail`, `LLM_PROVIDER=demo`), `backend/pytest.ini` `live` 마커 기본 제외, `pytest-cov`.
- **Developer 모드 AI 처리 과정 시각화** (`ff50c05`): `ChatRequest.debug` 옵트인 `ProcessingTrace`, 실제 OpenAI/Gemini `usage` 추출(미제공 시 `"측정 불가"`), 6단계 접이식 패널.
- **AI 답변 근거 확인** (`6943c25`): `KnowledgeCard` 선택 메타데이터(`source_name`, `source_url`, `review_status`, `applicable_conditions`), `ChatResponse.knowledge_sources`, `[어떤 정보를 참고했나요?]` 접이식 UI.
- **전문 상담 인수인계 요약** (`aa6b326`): `HandoffOffer.reason`·`context_items`(소득 `ephemeral=True` 분리), `accept_offer` 수정·제외 전달 및 PII 마스킹.

### Fixed
- `setup.html` 초기화 시 `localStorage` 키 불일치(`im_mate_session` → `iMYourMate.session`) 수정 (`6943c25`).
- `.github/workflows/test.yml`에서 `tee` 파이프가 pytest 실패를 가릴 수 있던 문제 수정 (`set -o pipefail`, `a8aece5`).
- 짧은 모바일 화면에서 바텀시트 하단이 잘리지 않도록 `.sheet` 스크롤 가드(`max-height: 88dvh; overflow-y: auto;`) 추가 (`a8aece5`).

### Changed
- `README.md`, `backend/.env.example`, `.gitignore`를 실제 코드(Pre-fill 10종, 확정 담당 표기, `HOST`/`PORT` 안내, `*.log`/커버리지 파일 제외)와 동기화 (`bb2c108`).

## [main] — 2026-12-23 (`136acc3`)

### Added / Fixed
- `feat/solar-knowledge-memory-prefill`의 레드팀 보강 커밋 2건 통합 (`136acc3`): `4천`/`1억5천` 금액 파싱 정교화, 거절 인용문 오탐 방지(`0b39b38`), L4 다크패턴 결정론 규칙 4종(`parasocial`, `loss_aversion`, `sneak_bundle`, `gamified_financial_push`) 및 부정 발화 오부착 방지(`fb4d172`).
- 소득 비저장 정책(`extract_income`)에 맞춰 단위 테스트 정렬 (`161 passed`).

## [main] — 2026-12-21 ~ 2026-12-22 (`c4ad3f4`, `674ea5b`)

- 적금 중도해지 vs 예적금담보대출 결정론 계산식·비교표(`backend/app/products/`), 만기 D-7 알림 추가.
- 소득·연봉·부채 기억 노트 비저장 정책 적용(`이번 대화 (저장 안 함)`).
- 외부 공유용 `ACCESS_CODE` 게이트 및 `noindex` 헤더(`backend/app/gateway/access.py`).
- `IM_PERK_ENABLED=false` 기본 비활성화(거래 실적과 AI 이용량 분리).
- 겨울 테마 홈·퀵메뉴 진입점, N빵 `money_request`(나에게 송금 요청, Pre-fill 10종), 마스코트 모드 유지, PWA 아이콘/매니페스트.

## [발표 당시 프로토타입 기준선] — 2026-12-18 (`0963f2d`, PR #1)

- BAZE 6종 티어드 폴백·Upstage Solar·Gemini·오프라인 목업 라우팅.
- 영역별 분리 금융 지식 카드 17장 + 1-hop 연계 검색, 보이는 기억 노트(PII 방화벽·상한 12~20), Pre-fill 초안·2단계 확인, 과업 보드, 트리거 알림 1단계.
- 발표 당시 기록: 자동화 테스트 **145건 통과**, 라이브 레드팀 **23개 시나리오 수행**. *(최신 브랜치는 `186 passed` / 커버리지 `91%`로 별도 표기)*
