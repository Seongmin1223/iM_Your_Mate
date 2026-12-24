# CONTRIBUTING

## 1. 브랜치 & 커밋 원칙

- `main`은 검증이 끝난 기준선만 유지합니다.
- 기능·문서 변경은 별도 작업 브랜치에서 **작은 단위(구현 → 테스트 → 커밋 → 푸시 → CI 확인)**로 진행합니다.
- 커밋 메시지는 Conventional Commits(`feat:`, `fix:`, `docs:`, `ci:`, `test:`) 형식을 따릅니다.

## 2. 로컬 테스트 실행 (외부 API 키 불필요)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -m "not live" --cov=app --cov-report=term-missing
```

- 외부 유료 API가 필요한 테스트는 반드시 `@pytest.mark.live`로 표시해 기본 CI에서 제외합니다.
- 코드 커버리지와 AI 답변 정확도·사용성 지표는 별도로 기록합니다.

## 3. 보안 & 공개 범위 수칙

- `.env`, API 키, 실제 개인정보·계좌번호, `backend/data/*.db*`, 실행 로그는 절대 커밋하지 않습니다.
- 공개 저장소에는 내부 행정 서식·제3자 PDF·미승인 기업 내부 문서를 포함하지 않습니다.
- 확인되지 않은 공식 상품 URL, 실측하지 않은 성능·비용 수치, 수행하지 않은 의사결정을 문서에 임의로 작성하지 않습니다.

## 4. 설계 의사결정 기록 (ADR)

구조를 바꾸는 변경은 `docs/decisions/ADR-XXX-*.md` 형식으로 문제·검토 대안·선택·근거·비용·재검토 조건·관련 코드를 함께 남깁니다. 사후 정리한 항목은 `[사후 검토]`로 명시합니다.
