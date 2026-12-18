"""Monta e publica uma versão do Replicador.

    python instalador\\publicar.py montar            -> copia o código para dist\\Replicador\\app (para o instalador)
    python instalador\\publicar.py publicar "notas"  -> gera o .zip do código + versao.json na pasta do OneDrive
                                                       (e copia o instalador, se já existir)
A versão é a do arquivo app\\VERSAO: suba ela antes de publicar.
"""
import datetime as dt
import json
import os
import shutil
import sys
import zipfile

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
APP = os.path.join(RAIZ, "app")
DIST = os.path.join(AQUI, "dist", "Replicador")
FORA = {"photoshop.py", "ps_lib.jsx", "criar_icone.py", "index.html"}

sys.path.insert(0, APP)
import atualizador  # noqa: E402
import runtime_info  # noqa: E402


def arquivos_app():
    for raiz, pastas, arqs in os.walk(APP):
        pastas[:] = [p for p in pastas if p not in (".venv", "__pycache__")]
        rel = os.path.relpath(raiz, APP)
        for a in arqs:
            if rel == "." and (a in FORA or not (a.endswith(".py") or a in ("VERSAO", "REPOSITORIO"))):
                continue
            if a.endswith((".pyc", ".bak")):
                continue
            yield os.path.join(raiz, a), os.path.normpath(os.path.join(rel, a))


def montar():
    destino = os.path.join(DIST, "app")
    shutil.rmtree(destino, ignore_errors=True)
    for src, rel in arquivos_app():
        os.makedirs(os.path.dirname(os.path.join(destino, rel)), exist_ok=True)
        shutil.copy2(src, os.path.join(destino, rel))
    print("código copiado para", destino, "versão", atualizador.versao_local(APP))


def pasta_onedrive():
    od = os.environ.get("OneDriveCommercial") or os.environ.get("OneDrive")
    if not od:
        raise SystemExit("OneDrive não encontrado neste PC.")
    p = os.path.join(od, atualizador.NOME_PASTA, atualizador.SUBPASTA)
    os.makedirs(p, exist_ok=True)
    return p


def publicar(notas=""):
    v = atualizador.versao_local(APP)
    destino = pasta_onedrive()
    nome = "replicador-app-%s.zip" % v
    tmp = os.path.join(os.environ.get("TEMP", AQUI), nome)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for src, rel in arquivos_app():
            z.write(src, rel)
    shutil.copy2(tmp, os.path.join(destino, nome))
    inst = os.path.join(AQUI, "Output", "Instalar Replicador de Agenda.exe")
    if os.path.exists(inst):
        shutil.copy2(inst, os.path.join(destino, os.path.basename(inst)))
    info = {"versao": v, "runtime_minimo": runtime_info.RUNTIME, "pacote": nome,
            "data": dt.date.today().isoformat(), "notas": notas}
    antigo = os.path.join(destino, "versao.json")
    if os.path.exists(antigo):  # mantém o link do pacote se a versão por link estiver configurada
        try:
            with open(antigo, encoding="utf-8") as f:
                velho = json.load(f)
            if velho.get("pacote_url"):
                info["pacote_url"] = velho["pacote_url"]
        except Exception:
            pass
    # versões velhas do pacote saem da pasta (ficam só as 3 últimas)
    zips = sorted([a for a in os.listdir(destino) if a.startswith("replicador-app-") and a.endswith(".zip")],
                  key=lambda a: atualizador._num(a[15:-4]))
    for a in zips[:-3]:
        os.remove(os.path.join(destino, a))
    with open(antigo, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    print("publicado", v, "em", destino)
    publicar_github(v, notas, tmp, info, inst)


GH = r"C:\Program Files\GitHub CLI\gh.exe"


def publicar_github(v, notas, zip_app, info, inst):
    """Cria a release vX no GitHub com o pacote, o versao.json e o instalador."""
    import subprocess
    repo = atualizador.repositorio(APP)
    if not repo or not os.path.exists(GH):
        print("GitHub: sem REPOSITORIO ou gh; release não criada")
        return
    vj = os.path.join(os.environ.get("TEMP", AQUI), "versao.json")
    with open(vj, "w", encoding="utf-8") as f:
        json.dump({k: x for k, x in info.items() if k != "pacote_url"}, f, ensure_ascii=False, indent=2)
    anexos = [zip_app, vj] + ([inst] if os.path.exists(inst) else [])
    corpo = (notas or "Versão %s" % v) + "\n\nPara instalar num PC novo: baixe **Instalar.Replicador.de.Agenda.exe** abaixo."
    subprocess.run([GH, "release", "create", "v" + v, "--repo", repo, "--title", "Replicador de Agenda " + v,
                    "--notes", corpo] + anexos, check=True)
    print("release v%s criada em https://github.com/%s/releases" % (v, repo))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "montar"
    if cmd == "montar":
        montar()
    elif cmd == "publicar":
        publicar(sys.argv[2] if len(sys.argv) > 2 else "")
