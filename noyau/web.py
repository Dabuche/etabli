"""Accès web du modèle : garde réseau, lecture de pages, recherche.

Sans état. L'interrupteur (bouton Internet) est géré par l'appelant ; ici on
garantit seulement que, même ouvert, le modèle ne joint jamais une adresse non
publique (localhost, réseau privé, métadonnées…), y compris via redirection ou
rebinding DNS : la connexion est épinglée sur l'adresse validée.
"""
import http.client
import ipaddress
import json
import socket
import ssl
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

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


def _transport_defaut(url, ip, timeout, max_octets, annule, methode="GET",
                      corps_envoye=None, entetes_envoyes=None):
    """Requête épinglée sur `ip` ; Host et SNI gardent le nom d'origine."""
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
        h = {"Host": sp.netloc, "User-Agent": "Etabli/1.0 (assistant local)",
             "Accept": "text/html,text/plain;q=0.9,application/json;q=0.9,*/*;q=0.1",
             "Accept-Encoding": "identity", "Connection": "close"}
        h.update(entetes_envoyes or {})
        c.request(methode, chemin, body=corps_envoye, headers=h)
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


def fetch(url, *, transport=None, resolveur=socket.getaddrinfo, annule=lambda: False, brut=False,
          methode="GET", corps=None, entetes=None):
    """Lit une page publique (redirections suivies et revérifiées) -> Page.
    brut=True : le HTML n'est pas converti en texte (pour l'analyse interne).
    methode/corps/entetes : appel d'API ; alors AUCUNE redirection n'est suivie
    (l'en-tête d'authentification ne doit jamais partir vers un autre site)."""
    transport = transport or _transport_defaut
    courante = url
    for _ in range(MAX_REDIRECTIONS + 1):
        if annule():
            raise WebRefuse("annulé : accès internet coupé")
        courante, ip = verifier_url(courante, resolveur)
        extra = {} if methode == "GET" and not entetes else {
            "methode": methode, "corps_envoye": corps, "entetes_envoyes": entetes}
        statut, ent_rep, corps_rep = transport(courante, ip, TIMEOUT_S, MAX_OCTETS + 1,
                                               annule, **extra)
        if annule():
            raise WebRefuse("annulé : accès internet coupé")
        if statut in _REDIRECTIONS and ent_rep.get("location"):
            if extra:
                raise WebRefuse("redirection refusée pour un appel d'API")
            courante = urljoin(courante, ent_rep["location"])
            continue
        break
    else:
        raise WebRefuse("trop de redirections")
    type_ = ent_rep.get("content-type", "").split(";")[0].strip().lower()
    if type_ and not type_.startswith(_TYPES_TEXTE):
        return Page(courante, statut, type_, f"(contenu non textuel : {type_}, non lu)", False)
    tronque = len(corps_rep) > MAX_OCTETS
    corps_rep = corps_rep[:MAX_OCTETS]
    charset = "utf-8"
    if "charset=" in ent_rep.get("content-type", ""):
        charset = ent_rep["content-type"].split("charset=")[1].split(";")[0].strip().strip('"')
    try:
        brut_ = corps_rep.decode(charset, errors="replace")
    except LookupError:
        brut_ = corps_rep.decode("utf-8", errors="replace")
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


URL_TAVILY = "https://api.tavily.com/search"


def rechercher(requete, *, cle=None, transport=None, resolveur=socket.getaddrinfo,
               annule=lambda: False, n=8):
    """Recherche via l'API Tavily (clé dans TAVILY_API_KEY, jamais montrée au
    modèle ni journalisée) -> liste numérotée encadrée."""
    q = " ".join(str(requete).split())
    if not q:
        raise WebRefuse("requête vide")
    if not cle:
        raise WebRefuse("recherche indisponible : variable d'environnement "
                        "TAVILY_API_KEY non définie (voir README)")
    page = fetch(URL_TAVILY, transport=transport, resolveur=resolveur, annule=annule,
                 brut=True, methode="POST",
                 corps=json.dumps({"query": q[:300], "max_results": n,
                                   "search_depth": "basic"}).encode("utf-8"),
                 entetes={"Authorization": "Bearer " + cle,
                          "Content-Type": "application/json"})
    if page.statut in (401, 403):
        raise WebRefuse("clé Tavily refusée (vérifie TAVILY_API_KEY)")
    if page.statut == 429:
        raise WebRefuse("quota Tavily atteint : réessaie plus tard")
    if page.statut != 200:
        raise WebRefuse(f"recherche en échec (HTTP {page.statut})")
    try:
        res = json.loads(page.texte).get("results") or []
    except ValueError:
        raise WebRefuse("réponse de recherche illisible")
    res = [r for r in res if isinstance(r, dict) and r.get("url")][:n]
    if not res:
        return "Aucun résultat : reformule la recherche."
    lignes = [f"{i}. {' '.join(str(r.get('title') or '').split())} — {r['url']}\n"
              f"   {' '.join(str(r.get('content') or '').split())[:400]}"
              for i, r in enumerate(res, 1)]
    return encadrer("\n".join(lignes), "recherche : " + q[:100])
