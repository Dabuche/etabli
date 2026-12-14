"""etabli.diagnostic : pourquoi le modèle est-il lent sur ce PC ?

Rassemble ce qui change la vitesse de llama.cpp d'un PC à l'autre : processeur,
mémoire, carte graphique, secteur ou batterie, mode d'alimentation, et pour le
processus du serveur (trouvé par son port) sa priorité, le bridage d'énergie de
Windows (EcoQoS : une console réduite peut être envoyée sur les cœurs lents des
processeurs hybrides) et sa ligne de commande (nombre de fils -t, couches -ngl…).

`debrider(pid)` lève ce bridage pour le serveur du modèle : sans droits
administrateur, seulement pour un processus de l'utilisateur. Rien ici n'est
accessible au modèle.
"""
import os
import re
import shutil
import subprocess
import sys

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_PROCESS_SET_INFORMATION = 0x0200
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_PROCESS_POWER_THROTTLING = 4            # PROCESS_INFORMATION_CLASS.ProcessPowerThrottling
_THROTTLE_EXECUTION_SPEED = 0x1
_PRIORITES = {0x40: "basse", 0x4000: "sous la normale", 0x20: "normale",
              0x8000: "au-dessus de la normale", 0x80: "haute", 0x100: "temps réel"}


def _run(argv, timeout=8):
    try:
        # netstat, powercfg… écrivent dans la page de code OEM de la console (ex. « Équilibré »)
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                           creationflags=_NO_WINDOW, encoding="oem" if sys.platform == "win32" else "utf-8",
                           errors="replace")
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


# --------------------------------------------------------------------- machine

def _processeur():
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    import platform
    return platform.processor() or "inconnu"


def _memoire_vive():
    """(totale, disponible) en Go, ou (0, 0)."""
    if sys.platform != "win32":
        return 0.0, 0.0
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(m)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        return 0.0, 0.0
    return round(m.ullTotalPhys / 2**30, 1), round(m.ullAvailPhys / 2**30, 1)


def _secteur():
    """True sur secteur, False sur batterie, None si inconnu."""
    if sys.platform != "win32":
        return None
    import ctypes

    class SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                    ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
    s = SYSTEM_POWER_STATUS()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
        return None
    return {0: False, 1: True}.get(s.ACLineStatus)


def _mode_alimentation():
    sortie = _run(["powercfg", "/getactivescheme"])
    m = re.search(r"\(([^)]+)\)\s*$", sortie.strip())
    return m.group(1) if m else ""


def _cartes_graphiques():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    sortie = _run([exe, "--query-gpu=name,memory.total,memory.used,utilization.gpu,pstate",
                   "--format=csv,noheader,nounits"])
    cartes = []
    for ligne in sortie.splitlines():
        champs = [c.strip() for c in ligne.split(",")]
        if len(champs) >= 5:
            cartes.append({"nom": champs[0], "vram_mo": champs[1], "vram_utilisee_mo": champs[2],
                           "charge_pct": champs[3], "etat": champs[4]})
    return cartes


# --------------------------------------------------------------------- processus du modèle

def pid_du_port(port):
    """PID du processus qui écoute sur le port TCP (netstat), ou None. L'état
    « LISTENING » est traduit selon la langue de Windows : on reconnaît l'écoute à
    l'adresse distante de port 0."""
    if sys.platform != "win32":
        return None
    for ligne in _run(["netstat", "-ano", "-p", "TCP"]).splitlines():
        champs = ligne.split()
        if len(champs) >= 5 and champs[1].rsplit(":", 1)[-1] == str(port) \
                and champs[2].rsplit(":", 1)[-1] == "0":
            try:
                return int(champs[-1])
            except ValueError:
                continue
    return None


def _ouvrir(pid, droits):
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    return k32.OpenProcess(droits, False, int(pid))


def _structure_bridage():
    import ctypes

    class PROCESS_POWER_THROTTLING_STATE(ctypes.Structure):
        _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong),
                    ("StateMask", ctypes.c_ulong)]
    return PROCESS_POWER_THROTTLING_STATE


def etat_processus(pid):
    """Priorité et bridage d'énergie du processus (Windows)."""
    out = {"pid": pid, "priorite": "", "bridage": "inconnu"}
    if sys.platform != "win32" or not pid:
        return out
    import ctypes
    k32 = ctypes.windll.kernel32
    h = _ouvrir(pid, _PROCESS_QUERY_LIMITED_INFORMATION)
    if not h:
        out["bridage"] = "processus inaccessible"
        return out
    try:
        k32.GetPriorityClass.argtypes = [ctypes.c_void_p]
        out["priorite"] = _PRIORITES.get(k32.GetPriorityClass(h), "")
        S = _structure_bridage()
        st = S(1, 0, 0)
        k32.GetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
        if k32.GetProcessInformation(h, _PROCESS_POWER_THROTTLING, ctypes.byref(st), ctypes.sizeof(st)):
            if not st.ControlMask & _THROTTLE_EXECUTION_SPEED:
                out["bridage"] = "laissé à Windows (peut brider si la fenêtre est réduite ou en arrière-plan)"
            elif st.StateMask & _THROTTLE_EXECUTION_SPEED:
                out["bridage"] = "BRIDÉ (EcoQoS : cœurs lents, fréquence réduite)"
            else:
                out["bridage"] = "levé (pleine vitesse)"
    finally:
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.CloseHandle(h)
    return out


def executable(pid):
    """Chemin complet du programme qui tourne (quel llama-server.exe, dans quel env conda)."""
    if sys.platform != "win32" or not pid:
        return ""
    import ctypes
    k32 = ctypes.windll.kernel32
    h = _ouvrir(pid, _PROCESS_QUERY_LIMITED_INFORMATION)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.c_ulong(len(buf))
        k32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p,
                                                   ctypes.POINTER(ctypes.c_ulong)]
        return buf.value if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        k32.CloseHandle(h)


