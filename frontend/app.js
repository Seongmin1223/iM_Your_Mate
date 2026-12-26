// iM your mate — iM뱅크 앱 안에 들어간 모습의 데모 화면 (빌드 없이 FastAPI 가 정적 파일로 서빙)
// 홈 → (떠 있는 메이트 버튼 / 메이트 한마디 카드 / 전체 메뉴) → 대화 화면
// 대화는 /api/chat/stream (SSE) 으로 받아 typing → bridge → typing → turn 순서로 그린다.

const $ = (sel) => document.querySelector(sel);
const ASSET_VER = "v=13";
const COSTUME_MAP = {
  costume_dandi_santa: {
    char: "dandi", kit: "dandi_santa", moods: ["happy", "comfort", "alert", "panic", "proud"], fallback: "happy",
    alias: { hula: "happy", skate: "happy", trip: "happy", offwork: "proud", explorer: "proud", glasses: "alert", suspect: "alert", hungry: "comfort", sleepy: "comfort", melt: "comfort" },
  },
  costume_ttokdi_hanbok: {
    char: "ttokdi", kit: "ttokdi_hanbok", moods: ["happy", "think", "strict", "cheer", "comfort"], fallback: "happy",
    alias: { memo: "think", guide: "think", scan: "think", travel: "happy", trip: "happy", offwork: "cheer", hungry: "comfort", sleepy: "comfort", melt: "comfort", sweat: "comfort" },
  },
  costume_kkeokjeong_suit: {
    char: "kkeokjeong", kit: "kkeokjeong_suit", moods: ["check", "comfort", "laugh", "shield", "shock"], fallback: "laugh",
    alias: { offwork: "laugh", trip: "laugh", hungry: "comfort", sleepy: "comfort", melt: "comfort" },
  },
  costume_woody_pajama: {
    char: "woody", kit: "woody_pajama", moods: ["wizard", "comfort", "bell", "awake", "cheer"], fallback: "wizard",
    alias: { moneygun: "cheer", cool: "cheer", trip: "cheer", offwork: "cheer", love: "comfort", happy: "comfort", hungry: "comfort", sleepy: "comfort", melt: "comfort", pout: "comfort" },
  },
};
const MASCOT_MOODS = {
  dandi:      { list: ["happy", "comfort", "alert", "panic", "hula", "explorer", "skate"], fallback: "happy" },
  ttokdi:     { list: ["happy", "think", "cheer", "comfort", "memo", "travel", "guide"],   fallback: "happy" },
  woody:      { list: ["wizard", "comfort", "awake", "cheer", "moneygun", "love", "cool"], fallback: "wizard" },
  kkeokjeong: { list: ["shield", "laugh", "check", "shock"],                               fallback: "shield" },
};
const WELCOME_COPY = {
  dandi:      { sticker: "dandi_happy",      title: "안녕! 난 단디 선배야!",     sub: "오늘도 생활비랑 꿀혜택, 나랑 같이 신나게 뚫어보자!" },
  ttokdi:     { sticker: "ttokdi_happy",     title: "안녕! 똑디 선배야.",         sub: "복잡한 대출·주거 숫자, 내가 깔끔하게 정리해 줄게." },
  woody:      { sticker: "woody_wizard",     title: "안녕, 잘 왔어. 우디야.",     sub: "급할 거 없어. 오늘도 차분히 같이 모으고 지켜보자." },
  kkeokjeong: { sticker: "kkeokjeong_laugh", title: "하하, 반갑구먼! iM꺽정일세!", sub: "계약서 체크리스트든 수상한 문자든 오늘도 내 방패로 지켜주겠네!" },
};

function AVATAR(id) {
  if (S?.mascotMode && MASCOT_MOODS[id]) {
    return `/assets/mascots/${id}_mascot_${MASCOT_MOODS[id].fallback}.jpg?${ASSET_VER}`;
  }
  const cid = S?.equippedCostumes?.[id];
  if (cid && COSTUME_MAP[cid]) {
    return `/assets/costumes/${COSTUME_MAP[cid].kit}/avatar.jpg?${ASSET_VER}`;
  }
  return `/assets/avatars/${id}.jpg?${ASSET_VER}`;
}

function STICKER(stickerId) {
  const idx = stickerId.indexOf("_");
  const charId = idx > 0 ? stickerId.slice(0, idx) : "";
  const mood = idx > 0 ? stickerId.slice(idx + 1) : "";
  if (S?.mascotMode && MASCOT_MOODS[charId]) {
    const m = MASCOT_MOODS[charId].list.includes(mood) ? mood : MASCOT_MOODS[charId].fallback;
    return `/assets/mascots/${charId}_mascot_${m}.jpg?${ASSET_VER}`;
  }
  const cid = S?.equippedCostumes?.[charId];
  const cm = cid ? COSTUME_MAP[cid] : null;
  if (cm) {
    const mapped = cm.moods.includes(mood) ? mood : (cm.alias?.[mood] || cm.fallback);
    return `/assets/costumes/${cm.kit}/${cm.kit}_${mapped}.jpg?${ASSET_VER}`;
  }
  return `/assets/stickers/${stickerId}.jpg?${ASSET_VER}`;
}
const CTA = {
  oneshot: { tag: "공식 이관", text: "실제 한도·금리는 은행 공식 심사 엔진에서 확인해요.", btn: "원샷 한도조회 열기" },
  legal_aid: {
    tag: "공공기관 공식 검증 · 면책 안내",
    text: "AI 체크리스트는 참고용이며 법률 판단·안전 보증을 대신하지 않아요. 계약 전 아래 공공기관 공식 서비스에서 직접 확인하세요.",
    btn: "대한법률구조공단 132 안내",
    links: [
      { label: "HUG 안심전세앱", desc: "시세 · 악성임대인 · 보증 조회" },
      { label: "대법원 인터넷등기소", desc: "등기부등본 직접 열람" },
      { label: "대한법률구조공단 132", desc: "임대차 · 계약 법률 상담" },
      { label: "iM뱅크 공식 심사", desc: "대출 가능 여부 · 공식 금융 심사" },
      { label: "고용노동부 1350", desc: "표준근로계약서 · 근로상담" },
    ],
  },
  report_112: { tag: "긴급", text: "피해가 의심되면 지금 바로 신고·지급정지부터!", btn: "112 · 1332 연결", urgent: true },
};
const TOOL = {
  quick_transfer: "원탭 퀵이체", money_request: "나에게 송금 요청", moim_account: "AI 모임통장", emergency_box_save: "비상금박스 저축",
  balance_fill: "잔액 채우기", set_goal: "목표 적금 설정", oneshot_limit_check: "원샷 한도조회",
  jeonse_loan_apply: "무방문전세대출 사전 입력", deposit_collateral_loan: "예적금담보대출 사전 입력",
  fx_exchange: "외화 환전",
};

const S = { chars: {}, order: [], session: null, daily: null, active: null, mode: "daily", busy: false, engine: "",
            afterStart: null, notifs: [], subs: [], events: [], memory: [], memoryLimit: 12, prefillDone: null,
            prefillTool: "", prefillTitle: "", localDrafts: {}, journeys: [],
            quotaLeft: null, quotaLimit: null, lastTokenCost: 0, lastTokenLabel: "", taskGrace: false,
            shop: null, equippedThemeClass: "", equippedCostumeBadge: "", equippedCostumes: {},
            mascotMode: false, devMode: false, chemiStage: "", lastStickerByChar: {} };
const ACTION_LABEL = { proceed: "바로 진행", later: "나중에", stop: "그만 알려줘" };
const MEMORY_CAT = {
  profile: "기본정보", housing: "주거·고정비", goal: "저축·목표",
  spending: "소비·혜택", schedule: "일정", preference: "선호",
};

// 캐릭터 이미지 다양화: 상황별로 다른 스티커(전신 일러스트)를 쓴다
const PIC = {
  rep:    { dandi: "dandi_proud", ttokdi: "ttokdi_happy", woody: "woody_wizard", kkeokjeong: "kkeokjeong_laugh" },  // 대표 이미지
  enter:  { dandi: "dandi_happy", ttokdi: "ttokdi_happy", woody: "woody_comfort", kkeokjeong: "kkeokjeong_shield" }, // 대화에 들어올 때
  good:   { dandi: "dandi_alert", ttokdi: "ttokdi_happy", woody: "woody_bell", kkeokjeong: "kkeokjeong_laugh" },    // 좋은 소식 알림
  risk:   { dandi: "dandi_panic", ttokdi: "ttokdi_strict", woody: "woody_awake", kkeokjeong: "kkeokjeong_shock" },  // 위험 알림
  done:   { dandi: "dandi_proud", ttokdi: "ttokdi_happy", woody: "woody_cheer", kkeokjeong: "kkeokjeong_shield" }, // 1탭 실행 완료
  offer:  { dandi: "dandi_alert", ttokdi: "ttokdi_think", woody: "woody_bell", kkeokjeong: "kkeokjeong_check" },   // 알림 부탁 제안
};
const pic = (kind, id) => STICKER(PIC[kind][id]);

// 새로고침해도 대화가 이어지도록 세션 id 를 브라우저에 기억한다 (대화 내용은 서버에만 있음)
const SAVE_KEY = "iMYourMate.session";
const saved = {
  load() { try { return JSON.parse(localStorage.getItem(SAVE_KEY) || "null"); } catch { return null; } },
  store() { try { localStorage.setItem(SAVE_KEY, JSON.stringify({ session: S.session, daily: S.daily })); } catch { /* 저장 불가 환경 */ } },
  clear() { try { localStorage.removeItem(SAVE_KEY); } catch { /* 무시 */ } },
};
// 마스코트/인간화 보기는 세션과 따로 기억한다: 마지막에 보던 모습으로 다시 시작 ('처음부터 다시'에도 유지)
const MASCOT_KEY = "iMYourMate.mascotMode";
const lookPref = {
  load() { try { return localStorage.getItem(MASCOT_KEY) === "1"; } catch { return false; } },
  store(on) { try { localStorage.setItem(MASCOT_KEY, on ? "1" : "0"); } catch { /* 저장 불가 환경 */ } },
};
const DEV_KEY = "iMYourMate.devMode";
const devPref = {
  load() { try { return localStorage.getItem(DEV_KEY) === "1"; } catch { return false; } },
  store(on) { try { localStorage.setItem(DEV_KEY, on ? "1" : "0"); } catch { /* 저장 불가 환경 */ } },
};
function syncDevUI() {
  const toggle = $("#dev-mode-toggle");
  const badge = $("#dev-badge");
  if (toggle) toggle.checked = Boolean(S.devMode);
  if (badge) badge.classList.toggle("hidden", !S.devMode);
}
function bindDevMode() {
  S.devMode = devPref.load();
  syncDevUI();
  const toggle = $("#dev-mode-toggle");
  if (toggle) {
    toggle.onchange = () => {
      S.devMode = Boolean(toggle.checked);
      devPref.store(S.devMode);
      syncDevUI();
    };
  }
  const badge = $("#dev-badge");
  if (badge) {
    badge.onclick = () => {
      S.devMode = false;
      devPref.store(false);
      syncDevUI();
    };
  }
}

// ---------- 시작 ----------
init();

async function init() {
  const list = await (await fetch("/api/characters")).json();
  list.forEach((c) => (S.chars[c.id] = c));
  S.order = list.map((c) => c.id);
  const health = await (await fetch("/api/health")).json();
  S.engine = health.engine;

  const picker = $("#mate-picker");
  list.forEach((c) => {
    const b = document.createElement("button");
    b.className = "mate-card";
    b.innerHTML = `<img src="${pic("rep", c.id)}" alt=""><b>${c.name}</b><span>${c.tone}</span>`;
    b.onclick = () => start(c.id);
    picker.appendChild(b);
  });
  renderLounge("#areas");
  renderLounge("#areas-all");
  bindAppShell();
  bindDevMode();

  document.querySelectorAll(".tab").forEach((t) => (t.onclick = () => showView(t.dataset.view)));
  $("#back-daily").onclick = () => send({ target_character: S.daily }, "일상 대화창으로 돌아갈래");
  $("#change-mate").onclick = openMateSheet;
  $("#sheet-close").onclick = closeMateSheet;
  $("#new-chat").onclick = resetConversation;
  $("#new-context").onclick = () => { if (!S.busy && S.session) $("#reset-sheet").classList.remove("hidden"); };
  $("#reset-close").onclick = () => $("#reset-sheet").classList.add("hidden");
  $("#reset-sheet").onclick = (e) => { if (e.target.id === "reset-sheet") $("#reset-sheet").classList.add("hidden"); };
  $("#reset-keep").onclick = () => resetContext(false);
  $("#reset-clear").onclick = () => resetContext(true);
  $("#mate-sheet").onclick = (e) => { if (e.target.id === "mate-sheet") closeMateSheet(); };
  $("#composer").onsubmit = (e) => {
    e.preventDefault();
    const text = $("#input").value.trim();
    if (!text || S.busy) return;
    $("#input").value = "";
    send({ message: text }, text);
  };

  S.mascotMode = lookPref.load();
  await restore();
  try { S.events = await (await fetch("/api/triggers/events")).json(); } catch { S.events = []; }
  await refreshTriggers();
  renderHome();
}

