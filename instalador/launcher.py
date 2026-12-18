"""Replicador.exe: abre o Replicador de Agenda instalado.

Estrutura da instalação:
    Replicador.exe + _internal\\   base (Python e bibliotecas), vem do instalador
    app\\                          código do app (atualiza pelo OneDrive)
    app_novo\\                     atualização baixada, entra na próxima abertura
Os dados (templates, fotos, artes) ficam em Documentos\\Sistema Agenda.
"""
import ctypes
import os
import sys
import threading
import traceback

RUNTIME = 1  # suba junto com runtime_info.RUNTIME quando mudar as bibliotecas da base


def documentos():
    try:
        from ctypes import wintypes
        buf = ctypes.c_wchar_p()
        # FOLDERID_Documents
        guid = (ctypes.c_byte * 16)(*bytes.fromhex("D0 9A D3 FD 8F 23 AF 46 AD B4 6C 85 48 03 69 C7".replace(" ", "")))
        if ctypes.windll.shell32.SHGetKnownFolderPath(guid, 0, None, ctypes.byref(buf)) == 0:
            p = buf.value
            ctypes.windll.ole32.CoTaskMemFree(buf)
            return p
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def aviso(msg):
    ctypes.windll.user32.MessageBoxW(None, msg, "Replicador de Agenda", 0x40)


def registrar(raiz):
    """Sem console, erros vão para registro.txt (ao lado do .exe) — ajuda a descobrir problemas."""
    try:
        import faulthandler
        caminho = os.path.join(raiz, "registro.txt")
        if os.path.exists(caminho) and os.path.getsize(caminho) > 2_000_000:
            os.replace(caminho, caminho + ".old")
        log = open(caminho, "a", encoding="utf-8", buffering=1)
        import datetime
        log.write("\n=== %s ===\n" % datetime.datetime.now().isoformat(" ", "seconds"))
        sys.stdout = sys.stderr = log
        faulthandler.enable(log)
    except Exception:
        pass


def main():
    raiz = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
    registrar(raiz)
    app = os.path.join(raiz, "app")
    os.environ.setdefault("REPLICADOR_DADOS", os.path.join(documentos(), "Sistema Agenda"))
    os.environ["REPLICADOR_RUNTIME"] = str(RUNTIME)
    os.environ["REPLICADOR_RAIZ"] = raiz
    os.makedirs(os.environ["REPLICADOR_DADOS"], exist_ok=True)
    sys.path.insert(0, app)
    if len(sys.argv) > 2 and sys.argv[1] == "--teste":  # diagnóstico: roda um script com a base instalada
        import runpy
        sys.argv = sys.argv[2:]
        runpy.run_path(sys.argv[0], run_name="__main__")
        return
    import atualizador
    atualizador.aplicar_pendente(raiz)
    # procura atualização em segundo plano: se tiver, baixa e entra na próxima vez que abrir
    def procurar():
        try:
            import json
            cfg = {}
            try:
                with open(os.path.join(os.environ["REPLICADOR_DADOS"], "config.json"), encoding="utf-8") as f:
                    cfg = json.load(f)
            except Exception:
                pass
            info = atualizador.verificar(cfg.get("atualizacao_fonte", ""), app)
            if info.get("tem"):
                atualizador.preparar(info, raiz)
                os.environ["REPLICADOR_ATUALIZACAO_PRONTA"] = info.get("remota") or ""
        except Exception:
            traceback.print_exc()
    threading.Thread(target=procurar, daemon=True).start()
    import main as app_main
    app_main.main()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        aviso("O Replicador de Agenda não conseguiu abrir:\n\n" + traceback.format_exc()[-1500:])
