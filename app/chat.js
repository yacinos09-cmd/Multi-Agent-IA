"use strict";
const $ = (s) => document.querySelector(s),
  feed = $("#feed"),
  q = $("textarea"),
  send = $("#send"),
  selector = $("#agents"),
  side = $("aside");
const params = new URLSearchParams(location.hash.slice(1)),
  key = params.get("link") || "";
const headers = {
  "X-Studio": "chat",
  "X-Link": key,
  "Content-Type": "application/json",
};
let agents = [],
  a,
  threads = [],
  active,
  busy = false,
  storage;
function el(p, t, text, cls = "") {
  const e = document.createElement(t);
  e.textContent = text;
  e.className = cls;
  p.append(e);
  return e;
}
function fail(msg) {
  $("#error").textContent = msg;
}
function disabled(flag) {
  busy = flag;
  for (const e of document.querySelectorAll(
    "button:not(#menu),select,textarea",
  ))
    e.disabled = flag || !a;
}
function list() {
  const node = $("#threads");
  node.replaceChildren();
  for (const t of threads) {
    if (!t.turns.length) continue;
    const b = el(
      node,
      "button",
      t.turns[0].slice(0, 65),
      active === t ? "active" : "",
    );
    b.onclick = () => openThread(t);
  }
}
function line(t, user) {
  const box = el(feed, "article", "", user ? "me" : "");
  if (!user) el(box, "small", a.name);
  return el(box, "span", t);
}
function openThread(t) {
  if (busy) return;
  active = t || { turns: [] };
  feed.replaceChildren();
  fail("");
  side.classList.remove("open");
  if (!active.turns.length) {
    const intro = el(feed, "div", "");
    intro.id = "intro";
    el(intro, "span", "◈", "mark");
    el(intro, "h1", a.name);
    el(intro, "p", a.welcome || "Bonjour ! Comment puis-je vous aider ?");
    for (const idea of a.suggestions) {
      el(intro, "button", idea).onclick = () => {
        q.value = idea;
        q.focus();
      };
    }
  }
  active.turns.forEach((v, i) => line(v, i % 2 === 0));
  list();
  feed.scrollTop = feed.scrollHeight;
}
async function choose() {
  a = agents.find((x) => x.id === selector.value);
  if (!a) return;
  $("#name").textContent = a.name;
  const bytes = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(key + "|" + a.id),
  );
  storage = "studio-" + Array.from(new Uint8Array(bytes)).join("-");
  threads = [];
  try {
    threads = JSON.parse(localStorage.getItem(storage) || "[]");
  } catch {}
  disabled(false);
  openThread(threads[0]);
}
async function init() {
  const r = await fetch("/directory", { headers, cache: "no-store" });
  if (!r.ok) throw Error();
  agents = await r.json();
  if (!agents.length) {
    const intro = el(feed, "div", "");
    intro.id = "intro";
    el(intro,"div","◈","mark");
    el(intro,"h1",key ? "Lien indisponible" : "Bienvenue");
    el(intro,"p",key ? "Ce lien a expiré ou cet agent a été désactivé. Demandez un nouveau lien." : "Aucun assistant n’est disponible sur cette page. Si vous avez reçu un lien de discussion, ouvrez-le en entier.");
    disabled(true);
    return;
  }
  for (const item of agents) el(selector, "option", item.name).value = item.id;
  if (agents.some((x) => x.id === params.get("agent")))
    selector.value = params.get("agent");
  selector.onchange = choose;
  await choose();
}
$("#menu").onclick = () => side.classList.toggle("open");
$("main").addEventListener("click", (e) => {
  if (e.target.id !== "menu") side.classList.remove("open");
});
$("#new").onclick = () => openThread();
$("#clear").onclick = () => {
  if (
    confirm("Effacer toutes les discussions de cet agent sur ce navigateur ?")
  ) {
    localStorage.removeItem(storage);
    threads = [];
    openThread();
  }
};
q.onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $("form").requestSubmit();
  }
};
$("form").onsubmit = async (e) => {
  e.preventDefault();
  const message = q.value.trim();
  if (!a || busy || !message) return;
  $("#intro")?.remove();
  fail("");
  line(message, true);
  q.value = "";
  const text = line("Je prépare votre réponse…", false);
  disabled(true);
  feed.scrollTop = feed.scrollHeight;
  try {
    const history = a.memory
      ? active.turns.slice(-2 * a.memory).map((v) => v.slice(0, 500))
      : [];
    const response = await fetch("/talk/" + a.id, {
      method: "POST",
      headers,
      body: JSON.stringify({ message, history }),
      signal: AbortSignal.timeout(840000),
    });
    if (!response.ok)
      throw Error(
        {
          403: "Lien désactivé ou agent indisponible.",
          422: "Message trop long.",
          429: "Trop de demandes, réessayez dans une minute.",
          502: "Le tunnel ne peut pas joindre Studio IA sur le PC.",
          503: "La file de demandes est pleine. Réessayez dans un instant.",
          504: "Délai de réponse du serveur dépassé.",
          524: "Cloudflare a interrompu la connexion pendant le calcul.",
          530: "Le tunnel vers Studio IA est inaccessible.",
        }[response.status] ||
          "Échec de la requête HTTP " + response.status,
      );
    const reader = response.body
      .pipeThrough(new TextDecoderStream())
      .getReader();
    let buffer = "",
      done = false,
      answer = "";
    for (;;) {
      const r = await reader.read();
      if (r.done) break;
      buffer += r.value;
      const frames = buffer.split("\n\n");
      buffer = frames.pop();
      for (const f of frames) {
        if (!f.startsWith("data: ")) continue;
        const data = JSON.parse(f.slice(6));
        if (data.error) throw Error(data.error);
        if (data.status) {
          text.textContent=data.status + (data.elapsed ? " · "+data.elapsed+" s" : "…");
          continue;
        }
        if (data.done) done = true;
        answer += data.delta || "";
        text.textContent = answer;
        feed.scrollTop = feed.scrollHeight;
      }
    }
    if (!done) throw Error("Réponse interrompue.");
    active.turns.push(message, answer);
    active.turns = active.turns.slice(-80);
    threads = [active, ...threads.filter((t) => t !== active)].slice(0, 20);
    try {
      localStorage.setItem(storage, JSON.stringify(threads));
    } catch {
      fail("Historique non enregistré sur ce navigateur.");
    }
    list();
  } catch (err) {
    text.textContent = err.name==="TimeoutError" ? "Délai du navigateur dépassé." : err instanceof TypeError ? "Connexion interrompue. Vérifiez le réseau puis réessayez." : err.message;
    q.value = message;
  } finally {
    disabled(false);
    q.focus();
  }
};
init().catch(() =>
  fail(
    "Impossible de charger les agents. Vérifiez votre lien et la connexion.",
  ),
);