// ---------- 앱 화면 (홈·탭·진입점) ----------
function bindAppShell() {
  document.querySelectorAll(".tb").forEach((b) => (b.onclick = () => switchScreen(b.dataset.screen)));
  $("#fab").onclick = () => openChat();
  $("#legacy-game").onclick = () => toast("머니피쉬는 기존 iM뱅크 게이미피케이션이에요. 메이트는 이 자리를 대신하지 않아요");
  $("#acct-mate").onclick = () => openChat(() => send({ message: ACCT_MATE_MSG }, ACCT_MATE_MSG));
  $("#quick-mate").onclick = () => openChat();
  $("#chat-back").onclick = closeChat;
  $("#nudge-go").onclick = () => { const n = latestUnread(); if (n) openNotification(n.id); };
  $("#nudge-later").onclick = () => { $("#nudge").classList.add("hidden"); toast("알림함에서 언제든 다시 볼 수 있어요"); };
  $("#nudge-close").onclick = () => $("#nudge").classList.add("hidden");
  $("#bell").onclick = openNotifSheet;
  $("#demo-btn").onclick = openDemoSheet;
  $("#demo-btn-2").onclick = openDemoSheet;
  $("#sub-reset").onclick = resetSubscriptions;
  $("#memory-clear").onclick = clearMemoryAll;
  $("#memory-clear-all").onclick = clearMemoryAll;
  $("#prefill-confirm").onclick = confirmPrefill;
  $("#prefill-close").onclick = closePrefillWithDraftSave;
  $("#imb-back").onclick = closeImBankScreen;
  $("#perk-toggle")?.addEventListener("click", toggleImPerk);   // 우대 체험은 설정으로 켰을 때만 버튼이 있다
  $("#invite-btn").onclick = inviteFriend;
  $("#mascot-toggle").onclick = toggleMascotMode;
  $("#chat-invite-btn").onclick = inviteFriend;
  $("#chat-mascot-toggle").onclick = toggleMascotMode;
  $("#wh-hello-btn").onclick = () => {
    hideWelcomeHero();
    send({ message: "안녕!" }, "안녕!");
  };
  $("#wh-mascot-btn").onclick = toggleMascotMode;
  document.querySelectorAll(".wh-guide").forEach((b) => {
    b.onclick = () => {
      hideWelcomeHero();
      const payload = { message: b.dataset.guideMsg };
      if (b.dataset.guideChar) payload.target_character = b.dataset.guideChar;
      send(payload, b.dataset.guideMsg);
    };
  });
  document.querySelectorAll("[data-prefill-tool]").forEach((b) => {
    b.onclick = () => openPrefillDirect(b.dataset.prefillTool);
  });
  document.querySelectorAll("[data-chemi-all-delta]").forEach((b) => {
    b.onclick = () => boostChemiDemo({ character: "all", delta: Number(b.dataset.chemiAllDelta) });
  });
  document.querySelectorAll("[data-chemi-all-score]").forEach((b) => {
    b.onclick = () => boostChemiDemo({ character: "all", score: Number(b.dataset.chemiAllScore) });
  });
  $("#push").onclick = () => { const id = $("#push").dataset.id; hidePush(); if (id) openNotification(id); };
  document.querySelectorAll("[data-close]").forEach((b) => (b.onclick = () => $(`#${b.dataset.close}`).classList.add("hidden")));
  ["#notif-sheet", "#demo-sheet", "#journey-sheet"].forEach((s) => ($(s).onclick = (e) => { if (e.target === $(s)) $(s).classList.add("hidden"); }));
  $("#prefill-sheet").onclick = (e) => { if (e.target === $("#prefill-sheet")) closePrefillWithDraftSave(); };
  $("#hide-amount").onchange = (e) => $("#phone").classList.toggle("amount-hidden", e.target.checked);
  document.querySelectorAll("[data-demo]").forEach((b) => (b.onclick = () => toast("데모에서는 메이트 기능만 동작해요")));
  const tick = () => {
    const d = new Date();
    $("#clock").textContent = `${d.getHours()}:${String(d.getMinutes()).padStart(2, "0")}`;
  };
  tick();
  setInterval(tick, 30000);
}

const ACCT_MATE_MSG = "이번 달 월세 나가는데 통장 괜찮아?";

function renderHome() {
  const face = S.daily || "dandi";
  $("#acct-mate-img").src = AVATAR(face);
  $("#acct-mate-name").textContent = S.daily ? `${S.chars[face]?.name || ""} · 메이트 한마디` : "AI 금융 메이트 · iM your mate";
  $("#fab-img").src = AVATAR(face);
  $("#quick-mate-img").src = AVATAR(face);
  renderNudge();
  renderBell();
}

function switchScreen(name) {
  ["home", "products", "benefits", "all"].forEach((n) => $(`#screen-${n}`).classList.toggle("hidden", n !== name));
  document.querySelectorAll(".tb").forEach((b) => b.classList.toggle("on", b.dataset.screen === name));
  $("#phone").classList.toggle("white-top", name !== "home");
  if (name === "benefits") { renderChemi(); refreshShop(); }
  if (name === "all") { refreshTriggers(); refreshMemory(); }
}

// 대화 화면 열기. after: 메이트가 정해진 뒤 실행할 동작 (첫 진입이면 고른 직후 실행)
function openChat(after) {
  $("#screen-chat").classList.remove("hidden");
  $("#phone").classList.add("white-top");
  ["#tabbar", "#fab"].forEach((s) => $(s).classList.add("hidden"));
  if (!S.daily) {
    $("#onboarding").classList.remove("hidden");
    $("#main").classList.add("hidden");
    $("#top-avatar").classList.add("hidden");
    $("#top-name").textContent = "iM your mate";
    $("#top-sub").textContent = "일상 메이트를 골라주세요";
    $("#engine").textContent = engineLabel();
    $("#change-mate").classList.add("hidden");
    S.afterStart = after || null;
    return;
  }
  showMain();
  if (after) {
    hideWelcomeHero();
    after();
  } else if (!$("#messages").children.length) {
    showWelcomeHero(S.active || S.daily);
  }
}

function closeChat() {
  $("#screen-chat").classList.add("hidden");
  ["#tabbar", "#fab"].forEach((s) => $(s).classList.remove("hidden"));
  $("#phone").classList.toggle("white-top", $("#screen-home").classList.contains("hidden"));
  renderHome();
  refreshTriggers();
}

function chemiStageLabel(v) {
  return v >= 80 ? "Lv.4 단골" : v >= 50 ? "Lv.3 찐친" : v >= 20 ? "Lv.2 편한 사이" : "Lv.1 첫 만남";
}

async function renderChemi() {
  const box = $("#chemi-list");
  box.innerHTML = "";
  let chemi = {};
  let exprUnlocks = S.shop?.expression_unlocks || {};
  if (S.session) {
    try { chemi = (await (await fetch(`/api/sessions/${S.session}`)).json()).chemi || {}; } catch { /* 무시 */ }
  }
  S.order.forEach((id) => {
    const v = chemi[id] || 0;
    const ex = exprUnlocks[id];
    const exprTxt = ex ? ` · 표정 ${ex.unlocked_count}/${ex.total_count}${ex.locked?.length ? " (Lv.2 😴 · Lv.3 🫠)" : " (전체 해금!)"}` : "";
    const row = el("div", "chemi-row");
    row.appendChild(img(AVATAR(id)));
    const nm = el("div", "chemi-meta");
    nm.append(el("span", "", S.chars[id].name), el("small", "chemi-lv", `${chemiStageLabel(v)}${exprTxt}`));
    row.appendChild(nm);
    const bar = el("div", "bar");
    const fill = el("i");
    fill.style.width = `${Math.min(100, v)}%`;
    bar.appendChild(fill);
    row.appendChild(bar);
    row.appendChild(el("span", "muted", `${v}`));
    const up = el("button", "chemi-up-btn", "+20");
    up.type = "button";
    up.title = "발표·시연용 호감도 +20";
    up.onclick = () => boostChemiDemo({ character: id, delta: 20 });
    row.appendChild(up);
    box.appendChild(row);
  });
}

async function boostChemiDemo(payload) {
  if (!S.session) { toast("먼저 메이트와 대화를 시작해 보세요"); return; }
  const res = await fetch(`/api/sessions/${S.session}/demo/chemi`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  });
  if (!res.ok) { toast("호감도를 조절하지 못했어요"); return; }
  const data = await res.json();
  applyShopData(data);
  if (data.memory_limit) S.memoryLimit = data.memory_limit;
  if (S.active && data.expression_unlocks?.[S.active]) {
    S.chemiStage = data.expression_unlocks[S.active].stage;
    updateHeader();
    if (!$("#welcome-hero")?.classList.contains("hidden")) showWelcomeHero(S.active);
  }
  await renderChemi();
  refreshMemory();
  if (data.message) toast(data.message);
}

function engineLabel() {
  return S.engine === "demo" ? "목업 응답"
    : S.engine.includes("fallback") ? "AI 연결 실패"
    : S.engine.startsWith("baze:") ? S.engine.replace("baze:", "BAZE · ")
    : S.engine.startsWith("solar:") ? S.engine.replace("solar:", "Solar ")
    : S.engine.replace("gemini:", "Gemini ");
}

function toast(text) {
  const t = $("#toast");
  t.textContent = text;
  t.classList.remove("hidden");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => t.classList.add("hidden"), 1800);
}

// 저장된 세션이 있으면 온보딩을 건너뛰고 이전 대화를 다시 그린다
async function restore() {
  const prev = saved.load();
  if (!prev?.session) return;
  try {
    const res = await fetch(`/api/sessions/${prev.session}`);
    if (!res.ok) { saved.clear(); return; }   // 만료·삭제된 세션 → 온보딩부터
    const v = await res.json();
    const msgs = await (await fetch(`/api/sessions/${prev.session}/messages`)).json();
    Object.assign(S, { session: v.session_id, daily: v.daily_mate, active: v.active_character, mode: v.mode,
                       quotaLeft: v.quota_left, quotaLimit: v.quota_limit });
    renderQuota();
    await refreshShop();
    msgs.forEach((m) => (m.role === "user" ? userBubble(m.text)
      : m.role === "divider" ? divider() : mateMessage(m.character, "", [m.text], null)));
    system("이전 대화를 이어서 불러왔어요");
    const chips = [];
    const back = v.return_stack[v.return_stack.length - 1];
    if (back) chips.push({ label: `↩ ${S.chars[back].name}한테 돌아가기`, payload: { target_character: back }, cls: "return" });
    setChips(chips.length ? chips : defaultChips());
  } catch {
    saved.clear();
  }
}

function showMain() {
  $("#onboarding").classList.add("hidden");
  $("#main").classList.remove("hidden");
  $("#top-avatar").classList.remove("hidden");
  $("#change-mate").classList.remove("hidden");
  updateHeader();
}

function defaultChips() {
  return [
    { label: "💸 엄마한테 만원 보내줘", payload: { message: "나 엄마한테 만원 보내줘" } },
    { label: "🍜 밥값 8만원 4명 N빵", payload: { message: "방금 밥값 8만원 4명이서 n빵해줘" } },
    { label: "☕ 커피 참았어 5천원 저축", payload: { message: "오늘 커피 참았어 5천원 비상금박스에 넣어줘" } },
    { label: "💰 월급 통장 쪼개기", payload: { message: "월급 들어왔는데 30만원 비상금으로 쪼개줘" } },
    { label: "🏦 전세대출 Pre-fill 보기", payload: { target_character: "ttokdi", message: "보증금 2억 전세대출 알아보고 있어" } },
    { label: "🛡️ 계약서 체크리스트 · 공공검증", payload: { target_character: "kkeokjeong", message: "자취방 임대차 계약서 체크리스트 확인해줘" } },
  ];
}

// '새 대화': AI 맥락만 끊기(clear=false) 또는 화면까지 지우기(clear=true)
async function resetContext(clear) {
  $("#reset-sheet").classList.add("hidden");
  if (S.busy || !S.session) return;
  try {
    const res = await fetch(`/api/sessions/${S.session}/reset-context?clear=${clear}`, { method: "POST" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const v = await res.json();
    Object.assign(S, { daily: v.daily_mate, active: v.active_character, mode: v.mode });
  } catch (err) {
    toast(`새 대화를 시작하지 못했어요 (${err.message})`);
    return;
  }
  removeTyping();
  if (clear) {
    $("#messages").innerHTML = "";
    S.lastStickerByChar = {};
    showWelcomeHero(S.daily);
  } else {
    divider();
  }
  showView("chat");
  updateHeader();
  if (!clear) system(`${S.chars[S.daily].name}${josa(S.chars[S.daily].name)} 새 대화를 기다리고 있어요`);
  setChips(defaultChips());
}

function showWelcomeHero(charId) {
  const hero = $("#welcome-hero");
  const c = S.chars[charId];
  if (!hero || !c) return;
  const copy = WELCOME_COPY[charId] || { sticker: c.default_sticker, title: `안녕! ${c.name}야`, sub: c.tone };
  $("#wh-img").src = STICKER(copy.sticker);
  $("#wh-title").textContent = copy.title;
  $("#wh-sub").textContent = copy.sub;
  const ex = S.shop?.expression_unlocks?.[charId];
  $("#wh-badge").textContent = ex ? ex.stage : (S.chemiStage || "Lv.1 첫 만남");
  const lockHint = ex
    ? `해금 표정 ${ex.unlocked_count}/${ex.total_count}${ex.locked?.length ? " · 친해지면 😴졸림(Lv.2)·🫠녹초(Lv.3) & 코스튬 개방!" : " · 모든 표정 해금 완료!"}`
    : "친해질수록 새 표정(Lv.2 😴 · Lv.3 🫠)과 전용 코스튬이 열려요";
  $("#wh-meta").textContent = lockHint;
  $("#wh-mascot-btn").textContent = S.mascotMode ? "🧑 인간화 모드로 보기" : "🐾 원래 마스코트 모드로 보기";
  hero.classList.remove("hidden");
  $("#messages").classList.add("hidden");
}

function hideWelcomeHero() {
  const hero = $("#welcome-hero");
  if (hero) hero.classList.add("hidden");
  $("#messages").classList.remove("hidden");
}

function start(dailyId) {
  S.daily = S.active = dailyId;
  S.lastStickerByChar = {};
  showMain();
  renderHome();
  $("#messages").innerHTML = "";
  setChips(defaultChips());
  const after = S.afterStart;
  S.afterStart = null;
  if (after) {
    hideWelcomeHero();
    after();
  } else {
    showWelcomeHero(dailyId);
  }
  $("#input").focus();
}

function showView(name) {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === name));
  $("#view-chat").classList.toggle("hidden", name !== "chat");
  $("#view-board").classList.toggle("hidden", name !== "board");
  $("#view-lounge").classList.toggle("hidden", name !== "lounge");
  $("#view-shop").classList.toggle("hidden", name !== "shop");
  if (name === "board") refreshBoard();
  if (name === "shop") refreshShop();
}

function divider() { push(el("div", "divider", "여기부터 새 대화")); }

function resetConversation() {
  if (S.busy || !confirm("지금 대화를 끝내고 새로 시작할까요? (일상 메이트부터 다시 골라요)")) return;
  saved.clear();
  location.reload();
}

