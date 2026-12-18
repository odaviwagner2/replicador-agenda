# Receita do PyInstaller: gera dist\Replicador\ (Replicador.exe + _internal\ com Python e bibliotecas).
# O código do app (pasta app\) NÃO vai dentro do .exe: ele fica ao lado, para poder ser atualizado.
# Rodar:  app\.venv\Scripts\python.exe -m PyInstaller instalador\replicador.spec --noconfirm
import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

RAIZ = os.path.abspath(os.path.join(SPECPATH, ".."))
APP = os.path.join(RAIZ, "app")
MODULOS_APP = ["main", "agenda", "equipe", "motor", "design", "formatos", "recorte", "atualizador", "runtime_info"]

datas, binaries, hidden = [], [], []
for pacote in ("webview", "psd_tools", "rembg", "onnxruntime", "cv2", "pymatting", "skimage", "aggdraw",
               "fontTools", "clr_loader", "pythonnet", "pooch"):
    try:
        d, b, h = collect_all(pacote)
        datas += d; binaries += b; hidden += h
    except Exception as e:
        print("aviso:", pacote, e)
hidden += MODULOS_APP + ["clr", "urllib.request", "zipfile", "tempfile", "unicodedata", "base64", "glob"]

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[APP],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "win32com", "pythoncom"],
    noarchive=False,
)
# os módulos do app servem só para achar as dependências; o código em si é lido da pasta app\
a.pure = [x for x in a.pure if x[0] not in MODULOS_APP]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Replicador", console=False,
          icon=os.path.join(APP, "ui", "icone.ico"), upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Replicador", upx=False)
