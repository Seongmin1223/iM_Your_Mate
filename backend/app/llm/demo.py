"""API 키 없이 돌아가는 목업 생성기. 발표·오프라인 시연과 테스트에 쓴다.

라우팅·제안·전환은 오케스트레이터가 이미 정했으므로, 여기서는 '선택된 캐릭터가 무슨 말을 할지'만 고른다.
금액은 실제 계좌 데이터가 아닌 시연용 예시다.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..characters.registry import Character, fill_names, split_narration
from ..schemas import SPECIALIST_DOMAINS, BridgeLine, Domain, MateTurn, ToolCall
from .base import TurnContext


@dataclass(frozen=True)
class Canned:
    keywords: tuple[str, ...]
    turn: MateTurn


def _t(narr: str, sticker: str, bubble: str, replies: list[str], **kw) -> MateTurn:
    return MateTurn(action_narration=narr, sticker_id=sticker, reply_bubbles=[bubble],
                    suggested_replies=replies, **kw)


# ---------- 전문 영역 (A~D) ----------

SPECIALIST: dict[str, list[Canned]] = {
    "ttokdi": [
        Canned(("전세대출", "전세자금", "무방문", "버팀목", "이사"), _t(
            "비교표를 착착 띄우며", "ttokdi_think",
            "전세대출은 두 갈래로 비교해 봐야 해. 요건이 맞으면 최저금리인 청년 버팀목 기금(기금e든든 신청 + 지점 방문)을 먼저 확인하고, "
            "비대면으로 빠르게 끝내고 싶다면 iM 무방문전세대출(HF·SGI)을 비교해 봐! 아래 사전 입력 초안에서 원하는 경로를 직접 고를 수 있어.",
            ["버팀목 자격 조건 알려줘", "계약서 특약도 같이 봐줄래?", "원샷한도조회 먼저 해볼래"],
            tool_call=ToolCall(name="jeonse_loan_apply", summary="iM 무방문전세대출 사전 입력 초안 (상품 경로 선택·수정 가능)"),
            checklist_add="청년 버팀목(기금) vs iM 무방문전세대출 금리·절차 비교", chemi_delta=1)),
        Canned(("마통", "마이너스", "dsr", "할부"), _t(
            "검지를 척 세우며 단호하게 핵심을 짚는다", "ttokdi_strict",
            "맞아! 안 쓰고 0원으로 비워 둔 마이너스통장도 '약정 한도 전체'가 부채로 잡혀서 한도가 확 줄어 보일 수 있어. "
            "심사 전에 안 쓰는 마통 정리부터 체크하자. 진짜 한도와 금리는 공식 원샷한도조회에서 확인해야 해!",
            ["마통 정리는 어떻게 해?", "할부도 DSR에 들어가?", "원샷한도조회 해볼래"],
            checklist_add="안 쓰는 마이너스통장 한도 정리", handoff_cta="oneshot", chemi_delta=1)),
        Canned(("신용점수", "신용"), _t(
            "태블릿에 그래프를 띄우며", "ttokdi_think",
            "신용점수는 ① 카드값·통신비 연체 0 ② 체크카드 꾸준히 쓰기 ③ 통신비·건보료 납부내역 제출로 올릴 수 있어. "
            "점수가 오르면 지금 대출 금리인하요구권도 써볼 수 있어!",
            ["납부내역 제출은 어디서 해?", "금리인하요구권이 뭐야?", "대환하면 이득이야?"],
            checklist_add="통신비·건보료 납부내역 신용평가사 제출")),
        Canned(("청약",), _t(
            "턱을 괴고 태블릿 차트를 짚어 보며", "ttokdi_think",
            "청약은 ① 무주택 기간 ② 부양가족 ③ 통장 가입 기간으로 가점이 정해져. "
            "2030은 가점보다 특별공급·추첨제 물량을 노리는 게 현실적이야. 통장부터 일찍 만들어 두는 게 제일 중요해!",
            ["주택청약종합저축 만들래", "특별공급 자격 알려줘", "가점 계산해줘"])),
    ],
    "dandi": [
        Canned(("환전", "여행", "dcc", "워홀", "2박", "3박", "4박", "5박"), _t(
            "캐리어를 끌고 신나게 등장", "dandi_alert",
            "해외에선 결제할 때 '원화로 결제할래?'(DCC) 나오면 무조건 거절하고 현지 통화로 결제해! 수수료가 3~8% 붙거든. "
            "환전은 비대면으로 미리 받아두면 우대율이 좋아. 일정이랑 예산 알려주면 환전액 딱 짜줄게!",
            ["3박 4일 예산 50만 원이야", "여행자 보험도 들어야 해?", "트래블 카드 vs 환전 뭐가 나아?"],
            checklist_add="해외 결제 시 원화결제(DCC) 차단", chemi_delta=1)),
        Canned(("지원금", "청년월세", "이사비", "교통비"), _t(
            "눈을 반짝이며 지원금 리스트를 펼친다", "dandi_alert",
            "오 이거 놓치면 손해야! 거주지랑 소득 기준만 맞으면 청년월세 지원, 이사비, 교통비 환급까지 받을 수 있어. "
            "사는 지역이랑 대략 소득만 알려주면 받을 수 있는 거 쫙 뽑아줄게!",
            ["대구 살고 연봉 3천이야", "청년월세 지원 조건 알려줘", "받으면 어느 통장으로 들어와?"])),
        Canned(("세액공제", "연말정산", "월세"), _t(
            "빨간 펜으로 동그라미를 친다", "dandi_glasses",
            "월세 세액공제는 무주택·총급여 기준만 맞으면 월세의 15~17%를 돌려받을 수 있어! "
            "계좌이체 내역이랑 임대차계약서 사본만 있으면 돼. 집주인 동의 없어도 되는 거 알지?",
            ["이체확인증은 어디서 떼?", "확정일자 꼭 있어야 해?", "작년 것도 받을 수 있어?"],
            checklist_add="월세 계좌이체 내역·임대차계약서 사본 준비")),
    ],
    "woody": [
        Canned(("중도해지", "깨", "깰", "해지", "급한", "급해", "급전", "예담대", "예적금담보"), _t(
            "새싹이 바짝 서며 태블릿을 꽉 쥔다", "woody_awake",
            "엇, 잠깐만. 먼저 비상금박스 여유분부터 확인해 보고, 단기 급전이 꼭 필요하면 적금을 깨기 전에 iM 예적금담보대출과 손해 차이를 비교해 봐. "
            "앱 신청은 약정금리+1.0%p에 중도상환수수료가 없어 단기일수록 유리할 수 있어. (미상환 시 만기 상계 조건도 꼭 확인!)",
            ["비상금박스 잔액 먼저 볼래", "상환 방식 차이가 뭐야?", "그냥 해지할래"],
            tool_call=ToolCall(name="deposit_collateral_loan", summary="iM 예적금담보대출 사전 입력 초안 (담보·금액 수정 가능)"),
            chemi_delta=1)),
        Canned(("만기", "재예치", "파킹"), _t(
            "예산 노트에 세 갈래 길을 그린다", "woody_bell",
            "만기 자금은 ① 그대로 재예치 ② 파킹통장에 잠깐 ③ ISA로 옮겨 굴리기, 세 가지로 볼 수 있어. "
            "언제 쓸 돈인지가 제일 중요해. 1년 안에 쓸 거면 ①이나 ②가 마음 편해.",
            ["1년 안엔 안 쓸 거야", "ISA가 뭐야?", "IRP도 같이 볼래"])),
        Canned(("보험",), _t(
            "돋보기로 보험 증권을 천천히 넘긴다", "woody_wizard",
            "보유 보험을 모아 보면 실손이 겹치거나, 정작 필요한 보장이 비어 있는 경우가 많아. "
            "마이데이터로 불러오는 데 동의해 주면 중복이랑 공백만 쉬운 말로 정리해 줄게.",
            ["동의할게, 불러와 줘", "실손 중복이면 어떻게 해?", "다음에 할게"])),
        Canned(("투자", "주식", "isa", "etf", "펀드"), _t(
            "새싹을 쓰다듬으며 차분하게", "woody_wizard",
            "첫 투자는 세금 혜택이 있는 ISA 계좌로 시작하면 좋아. 작게, 꾸준히가 원칙이야. "
            "실제 계좌 개설은 iM증권 화면에서 하게 되는데, 동의하면 지금까지 얘기 요약해서 연결해 줄게.",
            ["iM증권으로 연결해줘", "얼마부터 시작해?", "ETF가 뭐야?"])),
    ],
    "kkeokjeong": [
        Canned(("끊었", "끊고", "112", "대표번호"), _t(
            "민트 방패를 번쩍 치켜들며", "kkeokjeong_shield",
            "크으! 완벽한 방어일세! 링크 안 누르고 직접 끊고 공식 번호로 확인하는 게 최고의 방패지! "
            "자, 2라운드! 집주인이 '오늘 안에 가계약금 안 보내면 딴 사람 준다'며 등기부도 안 보여준다면 어쩌겠는가?",
            ["등기부부터 보여달라고 한다", "일단 보낸다", "부모님께 물어본다"], chemi_delta=3)),
        Canned(("링크", "문자", "택배", "피싱", "스미싱", "검찰", "안전계좌"), _t(
            "머리를 양손으로 감싸 쥐며 경악한다", "kkeokjeong_shock",
            "멈추게! 택배·기관 사칭 문자의 링크는 누르는 순간 악성 앱이 깔릴 수 있네! "
            "① 링크 절대 클릭 금지 ② 택배사·기관 공식 앱이나 대표번호로 직접 확인, 이 두 가지를 뼈에 새기라!",
            ["벌써 눌렀으면 어떡해?", "진짜 택배인지 어떻게 알아?", "스파링 한 판 해보자!"],
            checklist_add="출처 모를 문자 링크는 누르지 말고 공식 채널로 확인")),
        Canned(("근로계약", "연봉계약", "첫 출근"), _t(
            "돋보기로 표준 체크리스트를 꼼꼼히 짚으며", "kkeokjeong_check",
            "첫 출근 축하하네! 고용부 표준근로계약서 체크리스트 기준으로 ① 임금·지급일 ② 근로시간·휴게 ③ 수습 기간 감액 조건이 적혀 있는지부터 확인하게. "
            "법률 판단 대신 참고 체크리스트이니, 애매한 조항은 아래 공공기관 상담(고용부 1350·법률구조공단 132)으로 꼭 확인하게!",
            ["수습 감액 기준 체크리스트", "포괄임금제가 뭐야?", "급여통장도 정해야 해?"],
            checklist_add="근로계약서 임금·근로시간·수습 조건 기재 확인",
            handoff_cta="legal_aid")),
        Canned(("보안", "지연이체", "이체한도", "해킹", "해외결제"), _t(
            "방패에 자물쇠를 철컥 건다", "kkeokjeong_shield",
            "좋은 생각일세! '안심 보안 프리셋'으로 ① 지연이체 ② 하루 이체한도 낮추기 ③ 해외결제 차단을 한 번에 걸 수 있네. "
            "적용은 자네가 직접 확인 버튼을 눌러야 되니 걱정 말게!",
            ["셋 다 걸어줘", "지연이체가 뭐야?", "여행 갈 땐 어떻게 풀어?"])),
    ],
}

SPECIALIST_DEFAULT: dict[str, MateTurn] = {
    "ttokdi": _t("체크리스트 태블릿을 펼쳐 보이며", "ttokdi_think",
                 "전세자금은 ① 소득·보증금으로 상담 ② 월세 vs 전세 주거비 비교 ③ 계약서 검사는 iM꺽정 ④ 원샷한도조회 순서로 가자. "
                 "진짜 한도와 금리는 내 감이 아니라 공식 원샷한도조회에서 확인해야 해.",
                 ["연봉 3,500에 보증금 1억이야", "월세랑 전세 뭐가 나아?", "원샷한도조회 해볼래"],
                 handoff_cta="oneshot"),
    "dandi": _t("영수증 더미를 뒤적이며", "dandi_glasses",
                "카드값이 갑자기 늘었다면 보통 구독료·배달·간편결제 자동결제가 범인이야! "
                "최근 3개월 소비를 보면 지금 패턴에 딱 맞는 #마이태그 혜택 조합을 짜줄 수 있어.",
                ["소비 내역 불러와서 봐줘", "구독료 정리하고 싶어", "혜택 좋은 카드 비교해줘"]),
    "woody": _t("저축 노트에 새싹 도장을 찍으며", "woody_wizard",
                "목표부터 심어두자. 금액이랑 기한만 정하면 매달 얼마씩 모으면 되는지 같이 맞춰볼게.",
                ["6개월에 300만 원 모을래", "전세자금 목표 세울래", "지금 얼마 모였어?"],
                tool_call=ToolCall(name="set_goal", summary="저축 목표 설정 (금액·기한 입력 필요)")),
    "kkeokjeong": _t("돋보기로 공공 표준 체크리스트를 펼치며", "kkeokjeong_check",
                     "서명 전 공공 표준임대차 체크리스트부터 확인하세! ① 계약자가 등기부상 소유자 본인인지 "
                     "② 잔금일 근저당 말소·변동 금지 항목 ③ 보증보험 가입 불가 시 반환 조건 유무를 점검하게. "
                     "법률 판단이나 안전 보장이 아니니, 실제 검증은 아래 공공기관 공식 서비스에서 직접 확인하게!",
                     ["공공기관 검증 어디서 해?", "등기부 확인 체크리스트", "가계약금 주의사항 알려줘"],
                     checklist_add="계약자=등기부 소유자, 근저당·보증보험 조건 체크리스트 확인",
                     handoff_cta="legal_aid"),
}

SPECIALIST_ACK: dict[str, str] = {
    "dandi": "헤헤 별말씀! 또 막히면 바로 불러, 같이 뚫어줄게!",
    "ttokdi": "천만에! 다음 단계도 필요하면 바로 말해.",
    "woody": "응, 언제든. 천천히 해도 괜찮아.",
    "kkeokjeong": "하하! 고맙긴! 또 수상한 거 오면 바로 가져오게!",
}

# ---------- 공통 일상 메이트 ----------

DAILY_MONEY: list[tuple[tuple[str, ...], str, ToolCall | None, list[str]]] = [
    (("축의금", "조의금", "부조금", "경조사"),
     "분기에 한 번 보는 사이면 5만 원, 식사까지 하면 10만 원 선이 무난해. "
     "송금 문구는 '결혼 진심으로 축하해! 행복하게 잘 살아 🎉' 어때?",
     ToolCall(name="quick_transfer", summary="축의금 50,000원 · 문구 채워서 퀵이체"),
     ["10만 원으로 할래", "문구 더 센스있게", "밥은 안 먹을 것 같아"]),
    (("더치페이", "n빵", "엔빵"),
     "1인당 금액 나눠서 계산해 뒀어! 모임통장까지 갈 필요 없이, 친구들한테 송금 요청 링크 한 번 보내면 끝이야.",
     ToolCall(name="money_request", summary="N빵 · 친구들에게 송금 요청"),
     ["금액 바꿀래", "내가 보내야 하는 거야", "자주 모이면 모임통장 볼래"]),
    (("회비", "동호회", "정산", "모임통장", "데이트통장"),
     "15명이면 구장비랑 공값 나눠서 1인 월 2~3만 원 선이 보통이야. "
     "모임통장 하나 만들어서 자동으로 걷으면 총무가 훨씬 편해져.",
     ToolCall(name="moim_account", summary="AI 모임통장 개설·멤버 초대"),
     ["모임통장 만들어줘", "안 낸 사람 알림도 돼?", "커플통장도 돼?"]),
    (("살까", "지를까", "사도 될까", "충동"),
     "이번 달 남은 생활비로 보면 살짝 빠듯해. 그래도 오래 갖고 싶던 거면 사도 괜찮아! "
     "대신 참으면 그 돈 비상금박스에 '참았음 저축'으로 넣어두자.",
     ToolCall(name="emergency_box_save", summary="참았음 저축 180,000원 → 비상금박스"),
     ["참을게, 저축해줘", "그래도 살래!", "생활비 얼마 남았어?"]),
    (("쪼개", "통장 쪼개기", "빼놔", "월급 들어왔"),
     "월급 들어오자마자 고정비·생활비·비상금 3칸으로 딱 나눠두면 월말에 훨씬 편해! "
     "비상금 몫부터 비상금박스로 바로 옮겨둘까?",
     ToolCall(name="emergency_box_save", summary="월급 통장 쪼개기 · 비상금박스 저축"),
     ["30만 원 비상금 옮겨줘", "매달 25일 자동이체 걸어줘", "고정비 얼마 나가?"]),
    (("커피", "배달", "야식", "치킨", "참았", "짠테크"),
     "오 대단한데?! 참은 돈 그대로 두면 금방 쓰게 되니까 비상금박스에 '참았음 저축'으로 바로 챙겨두자!",
     ToolCall(name="emergency_box_save", summary="짠테크 참았음 저축 → 비상금박스"),
     ["5천 원 저축해줘", "만 원 넣어줘", "비상금박스 얼마 모였어?"]),
    (("관리비", "공과금", "전기세", "가스비", "월세 보내", "월세 내"),
     "고정비 챙길 때가 됐네! 받는 곳과 금액을 퀵이체 화면에 미리 채워뒀으니 확인만 하고 바로 보내봐.",
     ToolCall(name="quick_transfer", summary="월세·관리비 원탭 퀵이체 (본인 확인)"),
     ["월세 50만 원 보내줘", "월세 전날 알림 켜줘", "남은 잔액 괜찮아?"]),
    (("구독료", "정기결제"),
     "OTT랑 멤버십이 한두 개씩 쌓이면 매달 4~5만 원이 훌쩍 나가더라. "
     "최근 한 달 안 쓴 구독부터 끊고, 아낀 금액을 비상금박스로 돌려볼래?",
     None,
     ["안 쓰는 구독 아낀 돈 저축", "이번 달 고정비 얼마야?", "카드 혜택도 같이 볼래"]),
    (("자동이체 걸", "자동이체 설정", "자동이체 등록", "매달", "매월", "월급날"),
     "급여일 직후에 자동으로 빠져나가게 걸어두면 저축 성공률이 확 올라가! "
     "아래 목표 적금·자동이체 초안에 날짜랑 금액 미리 채워뒀어.",
     ToolCall(name="set_goal", summary="정기 자동이체 · 목표 적금 사전 입력"),
     ["매달 25일로 할래", "금액 20만 원으로 바꿀래", "비상금박스에 먼저 넣을래"]),
    (("이체", "송금", "보내", "부쳐"),
     "누구한테 얼마 보낼지만 말해주면 퀵이체 화면에 채워둘게. 실제로 보내기 전엔 꼭 본인 확인을 거쳐.",
     ToolCall(name="quick_transfer", summary="받는 사람·금액 채워서 퀵이체"),
     ["엄마한테 만원 보내줘", "밥값 8만원 4명 N빵해줘", "월세 보내줘"]),
    (("잔액", "고정비", "자동이체", "통장 괜찮", "나가는데", "생활비"),
     "이번 주 나갈 월세랑 카드값을 합치면 잔액보다 조금 많아 보여. "
     "부족한 만큼만 다른 은행 통장에서 채워둘까?",
     ToolCall(name="balance_fill", summary="타행 계좌에서 부족분 채우기 (본인 인증)"),
     ["응 채워줘", "얼마나 모자라?", "이번 달 고정비 정리해줘"]),
]

TERMS: dict[str, str] = {
    "dsr": "DSR은 1년 소득 중에 모든 대출 원리금 갚는 데 쓰는 비율이야. 월급 100 중에 40 넘게 빚 갚는 데 쓰면 은행이 더 빌려주기 어려워져.",
    "대항력": "대항력은 집주인이 바뀌어도 '나 여기 계속 살 권리 있어요' 하고 버틸 수 있는 힘이야. 전입신고하고 실제로 살면 다음 날부터 생겨.",
    "dcc": "DCC는 해외에서 카드 결제를 원화로 바꿔주는 서비스인데, 편해 보여도 수수료가 3~8% 붙어. 현지 통화로 결제하는 게 이득이야.",
    "isa": "ISA는 예금·펀드·주식을 한 바구니에 담아 굴리면서 세금을 깎아주는 절세 통장이야. 3년은 묶어둬야 혜택이 커.",
    "예담대": "예담대는 내 예금·적금을 담보로 잠깐 빌리는 대출이야. 적금을 안 깨고 급한 불을 끌 수 있어.",
}

# 목업 일상 대화: 졸림·배고픔·녹초·지친 기색별 맞춤 리액션, 아니면 캐릭터별 무난한 맞장구
SLEEPY = ("졸려", "졸린", "잠와", "잠온다", "하품", "못 잤", "못잤", "월요병")
HUNGRY = ("배고파", "배고프", "꼬르륵", "뭐 먹", "점메추", "저메추", "야식", "밥 먹", "배가 고")
MELT = ("퇴근", "녹초", "영혼", "배터리", "번아웃", "쉬고 싶", "집 가고", "집에 가")
TIRED = ("힘들", "피곤", "야근", "지쳐", "지친", "우울", "속상", "짜증", "스트레스")
SLEEPY_LINES: dict[str, tuple[str, str]] = {
    "dandi": ("눈을 비비며 하품한다", "으아 나도 같이 졸리다… 잠깐 기지개 한 번 쭉 펴고 찬물 한 잔 마실래?"),
    "ttokdi": ("입을 가리고 작게 하품하며", "나른한 시간대네. 10분만 눈 감고 쉬거나 스트레칭하면 집중력이 훨씬 빨리 돌아와."),
    "woody": ("느긋하게 눈을 깜빡이며", "많이 졸리지… 오늘은 무리하지 말고 쉴 수 있을 때 조금 일찍 눈 붙여."),
    "kkeokjeong": ("큼지막하게 하품을 하며", "허허, 눈꺼풀이 천근만근이구먼! 잠깐 바람이라도 쐬고 오게나!"),
}
HUNGRY_LINES: dict[str, tuple[str, str]] = {
    "dandi": ("숟가락과 젓가락을 들며 눈을 반짝인다", "헐 나도 배고파! 오늘은 든든한 국밥이나 뜨끈한 라멘 어때? 맛있는 거 먹으러 가자!"),
    "ttokdi": ("배를 살짝 짚으며 메뉴를 떠올린다", "배고플 땐 고민 길어지면 더 힘드니까, 국물·면·밥 중에 제일 끌리는 거 하나부터 딱 정해 보자!"),
    "woody": ("숟가락을 들며 아련하게 웃는다", "배고프지… 너무 늦은 시간 아니면 따뜻한 밥 꼭 챙겨 먹어. 뭐가 제일 땡겨?"),
    "kkeokjeong": ("배를 문지르며 군침을 삼킨다", "크으, 금강산도 식후경일세! 든든하게 한 끼 채우고 다시 힘내 보세나!"),
}
MELT_LINES: dict[str, tuple[str, str]] = {
    "dandi": ("어깨가 축 처지며 한숨을 푹 쉰다", "오늘 배터리 완전 1%다 진짜… 퇴근하자마자 아무것도 하지 말고 푹 쉬어!"),
    "ttokdi": ("턱을 괴고 지친 한숨을 내쉬며", "오늘 에너지 다 썼네. 남은 할 일은 내일로 넘기고 오늘은 무조건 충전 모드로 가자."),
    "woody": ("나른하게 기대어 조용히 웃는다", "오늘 하루 정말 애썼어. 지금 이 순간엔 아무 생각 말고 푹 녹아 있어도 괜찮아."),
    "kkeokjeong": ("턱을 괴고 크게 한숨을 쉬며", "허허, 장사도 방전되는 날이 있는 법일세! 오늘은 방패 내려놓고 푹 쉬게나!"),
}
NEUTRAL: dict[str, str] = {
    "dandi": "오 좋아좋아! 무슨 얘기든 다 들어줄게, 말해봐!",
    "ttokdi": "응, 듣고 있어. 편하게 얘기해 줘.",
    "woody": "응, 천천히 얘기해. 듣고 있을게.",
    "kkeokjeong": "하하! 좋구먼! 무슨 얘기든 털어놔 보게!",
}
# 다른 메이트 영역인데 사용자가 연결을 쉬기로 했을 때의 가벼운 답
PAUSED_LIGHT: dict[Domain, str] = {
    Domain.CREDIT: "대출이나 신용은 소득이랑 지금 빚 규모에 따라 달라져. 나중에 필요해지면 그때 같이 자세히 보자!",
    Domain.SPENDING: "카드값은 구독이나 간편결제 자동결제가 숨어 있는 경우가 많아. 필요하면 나중에 같이 뜯어보자!",
    Domain.ASSET: "적금이나 투자는 언제 쓸 돈인지가 제일 중요해. 나중에 필요해지면 같이 정리해 보자!",
    Domain.SECURITY: "계약서는 서명 전에 등기부랑 특약만 먼저 확인해 둬. 필요하면 언제든 다시 불러줘!",
}

OFFER_EMPATHY: dict[Domain, str] = {
    Domain.CREDIT: "이사랑 신용 고민, 은근 계속 신경 쓰이지.",
    Domain.SPENDING: "카드값이랑 여행 예산, 미리 잡아두면 마음이 훨씬 편하지.",
    Domain.ASSET: "급할 때 적금부터 생각나는 거 완전 당연해.",
    Domain.SECURITY: "어, 그건 그냥 넘기면 안 될 수도 있어.",
}
URGENT_STICKER = {"dandi": "dandi_panic", "ttokdi": "ttokdi_strict", "woody": "woody_awake",
                  "kkeokjeong": "kkeokjeong_shock"}
GREET_STICKER = {"dandi": "dandi_happy", "ttokdi": "ttokdi_happy", "woody": "woody_wizard",
                 "kkeokjeong": "kkeokjeong_laugh"}
COMFORT_STICKER = {"dandi": "dandi_comfort", "ttokdi": "ttokdi_comfort", "woody": "woody_comfort",
                   "kkeokjeong": "kkeokjeong_comfort"}
ACK_STICKER = {"dandi": "dandi_proud", "ttokdi": "ttokdi_happy", "woody": "woody_cheer",
               "kkeokjeong": "kkeokjeong_laugh"}


def _line(text: str) -> tuple[str, str]:
    return split_narration(text)


# 실제 LLM 호출이 실패했을 때: 엉뚱한 목업 대신 캐릭터 말투로 다시 보내 달라고 한다
RETRY_LINES: dict[str, tuple[str, str]] = {
    "dandi": ("머리를 긁적이며", "앗, 방금 신호가 끊겨서 말을 놓쳤어! 한 번만 다시 보내줄래?"),
    "ttokdi": ("태블릿을 톡톡 두드리며", "어라, 연결이 잠깐 불안정해서 정리를 못 했어. 다시 한 번 보내줄래?"),
    "woody": ("조용히 고개를 갸웃하며", "미안, 잠깐 연결이 흔들려서 제대로 못 들었어. 다시 말해줄래?"),
    "kkeokjeong": ("귀를 기울이며", "허허, 바람 소리에 말이 묻혔구먼! 다시 한번 말해 주게!"),
}


def retry_turn(character: Character, user_text: str) -> MateTurn:
    narr, line = RETRY_LINES.get(character.id, ("", "연결이 잠깐 불안정해. 다시 보내줄래?"))
    return MateTurn(action_narration=narr, sticker_id=character.default_sticker, reply_bubbles=[line],
                    suggested_replies=[user_text[:40]] if user_text else [])


class DemoGenerator:
    is_live = False
    mode = "demo"

    async def generate_turn(self, ctx: TurnContext) -> MateTurn:
        turn = self._pick(ctx).model_copy(deep=True)
        if ctx.handoff_from and ctx.intro_hint and ctx.situation == "chat":
            narr, intro = _line(ctx.intro_hint)
            body = " ".join(turn.reply_bubbles) if ctx.security_demo_turn is not None else turn.reply_bubbles[-1]
            turn.reply_bubbles = [intro, body]   # 인사 + 본론 (체크리스트·판정 차단은 1차 고지 보존)
            turn.action_narration = narr or turn.action_narration
        return turn

    def _pick(self, ctx: TurnContext) -> MateTurn:
        c, text = ctx.character, ctx.user_text.lower()

        if ctx.situation == "entry":
            narr, line = _line(c.entry_line)
            return _t(narr, c.default_sticker, line, list(c.quick_tasks[:3]))
        if ctx.situation == "mate_greeting":
            narr, line = _line(ctx.intro_hint or c.daily_greeting)
            return _t(narr, GREET_STICKER.get(c.id, c.default_sticker), line,
                      ["오늘 있었던 일 들어줄래?", "이번 달 돈 좀 정리해줘", "금융 용어 하나 물어볼래"])
        if ctx.situation == "welcome_back":
            narr, line = _line(c.welcome_back)
            return _t(narr, GREET_STICKER.get(c.id, c.default_sticker), line,
                      ["오늘 있었던 일 들어줄래?", "이번 달 돈 좀 정리해줘"])
        if ctx.situation == "offer" and ctx.offer_to:
            narr, opener = _line(c.daily_opener)
            empathy = ("서명이나 클릭은 한 번 하면 되돌리기 어려워." if ctx.offer_urgent
                       else OFFER_EMPATHY.get(ctx.route.domain, opener))
            _, offer = _line(ctx.offer_hint or "")
            sticker = URGENT_STICKER[c.id] if ctx.offer_urgent else c.default_sticker
            return MateTurn(action_narration=narr, sticker_id=sticker, reply_bubbles=[empathy, offer])

        if ctx.security_demo_turn is not None:
            return ctx.security_demo_turn

        # 본인 전문 영역 (전문 모드이거나, 일상 메이트가 마침 그 영역 담당일 때)
        if ctx.in_own_area:
            for item in SPECIALIST.get(c.id, []):
                if any(k in text for k in item.keywords):
                    return item.turn
            return SPECIALIST_DEFAULT[c.id]

        if ctx.route.domain == Domain.DAILY_MONEY:
            narr, opener = _line(c.daily_opener)
            for keys, body, tool, replies in DAILY_MONEY:
                if any(k in text for k in keys):
                    sticker = "woody_pout" if (c.id == "woody" and "살까" in keys) else c.default_sticker
                    return MateTurn(action_narration=narr, sticker_id=sticker,
                                    reply_bubbles=[opener, body], suggested_replies=replies, tool_call=tool)

        if "term_explain" in ctx.route.risk_tags:
            for term, body in TERMS.items():
                if term in text:
                    return _t("손가락을 하나 세우며", c.default_sticker, body,
                              ["예시로 더 쉽게", "그럼 나한테 해당돼?", "다른 용어도 물어볼래"])

        if ctx.route.domain in SPECIALIST_DOMAINS:
            # 다른 전문 영역 주제지만 제안을 쉬는 중 → 가볍게만 답하고 다시 권하지 않는다
            narr, opener = _line(c.daily_opener)
            return MateTurn(action_narration=narr, sticker_id=c.default_sticker,
                            reply_bubbles=[PAUSED_LIGHT.get(ctx.route.domain, PAUSED_LIGHT[Domain.CREDIT])],
                            suggested_replies=["알겠어", "다른 얘기 할래"])

        if ctx.mode == "specialist":
            # 전문 모드에서 '고마워' 같은 잡담, 또는 다른 영역인데 제안을 안 하기로 한 경우
            if ctx.route.domain == Domain.SMALLTALK:
                # 여기까지 오는 건 '고마워' 같은 마무리 인사뿐 (다른 잡담은 일상 메이트로 넘어감)
                return _t("", ACK_STICKER.get(c.id, c.default_sticker), SPECIALIST_ACK[c.id],
                          ["다른 것도 물어볼래", "일상 대화로 돌아갈래"])
            return SPECIALIST_DEFAULT[c.id]

        if any(k in text for k in SLEEPY):
            narr, line = SLEEPY_LINES[c.id]
            return _t(narr, f"{c.id}_sleepy", line, ["커피 한 잔 마실까?", "잠 깨는 팁 알려줘", "그냥 수다 떨자"])
        if any(k in text for k in HUNGRY):
            narr, line = HUNGRY_LINES[c.id]
            return _t(narr, f"{c.id}_hungry", line, ["점심 메뉴 추천해줘", "야식 참을까 먹을까?", "가성비 메뉴 골라줘"])
        if any(k in text for k in MELT):
            narr, line = MELT_LINES[c.id]
            return _t(narr, f"{c.id}_melt", line, ["퇴근하고 뭐 할까?", "오늘 있었던 일 들어줄래?", "그냥 수다 떨자"])
        if any(k in text for k in TIRED):
            narr, line = _line(c.daily_touch)
            return _t(narr, COMFORT_STICKER.get(c.id, c.default_sticker), line,
                      ["오늘 있었던 일 들어줄래?", "맛있는 거 추천해줘", "그냥 수다 떨자"])
        return _t("", GREET_STICKER.get(c.id, c.default_sticker), NEUTRAL[c.id],
                  ["오늘 있었던 일 들어줄래?", "이번 달 돈 좀 정리해줘", "금융 용어 하나 물어볼래"])

    async def generate_bridge(self, frm: Character, to: Character, user_text: str) -> BridgeLine:
        narr, bubble = split_narration(fill_names(frm.bridge_out[0], to=to.name))
        return BridgeLine(action_narration=narr, bubble=bubble, sticker_id=frm.bridge_sticker)

    async def classify(self, text: str, context: str = "") -> tuple[Domain, float] | None:
        return None
