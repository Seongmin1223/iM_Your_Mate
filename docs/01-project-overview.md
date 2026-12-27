# 01. 프로젝트 개요

> **고지:** 고용노동부·대한상공회의소 주관 미래내일 일경험 지원사업(프로젝트형) 수행 결과물 기반의 시연용 프로토타입입니다. 실제 iM뱅크 상용 서비스가 아니며, 계좌·금리·한도는 모두 목업/예시치입니다.

## 한 문장 정의

금융 AI 내부에서 이루어지는 업무 분류와 전문 상담 전환을 고객도 직관적으로 이해할 수 있도록 설계한 **멀티에이전트 기반 인앱 금융 서비스 프로토타입**입니다.

## 해결하려는 문제

- **상담 접근성:** 2030 고객은 일상 속 돈 고민(월세·N빵·적금 해지·계약서)을 어디서부터 물어야 할지 막막해합니다.
- **신청 편의성:** 상담에서 파악한 조건을 다시 신청서에 입력해야 하는 마찰이 큽니다.
- **관계 지속성 & 신뢰:** 단일 챗봇의 무분별한 권유나 불투명한 답변 대신, 필요할 때만 전문 역할로 연결하고 **전달 정보·근거·계산식·실행 경계**를 눈으로 확인할 수 있어야 합니다.

## 핵심 차별점

| 구분 | 구현 내용 | 코드 위치 |
|---|---|---|
| 전문 역할 분업 | 일상 메이트(선택 1명) + 전문 A~D(똑디·단디·우디·iM꺽정), opt-in 제안·바톤터치·복귀 | `backend/app/characters/`, `backend/app/orchestration/orchestrator.py` |
| 결정론적 계산 분리 | 적금 중도해지 vs 예적금담보대출 · 월세 vs 전세 숫자를 코드 계산식으로 산출하고 LLM은 설명만 담당 | `backend/app/products/`, `backend/app/simulator.py` |
| 계약 안전 통제 (`iM꺽정`) | 임대차 3문항 대화형 공적 체크리스트, 안전·법률 효력 판정 차단, OCR 무해 단정 L4 방어 ([ADR-009](decisions/ADR-009.md)) | `backend/app/security_checklist.py`, `backend/app/guardrail/filters.py` |
| 보이는 기억 노트 & 소득 비저장 | PII 방화벽·상한 저장·개별 삭제 통제권, 소득·연봉·부채는 턴 내 일시 전달만 허용 | `backend/app/memory/notes.py` |
| Pre-fill & 2단계 확인 | 10종 도구 초안 자동 채움 후 고객 직접 수정·확인, 실제 은행 원장은 목업 분리 | `backend/app/prefill/engine.py` |
| 검증 가능성 | Developer 모드 Trace(`debug=true`), 답변 근거 패널, 인수인계 요약 수정, 합성 평가셋(`14/14 PASS`)·Mode A/B 비교 하니스, 오프라인 CI | `backend/app/schemas.py`, `evaluation/`, `.github/workflows/test.yml` |