// ---------- 서버 호출 ----------
async function send(payload, echo) {
  if (S.busy) return;
  hideWelcomeHero();
  S.busy = true;
  setComposer(false);
  setChips([]);
  if (echo) userBubble(echo);
  const body = { session_id: S.session, daily_mate: S.daily, message: "", debug: Boolean(S.devMode), ...payload };
  try {
    const res = await fetch("/api/chat/stream", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (res.status === 429) { system((await res.json()).detail); return; }
    if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);
    await readSSE(res.body, onEvent);
  } catch (err) {
    removeTyping();
    system(`연결이 잠깐 끊겼어요 (${err.message})`);
  } finally {
    S.busy = false;
    setComposer(true);
  }
}

async function readSSE(stream, handler) {
  const reader = stream.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const raw = buf.slice(0, i);
      buf = buf.slice(i + 2);
      let event = "message", data = "";
      raw.split("\n").forEach((line) => {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      });
      handler(event, data ? JSON.parse(data) : {});
    }
  }
}

function onEvent(event, data) {
  if (event === "session") {
    const isNew = !S.session;
    S.session = data.session_id;
    saved.store();
    // 새 세션은 서버 기본값(인간화)으로 시작하므로, 마스코트로 보던 사람은 서버에도 맞춰 둔다
    if (isNew && S.mascotMode) {
      fetch(`/api/sessions/${S.session}/mascot/toggle`, { method: "POST" })
        .then((r) => (r.ok ? r.json() : null)).then((d) => d && applyShopData(d)).catch(() => {});
    }
  }
  else if (event === "typing") showTyping(data.character);
  else if (event === "bridge") {
    removeTyping();
    mateMessage(data.from_character, data.bridge.action_narration, [data.bridge.bubble], null);
    if (data.reason !== "mate_change") {
      system(`${S.chars[data.to_character].name}${josa(S.chars[data.to_character].name)} 대화에 들어왔어요`);
    }
    S.active = data.to_character;
    if (data.reason === "mate_change") S.daily = data.to_character;
    S.mode = data.reason === "mate_change" ? "daily" : "specialist";
    updateHeader();
  } else if (event === "turn") {
    removeTyping();
    renderTurn(data);
  } else if (event === "error") {
    removeTyping();
    system(`오류: ${data.detail}`);
  }
}

// ---------- 그리기 ----------
function renderTurn(r) {
  if (r.handoff?.reason === "mate_change") {
    system(`이제 ${S.chars[r.daily_mate].name}${josa(S.chars[r.daily_mate].name)} 내 일상 메이트예요`);
  }
  S.daily = r.daily_mate;
  S.active = r.active_character;
  saved.store();
  S.mode = r.mode;
  S.quotaLeft = r.quota_left;
  S.quotaLimit = r.quota_limit;
  S.lastTokenCost = r.token_cost || 0;
  S.lastTokenLabel = r.token_label || "";
  S.taskGrace = Boolean(r.task_grace);
  S.chemiStage = r.chemi_stage || "";
  renderQuota();
  if (r.engine !== "trigger-template") S.engine = r.engine;
  if (r.handoff && !r.handoff.bridge && r.handoff.reason === "daily") system("일상 대화창으로 돌아왔어요");
  updateHeader();

  if (r.engine.includes("fallback")) {
    const why = r.guardrail_notes.find((n) => n.startsWith("LLM 오류")) || "";
    const hint = why.includes("HTTP 429") ? "AI 사용 한도에 걸렸어요. 잠시 후 다시 보내주세요."
      : /HTTP 50[0-4]/.test(why) ? "AI 서버가 잠깐 붐벼요. 조금 뒤 다시 보내주세요."
      : why.includes("Timeout") ? "AI 응답이 너무 늦어요. 다시 보내주세요."
      : "AI 응답에 실패했어요.";
    system(`⚠ ${hint}`);
    console.warn(why);
  }
  const t = r.turn;
  // 감정 표정 매칭 노출 + 직전 턴과 동일한 스티커 연속 도배만 방지 (첫 인사·전환·알림·긴급은 항상 표시)
  const id = r.active_character;
  let sticker = t.sticker_id || S.chars[id].default_sticker;
  if (r.notification) {
    sticker = PIC[r.notification.status === "done" ? "done" : r.notification.tone][id];
  } else if (r.handoff && r.handoff.reason !== "daily" && sticker === S.chars[id].default_sticker) {
    sticker = PIC.enter[id];
  }
  const urgentOrSpecial = Boolean(r.notification || r.handoff || r.newly_unlocked?.length || t.handoff_cta === "report_112");
  if (!urgentOrSpecial && S.lastStickerByChar[id] === sticker) {
    sticker = null;
  } else if (sticker) {
    S.lastStickerByChar[id] = sticker;
  }
  const col = mateMessage(r.active_character, t.action_narration, t.reply_bubbles, sticker);
  if (r.comparison) col.appendChild(comparisonCard(r.comparison, t.reply_bubbles));
  if (r.knowledge_sources?.length || r.comparison?.basis) {
    col.appendChild(sourcePanel(r.knowledge_sources || [], r.comparison?.basis || ""));
  }
  if (t.tool_call) col.appendChild(toolCard(t.tool_call));
  if (t.handoff_cta && t.handoff_cta !== "none") col.appendChild(ctaCard(t.handoff_cta));
  if (r.offer) col.appendChild(offerCard(r.offer));
  if (t.subscription_offer) col.appendChild(subscriptionCard(t.subscription_offer));
  if (S.devMode && r.trace) col.appendChild(tracePanel(r.trace));
  if (t.checklist_add) system(`📝 과업 보드에 추가: ${t.checklist_add}`);
  if (r.newly_unlocked?.length) {
    system(`🎉 호감도 달성 해금: ${r.newly_unlocked.join(" · ")}`);
    refreshShop();
  }
  if (r.memory_saved?.length) {
    system(`🧠 기억 노트 저장: ${r.memory_saved.map((m) => m.summary).join(" · ")}`);
    refreshMemory();
  }
  if (r.notification) refreshTriggers();

  const chips = [];
  if (r.notification?.status === "opened") {
    // 알림에서 이어진 대화: 1탭 행동 칩
    ["proceed", "later", "stop"].forEach((a) => chips.push({
      label: ACTION_LABEL[a], payload: { notification_id: r.notification.id, notification_action: a },
      cls: a === "proceed" ? "return" : "",
    }));
    setChips(chips);
    return;
  }
  if (r.return_to) {
    const back = S.chars[r.return_to];
    chips.push({ label: `↩ ${back.name}한테 돌아가기`, payload: { target_character: r.return_to }, cls: "return" });
  }
  if (!r.offer) t.suggested_replies.forEach((s) => chips.push({ label: s, payload: { message: s } }));
  setChips(chips);
}

function sourcePanel(sources, calcBasis) {
  const det = el("details", "source-panel");
  const label = sources.length
    ? `어떤 정보를 참고했나요? (${sources.length})`
    : "계산 기준 확인";
  det.appendChild(el("summary", "", label));
  const body = el("div", "source-body");
  body.appendChild(el("p", "source-note", "아래는 답변 생성에 참고된 지식 카드예요. 자료가 연결되어 있어도 답변 전체가 공식 검증됐음을 보장하지는 않아요."));
  sources.forEach((s) => {
    const item = el("div", "source-item");
    const head = el("div", "source-head");
    head.appendChild(el("b", "", s.title));
    if (s.as_of) head.appendChild(el("span", "source-tag", s.as_of));
    item.appendChild(head);
    const meta = [];
    if (s.review_status === "internal_draft") meta.push("프로젝트 정리 기준 (공식 약관 최종 확인 필요)");
    else if (s.review_status) meta.push(s.review_status);
    if (s.source_name) meta.push(`출처: ${s.source_name}`);
    if (meta.length) item.appendChild(el("div", "source-meta", meta.join(" · ")));
    if (s.memory_inputs?.length) {
      item.appendChild(el("div", "source-meta", `반영된 기억 조건: ${s.memory_inputs.join(", ")}`));
    }
    if (s.applicable_conditions?.length) {
      item.appendChild(el("div", "source-meta", `적용 조건: ${s.applicable_conditions.join(" / ")}`));
    }
    if (s.caution) item.appendChild(el("div", "source-caution", `주의: ${s.caution}`));
    if (s.source_url && /^https:\/\//.test(s.source_url)) {
      const a = document.createElement("a");
      a.className = "source-link";
      a.href = s.source_url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = "공식 안내 보기 ↗";
      item.appendChild(a);
    }
    body.appendChild(item);
  });
  if (calcBasis) {
    const calc = el("div", "source-item");
    calc.appendChild(el("b", "", "계산 근거"));
    calc.appendChild(el("div", "source-meta", calcBasis));
    body.appendChild(calc);
  }
  det.appendChild(body);
  return det;
}

function tracePanel(tr) {
  const det = el("details", "trace-panel");
  const tokIn = tr.input_tokens == null ? "측정 불가" : String(tr.input_tokens);
  const tokOut = tr.output_tokens == null ? "측정 불가" : String(tr.output_tokens);
  const sum = el("summary", "", `AI Processing Trace · ${tr.route.domain} · ${tr.latency_ms}ms`);
  det.appendChild(sum);
  const list = el("ol", "trace-steps");
  const add = (num, title, lines) => {
    const li = el("li");
    li.appendChild(el("b", "", `${num} ${title}`));
    lines.filter(Boolean).forEach((ln) => li.appendChild(el("span", "", ln)));
    list.appendChild(li);
  };
  add("01", "입력 처리", [
    `마스킹 결과: ${tr.masked_input || "(없음)"}`,
    `감지 PII 유형: ${tr.pii_detected?.length ? tr.pii_detected.join(", ") : "없음"}`,
  ]);
  add("02", "의도 분류", [
    `${tr.route.domain} (신뢰도 ${Number(tr.route.confidence).toFixed(2)}, ${tr.route.source})`,
    tr.route.risk_tags?.length ? `위험 태그: ${tr.route.risk_tags.join(", ")}` : "",
  ]);
  const fromName = S.chars[tr.from_character]?.name || tr.from_character;
  const toName = S.chars[tr.to_character]?.name || tr.to_character;
  const roleLine = tr.from_character !== tr.to_character
    ? `${fromName} → ${toName} (${tr.switch_reason || tr.mode})`
    : `${toName} 유지 (${tr.mode} · ${tr.situation})`;
  add("03", "전문 역할 배정", [roleLine]);
  add("04", "금융 지식 검색", tr.knowledge_cards?.length
    ? tr.knowledge_cards.map((k) => `${k.id} · ${k.title}`)
    : ["참조한 지식 카드 없음"]);
  add("05", "응답 검수 (L4)", tr.guardrail_notes?.length
    ? tr.guardrail_notes
    : ["교정·차단 사항 없음"]);
  add("06", "실행 결과", [
    `엔진: ${tr.engine} · 모델 호출: ${tr.llm_calls}회`,
    `토큰(입력/출력): ${tokIn} / ${tokOut}`,
    `응답 소요시간: ${tr.latency_ms}ms`,
  ]);
  det.appendChild(list);
  return det;
}

function mateMessage(charId, narration, bubbles, stickerId) {
  const c = S.chars[charId];
  const row = el("div", "row");
  row.appendChild(img(AVATAR(charId), "avatar"));
  const col = el("div", "col");
  col.appendChild(el("div", "who", c.name));
  if (narration) col.appendChild(el("div", "narr", `(${narration})`));
  bubbles.forEach((b) => col.appendChild(el("div", "bubble", b)));
  if (stickerId) {
    const urgent = /_(panic|shock|awake|sweat|strict)$/.test(stickerId);
    const animCls = urgent ? "tremble" : "wiggle";
    const st = img(STICKER(stickerId), `sticker ${animCls}`);
    st.title = "탭하면 다시 흔들려요";
    st.onclick = () => {
      st.classList.remove("wiggle", "tremble");
      void st.offsetWidth;
      st.classList.add(animCls);
    };
    col.appendChild(st);
  }
  row.appendChild(col);
  push(row);
  return col;
}

function userBubble(text) {
  const row = el("div", "row me");
  row.appendChild(el("div", "bubble", text));
  push(row);
}

function system(text) { push(el("div", "system", text)); }

function showTyping(charId) {
  removeTyping();
  const c = S.chars[charId];
  const row = el("div", "row typing");
  row.id = "typing";
  row.appendChild(img(AVATAR(charId), "avatar"));
  const col = el("div", "col");
  col.appendChild(el("div", "who", `${c.name} 입력 중`));
  const b = el("div", "bubble");
  b.innerHTML = '<span class="dot"></span><span class="dot"></span><span class="dot"></span>';
  col.appendChild(b);
  row.appendChild(col);
  push(row);
}

function removeTyping() { $("#typing")?.remove(); }

