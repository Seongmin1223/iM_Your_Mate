// iM your mate — 확인용 웹 화면 (빌드 없이 FastAPI 가 정적 파일로 서빙)
// 대화는 /api/chat/stream (SSE) 으로 받아 typing → bridge → typing → turn 순서로 그린다.

const $ = (sel) => document.querySelector(sel);
const AVATAR = (id) => `/assets/avatars/${id}.jpg`;
const STICKER = (id) => `/assets/stickers/${id}.jpg`;
const CTA = {
  oneshot: { tag: "공식 이관", text: "실제 한도·금리는 은행 공식 심사 엔진에서 확인해요.", btn: "원샷 한도조회 열기" },
  legal_aid: { tag: "공공 안내", text: "계약 효력 판단은 법률 전문가 영역이에요.", btn: "대한법률구조공단 132 안내" },
  report_112: { tag: "긴급", text: "피해가 의심되면 지금 바로 신고·지급정지부터!", btn: "112 · 1332 연결", urgent: true },
};
const TOOL = {
  quick_transfer: "원탭 퀵이체", moim_account: "AI 모임통장", emergency_box_save: "비상금박스 저축",
  balance_fill: "잔액 채우기", set_goal: "목표 적금 설정", oneshot_limit_check: "원샷 한도조회",
};

const S = { chars: {}, order: [], session: null, daily: null, active: null, mode: "daily", busy: false, engine: "" };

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
    b.innerHTML = `<img src="${AVATAR(c.id)}" alt=""><b>${c.name}</b><span>${c.tone}</span>`;
    b.onclick = () => start(c.id);
    picker.appendChild(b);
  });
  renderLounge();

  document.querySelectorAll(".tab").forEach((t) => (t.onclick = () => showView(t.dataset.view)));
  $("#back-daily").onclick = () => send({ target_character: S.daily }, "일상 대화창으로 돌아갈래");
  $("#change-mate").onclick = openMateSheet;
  $("#sheet-close").onclick = closeMateSheet;
  $("#mate-sheet").onclick = (e) => { if (e.target.id === "mate-sheet") closeMateSheet(); };
  $("#composer").onsubmit = (e) => {
    e.preventDefault();
    const text = $("#input").value.trim();
    if (!text || S.busy) return;
    $("#input").value = "";
    send({ message: text }, text);
  };
}

function start(dailyId) {
  S.daily = S.active = dailyId;
  $("#onboarding").classList.add("hidden");
  $("#main").classList.remove("hidden");
  updateHeader();
  system(`${S.chars[dailyId].name}${josa(S.chars[dailyId].name)} 내 일상 메이트가 됐어요`);
  setChips(["오늘 야근 힘들어", "친구 축의금 얼마가 적당해?", "DSR이 뭐야?"].map((t) => ({ label: t, payload: { message: t } })));
  $("#input").focus();
}

function showView(name) {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === name));
  $("#view-chat").classList.toggle("hidden", name !== "chat");
  $("#view-lounge").classList.toggle("hidden", name !== "lounge");
  if (name === "lounge") refreshBoard();
}

// ---------- 서버 호출 ----------
async function send(payload, echo) {
  if (S.busy) return;
  S.busy = true;
  setComposer(false);
  setChips([]);
  if (echo) userBubble(echo);
  const body = { session_id: S.session, daily_mate: S.daily, message: "", ...payload };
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
  if (event === "session") S.session = data.session_id;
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
  S.mode = r.mode;
  S.engine = r.engine;
  if (r.handoff && !r.handoff.bridge && r.handoff.reason === "daily") system("일상 대화창으로 돌아왔어요");
  updateHeader();

  const t = r.turn;
  // 평상시 표정이면 스티커 생략 → 감정이 실린 순간에만 리액션 스티커가 뜬다
  const sticker = t.sticker_id !== S.chars[r.active_character].default_sticker ? t.sticker_id : null;
  const col = mateMessage(r.active_character, t.action_narration, t.reply_bubbles, sticker);
  if (t.tool_call) col.appendChild(toolCard(t.tool_call));
  if (t.handoff_cta && t.handoff_cta !== "none") col.appendChild(ctaCard(t.handoff_cta));
  if (r.offer) col.appendChild(offerCard(r.offer));
  if (t.checklist_add) system(`📝 과업 보드에 추가: ${t.checklist_add}`);

  const chips = [];
  if (r.return_to) {
    const back = S.chars[r.return_to];
    chips.push({ label: `↩ ${back.name}한테 돌아가기`, payload: { target_character: r.return_to }, cls: "return" });
  }
  if (!r.offer) t.suggested_replies.forEach((s) => chips.push({ label: s, payload: { message: s } }));
  setChips(chips);
}

