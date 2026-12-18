"""Conversa com o Photoshop pelo COM do Windows, rodando o ps_lib.jsx."""
import json
import os
import re
import threading
import time

import pythoncom
import win32com.client

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ps_lib.jsx")
_lock = threading.Lock()


class PhotoshopError(Exception):
    pass


def _progids():
    """'Photoshop.Application' e as versões registradas (ex.: Photoshop.Application.200), da mais nova."""
    ids = []
    try:
        import winreg
        i = 0
        while True:
            try:
                nome = winreg.EnumKey(winreg.HKEY_CLASSES_ROOT, i)
            except OSError:
                break
            i += 1
            m = re.match(r"^Photoshop\.Application\.(\d+)$", nome)
            if m:
                ids.append((int(m.group(1)), nome))
    except Exception:
        pass
    return ["Photoshop.Application"] + [n for _, n in sorted(ids, reverse=True)]


# "o aplicativo está ocupado" / "chamada rejeitada": o Photoshop está abrindo, salvando ou com uma
# janela aberta. Nesses casos vale esperar e tentar de novo.
_OCUPADO = (-2147417846, -2147418111)


def _ocupado(e):
    return bool(getattr(e, "args", None)) and e.args[0] in _OCUPADO


def _conectar():
    erro = None
    for pid in _progids():
        try:
            ps = win32com.client.Dispatch(pid)
            ps._FlagAsMethod("DoJavaScript")
            return ps
        except Exception as e:
            erro = e
            if _ocupado(e):
                raise
    raise PhotoshopError("Não consegui abrir o Photoshop pela automação do Windows (%s)." % erro)


def _run(func_name, job):
    with open(LIB, encoding="utf-8") as f:
        lib = f.read()
    code = lib + "\nvar JOB = " + json.dumps(job, ensure_ascii=True) + ";\nrun(" + func_name + ");"
    with _lock:
        pythoncom.CoInitialize()
        try:
            for tentativa in range(40):  # até ~2 minutos esperando o Photoshop desocupar
                try:
                    ps = _conectar()
                    result = ps.DoJavaScript(code)
                    break
                except PhotoshopError:
                    raise
                except Exception as e:
                    if not _ocupado(e):
                        raise PhotoshopError("Erro no Photoshop: %s" % (e,))
                    if tentativa == 39:
                        raise PhotoshopError("O Photoshop está ocupado (talvez com alguma janela aberta "
                                             "esperando resposta). Feche a janela no Photoshop e gere de novo.")
                    time.sleep(3)
        finally:
            pythoncom.CoUninitialize()
    try:
        data = json.loads(result)
    except Exception:
        raise PhotoshopError("Resposta inesperada do Photoshop: %r" % (result,))
    if not data.get("ok"):
        raise PhotoshopError(data.get("error", "erro desconhecido"))
    return data


def inspect(psd_path, preview_path=None):
    return _run("main_inspect", {"psd": psd_path.replace("\\", "/"),
                                 "preview": preview_path.replace("\\", "/") if preview_path else None})


def cutout(src, out):
    return _run("main_cutout", {"src": src.replace("\\", "/"), "out": out.replace("\\", "/")})


def export_layer(psd, layer_id, out, width=None):
    return _run("main_export_layer", {"psd": psd.replace("\\", "/"), "id": layer_id,
                                      "out": out.replace("\\", "/"), "width": width})


def reformat(psd, saidas):
    """Recria o PSD em outros formatos. saidas = [{nome, w, h, psd, png, preview}]."""
    barra = lambda p: p.replace("\\", "/") if p else p
    return _run("main_reformat", {"psd": barra(psd), "saidas": [
        dict(s, psd=barra(s["psd"]), png=barra(s["png"]), preview=barra(s.get("preview"))) for s in saidas]})


def render(job):
    job = dict(job)
    for k in ("psd", "out", "psdOut", "preview"):
        if job.get(k):
            job[k] = job[k].replace("\\", "/")
    for f in job.get("fills", []):
        if f.get("path"):
            f["path"] = f["path"].replace("\\", "/")
    return _run("main_render", job)