def _cuda_a_cote(exe):
    """Le dossier du llama-server contient-il les bibliothèques CUDA (version carte graphique) ?"""
    try:
        noms = [n.lower() for n in os.listdir(os.path.dirname(exe))]
    except OSError:
        return None
    return any(n.startswith(("ggml-cuda", "cublas", "cudart")) for n in noms)


def ligne_de_commande(pid):
    if sys.platform != "win32" or not pid:
        return ""
    return _run(["powershell.exe", "-NoProfile", "-Command",
                 f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"]).strip()


def debrider(pid):
    """Demande à Windows de ne jamais brider ce processus (EcoQoS). True si accepté."""
    if sys.platform != "win32" or not pid:
        return False
    import ctypes
    k32 = ctypes.windll.kernel32
    h = _ouvrir(pid, _PROCESS_SET_INFORMATION | _PROCESS_QUERY_LIMITED_INFORMATION)
    if not h:
        return False
    try:
        S = _structure_bridage()
        st = S(1, _THROTTLE_EXECUTION_SPEED, 0)      # contrôlé par nous, état « non bridé »
        k32.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
        return bool(k32.SetProcessInformation(h, _PROCESS_POWER_THROTTLING, ctypes.byref(st), ctypes.sizeof(st)))
    finally:
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.CloseHandle(h)


def _resumer_commande(cmd):
    """Réglages de llama-server qui pèsent sur la vitesse, lus dans sa ligne de commande."""
    reglages = {}
    for cle, motifs in (("fils (-t)", (r"(?:^|\s)(?:-t|--threads)\s+(\d+)",)),
                        ("couches GPU (-ngl)", (r"(?:^|\s)(?:-ngl|--n-gpu-layers)\s+(\S+)",)),
                        ("experts en RAM (--n-cpu-moe)", (r"--n-cpu-moe\s+(\S+)",)),
                        ("contexte (-c)", (r"(?:^|\s)(?:-c|--ctx-size)\s+(\d+)",)),
                        ("lot (-ub)", (r"(?:^|\s)(?:-ub|--ubatch-size)\s+(\d+)",)),
                        ("cache KV", (r"--cache-type-k\s+(\S+)",)),
                        ("cache experts (Mio)", (r"--moe-cache-mib\s+(\S+)",)),
                        ("vision", (r"--mmproj\s+(\S+)",))):
        for m in motifs:
            r = re.search(m, cmd)
            if r:
                reglages[cle] = r.group(1).strip('"')
    return reglages


def rapport(port, derniere_vitesse=None):
    """Tout le diagnostic, en un dict sérialisable."""
    totale, dispo = _memoire_vive()
    pid = pid_du_port(port)
    proc = etat_processus(pid) if pid else {"pid": None}
    cmd = ligne_de_commande(pid) if pid else ""
    exe = executable(pid) if pid else ""
    conseils = []
    secteur = _secteur()
    if secteur is False:
        conseils.append("Le PC est sur batterie : branchez-le (un portable bride fortement le processeur et la carte graphique).")
    mode = _mode_alimentation()
    if mode and not re.search(r"performance|perf|élev|haut", mode, re.I):
        conseils.append(f"Mode d'alimentation « {mode} » : essayez « Performances élevées » (ou « Meilleures performances »).")
    if str(proc.get("bridage", "")).startswith("BRIDÉ"):
        conseils.append("Le serveur du modèle est bridé par Windows : cliquez « Pleine vitesse ».")
    elif str(proc.get("bridage", "")).startswith("laissé"):
        conseils.append("Windows peut brider le serveur quand sa console est réduite ou en arrière-plan : "
                        "cliquez « Pleine vitesse » (Établi le fait seul pour un modèle qu'il lance).")
    reg = _resumer_commande(cmd)
    cuda = _cuda_a_cote(exe) if exe else None
    if cuda is False:
        conseils.append(f"{exe} n'a pas de bibliothèques CUDA à côté de lui : c'est sans doute une version "
                        "processeur seul (environnement conda ou dossier différent de d'habitude ?).")
    n = os.cpu_count() or 0
    try:
        fils = int(reg.get("fils (-t)", "0"))
    except ValueError:
        fils = 0
    if fils and n and fils > n:
        conseils.append(f"-t {fils} dépasse les {n} processeurs logiques de ce PC : prenez le nombre de cœurs physiques.")
    if totale and dispo < 2:
        conseils.append(f"Il ne reste que {dispo} Go de mémoire vive libre : le modèle lit sur le disque (mmap). "
                        "Fermez des programmes ou mettez moins d'experts en RAM.")
    if derniere_vitesse and derniere_vitesse.get("pct") is not None and derniere_vitesse.get("pct") < 50 \
            and (derniere_vitesse.get("relus") or 0) > 2000:
        conseils.append("Le dernier tour a relu la plus grande partie du prompt (cache peu repris) : "
                        "la lecture lente vient alors du nombre de jetons relus, pas du matériel.")
    if not pid:
        conseils.append(f"Aucun serveur n'écoute sur le port {port}.")
    return {
        "machine": {"nom": (os.environ.get("COMPUTERNAME") or "").upper(), "processeur": _processeur(),
                    "processeurs_logiques": n, "ram_go": totale, "ram_libre_go": dispo,
                    "secteur": secteur, "alimentation": mode, "gpu": _cartes_graphiques()},
        "serveur": {**proc, "reglages": reg, "commande": cmd[:1500], "executable": exe, "cuda": cuda},
        "conseils": conseils,
    }