function mateMessage(charId, narration, bubbles, stickerId) {
  const c = S.chars[charId];
  const row = el("div", "row");
  row.appendChild(img(AVATAR(charId), "avatar"));
  const col = el("div", "col");
  col.appendChild(el("div", "who", c.name));
  if (narration) col.appendChild(el("div", "narr", `(${narration})`));
  bubbles.forEach((b) => col.appendChild(el("div", "bubble", b)));
  if (stickerId) col.appendChild(img(STICKER(stickerId), "sticker"));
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
  const btns = el("div", "btns");
  const yes = el("button", `btn primary${o.urgent ? " urgent" : ""}`, o.label);
  const no = el("button", "btn ghost", "괜찮아");
  yes.onclick = () => { disable(card); send({ accept_offer: true }, o.label); };
  no.onclick = () => { disable(card); send({ decline_offer: true, message: "괜찮아, 다음에" }, "괜찮아, 다음에"); };
  btns.append(yes, no);
  card.appendChild(btns);
  return card;
}

function toolCard(tool) {
  const card = el("div", "card");
  card.appendChild(el("div", "tag", `🔒 ${TOOL[tool.name] || tool.name} · 본인 확인 후 실행`));
  card.appendChild(el("div", "", tool.summary));
  const btns = el("div", "btns");
  const ok = el("button", "btn primary", "확인하고 실행");
  const skip = el("button", "btn ghost", "다음에");
  ok.onclick = () => { disable(card); system("시연용 화면이에요. 실제 앱에선 여기서 본인 인증 후 실행돼요."); };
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
  const btn = el("button", `btn primary${c.urgent ? " urgent" : ""}`, c.btn);
  btn.onclick = () => system("시연용 화면이에요. 실제 앱에선 공식 화면으로 이동해요.");
  card.appendChild(btn);
  return card;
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
  $("#top-name").textContent = c.name;
  $("#top-sub").textContent = S.mode === "specialist" ? `전문 ${c.area} · ${c.area_name}` : `내 일상 메이트 · ${c.tone}`;
  $("#back-daily").classList.toggle("hidden", S.mode !== "specialist");
  $("#engine").textContent = S.engine === "demo" ? "목업 응답" : S.engine;
}

function renderLounge() {
  const box = $("#areas");
  [...S.order].sort((a, b) => S.chars[a].area.localeCompare(S.chars[b].area)).forEach((id) => {
    const c = S.chars[id];
    const card = el("div", "area");
    const head = el("button", "area-head");
    head.innerHTML = `<img src="${AVATAR(id)}" alt=""><div><b>${c.area_name}</b><span>${c.name} · ${c.title}</span></div><span class="area-code">${c.area}</span>`;
    head.onclick = () => openArea(id);
    const tasks = el("div", "tasks");
    c.quick_tasks.forEach((task) => {
      const chip = el("button", "chip", task);
      chip.onclick = () => openArea(id, task);
      tasks.appendChild(chip);
    });
    card.append(head, tasks);
    box.appendChild(card);
  });
}

function openArea(id, task) {
  if (!S.daily) return;
  showView("chat");
  send(task ? { target_character: id, message: task } : { target_character: id }, task || `${S.chars[id].area_name} 바로 보기`);
}

async function refreshBoard() {
  if (!S.session) return;
  const v = await (await fetch(`/api/sessions/${S.session}`)).json();
  const list = $("#board-list");
  list.innerHTML = "";
  if (!v.checklist.length) list.appendChild(el("li", "muted", "아직 챙길 항목이 없어요"));
  v.checklist.forEach((item) => list.appendChild(el("li", "", item)));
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
    b.innerHTML = `<img src="${AVATAR(id)}" alt=""><b>${c.name}</b><span>${c.tone}</span>` +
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
  if (on) $("#input").focus();
}
function josa(word) {
  const code = word.charCodeAt(word.length - 1) - 0xac00;
  return code >= 0 && code <= 11171 && code % 28 ? "이" : "가";
}