function offerCard(o) {
  const card = el("div", `card${o.urgent ? " urgent" : ""}`);
  card.appendChild(el("div", "tag", `${o.urgent ? "⚠ 잠깐! " : ""}전문 ${o.area} · ${o.area_name}`));
  if (o.reason) card.appendChild(el("div", "offer-reason", o.reason));

  const items = Array.isArray(o.context_items) ? o.context_items : [];
  const editors = [];
  let editOpen = false;
  let editBox = null;
  let summaryList = null;

  if (items.length) {
    const wrap = el("div", "handoff-box");
    wrap.appendChild(el("div", "handoff-head", "현재까지 확인한 상담 내용"));
    summaryList = el("ul", "handoff-list");
    items.forEach((it) => {
      const li = el("li");
      const line = `${it.label}: ${it.value}`;
      li.appendChild(el("span", "handoff-txt", line));
      li.appendChild(el("em", `handoff-src${it.ephemeral ? " eph" : ""}`, it.ephemeral ? "이번 대화 · 저장 안 함" : "기억 노트"));
      summaryList.appendChild(li);
      editors.push({ label: it.label, value: it.value, keep: true });
    });
    wrap.appendChild(summaryList);

    editBox = el("div", "handoff-edit hidden");
    editors.forEach((st, idx) => {
      const row = el("div", "handoff-edit-row");
      const chk = document.createElement("input");
      chk.type = "checkbox";
      chk.checked = true;
      chk.ariaLabel = `${st.label} 포함`;
      const inp = document.createElement("input");
      inp.type = "text";
      inp.value = st.value;
      inp.maxLength = 60;
      inp.ariaLabel = `${st.label} 내용`;
      chk.onchange = () => { st.keep = Boolean(chk.checked); inp.disabled = !st.keep; };
      inp.oninput = () => { st.value = inp.value; };
      row.append(chk, el("span", "handoff-edit-lbl", st.label), inp);
      editBox.appendChild(row);
    });
    wrap.appendChild(editBox);
    card.appendChild(wrap);
  }

  const btns = el("div", "btns");
  let editBtn = null;
  if (items.length) {
    editBtn = el("button", "btn ghost", "내용 수정");
    editBtn.onclick = () => {
      editOpen = !editOpen;
      editBox.classList.toggle("hidden", !editOpen);
      summaryList.classList.toggle("hidden", editOpen);
      editBtn.textContent = editOpen ? "미리보기" : "내용 수정";
    };
  }
  const yes = el("button", `btn primary${o.urgent ? " urgent" : ""}`, o.label);
  const no = el("button", "btn ghost", "괜찮아");
  yes.onclick = () => {
    disable(card);
    const payload = { accept_offer: true };
    if (items.length) {
      payload.handoff_context = editors
        .filter((st) => st.keep && st.value.trim())
        .map((st) => `${st.label}: ${st.value.trim()}`);
    }
    send(payload, o.label);
  };
  no.onclick = () => { disable(card); send({ decline_offer: true, message: "괜찮아, 다음에" }, "괜찮아, 다음에"); };
  if (editBtn) btns.append(editBtn);
  btns.append(yes, no);
  card.appendChild(btns);
  return card;
}

// 비교표: 숫자는 모델이 아니라 계산 엔진(팀 공통 상품 기준표)이 만든다. 추천 표시 없이 나란히 두고 고르는 건 사용자
function comparisonCard(c, bubbles = []) {
  const card = el("div", "card compare");
  card.appendChild(el("div", "tag", `🧮 ${c.title}`));
  const opts = el("div", "cmp-opts");
  c.columns.forEach((name, i) => {
    const box = el("div", "cmp-opt");
    box.appendChild(el("b", "", name));
    const dl = el("dl");
    c.rows.forEach((row) => {
      dl.appendChild(el("dt", "", row.label));
      dl.appendChild(el("dd", "", row.values[i] ?? "-"));
    });
    box.appendChild(dl);
    opts.appendChild(box);
  });
  card.appendChild(opts);
  // 메이트가 이미 같은 질문을 말했으면 카드에서는 다시 묻지 않는다
  if (c.ask && !bubbles.some((t) => t.includes(c.ask))) card.appendChild(el("div", "cmp-ask", c.ask));
  if (c.notices?.length) {
    const ul = el("ul", "cmp-notes");
    c.notices.forEach((n) => ul.appendChild(el("li", "", n)));
    card.appendChild(ul);
  }
  card.appendChild(el("div", "cmp-basis", `계산 엔진 결과 · ${c.basis}`));
  return card;
}

function toolCard(tool) {
  const card = el("div", "card");
  card.appendChild(el("div", "tag", `🔒 ${TOOL[tool.name] || tool.name} · 본인 확인 후 실행`));
  card.appendChild(el("div", "", tool.summary));
  if (tool.prefill?.fields?.length) {
    const box = el("div", "prefill-preview");
    tool.prefill.fields.slice(0, 3).forEach((f) => {
      const line = el("div", "pf-line");
      const valText = f.value ? f.value : (f.suggestions?.length ? "직접 선택 · 자동완성" : "직접 입력");
      line.append(
        el("span", "pf-lbl", f.label),
        el("b", `pf-val${f.value ? "" : " empty"}`, valText),
        el("span", `pf-src ${f.value ? f.source : "pick"}`, f.value ? f.source_label : "선택 필요"),
      );
      box.appendChild(line);
    });
    card.appendChild(box);
  }
  const btns = el("div", "btns");
  const ok = el("button", "btn primary", tool.prefill ? "사전 입력 확인 · 수정" : "확인하고 실행");
  const skip = el("button", "btn ghost", "다음에");
  ok.onclick = () => {
    if (tool.prefill) {
      openPrefillSheet(tool.prefill, () => {
        disable(card);
        system(`✅ ${tool.prefill.title} 확인 완료 (시연용 화면이에요. 실제 앱에선 본인 인증 후 실행돼요.)`);
      }, tool.name);
    } else {
      disable(card);
      system("시연용 화면이에요. 실제 앱에선 여기서 본인 인증 후 실행돼요.");
    }
  };
  skip.onclick = () => disable(card);
  btns.append(ok, skip);
  card.appendChild(btns);
  return card;
}

function ctaCard(name) {
  const c = CTA[name];
  const card = el("div", `card${c.urgent ? " urgent" : ""}`);
  card.appendChild(el("div", "tag", c.tag));
  card.appendChild(el("div", "", c.text));
  if (c.links?.length) {
    const grid = el("div", "cta-links");
    c.links.forEach((lk) => {
      const item = el("button", "cta-link");
      item.type = "button";
      item.append(el("strong", "", lk.label), el("span", "", lk.desc));
      item.onclick = () => system(`🔗 [${lk.label}] ${lk.desc} — 시연용 화면이에요. 실제 앱에서는 공식 공공기관 검증 페이지·상담으로 연결돼요.`);
      grid.appendChild(item);
    });
    card.appendChild(grid);
    return card;
  }
  const btn = el("button", `btn primary${c.urgent ? " urgent" : ""}`, c.btn);
  btn.onclick = async () => {
    if (name === "oneshot" && S.session) {
      try {
        const res = await fetch(`/api/sessions/${S.session}/prefill/oneshot_limit_check`);
        if (res.ok) {
          openPrefillSheet(await res.json(), () => system("시연용 화면이에요. 실제 앱에선 공식 원샷한도조회 화면으로 넘겨요."), "oneshot_limit_check");
          return;
        }
      } catch { /* 폴백 */ }
    }
    system("시연용 화면이에요. 실제 앱에선 공식 화면으로 이동해요.");
  };
  card.appendChild(btn);
  return card;
}

const PF_ICON = { mock_bank: "🏦", memory_note: "🧠", chat_context: "💬", trigger_slot: "🔔" };

async function openPrefillDirect(toolName) {
  try {
    let res = S.session ? await fetch(`/api/sessions/${S.session}/prefill/${toolName}`) : null;
    if (!res || !res.ok) {
      res = await fetch(`/api/prefill/preview/${toolName}`);
    }
    if (!res.ok) { toast("사전 입력 초안을 불러오지 못했어요"); return; }
    const payload = await res.json();
    openPrefillSheet(payload, () => {
      toast(`✅ ${payload.title} 확인 완료 (데모)`);
    }, toolName);
  } catch {
    toast("사전 입력 초안을 불러오지 못했어요");
  }
}

function openPrefillSheet(payload, onConfirm, toolName = "") {
  $("#prefill-title").textContent = payload.title;
  $("#prefill-sub").textContent = payload.disclaimer || "";
  $("#pf-scope-ai").textContent = payload.scope_ai || "대화·기억·보유 계좌 기반 초안 채움 (클릭해 수정)";
  $("#pf-scope-user").textContent = payload.scope_user || "최종 조건 확인 · 약관 동의 · 본인 인증 및 공식 심사";
  $("#prefill-consent-text").textContent = payload.consent_text || "위 입력 내용을 직접 확인했고, 공식 확인 단계로 진행할게요.";
  const consent = $("#prefill-consent");
  const confirmBtn = $("#prefill-confirm");
  const statusBar = $("#pf-status-bar");
  const finalLabel = payload.confirm_label || "본인 확인 후 실행 (데모)";
  consent.checked = false;
  confirmBtn.textContent = finalLabel;
  confirmBtn.disabled = true;

  const box = $("#prefill-fields");
  box.innerHTML = "";
  const closeAllPops = () => box.querySelectorAll(".pf-autofill").forEach((p) => p.classList.add("hidden"));
  const syncConfirmState = () => {
    const reqInputs = [...box.querySelectorAll("input[data-required='true']")];
    const missing = reqInputs.filter((i) => !i.value.trim());
    const filled = payload.fields.length - [...box.querySelectorAll("input")].filter((i) => !i.value.trim()).length;
    if (statusBar) {
      if (missing.length > 0) {
        statusBar.className = "pf-status-bar need";
        statusBar.textContent = `✨ AI가 ${filled}/${payload.fields.length}칸 미리 채웠어요 · 필수 ${missing.length}칸을 아래에서 선택·입력해 주세요`;
      } else if (!consent.checked) {
        statusBar.className = "pf-status-bar check";
        statusBar.textContent = `✅ 모든 항목 입력 완료 (${filled}/${payload.fields.length}) · 아래 확인 체크박스만 누르면 실행돼요`;
      } else {
        statusBar.className = "pf-status-bar ready";
        statusBar.textContent = "🚀 본인 확인 준비 완료! 아래 버튼을 눌러 진행하세요";
      }
    }
    if (missing.length > 0) {
      confirmBtn.disabled = true;
      confirmBtn.textContent = `필수 항목 ${missing.length}개 선택 필요`;
    } else if (!consent.checked) {
      confirmBtn.disabled = true;
      confirmBtn.textContent = "아래 확인 체크 후 실행";
    } else {
      confirmBtn.disabled = false;
      confirmBtn.textContent = finalLabel;
    }
  };
  consent.onchange = syncConfirmState;

  const localDraft = toolName ? S.localDrafts[toolName] : null;
  payload.fields.forEach((f) => {
    const restored = localDraft?.values?.[f.label];
    const origValue = (restored && restored !== f.value) ? restored : (f.value || "");
    const isRestored = Boolean(restored && restored !== f.value) || f.source_label === "중간 저장 복원";
    const row = el("div", "pf-field");
    const head = el("div", "pf-field-head");
    const lbl = el("span", "pf-label");
    lbl.textContent = f.label;
    if (f.required !== false) lbl.appendChild(el("em", "pf-req", " *"));
    const srcLabel = isRestored ? "중간 저장 복원" : (origValue ? f.source_label : "직접 선택");
    const srcCls = isRestored ? "memory_note" : (origValue ? f.source : "pick");
    const badge = el("span", `pf-src ${srcCls}`, srcLabel);
    head.append(lbl, badge);

    const wrap = el("div", `pf-input-wrap${origValue ? " is-prefilled" : " is-empty"}`);
    const input = el("input");
    input.type = "text";
    input.value = origValue;
    input.placeholder = f.placeholder || `${f.label} 입력`;
    input.dataset.label = f.label;
    input.dataset.required = f.required === false ? "false" : "true";
    input.autocomplete = "off";

    const actions = el("div", "pf-input-actions");
    const clearBtn = el("button", `pf-mini-btn clear${origValue ? "" : " hidden"}`, "✕");
    clearBtn.type = "button";
    clearBtn.setAttribute("aria-label", `${f.label} 지우기`);
    actions.appendChild(clearBtn);

    const hasSug = Array.isArray(f.suggestions) && f.suggestions.length > 0;
    let sugBtn = null;
    let pop = null;
    let quickPicks = null;
    const pickSuggestion = (s) => {
      input.value = s.value;
      wrap.classList.remove("is-empty", "is-edited");
      wrap.classList.add("is-prefilled");
      badge.className = `pf-src ${s.source || "mock_bank"}`;
      badge.textContent = s.source_label || "자동완성";
      clearBtn.classList.remove("hidden");
      if (sugBtn) sugBtn.textContent = "변경 ▾";
      if (pop) pop.classList.add("hidden");
      if (quickPicks) {
        quickPicks.querySelectorAll(".pf-qchip").forEach((c) => c.classList.toggle("on", c.dataset.val === s.value));
      }
      syncConfirmState();
    };

    if (hasSug) {
      sugBtn = el("button", "pf-mini-btn sug", origValue ? "변경 ▾" : "후보 보기 ▾");
      sugBtn.type = "button";
      actions.appendChild(sugBtn);

      pop = el("div", "pf-autofill hidden");
      const popHead = el("div", "pf-af-head");
      popHead.append(el("span", "pf-af-title", "✦ iM 메이트 자동완성"), el("span", "pf-af-sub", "탭해서 채우기"));
      pop.appendChild(popHead);
      f.suggestions.forEach((s) => {
        const opt = el("button", "pf-opt");
        opt.type = "button";
        const ico = el("span", "pf-opt-ico", PF_ICON[s.source] || "✦");
        const body = el("span", "pf-opt-body");
        body.append(el("b", "", s.value));
        if (s.hint) body.append(el("small", "", s.hint));
        const tag = el("span", `pf-src ${s.source || "mock_bank"}`, s.source_label || "제안");
        opt.append(ico, body, tag);
        opt.onmousedown = (ev) => ev.preventDefault();
        opt.onclick = () => pickSuggestion(s);
        pop.appendChild(opt);
      });

      // 빈칸(선택 필요) 항목은 인풋 바로 아래에 1탭 선택 칩을 노출해 헤매지 않게 유도
      if (!origValue) {
        quickPicks = el("div", "pf-quick-picks");
        f.suggestions.forEach((s) => {
          const chip = el("button", "pf-qchip", `${PF_ICON[s.source] || "✦"} ${s.value}`);
          chip.type = "button";
          chip.dataset.val = s.value;
          if (s.hint) chip.title = s.hint;
          chip.onclick = () => pickSuggestion(s);
          quickPicks.appendChild(chip);
        });
      }
    }

    const updateState = () => {
      const val = input.value.trim();
      clearBtn.classList.toggle("hidden", !val);
      if (sugBtn) sugBtn.textContent = val ? "변경 ▾" : "후보 보기 ▾";
      if (quickPicks) {
        quickPicks.querySelectorAll(".pf-qchip").forEach((c) => c.classList.toggle("on", c.dataset.val === val));
      }
      if (!val) {
        wrap.classList.remove("is-prefilled", "is-edited");
        wrap.classList.add("is-empty");
        badge.className = "pf-src pick";
        badge.textContent = "직접 선택";
        if (pop && !quickPicks) { closeAllPops(); pop.classList.remove("hidden"); }
      } else if (val !== origValue) {
        wrap.classList.remove("is-prefilled", "is-empty");
        wrap.classList.add("is-edited");
        badge.className = "pf-src edited";
        badge.textContent = "직접 수정됨";
      } else {
        wrap.classList.remove("is-empty", "is-edited");
        wrap.classList.add("is-prefilled");
        badge.className = `pf-src ${f.source}`;
        badge.textContent = f.source_label;
      }
      syncConfirmState();
    };

    input.onfocus = () => {
      closeAllPops();
      if (pop && !input.value.trim() && !quickPicks) pop.classList.remove("hidden");
    };
    input.oninput = updateState;
    clearBtn.onclick = () => {
      input.value = "";
      updateState();
      input.focus();
    };
    if (sugBtn && pop) {
      sugBtn.onmousedown = (ev) => ev.preventDefault();
      sugBtn.onclick = () => {
        const wasHidden = pop.classList.contains("hidden");
        closeAllPops();
        if (wasHidden) pop.classList.remove("hidden");
      };
    }

    wrap.append(input, actions);
    row.append(head, wrap);
    if (quickPicks) row.appendChild(quickPicks);
    if (pop) row.appendChild(pop);
    box.appendChild(row);
  });

  box.onmousedown = (e) => { if (!e.target.closest(".pf-field")) closeAllPops(); };
  S.prefillDone = onConfirm || null;
  S.prefillTool = toolName || "";
  S.prefillTitle = payload.title || "";
  $("#prefill-sheet").classList.remove("hidden");
  syncConfirmState();
}

