"""Remove o fundo das fotos dos preletores sem o Photoshop (rembg, modelo isnet, roda no próprio PC).

O modelo (~170 MB) é baixado uma vez na primeira foto recortada e fica na pasta modelos\\ do app.
"""
import os
import threading

from PIL import Image, ImageOps

MODELO = "isnet-general-use"
_sessao = None
_lock = threading.Lock()


def _pasta_modelos():
    base = os.environ.get("REPLICADOR_DADOS") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(base, "modelos")
    os.makedirs(p, exist_ok=True)
    return p


def _session():
    global _sessao
    if _sessao is None:
        os.environ.setdefault("U2NET_HOME", _pasta_modelos())
        from rembg import new_session
        _sessao = new_session(MODELO)
    return _sessao


def remover_fundo(src, out):
    from rembg import remove
    with _lock:
        img = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
        if img.height > 2400:  # fotos muito grandes deixam tudo pesado
            img = img.resize((round(img.width * 2400 / img.height), 2400), Image.LANCZOS)
        res = remove(img, session=_session(), post_process_mask=True)
        bb = res.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
        if bb:
            res = res.crop(bb)
        res.save(out, "PNG", compress_level=6)
    return {"ok": True, "metodo": MODELO}
