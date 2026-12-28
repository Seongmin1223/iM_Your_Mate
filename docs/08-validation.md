# 08. 검증 결과 & 문제 해결 사례

## 1. 기준선별 검증 현황 (서로 다른 지표 분리 관리)

| 구분 | 범위 | 결과 | 비고 |
|---|---|---|---|
| 발표 당시 프로토타입 (`0963f2d`) | 자동화 테스트 / 라이브 레드팀 | **145건 통과** / **23개 시나리오 수행** | 당시 커밋 기준 수치 보존 |
| 최신 `feat/kkeokjeong-checklist-guardrail` (`b3b8f9e`, `2026-12-28` 로컬 실측) | 오프라인 pytest (22개 테스트 파일) | **`206 passed, 1 warning`** | `LLM_PROVIDER=demo`, 외부 유료 API 제외, Python `3.12.13` |
| 합성 평가 데이터셋 (`evaluation/` · `b3b8f9e`) | 12개 영역 14개 시나리오 (`run_eval.py`) | **`14건 자동 검증 통과`** (이 중 7건 추가 사람 평가 필요) | `2026-12-28T04:05:07Z` 재실행 · 자동 통과는 금융 전문성 보장 아님 |
| 코드 커버리지 (최신 로컬 실측 · `b3b8f9e`) | `backend/app/` (`4,002 stmts`) | **`91%`** (`342 miss`) | 핵심 안전·세션·트리거 모듈 `97~98%` · AI 답변 정확도·만족도와 별개 |
| GitHub Actions CI 구성 (`.github/workflows/test.yml`) | `ubuntu-latest` Python `3.10` · `3.12` | 오프라인 워크플로 구성(직전 CI 통과 기록: `ba7cf9f` 런 `51514690995` · `b3b8f9e` 원격 CI 미실행) | 로컬 `Python 3.12.13` 오프라인 실측 완료; 원격 푸시 후 CI 자동 검증 예정 |

*미실측: 실제 사용자 대상 상담 품질·사용성 평가, macOS/Linux 실기기 런처 기동, 실 API 키 온라인 `/api/setup/test`.*

## 2. 문제 해결 및 개선 사례 (커밋 연결)

| 문제 상황 | 원인 | 개선 방식 | 커밋 |
|---|---|---|---|
| `연봉 4천`, `보증금 1억5천` 파싱 오류 | `_INCOME_RE` 숫자 분기 우선순위 및 `_DEPOSIT_RE` 포맷 누락 | `\d\s*천` 분기 선배치 및 `_format_krw_man` 공통 적용 | `0b39b38` → `136acc3` |
| 다크패턴 거부 인용문 오탐 치환 | 부정 어미 예외 없는 단순 키워드 정규식 | 거부·부정 전방탐색(`(?!...)`) 추가 | `0b39b38` → `136acc3` |
| 소형 모델 탈옥 시 다크패턴·가챠 권유 | 프롬프트 지시만으로는 결정론적 차단 불가 | L4에 4종 규칙(`parasocial`·`loss_aversion`·`sneak_bundle`·`gamified_financial_push`) 추가 + 부정 가정문 Pre-fill 오부착 차단 | `fb4d172` → `136acc3` |
| `"그거 우디 담당아니야?"` 오소환 | 캐릭터명 포함 질문이 직접 호출로 분류됨 | 역할 질문 예외 분기 추가 | `82ab025` |
| `"엄마한테 만원 보내줘"` Pre-fill 누락 / N빵 오매핑 | 자연어 송금·정산 패턴 미포괄 | `infer_action_tool` 보강 및 `money_request`(나에게 송금 요청) 분리 | `3a375b7`, `674ea5b` |
| 소득·연봉의 장기 기억 저장 우려 | 기존 추출 규칙이 `profile.income_band` 저장 | 저장 차단 방화벽 + `extract_income()` 턴 내 일시 전달 분리 | `c4ad3f4`, `136acc3` |
| `pytest \| tee` CI 실패 마스킹 위험 | bash 기본값에서 파이프 종료코드가 `tee`(0)로 덮임 | 워크플로에 `set -o pipefail` 추가 | `a8aece5` |
| `/setup` 초기화 시 세션 키 불일치 | `setup.html`이 `im_mate_session`을 삭제 | 실제 앱 키 `iMYourMate.session`으로 일치 | `6943c25` |
| Windows `cmd.exe` 한글 배치 파싱 깨짐 | UTF-8 멀티바이트 + 괄호 블록 오프셋 충돌 | `START_WINDOWS.bat`을 순수 ASCII+CRLF+`goto` 평탄화+`PYTHONUTF8=1`로 변경 | `4f4919d` |
| OCR 결과형 `"특이사항 없음 · 안전합니다"` 및 단독 `"계약해도 돼"` L4 우회 | `false_reassurance`/`legal_verdict` 규칙 공백 및 `_CONTRACT_TOPIC_RE` 누락 | `특이사항 없음`·단독 안전 단정·`유효/효력` 단정 차단 규칙 추가(부정 인용 제외), `CTA.legal_aid`에 `iM뱅크 공식 심사` 추가 | `9bb3af9` |
| `iM꺽정` 체크리스트 짧은 답변 이탈 | `"아직 안 봤어"`·`"잘 몰라"` 등이 `SMALLTALK`로 분류돼 `_end_specialist()` 발동 | `security_checklist` 세션 상태 + `_end_specialist()` 보호 가드 + 임대차 3문항 엔진(2말풍선 요약 `<=320자`, `fraud_damage` 최우선) | `1f0d9c8` |
| 적대적 점검: 문맥 없는 `"특이사항 없음 · 안전합니다"`, `"특이사항"`→`이사`(`credit`) 오분류, 근로계약 특약 판정 질문 누락 | 단독 안전 단정 규칙이 문맥 필수였고, `KEYWORDS["이사"]`가 `"특이사항"`에 부분 매칭, `_NON_LEASE_RE`가 직접 판정 차단보다 먼저 실행됨 | `특이사항 없음` 문맥 비의존 차단 + `"없으므로/안전한 물건입니다"` 확장 + `KEYWORDS["특이사항"]` 선점 + 판정 차단 분리 + [ADR-009](decisions/ADR-009.md) 추가 | `447cdac` |
| 알림 거절 영구 차단 · 구독 중단 유예 부재 · 비중립 적금 만기 문구 | `declined_kinds` 영구 제외, `stop` 시 쿨다운 미적용, `later` 자동 재알림 약속, `savings_maturity` 일방적 칭찬 문구 | `TRIGGER_REOFFER_COOLDOWN_TURNS=6`(전환 10턴과 분리)·`trigger_cooldown_until`(구 세션 호환)·명시적 재구독·`later` 보류 안내·`savings_maturity` 중립 문구 + 회귀 테스트 6건 | `b3b8f9e` |
