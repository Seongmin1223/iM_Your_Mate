# 06. 개인정보 보호 · L4 가드레일 · 공개 저장소 보안

## 개인정보 보호 (`gateway/pii.py`, `memory/notes.py`)

- **입력 마스킹:** 주민번호·계좌번호·카드번호·전화번호·이메일·상세주소는 LLM 전달 및 세션 저장 전 마스킹 토큰으로 치환됩니다.
- **물리적 분리 & 상한 저장:** 보이는 기억 노트는 대화 원문과 분리된 별도 목록에 추상화 1줄 특징만 보관합니다(기본 상한 `MEMORY_MAX_NOTES=12`, 케미 단계 확장 16·20, 개별/전체 삭제 지원).
- **소득·연봉·부채 비저장 (`c4ad3f4`):** 모델이 다른 `key`로 내보내도 `sanitize_draft()`에서 차단합니다. 소득은 `extract_income()`으로 해당 턴 Pre-fill과 일시 인수인계(`ephemeral=True`)에만 쓰고 저장하지 않습니다.

## L4 출력 가드레일 (`guardrail/filters.py`)

- **규제·금소법 통제:** 예상 한도 금액 확정 제거, 상품 가입 권유 완화, 계약 법적 효력 단정·대서·안심 유도 차단, 공식 이관 CTA 부여.
- **다크패턴 결정론 차단 6종 (`136acc3`):** `confirmshaming`, `fake_urgency`(FOMO), `parasocial`(연애·감정 의존), `loss_aversion`(미접속 감점/회수 협박), `sneak_bundle`(끼워팔기 기본선택), `gamified_financial_push`(대출/가입 포인트·가챠 약속).
- **오작동 방지:** 거부·부정 인용 문장은 치환하지 않도록 부정 전방탐색을 적용했습니다 (`0b39b38`).

## 로컬 설정 & API 키 보안 (`setup.py`, `access.py`)

- 기본 실행 주소 `127.0.0.1`, `/setup`·`/api/setup/*`는 loopback 직접 접속만 허용 (`X-Forwarded-For` / `X-Forwarded-Host` / 비로컬 `Host` 403 차단).
- Base URL SSRF 방지(`https://` 또는 로컬 `http://`만 허용), `.env` 개행 인젝션 차단, 끝 4자리 마스킹(`****abcd`), 브라우저 `localStorage` 키 미저장, 명시 체크(`persist=true`) 시에만 원자적 저장.
- `IM_PERK_ENABLED=false` 기본 비활성화(거래 실적과 AI 이용량 분리).