async function closePrefillWithDraftSave() {
  const sheet = $("#prefill-sheet");
  if (!sheet || sheet.classList.contains("hidden")) return;
  const inputs = [...$("#prefill-fields").querySelectorAll("input")];
  const values = {};
  let filled = 0;
  inputs.forEach((inp) => {
    const k = inp.dataset.label || "";
    const v = inp.value.trim();
    if (k && v) { values[k] = v; filled += 1; }
  });
  const total = inputs.length;
  const tool = S.prefillTool || "";
  const title = S.prefillTitle || TOOL[tool] || "사전 입력";
  sheet.classList.add("hidden");

  if (tool && total > 0) {
    const now = new Date();
    const updatedAt = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    S.localDrafts[tool] = { tool, title, values, filled, total, updated_at: updatedAt };
    if (S.session) {
      try {
        const res = await fetch(`/api/sessions/${S.session}/prefill/draft`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ tool, title, values, filled, total, updated_at: updatedAt }),
        });
        if (res.ok) {
          const d = await res.json();
          if (d.journeys) renderJourneys(d.journeys);
        }
      } catch { /* 로컬 초안은 유지 */ }
    }
    toast(`💾 '${title}' ${filled}/${total}칸 중간 저장됐어요 · 과업 보드에서 이어서 할 수 있어요`);
  }
}

async function confirmPrefill() {
  const inputs = [...$("#prefill-fields").querySelectorAll("input")];
  const submittedValues = {};
  inputs.forEach((inp) => {
    const k = inp.dataset.label || "";
    const v = inp.value.trim();
    if (k && v) submittedValues[k] = v;
  });
  const tool = S.prefillTool || "";
  const title = S.prefillTitle || TOOL[tool] || "iM뱅크 공식 실행";
  $("#prefill-sheet").classList.add("hidden");
  if (tool) delete S.localDrafts[tool];
  let latestJourneys = S.journeys || [];
  if (S.session) {
    try {
      const res = await fetch(`/api/sessions/${S.session}/prefill/confirm`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tool }),
      });
      if (res.ok) {
        const q = await res.json();
        S.quotaLeft = q.quota_left;
        S.quotaLimit = q.quota_limit;
        S.lastTokenCost = q.token_cost || 0;
        S.lastTokenLabel = q.token_label || "";
        S.taskGrace = Boolean(q.task_grace);
        renderQuota();
        if (q.journeys) {
          latestJourneys = q.journeys;
          renderJourneys(q.journeys);
        }
      }
    } catch { /* 무시 */ }
  }
  const done = S.prefillDone;
  S.prefillDone = null;
  S.prefillTool = "";
  if (done) done();
  openImBankScreen({ mode: "prefill", tool, title, values: submittedValues, journeys: latestJourneys });
}

function setChips(items) {
  const box = $("#chips");
  box.innerHTML = "";
  items.forEach((it) => {
    const b = el("button", `chip${it.cls ? " " + it.cls : ""}`, it.label);
    b.onclick = () => send(it.payload, it.payload.message || it.label);
    box.appendChild(b);
  });
}

function updateHeader() {
  const c = S.chars[S.active];
  $("#top-avatar").src = AVATAR(c.id);
  const eqId = S.equippedCostumes?.[c.id];
  const eqItem = S.shop?.items?.find((i) => i.id === eqId);
  const lookTag = S.mascotMode ? "마스코트" : (eqItem ? eqItem.badge : "");
  $("#top-name").textContent = lookTag ? `${c.name} · ${lookTag}` : c.name;
  const stageSuffix = S.chemiStage ? ` · ${S.chemiStage}` : "";
  $("#top-sub").textContent = S.mode === "specialist"
    ? `전문 ${c.area} · ${c.area_name}${stageSuffix}`
    : `내 일상 메이트${stageSuffix} · ${c.tone}`;
  $("#back-daily").classList.toggle("hidden", S.mode !== "specialist");
  if (S.mode === "specialist") $("#back-daily").textContent = `전문 ${c.area} · ${c.area_name} 상담 중  ·  일상 대화로 돌아가기 ›`;
  $("#engine").textContent = engineLabel();
  renderQuota();
}

function renderQuota() {
  const bar = $("#token-meter");
  if (!bar) return;
  if (S.quotaLeft === null || S.quotaLeft === undefined || !S.quotaLimit) {
    bar.classList.add("hidden");
    return;
  }
  const remainPct = Math.max(0, Math.min(100, Math.round((S.quotaLeft / S.quotaLimit) * 100)));
  const stateTxt = S.taskGrace ? "과업 마무리 보장 중"
    : remainPct >= 60 ? "여유"
    : remainPct >= 25 ? "보통"
    : remainPct > 0 ? "거의 다 썼어요"
    : "잠시 쉬는 중";
  $("#tm-label").textContent = `오늘 메이트 에너지 · ${stateTxt} (${remainPct}%)`;
  $("#tm-delta").textContent = S.lastTokenLabel || "혜택 탭에서 메이트 꾸미기";
  $("#tm-fill").style.width = `${remainPct}%`;
  bar.classList.toggle("warn", remainPct > 0 && remainPct < 30);
  bar.classList.toggle("full", remainPct === 0);
  bar.classList.toggle("grace", S.taskGrace);
  bar.classList.remove("hidden");
}

function applyShopVisuals() {
  const chat = $("#screen-chat");
  if (!chat) return;
  chat.classList.remove("theme-mint-night", "theme-warm-cream", "theme-hanji");
  if (S.equippedThemeClass) chat.classList.add(S.equippedThemeClass);
  if (S.active && S.chars[S.active]) {
    updateHeader();
    if (!$("#welcome-hero")?.classList.contains("hidden")) showWelcomeHero(S.active);
  }
  renderHome();
}

async function refreshShop() {
  if (!S.session) {
    renderShopEmpty();
    return;
  }
  try {
    const res = await fetch(`/api/sessions/${S.session}/shop`);
    if (!res.ok) return;
    applyShopData(await res.json());
  } catch { /* 무시 */ }
}

function applyShopData(data) {
  S.shop = data;
  S.quotaLeft = data.quota_left;
  S.quotaLimit = data.quota_limit;
  const th = data.items.find((i) => i.id === data.equipped_theme);
  const cs = data.items.find((i) => i.id === data.equipped_costume);
  S.equippedThemeClass = th ? th.theme_class : "";
  S.equippedCostumeBadge = cs ? cs.badge : "";
  S.equippedCostumes = data.equipped_costumes || {};
  S.mascotMode = Boolean(data.mascot_mode);
  lookPref.store(S.mascotMode);
  applyShopVisuals();
  renderQuota();

  const ptsTxt = `${data.leaves} P`;
  $("#shop-points").textContent = ptsTxt;
  const chatPts = $("#chat-shop-points");
  if (chatPts) chatPts.textContent = ptsTxt;
  const perkBtn = $("#perk-toggle");
  if (perkBtn) {
    perkBtn.textContent = data.im_perk_active ? "🌟 iM 주거래 우대 적용 중 (에너지 2배)" : "🌟 iM 주거래 우대 체험 (에너지 2배)";
    perkBtn.classList.toggle("perk-on", data.im_perk_active);
  }
  const mascotTxt = S.mascotMode
    ? "🐾 원래 마스코트 모드 적용 중 (클릭해 인간화로)"
    : "🐾 원래 마스코트 모드 켜기 (Lv.1~ 무료)";
  ["#mascot-toggle", "#chat-mascot-toggle"].forEach((sel) => {
    const mBtn = $(sel);
    if (!mBtn) return;
    mBtn.textContent = mascotTxt;
    mBtn.classList.toggle("perk-on", S.mascotMode);
  });

  const makeBtnLabel = (it) => (
    it.kind === "energy" ? `${it.price} P 선물`
      : it.equipped ? "착용 중"
      : it.owned ? "착용하기"
      : it.price === 0 ? `케미 ${it.chemi_required} · 초대 ${it.invite_required}`
      : `${it.price} P 교환`
  );

  const buildShopRow = (it) => {
    const row = el("div", `shop-item${it.equipped ? " on" : ""}`);
    if (it.kind === "costume" && it.asset_key) {
      row.appendChild(img(`/assets/costumes/${it.asset_key}/avatar.jpg?${ASSET_VER}`, "shop-thumb"));
    }
    const info = el("div", "shop-info");
    const head = el("div", "shop-row-head");
    head.append(el("span", "mem-cat", it.badge), el("b", "", it.name));
    info.append(head, el("span", "shop-desc", it.desc));
    if (it.kind === "costume" && it.chemi_required > 0) {
      const pct = Math.min(100, Math.round(((it.chemi_current || 0) / it.chemi_required) * 100));
      const prog = el("div", "shop-prog");
      prog.append(
        el("span", "shop-prog-txt", it.chemi_unlocked
          ? "🎉 케미 달성 무료 해금 완료!"
          : `${S.chars[it.character]?.name || ""} 케미 ${it.chemi_current || 0}/${it.chemi_required}`),
      );
      const track = el("div", "shop-prog-track");
      const fill = el("i");
      fill.style.width = `${pct}%`;
      track.appendChild(fill);
      prog.appendChild(track);
      info.appendChild(prog);
    }
    const btn = el("button", `shop-btn${it.equipped ? " on" : ""}`, makeBtnLabel(it));
    btn.onclick = () => useShopItem(it.id);
    row.append(info, btn);
    return row;
  };

  const box = $("#shop-list");
  if (box) {
    box.innerHTML = "";
    data.items.forEach((it) => box.appendChild(buildShopRow(it)));
  }

  const cGrid = $("#chat-costume-grid");
  if (cGrid) {
    cGrid.innerHTML = "";
    data.items.filter((it) => it.kind === "costume").forEach((it) => {
      const card = el("div", `costume-card${it.equipped ? " on" : ""}`);
      if (it.asset_key) {
        card.appendChild(img(`/assets/costumes/${it.asset_key}/avatar.jpg?${ASSET_VER}`, "costume-img"));
      }
      card.append(
        el("span", "mem-cat", it.badge),
        el("b", "costume-name", it.name),
      );
      if (it.chemi_required > 0) {
        const pct = Math.min(100, Math.round(((it.chemi_current || 0) / it.chemi_required) * 100));
        card.appendChild(el("span", "costume-meta", it.chemi_unlocked
          ? "🎉 케미 무료 해금!"
          : `케미 ${it.chemi_current || 0}/${it.chemi_required}`));
        const track = el("div", "shop-prog-track");
        const fill = el("i");
        fill.style.width = `${pct}%`;
        track.appendChild(fill);
        card.appendChild(track);
      }
      const btn = el("button", `shop-btn costume-btn${it.equipped ? " on" : ""}`, makeBtnLabel(it));
      btn.onclick = () => useShopItem(it.id);
      card.appendChild(btn);
      cGrid.appendChild(card);
    });
  }

  const etcBox = $("#chat-shop-etc");
  if (etcBox) {
    etcBox.innerHTML = "";
    data.items.filter((it) => it.kind !== "costume").forEach((it) => etcBox.appendChild(buildShopRow(it)));
  }
}

async function toggleMascotMode() {
  if (!S.session) {
    S.mascotMode = !S.mascotMode;
    lookPref.store(S.mascotMode);
    applyShopVisuals();
    const mascotTxt = S.mascotMode
      ? "🐾 원래 마스코트 모드 적용 중 (클릭해 인간화로)"
      : "🐾 원래 마스코트 모드 켜기 (Lv.1~ 무료)";
    ["#mascot-toggle", "#chat-mascot-toggle"].forEach((sel) => {
      const mBtn = $(sel);
      if (!mBtn) return;
      mBtn.textContent = mascotTxt;
      mBtn.classList.toggle("perk-on", S.mascotMode);
    });
    toast(S.mascotMode ? "🐾 원래 마스코트 모드로 전환했어요!" : "🧑 인간화 메이트 모드로 돌아왔어요.");
    return;
  }
  const res = await fetch(`/api/sessions/${S.session}/mascot/toggle`, { method: "POST" });
  if (!res.ok) return;
  const data = await res.json();
  applyShopData(data);
  if (data.message) toast(data.message);
}

function renderShopEmpty() {
  const box = $("#shop-list");
  if (box) {
    box.innerHTML = "";
    box.appendChild(el("div", "muted", "먼저 메이트와 대화를 시작하면 유대포인트 상점이 열려요."));
  }
  const cGrid = $("#chat-costume-grid");
  if (cGrid) {
    cGrid.innerHTML = "";
    const wrap = el("div", "muted");
    wrap.style.gridColumn = "1 / -1";
    wrap.style.textAlign = "center";
    wrap.style.padding = "10px 4px";
    wrap.appendChild(el("div", "", "메이트에게 먼저 인사하면 시작 보너스 100 P와 함께 코스튬 상점이 열려요!"));
    const startBtn = el("button", "btn primary", "👋 안녕! 인사하고 100 P 받기");
    startBtn.type = "button";
    startBtn.style.marginTop = "10px";
    startBtn.onclick = () => {
      showView("chat");
      hideWelcomeHero();
      send({ message: "안녕!" }, "안녕!");
    };
    wrap.appendChild(startBtn);
    cGrid.appendChild(wrap);
  }
  const etcBox = $("#chat-shop-etc");
  if (etcBox) etcBox.innerHTML = "";
}

