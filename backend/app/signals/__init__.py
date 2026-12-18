"""턴마다 한 번 사용자 발화를 읽어 신호(의도·위험 단서·숫자 슬롯·영역 점수)를 뽑는다.

라우터, 트리거(알림 제안), 비교표는 문장을 직접 읽지 않고 이 결과만 본다.
그래서 같은 단어를 두 기능이 다르게 해석하는 충돌이 생기지 않는다.
"""
from .extract import Signals, Slots, extract, has_cue

__all__ = ["Signals", "Slots", "extract", "has_cue"]
