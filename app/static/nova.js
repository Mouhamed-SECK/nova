// La page de chat de Nova (fournie). Le texte des messages est toujours inséré comme TEXTE (textContent), jamais comme HTML :
// une réponse du modèle ne peut pas injecter de code dans la page (OWASP, gestion des sorties).
const $ = (id) => document.getElementById(id);
const thread = $("thread"), scroller = $("scroller"), input = $("input");
const MAX = 2000;
const time = () => new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
let busy = false, todayShown = false;

// ---------- Le fil ----------
function nearBottom() {
  return scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 120;
}

function scrollDown(force = false) {
  if (force || nearBottom()) requestAnimationFrame(() => { scroller.scrollTop = scroller.scrollHeight; });
}

function addDay(label) {
  const li = document.createElement("li");
  li.className = "day";
  li.textContent = label;
  thread.appendChild(li);
}

function fillText(el, text) {
  // Les numéros (commande, retour, client) en chasse fixe, pour les relire d'un coup d'œil ; toujours du texte, jamais du HTML.
  for (const part of text.split(/(\bRET-\d+\b|\bCL-\d{4}\b|\b\d{4}\b(?![,.]\d))/)) {
    if (!part) continue;
    if (/^(RET-\d+|CL-\d{4}|\d{4})$/.test(part)) {
      const span = document.createElement("span");
      span.className = "num";
      span.textContent = part;
      el.appendChild(span);
    } else el.appendChild(document.createTextNode(part));
  }
}

function addMessage(role, text, { sources = [], stamp = true } = {}) {
  const prev = thread.lastElementChild;
  const li = document.createElement("li");
  li.className = `msg ${role} last`;
  if (prev && prev.classList.contains("msg") && prev.classList.contains(role)) {
    li.classList.add("cont");
    prev.classList.remove("last");
  }
  const avatar = document.createElement("span");
  avatar.className = "avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = "N";
  const stack = document.createElement("div");
  stack.className = "stack";
  const who = document.createElement("span");
  who.className = "visually-hidden";
  who.textContent = role === "nova" ? "Nova : " : "Vous : ";
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.appendChild(who);
  fillText(bubble, text);
  stack.appendChild(bubble);
  const seen = new Set(), unique = sources.filter((s) => !seen.has(s.page + s.heading) && seen.add(s.page + s.heading));
  if (unique.length) {
    const box = document.createElement("div");
    box.className = "sources";
    const label = document.createElement("span");
    label.textContent = "Sources";
    box.appendChild(label);
    for (const s of unique) box.appendChild(sourceLink(s));
    stack.appendChild(box);
  }
  const meta = document.createElement("div");
  meta.className = "meta";
  if (stamp) meta.textContent = time();
  stack.appendChild(meta);
  li.append(avatar, stack);
  thread.appendChild(li);
  scrollDown(role === "client");
  return li;
}

function sourceLink(src) {
  // « retours/retour-30-jours.md » → /aide/retours/retour-30-jours/
  const a = document.createElement("a");
  a.href = "/aide/" + src.page.replace(/(index)?\.md$/, "").replace(/\/?$/, "/");
  a.target = "_blank";
  a.rel = "noopener";
  a.textContent = `${src.title} · ${src.heading}`;
  return a;
}

function addSystem(text) {
  const li = document.createElement("li");
  li.className = "sys";
  li.setAttribute("role", "status");
  li.textContent = text;
  thread.appendChild(li);
  scrollDown(true);
}

function showTyping() {
  const li = addMessage("nova", "", { stamp: false });
  li.classList.add("typing");
  const bubble = li.querySelector(".bubble");
  bubble.textContent = "";
  bubble.append(document.createElement("i"), document.createElement("i"), document.createElement("i"));
  const label = document.createElement("em");
  label.className = "visually-hidden";
  label.textContent = "Nova rédige";
  bubble.appendChild(label);
  // Une réponse qui consulte une commande ou la documentation prend quelques secondes : on dit ce qui se passe.
  const slow = setTimeout(() => { label.className = ""; label.textContent = "Nova consulte vos informations"; scrollDown(); }, 4000);
  scrollDown(true);
  return () => {
    clearTimeout(slow);
    const prev = li.previousElementSibling;
    li.remove();
    if (prev && prev.classList.contains("msg") && prev.classList.contains("nova")) prev.classList.add("last");
  };
}

// ---------- L'API ----------
async function api(path, body, method) {
  const res = await fetch(path, { method: method || (body ? "POST" : "GET"), headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined, credentials: "same-origin" });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof data.detail === "string" ? data.detail
      : res.status === 422 ? `Votre message est trop long : ${MAX} caractères au plus.` : "Le service est momentanément indisponible. Réessayez dans un instant.";
    throw Object.assign(new Error(detail), { status: res.status });
  }
  return data;
}

