"use strict";
const $ = (id) => document.getElementById(id),
  token = location.hash.slice(1) || sessionStorage.admin;
sessionStorage.admin = token;
history.replaceState(null, "", "/");
let cfg,
  current = "",
  tab = 0,
  last,
  docKey = "",
  timer;
function notify(t) {
  clearTimeout(timer);
  $("info").textContent = t;
  timer = setTimeout(() => ($("info").textContent = ""), 9500);
}
async function api(path, body, method) {
  const form = body instanceof FormData;
  const r = await fetch(path, {
    method: method || (body === undefined ? "GET" : "POST"),
    headers: {
      "X-Admin": token,
      ...(form ? {} : { "Content-Type": "application/json" }),
    },
    body: form ? body : JSON.stringify(body),
  });
  const data = await r.json();
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : JSON.stringify(data.detail.map((d) => [d.loc, d.msg])),
    );
  return data;
}
function el(parent, tag, text = "", cls = "") {
  const e = document.createElement(tag);
  e.textContent = text;
  e.className = cls;
  parent.append(e);
  return e;
}
function btn(p, t, fn, cls = "") {
  const b = el(p, "button", t, cls);
  b.onclick = async () => {
    b.disabled = true;
    try {
      await fn();
    } catch (e) {
      notify(e.message);
    } finally {
      b.disabled = false;
    }
  };
  return b;
}
const labels = {
  name: "Nom",
  description: "Description",
  mission: "Mission et tâches autorisées",
  audience: "Public visé",
  tone: "Ton",
  output_style: "Format de réponse",
  welcome: "Message de bienvenue public",
  suggestions: "Exemples de questions publics · un par ligne (8 max.)",
  memory: "Échanges mémorisés (0 à 6)",
  tasks: "Autoriser la création de contenus et les recommandations",
  wa_number: "Numéro WhatsApp public avec indicatif, chiffres seuls",
  chat_port: "Port du chat privé sur le PC",
  domain: "Domaine",
  language: "Langue",
  system_prompt: "Consigne système",
  temperature: "Température",
  max_tokens: "Tokens maximum",
  top_k: "Passages retenus",
  threshold: "Similarité minimum",
  fallback: "Réponse hors périmètre",
  active: "Actif",
  general_knowledge:
    "Autoriser la culture générale en complément des documents",
  origins: "Origines HTTPS autorisées, une par ligne",
  backend: "Accélération",
  layers: "Couches GPU (−1 = auto)",
  context: "Contexte maximum",
  model: "Modèle actif",
  profiles: "Modèles par palier CPU / 6 / 12 / 24 Gio, un par ligne",
  embed: "Modèle d’embeddings CPU",
  engine: "URL locale du moteur",
  concurrency: "Générations simultanées",
  oom: "Repli automatique CPU",
  paused: "Pause de l’indexation",
  token: "Access Token",
  phone: "Phone Number ID",
  waba: "Business Account ID",
  verify: "Verify Token",
  secret: "App Secret",
  route: "Agent WhatsApp",
  homepage: "Agent public d’accueil",
  graph: "URL Graph versionnée",
  port: "Port du tunnel local",
  public: "URL publique HTTPS",
  proxy_ip:
    "Faire confiance à X-Real-IP (proxy local qui remplace cet en-tête uniquement)",
  cors: "Autoriser les widgets",
  rpm: "Requêtes par minute et par IP",
  limit: "Longueur maximale",
  models: "Dossier des modèles",
  data: "Dossier de données",
  retention: "Journal en jours",
  catalog: "Catalogue JSON · URL, SHA-256, octets",
  autostart: "Lancer à l’ouverture de session",
};
function fields(p, obj, keys) {
  const grid = el(p, "div", "", "grid"),
    readers = {};
  for (const k of keys) {
    const v = obj[k],
      arr = Array.isArray(v),
      area =
        arr ||
        [
          "system_prompt",
          "fallback",
          "catalog",
          "description",
          "mission",
          "welcome",
        ].includes(k);
    const l = el(grid, "label", labels[k], area ? "wide" : "");
    const choices = {
      tone: [
        "Professionnel",
        "Chaleureux",
        "Pédagogique",
        "Convaincant",
        "Formel",
        "Concis",
      ],
      output_style: [
        "Réponse directe",
        "Plan d’action",
        "Synthèse avec recommandations",
        "Étapes détaillées",
        "Texte prêt à publier",
        "Questions de qualification",
      ],
      backend: ["Auto", "CUDA", "Vulkan", "ROCm", "SYCL", "CPU"],
      homepage: ["", ...cfg.agents.map((a) => a.id)],
      route: ["", ...cfg.agents.map((a) => a.id)],
      model: [
        "Auto",
        ...new Set([...cfg.settings.profiles, cfg.settings.model]),
      ],
    }[k];
    const e = el(l, choices ? "select" : area ? "textarea" : "input");
    if (choices)
      for (const id of choices)
        el(
          e,
          "option",
          (k === "route" || k === "homepage")
            ? cfg.agents.find((a) => a.id === id)?.name || "Aucun"
            : id,
        ).value = id;
    if (typeof v === "boolean") {
      e.type = "checkbox";
      e.checked = v;
    } else {
      if (typeof v === "number") {
        e.type = "number";
        e.step = "any";
      }
      if (["token", "secret", "verify"].includes(k)) {
        e.type = "password";
        e.autocomplete = "new-password";
        e.onfocus = () => e.select();
      }
      e.value = arr
        ? v.join("\n")
        : k === "catalog"
          ? JSON.stringify(v, null, 2)
          : v;
    }
    readers[k] = () =>
      typeof v === "boolean"
        ? e.checked
        : typeof v === "number"
          ? e.valueAsNumber
          : arr
            ? e.value
                .split("\n")
                .map((x) => x.trim())
                .filter(Boolean)
            : k === "catalog"
              ? JSON.parse(e.value)
              : e.value.trim();
  }
  return () =>
    Object.fromEntries(Object.entries(readers).map(([k, f]) => [k, f()]));
}
const groups = [
  [
    "IA & GPU",
    "models backend layers context model profiles embed engine concurrency oom paused",
  ],
  ["WhatsApp", "token phone wa_number waba verify secret route graph"],
  ["Web & tunnel", "port chat_port public homepage cors proxy_ip"],
  ["Widget", "rpm limit"],
  ["Système & données", "data models retention autostart catalog"],
];
const action = async (op) => notify(await api("/action/" + op, {}));
function settings(p) {
  el(p, "h1", "Paramètres");
  const tabs = el(p, "div", "", "row");
  groups.forEach(([t], i) =>
    btn(
      tabs,
      t,
      () => {
        tab = i;
        render();
      },
      tab === i ? "on" : "",
    ),
  );
  const box = el(p, "section");
  if (tab === 0) {
    el(
      box,
      "p",
      "Choisissez le dossier avant le premier téléchargement. Les embeddings et l’OCR utilisent le CPU. Après un changement de modèle d’embeddings, réindexez vos documents.",
    );
    el(box, "pre").id = "hardware";
  }
  if (tab === 2) {
    el(box, "h3", "Page d’accueil du domaine");
    el(box, "p", "L’agent public répond à tous les visiteurs sans lien ni clé. Réservez-le aux documents publics. Choisissez Aucun pour retirer cet accès. Les liens individuels restent indépendants.");
    if (cfg.settings.public) {
      const link=el(box,"a","Ouvrir la page publique");
      link.href=cfg.settings.public;
      link.target="_blank";
      link.rel="noreferrer";
    }
    el(
      box,
      "p",
      "Configurez le reverse proxy vers http://127.0.0.1:" +
        cfg.settings.port +
        " uniquement. Dans Meta, utilisez " +
        (cfg.settings.public || "votre URL HTTPS") +
        "/webhook. Le test envoie le Verify Token à cette URL.",
    );
  }
  if (tab === 3)
    el(
      box,
      "p",
      "Gérez les clés publiques et les origines sur la fiche de chaque agent. Activez les widgets dans Web & tunnel.",
    );
  if (tab === 4)
    el(
      box,
      "p",
      "Changer le dossier de données ouvre un nouveau profil vide au prochain lancement. Sauvegardez le profil actuel avant de changer. Ne modifiez le catalogue qu’avec des empreintes vérifiées.",
    );
  const read = fields(box, cfg.settings, groups[tab][1].split(" ")),
    r = el(box, "div", "", "row");
  async function save() {
    const next = { ...cfg.settings, ...read() };
    if (next.homepage && next.homepage !== cfg.settings.homepage) {
      const name = cfg.agents.find(a=>a.id===next.homepage)?.name;
      if (!confirm("Publier "+name+" sur la page d’accueil ? Toute personne ayant accès au domaine pourra interroger ses documents.")) return;
    }
    notify(await api("/settings", next));
    await refresh();
  }
  btn(r, "Enregistrer", save, "primary");
  if (!tab) {
    btn(r, "Enregistrer et installer", async () => {
      await save();
      await action("start");
    });
    btn(r, "Redétecter le matériel", () => action("hardware"));
    btn(r, "Tester le modèle", () => action("test"));
    const diagnostics=el(box,"details");
    el(diagnostics,"summary","Diagnostic des demandes IA");
    el(diagnostics,"pre").id="diagnostics";
    btn(r, "Pause / reprise de l’indexation", async () => {
      await action("pause");
      await refresh();
    });
  }
  if (tab === 1) {
    btn(r, "Tester la connexion WhatsApp", () => action("meta"));
    el(box, "h3", "Journal");
    el(box, "pre").id = "events";
  }
  if (tab === 2) {
    btn(r, "Tester le webhook", () => action("web"));
    btn(r, "Copier la configuration Caddy", async () => {
      const u = new URL(cfg.settings.public);
      if (u.protocol !== "https:" || u.pathname !== "/")
        throw Error("Enregistrez une origine HTTPS à la racine du site.");
      const caddy =
        u.host +
        " {\n  reverse_proxy 127.0.0.1:" +
        cfg.settings.port +
        " {\n    header_up X-Real-IP {remote_host}\n    flush_interval -1\n  }\n}";
      await navigator.clipboard.writeText(caddy);
      notify("Configuration du proxy copiée");
    });
  }
  if (tab === 4) btn(r, "Créer une sauvegarde ZIP", () => action("backup"));
}
function profile(p) {
  const a = cfg.agents.find((a) => a.id === current) || cfg.default;
  el(p, "h1", a.name);
  const presets = {
    "Commercial & marketing": {
      domain: "Vente, publicité, marketing et croissance",
      mission:
        "Qualifier les prospects, analyser les besoins et concevoir des campagnes. Proposer des messages commerciaux et un plan de croissance avec indicateurs de suivi. Ne pas promettre de résultats.",
      audience: "Prospects et clients",
      tone: "Convaincant",
      output_style: "Synthèse avec recommandations",
      welcome: "Bonjour ! Quel produit ou service souhaitez-vous développer ?",
      suggestions: [
        "Propose une campagne pour un nouveau produit",
        "Rédige un message de prospection",
        "Prépare un plan de croissance sur 90 jours",
      ],
    },
    "Support client": {
      domain: "Assistance et service après-vente",
      mission:
        "Clarifier le problème, proposer les étapes documentées, puis orienter vers le service compétent si nécessaire.",
      audience: "Clients",
      tone: "Chaleureux",
      output_style: "Étapes détaillées",
      welcome: "Bonjour, comment puis-je vous aider ?",
      suggestions: [
        "Comment obtenir de l’aide ?",
        "Quelles sont les étapes de prise en charge ?",
      ],
    },
    Formation: {
      domain: "Formation et pédagogie",
      mission:
        "Expliquer les concepts selon le niveau de l’apprenant et proposer des exercices avec correction.",
      audience: "Apprenants",
      tone: "Pédagogique",
      output_style: "Étapes détaillées",
      welcome: "Bonjour ! Quel sujet voulez-vous explorer ?",
      suggestions: [
        "Prépare un quiz de révision",
        "Résume les notions essentielles",
      ],
    },
  };
  const bar = el(p, "div", "", "row");
  el(bar, "b", "Profils de départ");
  const box = el(p, "section");
  let read;
  function setup(obj) {
    box.replaceChildren();
    const basic = [
      "name",
      "domain",
      "description",
      "active",
      "mission",
      "audience",
      "tone",
      "output_style",
      "tasks",
      "system_prompt",
    ];
    el(box, "h2", "Spécialisation");
    const base = fields(box, obj, basic);
    el(box, "h2", "Accueil et dialogue");
    const talk = [
      "welcome",
      "suggestions",
      "memory",
      "language",
      "general_knowledge",
      "fallback",
    ];
    const dialogue = fields(box, obj, talk);
    const adv = el(box, "details");
    el(adv, "summary", "Paramètres du modèle, recherche et domaines autorisés");
    const other = fields(
      adv,
      obj,
      Object.keys(cfg.default).filter((k) => ![...basic, ...talk].includes(k)),
    );
    read = () => ({ ...base(), ...dialogue(), ...other() });
  }
  setup(a);
  for (const [k, v] of Object.entries(presets))
    btn(bar, k, () => {
      const support = k === "Support client";
      setup({
        ...read(),
        ...v,
        ...(!a.id ? { name: k } : {}),
        tasks: !support,
        general_knowledge: !support,
        max_tokens: 384,
        temperature: support ? 0.1 : 0.35,
      });
      notify("Profil appliqué. Vérifiez les paramètres puis enregistrez.");
    });
  const r = el(p, "div", "", "row");
  async function persist(copy) {
    const values = read();
    if (copy) values.name += " (copie)";
    current = await api(
      "/agent" + (!copy && a.id ? "?aid=" + a.id : ""),
      values,
    );
    await refresh();
  }
  btn(r, "Enregistrer", () => persist(false), "primary");
  if (!a.id) return;
  btn(r, "Dupliquer la configuration", () => persist(true));
  btn(
    r,
    "Supprimer",
    async () => {
      if (confirm("Supprimer cet agent et ses documents ?")) {
        await api("/agent/" + a.id, undefined, "DELETE");
        current = "";
        await refresh();
      }
    },
    "danger",
  );
  const access = el(p, "section");
  el(access, "h2", "Accès à cet agent");
  const local = el(access, "a", "Ouvrir le chat sur ce PC");
  local.href =
    "http://127.0.0.1:" + cfg.settings.chat_port + "/chat#agent=" + a.id;
  local.target = "_blank";
  local.rel = "noreferrer";
  el(
    access,
    "p",
    "Toute personne disposant d’un lien peut interroger cet agent. Partagez uniquement les documents destinés à ce public.",
  );
  for (const channel of ["web", "wa"]) {
    const code = a.links?.[channel],
      row = el(access, "div", "", "row");
    el(row, "b", channel === "web" ? "Lien web" : "Lien WhatsApp");
    const url =
      channel === "web"
        ? cfg.settings.public
          ? cfg.settings.public.replace(/\/$/, "") + "/chat#link=" + code
          : ""
        : cfg.settings.wa_number
          ? "https://wa.me/" +
            cfg.settings.wa_number +
            "?text=" +
            encodeURIComponent("Agent:" + code)
          : "";
    if (code && url) {
      btn(row, "Copier le lien", async () => {
        await navigator.clipboard.writeText(url);
        notify("Lien copié");
      });
      const link = el(row, "a", "Ouvrir");
      link.href = url;
      link.target = "_blank";
      link.rel = "noreferrer";
    }
    if (!url)
      el(
        row,
        "small",
        channel === "web"
          ? "Renseignez l’URL HTTPS dans Web & tunnel."
          : "Renseignez le numéro public et les identifiants Meta dans WhatsApp.",
      );
    for (const revoke of code ? [false, true] : [false])
      btn(
        row,
        revoke ? "Révoquer" : code ? "Renouveler" : "Créer le lien",
        async () => {
          if (code && !confirm("Invalider l’ancien lien ?")) return;
          await api("/share/" + a.id + "/" + channel + "?revoke=" + revoke, {});
          await refresh();
        },
      );
  }
  el(
    access,
    "small",
    "WhatsApp · Le client envoie le message prérempli. Le numéro retient l’agent pendant 24 h après le dernier message. /reset revient à l’agent par défaut.",
  );
  const docs = el(p, "section");
  el(docs, "h2", "Documents");
  const f = el(docs, "input");
  f.type = "file";
  f.multiple = true;
  f.accept = ".pdf,.docx,.md,.txt,.csv";
  const l = el(docs, "label", "OCR français / anglais pour PDF scanné"),
    ocr = el(l, "input");
  ocr.type = "checkbox";
  ocr.id = "ocr";
  btn(
    docs,
    "Importer",
    async () => {
      for (const file of f.files) {
        let fd = new FormData();
        fd.append("file", file);
        await api("/upload/" + a.id + "?ocr=" + ocr.checked, fd);
      }
      f.value = "";
      await poll();
    },
    "primary",
  );
  el(docs, "h3", "Pages web");
  const urls = el(docs, "textarea");
  urls.placeholder = "Une URL HTTPS par ligne — uniquement des pages publiques";
  btn(docs, "Importer les pages", async () => {
    const failed = [];
    for (const url of new Set(
      urls.value
        .split("\n")
        .map((x) => x.trim())
        .filter(Boolean),
    )) {
      try {
        await api("/page/" + a.id, { url });
      } catch (e) {
        failed.push(url);
        notify(e.message);
      }
    }
    urls.value = failed.join("\n");
    await poll();
  });
  el(docs, "div").id = "docs";
  const test = el(p, "section");
  el(test, "h2", "Bac à sable");
  const q = el(test, "textarea");
  q.placeholder = "Posez une question sur les documents enregistrés…";
  btn(
    test,
    "Interroger",
    async () => {
      details.hidden = true;
      details.open = false;
      res.textContent = "Je prépare ma réponse…";
      try {
        let x = await api("/ask/" + a.id, { message: q.value });
        res.textContent = x.text;
        details.hidden = !x.hits.length;
        excerpts.textContent = x.hits
          .map(
            (h) => h.score + " · " + h.name + " · " + h.section + "\n" + h.body,
          )
          .join("\n\n");
      } catch (e) {
        res.textContent = e.message;
      }
    },
    "primary",
  );
  const res = el(test, "div");
  res.style.whiteSpace = "pre-wrap";
  const details = el(test, "details");
  details.hidden = true;
  el(details, "summary", "Inspecter les passages récupérés");
  const excerpts = el(details, "pre");
  const w = el(p, "section");
  el(w, "h2", "Intégration web");
  const row = el(w, "div", "", "row");
  for (let revoke of [false, true])
    btn(row, revoke ? "Révoquer" : "Générer une clé", async () => {
      if (a.widget && !confirm("Invalider le widget existant ?")) return;
      await api("/key/" + a.id + "?revoke=" + revoke, {});
      await refresh();
    });
  if (a.widget && cfg.settings.public) {
    const snippet =
      '<script defer src="' +
      encodeURI(cfg.settings.public.replace(/\/$/, "")) +
      '/widget.js" data-key="' +
      a.widget +
      '"></script>';
    el(w, "pre", snippet);
    btn(w, "Copier le script", async () => {
      await navigator.clipboard.writeText(snippet);
      notify("Script copié");
    });
  } else
    el(
      w,
      "p",
      "Renseignez l’URL publique et générez une clé pour obtenir le script.",
    );
}
function render() {
  const n = $("nav"),
    p = $("view");
  n.replaceChildren();
  p.replaceChildren();
  docKey = "";
  btn(
    n,
    "Paramètres",
    () => {
      current = "";
      render();
    },
    !current ? "on" : "",
  );
  el(n, "small", "AGENTS");
  for (const a of cfg.agents)
    btn(
      n,
      (a.active ? "● " : "○ ") + a.name,
      () => {
        current = a.id;
        render();
      },
      current === a.id ? "on" : "",
    );
  btn(n, "＋ Créer un agent", () => {
    current = "new";
    render();
  });
  el(n, "small", "SESSION");
  btn(n, "Arrêter le serveur", async () => {
    if (confirm("Les canaux seront interrompus. Continuer ?"))
      await action("quit");
  });
  current ? profile(p) : settings(p);
  if (last) paint(last);
}
function paint(data) {
  const s = data.status;
  $("state").textContent = s.state + " · " + s.percent + " %";
  document.querySelector("progress").value = s.percent;
  $("sub").textContent = [s.backend, s.model, s.warning]
    .filter(Boolean)
    .join(" · ");
  if ($("hardware") && s.hardware) {
    const gb = (x) =>
      x == null ? "inconnu" : (x / 2 ** 30).toFixed(1) + " Gio";
    $("hardware").textContent =
      s.hardware.gpus
        .map(
          (g) => g.name + " · " + gb(g.total) + " · disponible ≈ " + gb(g.free),
        )
        .join("\n") +
      "\nRuntimes : " +
      s.hardware.runtimes.join(", ") +
      " · Disque libre : " +
      gb(s.hardware.disk);
  }
  if ($("diagnostics")) $("diagnostics").textContent=data.events.filter(e=>e.kind==="diagnostic IA").map(e=>new Date(e.ts*1000).toLocaleString()+" · "+e.detail).join("\n") || "Aucune erreur récente";
  if ($("events"))
    $("events").textContent = data.events
      .map(
        (e) =>
          new Date(e.ts * 1000).toLocaleString() +
          "  " +
          e.kind +
          " · " +
          e.detail,
      )
      .join("\n");
  if ($("docs") && docKey !== JSON.stringify(data.docs)) {
    docKey = JSON.stringify(data.docs);
    $("docs").replaceChildren();
    for (const d of data.docs.filter((d) => d.agent_id === current)) {
      const r = el(
        $("docs"),
        "div",
        (d.url || d.name) +
          " · " +
          d.state +
          " · " +
          d.count +
          " passages " +
          d.error,
        "entry",
      );
      for (const del of [false, true])
        btn(
          r,
          del ? "Supprimer" : d.url ? "Actualiser la page" : "Réindexer",
          async () => {
            if (del && !confirm("Supprimer le document ?")) return;
            await api(
              "/doc/" +
                d.agent_id +
                "/" +
                d.id +
                "?delete=" +
                del +
                "&ocr=" +
                ($("ocr").checked || !!d.ocr),
              {},
            );
            await poll();
          },
        );
    }
  }
}
async function refresh() {
  cfg = await api("/config");
  render();
}
async function poll() {
  last = await api("/state");
  paint(last);
}
refresh()
  .then(poll)
  .catch((e) => notify(e.message));
setInterval(
  () =>
    poll().catch(() => {
      $("state").textContent = "Serveur inaccessible";
    }),
  2000,
);