async function useShopItem(itemId) {
  if (!S.session) { toast("먼저 메이트와 대화를 시작해 보세요"); return; }
  const res = await fetch(`/api/sessions/${S.session}/shop/${itemId}`, { method: "POST" });
  const data = await res.json();
  if (!res.ok) { toast(data.detail || "적용하지 못했어요"); return; }
  applyShopData(data);
  if (data.message) toast(data.message);
}

async function toggleImPerk() {
  if (!S.session) { toast("먼저 메이트와 대화를 시작해 보세요"); return; }
  const res = await fetch(`/api/sessions/${S.session}/perk/toggle`, { method: "POST" });
  if (!res.ok) return;
  const data = await res.json();
  applyShopData(data);
  if (data.message) toast(data.message);
}

async function inviteFriend() {
  if (!S.session) { toast("먼저 메이트와 대화를 시작해 보세요"); return; }
  const res = await fetch(`/api/sessions/${S.session}/share`, { method: "POST" });
  if (!res.ok) return;
  toast("🎉 친구 초대 완료! +100 P 적립 & 잠옷 우디가 해금됐어요");
  await refreshShop();
}

const MATE_PREFILLS = {
  ttokdi: {
    title: "⚡ 똑디 선배 사전 입력(Pre-fill) 바로 체험",
    items: [
      { tool: "jeonse_loan_apply", label: "🏠 무방문전세대출", sub: "상품 경로 직접 선택" },
      { tool: "oneshot_limit_check", label: "🔍 원샷 한도조회", sub: "기억노트·신용 자동채움" },
    ],
  },
  dandi: {
    title: "⚡ 단디 선배 사전 입력(Pre-fill) 바로 체험",
    items: [
      { tool: "quick_transfer", label: "💸 원탭 축의금 이체", sub: "금액·문구 미리 채움" },
      { tool: "fx_exchange", label: "✈️ 비대면 외화 환전", sub: "환율·여행예산 채움" },
      { tool: "moim_account", label: "👥 AI 모임통장", sub: "모임·회비 미리 채움" },
    ],
  },
  woody: {
    title: "⚡ 우디 사전 입력(Pre-fill) 바로 체험",
    items: [
      { tool: "deposit_collateral_loan", label: "💰 예적금담보대출", sub: "상환방식 직접 선택" },
      { tool: "set_goal", label: "🎯 목표 적금 설정", sub: "목표·이체일 자동채움" },
      { tool: "emergency_box_save", label: "🏦 비상금박스 저축", sub: "참았음 저축 1탭" },
    ],
  },
  kkeokjeong: {
    title: "🛡️ iM꺽정 체크리스트 · 공공검증 바로 체험",
    items: [
      { task: "자취방 임대차 계약서 체크리스트 확인해줘", label: "🏠 임대차 체크리스트", sub: "표준 점검 + 4대 공공검증" },
      { task: "첫 출근 근로계약서 체크리스트 확인해줘", label: "📋 근로계약 체크리스트", sub: "고용부 1350 · 132 안내" },
    ],
  },
};

function renderLounge(selector) {
  const box = $(selector);
  if (!box) return;
  box.innerHTML = "";
  [...S.order].sort((a, b) => S.chars[a].area.localeCompare(S.chars[b].area)).forEach((id) => {
    const c = S.chars[id];
    const card = el("div", "area");
    const head = el("button", "area-head");
    head.innerHTML = `<img src="${pic("rep", id)}" alt=""><div><b>${c.area_name}</b><span>${c.name} · ${c.title}</span></div><span class="area-code">${c.area}</span>`;
    head.onclick = () => openArea(id);
    const tasks = el("div", "tasks");
    c.quick_tasks.forEach((task) => {
      const chip = el("button", "chip", task);
      chip.onclick = () => openArea(id, task);
      tasks.appendChild(chip);
    });
    card.append(head, tasks);
    const pfSpec = MATE_PREFILLS[id];
    if (pfSpec?.items?.length) {
      const pfBox = el("div", "area-pf");
      pfBox.appendChild(el("div", "area-pf-label", pfSpec.title));
      const grid = el("div", "pf-quick-grid");
      pfSpec.items.forEach((it) => {
        const btn = el("button", "pf-quick-btn");
        btn.type = "button";
        btn.append(el("b", "", it.label), el("span", "", it.sub));
        btn.onclick = () => (it.tool ? openPrefillDirect(it.tool) : openArea(id, it.task));
        grid.appendChild(btn);
      });
      pfBox.appendChild(grid);
      card.appendChild(pfBox);
    }
    box.appendChild(card);
  });
}

function openArea(id, task) {
  openChat(() => {
    showView("chat");
    send(task ? { target_character: id, message: task } : { target_character: id }, task || `${S.chars[id].area_name} 바로 보기`);
  });
}

function buildStepperNodes(j, onSelect, selectedIdx = -1) {
  const wrap = el("div", "j-stepper");
  j.steps.forEach((st, idx) => {
    const btn = el("button", `j-node ${st.state} ${st.actor_kind}${idx === selectedIdx ? " selected" : ""}`);
    btn.type = "button";
    btn.title = `${st.step}/${j.total} ${st.label} (${st.actor})`;
    const dotTxt = st.state === "done" ? "✓" : st.state === "draft" ? "💾" : `${st.step}`;
    const dot = el("span", "j-dot", dotTxt);
    const lbl = el("span", "j-node-lbl", st.short_label || st.label);
    const zoneTxt = st.state === "draft" ? "저장됨"
      : st.actor_kind === "bank" ? "은행"
      : st.actor_kind === "public" ? "공공" : "AI";
    const zone = el("span", `j-node-zone ${st.state === "draft" ? "draft" : st.actor_kind}`, zoneTxt);
    btn.append(dot, lbl, zone);
    btn.onclick = (e) => { e.stopPropagation(); onSelect(idx); };
    wrap.appendChild(btn);
  });
  return wrap;
}

function renderJourneys(journeys) {
  const box = $("#journey-list");
  if (!box) return;
  const list = Array.isArray(journeys) ? journeys : [];
  S.journeys = list;
  if ($("#journey-count")) $("#journey-count").textContent = `진행 ${list.length}건`;
  box.innerHTML = "";
  if (!list.length) {
    const emp = el("div", "j-empty");
    emp.appendChild(el("p", "", "아직 추적 중인 금융 과업이 없어요. 전세·예담대·환전·계약서 상담을 시작하거나 사전 입력을 열면 AI 준비부터 은행 내부 심사까지 자동 추적돼요."));
    const btns = el("div", "j-empty-btns");
    const b1 = el("button", "chip", "🏠 전세자금 준비 시작");
    b1.onclick = () => openArea("ttokdi", "보증금 2억 전세대출 알아보고 있어");
    const b2 = el("button", "chip", "💰 예담대 비교 시작");
    b2.onclick = () => openArea("woody", "세븐적금 180만 원 있는데 100만 원 2주 급해, 깰까?");
    btns.append(b1, b2);
    emp.appendChild(btns);
    box.appendChild(emp);
    return;
  }
  list.forEach((j) => {
    const inBank = !j.is_done && j.current_actor_kind === "bank";
    const card = el("div", `journey-card${j.is_done ? " done" : inBank ? " in-bank" : ""}`);
    const focusIdx = Math.min(j.completed, j.total - 1);

    const head = el("div", "j-head");
    head.appendChild(el("div", "j-title", `${j.icon} ${j.title}`));
    const right = el("div", "j-head-right");
    if (j.draft && !j.is_done) {
      right.appendChild(el("span", "j-draft-pill", `💾 ${j.draft.filled}/${j.draft.total}칸 저장`));
    }
    right.appendChild(el("span", `j-frac${j.is_done ? " done" : inBank ? " bank" : ""}`, `${j.completed} / ${j.total} 단계`));
    head.appendChild(right);
    head.onclick = () => openJourneySheet(j, focusIdx);

    const status = el("div", `j-status ${j.current_actor_kind || "ai"}`, `${j.bank_stage} · ${j.status_text}`);
    status.onclick = () => openJourneySheet(j, focusIdx);

    const stepper = buildStepperNodes(j, (idx) => openJourneySheet(j, idx));

    const summary = el("div", "j-summary");
    if (j.status_badge) summary.appendChild(el("div", "j-sim-badge", j.status_badge));
    if (j.confirmed_steps?.length) {
      summary.appendChild(el("div", "j-sum-row", `✓ 확인 완료: ${j.confirmed_steps.join(" · ")}`));
    }
    if (!j.is_done && j.missing_inputs?.length) {
      summary.appendChild(el("div", "j-sum-row", `• 추가로 필요: ${j.missing_inputs.join(" · ")}`));
    }
    if (!j.is_done && j.next_step) {
      summary.appendChild(el("div", "j-sum-row", `→ 다음 단계: ${j.next_step}`));
    }

    const foot = el("div", "j-card-foot");
    foot.appendChild(el("span", "j-tap-hint", "동그라미를 누르면 상세 팝업이 열려요"));
    const footBtns = el("div", "j-head-right");
    if (inBank || j.is_done) {
      const bankBtn = el("button", "j-adv-btn", "🏦 iM 심사 화면");
      bankBtn.type = "button";
      bankBtn.onclick = (e) => { e.stopPropagation(); openImBankScreen({ mode: "journey", journey: j }); };
      footBtns.appendChild(bankBtn);
    }
    if (!j.is_done) {
      const adv = el("button", "j-adv-btn", "🧪 다음 단계");
      adv.type = "button";
      adv.onclick = (e) => { e.stopPropagation(); advanceJourneyDemo(j.id); };
      footBtns.appendChild(adv);
    }
    foot.appendChild(footBtns);

    card.append(head, status, stepper, summary, foot);
    box.appendChild(card);
  });
}

function openJourneySheet(journey, focusIdx = 0) {
  const sheet = $("#journey-sheet");
  if (!sheet || !journey) return;
  let curIdx = Math.max(0, Math.min(journey.steps.length - 1, focusIdx));

  const renderDetail = () => {
    const st = journey.steps[curIdx];
    const zoneMap = {
      ai: "🤖 AI 메이트 구간 (iM your mate)",
      public: "🏛️ 공공기관 공식 검증 구간",
      bank: "🏦 iM뱅크 내부 심사 · 실행 구간",
    };
    const stMap = { done: "완료", active: "진행 중", draft: "중간 저장됨", pending: "대기" };

    const zoneEl = $("#jd-zone");
    zoneEl.className = `jd-zone ${st.actor_kind}`;
    zoneEl.textContent = zoneMap[st.actor_kind] || st.actor;
    $("#jd-frac").className = `j-frac${journey.is_done ? " done" : st.actor_kind === "bank" ? " bank" : ""}`;
    $("#jd-frac").textContent = `${st.step} / ${journey.total} 단계`;
    $("#jd-title").textContent = `${journey.icon} ${journey.title}`;

    const miniBox = $("#jd-mini-stepper");
    miniBox.replaceWith(buildStepperNodes(journey, (idx) => { curIdx = idx; renderDetail(); }, curIdx));
    const newMini = sheet.querySelector(".j-stepper");
    newMini.id = "jd-mini-stepper";
    newMini.classList.add("compact");

    const card = $("#jd-card");
    card.className = `jd-card ${st.actor_kind}`;
    $("#jd-step-title").textContent = `${st.step}단계 · ${st.label}`;
    const stTag = $("#jd-step-state");
    stTag.className = `j-st-tag ${st.state}`;
    stTag.textContent = st.has_draft ? `💾 ${st.draft_summary}` : (stMap[st.state] || st.state);
    $("#jd-meta").textContent = `담당: ${st.actor}  ·  예상 소요: ${st.eta || "즉시"}`;
    $("#jd-desc").textContent = st.detail || "";

    const chk = $("#jd-checks");
    chk.innerHTML = "";
    (st.checks || []).forEach((c) => chk.appendChild(el("li", "", c)));

    const dBox = $("#jd-draft-box");
    const showDraft = journey.draft && (st.has_draft || (st.tool && st.tool === journey.draft.tool));
    if (showDraft) {
      dBox.classList.remove("hidden");
      dBox.innerHTML = "";
      dBox.appendChild(el("b", "", `💾 중간 저장된 입력 초안 (${journey.draft.filled}/${journey.draft.total}칸 · ${journey.draft.updated_at || "방금"})`));
      const chips = el("div", "jd-draft-items");
      const entries = Object.entries(journey.draft.values || {});
      if (entries.length) {
        entries.forEach(([k, v]) => chips.appendChild(el("span", "jd-draft-chip", `${k}: ${v}`)));
      } else {
        chips.appendChild(el("span", "jd-draft-chip", "아직 입력 전 · 바로 이어서 채울 수 있어요"));
      }
      dBox.appendChild(chips);
    } else {
      dBox.classList.add("hidden");
    }

    const act = $("#jd-actions");
    act.innerHTML = "";
    if (st.actor_kind === "bank") {
      const imbBtn = el("button", "btn bank-primary", "🏦 iM뱅크 공식 내부 심사 화면 열기");
      imbBtn.type = "button";
      imbBtn.onclick = () => {
        sheet.classList.add("hidden");
        openImBankScreen({ mode: "journey", journey });
      };
      act.appendChild(imbBtn);
    }
    if (st.tool) {
      const pfBtn = el("button", "btn primary", st.has_draft ? "📝 중간 저장 이어서 작성하기" : "📝 이 단계 사전 입력(Pre-fill) 열기");
      pfBtn.type = "button";
      pfBtn.onclick = () => {
        sheet.classList.add("hidden");
        openPrefillDirect(st.tool);
      };
      act.appendChild(pfBtn);
    }
    if (!journey.is_done) {
      const advBtn = el("button", "btn ghost", "🧪 다음 심사 단계 반영 (발표·시연용)");
      advBtn.type = "button";
      advBtn.onclick = async () => {
        const updated = await advanceJourneyDemo(journey.id);
        const refreshed = updated?.find((x) => x.id === journey.id);
        if (refreshed) {
          journey = refreshed;
          curIdx = Math.min(journey.completed, journey.steps.length - 1);
          renderDetail();
        }
      };
      act.appendChild(advBtn);
    }
    const closeBtn = el("button", "btn ghost", "닫기");
    closeBtn.type = "button";
    closeBtn.onclick = () => sheet.classList.add("hidden");
    act.appendChild(closeBtn);
  };

  renderDetail();
  sheet.classList.remove("hidden");
}