// ---------- Étape 6 : ce que Nova a préparé attend la décision du client ----------
const eur = (x) => Number(x).toLocaleString("fr-FR", { style: "currency", currency: "EUR" });
const ACTIONS = {
  retour: { title: "Retour à confirmer", rows: (p) => [["Commande", p.order], ["Articles", (p.items || []).join(", ")], ["Remboursement", eur(p.amount)]] },
  commande: { title: "Commande à confirmer", rows: (p) => [["Article", `${p.name} ${p.colorway}`], ["Taille", p.size], ["Quantité", p.quantity], ["Total", `${eur(p.total)} hors livraison`]] },
};

function addDecision(pending) {
  document.querySelectorAll(".action.open").forEach((card) => card.remove());
  if (!pending) return;
  const kind = ACTIONS[pending.kind] || { title: "Action à confirmer", rows: () => [] };
  const li = document.createElement("li");
  li.className = "action open";
  const h = document.createElement("h3");
  h.textContent = kind.title;
  const small = document.createElement("small");
  small.textContent = "Rien n'est enregistré sans votre accord";
  h.appendChild(small);
  const dl = document.createElement("dl");
  for (const [k, v] of kind.rows(pending.payload || {})) {
    const dt = document.createElement("dt"), dd = document.createElement("dd");
    dt.textContent = k;
    dd.textContent = v;
    dl.append(dt, dd);
  }
  const buttons = document.createElement("div");
  buttons.className = "buttons";
  const no = document.createElement("button"), yes = document.createElement("button");
  no.type = yes.type = "button";
  no.textContent = "Annuler";
  yes.className = "primary";
  yes.textContent = "Confirmer";
  buttons.append(no, yes);
  li.append(h, dl, buttons);
  const decide = async (confirm) => {
    yes.disabled = no.disabled = true;
    try {
      const r = await api("/api/action", { action_id: pending.id, confirm });
      const done = !r.reply.startsWith("Cette demande a déjà");
      li.classList.remove("open");
      li.classList.add(confirm && done ? "done-ok" : "done-no");
      const result = document.createElement("div");
      result.className = "result";
      result.textContent = !done ? "Déjà traitée ou expirée" : confirm ? "Confirmé" : "Annulé";
      buttons.replaceWith(result);
      small.remove();
      addMessage("client", confirm ? "Je confirme." : "J'annule.");
      addMessage("nova", r.reply);
    } catch (err) {
      yes.disabled = no.disabled = false;
      addSystem(err.message);
    }
  };
  yes.onclick = () => decide(true);
  no.onclick = () => decide(false);
  thread.appendChild(li);
  scrollDown(true);
}

// ---------- Envoyer ----------
function updateComposer() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 180) + "px";
  const n = input.value.length;
  $("count").textContent = n > MAX * 0.8 ? `${n.toLocaleString("fr-FR")} / ${MAX.toLocaleString("fr-FR")}` : "";
  $("count").classList.toggle("near", n > MAX * 0.95);
  $("send").disabled = busy || !input.value.trim();
}

function markFailed(li, text) {
  li.classList.add("failed");
  const meta = li.querySelector(".meta");
  meta.textContent = "Non envoyé · ";
  const retry = document.createElement("button");
  retry.type = "button";
  retry.className = "retry";
  retry.textContent = "Réessayer";
  retry.onclick = () => { if (!busy) send(text, li); };
  meta.appendChild(retry);
}

// ---------- Le conseiller de pointure (étape 3) : à côté du chat, un enchaînement fixé par le code (POST /api/pointure) ----------
const SIZE_START = "Quelle pointure choisir ?";
let sizing = null;   // les messages du client depuis « Quelle pointure choisir ? » ; null hors du conseil

function startSizing() {
  $("suggestions").hidden = true;
  addMessage("client", SIZE_START);
  addMessage("nova", "Volontiers. Quel modèle vous intéresse, et quelle pointure faites-vous d'habitude ?");
  sizing = [];
  input.focus();
}

function addChoices(choices) {
  const li = document.createElement("li");
  li.className = "choices suggestions";
  for (const c of choices) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = c;
    b.onclick = () => { if (!busy) { li.remove(); sendSize(c); } };
    li.appendChild(b);
  }
  thread.appendChild(li);
  scrollDown(true);
}

function addSizeCard(r) {
  const li = document.createElement("li");
  li.className = "action size-card";
  const h = document.createElement("h3");
  h.textContent = `Votre pointure en ${r.line}`;
  const big = document.createElement("p");
  big.className = "size";
  big.textContent = r.size;
  const why = document.createElement("p");
  why.className = "why";
  why.textContent = r.text;
  const votes = document.createElement("p");
  votes.className = "votes";
  votes.textContent = `Le même conseil ${r.votes}`;
  li.append(h, big, why, votes);
  thread.appendChild(li);
  scrollDown(true);
}

