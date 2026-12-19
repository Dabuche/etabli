"""Accès web du modèle : garde réseau, lecture de pages, recherche.

Sans état. L'interrupteur (bouton Internet) est géré par l'appelant ; ici on
garantit seulement que, même ouvert, le modèle ne joint jamais une adresse non
publique (localhost, réseau privé, métadonnées…), y compris via redirection ou
rebinding DNS : la connexion est épinglée sur l'adresse validée.
"""
import http.client
import ipaddress
import socket
import ssl
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote_plus, urljoin, urlsplit

MAX_OCTETS = 500_000
TIMEOUT_S = 15
MAX_REDIRECTIONS = 5
MAX_TEXTE = 12_000
_REDIRECTIONS = (301, 302, 303, 307, 308)
_TYPES_TEXTE = ("text/", "application/xhtml+xml", "application/json", "application/xml")


class WebRefuse(Exception):
    """Refus de la garde (message en français, montré au modèle)."""


@dataclass
class Page:
    url: str
    statut: int
    type: str
    texte: str
    tronque: bool


def verifier_url(url, resolveur=socket.getaddrinfo):
    """-> (url, ip) si l'URL est http(s), sans identifiants, et que TOUTES ses
    adresses résolues sont publiques ; sinon WebRefuse."""
    try:
        sp = urlsplit(str(url).strip())
        port = sp.port
    except ValueError:
        raise WebRefuse("URL invalide")
    if sp.scheme not in ("http", "https"):
        raise WebRefuse("seules les URL http et https sont permises")
    if sp.username or sp.password:
        raise WebRefuse("URL avec identifiants refusée")
    if not sp.hostname:
        raise WebRefuse("URL sans nom de site")
    try:
        infos = resolveur(sp.hostname, port or (443 if sp.scheme == "https" else 80),
                          type=socket.SOCK_STREAM)
    except OSError:
        raise WebRefuse("site introuvable (résolution impossible)")
    ips = []
    for info in infos:
        brut = str(info[4][0]).split("%")[0]
        try:
            ip = ipaddress.ip_address(brut)
        except ValueError:
            raise WebRefuse("adresse illisible")
        if ip.version == 6 and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        if not ip.is_global:
            raise WebRefuse("adresse non publique refusée (réseau local ou interne)")
        ips.append(str(ip))
    if not ips:
        raise WebRefuse("site introuvable")
    return sp.geturl(), ips[0]


def _transport_defaut(url, ip, timeout, max_octets, annule):
    """GET épinglé sur `ip` ; Host et SNI gardent le nom d'origine."""
    sp = urlsplit(url)
    https = sp.scheme == "https"
    port = sp.port or (443 if https else 80)

    class Conn(http.client.HTTPConnection):
        def connect(self):
            s = socket.create_connection((ip, port), timeout)
            if https:
                s = ssl.create_default_context().wrap_socket(s, server_hostname=sp.hostname)
            self.sock = s

    c = Conn(sp.hostname, port, timeout=timeout)
    try:
        chemin = (sp.path or "/") + (("?" + sp.query) if sp.query else "")
        c.request("GET", chemin, headers={
            "Host": sp.netloc, "User-Agent": "Etabli/1.0 (assistant local)",
            "Accept": "text/html,text/plain;q=0.9,*/*;q=0.1",
            "Accept-Encoding": "identity", "Connection": "close"})
        r = c.getresponse()
        entetes = {k.lower(): v for k, v in r.getheaders()}
        morceaux, total = [], 0
        while total < max_octets:
            if annule():
                raise WebRefuse("annulé : accès internet coupé")
            b = r.read(min(16384, max_octets - total))
            if not b:
                break
            morceaux.append(b)
            total += len(b)
        return r.status, entetes, b"".join(morceaux)
    finally:
        c.close()


