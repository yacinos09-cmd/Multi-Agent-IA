(() => {
  const script = document.currentScript,
    key = script.dataset.key,
    base = new URL(script.src).origin;
  const host = document.createElement("div");
  document.body.append(host);
  const root = host.attachShadow({ mode: "closed" });
  root.innerHTML = `<style>
 :host{all:initial;position:fixed;bottom:16px;right:16px;z-index:2147483000;font:15px/1.5 system-ui;color:#122841}section{background:white;border-radius:18px;box-shadow:0 10px 48px #14274433;width:min(380px,calc(100vw - 32px));overflow:hidden;margin-bottom:10px}header,button{background:#006e60;color:white;padding:14px;font-weight:600}button{border:none;border-radius:24px;cursor:pointer}main{height:min(48vh,420px);overflow:auto;padding:14px}p{padding:9px;background:#eef4fa;white-space:pre-wrap;overflow-wrap:anywhere;border-radius:10px}p.user{background:#daf4eb;margin-left:24px}form{display:flex;gap:6px;padding:12px}input{min-width:0;flex:1;border:1px solid #adbdcc;border-radius:10px;padding:10px;font:inherit}#toggle{float:right}button:disabled{opacity:.55}</style>
 <section hidden><header>Assistant documentaire</header><main aria-live="polite">Comment puis-je vous aider ?</main><form><input required placeholder="Votre question" aria-label="Question"><button>Envoyer</button></form></section><button id="toggle">Discuter</button>`;
  const find = (t) => root.querySelector(t),
    panel = find("section"),
    main = find("main"),
    form = find("form"),
    input = find("input"),
    toggle = find("#toggle");
  toggle.onclick = () => {
    panel.hidden = !panel.hidden;
    toggle.textContent = panel.hidden ? "Discuter" : "Fermer";
    if (!panel.hidden) input.focus();
  };
  function line(t, cls = "") {
    const p = document.createElement("p");
    p.className = cls;
    p.textContent = t;
    main.append(p);
    main.scrollTop = main.scrollHeight;
    return p;
  }
  form.onsubmit = async (e) => {
    e.preventDefault();
    const message = input.value.trim();
    if (!message || input.disabled) return;
    line(message, "user");
    input.value = "";
    input.disabled = true;
    const response = line("Recherche…");
    try {
      const r = await fetch(base + "/chat/" + encodeURIComponent(key), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message }),
        signal: AbortSignal.timeout(840000),
      });
      if (!r.ok)
        throw Error(
          {
            429: "Trop de demandes. Réessayez dans une minute.",
            422: "Question trop longue.",
            503: "Service temporairement indisponible.",
          }[r.status] || "Accès refusé.",
        );
      const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "",
        complete = false;
      let answer = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += value;
        let frames = buffer.split("\n\n");
        buffer = frames.pop();
        for (const frame of frames) {
          if (!frame.startsWith("data: ")) continue;
          const item = JSON.parse(frame.slice(6));
          if(item.error) throw Error(item.error);
          if(item.status){response.textContent=item.status+" · "+item.elapsed+" s";continue}
          answer+=item.delta||"";
          response.textContent=answer;
          if (item.done) complete = true;
          main.scrollTop = main.scrollHeight;
        }
      }
      if (!complete) throw Error("Réponse interrompue.");
    } catch (err) {
      response.textContent =
        err instanceof TypeError
          ? "Connexion impossible ou site non autorisé."
          : err.message;
    } finally {
      input.disabled = false;
      input.focus();
    }
  };
})();