async function sendSize(text) {
  document.querySelectorAll(".choices").forEach((c) => c.remove());
  const li = addMessage("client", text);
  sizing.push(text);
  busy = true;
  updateComposer();
  const stopTyping = showTyping();
  try {
    const r = await api("/api/pointure", { messages: sizing });
    li.querySelector(".meta").textContent = time();
    stopTyping();
    if (r.kind === "advice") { addSizeCard(r); sizing = null; }
    else { addMessage("nova", r.text); if (r.choices.length) addChoices(r.choices); }
  } catch (err) {
    stopTyping();
    sizing.pop();
    if (err.status === 401) { showLogin("Votre session a expiré : reconnectez-vous."); return; }
    addSystem(err.message);
  } finally {
    busy = false;
    updateComposer();
    input.focus();
  }
}

async function send(text, retryOf = null) {
  $("suggestions").hidden = true;
  if (!todayShown && thread.querySelector(".msg")) { addDay("Aujourd'hui"); }
  todayShown = true;
  document.querySelectorAll(".action.open").forEach((card) => card.remove());
  const li = retryOf || addMessage("client", text);
  li.classList.remove("failed");
  li.querySelector(".meta").textContent = "Envoi…";
  busy = true;
  updateComposer();
  const stopTyping = showTyping();
  try {
    const r = await api("/api/chat", { message: text });
    li.querySelector(".meta").textContent = time();
    const stick = nearBottom();
    stopTyping();
    addMessage("nova", r.reply, { sources: r.sources || [] });
    scrollDown(stick);
    addDecision(r.pending);
  } catch (err) {
    stopTyping();
    if (err.status === 401) { showLogin("Votre session a expiré : reconnectez-vous."); return; }
    markFailed(li, text);
    addSystem(err.message);
  } finally {
    busy = false;
    updateComposer();
    input.focus();
  }
}

$("compose").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text || busy) return;
  input.value = "";
  updateComposer();
  if (sizing) { sendSize(text); return; }
  send(text);
});

input.addEventListener("input", updateComposer);
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("compose").requestSubmit(); }
});

$("suggestions").addEventListener("click", (e) => {
  if (e.target.tagName !== "BUTTON" || busy) return;
  if (e.target.textContent === SIZE_START) { startSizing(); return; }
  send(e.target.textContent);
});

scroller.addEventListener("scroll", () => { $("toBottom").hidden = nearBottom(); });
$("toBottom").addEventListener("click", () => scrollDown(true));

// ---------- Ouvrir la conversation ----------
function showLogin(message = "") {
  $("chat").hidden = true;
  $("who").hidden = true;
  $("login").hidden = false;
  $("loginError").textContent = message;
  $("code").focus();
}

async function openChat() {
  const data = await api("/api/conversation");
  $("login").hidden = true;
  $("chat").hidden = false;
  $("who").hidden = false;
  $("whoName").textContent = data.name || data.customer;
  $("whoName").title = data.customer;
  thread.textContent = "";
  todayShown = !data.messages.length;
  if (data.messages.length) addDay("Conversation précédente");
  for (const m of data.messages) addMessage(m.role, m.text, { sources: m.sources || [], stamp: false });
  if (!data.messages.length) {
    addMessage("nova", `Bonjour${data.name ? " " + data.name : ""}, je suis Nova, l'assistant du service client de Kixora. ` +
      "Je peux suivre une commande, préparer un retour ou vous conseiller une taille. Que puis-je faire pour vous ?");
    $("suggestions").hidden = false;
  }
  addDecision(data.pending);
  scrollDown(true);
  updateComposer();
  input.focus();
}

$("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const button = $("loginBtn");
  $("loginError").textContent = "";
  button.disabled = true;
  button.textContent = "Connexion…";
  try {
    await api("/api/login", { access_code: $("code").value, customer_id: $("customer").value.trim().toUpperCase() });
    $("code").value = "";
    await openChat();
  } catch (err) { $("loginError").textContent = err.message; }
  finally { button.disabled = false; button.textContent = "Ouvrir la conversation"; }
});

// ---------- Le menu : effacer, se déconnecter ----------
function toggleMenu(open) {
  $("menu").hidden = !open;
  $("menuBtn").setAttribute("aria-expanded", String(open));
}
$("menuBtn").addEventListener("click", (e) => { e.stopPropagation(); toggleMenu($("menu").hidden); });
document.addEventListener("click", () => toggleMenu(false));
document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggleMenu(false); });

$("logout").addEventListener("click", async () => { await api("/api/logout", {}).catch(() => {}); location.reload(); });
$("forget").addEventListener("click", () => $("forgetDialog").showModal());
$("forgetDialog").addEventListener("close", async () => {
  // Le droit à l'effacement : la conversation enregistrée est supprimée, puis le client est déconnecté.
  if ($("forgetDialog").returnValue !== "confirm") return;
  await api("/api/conversation", null, "DELETE").catch(() => {});
  location.reload();
});

openChat().catch(() => showLogin());   // déjà connecté : la conversation s'ouvre directement