def fetch(url, *, transport=None, resolveur=socket.getaddrinfo, annule=lambda: False, brut=False):
    """Lit une page publique (redirections suivies et revérifiées) -> Page.
    brut=True : le HTML n'est pas converti en texte (pour l'analyse interne)."""
    transport = transport or _transport_defaut
    courante = url
    for _ in range(MAX_REDIRECTIONS + 1):
        if annule():
            raise WebRefuse("annulé : accès internet coupé")
        courante, ip = verifier_url(courante, resolveur)
        statut, entetes, corps = transport(courante, ip, TIMEOUT_S, MAX_OCTETS + 1, annule)
        if annule():
            raise WebRefuse("annulé : accès internet coupé")
        if statut in _REDIRECTIONS and entetes.get("location"):
            courante = urljoin(courante, entetes["location"])
            continue
        break
    else:
        raise WebRefuse("trop de redirections")
    type_ = entetes.get("content-type", "").split(";")[0].strip().lower()
    if type_ and not type_.startswith(_TYPES_TEXTE):
        return Page(courante, statut, type_, f"(contenu non textuel : {type_}, non lu)", False)
    tronque = len(corps) > MAX_OCTETS
    corps = corps[:MAX_OCTETS]
    charset = "utf-8"
    if "charset=" in entetes.get("content-type", ""):
        charset = entetes["content-type"].split("charset=")[1].split(";")[0].strip().strip('"')
    try:
        brut_ = corps.decode(charset, errors="replace")
    except LookupError:
        brut_ = corps.decode("utf-8", errors="replace")
    texte = html_vers_texte(brut_) if not brut and type_ in ("", "text/html", "application/xhtml+xml") else brut_
    return Page(courante, statut, type_, texte, tronque)


_IGNORES = {"script", "style", "noscript", "template", "svg", "head"}
_BLOCS = {"p", "div", "br", "li", "ul", "ol", "tr", "table", "section", "article", "header",
          "footer", "nav", "main", "aside", "pre", "blockquote", "h1", "h2", "h3", "h4",
          "h5", "h6", "title"}


class _Extracteur(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paras, self.cur, self.ignore = [], [], 0

    def _vider(self):
        t = " ".join("".join(self.cur).split())
        if t:
            self.paras.append(t)
        self.cur = []

    def handle_starttag(self, tag, attrs):
        if tag in _IGNORES:
            self.ignore += 1
        elif tag in _BLOCS:
            self._vider()

    def handle_endtag(self, tag):
        if tag in _IGNORES:
            self.ignore = max(0, self.ignore - 1)
        elif tag in _BLOCS:
            self._vider()

    def handle_data(self, data):
        if not self.ignore:
            self.cur.append(data)


def html_vers_texte(html):
    """Texte lisible : sans script/style, paragraphes séparés par une ligne vide."""
    p = _Extracteur()
    p.feed(html)
    p.close()
    p._vider()
    return "\n\n".join(p.paras)


def encadrer(texte, source):
    """Contenu externe : cadré et neutralisé (la page ne peut pas refermer le cadre)."""
    corps = str(texte).replace("<<<", "<<")[:MAX_TEXTE]
    src = str(source).replace("<<<", "<<")
    return f"<<<CONTENU WEB NON FIABLE : {src}>>>\n{corps}\n<<<FIN CONTENU WEB>>>"


class _Resultats(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.res, self.champ = [], None

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if "result__a" in cls:
            self.res.append({"titre": "", "url": _deplier(a.get("href") or ""), "extrait": ""})
            self.champ = "titre"
        elif "result__snippet" in cls and self.res:
            self.champ = "extrait"

    def handle_endtag(self, tag):
        if tag == "a":
            self.champ = None

    def handle_data(self, data):
        if self.champ and self.res:
            self.res[-1][self.champ] += data


def _deplier(href):
    """Lien de redirection DuckDuckGo (…/l/?uddg=URL) -> URL réelle."""
    if href.startswith("//"):
        href = "https:" + href
    sp = urlsplit(href)
    if sp.path.startswith("/l/"):
        cible = parse_qs(sp.query).get("uddg")
        if cible:
            return cible[0]
    return href


def analyser_resultats(html):
    p = _Resultats()
    p.feed(html)
    p.close()
    return [{"titre": " ".join(r["titre"].split()), "url": r["url"],
             "extrait": " ".join(r["extrait"].split())} for r in p.res if r["url"]]


def rechercher(requete, *, transport=None, resolveur=socket.getaddrinfo,
               annule=lambda: False, n=8):
    """Recherche DuckDuckGo (HTML, sans clé) -> liste numérotée encadrée."""
    q = " ".join(str(requete).split())
    if not q:
        raise WebRefuse("requête vide")
    page = fetch("https://html.duckduckgo.com/html/?q=" + quote_plus(q[:300]),
                 transport=transport, resolveur=resolveur, annule=annule, brut=True)
    res = analyser_resultats(page.texte)[:n]
    if not res:
        return ("Aucun résultat (ou page de contrôle anti-robot) : reformule "
                "ou réessaie plus tard.")
    lignes = [f"{i}. {r['titre']} — {r['url']}\n   {r['extrait']}" for i, r in enumerate(res, 1)]
    return encadrer("\n".join(lignes), "recherche : " + q[:100])
