# 05. 금융 지식 팩 & Mini-RAG

## 물리 분리 구조 (`backend/app/knowledge/`)

영역별 5개 YAML 파일에 총 **17장**의 지식 카드를 관리합니다.

| 파일 | 도메인 | 카드 수 |
|---|---|---|
| `credit.yaml` | `credit` (A) | 4장 |
| `spending.yaml` | `spending` (B) | 4장 |
| `asset.yaml` | `asset` (C) | 4장 |
| `security.yaml` | `security` (D) | 4장 |
| `daily_money.yaml` | `daily_money` | 1장 |

## 검색 & 1-hop 연계 (`retriever.py`)

- 도메인 일치 카드 중 발화 키워드(`+2.0`), 제목(`+1.5`), 기억 노트 키(`+1.2`), 기억 노트 텍스트(`+0.5`) 가중치로 **상위 1~2장**을 선택합니다.
- 순수 수다(`smalltalk`)에는 지식 카드를 붙이지 않고 금융 용어 질문(`term_explain`)일 때만 탐색합니다.
- `related_cards` 참조 무결성을 로드 시 자동 검증하며, 타 영역 연결 카드의 `handoff_note`를 1-hop 협업 힌트로 주입합니다.

## 답변 근거 확인 메타데이터 (`6943c25`)

`KnowledgeCard`는 다음 선택 메타데이터를 지원합니다.

- `source_name`, `source_url` (미확인 링크는 빈 값 유지 — UI에서 `https://`만 링크 렌더링)
- `as_of` (기준일)
- `review_status` (기본값 `internal_draft` = `"프로젝트 정리 기준 · 공식 약관 최종 확인 필요"`)
- `applicable_conditions`, `caution`

> **한계:** 키워드 기반 Mini-RAG이므로 약관 PDF 수백 건 규모로 확장 시 `retrieve_knowledge()` 내부를 임베딩 검색(Vector DB)으로 교체해야 합니다. 또한 지식 카드가 연결됐다고 해서 LLM 답변 전체의 공식 정확도가 보장되지는 않습니다.