async function advanceJourneyDemo(journeyId) {
  if (!S.session) return null;
  const res = await fetch(`/api/sessions/${S.session}/journeys/${journeyId}/advance`, { method: "POST" });
  if (!res.ok) return null;
  const d = await res.json();
  renderJourneys(d.journeys || []);
  toast("🏦 금융 과업 단계가 업데이트됐어요 (시연)");
  return d.journeys || [];
}

// ---------- iM뱅크 공식 코어 · 은행 내부 심사 화면 (목업) ----------
const IMBANK_PRESET = {
  jeonse_loan_apply: {
    bar: "여신 · 전세대출 심사",
    journeyId: "jeonse",
    badge: "공식 심사 접수",
    title: "iM 무방문전세대출 심사 진행 중",
    sub: "AI 초안이 iM뱅크 공식 여신 심사 엔진으로 안전하게 이관됐어요. 실시간 내부 심사 현황을 확인하세요.",
    metrics: [
      { label: "가심사 예상 한도", value: "최대 1억 6,000만 원" },
      { label: "예상 적용 금리", value: "연 3.48% ~ 3.85%" },
    ],
    timeline: [
      { title: "본인인증 · 마이데이터 소득 스크래핑", desc: "국세청·건보공단 소득 및 재직 정보 자동 수집 완료" },
      { title: "신용평가 · DSR 정밀 산출", desc: "NICE/KCB 신용점수 및 총부채원리금상환비율(DSR) 검증" },
      { title: "임대차계약서 · 확정일자 진위 확인", desc: "임대인·등기부등본·보증금 일치 여부 여신 심사팀 검수" },
      { title: "보증기관(HF·SGI) 최종 승인 · 실행", desc: "보증서 발급 및 전자약정 후 잔금일 임대인 계좌 송금" },
    ],
  },
  oneshot_limit_check: {
    bar: "여신 · 원샷 한도조회",
    journeyId: "jeonse",
    badge: "가심사 완료",
    title: "iM 원샷 한도조회 공식 결과",
    sub: "신용점수 영향 없는 가조회 결과예요. 아래 예상 조건으로 무방문전세대출 본심사를 이어갈 수 있어요.",
    metrics: [
      { label: "통합 예상 한도", value: "1억 6,000만 원" },
      { label: "최저 예상 금리", value: "연 3.42% (우대 포함)" },
    ],
    timeline: [
      { title: "신용정보 가조회 (점수 영향 없음)", desc: "기존 대출·카드 한도·연체 이력 자동 확인 완료" },
      { title: "iM 전세·신용 상품군 자동 매칭", desc: "청년 버팀목 / iM 무방문전세대출(HF) 2종 적합 판정" },
      { title: "서류 제출 · 본심사 대기", desc: "임대차계약서 촬영·제출 시 공식 본심사로 전환돼요" },
    ],
  },
  deposit_collateral_loan: {
    bar: "여신 · 예적금담보대출",
    journeyId: "collateral",
    badge: "담보 자동심사",
    title: "iM 예적금담보대출 담보 심사",
    sub: "보유 예적금을 해지하지 않고 질권 설정 후 즉시 입금되는 비대면 담보 심사 화면이에요.",
    metrics: [
      { label: "담보 가능 한도 (95%)", value: "최대 171만 원" },
      { label: "적용 금리 (수신+1.1%)", value: "연 4.60% (목업)" },
    ],
    timeline: [
      { title: "담보 대상 예적금 계좌 검증", desc: "세븐적금 납입액·압류/사고 여부 자동 확인 완료" },
      { title: "질권 설정 · 담보 한도 산출", desc: "iM뱅크 여신 코어에서 담보 인정비율 및 금리 확정" },
      { title: "전자약정 · 입출금 계좌 즉시 송금", desc: "약정서 전자서명 완료 즉시 지정 계좌로 입금 실행" },
    ],
  },
  fx_exchange: {
    bar: "외환 · 비대면 환전",
    journeyId: "travel",
    badge: "외환 심사·확정",
    title: "iM 비대면 우대 환전 신청",
    sub: "실시간 고시환율과 우대율을 적용해 환전 출금 및 수령 교환권을 발급하는 공식 화면이에요.",
    metrics: [
      { label: "적용 우대율", value: "최대 90% 우대" },
      { label: "출금 계좌", value: "iM 직장인통장" },
    ],
    timeline: [
      { title: "실시간 고시환율 · 우대율 확정", desc: "외환 코어 실시간 환율 및 우대 쿠폰 자동 적용 완료" },
      { title: "일일 환전 한도 · 잔액 확인", desc: "외국환거래법 한도 및 출금 가능 잔액 검증" },
      { title: "환전 출금 · 외화 수령 교환권 발급", desc: "수령 지점/공항 환전소 바코드 즉시 발급" },
    ],
  },
  quick_transfer: {
    bar: "이체 · 원탭 퀵이체",
    badge: "이체 처리 완료",
    done: true,
    title: "iM뱅크 즉시 이체가 완료됐어요",
    sub: "본인 확인을 거쳐 안전하게 송금 처리됐습니다.",
    metrics: [
      { label: "출금 계좌", value: "iM 직장인통장" },
      { label: "이체 수수료", value: "0원 (면제)" },
    ],
    timeline: [
      { title: "수취인 계좌 · FDS 이상거래 확인", desc: "정상 계좌 및 사기 이력 없음 확인 완료" },
      { title: "즉시 이체 출금 · 송금 완료", desc: "실시간 계좌이체 처리 및 거래내역 반영 완료" },
    ],
  },
  money_request: {
    bar: "이체 · 나에게 송금 요청",
    badge: "요청 보냄",
    done: true,
    title: "송금 요청 링크를 보냈어요",
    sub: "친구가 링크를 누르면 금액이 채워진 이체 화면이 열려요. 받은 금액은 내 계좌로 바로 들어와요.",
    metrics: [
      { label: "받을 계좌", value: "iM스마트통장" },
      { label: "수수료", value: "0원" },
    ],
    timeline: [
      { title: "1인 금액 · 요청 대상 확인", desc: "N빵 금액과 요청할 친구를 본인이 확인 완료" },
      { title: "카카오톡 송금 요청 링크 발송", desc: "모임통장 개설 없이 링크 한 번으로 요청" },
      { title: "입금되면 알림", desc: "누가 보냈는지 입금 알림으로 바로 확인" },
    ],
  },
  set_goal: {
    bar: "수신 · 목표 적금",
    badge: "적금 개설 완료",
    done: true,
    title: "iM 목표 적금 자동이체가 등록됐어요",
    sub: "설정한 목표와 이체일에 맞춰 iM뱅크 수신 코어에 자동 등록됐습니다.",
    metrics: [
      { label: "상품명", value: "iM 세븐적금 (목업)" },
      { label: "자동이체", value: "매월 지정일 실행" },
    ],
    timeline: [
      { title: "약관 동의 · 계좌 개설 완료", desc: "신규 적금 계좌번호 발급 완료" },
      { title: "자동이체 스케줄 등록 완료", desc: "매월 급여 다음 날 자동 적립 예정" },
    ],
  },
  emergency_box_save: {
    bar: "수신 · 비상금박스",
    badge: "저축 완료",
    done: true,
    title: "비상금박스로 바로 옮겼어요",
    sub: "참은 소비 금액을 파킹 비상금박스에 즉시 보관했습니다.",
    metrics: [
      { label: "입금 계좌", value: "iM 비상금박스" },
      { label: "적용 금리", value: "연 2.8% (파킹)" },
    ],
    timeline: [
      { title: "입출금 → 비상금박스 즉시 이체", desc: "수수료 없이 실시간 보관 완료" },
    ],
  },
  moim_account: {
    bar: "수신 · iM 모임통장",
    badge: "모임 개설 완료",
    done: true,
    title: "iM 모임통장이 개설됐어요",
    sub: "모임원 초대 링크와 회비 자동 알림이 준비됐습니다.",
    metrics: [
      { label: "계좌 유형", value: "iM 모임통장" },
      { label: "회비 관리", value: "자동 정산 활성" },
    ],
    timeline: [
      { title: "모임통장 계좌 개설 완료", desc: "투명 회비 공개 설정 적용 완료" },
      { title: "모임원 초대 링크 발급", desc: "카카오톡·링크로 바로 초대 가능" },
    ],
  },
  contract_journey: {
    bar: "보안 · FDS · 안심 프리셋",
    journeyId: "contract",
    badge: "보안 심사 중",
    title: "iM뱅크 이상거래(FDS) · 안심보안 설정",
    sub: "공공기관 검증 결과를 바탕으로 계좌 보안 점검 및 지연이체 프리셋을 적용하는 공식 보안 화면이에요.",
    metrics: [
      { label: "FDS 위험도", value: "정상 (이상 없음)" },
      { label: "보안 프리셋", value: "지연이체 3시간" },
    ],
    timeline: [
      { title: "단말기 · 로그인 보안 상태 점검", desc: "등록 기기 및 해외 IP 이상 접속 없음 확인 완료" },
      { title: "사기 신고 계좌 · FDS 이상탐지", desc: "송금 예정 계좌 보이스피싱·사기 신고 이력 대조" },
      { title: "안심 보안 프리셋(지연이체·한도) 적용", desc: "3시간 지연이체 및 비대면 이체 한도 안전 설정" },
    ],
  },
};

function closeImBankScreen() {
  $("#screen-imbank")?.classList.add("hidden");
}

function openImBankScreen({ mode = "prefill", tool = "", title = "", values = {}, journey = null, journeys = null } = {}) {
  const screen = $("#screen-imbank");
  if (!screen) return;
  const jList = journeys || S.journeys || [];
  const presetKey = mode === "journey" && journey
    ? ({ jeonse: "jeonse_loan_apply", collateral: "deposit_collateral_loan", travel: "fx_exchange", contract: "contract_journey" }[journey.id] || "jeonse_loan_apply")
    : (tool || "jeonse_loan_apply");
  const spec = IMBANK_PRESET[presetKey] || {
    bar: "공식 심사 · 실행",
    badge: "처리 완료",
    done: true,
    title: title || "iM뱅크 공식 처리 완료",
    sub: "확인하신 내용이 iM뱅크 공식 화면으로 안전하게 전달됐어요.",
    metrics: [{ label: "처리 채널", value: "iM뱅크 비대면" }, { label: "상태", value: "정상 접수" }],
    timeline: [{ title: "공식 코어 접수 완료", desc: "본인 확인 및 전산 반영 완료" }],
  };

  let curJourney = journey || (spec.journeyId ? jList.find((x) => x.id === spec.journeyId) : null);

  const renderBank = () => {
    const isDone = Boolean(spec.done || curJourney?.is_done);
    $("#imb-bar-title").textContent = spec.bar;
    $("#imb-hero").className = `imb-hero${isDone ? " done" : ""}`;
    $("#imb-badge").textContent = isDone ? "✓ 공식 심사·실행 완료" : spec.badge;
    const now = new Date();
    const refNo = `iM-${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, "0")}${String(now.getDate()).padStart(2, "0")}-${String(1000 + ((now.getMinutes() * 73 + now.getSeconds() * 11) % 8999))}`;
    $("#imb-ref").textContent = `접수번호 ${refNo}`;
    $("#imb-title").textContent = isDone && curJourney ? `${curJourney.title} 심사·실행 완료` : spec.title;
    $("#imb-sub").textContent = isDone && curJourney
      ? "iM뱅크 공식 심사 및 실행 절차가 모두 마무리됐어요. 과업 보드에서도 완료 상태로 반영됐습니다."
      : spec.sub;

    const mBox = $("#imb-metrics");
    mBox.innerHTML = "";
    (spec.metrics || []).forEach((m) => {
      const cell = el("div", "imb-metric");
      cell.append(el("small", "", m.label), el("b", "", m.value));
      mBox.appendChild(cell);
    });

    // 내부 심사 타임라인 계산: journey 진행도에 연동
    const tl = $("#imb-timeline");
    tl.innerHTML = "";
    const totalTl = spec.timeline.length;
    let doneCount = isDone ? totalTl : 1;
    if (!isDone && curJourney) {
      const bankSteps = curJourney.steps.filter((s) => s.actor_kind === "bank");
      const bankDone = bankSteps.filter((s) => s.state === "done").length;
      const bankActive = bankSteps.some((s) => s.state === "active");
      doneCount = bankDone > 0 ? Math.min(totalTl - 1, Math.max(2, totalTl - (bankSteps.length - bankDone))) : (bankActive ? 1 : 0);
    }
    const fracChip = $("#imb-review-frac");
    fracChip.className = `imb-chip${isDone ? " done" : ""}`;
    fracChip.textContent = isDone ? `${totalTl}/${totalTl} 완료` : `${Math.min(doneCount + 1, totalTl)}/${totalTl} 심사 중`;

    spec.timeline.forEach((step, idx) => {
      const st = idx < doneCount ? "done" : idx === doneCount ? "active" : "pending";
      const li = el("li", `imb-tl-item ${st}`);
      li.appendChild(el("span", "imb-tl-dot", st === "done" ? "✓" : `${idx + 1}`));
      const body = el("div", "imb-tl-body");
      const hd = el("div", "imb-tl-head");
      hd.append(
        el("b", "", step.title),
        el("span", `j-st-tag ${st}`, st === "done" ? "완료" : st === "active" ? "심사 중" : "대기"),
      );
      body.append(hd, el("small", "", step.desc));
      li.appendChild(body);
      tl.appendChild(li);
    });

    // 이관 내역 표시
    const dl = $("#imb-summary-list");
    dl.innerHTML = "";
    const valEntries = Object.entries(values || {});
    if (valEntries.length) {
      valEntries.forEach(([k, v]) => {
        const row = el("div", "imb-dl-row");
        row.append(el("dt", "", k), el("dd", "", v));
        dl.appendChild(row);
      });
    } else if (curJourney) {
      const curStep = curJourney.steps[Math.min(curJourney.completed, curJourney.steps.length - 1)];
      [
        ["금융 과업", `${curJourney.icon} ${curJourney.title}`],
        ["전체 진행도", `${curJourney.completed} / ${curJourney.total} 단계`],
        ["현재 담당", curStep?.actor || "iM뱅크 내부심사"],
        ["이관 출처", "iM your mate 사전 준비 완료"],
      ].forEach(([k, v]) => {
        const row = el("div", "imb-dl-row");
        row.append(el("dt", "", k), el("dd", "", v));
        dl.appendChild(row);
      });
    } else {
      const row = el("div", "imb-dl-row");
      row.append(el("dt", "", "확인 상태"), el("dd", "", "본인 확인 및 동의 완료"));
      dl.appendChild(row);
    }

    const act = $("#imb-actions");
    act.innerHTML = "";
    if (curJourney && !curJourney.is_done && S.session) {
      const simBtn = el("button", "btn bank-primary", "🧪 은행 내부 심사 다음 단계 완료 처리 (시연)");
      simBtn.type = "button";
      simBtn.onclick = async () => {
        const updated = await advanceJourneyDemo(curJourney.id);
        const refreshed = updated?.find((x) => x.id === curJourney.id);
        if (refreshed) {
          curJourney = refreshed;
          renderBank();
        }
      };
      act.appendChild(simBtn);
    }
    const goBoard = el("button", "btn primary", "📊 과업 보드에서 전체 단계 보기");
    goBoard.type = "button";
    goBoard.onclick = () => {
      closeImBankScreen();
      if ($("#screen-chat").classList.contains("hidden")) openChat();
      showView("board");
      refreshBoard();
    };
    const backMate = el("button", "btn ghost", "메이트 대화창으로 돌아가기");
    backMate.type = "button";
    backMate.onclick = closeImBankScreen;
    act.append(goBoard, backMate);
  };

  renderBank();
  screen.classList.remove("hidden");
  $("#imb-body").scrollTop = 0;
}

