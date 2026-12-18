"""Atualizações do Replicador.

Fonte principal: as releases do GitHub (repositório escrito no arquivo REPOSITORIO, ex.: "dono/replicador").
Cada release tem os anexos versao.json, replicador-app-X.zip e o instalador.

Plano B: a pasta do OneDrive da igreja. A pasta de atualizações tem:
    versao.json   {"versao": "1.2.0", "runtime_minimo": 1, "pacote": "replicador-app-1.2.0.zip", "notas": "..."}
    replicador-app-1.2.0.zip   (o código do app: .py e a pasta ui)
    Instalar Replicador de Agenda.exe   (instalador completo, para PCs novos)

A fonte pode ser a pasta sincronizada do OneDrive (o jeito normal) ou um link https para o versao.json
(link "qualquer pessoa" do OneDrive, para PCs que não sincronizam a pasta).
"""
import json
import os
import shutil
import tempfile
import urllib.request
import zipfile

AQUI = os.path.dirname(os.path.abspath(__file__))
NOME_PASTA = "Replicador de Agenda"
SUBPASTA = "Atualizações"


def versao_local(pasta_app=AQUI):
    try:
        with open(os.path.join(pasta_app, "VERSAO"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "0.0.0"


def _num(v):
    out = []
    for p in str(v).split("."):
        try:
            out.append(int(p))
        except ValueError:
            out.append(0)
    return tuple(out + [0] * (3 - len(out)))


def pastas_candidatas():
    """Onde a pasta de atualizações costuma aparecer quando o OneDrive da igreja está sincronizado."""
    raizes = []
    for k in ("OneDriveCommercial", "OneDrive"):
        if os.environ.get(k):
            raizes.append(os.environ[k])
    home = os.path.expanduser("~")
    try:
        for n in os.listdir(home):
            p = os.path.join(home, n)
            if os.path.isdir(p) and ("OneDrive" in n or "IGREJA" in n.upper() or "CRER" in n.upper()):
                raizes.append(p)
    except OSError:
        pass
    out = []
    for r in raizes:
        for cand in (os.path.join(r, NOME_PASTA, SUBPASTA), os.path.join(r, NOME_PASTA + " - " + SUBPASTA),
                     os.path.join(r, SUBPASTA + " - " + NOME_PASTA)):
            if cand not in out:
                out.append(cand)
        # atalho de pasta compartilhada pode estar um nível abaixo (ex.: biblioteca "Documentos")
        try:
            for n in os.listdir(r):
                cand = os.path.join(r, n, NOME_PASTA, SUBPASTA)
                if os.path.isdir(cand) and cand not in out:
                    out.append(cand)
        except OSError:
            pass
    return out


def repositorio(pasta_app=AQUI):
    try:
        with open(os.path.join(pasta_app, "REPOSITORIO"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _remota(f):
    return f.lower().startswith(("http", "github:"))


def achar_fonte(fonte=""):
    """Devolve 'github:dono/repo', a pasta local ou o link https do versao.json (ou "" se não achou)."""
    if fonte:
        if _remota(fonte):
            return fonte
        if os.path.isfile(os.path.join(fonte, "versao.json")):
            return fonte
    if repositorio():
        return "github:" + repositorio()
    for p in pastas_candidatas():
        if os.path.isfile(os.path.join(p, "versao.json")):
            return p
    return ""


def _baixar(url, destino, timeout=60):
    if "download=1" not in url and ("sharepoint.com" in url or "1drv.ms" in url or "onedrive" in url):
        url += ("&" if "?" in url else "?") + "download=1"
    req = urllib.request.Request(url, headers={"User-Agent": "ReplicadorDeAgenda"})
    with urllib.request.urlopen(req, timeout=timeout) as r, open(destino, "wb") as f:
        shutil.copyfileobj(r, f)


def _github(repo):
    """Lê a última release do GitHub e devolve o versao.json dela com o link do pacote."""
    req = urllib.request.Request("https://api.github.com/repos/%s/releases/latest" % repo,
                                 headers={"User-Agent": "ReplicadorDeAgenda", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        rel = json.load(r)
    anexos = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
    info = {}
    if "versao.json" in anexos:
        tmp = os.path.join(tempfile.gettempdir(), "replicador_versao.json")
        _baixar(anexos["versao.json"], tmp, timeout=15)
        with open(tmp, encoding="utf-8-sig") as f:
            info = json.load(f)
    info.setdefault("versao", str(rel.get("tag_name", "0")).lstrip("vV"))
    info.setdefault("notas", rel.get("body") or "")
    pacote = info.get("pacote") or next((n for n in anexos if n.startswith("replicador-app-")), "")
    info["pacote_url"] = anexos.get(pacote, "")
    info["pagina"] = rel.get("html_url", "")
    return info


def ler_remoto(fonte):
    if fonte.lower().startswith("github:"):
        return _github(fonte.split(":", 1)[1])
    if fonte.lower().startswith("http"):
        tmp = os.path.join(tempfile.gettempdir(), "replicador_versao.json")
        _baixar(fonte, tmp, timeout=15)
        with open(tmp, encoding="utf-8-sig") as f:
            return json.load(f)
    with open(os.path.join(fonte, "versao.json"), encoding="utf-8-sig") as f:
        return json.load(f)


def verificar(fonte="", pasta_app=AQUI):
    """{'tem': bool, 'local': '1.0.0', 'remota': '1.1.0', 'notas': ..., 'precisa_instalador': bool, 'fonte': ...}"""
    f = achar_fonte(fonte)
    info = {"tem": False, "local": versao_local(pasta_app), "remota": None, "notas": "", "fonte": f,
            "precisa_instalador": False}
    if not f:
        info["erro"] = "Não achei de onde baixar as atualizações (GitHub ou pasta do OneDrive)."
        return info
    try:
        r = ler_remoto(f)
    except Exception as e:
        info["erro"] = "Não consegui ler as atualizações: %s" % e
        return info
    info["remota"] = r.get("versao")
    info["notas"] = r.get("notas", "")
    info["_dados"] = r
    if _num(r.get("versao", "0")) > _num(info["local"]):
        import runtime_info
        if int(r.get("runtime_minimo", 1)) > runtime_info.RUNTIME:
            info["precisa_instalador"] = True
        else:
            info["tem"] = True
    return info


def preparar(info, raiz):
    """Baixa o pacote e deixa pronto em <raiz>/app_novo (entra na próxima vez que o app abrir)."""
    r, f = info["_dados"], info["fonte"]
    zipdest = os.path.join(tempfile.gettempdir(), "replicador-app.zip")
    if _remota(f):
        url = r.get("pacote_url")
        if not url:
            raise RuntimeError("O versao.json não tem o link do pacote (pacote_url).")
        _baixar(url, zipdest)
    else:
        shutil.copy2(os.path.join(f, r["pacote"]), zipdest)
    novo = os.path.join(raiz, "app_novo")
    shutil.rmtree(novo, ignore_errors=True)
    with zipfile.ZipFile(zipdest) as z:
        z.extractall(novo)
    if versao_local(novo) != r.get("versao"):
        shutil.rmtree(novo, ignore_errors=True)
        raise RuntimeError("Pacote de atualização incompleto.")
    return novo


def aplicar_pendente(raiz):
    """Troca a pasta app pela app_novo, se houver uma atualização baixada. Roda antes de carregar o app."""
    novo, app, velho = (os.path.join(raiz, n) for n in ("app_novo", "app", "app_antigo"))
    if not os.path.isfile(os.path.join(novo, "VERSAO")):
        return False
    shutil.rmtree(velho, ignore_errors=True)
    try:
        if os.path.isdir(app):
            os.rename(app, velho)
        os.rename(novo, app)
    except OSError:
        if not os.path.isdir(app) and os.path.isdir(velho):
            os.rename(velho, app)  # deu errado: volta a versão anterior
        return False
    shutil.rmtree(velho, ignore_errors=True)
    return True
