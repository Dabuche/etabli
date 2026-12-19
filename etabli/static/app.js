/* Établi — interface. Aucun innerHTML avec des données : tout passe par textContent / MD.rendre. */
"use strict";
(function () {
  const $ = (s) => document.querySelector(s);
  const el = (tag, cls, txt) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (txt != null) n.textContent = txt;
    return n;
  };
  const SVG = "http://www.w3.org/2000/svg";
  const svg = (tag, attrs) => {
    const n = document.createElementNS(SVG, tag);
    for (const k in attrs || {}) n.setAttribute(k, attrs[k]);
    return n;
  };

  const S = {
    etat: null, dernierId: 0, source: null, droits: "rw", occupe: false,
    feuillet: null, segment: null, numFeuillet: 0, numOrdre: 0,
    annots: new Map(), ordres: new Map(), jointes: [], pieces: new Map(),
    traces: {}, vitesses: [], rejeu: true, paletteSel: 0,
  };

  // ============================================================ réseau
  async function post(route, corps) {
    const r = await fetch(route, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-Etabli": "1" },
      body: JSON.stringify(corps || {}),
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.erreur || "erreur " + r.status);
    return j;
  }
  async function get(route) {
    const r = await fetch(route, { credentials: "same-origin" });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.erreur || "erreur " + r.status);
    return j;
  }
  function toast(msg, ko) {
    const t = el("div", "toast" + (ko ? " ko" : ""), msg);
    $("#toasts").appendChild(t);
    setTimeout(() => t.remove(), ko ? 6000 : 3200);
  }

  function connecter() {
    if (S.source) S.source.close();
    const src = new EventSource("/api/flux?apres=" + S.dernierId);
    S.source = src;
    src.onmessage = (m) => {
      let ev;
      try { ev = JSON.parse(m.data); } catch { return; }
      if (ev.id) S.dernierId = Math.max(S.dernierId, ev.id);
      try { traiter(ev); } catch (e) { console.error(e, ev); }
    };
    src.onerror = () => { src.close(); setTimeout(connecter, 1200); };
  }

  // ============================================================ thème
  function theme(t) {
    document.documentElement.dataset.theme = t;
  }
  $("#btn-theme").addEventListener("click", () => {
    const t = document.documentElement.dataset.theme === "jour" ? "nuit" : "jour";
    theme(t);
    post("/api/theme", { theme: t }).catch(() => {});
  });

  // ============================================================ accueil
  function afficherAccueil() {
    $("#atelier").hidden = true;
    $("#accueil").hidden = false;
    const e = S.etat || {};
    const rec = e.recents || [];
    const inp = $("#in-dossier");
    if (!inp.value) inp.value = e.propose || (rec[0] && rec[0].dossier) || "";
    choisirDroits((rec[0] && rec[0].droits) || "rw");
    chargerPython();
    const ul = $("#recents");
    ul.textContent = "";
    $("#lbl-recents").hidden = !rec.length;
    rec.slice(0, 5).forEach((r) => {
      const li = el("li"), b = el("button");
      b.type = "button";
      b.appendChild(el("span", "droits", r.droits === "rw" ? "L+É" : "L"));
      b.appendChild(el("span", null, r.dossier));
      b.addEventListener("click", () => { inp.value = r.dossier; choisirDroits(r.droits); ouvrir(false); });
      li.appendChild(b);
      ul.appendChild(li);
    });
    carteModele(e.modele);
    setTimeout(() => inp.focus(), 50);
  }
  function choisirDroits(d) {
    S.droits = d;
    document.querySelectorAll("#bascule-droits button").forEach((b) =>
      b.setAttribute("aria-checked", String(b.dataset.droits === d)));
  }
  document.querySelectorAll("#bascule-droits button").forEach((b) =>
    b.addEventListener("click", () => choisirDroits(b.dataset.droits)));

  // ------------------------------------------------------------ Python proposé au modèle
  const AIDE_PY = {
    sien: "",
    utiliser: "Le modèle lance ses scripts avec cet environnement. Sans la case, il n'y installe rien.",
    copier: "Copié une fois dans le dossier (.venv-etabli), puis réutilisé ; l'original n'est jamais touché. Demande la lecture et l'écriture.",
  };
  function choisirPython(m) {
    S.python = Object.assign(S.python || {}, { mode: m });
    document.querySelectorAll("#bascule-python button").forEach((b) =>
      b.setAttribute("aria-checked", String(b.dataset.py === m)));
    $("#py-detail").hidden = m === "sien";
    $("#lbl-py-installer").hidden = m !== "utiliser";
    $("#py-aide").textContent = AIDE_PY[m] || "";
  }
  document.querySelectorAll("#bascule-python button").forEach((b) =>
    b.addEventListener("click", () => choisirPython(b.dataset.py)));
  async function chargerPython() {
    // réglage retenu pour ce dossier + environnements trouvés sur ce PC (conda, venvs du dossier)
    try {
      const r = await get("/api/pythons?dossier=" + encodeURIComponent($("#in-dossier").value || ""));
      const dl = $("#liste-pythons");
      dl.textContent = "";
      (r.proposes || []).forEach((p) => { const o = el("option"); o.value = p.valeur; o.label = p.libelle; dl.appendChild(o); });
      const g = r.reglage || { mode: "sien", source: "", installer: false };
      $("#in-python").value = g.source || "";
      $("#py-installer").checked = !!g.installer;
      choisirPython(g.mode || "sien");
    } catch (e) { choisirPython("sien"); }
  }
  $("#in-dossier").addEventListener("change", chargerPython);
  $("#btn-parcourir").addEventListener("click", async () => {
    const b = $("#btn-parcourir");
    b.disabled = true; b.textContent = "fenêtre ouverte…";
    try {
      const r = await post("/api/choisir-dossier", { depart: $("#in-dossier").value });
      if (r.dossier) { $("#in-dossier").value = r.dossier; chargerPython(); }
    } catch (e) { toast(e.message, true); }
    b.disabled = false; b.textContent = "Parcourir…";
  });
  $("#form-ouvrir").addEventListener("submit", (ev) => { ev.preventDefault(); ouvrir(); });

  async function ouvrir(avecPython = true) {
    const err = $("#err-ouvrir");
    err.hidden = true;
    const corps = { dossier: $("#in-dossier").value, droits: S.droits };
    if (avecPython && S.python) {
      corps.python = { mode: S.python.mode, source: $("#in-python").value, installer: $("#py-installer").checked };
    }
    const bo = $("#btn-ouvrir");
    if (corps.python && corps.python.mode === "copier") { bo.disabled = true; bo.firstChild.textContent = "Copie de l'environnement… "; }
    try {
      await post("/api/ouvrir", corps);
      await rafraichirEtat();
      afficherAtelier();
    } catch (e) {
      err.textContent = e.message;
      err.hidden = false;
    }
    bo.disabled = false; bo.firstChild.textContent = "Ouvrir l'atelier ";
  }

  function carteModele(m) {
    const c = $("#carte-modele");
    if (c.contains(document.activeElement) && document.activeElement.tagName !== "BUTTON") {
      majEtatLanceur(m); return;                 // ne pas effacer ce que l'on est en train de taper
    }
    c.textContent = "";
    if (!m) return;
    const l = el("div", "ligne");
    l.appendChild(el("span", "voyant " + (m.ok ? "ok" : "ko")));
    l.appendChild(el("b", null, m.ok ? (m.nom || "modèle local") : "Modèle hors ligne"));
    l.appendChild(el("span", null, m.ok ? `· ${fmtK(m.n_ctx)} de contexte · vision ${m.vision ? "oui" : "non"}` : "· " + m.url));
    c.appendChild(l);
    c.appendChild(lignePorts());
    const lz = (S.etat && S.etat.lanceur) || {};
    if (m.ok && !lz.lance_ici) return;
    // ---- formulaire de lancement (commande mémorisée)
    const f = el("div", "lanceur");
    const lab = el("label", "etiquette", "Commande de lancement du modèle");
    lab.htmlFor = "in-commande";
    const inp = el("input");
    inp.id = "in-commande"; inp.type = "text"; inp.spellcheck = false; inp.autocomplete = "off";
    inp.value = lz.commande || "";
    inp.placeholder = "ex. D:\\llama.cpp\\lancer-qwen4.ps1 -Vision   ou   llama-server -m modele.gguf --jinja -c 32768 --port {port}";
    const ligne2 = el("div", "ligne");
    const sel = el("select");
    sel.id = "in-interpreteur";
    [["auto", "Auto (.ps1 → PowerShell, sinon cmd)"], ["powershell", "PowerShell"], ["cmd", "Invite de commandes (cmd)"],
     ["anaconda", "Anaconda Prompt"]].forEach(([v, t]) => { const o = el("option", null, t); o.value = v; sel.appendChild(o); });
    sel.value = lz.interpreteur || "auto";
    const env = el("input");
    env.id = "in-conda"; env.type = "text"; env.placeholder = "environnement conda (option)";
    env.value = lz.env_conda || ""; env.hidden = sel.value !== "anaconda";
    sel.addEventListener("change", () => { env.hidden = sel.value !== "anaconda"; });
    const bD = el("button", "btn btn-plein", "Démarrer");
    bD.type = "button"; bD.id = "btn-lancer";
    bD.addEventListener("click", lancerModele);
    inp.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); lancerModele(); } });
    const bA = el("button", "btn btn-arret", "Arrêter");
    bA.type = "button"; bA.id = "btn-arreter-modele"; bA.hidden = !lz.lance_ici;
    bA.addEventListener("click", arreterModele);
    const bR = el("button", "btn", "Réessayer");
    bR.type = "button"; bR.addEventListener("click", sonder);
    ligne2.append(sel, env, bD, bA, bR);
    const etat = el("div", "lanceur-etat");
    etat.id = "lanceur-etat";
    f.append(lab, inp, ligne2, etat);
    c.appendChild(f);
    majEtatLanceur(m);
  }
  function lignePorts() {
    // port du modèle (pris aussitôt) et port d'Établi (au prochain démarrage)
    const p = (S.etat && S.etat.ports) || {};
    const d = el("div", "ligne ports");
    const champ = (id, val, titre) => {
      const i = el("input"); i.id = id; i.type = "number"; i.min = 1024; i.max = 65535; i.value = val || ""; i.title = titre;
      return i;
    };
    const pm = champ("in-port-modele", p.modele, "Port sur lequel le modèle (llama-server) écoute");
    const pe = champ("in-port-etabli", p.etabli, "Port de cette interface (pris au prochain démarrage d'Établi)");
    const b = el("button", "btn", "Appliquer");
    b.type = "button";
    b.addEventListener("click", async () => {
      try {
        const r = await post("/api/ports", { port_modele: pm.value, port_etabli: pe.value });
        await rafraichirEtat();
        toast(`Modèle attendu sur le port ${r.port_modele}` + (r.port_etabli !== r.port_actuel
          ? ` · Établi écoutera sur ${r.port_etabli} au prochain démarrage` : ""));
        carteModele(S.etat.modele);
      } catch (e) { toast(e.message, true); }
    });
    d.append(el("span", null, "Port du modèle"), pm, el("span", null, "· Établi"), pe, b);
    if (p.actuel && p.etabli && p.actuel !== p.etabli) d.appendChild(el("small", null, `(actuellement ${p.actuel})`));
    return d;
  }
  function majEtatLanceur(m) {
    const lz = (S.etat && S.etat.lanceur) || {};
    const e = $("#lanceur-etat");
    if (!e) return;
    const txt = {
      chargement: "⏳ Chargement du modèle… " + (lz.message || ""),
      pret: "✓ Modèle prêt " + (lz.message ? "(" + lz.message + ")" : ""),
      echec: "✗ " + (lz.message || "échec du lancement"),
      arrete: "Modèle arrêté.",
    }[lz.etat] || (m && m.ok ? "" : "La commande s'ouvre dans une console réduite ; elle est retenue pour la prochaine fois.");
    e.textContent = txt;
    e.className = "lanceur-etat " + (lz.etat || "");
    const bD = $("#btn-lancer"), bA = $("#btn-arreter-modele");
    if (bD) { bD.disabled = lz.etat === "chargement" || !!(m && m.ok); bD.textContent = lz.etat === "chargement" ? "Chargement…" : "Démarrer"; }
    if (bA) bA.hidden = !lz.lance_ici;
  }
  async function lancerModele() {
    const inp = $("#in-commande");
    if (!inp || !inp.value.trim()) {
      if ($("#accueil").hidden) { toast("Indiquez la commande de lancement sur l'écran d'accueil (Ctrl+K → Changer de dossier)", true); return; }
      toast("Tapez d'abord la commande qui lance le modèle", true); if (inp) inp.focus(); return;
    }
    try {
      const r = await post("/api/lancer-modele", { commande: inp.value, interpreteur: $("#in-interpreteur").value,
                                                   env_conda: $("#in-conda").value });
      S.etat = S.etat || {};
      S.etat.lanceur = Object.assign({}, S.etat.lanceur, r, { commande: inp.value, interpreteur: $("#in-interpreteur").value,
                                                               env_conda: $("#in-conda").value });
      majEtatLanceur(S.etat.modele);
      toast("Commande lancée dans une console réduite");
      if (r.avertissement) toast(r.avertissement, true);
    } catch (e) { toast(e.message, true); }
  }
  async function lancerMemorise() {
    const lz = (S.etat && S.etat.lanceur) || {};
    if (!lz.commande) { toast("Aucune commande retenue : saisissez-la sur l'écran d'accueil", true); return; }
    try {
      const r = await post("/api/lancer-modele", { commande: lz.commande, interpreteur: lz.interpreteur, env_conda: lz.env_conda });
      Object.assign(S.etat.lanceur, r);
      toast("Démarrage du modèle…");
      if (r.avertissement) toast(r.avertissement, true);
    } catch (e) { toast(e.message, true); }
  }
  async function arreterModele() {
    try {
      const r = await post("/api/arreter-modele");
      Object.assign(S.etat.lanceur, r);
      majEtatLanceur(S.etat.modele);
      toast("Modèle arrêté");
    } catch (e) { toast(e.message, true); }
  }
  async function sonder() {
    try {
      const m = await post("/api/sonder");
      if (S.etat) S.etat.modele = m;
      carteModele(m);
      cartouche();
      toast(m.ok ? "Modèle joint : " + m.nom : "Toujours injoignable", !m.ok);
    } catch (e) { toast(e.message, true); }
  }

  // ============================================================ atelier
  async function rafraichirEtat() {
    S.etat = await get("/api/etat");
    return S.etat;
  }

  function boutonWeb() {
    const b = $("#btn-web"), ouvert = !!(S.etat && S.etat.web);
    b.className = "btn-web " + (ouvert ? "web-ouvert" : "web-coupe");
    b.textContent = ouvert ? "● INTERNET : OUVERT" : "● INTERNET : COUPÉ";
    b.setAttribute("aria-pressed", String(ouvert));
    b.title = ouvert ? "Internet ouvert : le modèle peut chercher et lire des pages publiques. Cliquez pour couper."
                     : "Internet coupé : le modèle ne peut rien chercher ni lire en ligne. Cliquez pour l'ouvrir.";
  }
  async function basculerWeb() {
    const ouvert = !S.etat.web;
    try {
      await post("/api/web", { ouvert });
      S.etat.web = ouvert;
      boutonWeb();
      cartouche();
      if (ouvert) toast("Internet ouvert : le modèle peut chercher et lire des pages. Non mémorisé.");
    } catch (e) { toast(e.message, true); }
  }
  $("#btn-web").addEventListener("click", basculerWeb);

  function afficherAtelier() {
    $("#accueil").hidden = true;
    $("#atelier").hidden = false;
    const e = S.etat;
    postes();
    niveaux();
    boutonWeb();
    effortUI(e.effort);
    racine();
    chargerArbre("", $("#arbre"));
    jauge(e.jauge);
    cartouche();
    S.pieces.clear();
    $("#pieces").textContent = "";
    if (!(e.pieces || []).length) $("#pieces").appendChild(el("p", "vide", "Glissez ici des images, PDF ou fichiers texte — ou collez une capture (Ctrl+V)."));
    (e.pieces || []).forEach((p) => ajouterPiece(p, false));
    registre();
    pastillesSkills();
    get("/api/skills").then((r) => { S.skillsListe = r.disponibles; }).catch(() => {});   // pour /nom-du-skill
    if (!$("#fil").children.length) videFil();
    $("#saisie").focus();
  }

  function postes() {
    const nav = $("#postes");
    nav.textContent = "";
    S.etat.postes.forEach((p, k) => {
      const b = el("button");
      b.title = `${p.accroche} — Alt+${k + 1}`;
      b.appendChild(el("span", "g", p.glyphe));
      b.appendChild(document.createTextNode(p.nom));
      b.setAttribute("aria-pressed", String(p.id === S.etat.poste));
      b.addEventListener("click", () => choisirPoste(p.id));
      nav.appendChild(b);
    });
    const p = posteCourant();
    $("#poste-actif").textContent = p ? `${p.glyphe} ${p.nom} — ${p.accroche}` : "";
    $("#poste-actif").title = p ? `${p.outils.length} outil(s) : ${p.outils.join(", ") || "aucun"}. Changer d'onglet garde la conversation.` : "";
  }
  const posteCourant = () => S.etat.postes.find((p) => p.id === S.etat.poste);

  // ------------------------------------------------------------ rôles (action ponctuelle)
  // ------------------------------------------------------------ skills (savoir-faire SKILL.md)
  function skillsEtat() { return (S.etat && S.etat.skills) || { actifs: [], auto: true }; }
  function pastillesSkills() {
    const box = $("#skills-actifs");
    box.textContent = "";
    skillsEtat().actifs.forEach((nom) => {
      const p = box.appendChild(el("span", "skill-pastille"));
      p.title = "Skill actif : appliqué à chaque demande jusqu'à ce que vous le retiriez";
      p.appendChild(el("span", "g", "✦"));
      p.appendChild(document.createTextNode(nom));
      const x = p.appendChild(el("button", null, "✕"));
      x.type = "button";
      x.title = "Retirer ce skill";
      x.addEventListener("click", () => actionSkill("retirer", { nom }));
    });
  }
  async function actionSkill(action, extra) {
    try {
      const r = await post("/api/skills", Object.assign({ action }, extra || {}));
      if (r && r.actifs) {
        S.etat.skills = { actifs: r.actifs, auto: r.auto };
        S.skillsListe = r.disponibles;
        pastillesSkills();
      }
      return r;
    } catch (e) { toast(e.message, true); return null; }
  }
  async function ouvrirSkills() {
    try { S.skillsListe = (await get("/api/skills")).disponibles; } catch (e) { return toast(e.message, true); }
    ouvrirPalette("Skills");
  }
  async function activerSkill(nom) {
    if (!nom) return ouvrirSkills();
    if (await actionSkill("activer", { nom })) toast(`Skill ${nom} actif : il s'applique à vos prochaines demandes`);
  }
  async function basculerAutoSkills(arg) {
    const v = (arg || "").trim().toLowerCase();
    const active = v === "on" ? true : v === "off" ? false : !skillsEtat().auto;
    if (await actionSkill("auto", { active }))
      toast(active ? "Le modèle peut choisir seul un skill (il voit leur liste)" : "Le modèle n'utilise que les skills que vous activez");
  }
  async function vueSkill(nom) {
    let base, ex = null;
    try { base = await get("/api/skills"); } catch (e) { return toast(e.message, true); }
    if (nom) { ex = await actionSkill("lire", { nom }); if (!ex) return; }
    const page = nouveauFeuilletIA();
    const md = page.appendChild(el("div", "md memoire skill-form"));
    md.appendChild(el("h3", null, ex ? `Modifier le skill ${ex.nom}` : "Nouveau skill"));
    md.appendChild(el("p", null, "Remplissez chaque section : des étapes concrètes et des règles précises font un skill efficace. "
      + "Les commentaires <!-- … --> disent quoi écrire, effacez-les ou laissez-les. Vous pouvez aussi écrire quelques lignes "
      + "puis « Faire compléter par le modèle »."));
    const champ = (titre, aide) => { md.appendChild(el("h4", null, titre)); if (aide) md.appendChild(el("p", "skill-aide", aide)); };
    champ("Nom", "minuscules, chiffres et tirets ; c'est aussi la commande /skill nom (ex. stats-comme-moi)");
    const iNom = md.appendChild(el("input", "memoire-texte"));
    iNom.value = ex ? ex.nom : ""; iNom.spellcheck = false; iNom.placeholder = "stats-comme-moi";
    if (ex) iNom.readOnly = true;
    champ("Description : quand l'utiliser", "une phrase ; le modèle s'en sert pour décider seul d'appliquer ce skill");
    const iDesc = md.appendChild(el("input", "memoire-texte"));
    iDesc.value = ex ? ex.description : ""; iDesc.placeholder = "Analyse statistique d'un jeu de données, à ma façon (pandas, scipy)";
    champ("Portée", null);
    const portee = md.appendChild(el("div", "skill-portee"));
    let choix = ex ? ex.portee : "global";
    [["global", "Tous les projets"], ["projet", "Ce projet seulement"]].forEach(([v, t]) => {
      const b = portee.appendChild(el("button", "btn", t));
      b.type = "button";
      b.setAttribute("aria-pressed", String(v === choix));
      if (ex) b.disabled = true;
      b.addEventListener("click", () => { choix = v; portee.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); });
    });
    champ("Instructions", null);
    const tCorps = md.appendChild(el("textarea", "memoire-texte"));
    tCorps.value = ex ? ex.corps : base.modele; tCorps.rows = 22; tCorps.spellcheck = true;
    const barre = md.appendChild(el("div", "memoire-actions"));
    const bouton = (txt, cls, f) => { const b = barre.appendChild(el("button", "btn" + (cls ? " " + cls : ""), txt)); b.type = "button"; b.addEventListener("click", f); return b; };
    const enregistrer = async (activer) => {
      const r = await actionSkill("enregistrer", { nom: iNom.value.trim(), description: iDesc.value, corps: tCorps.value, portee: choix });
      if (!r) return;
      toast(`Skill ${r.nom} enregistré (${r.portee === "projet" ? "ce projet" : "tous les projets"})`);
      get("/api/skills").then((x) => { S.skillsListe = x.disponibles; }).catch(() => {});
      if (activer) await activerSkill(r.nom);
    };
    bouton("Enregistrer", "btn-plein", () => enregistrer(false));
    bouton("Enregistrer et activer", "", () => enregistrer(true));
    const bComp = bouton("Faire compléter par le modèle", "", async () => {
      bComp.disabled = true; bComp.textContent = "Le modèle écrit…";
      const r = await actionSkill("completer", { nom: iNom.value.trim(), description: iDesc.value, corps: tCorps.value });
      bComp.disabled = false; bComp.textContent = "Faire compléter par le modèle";
      if (!r) return;
      if (r.description && !iDesc.value.trim()) iDesc.value = r.description;
      tCorps.value = r.corps;
      toast("Proposition du modèle : relisez avant d'enregistrer");
    });
    S.feuillet = null;
    defiler(true);
    (ex ? iDesc : iNom).focus();
  }
  async function lancerRole(id, texteForce) {
    if (S.occupe) return toast("Un tour est en cours : attendez sa fin (un modèle local fait une chose à la fois)", true);
    const brut = texteForce != null ? texteForce : saisie.value.trim();
    const texte = brut.startsWith("/") ? "" : brut;
    try {
      await post("/api/envoyer", { texte, role: id, pieces: S.jointes.map((p) => p.id) });
      if (texteForce == null) saisie.value = "";
      S.jointes = []; chipsJointes(); ajuster();
      collerEnBas = true;
    } catch (e) { toast(e.message, true); }
  }

  async function choisirPoste(id) {
    try {
      const r = await post("/api/poste", { poste: id });
      S.etat.poste = id;
      postes();
      effortUI(r.effort || posteCourant().effort);
      if ($("#fil .fil-vide")) videFil();
    } catch (e) { toast(e.message, true); }
  }

  function niveaux() {
    const box = $("#niveaux");
    box.textContent = "";
    S.etat.niveaux.forEach((n) => {
      const b = el("button", null, n.nom);
      b.dataset.niveau = n.id;
      b.setAttribute("aria-pressed", String(n.id === S.etat.niveau));
      b.title = n.aide;
      b.addEventListener("click", () => choisirNiveau(n.id));
      box.appendChild(b);
    });
    const n = S.etat.niveaux.find((x) => x.id === S.etat.niveau);
    $("#niveau-aide").textContent = n ? n.aide.charAt(0).toUpperCase() + n.aide.slice(1) + "." : "";
  }
  async function choisirNiveau(id) {
    try {
      await post("/api/niveau", { niveau: id });
      S.etat.niveau = id;
      niveaux();
      cartouche();
      if (id === "confiance") toast("Confiance : fichiers, scripts et outils courants passent sans vous demander. Non mémorisé.");
      if (id === "auto") toast("Auto : tout ce que la garde laisse passer s'exécute, pip compris ; seules les suppressions vous sont demandées. Non mémorisé.");
    } catch (e) { toast(e.message, true); }
  }

  function effortUI(v) {
    document.querySelectorAll("#effort button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.effort === v)));
  }
  document.querySelectorAll("#effort button").forEach((b) => b.addEventListener("click", async () => {
    try { await post("/api/effort", { effort: b.dataset.effort }); effortUI(b.dataset.effort); } catch (e) { toast(e.message, true); }
  }));

  function racine() {
    const r = $("#racine");
    r.textContent = "";
    r.appendChild(el("span", "badge-droits " + S.etat.droits, S.etat.droits === "rw" ? "LECTURE + ÉCRITURE" : "LECTURE SEULE"));
    r.appendChild(el("span", null, S.etat.dossier));
    r.title = "Changer de dossier : Ctrl+K puis « dossier »";
  }

  // ------------------------------------------------------------ arbre
  async function chargerArbre(rel, cible) {
    let data;
    try { data = await get("/api/arbre?rel=" + encodeURIComponent(rel)); } catch (e) {
      cible.appendChild(el("div", "vide", e.message));
      return;
    }
    cible.textContent = "";
    data.entrees.forEach((e) => cible.appendChild(noeud(e)));
    if (data.tronque) cible.appendChild(el("div", "noeud", "…"));
  }
  function noeud(e) {
    const n = el("div", "noeud " + e.genre + (e.scelle ? " scelle" : ""));
    n.dataset.rel = e.rel;
    const l = el("div", "ligne");
    l.setAttribute("role", "treeitem");
    if (e.scelle) l.appendChild(el("i", "droit-pastille scelle", "✶"));
    else l.appendChild(pastilleDroit(e, n));
    l.appendChild(el("span", "fleche", e.genre === "dossier" ? "▶" : ""));
    l.appendChild(el("span", "nom", e.nom));
    const tr = S.traces[e.rel] || e.trace;
    if (tr) l.appendChild(el("i", "pt " + tr));
    l.title = e.scelle ? "Scellé : le modèle ne peut jamais lire ce fichier (secret ou zone protégée)."
      : e.genre === "dossier" ? e.rel : `${e.rel}${e.taille != null ? " · " + fmtOctets(e.taille) : ""} — clic : citer dans le message`;
    n.appendChild(l);
    if (e.genre === "dossier" && !e.scelle) {
      const enf = el("div", "enfants");
      enf.hidden = true;
      n.appendChild(enf);
      l.addEventListener("click", () => {
        const ouvert = n.classList.toggle("ouvert");
        enf.hidden = !ouvert;
        if (ouvert && !enf.dataset.charge) { enf.dataset.charge = "1"; chargerArbre(e.rel, enf); }
      });
    } else if (e.genre === "fichier" && !e.scelle) {
      l.addEventListener("click", () => citer(e.rel));
    }
    return n;
  }
  // ------------------------------------------------------------ droits par fichier (pastille à gauche)
  const DROIT_TXT = { "-": "∅", r: "L", rw: "L+É" };
  const DROIT_AIDE = { "-": "masqué au modèle", r: "lecture seule", rw: "lecture + écriture" };
  const CYCLE = [null, "r", "rw", "-"];                 // hérité → L → L+É → masqué → hérité
  function pastilleDroit(e, n) {
    const eff = e.droits === "-" ? "-" : e.droits.includes("w") ? "rw" : "r";
    const b = el("button", "droit-pastille d-" + (eff === "-" ? "masque" : eff) + (e.regle ? " explicite" : ""), DROIT_TXT[eff]);
    b.type = "button";
    b.title = `${e.rel} : ${DROIT_AIDE[eff]} pour le modèle (${e.regle ? "règle posée ici" : "hérité"}).\n`
      + (e.regle === "rw" && eff !== "rw" ? "Écriture impossible pour ce type de fichier (liste d'extensions modifiables du noyau).\n" : "")
      + "Clic : hérité → L → L+É → masqué. Les secrets restent scellés quoi qu'il arrive.";
    b.addEventListener("click", async (ev) => {
      ev.stopPropagation();
      const suivant = CYCLE[(CYCLE.indexOf(e.regle || null) + 1) % CYCLE.length];
      try {
        await post("/api/droit", { rel: e.rel, mode: suivant });
        await rafraichirNoeud(n, e.rel);
        toast(`${e.rel} : ${suivant ? DROIT_AIDE[suivant] : "droit hérité"}`);
      } catch (err) { toast(err.message, true); }
    });
    return b;
  }
  async function rafraichirNoeud(n, rel) {
    const parent = rel.includes("/") ? rel.slice(0, rel.lastIndexOf("/")) : "";
    const data = await get("/api/arbre?rel=" + encodeURIComponent(parent));
    const e2 = data.entrees.find((x) => x.rel === rel);
    if (!e2) return;
    const etaitOuvert = n.classList.contains("ouvert");
    const neuf = noeud(e2);
    n.replaceWith(neuf);
    if (etaitOuvert) neuf.querySelector(".ligne").click();      // recharge les enfants avec leurs nouveaux droits
  }

  function citer(rel) {
    const t = $("#saisie");
    const ins = "`" + rel + "` ";
    const p = t.selectionStart ?? t.value.length;
    t.value = t.value.slice(0, p) + ins + t.value.slice(p);
    t.focus();
    t.selectionStart = t.selectionEnd = p + ins.length;
    ajuster();
  }
  function marquerTrace(rel, nature) {
    S.traces[rel] = nature;
    const n = document.querySelector(`.noeud[data-rel="${CSS.escape(rel)}"] > .ligne`);
    if (!n) return;
    let pt = n.querySelector(".pt");
    if (!pt) { pt = el("i"); n.appendChild(pt); }
    pt.className = "pt " + nature + " neuf";
  }

  // ------------------------------------------------------------ manomètre
  function jauge(s) {
    const box = $("#manometre");
    if (!s) { box.textContent = ""; return; }
    // avec un seuil de compaction : cadran sur tout le contexte (-c), outils et gabarit comptés
    const usable = s.limite ? Math.max(1, s.n_ctx) : Math.max(1, Math.round(s.n_ctx * (1 - (s.safety || 0.08))));
    const sys = Math.max(0, s.prompt_tokens - s.history_tokens - s.tool_tokens) + (s.limite ? (s.surcout || 0) : 0);
    const part = (x) => Math.min(100, (x / usable) * 100);
    const pct = Math.min(100, s.used_pct || 0);
    if (!box.firstChild) {
      const g = svg("svg", { viewBox: "0 0 230 140" });
      const arc = "M 25 115 A 90 90 0 0 1 205 115";
      g.appendChild(svg("path", { d: arc, class: "mano-fond", pathLength: "100" }));
      ["sys", "hist", "outils"].forEach((k) => g.appendChild(svg("path", { d: arc, class: "mano-seg seg-" + k, pathLength: "100", "stroke-dasharray": "0 100" })));
      for (let k = 0; k <= 10; k++) {
        const a = Math.PI * (1 - k / 10);
        const r1 = k % 5 ? 76 : 71, r2 = 81;
        g.appendChild(svg("line", { x1: 115 + r1 * Math.cos(a), y1: 115 - r1 * Math.sin(a), x2: 115 + r2 * Math.cos(a), y2: 115 - r2 * Math.sin(a), class: "mano-grad" }));
      }
      g.appendChild(svg("line", { x1: 115, y1: 115 - 68, x2: 115, y2: 115 - 90, class: "mano-seuil" }));
      const aig = svg("line", { x1: 115, y1: 115, x2: 115, y2: 42, class: "mano-aiguille" });
      g.appendChild(aig);
      g.appendChild(svg("circle", { cx: 115, cy: 115, r: 5, class: "mano-pivot" }));
      const v = svg("text", { x: 115, y: 100, class: "mano-val" });
      const sous = svg("text", { x: 115, y: 136, class: "mano-sous" });
      g.appendChild(v); g.appendChild(sous);
      box.appendChild(g);
    }
    const g = box.firstChild;
    const couleurs = { sys: "var(--encre-3)", hist: "var(--bleu)", outils: "var(--laiton)" };
    let debut = 0;
    [["sys", part(sys)], ["hist", part(s.history_tokens)], ["outils", part(s.tool_tokens)]].forEach(([k, v]) => {
      const p = g.querySelector(".seg-" + k);
      p.style.stroke = couleurs[k];
      p.setAttribute("stroke-dasharray", `0 ${debut} ${v} 100`);
      debut += v;
    });
    g.querySelector(".mano-aiguille").style.transform = `rotate(${-90 + pct * 1.8}deg)`;
    g.querySelector(".mano-val").textContent = Math.round(pct) + " %";
    const seuil = g.querySelector(".mano-seuil");
    if (s.limite) {
      seuil.style.display = "";
      seuil.style.transform = `rotate(${-90 + Math.min(100, (s.limite / usable) * 100) * 1.8}deg)`;
      seuil.innerHTML = "";
      seuil.appendChild(svg("title", {})).textContent = `compaction automatique à ${fmtK(s.limite)} jetons`;
    } else seuil.style.display = "none";
    g.querySelector(".mano-sous").textContent = s.limite
      ? `${fmtK(s.occupation)} / ${fmtK(usable)} · compacte à ${Math.round((s.limite / usable) * 100)} %`
      : `${fmtK(s.prompt_tokens)} / ${fmtK(usable)} jetons`;
    const lg = $("#jauge-legende");
    lg.textContent = "";
    [["Consignes", sys, couleurs.sys], ["Conversation", s.history_tokens, couleurs.hist], ["Outils", s.tool_tokens, couleurs.outils], [s.limite ? "Avant compaction" : "Libre", s.free, "var(--trait)"]]
      .forEach(([n, v, c]) => {
        const sp = el("span");
        const i = el("i"); i.style.background = c;
        sp.appendChild(i); sp.appendChild(document.createTextNode(n)); sp.appendChild(el("b", null, fmtK(v)));
        lg.appendChild(sp);
      });
    if (s.compressions) lg.appendChild(el("span", null, `compactions : ${s.compressions}${s.resume ? " · résumé gardé" : ""}`));
  }

  // ------------------------------------------------------------ cartouche
  function cartouche() {
    const e = S.etat;
    if (!e) return;
    const m = e.modele || {};
    const c = $("#cartouche");
    c.textContent = "";
    const cell = (lbl, val, cls, titre, clic) => {
      const d = el("div", clic ? "clic" : null);
      d.appendChild(el("span", "lbl", lbl));
      const v = el("span", "val " + (cls || ""), val);
      d.appendChild(v);
      if (titre) d.title = titre;
      if (clic) d.addEventListener("click", clic);
      c.appendChild(d);
    };
    const nomDossier = (e.dossier || "").split(/[\\/]/).filter(Boolean).pop() || "—";
    cell("Projet", nomDossier, "serif", e.dossier, () => afficherAccueil());
    const lz = e.lanceur || {};
    cell("Modèle", m.ok ? (m.nom || "local") : (lz.etat === "chargement" ? "chargement…" : (lz.commande ? "hors ligne · cliquer pour démarrer" : "injoignable")),
         m.ok ? "" : "ko", m.url, () => (!m.ok && lz.commande && lz.etat !== "chargement") ? lancerMemorise() : sonder());
    cell("Contexte", m.n_ctx ? fmtK(m.n_ctx) + " jetons" : "—");
    cell("Vision", m.vision ? "oui" : "non", m.vision ? "ok" : "");
    cell("Garde", (e.niveaux.find((n) => n.id === e.niveau) || {}).nom || e.niveau, ["confiance", "auto"].includes(e.niveau) ? "ko" : "");
    if (e.web) cell("Réseau", "Internet ouvert", "ko", "Le bouton Internet est ouvert : le modèle peut chercher et lire des pages publiques.");
    else cell("Réseau", "127.0.0.1 seul ✓", "ok", "Établi ne contacte que le serveur du modèle sur cette machine. Interface servie en local, sans aucune ressource externe.");
    const d = new Date();
    cell("Feuille", `${String(S.numFeuillet).padStart(3, "0")} · ${d.toLocaleDateString("fr-FR")}`, "");
  }

  // ------------------------------------------------------------ pièces
  function ajouterPiece(p, joindre) {
    S.pieces.set(p.id, p);
    const box = $("#pieces");
    const vide = box.querySelector(".vide");
    if (vide) vide.remove();
    const d = el("div", "piece");
    d.title = p.rel + " — clic : joindre au prochain message";
    const v = el("div", "vignette");
    if (p.genre === "image") {
      const img = el("img");
      img.src = "/api/piece/" + p.id;
      img.alt = p.nom;
      v.appendChild(img);
    } else v.appendChild(el("span", "type", p.genre === "pdf" ? "PDF" : "TXT"));
    d.appendChild(v);
    d.appendChild(el("div", "legende-p", p.nom + (p.pages ? ` · ${p.pages} p.` : "")));
    d.addEventListener("click", () => joindre_(p));
    box.prepend(d);
    if (joindre) joindre_(p);
  }
  function joindre_(p) {
    if (S.jointes.find((x) => x.id === p.id)) return;
    S.jointes.push(p);
    chipsJointes();
  }
  function chipsJointes() {
    const box = $("#jointes");
    box.textContent = "";
    S.jointes.forEach((p) => {
      const c = el("span", "chip", (p.genre === "image" ? "▣ " : p.genre === "pdf" ? "▤ " : "≡ ") + p.nom);
      const x = el("button", null, "×");
      x.type = "button";
      x.title = "retirer";
      x.addEventListener("click", () => { S.jointes = S.jointes.filter((y) => y.id !== p.id); chipsJointes(); });
      c.appendChild(x);
      box.appendChild(c);
    });
  }
  async function deposer(fichiers) {
    if (!S.etat || !S.etat.dossier) { toast("Ouvrez d'abord un dossier", true); return; }
    for (const f of fichiers) {
      try {
        const r = await fetch("/api/deposer", {
          method: "POST", credentials: "same-origin",
          headers: { "X-Etabli": "1", "X-Nom": encodeURIComponent(f.name || "piece"), "Content-Type": "application/octet-stream" },
          body: f,
        });
        const j = await r.json();
        if (!r.ok) throw new Error(j.erreur || "refusé");
        ajouterPiece(j, true);
        toast("Posé sur l'établi : " + j.nom);
      } catch (e) { toast(`${f.name} : ${e.message}`, true); }
    }
  }
  $("#in-fichier").addEventListener("change", (ev) => { deposer([...ev.target.files]); ev.target.value = ""; });
  let profondeurDrag = 0;
  window.addEventListener("dragenter", (ev) => { if (ev.dataTransfer && [...ev.dataTransfer.types].includes("Files")) { profondeurDrag++; $("#depot").hidden = false; } });
  window.addEventListener("dragleave", () => { profondeurDrag = Math.max(0, profondeurDrag - 1); if (!profondeurDrag) $("#depot").hidden = true; });
  window.addEventListener("dragover", (ev) => ev.preventDefault());
  window.addEventListener("drop", (ev) => {
    ev.preventDefault();
    profondeurDrag = 0;
    $("#depot").hidden = true;
    if (ev.dataTransfer && ev.dataTransfer.files.length) deposer([...ev.dataTransfer.files]);
  });
  window.addEventListener("paste", (ev) => {
    if ($("#atelier").hidden) return;
    const fichiers = [...(ev.clipboardData ? ev.clipboardData.items : [])].filter((i) => i.kind === "file").map((i) => i.getAsFile()).filter(Boolean);
    if (!fichiers.length) return;
    ev.preventDefault();
    const h = new Date().toTimeString().slice(0, 8).replace(/:/g, "");
    deposer(fichiers.map((f, k) => new File([f], f.name && f.name !== "image.png" ? f.name : `capture-${h}${k ? "-" + k : ""}.png`, { type: f.type })));
  });

  // ------------------------------------------------------------ registre
  function registre() {
    const ol = $("#registre");
    ol.textContent = "";
    const chs = S.etat.changements || [];
    if (!chs.length) { ol.appendChild(el("li", "vide", "Aucune modification.")); return; }
    chs.slice().reverse().forEach((c) => {
      const li = el("li", "ch" + (c.annule ? " annule" : ""));
      const d = el("div");
      d.style.minWidth = "0";
      const ch = el("div", "chemin", c.chemin);
      ch.title = c.chemin;
      d.appendChild(ch);
      d.appendChild(el("span", "nature", c.nature + " · " + new Date(c.t * 1000).toLocaleTimeString("fr-FR")));
      li.appendChild(d);
      if (!c.annule) {
        const b = el("button", null, "Restaurer");
        b.title = c.nature === "création" ? "supprimer le fichier créé (s'il est inchangé)" : "revenir à la version d'avant";
        b.addEventListener("click", async () => {
          try {
            const r = await post("/api/annuler", { id: c.id });
            toast(r.resultat, !String(r.resultat).startsWith("OK"));
          } catch (e) { toast(e.message, true); }
        });
        li.appendChild(b);
      } else li.appendChild(el("span", "nature", "restauré"));
      ol.appendChild(li);
    });
  }

  // ============================================================ fil
  function videFil() {
    const fil = $("#fil");
    fil.textContent = "";
    const v = el("div", "fil-vide");
    const p = posteCourant() || { nom: "", glyphe: "" };
    v.appendChild(el("h2", null, `${p.glyphe}  Poste ${p.nom}`));
    v.appendChild(el("p", null, p.accroche + ". Le modèle travaille dans « " + ((S.etat.dossier || "").split(/[\\/]/).pop()) + " »."));
    fil.appendChild(v);
  }

  const fil = () => $("#fil");
  let collerEnBas = true;
  $("#fil").addEventListener("scroll", () => {
    const f = fil();
    collerEnBas = f.scrollHeight - f.scrollTop - f.clientHeight < 120;
  });
  function defiler(force) {
    if (force || collerEnBas) { const f = fil(); f.scrollTop = f.scrollHeight; }
  }
  // Les cadres défilants imbriqués (brouillon, sortie de commande, détails) captent la
  // molette quand la souris passe dessus : le fil paraît bloqué. Ils ne la gardent
  // qu'une fois cliqués (jusqu'à ce que la souris les quitte) ; sinon elle défile le fil.
  (function molettePourLeFil() {
    const f = $("#fil");
    const imbrique = (cible) => {
      for (let e = cible; e && e !== f; e = e.parentElement) {
        if (e.scrollHeight > e.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(e).overflowY)) return e;
      }
      return null;
    };
    f.addEventListener("wheel", (ev) => {
      if (ev.ctrlKey || ev.deltaY === 0 || Math.abs(ev.deltaX) > Math.abs(ev.deltaY)) return;
      const c = imbrique(ev.target);
      if (!c || c.classList.contains("defile-actif")) return;
      ev.preventDefault();
      f.scrollTop += ev.deltaMode === 1 ? ev.deltaY * 16 : ev.deltaMode === 2 ? ev.deltaY * f.clientHeight : ev.deltaY;
    }, { passive: false });
    f.addEventListener("mousedown", (ev) => {
      f.querySelectorAll(".defile-actif").forEach((x) => x.classList.remove("defile-actif"));
      const c = imbrique(ev.target);
      if (!c) return;
      c.classList.add("defile-actif");
      c.addEventListener("mouseleave", () => c.classList.remove("defile-actif"), { once: true });
    });
  })();
  const heure = (t) => new Date((t || Date.now() / 1000) * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });

  function feuilletVous(ev) {
    const v = fil().querySelector(".fil-vide");
    if (v) v.remove();
    const f = el("div", "feuillet vous");
    const q = el("div", "qui");
    q.appendChild(el("span", null, "Vous"));
    const p = S.etat.postes.find((x) => x.id === ev.poste);
    if (p) q.appendChild(el("span", "poste-tag", p.glyphe + " " + p.nom));
    if (ev.role) q.appendChild(el("span", "role-tag", (ev.role_glyphe || "") + " " + ev.role));
    q.appendChild(el("span", "heure", heure(ev.t)));
    f.appendChild(q);
    f.appendChild(el("div", "corps", ev.texte));
    if (ev.pieces && ev.pieces.length) {
      const ch = el("div", "chips");
      ev.pieces.forEach((pc) => ch.appendChild(el("span", "chip", (pc.genre === "image" ? "▣ " : "▤ ") + pc.nom)));
      f.appendChild(ch);
    }
    fil().appendChild(f);
    nouveauFeuilletIA(ev.t);
    defiler(true);
  }

  function nouveauFeuilletIA(t) {
    S.numFeuillet++;
    const f = el("div", "feuillet ia");
    const q = el("div", "qui");
    q.appendChild(el("span", null, "Établi"));
    q.appendChild(el("span", "heure", heure(t)));
    f.appendChild(q);
    const page = el("div", "page");
    page.appendChild(el("span", "numero", String(S.numFeuillet).padStart(3, "0")));
    f.appendChild(page);
    fil().appendChild(f);
    S.feuillet = page;
    S.segment = null;
    cartouche();
    return page;
  }
  const feuillet = () => S.feuillet || nouveauFeuilletIA();

  function segment() {
    if (S.segment) return S.segment;
    const page = feuillet();
    const seg = { el: el("div", "segment"), texte: "", pensee: "", brouillon: null, md: null, prevu: false };
    page.appendChild(seg.el);
    S.segment = seg;
    return seg;
  }
  function brouillon(seg) {
    if (!seg.brouillon) {
      const d = el("details", "brouillon vivant");
      d.open = true;
      if (document.body.dataset.brouillon === "off") d.hidden = true;
      const s = el("summary", null, "Brouillon");
      const c = el("div", "crayon");
      d.appendChild(s); d.appendChild(c);
      seg.el.prepend(d);
      seg.brouillon = { d, s, c, coller: true };
      // le cadre ne suit le texte que si l'on est en bas : remonter pour lire n'est plus annulé
      c.addEventListener("scroll", () => {
        seg.brouillon.coller = c.scrollHeight - c.scrollTop - c.clientHeight < 24;
      });
    }
    return seg.brouillon;
  }
  function rendreSegment(seg, final) {
    seg.prevu = false;
    if (seg.pensee) {
      const b = brouillon(seg);
      b.c.textContent = seg.pensee;
      const mots = seg.pensee.trim().split(/\s+/).length;
      b.s.textContent = `Brouillon · ${mots} mot${mots > 1 ? "s" : ""}`;
      if (seg.texte || final) { b.d.open = document.body.dataset.brouillon === "full"; b.d.classList.remove("vivant"); }
      else if (b.coller) b.c.scrollTop = b.c.scrollHeight;
    }
    if (seg.texte) {
      if (!seg.md) { seg.md = el("div", "md"); seg.el.appendChild(seg.md); }
      MD.rendre(seg.texte, seg.md);
      if (!final) seg.md.appendChild(el("span", "curseur"));
    }
    defiler();
  }
  function planifier(seg) {
    if (seg.prevu) return;
    seg.prevu = true;
    requestAnimationFrame(() => rendreSegment(seg, false));
  }

  const VERBES = {
    read_file: ["lit", "⌕"], list_files: ["parcourt", "▤"], search_files: ["cherche", "⌕"], edit_file: ["modifie", "✎"],
    create_file: ["crée", "✚"], run_command: ["exécute", "▸"], read_media: ["examine", "◉"], calculer: ["calcule", "∑"],
    git_diff: ["compare", "±"], git_status: ["inspecte", "±"], undo_change: ["restaure", "↺"],
  };
  function cibleOutil(nom, a) {
    a = a || {};
    if (nom === "calculer") return (a.code || "").split("\n").filter(Boolean).slice(-1)[0] || "";
    if (nom === "run_command") return a.command || "";
    if (nom === "search_files") return `« ${a.query || ""} »` + (a.path ? " dans " + a.path : "");
    let s = a.path || ".";
    if (a.start_line || a.end_line) s += `  L${a.start_line || 1}–${a.end_line || "fin"}`;
    if (a.pages) s += `  p.${a.pages}`;
    return s;
  }
  function annotation(ev) {
    S.segment = null;
    const page = feuillet();
    const [verbe, g] = VERBES[ev.nom] || [ev.nom, "•"];
    const a = el("div", "annot cours");
    const tete = el("div", "tete");
    tete.appendChild(el("span", "glyphe", g));
    tete.appendChild(el("span", "verbe", verbe));
    const c = el("span", "cible", cibleOutil(ev.nom, ev.args));
    c.title = JSON.stringify(ev.args || {}, null, 1).slice(0, 2000);
    tete.appendChild(c);
    tete.appendChild(el("span", "statut", ""));
    a.appendChild(tete);
    const corps = el("div", "corps-annot");
    corps.hidden = true;
    a.appendChild(corps);
    tete.addEventListener("click", () => { corps.hidden = !corps.hidden; });
    page.appendChild(a);
    S.annots.set(ev.cid, { a, corps, nom: ev.nom, args: ev.args });
    defiler();
  }
  // ------------------------------------------------------------ pendant un tour
  function dureeTxt(s) {
    s = Math.max(0, Math.round(s || 0));
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    return h ? `${h} h ${String(m).padStart(2, "0")}` : m ? `${m} min ${String(sec).padStart(2, "0")}` : `${sec} s`;
  }
  function suiviCommande(ev) {
    const x = S.annots.get(ev.cid);
    if (!x) return;
    if (!x.live) {
      const box = el("div", "cmd-live");
      const tete = el("div", "cmd-live-tete");
      tete.appendChild(el("span", "cmd-pouls", "●"));
      const t = el("span", "cmd-duree", "");
      tete.appendChild(t);
      const b = el("button", "cmd-stop", "Arrêter ce programme");
      b.title = "Arrête seulement ce programme ; le modèle reprend avec ce qu'il a produit";
      b.addEventListener("click", async (e) => {
        e.stopPropagation();
        try { await post("/api/arreter-commande"); b.disabled = true; b.textContent = "arrêt…"; } catch (er) { toast(er.message, true); }
      });
      tete.appendChild(b);
      box.appendChild(tete);
      const pre = el("pre", "cmd-sortie", "");
      box.appendChild(pre);
      x.a.appendChild(box);
      x.live = { box, t, pre };
    }
    const bas = x.live.pre.scrollHeight - x.live.pre.scrollTop - x.live.pre.clientHeight < 30;
    x.live.t.textContent = `programme en cours depuis ${dureeTxt(ev.duree)} · ${ev.octets ? fmtK(ev.octets) + " o de sortie" : "aucune sortie pour l'instant"}`;
    x.live.pre.textContent = ev.sortie || "";
    if (bas) x.live.pre.scrollTop = x.live.pre.scrollHeight;
    if (!S.rejeu && document.hidden) document.title = `▶ ${dureeTxt(ev.duree)} — Établi`;
  }
  function messageFile(ev) {
    const page = feuillet();
    S.segment = null;
    const d = el("div", "msg-file");
    const q = el("div", "msg-file-qui");
    q.appendChild(el("span", null, "Vous, pendant le travail"));
    const st = el("span", "msg-file-etat", "en attente : lu à la prochaine étape du modèle");
    q.appendChild(st);
    d.appendChild(q);
    d.appendChild(el("div", "msg-file-corps", ev.texte));
    page.appendChild(d);
    S.messagesFile = S.messagesFile || new Map();
    S.messagesFile.set(ev.mid, { d, st });
    defiler(true);
  }
  function etatMessages(ids, txt, cls) {
    (ids || []).forEach((id) => {
      const m = S.messagesFile && S.messagesFile.get(id);
      if (!m) return;
      m.st.textContent = txt;
      m.d.classList.add(cls);
    });
  }
  function aparte(ev, fini) {
    const m = S.messagesFile && S.messagesFile.get(ev.mid);
    if (!m) return;
    if (!m.rep) {
      m.rep = el("div", "aparte");
      m.rep.appendChild(el("div", "aparte-qui", "Le modèle, en aparté (le programme tourne encore)"));
      m.repCorps = el("div", "md aparte-corps");
      m.rep.appendChild(m.repCorps);
      m.d.appendChild(m.rep);
      m.repTexte = "";
    }
    if (ev.type === "aparte_jeton") { m.repTexte += ev.texte || ""; m.repCorps.textContent = m.repTexte; }
    if (fini) {
      m.repCorps.textContent = "";
      if (ev.erreur) m.repCorps.appendChild(el("p", "explique", "Pas de réponse en aparté : " + ev.erreur));
      else MD.rendre(ev.texte || m.repTexte, m.repCorps);
    }
    defiler();
  }

  function annotationFin(ev) {
    const x = S.annots.get(ev.cid);
    if (!x) return;
    if (x.live) {
      x.live.box.classList.add("fini");
      const b = x.live.box.querySelector(".cmd-stop");
      if (b) b.remove();
      x.live.box.querySelector(".cmd-pouls").textContent = "■";
      x.live.t.textContent = x.live.t.textContent.replace("programme en cours depuis", "programme terminé après");
    }
    x.a.classList.remove("cours");
    x.a.classList.add(ev.statut);
    const st = x.a.querySelector(".statut");
    st.textContent = ev.statut === "ok" ? `✓ ${ev.duree != null ? ev.duree + " s" : ""}` : ev.statut === "refus" ? "✗ refusé" : "✗ erreur";
    if (x.nom === "calculer") {
      const code = MD.blocCode((x.args && x.args.code) || "", "python");
      x.corps.appendChild(code);
      const vis = el("div");
      if (ev.latex) { const f = el("div", "formule"); f.appendChild(MD.math(ev.latex, true)); vis.appendChild(f); }
      if (ev.figures && ev.figures.length) {
        const figs = el("div", "figures");
        ev.figures.forEach((uri) => {
          const img = el("img");
          img.src = uri;
          img.alt = "figure produite par le calcul";
          img.addEventListener("click", () => loupe(uri));
          figs.appendChild(img);
        });
        vis.appendChild(figs);
      }
      if (ev.statut !== "ok" || (!ev.latex && !(ev.figures || []).length)) vis.appendChild(el("pre", "resultat", ev.resultat));
      else if (ev.sortie) vis.appendChild(el("pre", "resultat", ev.sortie));
      x.a.appendChild(vis);
    } else {
      x.corps.appendChild(el("pre", "resultat", ev.resultat));
      if (ev.statut !== "ok" || x.nom === "run_command") x.corps.hidden = false;
    }
    defiler();
  }

  // ------------------------------------------------------------ ordres de modification
  const GENRES = { edit: "Modification", create: "Création", command: "Commande", undo: "Restauration", calcul: "Calcul", ask_claude: "Aide externe", memoire: "Mémoire" };
  function detailOrdre(genre, detail) {
    const box = el("div", "detail");
    const pre = el("pre");
    const lignes = String(detail || "").split("\n");
    lignes.forEach((l) => {
      let cls = "l ctx";
      if (genre === "edit" || genre === "memoire") {
        if (l.startsWith("@@")) cls = "l hunk";
        else if (l.startsWith("+++") || l.startsWith("---")) cls = "l ctx";
        else if (l.startsWith("+")) cls = "l plus";
        else if (l.startsWith("-")) cls = "l moins";
      } else if (genre === "create") cls = "l plus";
      pre.appendChild(el("span", cls, l || " "));
    });
    box.appendChild(pre);
    return box;
  }
  function ordre(ev, auto) {
    S.segment = null;
    const page = feuillet();
    S.numOrdre++;
    const o = el("div", "ordre" + (auto ? " auto tranche" : ""));
    const t = el("div", "entete");
    t.appendChild(el("span", "num", "O.M. N° " + String(S.numOrdre).padStart(4, "0")));
    t.appendChild(el("span", "genre", "Ordre de " + (GENRES[ev.genre] || ev.genre).toLowerCase()));
    t.appendChild(el("span", "attente", auto ? "" : "en attente de visa"));
    o.appendChild(t);
    o.appendChild(el("div", "titre-o", ev.titre));
    const det = detailOrdre(ev.genre, ev.detail);
    o.appendChild(det);
    if (auto) {
      det.hidden = true;
      o.querySelector(".titre-o").style.cursor = "pointer";
      o.querySelector(".titre-o").addEventListener("click", () => { det.hidden = !det.hidden; });
      tampon(o, "Visé", "auto · " + ev.niveau, true, true);
    } else {
      const act = el("div", "actions");
      const bV = el("button", "btn btn-viser", "Viser"); bV.appendChild(el("kbd", null, "Alt+V"));
      const bS = el("button", "btn", "Viser pour la session"); bS.appendChild(el("kbd", null, "Alt+Maj+V"));
      const bR = el("button", "btn btn-refuser", "Refuser"); bR.appendChild(el("kbd", null, "Alt+R"));
      if (ev.genre === "ask_claude" || ev.genre === "memoire") bS.hidden = true;   // visa un par un
      bV.addEventListener("click", () => decider(ev.aid, "oui"));
      bS.addEventListener("click", () => decider(ev.aid, "toujours"));
      bR.addEventListener("click", () => decider(ev.aid, "non"));
      act.appendChild(bV); act.appendChild(bS); act.appendChild(bR);
      act.appendChild(el("span", "note", ev.genre === "command" ? "commande exacte, sans shell" : ev.genre === "calcul" ? "bac à sable : ni fichiers ni réseau" : ev.genre === "memoire" ? "mémoire du projet, hors du dossier ; corrigeable dans /memoire" : "sauvegarde automatique avant écriture"));
      o.appendChild(act);
      S.ordres.set(ev.aid, o);
    }
    const ann = ev.cid && S.annots.get(ev.cid);
    if (ann && ann.a.parentNode === page) ann.a.insertBefore(o, ann.corps); else page.appendChild(o);
    defiler(true);
    if (!auto && !S.rejeu) document.title = "● Visa demandé — Établi";
  }
  async function decider(aid, choix) {
    try { await post("/api/decider", { aid, choix }); } catch (e) { toast(e.message, true); }
  }
  function tampon(o, mot, sous, vert, petit) {
    const t = el("div", "tampon" + (vert ? " vert" : "") + (petit ? " petit" : ""), mot);
    if (sous) t.appendChild(el("small", null, sous));
    o.appendChild(t);
    if (!petit) { o.classList.add("secousse"); setTimeout(() => o.classList.remove("secousse"), 300); }
  }
  function decision(ev) {
    const o = S.ordres.get(ev.aid);
    if (!o) return;
    S.ordres.delete(ev.aid);
    o.classList.add("tranche");
    if (ev.choix === "non") tampon(o, "Refusé", null, false, false);
    else tampon(o, "Visé", ev.choix === "toujours" ? "pour la session" : null, true, false);
    document.title = "Établi";
  }
  const ordreEnAttente = () => [...S.ordres.keys()].pop();

  // ------------------------------------------------------------ fin de tour
  const RAISONS = { done: null, interrupted: "Arrêté à votre demande", max_iterations: "Plafond d'étapes atteint (écrivez « continue » pour poursuivre)", max_tool_calls: "Plafond d'appels d'outils atteint (écrivez « continue » pour poursuivre)", error: "Interrompu", compress_failed: "Contexte saturé" };
  function finTour(ev) {
    occupe(false);
    if (S.segment) rendreSegment(S.segment, true);
    const page = feuillet();
    const f = el("div", "fin-tour");
    if (RAISONS[ev.raison]) f.appendChild(el("span", "alerte", "⚠ " + RAISONS[ev.raison] + (ev.texte ? " — " + ev.texte : "")));
    f.appendChild(el("span", null, `${ev.iterations} passe${ev.iterations > 1 ? "s" : ""}`));
    f.appendChild(el("span", null, `${ev.outils} outil${ev.outils > 1 ? "s" : ""}`));
    f.appendChild(el("span", null, `${ev.jetons} jetons`));
    f.appendChild(el("span", null, `${String(ev.duree).replace(".", ",")} s`));
    page.appendChild(f);
    S.feuillet = null;
    S.segment = null;
    defiler();
    if (!S.rejeu && document.hidden) document.title = "✓ Terminé — Établi";
  }

  function occupe(v) {
    S.occupe = v;
    document.body.classList.toggle("occupe", v);
    $("#btn-arret").hidden = !v;
    // pendant un tour, on peut encore écrire : le message attend la prochaine étape du modèle
    const zone = $("#saisie");
    if (zone) zone.placeholder = v
      ? "Écrire au modèle pendant son travail (lu à sa prochaine étape ; réponse immédiate si un programme tourne)…"
      : "Décrivez le travail… (Entrée pour envoyer, Maj+Entrée : ligne, / : commandes)";
  }

  // ------------------------------------------------------------ pouls (tok/s)
  function pouls(v, ev) {
    if (!v) return;
    S.vitesses.push(v);
    if (S.vitesses.length > 24) S.vitesses.shift();
    $("#vitesse").textContent = v.toFixed(1).replace(".", ",") + " t/s";
    if (ev) {
      // lecture du prompt : vitesse, jetons relus et jetons repris du cache (llama.cpp « timings »)
      const total = (ev.relus || 0) + (ev.en_cache || 0);
      S.lecture = { s: ev.lecture_s || 0, relus: ev.relus || 0, cache: ev.en_cache || 0,
                    pct: total ? Math.round(100 * (ev.en_cache || 0) / total) : null };
      const l = S.lecture;
      $("#pouls").title = `Écriture ${v.toFixed(1)} jetons/s`
        + (l.s ? ` · lecture ${l.s.toFixed(0)} jetons/s (${l.relus} relus` + (l.pct !== null ? `, ${l.pct} % repris du cache)` : ")") : "");
    }
    const g = $("#spark");
    g.textContent = "";
    const max = Math.max(...S.vitesses, 1);
    g.appendChild(svg("line", { x1: 0, y1: 21, x2: 80, y2: 21 }));
    const pts = S.vitesses.map((x, k) => `${(k / Math.max(1, S.vitesses.length - 1)) * 80},${20 - (x / max) * 17}`).join(" ");
    g.appendChild(svg("polyline", { points: pts }));
  }

  // ============================================================ événements
  function traiter(ev) {
    switch (ev.type) {
      case "rejoue":
        S.rejeu = false;
        defiler(true);
        break;
      case "ouverture":
        fil().textContent = "";
        S.feuillet = S.segment = null;
        S.numFeuillet = 0; S.numOrdre = 0;
        S.annots.clear(); S.ordres.clear(); S.traces = {};
        if (S.etat) { S.etat.dossier = ev.dossier; S.etat.droits = ev.droits; S.etat.web = false; boutonWeb(); }
        if (S.etat && S.etat.postes) videFil();
        break;
      case "tour":
        if (!S.rejeu) occupe(true);
        feuilletVous(ev);
        break;
      case "pensee": { const s = segment(); s.pensee += ev.texte; planifier(s); break; }
      case "jeton": { const s = segment(); s.texte += ev.texte; planifier(s); break; }
      case "reponse": {
        const s = segment();
        s.texte = ev.texte || "";
        s.pensee = ev.pensee || "";
        if (!s.texte && !s.pensee) { s.el.remove(); } else rendreSegment(s, true);
        S.segment = null;
        if (ev.tok_s) pouls(ev.tok_s, ev);
        break;
      }
      case "outil": annotation(ev); break;
      case "commande_suivi": suiviCommande(ev); break;
      case "message_file": messageFile(ev); break;
      case "message_lu": etatMessages(ev.ids, "lu par le modèle", "lu"); break;
      case "file_annulee": etatMessages(ev.ids, "annulé (arrêt du tour)", "annule"); break;
      case "message_erreur": etatMessages(ev.ids, "non transmis : " + ev.erreur, "annule"); break;
      case "aparte_debut": aparte(ev, false); break;
      case "aparte_jeton": aparte(ev, false); break;
      case "aparte": aparte(ev, true); break;
      case "outil_fin": annotationFin(ev); break;
      case "demande": ordre(ev, false); break;
      case "vise_auto": ordre(ev, true); break;
      case "decision": decision(ev); break;
      case "fin": finTour(ev); break;
      case "trace": marquerTrace(ev.chemin, ev.nature); break;
      case "changement":
        if (S.etat) {
          S.etat.changements = (S.etat.changements || []).filter((c) => c.id !== ev.change)
            .concat([{ id: ev.change, chemin: ev.chemin, nature: ev.nature, t: ev.quand, annule: false }]);
          registre();
        }
        break;
      case "annulation":
        if (S.etat) { (S.etat.changements || []).forEach((c) => { if (c.id === ev.change) c.annule = true; }); registre(); }
        if (!S.rejeu) toast("Restauré : " + ev.chemin);
        break;
      case "reessai": {
        const d = el("div", "fin-tour");
        d.style.justifyContent = "center";
        d.appendChild(el("span", null, "— réessai : le tour précédent est retiré du contexte —"));
        fil().appendChild(d);
        break;
      }
      case "regles_oubliees": break;
      case "compaction_debut": {
        const d = el("div", "fin-tour compaction-encours");
        d.style.justifyContent = "center";
        d.appendChild(el("span", null, "— compaction du contexte : le modèle résume les anciens échanges… —"));
        fil().appendChild(d);
        break;
      }
      case "compaction": {
        document.querySelectorAll(".compaction-encours").forEach((n) => n.remove());
        const d = el("div", "fin-tour");
        d.style.justifyContent = "center";
        const MODES = { modele: "résumé par le modèle", journal: "journal sans le modèle", stubs: "anciens résultats d'outils retirés", rien: "rien d'ancien à compacter", echec: "échec" };
        d.appendChild(el("span", null, `— contexte compacté (${MODES[ev.mode] || ev.mode || "?"}) : ${fmtK(ev.avant)} → ${fmtK(ev.apres)} jetons${ev.consigne ? " · consigne : " + ev.consigne : ""}${ev.erreur ? " · résumé du modèle impossible : " + ev.erreur : ""} —`));
        fil().appendChild(d);
        break;
      }
      case "skill": {
        if (ev.par !== "modele") break;
        const d = el("div", "fin-tour");
        d.style.justifyContent = "center";
        d.appendChild(el("span", null, `— le modèle applique le skill ${ev.nom} —`));
        fil().appendChild(d);
        break;
      }
      case "oubli": {
        if (S.etat && S.etat.skills) { S.etat.skills.actifs = []; pastillesSkills(); }
        const d = el("div", "fin-tour");
        d.style.justifyContent = "center";
        d.appendChild(el("span", null, "— mémoire du modèle effacée : le fil reste, le modèle repart de zéro —"));
        fil().appendChild(d);
        break;
      }
      case "jauge": jauge(ev); break;
      case "lanceur":
        if (S.etat) {
          S.etat.lanceur = Object.assign({}, S.etat.lanceur, ev);
          if (ev.etat === "pret" || ev.etat === "arrete") { if (!$("#accueil").hidden) carteModele(S.etat.modele); }
          else majEtatLanceur(S.etat.modele);
          if (ev.etat === "pret") toast("Modèle prêt " + (ev.message ? "· " + ev.message : ""));
          if (ev.etat === "echec") toast(ev.message, true);
          cartouche();
        }
        break;
      case "modele":
        if (S.etat) { S.etat.modele = ev; cartouche(); }
        if (!$("#accueil").hidden) carteModele(ev);
        break;
      case "reglage":
        if (ev.web !== undefined && S.etat) { S.etat.web = ev.web; boutonWeb(); cartouche(); }
        break;
      case "carte": progresCarte(ev); break;
      case "memoire":
        if (!S.rejeu && ev.etat === "resume") toast("Mémoire : résumé des sessions finies en cours…");
        if (!S.rejeu && ev.etat === "pret" && ev.resumees) toast(`Mémoire : ${ev.resumees} session(s) résumée(s)`);
        break;
    }
  }

  // ============================================================ saisie
  const saisie = $("#saisie");
  function ajuster() {
    saisie.style.height = "auto";
    saisie.style.height = Math.min(240, saisie.scrollHeight) + "px";
  }
  saisie.addEventListener("input", () => { ajuster(); suggerer(); });
  saisie.addEventListener("keydown", (ev) => {
    if (!$("#suggestions").hidden && toucheSuggestion(ev)) return;
    if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); envoyer(); }
  });
  saisie.addEventListener("blur", () => setTimeout(() => { $("#suggestions").hidden = true; }, 150));

  // ------------------------------------------------------------ commandes « / »
  const POSTE_IDS = ["atelier", "code", "redaction", "analyse", "pensee"];
  const COMMANDES = [
    { n: "aide", a: "", d: "liste des commandes", f: aideCommandes },
    { n: "compact", a: "[consigne]", d: "le modèle résume les anciens échanges (garde la consigne)", f: compacter },
    { n: "clear", a: "", d: "nouvelle conversation : le modèle oublie, le fil reste", f: oublier },
    { n: "skill", a: "<nom>", d: "activer un skill (sans nom : la liste)", f: (t) => activerSkill(t.trim()) },
    { n: "nouveau-skill", a: "", d: "créer un skill à partir du modèle à remplir", f: () => vueSkill() },
    { n: "skills", a: "[auto on|off]", d: "la liste des skills ; auto on/off : le modèle peut-il en choisir un seul", f: (t) => (t.trim() ? basculerAutoSkills(t.replace(/^auto\s*/i, "")) : ouvrirSkills()) },
    { n: "stop", a: "", d: "arrêter le tour en cours (Échap)", f: arreter },
    { n: "retry", a: "", d: "renvoyer la dernière demande (le tour précédent est oublié)", f: async () => {
      try { await post("/api/reessayer"); } catch (e) { toast(e.message, true); } } },
    { n: "status", a: "", d: "modèle, dossier, droits, poste, garde, contexte, vitesse", f: statut },
    { n: "context", a: "", d: "occupation détaillée du contexte du modèle", f: statut },
    { n: "diagnostic", a: "", d: "pourquoi le modèle est lent : machine, serveur, bridage de Windows, cache", f: diagnostic },
    ...POSTE_IDS.map((p, k) => ({ n: p, a: "[demande]", d: `onglet ${["Atelier", "Code", "Rédaction", "Analyse", "Pensée"][k]} (Alt+${k + 1}), puis envoie la demande éventuelle`,
                                  f: async (x) => { await choisirPoste(p); if (x) { saisie.value = x; envoyer(); } } })),
    { n: "niveau", a: "prudent|equilibre|confiance|auto|oublier", d: "niveau de garde ; « oublier » efface les visas pour la session", f: async (x) => {
      const n = (x || "").toLowerCase().replace(/é/g, "e");
      if (n === "oublier") { try { await post("/api/oublier-regles"); toast("Visas « pour la session » oubliés"); } catch (e) { toast(e.message, true); } return; }
      if (!["prudent", "equilibre", "confiance", "auto"].includes(n)) return statut();
      choisirNiveau(n); } },
    { n: "effort", a: "vif|pose|profond", d: "effort de réflexion (accepte aussi off, low, high)", f: async (x) => {
      const v = { vif: "off", off: "off", pose: "low", "posé": "low", low: "low", profond: "high", high: "high", xhigh: "high" }[(x || "").toLowerCase()];
      if (!v) return toast("/effort vif, pose ou profond", true);
      try { await post("/api/effort", { effort: v }); effortUI(v); toast("Effort : " + x); } catch (e) { toast(e.message, true); } } },
    { n: "annuler", a: "", d: "restaurer la dernière modification de fichier", f: async () => {
      const c = [...(S.etat.changements || [])].reverse().find((k) => !k.annule);
      if (!c) return toast("Aucune modification à restaurer", true);
      try { const r = await post("/api/annuler", { id: c.id }); toast(c.chemin + " : " + r.resultat, !String(r.resultat).startsWith("OK")); }
      catch (e) { toast(e.message, true); } } },
    { n: "piece", a: "", d: "joindre une image, un PDF ou un texte", f: () => $("#in-fichier").click() },
    { n: "modele", a: "[stop]", d: "démarrer le modèle avec la commande retenue (ou l'arrêter)", f: (x) => (x === "stop" ? arreterModele() : lancerMemorise()) },
    { n: "export", a: "", d: "télécharger le carnet en Markdown", f: () => { const a = el("a"); a.href = "/api/carnet.md"; a.download = "carnet-etabli.md"; document.body.appendChild(a); a.click(); a.remove(); } },
    { n: "journal", a: "", d: "journal d'audit (80 dernières lignes)", f: journal },
    { n: "memoire", a: "", d: "mémoire du projet : voir ce que le modèle reçoit, corriger, résumer, effacer", f: vueMemoire },
    { n: "carte", a: "[scan [dossiers…]|ajouter <dossiers…>|stop|definir [n]]", d: "carte : « scan » seul = dossier ouvert ; « scan » ou « ajouter » suivis de répertoires (guillemets si espaces) = ceux-là", f: async (x) => {
      const m = (x || "").trim().match(/^(\S+)\s*(.*)$/);
      if (!m) return vueCarte();
      const [, verbe, reste] = m;
      // répertoires séparés par des espaces ; "C:\Mes documents" entre guillemets
      const chemins = (reste.match(/"[^"]+"|\S+/g) || []).map((c) => c.replace(/^"|"$/g, ""));
      const v = verbe.toLowerCase();
      const avecChemins = (v === "ajouter" || v === "scan" || v === "scanner") && chemins.length;
      if (v === "ajouter" && !chemins.length) return toast("/carte ajouter D:\\projets [E:\\données …]", true);
      const act = avecChemins ? ["ajouter", { chemins }]
        : { scan: ["scanner", {}], scanner: ["scanner", {}], stop: ["arreter", {}], arreter: ["arreter", {}],
            definir: ["definir", reste ? { nombre: parseInt(reste, 10) } : {}] }[v];
      if (!act) return toast("/carte, /carte scan [dossiers…], /carte ajouter <dossiers…>, /carte stop, /carte definir [n]", true);
      const r = await actionCarte(act[0], act[1]);
      if (r && act[0] === "ajouter") {
        const ok = chemins.length - (r.refuses || []).length;
        toast(`Scan lancé : ${ok} répertoire(s) (en arrière-plan)`);
        (r.refuses || []).forEach((x) => toast(`Refusé : ${x.chemin} — ${x.raison}`, true));
      }
      if (r && act[0] === "scanner") toast("Scan du dossier ouvert lancé (en arrière-plan)");
      if (r && act[0] === "definir") toast("Définitions demandées : le modèle les rédige dès qu'il est libre"); } },
    { n: "note", a: "<texte>", d: "ajoute une note durable à la mémoire du projet (vous seul pouvez en ajouter)", f: async (x) => {
      if (!x) return toast("/note suivi du texte à retenir", true);
      try { await post("/api/memoire", { action: "note", texte: x }); toast("Note ajoutée à la mémoire du projet"); } catch (e) { toast(e.message, true); } } },
    { n: "dossier", a: "", d: "changer de dossier (écran d'accueil)", f: () => afficherAccueil() },
    { n: "think", a: "off|court|full", d: "affichage du brouillon (raisonnement) du modèle", f: (x) => {
      const v = (x || "").toLowerCase();
      if (!["off", "court", "full"].includes(v)) return toast("/think off, court ou full", true);
      document.body.dataset.brouillon = v;
      try { localStorage.setItem("etabli-brouillon", v); } catch (e) { /* privé */ }
      document.querySelectorAll("details.brouillon").forEach((d) => { d.open = v === "full"; });
      toast("Brouillon : " + v); } },
    { n: "theme", a: "", d: "basculer jour / nuit", f: () => $("#btn-theme").click() },
    { n: "reglages", a: "", d: "palette des réglages et actions (Ctrl+K)", f: () => ouvrirPalette() },
    { n: "exit", a: "", d: "fermer la fenêtre (le serveur s'arrête avec Ctrl+C dans sa console)", f: () => { window.close(); toast("Fermez l'onglet ou la fenêtre", true); } },
  ];
  const ALIAS = { help: "aide", compacter: "compact", nouveau: "clear", oublier: "clear", new: "clear", stopper: "stop",
                  undo: "annuler", restaurer: "annuler", "rédaction": "redaction", "pensée": "pensee", model: "modele", "modèle": "modele",
                  garde: "niveau", save: "export", sauver: "export", reessayer: "retry", "réessayer": "retry",
                  statut: "status", etat: "status", contexte: "context", brouillon: "think", "réglages": "reglages",
                  quitter: "exit", quit: "exit", "mémoire": "memoire", memory: "memoire", mem: "memoire", retiens: "retenir", memoriser: "retenir", "mémoriser": "retenir", mode: "code", calcul: "atelier", "vérifier": "verifier", "résumer": "resumer", resume: "resumer",
                  plan: "planifier", explique: "expliquer", relis: "relire" };
  function cmdMode(x) {     // /mode atelier|code|redaction|analyse|pensee (ancien /mode ask|plan|code)
    const p = { ask: "analyse", plan: "pensee", code: "code", calcul: "atelier" }[x] || x;
    if (!POSTE_IDS.includes(p)) return toast("/mode atelier, code, redaction, analyse ou pensee", true);
    choisirPoste(p);
  }
  function listeCommandes() {
    const r = ((S.etat && S.etat.roles) || []).map((x) => ({ n: x.id.replace(/^perso-/, ""), a: "[précision]",
      d: `rôle ${x.nom} : ${x.aide}`, f: (t) => lancerRole(x.id, t || "") }));
    const pris = new Set([...COMMANDES.map((c) => c.n), ...Object.keys(ALIAS), ...r.map((c) => c.n)]);
    const sk = (S.skillsListe || []).filter((k) => !pris.has(k.nom))         // /nom-du-skill, sauf collision
      .map((k) => ({ n: k.nom, a: "", d: `skill : ${k.description || "sans description"}`, f: () => activerSkill(k.nom) }));
    const i = COMMANDES.findIndex((c) => c.n === "status");
    return [...COMMANDES.slice(0, i), ...r, ...sk, ...COMMANDES.slice(i)];
  }
  function trouverCommande(nom) { nom = ALIAS[nom] || nom; return listeCommandes().find((c) => c.n === nom); }
  async function executerCommande(texte) {
    const m = texte.match(/^\/(\S+)\s*([\s\S]*)$/);
    if (m && m[1].toLowerCase() === "mode") { saisie.value = ""; ajuster(); $("#suggestions").hidden = true; return cmdMode(m[2].trim().toLowerCase()); }
    const c = m && trouverCommande(m[1].toLowerCase());
    if (!c) { toast(`Commande inconnue : ${texte.split(/\s/)[0]} — tapez /aide`, true); return false; }
    saisie.value = ""; ajuster(); $("#suggestions").hidden = true;
    await c.f(m[2].trim());
    return true;
  }
  function suggerer() {
    const ul = $("#suggestions");
    const v = saisie.value;
    if (!/^\/\S*$/.test(v)) { ul.hidden = true; return; }
    const q = v.slice(1).toLowerCase();
    const l = listeCommandes().filter((c) => c.n.startsWith(q) || Object.keys(ALIAS).some((a) => a.startsWith(q) && ALIAS[a] === c.n && q));
    if (!l.length) { ul.hidden = true; return; }
    S.sugg = { l, i: 0 };
    dessinerSuggestions();
    ul.hidden = false;
  }
  function dessinerSuggestions() {
    const ul = $("#suggestions");
    ul.textContent = "";
    S.sugg.l.forEach((c, k) => {
      const li = el("li");
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", String(k === S.sugg.i));
      const b = el("b", null, "/" + c.n + " ");
      if (c.a) b.appendChild(el("i", null, c.a));
      li.append(b, el("span", null, c.d));
      li.addEventListener("mousedown", (ev) => { ev.preventDefault(); choisirSuggestion(k); });
      ul.appendChild(li);
    });
  }
  function choisirSuggestion(k) {
    const c = S.sugg.l[k];
    $("#suggestions").hidden = true;
    if (c.a && !c.a.startsWith("[")) { saisie.value = "/" + c.n + " "; saisie.focus(); return; }   // argument requis
    if (c.a) { saisie.value = "/" + c.n + " "; saisie.focus(); return; }                           // argument possible
    executerCommande("/" + c.n);
  }
  function toucheSuggestion(ev) {
    const n = S.sugg.l.length;
    if (ev.key === "ArrowDown") { ev.preventDefault(); S.sugg.i = (S.sugg.i + 1) % n; dessinerSuggestions(); return true; }
    if (ev.key === "ArrowUp") { ev.preventDefault(); S.sugg.i = (S.sugg.i - 1 + n) % n; dessinerSuggestions(); return true; }
    if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); $("#suggestions").hidden = true; return true; }
    if (ev.key === "Tab") { ev.preventDefault(); saisie.value = "/" + S.sugg.l[S.sugg.i].n + " "; $("#suggestions").hidden = true; return true; }
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      const exact = S.sugg.l.find((c) => "/" + c.n === saisie.value.trim());
      if (exact && !exact.a) executerCommande(saisie.value.trim()); else choisirSuggestion(S.sugg.i);
      return true;
    }
    return false;
  }
  async function statut() {
    try {
      const e = await rafraichirEtat();
      const m = e.modele || {}, j = e.jauge || {};
      const page = nouveauFeuilletIA();
      const md = page.appendChild(el("div", "md"));
      md.appendChild(el("h3", null, "État de l'atelier"));
      const g = md.appendChild(el("div", "aide-commandes"));
      const v = S.vitesses.length ? S.vitesses[S.vitesses.length - 1].toFixed(1) + " jetons/s" : "—";
      [["Modèle", m.ok ? `${m.nom} · ${fmtK(m.n_ctx)} de contexte · vision ${m.vision ? "oui" : "non"}` : "hors ligne (" + m.url + ")"],
       ["Dossier", `${e.dossier} (${e.droits === "rw" ? "lecture + écriture" : "lecture seule"})`],
       ["Python", !e.python || e.python.mode === "sien" ? "le sien (venv du dossier s'il existe)"
         : `${e.python.mode === "copier" ? "copie" : "environnement"} ${e.python.python} · ${e.python.genre}`
           + (e.python.mode === "utiliser" ? (e.python.installer ? " · installation permise" : " · sans installation") : "")],
       ["Poste", (e.postes.find((p) => p.id === e.poste) || {}).nom || e.poste],
       ["Garde", (e.niveaux.find((n) => n.id === e.niveau) || {}).nom || e.niveau],
       ["Contexte", `${fmtK(j.limite ? j.occupation : j.prompt_tokens)} / ${fmtK(j.n_ctx)} jetons (${Math.round(j.used_pct || 0)} %)${j.limite ? " · compaction à " + fmtK(j.limite) + " · outils et gabarit " + fmtK(j.surcout) : ""}${j.resume ? " · résumé gardé" : ""} · consignes ${fmtK((j.prompt_tokens || 0) - (j.history_tokens || 0) - (j.tool_tokens || 0))} · conversation ${fmtK(j.history_tokens)} · outils ${fmtK(j.tool_tokens)} · fichiers ${fmtK(j.file_tokens)}`],
       ["Réserve / marge", `${fmtK(j.reserve)} réservés à la réponse · ${fmtK(j.free)} libres · ${j.compressions || 0} compression(s)`],
       ["Vitesse", v + (S.lecture && S.lecture.s ? ` (écriture) · lecture ${S.lecture.s.toFixed(0)} jetons/s, ${S.lecture.relus} relus`
         + (S.lecture.pct !== null ? `, ${S.lecture.pct} % repris du cache` : "") : "")],
       ["Modifications", `${(e.changements || []).length} (dont ${(e.changements || []).filter((c) => c.annule).length} restaurée(s))`]]
        .forEach(([k, val]) => { g.appendChild(el("b", null, k)); g.appendChild(el("span", null, val)); });
      S.feuillet = null;
    } catch (err) { toast(err.message, true); }
  }
  async function diagnostic() {
    toast("Diagnostic en cours…");
    try {
      const r = await get("/api/diagnostic");
      const m = r.machine || {}, sv = r.serveur || {}, l = S.lecture;
      const page = nouveauFeuilletIA();
      const md = page.appendChild(el("div", "md"));
      md.appendChild(el("h3", null, "Diagnostic de vitesse"));
      const g = md.appendChild(el("div", "aide-commandes"));
      const gpu = (m.gpu || []).map((c) => `${c.nom} · ${c.vram_utilisee_mo}/${c.vram_mo} Mo · charge ${c.charge_pct} % · ${c.etat}`).join(" ; ") || "aucune carte NVIDIA détectée";
      const regl = Object.entries(sv.reglages || {}).map(([k, v]) => `${k} ${v}`).join(" · ");
      [["PC", m.nom || "—"],
       ["Processeur", `${m.processeur} · ${m.processeurs_logiques} processeurs logiques`],
       ["Mémoire vive", `${m.ram_go} Go · ${m.ram_libre_go} Go libres`],
       ["Carte graphique", gpu],
       ["Alimentation", `${m.secteur === false ? "BATTERIE" : m.secteur ? "secteur" : "?"} · mode « ${m.alimentation || "?"} »`],
       ["Serveur du modèle", sv.pid ? `processus ${sv.pid} · priorité ${sv.priorite || "?"} · ${sv.bridage}` : "aucun sur ce port"],
       ["Programme", sv.executable ? sv.executable + (sv.cuda === false ? " · SANS CUDA (processeur seul ?)" : sv.cuda ? " · CUDA" : "") : "—"],
       ["Réglages lus", regl || "—"],
       ["Dernier tour", S.vitesses.length ? `écriture ${S.vitesses[S.vitesses.length - 1].toFixed(1)} jetons/s`
         + (l && l.s ? ` · lecture ${l.s.toFixed(0)} jetons/s, ${l.relus} relus` + (l.pct !== null ? `, ${l.pct} % repris du cache` : "") : "") : "pas encore de tour"]]
        .forEach(([k, val]) => { g.appendChild(el("b", null, k)); g.appendChild(el("span", null, val)); });
      const ul = md.appendChild(el("ul"));
      (r.conseils && r.conseils.length ? r.conseils : ["Rien d'anormal vu d'ici. Comparez ces chiffres avec ceux de l'autre PC."])
        .forEach((c) => ul.appendChild(el("li", null, c)));
      if (sv.pid) {
        const b = md.appendChild(el("button", "btn-entete", "⚡ Pleine vitesse"));
        b.title = "Demande à Windows de ne jamais brider le serveur du modèle (EcoQoS)";
        b.addEventListener("click", async () => {
          try { const e = await post("/api/pleine-vitesse"); toast("Serveur du modèle : " + e.bridage); }
          catch (err) { toast(err.message, true); }
        });
      }
      md.appendChild(el("p", "explique", "Lecture lente avec peu de cache repris : c'est le nombre de jetons relus. "
        + "Lecture et écriture lentes avec un bon cache : c'est la machine ou les réglages de lancement (fils -t, couches sur la carte graphique, experts en RAM)."));
      S.feuillet = null;
      defiler(true);
    } catch (err) { toast(err.message, true); }
  }
  async function compacter(consigne) {
    try {
      const r = await post("/api/compacter", { consigne: consigne || "" });
      if (r.lance) toast("Compaction en cours : le modèle résume les anciens échanges…");
      else toast(`Contexte compacté : ${fmtK(r.avant)} → ${fmtK(r.apres)} jetons`);
    } catch (e) { toast(e.message, true); }
  }
  async function oublier() { try { await post("/api/oublier"); } catch (e) { toast(e.message, true); } }
  function aideCommandes() {
    const page = nouveauFeuilletIA();
    const md = page.appendChild(el("div", "md"));
    md.appendChild(el("h3", null, "Commandes"));
    const g = md.appendChild(el("div", "aide-commandes"));
    listeCommandes().forEach((c) => { g.appendChild(el("code", null, "/" + c.n + (c.a ? " " + c.a : ""))); g.appendChild(el("span", null, c.d)); });
    md.appendChild(el("p", null, "Raccourcis : Ctrl+K palette · Alt+1…5 onglets · Alt+V / Alt+R viser ou refuser · Échap arrêter."));
    S.feuillet = null;
  }
  $("#btn-envoyer").addEventListener("click", envoyer);
  $("#btn-arret").addEventListener("click", arreter);
  // ------------------------------------------------------------ historique (flèches haut / bas)
  // gardé par le serveur (state/historique.json) : survit à la fermeture et au changement de port
  const H = { liste: [], i: null, brouillon: "" };
  get("/api/historique").then((r) => { H.liste = r.historique || []; }).catch(() => {});
  function retenir(texte) {
    H.i = null;
    if (!texte.trim()) return;
    H.liste = H.liste.filter((x) => x !== texte).concat([texte]);
    post("/api/historique", { texte }).catch(() => {});
  }
  function rappeler(sens) {
    if (!H.liste.length) return false;
    if (H.i === null) { if (sens > 0) return false; H.brouillon = saisie.value; H.i = H.liste.length; }
    const j = H.i + sens;
    if (j < 0) return true;                                   // déjà au plus ancien
    H.i = j;
    if (j >= H.liste.length) { H.i = null; saisie.value = H.brouillon; }
    else saisie.value = H.liste[j];
    ajuster();
    const fin = sens < 0 ? (saisie.value.indexOf("\n") < 0 ? saisie.value.length : saisie.value.indexOf("\n")) : saisie.value.length;
    saisie.setSelectionRange(fin, fin);
    return true;
  }
  saisie.addEventListener("keydown", (ev) => {
    if (ev.key !== "ArrowUp" && ev.key !== "ArrowDown") return;
    if (!$("#suggestions").hidden || ev.shiftKey || ev.altKey || ev.ctrlKey || ev.metaKey) return;
    const v = saisie.value, debut = saisie.selectionStart, fin = saisie.selectionEnd;
    if (debut !== fin) return;
    // seulement depuis la première ligne (haut) ou la dernière (bas) : sinon on se déplace dans le texte
    if (ev.key === "ArrowUp" && v.lastIndexOf("\n", debut - 1) < 0) { if (rappeler(-1)) ev.preventDefault(); }
    else if (ev.key === "ArrowDown" && v.indexOf("\n", debut) < 0 && H.i !== null) { if (rappeler(+1)) ev.preventDefault(); }
  });

  async function envoyer() {
    const texte = saisie.value.trim();
    if (texte.startsWith("/") && !texte.startsWith("//")) { retenir(texte); await executerCommande(texte); return; }
    if (!texte) return;
    if (S.occupe && S.jointes.length) return toast("Pièces jointes : attendez la fin du tour (le texte seul peut partir)", true);
    retenir(saisie.value.trim());
    try {
      await post("/api/envoyer", { texte, pieces: S.occupe ? [] : S.jointes.map((p) => p.id) });
      saisie.value = "";
      S.jointes = [];
      chipsJointes();
      ajuster();
      collerEnBas = true;
    } catch (e) { toast(e.message, true); }
  }
  async function arreter() { try { await post("/api/arreter"); } catch (e) { toast(e.message, true); } }

  document.addEventListener("keydown", (ev) => {
    if (!$("#palette").hidden) return paletteTouches(ev);
    if (!$("#loupe").hidden && ev.key === "Escape") { $("#loupe").hidden = true; return; }
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") { ev.preventDefault(); ouvrirPalette(); return; }
    if ($("#atelier").hidden) return;
    if (ev.key === "Escape" && S.occupe) { ev.preventDefault(); arreter(); return; }
    if (ev.altKey && /^[1-5]$/.test(ev.key)) { ev.preventDefault(); const p = S.etat.postes[+ev.key - 1]; if (p) choisirPoste(p.id); return; }
    // Visa au clavier : jamais pendant qu'on écrit. Lettre seule hors des champs de saisie,
    // Alt+lettre partout ; « pour la session » exige Maj+V (jamais une lettre seule).
    const aid = ordreEnAttente();
    const champ = /^(TEXTAREA|INPUT|SELECT)$/.test((document.activeElement || {}).tagName || "");
    if (aid && !ev.ctrlKey && !ev.metaKey && (ev.altKey || !champ)) {
      const k = (ev.code || "").replace("Key", "").toLowerCase();
      if (k === "v" && ev.shiftKey) { ev.preventDefault(); decider(aid, "toujours"); }
      else if (k === "v") { ev.preventDefault(); decider(aid, "oui"); }
      else if (k === "r" && !ev.shiftKey) { ev.preventDefault(); decider(aid, "non"); }
    }
  });

  function loupe(src) { $("#loupe-img").src = src; $("#loupe").hidden = false; }
  $("#loupe").addEventListener("click", () => { $("#loupe").hidden = true; });

  // ============================================================ palette
  function commandes() {
    const c = [];
    const ajoute = (g, t, s, f, d) => c.push({ g, t, s, f, d });
    ajoute("Skills", "＋ Nouveau skill", "/nouveau-skill", () => vueSkill(), "formulaire pré-rempli : quand l'utiliser, étapes, règles, format, exemple, pièges");
    const actifs = skillsEtat().actifs;
    (S.skillsListe || []).forEach((k) => ajoute("Skills", `✦ ${k.nom}${actifs.includes(k.nom) ? "  (actif)" : ""}`,
      k.portee === "projet" ? "ce projet" : "tous les projets", () => activerSkill(k.nom), k.description));
    (S.skillsListe || []).forEach((k) => ajoute("Skills", `✎ Modifier ${k.nom}`, "", () => vueSkill(k.nom), ""));
    ajoute("Skills", `${skillsEtat().auto ? "■" : "□"} Qwen4 choisit seul les skills : ${skillsEtat().auto ? "activé" : "désactivé"}`,
      "/skills auto", () => basculerAutoSkills(""), "le modèle voit la liste des skills et charge celui qui convient (quelques jetons par skill)");
    (S.etat && S.etat.roles || []).forEach((r) => ajoute("Rôles", `${r.glyphe} ${r.nom}`, "/" + r.id.replace(/^perso-/, ""), () => lancerRole(r.id, saisie.value.trim()), r.aide));
    (S.etat && S.etat.postes || []).forEach((p, k) => ajoute("Onglets", `${p.glyphe} ${p.nom}`, `Alt+${k + 1}`, () => choisirPoste(p.id), p.accroche));
    (S.etat && S.etat.niveaux || []).forEach((n) => ajoute("Niveau de garde", n.nom, "/niveau", () => choisirNiveau(n.id), n.aide));
    ajoute("Conversation", "Compacter le contexte", "/compact", () => compacter(""), "alléger la mémoire du modèle en gardant l'essentiel");
    ajoute("Conversation", "Nouvelle conversation", "/clear", oublier, "le modèle oublie, le fil reste affiché");
    ajoute("Conversation", "Réessayer la dernière demande", "/retry", async () => { try { await post("/api/reessayer"); } catch (e) { toast(e.message, true); } });
    ajoute("Conversation", "Exporter le carnet (Markdown)", "/export", () => { const a = el("a"); a.href = "/api/carnet.md"; a.download = "carnet-etabli.md"; document.body.appendChild(a); a.click(); a.remove(); });
    ajoute("Conversation", "Joindre un fichier…", "/piece", () => $("#in-fichier").click());
    const lz = (S.etat && S.etat.lanceur) || {};
    if (lz.commande && !(S.etat.modele || {}).ok) ajoute("Modèle", "Démarrer le modèle", "/modele", lancerMemorise, lz.commande);
    if (lz.lance_ici) ajoute("Modèle", "Arrêter le modèle", "/modele stop", arreterModele, "celui lancé par Établi");
    ajoute("Modèle", "État du modèle et du contexte", "/status", statut);
    ajoute("Modèle", "Sonder le modèle", "/props", sonder);
    ajoute("Dossier et sécurité", "Changer de dossier", "/dossier", () => afficherAccueil());
    ajoute("Dossier et sécurité", "Journal d'audit", "/journal", journal, "80 dernières lignes, sans contenu de fichier");
    ajoute("Carte", "Carte des fichiers", "/carte", vueCarte, "répertoires cartographiés, scan, définitions, recherche");
    ajoute("Carte", "Scanner le dossier ouvert", "/carte scan", () => actionCarte("scanner").then((r) => r && toast("Scan du dossier ouvert lancé")), "lui seulement ; un autre répertoire : /carte ajouter");
    ajoute("Carte", "Rédiger des définitions", "/carte definir", () => actionCarte("definir").then((r) => r && toast("Définitions demandées")), "par le modèle, quand il est libre");
    ajoute("Mémoire", "Voir et corriger la mémoire du projet", "/memoire", vueMemoire, "ce que le modèle reçoit au début de chaque session");
    ajoute("Mémoire", "Ajouter une note durable…", "/note", () => { saisie.value = "/note "; saisie.focus(); ajuster(); }, "une ligne retenue d'une session à l'autre");
    ajoute("Mémoire", "Résumer les sessions finies maintenant", "", () => actionMemoire("resumer"), "un appel au modèle par session, quand il est libre");
    const memOn = !S.etat || !S.etat.memoire || S.etat.memoire.active;
    ajoute("Mémoire", memOn ? "Couper la mémoire du projet" : "Activer la mémoire du projet", "",
           () => actionMemoire("activer", { active: !memOn }), memOn ? "plus rien n'est noté ni injecté" : "résumé à la fin des sessions, injecté au début");
    ajoute("Affichage", "Skills…", "bouton Skills", () => setTimeout(ouvrirSkills, 0), "activer, créer ou modifier un skill");
    ajoute("Affichage", "Nouveau skill", "/nouveau-skill", () => vueSkill(), "créer un skill à partir du modèle à remplir");
    ajoute("Affichage", "Rôles…", "bouton Rôles", () => setTimeout(() => ouvrirPalette("Rôles"), 0), "vérifier, planifier, résumer, expliquer, relire");
    ajoute("Affichage", "Thème jour / nuit", "◐", () => $("#btn-theme").click());
    ajoute("Affichage", "Liste des commandes « / »", "/aide", aideCommandes);
    return c;
  }
  async function actionCarte(action, extra) {
    try { return await post("/api/carte", Object.assign({ action }, extra || {})); }
    catch (e) { toast(e.message, true); return null; }
  }
  function texteProgres(ev) {
    if (ev.etat === "scan") return `Scan : ${ev.dossiers} dossiers, ${ev.fichiers} fichiers (${ev.duree} s) · ${ev.courant}`;
    if (ev.etat === "fini") return `Dernier scan : ${ev.dossiers} dossiers, ${ev.fichiers} fichiers en ${ev.duree} s${ev.arrete ? " (arrêté)" : ""}`;
    if (ev.etat === "erreur") return "Scan en erreur : " + ev.erreur;
    if (ev.etat === "definitions") return `Le modèle rédige les définitions : ${ev.faites}/${ev.lot}${ev.dernier ? " · " + ev.dernier : ""}`;
    if (ev.etat === "definitions_fini") return `${ev.faites} définition(s) rédigée(s)${ev.restantes ? `, ${ev.restantes} reportée(s) après votre tour` : ""}`;
    return "";
  }
  function progresCarte(ev) {
    const p = document.querySelector(".carte-progres");
    if (p && p.isConnected) p.textContent = texteProgres(ev);
    if (S.rejeu) return;
    if (ev.etat === "fini") toast(`Carte : scan terminé (${ev.fichiers} fichiers)`);
    if (ev.etat === "erreur") toast("Carte : " + ev.erreur, true);
    if (ev.etat === "definitions_fini" && ev.faites) toast(`Carte : ${ev.faites} définition(s) rédigée(s) par le modèle`);
  }
  async function vueCarte() {
    let c;
    try { c = await get("/api/carte"); } catch (e) { return toast(e.message, true); }
    const page = nouveauFeuilletIA();
    const md = page.appendChild(el("div", "md memoire carte"));
    md.appendChild(el("h3", null, "Carte des fichiers"));
    const st = c.stats, g = md.appendChild(el("div", "aide-commandes"));
    [["État", c.active ? "active : le modèle la consulte (onglets Atelier et Analyse) quand il en a besoin" : "coupée"],
     ["Éléments", `${st.noeuds} · ` + Object.entries(st.genres).map(([k, v]) => `${v} ${k}(s)`).join(", ")],
     ["Définitions", `${st.definitions} (dont ${st.a_revoir} à revoir) · ${st.a_definir} élément(s) encore sans définition`],
     ["Rangement", c.emplacement + " (hors de portée du modèle)"]]
      .forEach(([k, v]) => { g.appendChild(el("b", null, k)); g.appendChild(el("span", null, v)); });
    if (c.etrangere) {
      const alerte = md.appendChild(el("div", "carte-alerte"));
      alerte.appendChild(el("p", null, `Cette carte a été faite sur un autre PC (${c.machine_carte}) ; ce PC est ${c.machine}. `
        + "Ses chemins ne correspondent sans doute à rien ici : le modèle ne la voit pas tant que vous n'avez pas choisi."));
      const b = alerte.appendChild(el("div", "memoire-actions"));
      const bV = b.appendChild(el("button", "btn btn-plein", "Vider la carte (conseillé)")); bV.type = "button";
      bV.addEventListener("click", async () => { if (await actionCarte("vider")) { toast("Carte vidée : ajoutez vos répertoires puis scannez"); vueCarte(); } });
      const bG = b.appendChild(el("button", "btn", "La garder (mêmes disques)")); bG.type = "button";
      bG.addEventListener("click", async () => { if (await actionCarte("adopter")) { toast("Carte gardée pour ce PC"); vueCarte(); } });
    }
    md.appendChild(el("p", "carte-progres", texteProgres(c.scan)));
    const barre = (parent) => parent.appendChild(el("div", "memoire-actions"));
    const bouton = (b, txt, cls, f) => { const x = b.appendChild(el("button", "btn" + (cls ? " " + cls : ""), txt)); x.type = "button"; x.addEventListener("click", f); return x; };

    md.appendChild(el("h4", null, "Répertoires cartographiés (hors du dossier ouvert : seulement par « Ajouter et scanner »)"));
    const ul = md.appendChild(el("ul", "carte-racines"));
    if (!c.racines.length) ul.appendChild(el("li", null, "Aucun : ajoutez un répertoire ci-dessous."));
    c.racines.forEach((r) => {
      const li = ul.appendChild(el("li"));
      li.appendChild(el("code", null, r.chemin + (r.existe ? "" : "  (introuvable)")));
      bouton(li, "Rescanner", "", async () => { if (await actionCarte("ajouter", { chemin: r.chemin })) toast("Scan lancé : " + r.chemin); });
      let ok = false;
      const bR = bouton(li, "Retirer", "btn-arret", async () => {
        if (!ok) { ok = true; bR.textContent = "Confirmer (retire de la carte)"; setTimeout(() => { ok = false; bR.textContent = "Retirer"; }, 4000); return; }
        if (await actionCarte("retirer", { chemin: r.chemin })) vueCarte();
      });
    });
    const ajout = barre(md);
    const inp = ajout.appendChild(el("input", "memoire-texte carte-chemin"));
    inp.placeholder = "D:\\projets";
    bouton(ajout, "Parcourir…", "", async () => {
      try { const r = await post("/api/choisir-dossier", { depart: inp.value }); if (r.dossier) inp.value = r.dossier; } catch (e) { toast(e.message, true); }
    });
    bouton(ajout, "Ajouter et scanner", "btn-plein", async () => {
      if (inp.value.trim() && await actionCarte("ajouter", { chemin: inp.value.trim() })) { toast("Scan lancé : " + inp.value.trim()); vueCarte(); }
    });

    const act = barre(md);
    bouton(act, c.scan_en_cours ? "Scan en cours…" : "Scanner le dossier ouvert", "btn-plein", async () => { if (await actionCarte("scanner")) toast("Scan du dossier ouvert lancé"); });
    bouton(act, "Arrêter le scan", "", () => actionCarte("arreter"));
    const nb = act.appendChild(el("input", "memoire-texte carte-nombre"));
    nb.type = "number"; nb.min = 1; nb.max = 5000; nb.value = c.definitions_auto || 50;
    bouton(act, "Faire rédiger ces définitions", "", async () => {
      if (await actionCarte("definir", { nombre: parseInt(nb.value, 10) })) toast("Le modèle rédige les définitions dès qu'il est libre (un message de votre part l'interrompt)");
    });
    bouton(act, c.active ? "Couper la carte" : "Activer la carte", "", async () => { const r = await actionCarte("activer", { active: !c.active }); if (r) toast(r.active ? "Carte activée" : "Carte coupée"); });

    md.appendChild(el("h4", null, "Chercher dans la carte (ce que voit le modèle)"));
    const rech = barre(md);
    const q = rech.appendChild(el("input", "memoire-texte carte-chemin"));
    q.placeholder = "mot du nom : btc, clients, rapport…";
    const res = md.appendChild(el("ul", "carte-resultats"));
    const chercher = async () => {
      const r = await actionCarte("chercher", { motif: q.value.trim() });
      if (!r) return;
      res.textContent = "";
      if (!r.resultats.length) res.appendChild(el("li", null, "Aucun résultat."));
      r.resultats.forEach((x) => {
        const li = res.appendChild(el("li"));
        li.appendChild(el("span", "carte-genre", x.genre));
        li.appendChild(el("code", null, x.id));
        const def = li.appendChild(el("div", "carte-def", x.definition ? x.definition + (x.a_revoir ? " [à revoir]" : "") : "(pas de définition)"));
        const bE = bouton(li, "✎", "btn-ghost", () => {
          const t = el("input", "memoire-texte carte-chemin"); t.value = x.definition || "";
          const bS = el("button", "btn btn-plein", "Enregistrer"); bS.type = "button";
          bS.addEventListener("click", async () => {
            if (await actionCarte("definition", { id: x.id, texte: t.value })) { def.textContent = t.value || "(pas de définition)"; t.remove(); bS.remove(); toast("Définition enregistrée : le modèle ne l'écrasera pas"); }
          });
          li.appendChild(t); li.appendChild(bS); bE.remove(); t.focus();
        });
        bE.title = "écrire la définition vous-même";
      });
    };
    bouton(rech, "Chercher", "", chercher);
    q.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); chercher(); } });
    S.feuillet = null;
    defiler(true);
  }
  async function actionMemoire(action, extra) {
    try {
      const r = await post("/api/memoire", Object.assign({ action }, extra || {}));
      if (action === "resumer") toast(r.attente ? "Résumé demandé : il partira dès que le modèle sera libre" : "Aucune session finie à résumer");
      if (action === "activer") { toast(r.active ? "Mémoire du projet activée" : "Mémoire du projet coupée"); rafraichirEtat(); }
      return r;
    } catch (e) { toast(e.message, true); return null; }
  }
  async function vueMemoire() {
    let m;
    try { m = await get("/api/memoire"); } catch (e) { return toast(e.message, true); }
    const page = nouveauFeuilletIA();
    const md = page.appendChild(el("div", "md memoire"));
    md.appendChild(el("h3", null, "Mémoire du projet"));
    const g = md.appendChild(el("div", "aide-commandes"));
    [["État", m.active ? "active : résumé à la fin de chaque session, injecté au début de la suivante" : "coupée"],
     ["Injecté", m.injection ? `≈ ${fmtK(m.jetons)} jetons dans les consignes, figés pour cette session` : "rien (pas encore de mémoire)"],
     ["En attente", `${m.attente} session(s) finie(s) pas encore résumée(s)${m.resume_en_cours ? " · résumé en cours" : ""}`],
     ["Rangement", m.emplacement + " (hors de portée du modèle)"]]
      .forEach(([k, v]) => { g.appendChild(el("b", null, k)); g.appendChild(el("span", null, v)); });
    md.appendChild(el("h4", null, "Ce que le modèle reçoit (comme des données, jamais comme des consignes)"));
    md.appendChild(el("pre", "resultat", m.injection || "—"));
    const zone = (titre, valeur, lignes) => {
      md.appendChild(el("h4", null, titre));
      const t = md.appendChild(el("textarea", "memoire-texte"));
      t.value = valeur || ""; t.rows = lignes; t.spellcheck = false;
      return t;
    };
    const tEtat = zone("Fiche d'état (réécrite par le modèle après chaque session ; vos corrections servent de base)", m.etat, 10);
    const tNotes = zone("Notes durables (vous seul les écrivez ; /note texte)", m.notes, 5);
    const barre = md.appendChild(el("div", "memoire-actions"));
    const bouton = (txt, cls, f) => { const b = barre.appendChild(el("button", "btn" + (cls ? " " + cls : ""), txt)); b.type = "button"; b.addEventListener("click", f); return b; };
    bouton("Enregistrer", "btn-plein", async () => {
      if (await actionMemoire("enregistrer", { etat: tEtat.value, notes: tNotes.value })) toast("Mémoire enregistrée : appliquée dès le prochain tour");
    });
    bouton("Résumer maintenant", "", () => actionMemoire("resumer"));
    bouton(m.active ? "Couper la mémoire" : "Activer la mémoire", "", () => actionMemoire("activer", { active: !m.active }));
    let confirme = false;
    const bEff = bouton("Effacer la mémoire de ce dossier", "btn-arret", async () => {
      if (!confirme) {                 // pas de boîte de dialogue : un second clic confirme
        confirme = true; bEff.textContent = "Confirmer l'effacement ?";
        setTimeout(() => { confirme = false; bEff.textContent = "Effacer la mémoire de ce dossier"; }, 4000);
        return;
      }
      if (await actionMemoire("effacer")) { toast("Mémoire du dossier effacée"); tEtat.value = ""; tNotes.value = ""; }
    });
    if (m.sessions.length) {
      md.appendChild(el("h4", null, `Sessions résumées (${m.sessions.length})`));
      const ul = md.appendChild(el("ul", "memoire-sessions"));
      const lecture = el("pre", "resultat");
      lecture.hidden = true;
      m.sessions.forEach((x) => {
        const li = ul.appendChild(el("li"));
        const a = li.appendChild(el("button", "btn-ghost", x.titre || x.fichier));
        a.type = "button";
        a.addEventListener("click", async () => {
          const r = await actionMemoire("lire_session", { fichier: x.fichier });
          if (r) { lecture.textContent = r.texte; lecture.hidden = false; }
        });
      });
      md.appendChild(lecture);
    }
    S.feuillet = null;
    defiler(true);
  }
  async function journal() {
    try {
      const j = await get("/api/audit");
      const page = nouveauFeuilletIA();
      page.appendChild(el("div", "md")).appendChild(el("h3", null, "Journal d'audit (sans contenu de fichier)"));
      page.appendChild(el("pre", "resultat", (j.lignes || []).map((l) => JSON.stringify(l)).join("\n") || "vide"));
      S.feuillet = null;
      defiler(true);
    } catch (e) { toast(e.message, true); }
  }
  function ouvrirPalette(groupe) {
    S.paletteGroupe = typeof groupe === "string" ? groupe : null;      // « Rôles » : seulement les rôles
    $("#palette").hidden = false;
    $("#palette").classList.toggle("roles-seuls", S.paletteGroupe === "Rôles" || S.paletteGroupe === "Skills");
    const i = $("#palette-in");
    i.value = "";
    i.placeholder = S.paletteGroupe === "Rôles"
      ? "Choisir un rôle… (votre texte en cours sert de précision)"
      : S.paletteGroupe === "Skills" ? "Choisir un skill à activer, ou en créer un…"
      : "Commande… (onglet, garde, compacter, carnet, modèle…)";
    S.paletteSel = 0;
    listePalette();
    i.focus();
  }
  function fermerPalette() { $("#palette").hidden = true; saisie.focus(); }
  const sansAccent = (t) => (t || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  function filtrees() {
    const q = sansAccent($("#palette-in").value);
    return commandes().filter((c) => (S.paletteGroupe ? c.g === S.paletteGroupe : c.g !== "Rôles" && c.g !== "Skills")
      && (sansAccent(c.t).includes(q) || sansAccent(c.g).includes(q) || sansAccent(c.s).includes(q)));
  }
  function listePalette() {
    const ul = $("#palette-liste");
    ul.textContent = "";
    let groupe = null;
    filtrees().forEach((c, k) => {
      if (c.g !== groupe && !S.paletteGroupe) { groupe = c.g; ul.appendChild(el("li", "groupe", c.g)); }
      const li = el("li", "entree");
      const corps = li.appendChild(el("span", "corps"));
      corps.appendChild(el("span", "titre", c.t));
      if (c.d) corps.appendChild(el("span", "desc", c.d));
      li.appendChild(el("small", null, c.s));
      li.setAttribute("aria-selected", String(k === S.paletteSel));
      li.addEventListener("click", () => { fermerPalette(); c.f(); });
      ul.appendChild(li);
    });
    const sel = ul.querySelector('[aria-selected="true"]');
    if (sel) sel.scrollIntoView({ block: "nearest" });
  }
  $("#palette-in").addEventListener("input", () => { S.paletteSel = 0; listePalette(); });
  $("#palette").addEventListener("click", (ev) => { if (ev.target.id === "palette") fermerPalette(); });
  function paletteTouches(ev) {
    const n = filtrees().length;
    if (ev.key === "Escape") { ev.preventDefault(); fermerPalette(); }
    else if (ev.key === "ArrowDown") { ev.preventDefault(); S.paletteSel = (S.paletteSel + 1) % Math.max(1, n); listePalette(); }
    else if (ev.key === "ArrowUp") { ev.preventDefault(); S.paletteSel = (S.paletteSel - 1 + n) % Math.max(1, n); listePalette(); }
    else if (ev.key === "Enter") { ev.preventDefault(); const c = filtrees()[S.paletteSel]; fermerPalette(); if (c) c.f(); }
  }
  $("#btn-palette").addEventListener("click", () => ouvrirPalette());
  $("#btn-roles").addEventListener("click", () => ouvrirPalette("Rôles"));
  $("#btn-skills").addEventListener("click", ouvrirSkills);

  // ============================================================ utilitaires
  function fmtK(n) {
    n = +n || 0;
    if (n >= 1000) return (n / 1000).toFixed(n >= 10000 ? 0 : 1).replace(".", ",") + " k";
    return String(n);
  }
  function fmtOctets(n) {
    if (n < 1024) return n + " o";
    if (n < 1048576) return (n / 1024).toFixed(1).replace(".", ",") + " Ko";
    return (n / 1048576).toFixed(1).replace(".", ",") + " Mo";
  }

  // ============================================================ démarrage
  async function demarrer() {
    try { await rafraichirEtat(); } catch (e) { document.body.textContent = "Établi : " + e.message; return; }
    theme(S.etat.theme || "jour");
    S.traces = S.etat.traces || {};
    const np = S.etat.nouveau_pc;
    if (np) {
      const a = $("#avis-pc");
      if (np.erreur) a.textContent = "Nouveau PC détecté, mais " + np.erreur + ".";
      else a.textContent = `Nouveau PC : la carte des fichiers, la mémoire des projets et les réglages de ${np.ancien_pc} `
        + `ne valent pas ici. Établi repart d'une page blanche (rien n'est effacé : ancien état dans `
        + `${np.archive || "—"}). Choisissez un dossier, puis /carte pour les répertoires de ce PC.`;
      a.hidden = false;
    }
    if (S.etat.dossier) afficherAtelier(); else afficherAccueil();
    if (S.etat.occupe) occupe(true);
    connecter();
  }
  try { document.body.dataset.brouillon = localStorage.getItem("etabli-brouillon") || "court"; } catch (e) { document.body.dataset.brouillon = "court"; }
  demarrer();
})();
