/* Établi — rendu Markdown SÛR : construit le DOM nœud par nœud (jamais innerHTML).
   Le texte du modèle est hostile par principe (un PDF piégé peut le contrôler) :
   aucun HTML brut, aucun lien cliquable, aucune image distante. Maths : KaTeX en MathML. */
"use strict";
(function () {
  const el = (tag, cls, txt) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (txt != null) n.textContent = txt;
    return n;
  };

  function math(tex, bloc) {
    const n = el(bloc ? "div" : "span", bloc ? "math-bloc" : "math-ligne");
    if (window.katex) {
      try {
        window.katex.render(tex, n, { displayMode: bloc, output: "mathml", throwOnError: false,
          trust: false, strict: "ignore", maxSize: 40, maxExpand: 400 });
        return n;
      } catch (e) { /* repli texte */ }
    }
    n.textContent = bloc ? "$$" + tex + "$$" : "$" + tex + "$";
    return n;
  }

  // ------------------------------------------------------------ coloration
  const MOTS = new Set(("def class return if elif else for while in not and or is None True False import from as with try " +
    "except finally raise yield lambda pass break continue global nonlocal assert async await del " +
    "function const let var new this typeof instanceof switch case default throw catch export extends static public private " +
    "protected void int float double char bool struct enum fn mut pub impl use match loop where type interface " +
    "SELECT FROM WHERE JOIN LEFT RIGHT INNER ON GROUP BY ORDER LIMIT INSERT UPDATE DELETE INTO VALUES AS AND OR NOT NULL").split(" "));
  const RX_CODE = /(#[^\n]*|\/\/[^\n]*|\/\*[\s\S]*?\*\/|--[^\n]*)|("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|(\b\d+(?:\.\d+)?(?:e[+-]?\d+)?\b)|([A-Za-z_][\w]*)(?=\s*\()|([A-Za-z_][\w]*)/g;

  function colorer(code, lang, cible) {
    const l = (lang || "").toLowerCase();
    if (["", "text", "txt", "plain", "sortie", "output", "console"].includes(l) || code.length > 60000) {
      cible.textContent = code;
      return;
    }
    const sqlLike = l === "sql";
    const hashComment = ["python", "py", "sh", "bash", "r", "yaml", "yml", "toml", "ps1", "powershell", "ruby", "perl"].includes(l);
    let i = 0, m;
    RX_CODE.lastIndex = 0;
    const frag = document.createDocumentFragment();
    const push = (t, c) => { if (!t) return; if (c) frag.appendChild(el("span", c, t)); else frag.appendChild(document.createTextNode(t)); };
    while ((m = RX_CODE.exec(code))) {
      push(code.slice(i, m.index));
      if (m[1]) {
        const isHash = m[1][0] === "#", isDash = m[1].startsWith("--");
        if ((isHash && !hashComment && l) || (isDash && !sqlLike)) push(m[1]);
        else push(m[1], "tk-c");
      } else if (m[2]) push(m[2], "tk-s");
      else if (m[3]) push(m[3], "tk-n");
      else if (m[4]) push(m[4], MOTS.has(m[4]) ? "tk-k" : "tk-f");
      else if (m[5]) push(m[5], MOTS.has(m[5]) || MOTS.has(m[5].toUpperCase()) && sqlLike ? "tk-k" : null);
      i = RX_CODE.lastIndex;
    }
    push(code.slice(i));
    cible.appendChild(frag);
  }

  function blocCode(code, lang) {
    const box = el("div", "bloc-code");
    const barre = el("div", "barre");
    barre.appendChild(el("span", null, lang || "texte"));
    const b = el("button", null, "copier");
    b.type = "button";
    b.addEventListener("click", () => {
      navigator.clipboard.writeText(code).then(() => { b.textContent = "copié ✓"; setTimeout(() => (b.textContent = "copier"), 1400); });
    });
    barre.appendChild(b);
    box.appendChild(barre);
    const pre = el("pre"), c = el("code");
    colorer(code, lang, c);
    pre.appendChild(c);
    box.appendChild(pre);
    return box;
  }

  // ------------------------------------------------------------ en ligne
  const RX_INL = new RegExp([
    "(`+)([^`][\\s\\S]*?)\\1(?!`)",                 // 1,2 code
    "\\$\\$([\\s\\S]+?)\\$\\$",                       // 3 math bloc en ligne
    "\\\\\\(([\\s\\S]+?)\\\\\\)",                     // 4 \( \)
    "\\$(?=[^\\s$])([^$\\n]+?)(?<=[^\\s\\\\])\\$(?![\\d\\w])", // 5 $x$
    "\\*\\*(?=\\S)([\\s\\S]+?)(?<=\\S)\\*\\*",        // 6 gras
    "__(?=\\S)([\\s\\S]+?)(?<=\\S)__",                // 7 gras
    "\\*(?=[^\\s*])([^*\\n]+?)(?<=\\S)\\*",           // 8 italique
    "(?<![\\w])_(?=[^\\s_])([^_\\n]+?)(?<=\\S)_(?![\\w])", // 9 italique
    "~~([^~\\n]+)~~",                                // 10 barré
    "\\[([^\\]\\n]+)\\]\\(([^)\\s]+)(?:\\s+\"[^\"]*\")?\\)", // 11,12 lien
  ].join("|"), "g");

  function enLigne(s, parent) {
    let i = 0, m;
    const rx = new RegExp(RX_INL.source, "g");
    while ((m = rx.exec(s))) {
      if (m.index > i) texteAvecSauts(s.slice(i, m.index), parent);
      if (m[2] != null) parent.appendChild(el("code", null, m[2].replace(/^ (.*) $/, "$1")));
      else if (m[3] != null) parent.appendChild(math(m[3], true));
      else if (m[4] != null) parent.appendChild(math(m[4], false));
      else if (m[5] != null) parent.appendChild(math(m[5], false));
      else if (m[6] != null || m[7] != null) { const b = el("strong"); enLigne(m[6] ?? m[7], b); parent.appendChild(b); }
      else if (m[8] != null || m[9] != null) { const b = el("em"); enLigne(m[8] ?? m[9], b); parent.appendChild(b); }
      else if (m[10] != null) { const b = el("del"); enLigne(m[10], b); parent.appendChild(b); }
      else if (m[11] != null) {
        const a = el("span", "lien");
        a.title = "lien non cliquable (sécurité) : " + m[12];
        enLigne(m[11], a);
        parent.appendChild(a);
      }
      i = rx.lastIndex;
    }
    if (i < s.length) texteAvecSauts(s.slice(i), parent);
  }

  function texteAvecSauts(t, parent) {
    const parts = t.split("\n");
    parts.forEach((p, k) => {
      if (k) parent.appendChild(el("br"));
      if (p) parent.appendChild(document.createTextNode(p));
    });
  }

  // ------------------------------------------------------------ blocs
  const RX_LISTE = /^(\s*)([-*+]|\d{1,3}[.)])\s+(.*)$/;

  function tableLigne(l) {
    let s = l.trim();
    if (s.startsWith("|")) s = s.slice(1);
    if (s.endsWith("|")) s = s.slice(0, -1);
    return s.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
  }

  function rendre(texte, cible) {
    cible.textContent = "";
    const L = String(texte || "").replace(/\r\n?/g, "\n").split("\n");
    let i = 0;
    const out = cible;
    while (i < L.length) {
      const l = L[i];
      const t = l.trim();
      if (!t) { i++; continue; }
      // bloc de code
      const f = t.match(/^(```+|~~~+)\s*([\w+#.-]*)/);
      if (f) {
        const fin = f[1];
        const buf = [];
        i++;
        while (i < L.length && !L[i].trim().startsWith(fin)) buf.push(L[i++]);
        i++;
        out.appendChild(blocCode(buf.join("\n"), f[2]));
        continue;
      }
      // maths en bloc
      if (t.startsWith("$$") || t.startsWith("\\[")) {
        const ferme = t.startsWith("$$") ? "$$" : "\\]";
        let corps = t.slice(2);
        if (corps.trim().endsWith(ferme) && corps.trim().length >= 2) {
          out.appendChild(math(corps.trim().slice(0, -2), true));
          i++;
          continue;
        }
        const buf = [corps];
        i++;
        while (i < L.length && !L[i].trim().endsWith(ferme)) buf.push(L[i++]);
        if (i < L.length) { buf.push(L[i].trim().slice(0, -2)); i++; }
        out.appendChild(math(buf.join("\n"), true));
        continue;
      }
      // titres
      const h = t.match(/^(#{1,6})\s+(.*?)\s*#*$/);
      if (h) {
        const n = el("h" + Math.min(4, h[1].length));
        enLigne(h[2], n);
        out.appendChild(n);
        i++;
        continue;
      }
      if (/^([-*_])(\s*\1){2,}$/.test(t)) { out.appendChild(el("hr")); i++; continue; }
      // tableau
      if (t.includes("|") && i + 1 < L.length && /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(L[i + 1])) {
        const table = el("table"), thead = el("thead"), tb = el("tbody");
        const tr = el("tr");
        tableLigne(l).forEach((c) => { const th = el("th"); enLigne(c, th); tr.appendChild(th); });
        thead.appendChild(tr);
        i += 2;
        while (i < L.length && L[i].includes("|") && L[i].trim()) {
          const r = el("tr");
          tableLigne(L[i]).forEach((c) => { const td = el("td"); enLigne(c, td); r.appendChild(td); });
          tb.appendChild(r);
          i++;
        }
        table.appendChild(thead);
        table.appendChild(tb);
        out.appendChild(table);
        continue;
      }
      // citation
      if (t.startsWith(">")) {
        const buf = [];
        while (i < L.length && L[i].trim().startsWith(">")) buf.push(L[i++].trim().replace(/^>\s?/, ""));
        const bq = el("blockquote");
        rendre(buf.join("\n"), bq);
        out.appendChild(bq);
        continue;
      }
      // liste
      if (RX_LISTE.test(l)) {
        i = liste(L, i, out);
        continue;
      }
      // paragraphe
      const buf = [];
      while (i < L.length && L[i].trim() && !/^(```|~~~|#{1,6}\s|>|\$\$|\\\[)/.test(L[i].trim()) && !RX_LISTE.test(L[i])) buf.push(L[i++]);
      if (!buf.length) { buf.push(L[i++]); }
      const p = el("p");
      enLigne(buf.join("\n"), p);
      out.appendChild(p);
    }
  }

  function liste(L, i, out) {
    const m0 = L[i].match(RX_LISTE);
    const base = m0[1].length;
    const ordonnee = /\d/.test(m0[2]);
    const lst = el(ordonnee ? "ol" : "ul");
    if (ordonnee) { const s = parseInt(m0[2], 10); if (s > 1) lst.start = s; }
    let li = null;
    while (i < L.length) {
      const l = L[i];
      if (!l.trim()) {
        if (i + 1 < L.length && RX_LISTE.test(L[i + 1]) && L[i + 1].match(RX_LISTE)[1].length >= base) { i++; continue; }
        break;
      }
      const m = l.match(RX_LISTE);
      if (m && m[1].length === base) {
        li = el("li");
        const cases = m[3].match(/^\[([ xX])\]\s+(.*)$/);
        if (cases) { li.appendChild(document.createTextNode(cases[1] === " " ? "☐ " : "☑ ")); enLigne(cases[2], li); }
        else enLigne(m[3], li);
        lst.appendChild(li);
        i++;
      } else if (m && m[1].length > base && li) {
        i = liste(L, i, li);
      } else if (m && m[1].length < base) {
        break;
      } else if (!m && li && /^\s{2,}/.test(l)) {
        li.appendChild(el("br"));
        enLigne(l.trim(), li);
        i++;
      } else break;
    }
    out.appendChild(lst);
    return i;
  }

  window.MD = { rendre, math, blocCode };
})();