function renderBoard(checklist) {
  const list = $("#board-list");
  if (!list) return;
  const items = Array.isArray(checklist) ? checklist : [];
  if ($("#board-progress")) $("#board-progress").textContent = `${items.length}건`;
  list.innerHTML = "";
  if (!items.length) {
    list.appendChild(el("li", "empty", "상담 중 짚어 준 세부 점검 메모가 여기에 모여요."));
    return;
  }
  items.forEach((item, idx) => {
    const li = el("li", "board-capsule readonly");
    li.append(el("span", "board-step", `${idx + 1}/${items.length}`), el("span", "board-txt", item));
    list.appendChild(li);
  });
}

async function refreshBoard() {
  if (!S.session) { renderJourneys([]); renderBoard([]); return; }
  const res = await fetch(`/api/sessions/${S.session}`);
  if (!res.ok) { renderJourneys([]); renderBoard([]); return; }
  const v = await res.json();
  renderJourneys(v.journeys || []);
  renderBoard(v.checklist || []);
  S.memory = v.memory_notes || [];
  S.memoryLimit = v.memory_limit || 12;
  renderMemoryNotes();
}

async function refreshMemory() {
  if (!S.session) { S.memory = []; renderMemoryNotes(); return; }
  try {
    const res = await fetch(`/api/sessions/${S.session}/memory`);
    if (res.ok) S.memory = await res.json();
  } catch { /* 무시 */ }
  renderMemoryNotes();
}

function renderMemoryNotes() {
  const countText = `${S.memory.length} / ${S.memoryLimit}`;
  ["#memory-count", "#memory-count-all"].forEach((s) => { if ($(s)) $(s).textContent = countText; });
  if ($("#memory-clear")) $("#memory-clear").classList.toggle("hidden", !S.memory.length);
  if ($("#memory-clear-all")) $("#memory-clear-all").classList.toggle("hidden", !S.memory.length);
  ["#memory-list", "#memory-list-all"].forEach((sel) => {
    const box = $(sel);
    if (!box) return;
    box.innerHTML = "";
    if (!S.memory.length) {
      box.appendChild(el("li", "empty", "아직 기억해 둔 특징이 없어요. 대화하면 월세·목표·여행 계획 등을 추상화해 적어둬요."));
      return;
    }
    [...S.memory].reverse().forEach((n) => {
      const li = el("li");
      li.appendChild(el("span", "mem-cat", MEMORY_CAT[n.category] || n.category));
      li.appendChild(el("span", "mem-txt", n.summary));
      const del = el("button", "mem-del", "삭제");
      del.onclick = () => deleteMemoryOne(n.id);
      li.appendChild(del);
      box.appendChild(li);
    });
  });
}

async function deleteMemoryOne(noteId) {
  if (!S.session) return;
  await fetch(`/api/sessions/${S.session}/memory/${noteId}`, { method: "DELETE" });
  toast("선택한 기억을 지웠어요");
  refreshMemory();
}

async function clearMemoryAll() {
  if (!S.session || !S.memory.length) return;
  if (!confirm("저장된 기억 노트를 모두 비울까요? (대화 화면 기록은 그대로 남아요)")) return;
  await fetch(`/api/sessions/${S.session}/memory`, { method: "DELETE" });
  toast("기억 노트를 모두 비웠어요");
  refreshMemory();
}

// ---------- 트리거 레이어: 대화 내 구독 → 결정 순간 → 대화창 직행 ----------
function subscriptionCard(o) {
  const card = el("div", "card sub-offer");
  card.appendChild(el("div", "tag", `🔔 알림 부탁하기 · ${o.title}`));
  const body = el("div", "sub-body-row");
  body.appendChild(img(pic("offer", o.owner), "sub-pic"));
  body.appendChild(el("div", "q", o.question));
  card.appendChild(body);
  const btns = el("div", "btns");
  const yes = el("button", "btn primary", "응, 알려줘");
  const no = el("button", "btn ghost", "괜찮아");
  yes.onclick = async () => {
    disable(card);
    try {
      const res = await fetch(`/api/sessions/${S.session}/subscriptions/accept`, { method: "POST" });
      if (!res.ok) throw new Error((await res.json()).detail);
      const r = await res.json();
      mateMessage(r.owner, "", [r.reply], null);
      system(`🔔 '${r.subscription.title}' 알림을 부탁했어요 · 전체 > 내 메이트 알림에서 관리`);
      refreshTriggers();
    } catch (err) { toast(`구독하지 못했어요 (${err.message})`); }
  };
  no.onclick = async () => {
    disable(card);
    await fetch(`/api/sessions/${S.session}/subscriptions/decline`, { method: "POST" }).catch(() => {});
    system("알겠어요, 이 알림은 다시 묻지 않을게요");
  };
  btns.append(yes, no);
  card.appendChild(btns);
  return card;
}

async function refreshTriggers() {
  if (!S.session) { S.notifs = []; S.subs = []; renderNudge(); renderBell(); renderSubList(); return; }
  try {
    [S.notifs, S.subs] = await Promise.all([
      fetch(`/api/sessions/${S.session}/notifications`).then((r) => (r.ok ? r.json() : [])),
      fetch(`/api/sessions/${S.session}/subscriptions`).then((r) => (r.ok ? r.json() : [])),
    ]);
  } catch { /* 무시 */ }
  renderNudge();
  renderBell();
  renderSubList();
}

function latestUnread() { return S.notifs.find((n) => n.status === "unread"); }

function renderNudge() {
  const n = latestUnread();
  $("#nudge").classList.toggle("hidden", !n);
  if (!n) return;
  $("#nudge-avatar").src = pic(n.tone === "risk" ? "risk" : "good", n.owner);
  $("#nudge-name").textContent = S.chars[n.owner].name;
  $("#nudge-title").textContent = n.tone === "risk" ? "⚠ 지금 확인이 필요해요" : "오늘의 메이트 한마디";
  $("#nudge-text").textContent = n.text;
}

function renderBell() {
  const count = S.notifs.filter((n) => n.status === "unread").length;
  $("#bell-badge").textContent = count;
  $("#bell-badge").classList.toggle("hidden", !count);
}

function openNotifSheet() {
  const list = $("#notif-list");
  list.innerHTML = "";
  if (!S.notifs.length) list.appendChild(el("li", "empty", "아직 알림이 없어요. 메이트와 대화하다 '알려줄까?'에 응해보세요."));
  const STATUS = { unread: "새 알림", opened: "열어봄", done: "실행 완료", later: "나중에", stopped: "그만 받기" };
  S.notifs.forEach((n) => {
    const li = el("li", n.status === "unread" ? "" : "read");
    li.appendChild(img(pic(n.tone === "risk" ? "risk" : "good", n.owner)));
    const d = el("div");
    d.appendChild(el("b", "", `${S.chars[n.owner].name} · ${n.title}`));
    d.appendChild(el("span", "", n.text));
    d.appendChild(el("span", "st", STATUS[n.status]));
    li.appendChild(d);
    li.onclick = () => { $("#notif-sheet").classList.add("hidden"); openNotification(n.id); };
    list.appendChild(li);
  });
  $("#notif-sheet").classList.remove("hidden");
}

function openDemoSheet() {
  if (!S.session) { toast("먼저 메이트와 대화를 시작해 보세요"); return; }
  const box = $("#event-list");
  box.innerHTML = "";
  S.events.forEach((ev) => {
    const subscribed = S.subs.some((s) => s.kind === ev.kind);
    const b = el("button");
    b.appendChild(el("b", "", ev.label));
    b.appendChild(el("span", subscribed ? "on" : "", subscribed ? `구독 중 · ${ev.title}` : `구독 안 함 · ${ev.title}`));
    b.onclick = () => simulateEvent(ev.id);
    box.appendChild(b);
  });
  $("#demo-sheet").classList.remove("hidden");
}

async function simulateEvent(eventId) {
  $("#demo-sheet").classList.add("hidden");
  const r = await (await fetch(`/api/sessions/${S.session}/simulate/${eventId}`, { method: "POST" })).json();
  await refreshTriggers();
  if (!r.notifications.length) { toast(r.message); return; }
  showPush(r.notifications[0]);
}

function showPush(n) {
  const p = $("#push");
  $("#push-avatar").src = pic(n.tone === "risk" ? "risk" : "good", n.owner);
  $("#push-title").textContent = `iM뱅크 · ${S.chars[n.owner].name}`;
  $("#push-text").textContent = n.text;
  p.dataset.id = n.id;
  p.classList.toggle("risk", n.tone === "risk");
  p.classList.remove("hidden");
  clearTimeout(showPush.timer);
  showPush.timer = setTimeout(hidePush, 7000);
}

function hidePush() { $("#push").classList.add("hidden"); }

// 알림 클릭 → 앱 홈이 아니라 그 캐릭터 대화창으로 직행, 알림 문구가 첫 말풍선
async function openNotification(id) {
  if (S.busy) return;
  openChat(async () => {
    showView("chat");
    try {
      const res = await fetch(`/api/sessions/${S.session}/notifications/${id}/open`, { method: "POST" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const r = await res.json();
      system(`🔔 ${S.chars[r.active_character].name}의 알림에서 이어진 대화예요`);
      renderTurn(r);
    } catch (err) { toast(`알림을 열지 못했어요 (${err.message})`); }
  });
}

function renderSubList() {
  const list = $("#sub-list");
  if (!list) return;
  list.innerHTML = "";
  if (!S.subs.length) list.appendChild(el("li", "empty", "부탁한 알림이 없어요"));
  S.subs.forEach((s) => {
    const li = el("li");
    li.appendChild(img(AVATAR(s.owner)));
    li.appendChild(el("span", "", `${s.title} · ${S.chars[s.owner].name}`));
    const off = el("button", "", "끄기");
    off.onclick = async () => {
      await fetch(`/api/sessions/${S.session}/subscriptions/${s.id}`, { method: "DELETE" });
      toast("알림을 껐어요");
      refreshTriggers();
    };
    li.appendChild(off);
    list.appendChild(li);
  });
}

async function resetSubscriptions() {
  if (!S.session || !confirm("메이트에게 부탁한 알림과 거절 기록을 모두 지울까요?")) return;
  await fetch(`/api/sessions/${S.session}/subscriptions`, { method: "DELETE" });
  toast("알림 기억을 초기화했어요");
  refreshTriggers();
}

// ---------- 일상 메이트 변경 ----------
function openMateSheet() {
  if (S.busy) return;
  const list = $("#sheet-list");
  list.innerHTML = "";
  S.order.forEach((id) => {
    const c = S.chars[id];
    const current = id === S.daily;
    const b = el("button", `mate-card${current ? " current" : ""}`);
    b.innerHTML = `<img src="${pic("rep", id)}" alt=""><b>${c.name}</b><span>${c.tone}</span>` +
      (current ? '<span class="now">지금 일상 메이트</span>' : "");
    if (current) b.disabled = true;
    else b.onclick = () => { closeMateSheet(); showView("chat"); send({ change_daily_mate: id }); };
    list.appendChild(b);
  });
  $("#mate-sheet").classList.remove("hidden");
}

function closeMateSheet() { $("#mate-sheet").classList.add("hidden"); }

// ---------- 유틸 ----------
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
function img(src, cls) { const i = el("img", cls); i.src = src; i.alt = ""; return i; }
function push(node) { const m = $("#messages"); m.appendChild(node); m.scrollTop = m.scrollHeight; }
function disable(card) { card.querySelectorAll("button").forEach((b) => (b.disabled = true)); }
function setComposer(on) {
  $("#send").disabled = !on;
  $("#input").disabled = !on;
  $("#change-mate").disabled = !on;
  $("#new-context").disabled = !on;
  if (on) $("#input").focus();
}
function josa(word) {
  const code = word.charCodeAt(word.length - 1) - 0xac00;
  return code >= 0 && code <= 11171 && code % 28 ? "이" : "가";
}
