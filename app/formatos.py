"""Recria um PSD em outros tamanhos (feed, quadrado, telão...) sem o Photoshop.

Cada elemento de primeiro nível (camada ou grupo, junto com as camadas de corte dele) vira uma
camada no PSD novo:
 * fundo (ocupa a arte toda): cresce até cobrir a nova tela inteira;
 * elemento pequeno encostado numa borda (logo no topo, faixa no rodapé...) continua encostado nela;
 * faixa/degradê de lado a lado (que não é texto nem foto) estica para cobrir a largura;
 * o resto mantém a posição proporcional, com o tamanho ajustado para caber, sem deformar.
"""
import os

from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer


def _unidades(container, W, H, out):
    pend = []
    for L in container:
        if not L.is_visible():
            pend = []
            continue
        b = L.bbox
        if b[2] - b[0] <= 0 or b[3] - b[1] <= 0:
            pend = []
            continue
        if L.kind == "group":
            if (b[2] - b[0] >= W * 0.85 and b[3] - b[1] >= H * 0.85 and len(L) > 1):
                _unidades(L, W, H, out)  # grupo que é a arte inteira: trata cada parte
                continue
            out.append({"base": L, "membros": [L]})
            continue
        if getattr(L, "clipping", False) and out:
            out[-1]["membros"].append(L)  # camada de corte vai junto com a base (logo abaixo)
            continue
        out.append({"base": L, "membros": [L]})


def _imagem(psd, U):
    """Imagem RGBA (tela inteira) só com os membros da unidade."""
    ok = set()
    for M in U["membros"]:
        ok.add(id(M))
        if M.kind == "group":
            for d in M.descendants():
                ok.add(id(d))
        p = M.parent
        while p is not None and p is not psd:
            ok.add(id(p))
            p = p.parent
    img = psd.composite(force=True, layer_filter=lambda l: id(l) in ok and l.is_visible())
    if img is None:
        return None
    img = img.convert("RGBA")
    if img.size != (psd.width, psd.height):
        tela = Image.new("RGBA", (psd.width, psd.height), (0, 0, 0, 0))
        tela.paste(img, (0, 0))
        img = tela
    return img


def reformatar(psd, Wt, Ht):
    W, H = psd.width, psd.height
    unidades = []
    _unidades(psd, W, H, unidades)
    s = min(Wt / W, Ht / H)
    M = 0.04
    pecas = []
    for U in unidades:
        img = _imagem(psd, U)
        if img is None:
            continue
        bb = img.getchannel("A").getbbox()
        if not bb:
            continue
        peca = img.crop(bb)
        b = bb
        bw, bh = b[2] - b[0], b[3] - b[1]
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        L = U["base"]
        # decoração = sem texto e sem foto dentro (listras, degradês, sombras, formas)
        todos = list(U["membros"])
        for m in U["membros"]:
            if m.kind == "group":
                todos += list(m.descendants())
        decor = not any(d.kind in ("type", "smartobject") for d in todos)
        sx = sy = s
        esticou_x = esticou_y = False
        if bw >= W * 0.85 and bh >= H * 0.85:  # fundo: cobre a tela nova
            if decor and bh >= H * 0.95 and bw >= W * 0.95:
                # sombra/textura da arte inteira: estica para cobrir sem mudar a relação com o conteúdo
                sx, sy = max(Wt / W, s), max(Ht / H, s)
            else:
                sx = sy = max(Wt / W, Ht / H)
            tx, ty = Wt / 2 + (cx - W / 2) * sx, Ht / 2 + (cy - H / 2) * sy
        else:
            if bw >= W * 0.9 and decor:  # faixa/listras de lado a lado: estica só na largura
                sx, esticou_x = max(Wt / W, s) * (1 if bw >= W else 1.02), True
            elif bh >= H * 0.9 and decor:
                sy, esticou_y = max(Ht / H, s), True
            nw, nh = bw * sx, bh * sy
            pqx, pqy = bw < W * 0.5, bh < H * 0.5
            esq, dir_ = pqx and b[0] <= W * M, pqx and b[2] >= W * (1 - M)
            cima, baixo = pqy and b[1] <= H * M, pqy and b[3] >= H * (1 - M)
            if esticou_y:
                cima = baixo = False
            if esticou_x:
                tx = Wt / 2 + (cx - W / 2) * sx
            elif esq and not dir_:
                tx = b[0] * s + nw / 2
            elif dir_ and not esq:
                tx = Wt - (W - b[2]) * s - nw / 2
            else:
                tx = Wt / 2 + (cx - W / 2) * s
            if cima and not baixo:
                ty = b[1] * s + nh / 2
            elif baixo and not cima:
                ty = Ht - (H - b[3]) * sy - nh / 2
            else:
                ty = Ht / 2 + (cy - H / 2) * sy
            # quem cabia inteiro na arte continua inteiro dentro dela
            if b[0] >= 0 and b[2] <= W and nw <= Wt:
                tx = max(nw / 2, min(Wt - nw / 2, tx))
            if b[1] >= 0 and b[3] <= H and nh <= Ht:
                ty = max(nh / 2, min(Ht - nh / 2, ty))
        nw, nh = max(1, round(bw * sx)), max(1, round(bh * sy))
        peca = peca.resize((nw, nh), Image.LANCZOS)
        pecas.append((L.name, peca, round(tx - nw / 2), round(ty - nh / 2)))
    return pecas


def recriar(psd_path, saidas):
    res = []
    psd = PSDImage.open(psd_path)
    for S in saidas:
        try:
            Wt, Ht = int(S["w"]), int(S["h"])
            pecas = reformatar(psd, Wt, Ht)
            tela = Image.new("RGBA", (Wt, Ht), (0, 0, 0, 0))
            novo = PSDImage.new("RGB", (Wt, Ht))
            for nome, img, x, y in pecas:
                camada = Image.new("RGBA", (Wt, Ht), (0, 0, 0, 0))
                camada.paste(img, (x, y), img)
                tela.alpha_composite(camada)
                # no PSD novo só a parte que fica dentro da tela
                l, t = max(0, x), max(0, y)
                r, b = min(Wt, x + img.width), min(Ht, y + img.height)
                if r > l and b > t:
                    PixelLayer.frompil(img.crop((l - x, t - y, r - x, b - y)), novo, nome, t, l)
            novo.save(S["psd"])
            tela.save(S["png"], "PNG", compress_level=6)
            if S.get("preview"):
                p = tela.convert("RGB")
                p.thumbnail((700, 700))
                p.save(S["preview"], "JPEG", quality=88)
            res.append({"nome": S["nome"], "ok": True, "unidades": len(pecas), "camadas": len(pecas)})
        except Exception as e:
            res.append({"nome": S["nome"], "ok": False, "erro": str(e)})
    return {"ok": True, "resultados": res}
