"""Recria uma arte (PSD) em outros tamanhos — feed, quadrado, story, telão, capa — sem o Photoshop.

Não é só encolher: a arte é desmontada em peças e montada de novo para o tamanho novo.

  fundo        cobre a tela nova inteira
  preletores   fotos com rosto (achado pelo detector de rostos); usam a foto inteira, inclusive o que
               ficava fora da arte, e nunca ficam com a borda cortada aparecendo
  nomes        textos pequenos ao lado dos rostos: andam junto com a foto do preletor
  decoração    formas, sombras e brilhos em volta dos preletores: andam junto com eles
               (as de lado a lado esticam para cobrir a largura nova)
  faixas       tarjas finas de lado a lado (rodapé): esticam na largura; o letreiro que se repete
               é redesenhado com mais repetições; o que está dentro da faixa vai junto
  textos       título, data, horário, endereço, logo:
                 - formatos em pé (story, feed, quadrado): os de cima presos no topo e os de baixo
                   presos embaixo; a foto se ajusta para o rosto ficar livre entre eles
                 - formatos deitados (telão, capa): os textos formam uma coluna de um lado e os
                   preletores ficam grandes do outro

Regras que valem sempre: nenhum texto em cima de rosto; nada importante sai da tela; texto não é
ampliado além do tamanho original (para não perder nitidez).
"""
import math
import os

import numpy as np
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

# ----------------------------------------------------------------------------- peças da arte


def _ancestrais(L):
    p = L.parent
    while p is not None and getattr(p, "kind", None) == "group":
        yield p
        p = p.parent


def _m_soft(b, s):
    return np.where(s <= 0.5, b - (1 - 2 * s) * b * (1 - b),
                    b + (2 * s - 1) * (np.where(b <= 0.25, ((16 * b - 12) * b + 4) * b, np.sqrt(b)) - b))


MESCLAS = {
    "MULTIPLY": lambda b, s: b * s,
    "SCREEN": lambda b, s: b + s - b * s,
    "OVERLAY": lambda b, s: np.where(b <= 0.5, 2 * b * s, 1 - 2 * (1 - b) * (1 - s)),
    "SOFT_LIGHT": _m_soft,
    "HARD_LIGHT": lambda b, s: np.where(s <= 0.5, 2 * b * s, 1 - 2 * (1 - b) * (1 - s)),
    "DARKEN": np.minimum,
    "LIGHTEN": np.maximum,
    "SUBTRACT": lambda b, s: np.clip(b - s, 0, 1),
    "LINEAR_DODGE": lambda b, s: np.clip(b + s, 0, 1),
    "LINEAR_BURN": lambda b, s: np.clip(b + s - 1, 0, 1),
    "DIFFERENCE": lambda b, s: np.abs(b - s),
    "COLOR_DODGE": lambda b, s: np.where(s >= 1, 1.0, np.clip(b / np.maximum(1e-6, 1 - s), 0, 1)),
    "COLOR_BURN": lambda b, s: np.where(s <= 0, 0.0, 1 - np.clip((1 - b) / np.maximum(1e-6, s), 0, 1)),
}


def _mesclar(tela, img, x, y, modo):
    """Aplica img sobre a tela em (x, y) com o modo de mesclagem do Photoshop."""
    reg = tela.crop((x, y, x + img.width, y + img.height))
    b = np.asarray(reg, dtype=np.float32) / 255
    s = np.asarray(img, dtype=np.float32) / 255
    a = s[..., 3:4]
    cor = MESCLAS[modo](b[..., :3], s[..., :3])
    out = b.copy()
    out[..., :3] = b[..., :3] * (1 - a) + (b[..., :3] * (1 - b[..., 3:4]) + cor * b[..., 3:4]) * a
    out[..., 3:4] = b[..., 3:4] + a * (1 - b[..., 3:4])
    tela.paste(Image.fromarray((out * 255 + 0.5).clip(0, 255).astype(np.uint8), "RGBA"), (x, y))


class Bloco:
    def __init__(self, membros, z):
        self.membros = membros  # camadas (folhas) desenhadas juntas
        self.z = z
        self.img = None  # RGBA recortada no conteúdo
        self.box = None  # (x0, y0, x1, y1) no PSD — pode passar da borda da arte
        self.vb = None  # parte visível na arte original
        self.rostos = []  # (x0, y0, x1, y1) no PSD
        self.papel = ""
        self.texto = any(m.kind == "type" for m in membros)
        self.nome = membros[0].name
        # modo de mesclagem (Subtrair, Multiplicar...) de uma camada sozinha num grupo comum
        self.mescla = None
        if len(membros) == 1:
            try:
                nome = membros[0].blend_mode.name
                grupos_ok = all(p.kind != "group" or p.blend_mode.name in ("PASS_THROUGH", "NORMAL")
                                for p in _ancestrais(membros[0]))
                if nome in MESCLAS and grupos_ok:
                    self.mescla = nome
            except Exception:
                pass

    @property
    def w(self):
        return self.vb[2] - self.vb[0]

    @property
    def h(self):
        return self.vb[3] - self.vb[1]

    @property
    def cx(self):
        return (self.vb[0] + self.vb[2]) / 2

    @property
    def cy(self):
        return (self.vb[1] + self.vb[3]) / 2


def _caixa_aprox(L):
    b = L.bbox
    try:
        m = L.mask
        if m is not None and not m.disabled and m.background_color == 0 and m.bbox[2] > m.bbox[0]:
            mb = m.bbox
            b = (max(b[0], mb[0]), max(b[1], mb[1]), min(b[2], mb[2]), min(b[3], mb[3]))
    except Exception:
        pass
    return b


def _perto(a, b, folga):
    return not (a[2] + folga < b[0] or b[2] + folga < a[0] or a[3] + folga < b[1] or b[3] + folga < a[1])


def _uniao(caixas):
    return (min(c[0] for c in caixas), min(c[1] for c in caixas), max(c[2] for c in caixas), max(c[3] for c in caixas))


def _folhas(container, W, H, nivel=0):
    """Lista de grupos de camadas (cada um vira uma peça). Dentro de um grupo, peças que se tocam
    viram uma só (ex.: a pílula com o horário); peças distantes ficam separadas (ex.: os dois nomes)."""
    pecas = []  # [ [camadas], caixa, sozinha ]
    # grupo com texto (ex.: "Culto da" + "Vitória" desenhado como imagem): as partes andam juntas
    grupo_texto = nivel > 0 and any(c.kind == "type" and c.is_visible() for c in container)
    for L in container:
        if not L.is_visible():
            continue
        if L.kind == "group":
            pecas.extend(_folhas(L, W, H, nivel + 1))
            continue
        b = _caixa_aprox(L)
        if b[2] - b[0] <= 0 or b[3] - b[1] <= 0:
            continue
        if getattr(L, "clipping", False) and pecas:
            pecas[-1][0].append(L)  # camada de corte vai com a base
            continue
        # não se junta com vizinhos: fotos/formas grandes e faixas de lado a lado
        # (o que fica dentro de uma faixa é posicionado por conta própria)
        area = (b[2] - b[0]) * (b[3] - b[1])
        faixa = (b[2] - b[0]) >= W * 0.9 and (b[3] - b[1]) <= H * 0.1
        if L.kind == "type":
            sozinha = faixa and (b[0] < -2 or b[2] > W + 2)  # letreiro que passa da borda
        elif grupo_texto:
            sozinha = faixa or area > W * H * 0.35
        else:
            sozinha = area > W * H * 0.2 or (b[2] - b[0]) >= W * 0.9
        pecas.append([[L], b, sozinha])
    if nivel == 0:
        return pecas
    folga = H * 0.012
    juntou = True
    while juntou:
        juntou = False
        for i in range(len(pecas)):
            for j in range(i + 1, len(pecas)):
                bi, bj = pecas[i][1], pecas[j][1]
                if pecas[i][2] or pecas[j][2]:
                    continue
                if _perto(bi, bj, folga):
                    pecas[i] = [pecas[i][0] + pecas[j][0], _uniao([bi, bj]), False]
                    del pecas[j]
                    juntou = True
                    break
            if juntou:
                break
    return pecas


def _render(psd, membros, viewport):
    ok = set()
    for M in membros:
        ok.add(id(M))
        p = M.parent
        while p is not None and p is not psd:
            ok.add(id(p))
            p = p.parent
    img = psd.composite(viewport=viewport, force=True, layer_filter=lambda l: id(l) in ok and l.is_visible())
    if img is None:
        return None, None
    img = img.convert("RGBA")
    bb = img.getchannel("A").point(lambda a: 255 if a > 6 else 0).getbbox()
    if not bb:
        return None, None
    return img.crop(bb), (viewport[0] + bb[0], viewport[1] + bb[1], viewport[0] + bb[2], viewport[1] + bb[3])


_CASCATAS = None


def _rostos(img, ox, oy):
    """Rostos (caixas no PSD) numa peça. Vazio se não tiver ou se o detector não estiver disponível."""
    global _CASCATAS
    try:
        import cv2
    except Exception:
        return []
    if _CASCATAS is None:
        d = cv2.data.haarcascades
        _CASCATAS = ([cv2.CascadeClassifier(os.path.join(d, n)) for n in
                      ("haarcascade_frontalface_alt2.xml", "haarcascade_frontalface_default.xml")],
                     cv2.CascadeClassifier(os.path.join(d, "haarcascade_profileface.xml")))
    frontais, perfil = _CASCATAS
    esc = min(1.0, 900 / max(img.size))
    pq = img.resize((max(1, int(img.width * esc)), max(1, int(img.height * esc))))
    fundo = Image.new("RGBA", pq.size, (128, 128, 128, 255))
    fundo.alpha_composite(pq)
    cinza = cv2.equalizeHist(np.array(fundo.convert("L")))
    alfa = np.array(pq.getchannel("A"))
    w = cinza.shape[1]
    minimo = (max(28, int(900 * 0.06 * min(1.0, w / 900))),) * 2
    achados = []
    for d in frontais:
        achados = [tuple(a) for a in d.detectMultiScale(cinza, 1.08, 6, minSize=minimo)]
        if achados:
            break
    if not achados:
        for espelho in (False, True):
            im = cv2.flip(cinza, 1) if espelho else cinza
            for (x, y, fw, fh) in perfil.detectMultiScale(im, 1.08, 6, minSize=minimo):
                achados.append((w - x - fw if espelho else x, y, fw, fh))
    res = []
    h = cinza.shape[0]
    maior = max([a[2] for a in achados], default=0)
    for (x, y, fw, fh) in achados:
        if alfa[y:y + fh, x:x + fw].mean() < 150:  # rosto de verdade é opaco (não é textura/desenho vazado)
            continue
        if fw < maior * 0.55 or y + fh / 2 > h * 0.5:  # mão/microfone/estampa: menor e mais embaixo
            continue
        res.append((ox + x / esc, oy + y / esc, ox + (x + fw) / esc, oy + (y + fh) / esc))
    # tira repetidos (o mesmo rosto achado duas vezes)
    final = []
    for r in sorted(res, key=lambda r: -(r[2] - r[0])):
        if not any(_perto(r, f, 0) and abs((r[0] + r[2]) / 2 - (f[0] + f[2]) / 2) < (f[2] - f[0]) * 0.5 for f in final):
            final.append(r)
    return final


VETOR = {"shape", "solidcolorfill", "gradientfill", "patternfill"}


def _esticavel(B):
    """Pode esticar só para um lado sem ficar feio? Formas e degradês/sombras lisas sim;
    fotos, desenhos e letras não (ficariam deformados)."""
    if B.texto:
        return False
    if all(m.kind in VETOR for m in B.membros):
        return True
    im = B.img.copy()
    im.thumbnail((240, 240))
    a = np.asarray(im.convert("RGBa"), dtype=np.float32)
    lum = a[..., :3].mean(axis=2) + a[..., 3] * 0.5
    return float(np.abs(np.diff(lum, axis=1)).mean()) < 2.5


def analisar(psd):
    """Desmonta a arte em peças com papel definido."""
    W, H = psd.width, psd.height
    lista = _folhas(psd, W, H)
    blocos = []
    for z, (membros, caixa, _s) in enumerate(lista):
        B = Bloco(membros, z)
        # a peça inteira, mesmo o que passa da borda (fotos costumam continuar fora da arte)
        vp = (max(-W, int(caixa[0]) - 4), max(-H, int(caixa[1]) - 4), min(2 * W, int(caixa[2]) + 4), min(2 * H, int(caixa[3]) + 4))
        if vp[2] - vp[0] < 2 or vp[3] - vp[1] < 2:
            continue
        B.img, B.box = _render(psd, membros, vp)
        if B.img is None:
            continue
        vb = (max(0, B.box[0]), max(0, B.box[1]), min(W, B.box[2]), min(H, B.box[3]))
        if vb[2] - vb[0] < 1 or vb[3] - vb[1] < 1:
            continue
        B.vb = vb
        blocos.append(B)
    # rostos: peças sem texto, de bom tamanho
    for B in blocos:
        B.esticavel = _esticavel(B)
        if not B.texto and B.h >= H * 0.18 and B.w >= W * 0.15:
            fs = _rostos(B.img, B.box[0], B.box[1])
            # rosto do preletor: grande o bastante e dentro da parte visível da arte
            B.rostos = [f for f in fs if f[2] - f[0] >= W * 0.06 and 0 <= (f[1] + f[3]) / 2 <= H and 0 <= (f[0] + f[2]) / 2 <= W]
    classificar(blocos, W, H)
    return blocos


def classificar(blocos, W, H):
    pessoas = [B for B in blocos if B.rostos]
    for B in pessoas:
        B.papel = "pessoa"
    z_pessoa = min([B.z for B in pessoas], default=10 ** 6)
    P = _uniao([B.vb for B in pessoas]) if pessoas else None
    rostos = [f for B in pessoas for f in B.rostos]
    for B in blocos:
        if B.papel:
            continue
        cheio = B.w >= W * 0.97 and B.h >= H * 0.97
        if cheio and not B.texto and B.z < z_pessoa:
            B.papel = "fundo"
        elif B.w >= W * 0.9 and B.h <= H * 0.1 and (not B.texto or B.box[0] < -2 or B.box[2] > W + 2):
            B.papel = "faixa"  # tarja de lado a lado, ou letreiro que passa da borda
    faixas = [B for B in blocos if B.papel == "faixa"]
    for B in blocos:
        if B.papel:
            continue
        # dentro de uma faixa (data/endereço/logo no rodapé colorido)
        dono = None
        for F in faixas:
            if F.z < B.z and F.vb[0] - 4 <= B.cx <= F.vb[2] + 4 and F.vb[1] - 4 <= B.cy <= F.vb[3] + 4 \
                    and B.h <= F.h * 1.4:
                dono = F
        if dono:
            B.papel, B.faixa = "na_faixa", dono
            continue
        toca_borda = B.vb[0] <= 2 or B.vb[1] <= 2 or B.vb[2] >= W - 2 or B.vb[3] >= H - 2
        grande = B.w * B.h >= W * H * 0.15 or B.w >= W * 0.9 or B.h >= H * 0.6
        dentro_P = P and P[0] <= B.cx <= P[2] and P[1] <= B.cy <= P[3]
        if not B.texto and (grande or toca_borda):
            B.papel = "decor" if dentro_P else "decor_fundo"
            continue
        # nome do preletor: texto pequeno ao lado de um rosto (na altura da parte de cima da foto)
        if P and B.h <= H * 0.035 and B.w <= W * 0.4 and _perto(B.vb, P, 0) \
                and B.cy <= P[1] + (P[3] - P[1]) * 0.65 and rostos:
            B.papel = "nome"
            continue
        B.papel = "texto"


# ----------------------------------------------------------------------------- montagem


def _alinh(b, W):
    cx = (b[0] + b[2]) / 2
    if abs(cx - W / 2) <= W * 0.08:
        return "c"
    if cx < W / 2 and b[0] <= W * 0.25:
        return "e"
    if cx > W / 2 and b[2] >= W * 0.75:
        return "d"
    return "p"


class Peca:
    def __init__(self, B, x0, y0, x1, y1, img=None, z=None, nome=None):
        self.B, self.img = B, (img if img is not None else B.img)
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1
        self.z = B.z if z is None else z
        self.nome = nome or B.nome
        self.fade = set()

    def mover(self, dx, dy):
        self.x0 += dx
        self.x1 += dx
        self.y0 += dy
        self.y1 += dy

    @property
    def w(self):
        return self.x1 - self.x0

    @property
    def h(self):
        return self.y1 - self.y0


def _uniforme(B, s, ox, oy):
    """Peça com a caixa inteira (box) levada por x' = ox + x*s, y' = oy + y*s."""
    b = B.box
    return Peca(B, ox + b[0] * s, oy + b[1] * s, ox + b[2] * s, oy + b[3] * s)


def _com_ancora(B, s, Wt, Ht, W, H, vertical):
    """Texto/logo com escala s preso ao lado em que estava (vertical: 'topo' ou 'base')."""
    b = B.box
    a = _alinh(B.vb, W)
    w, h = (b[2] - b[0]) * s, (b[3] - b[1]) * s
    if a == "c":
        x0 = Wt / 2 + (b[0] - W / 2) * s
    elif a == "e":
        x0 = b[0] * s
    elif a == "d":
        x0 = Wt - (W - b[2]) * s
        x0 -= w
    else:
        x0 = (B.cx) * Wt / W - (B.cx - b[0]) * s
    if vertical == "topo":
        y0 = b[1] * s
    else:
        y0 = Ht - (H - b[3]) * s - h
    return Peca(B, x0, y0, x0 + w, y0 + h)


def _bordas_duras(img):
    """Lados da foto que terminam num corte reto (borda da foto original)."""
    a = np.array(img.getchannel("A"))
    h, w = a.shape
    res = set()
    if w > 4 and h > 4:
        if (a[:, :2] > 200).any(axis=1).mean() > 0.12:
            res.add("e")
        if (a[:, -2:] > 200).any(axis=1).mean() > 0.12:
            res.add("d")
        if (a[-2:, :] > 200).any(axis=0).mean() > 0.12:
            res.add("b")
        if (a[:2, :] > 200).any(axis=0).mean() > 0.12:
            res.add("t")
    return res


def _esmaecer(img, lados, frac=0.12):
    a = np.array(img.getchannel("A")).astype(np.float32)
    h, w = a.shape
    if "e" in lados or "d" in lados:
        n = max(8, int(w * frac))
        r = np.linspace(0, 1, n, dtype=np.float32)
        if "e" in lados:
            a[:, :n] *= r[None, :]
        if "d" in lados:
            a[:, -n:] *= r[::-1][None, :]
    if "b" in lados or "t" in lados:
        n = max(8, int(h * frac * 0.8))
        r = np.linspace(0, 1, n, dtype=np.float32)
        if "b" in lados:
            a[-n:, :] *= r[::-1][:, None]
        if "t" in lados:
            a[:n, :] *= r[:, None]
    out = img.copy()
    out.putalpha(Image.fromarray(a.clip(0, 255).astype(np.uint8)))
    return out


def _letreiro(B, sx_alvo, s, Wt, extras):
    """Faixa com letreiro repetido: devolve [(img, x0, y0, x1, y1, nome)] com o texto redesenhado
    com mais repetições, ou None para esticar a faixa normalmente."""
    tipos = [m for m in B.membros if m.kind == "type" and (m.bbox[2] - m.bbox[0]) >= B.w * 0.85]
    if not tipos or sx_alvo <= s * 1.02:
        return None
    try:
        import motor
        L = tipos[0]
        t = " ".join(L.text.split())
        sep = " " if t.endswith(("-", "•", "·", "|", "/")) else " - "
        largura_precisa = Wt / s + (L.bbox[2] - L.bbox[0])
        valor, img = t, None
        for _ in range(12):
            img, ex, ey, _p = motor.desenhar_texto(L, valor, extras)
            if img.width >= largura_precisa:
                break
            valor = valor + sep + t
        return L, img, ex, ey
    except Exception:
        return None


def montar(blocos, W, H, Wt, Ht, extras=(), psd=None):
    """Monta as peças no tamanho novo. Devolve lista de Peca (em ordem de camada)."""
    deitado = Wt / Ht > 1.15
    area = math.sqrt(Wt * Ht / (W * H))
    pecas = []
    pessoas = [B for B in blocos if B.papel == "pessoa"]
    rostos = [f for B in pessoas for f in B.rostos]
    faixas = [B for B in blocos if B.papel == "faixa"]
    textos = [B for B in blocos if B.papel == "texto"]

    # ---- fundo: cobre a tela
    sbg = max(Wt / W, Ht / H)
    obx, oby = Wt / 2 - W / 2 * sbg, Ht / 2 - H / 2 * sbg
    for B in blocos:
        if B.papel in ("fundo", "decor_fundo"):
            pecas.append(_uniforme(B, sbg, obx, oby))

    # ---- faixas (rodapé/topo de lado a lado)
    s_f = area if not deitado else min(1.0, Ht / H * 1.3)
    s_f = min(s_f, Wt / W)
    lim_baixo, lim_cima = Ht, 0.0  # área livre entre as faixas
    for F in faixas:
        b = F.box
        sx = Wt / W
        h = (b[3] - b[1]) * s_f
        embaixo = F.cy > H / 2
        y0 = Ht - (H - b[3]) * s_f - h if embaixo else b[1] * s_f
        x0 = b[0] * sx
        let = _letreiro(F, sx, s_f, Wt, extras)
        if let and psd is not None:
            L, timg, ex, ey = let
            resto = [m for m in F.membros if m is not L]
            img_b, box_b = _render(psd, resto, (0, 0, W, H)) if resto else (None, None)
            if img_b is not None:
                pf = Peca(F, box_b[0] * sx, y0 + (box_b[1] - b[1]) * s_f, box_b[2] * sx, y0 + (box_b[3] - b[1]) * s_f, img=img_b)
                pecas.append(pf)
            tw, th = timg.width * s_f, timg.height * s_f
            tx0 = Wt / 2 + (L.bbox[0] - W / 2) * s_f  # começa onde começava (centralizado na tela nova)
            tx0 = min(tx0, 0)
            ty0 = y0 + (ey - b[1]) * s_f
            pecas.append(Peca(F, tx0, ty0, tx0 + tw, ty0 + th, img=timg, z=F.z + 0.5, nome=L.name))
        else:
            pecas.append(Peca(F, x0, y0, x0 + (b[2] - b[0]) * sx, y0 + h))
        if embaixo:
            lim_baixo = min(lim_baixo, y0)
        else:
            lim_cima = max(lim_cima, y0 + h)
        for B in blocos:
            if B.papel == "na_faixa" and B.faixa is F:
                p = _com_ancora(B, s_f, Wt, Ht, W, H, "base" if embaixo else "topo")
                pecas.append(p)

    if not deitado:
        _em_pe(blocos, pessoas, rostos, textos, W, H, Wt, Ht, area, lim_cima, lim_baixo, pecas)
    else:
        _deitado(blocos, pessoas, rostos, textos, W, H, Wt, Ht, lim_cima, lim_baixo, pecas)

    # ---- fotos: borda reta de recorte que ficaria aparecendo some num degradê
    for p in pecas:
        if p.B.papel != "pessoa":
            continue
        duras = _bordas_duras(p.img)
        lados = set()
        if "e" in duras and p.x0 > 1:
            lados.add("e")
        if "d" in duras and p.x1 < Wt - 1:
            lados.add("d")
        if "b" in duras and p.y1 < Ht - 1:
            lados.add("b")
        if lados:
            p.fade = lados
    # ---- nada importante fora da tela
    for p in pecas:
        if p.B.papel in ("texto", "nome", "na_faixa"):
            dx = (-p.x0 if p.x0 < 0 else 0) + (Wt - p.x1 if p.x1 > Wt else 0)
            dy = (-p.y0 if p.y0 < 0 else 0) + (Ht - p.y1 if p.y1 > Ht else 0)
            p.mover(dx, dy)
    _nomes_livres(pecas, Wt, Ht)
    pecas.sort(key=lambda p: p.z)
    return pecas


def _sobre(a, b, folga=0):
    return a[0] < b[2] + folga and b[0] < a[2] + folga and a[1] < b[3] + folga and b[1] < a[3] + folga


def rostos_na_tela(pecas):
    res = []
    for p in pecas:
        if p.B.papel == "pessoa":
            b = p.B.box
            fx, fy = p.w / max(1, b[2] - b[0]), p.h / max(1, b[3] - b[1])
            for f in p.B.rostos:
                res.append((p.x0 + (f[0] - b[0]) * fx, p.y0 + (f[1] - b[1]) * fy,
                            p.x0 + (f[2] - b[0]) * fx, p.y0 + (f[3] - b[1]) * fy))
    return res


def _nomes_livres(pecas, Wt, Ht):
    """Nome do preletor nunca em cima de texto nem de rosto: sobe ou desce o mínimo necessário."""
    rostos = rostos_na_tela(pecas)
    outros_todos = [p for p in pecas if p.B.papel in ("texto", "na_faixa")]
    nomes = [p for p in pecas if p.B.papel == "nome"]
    g = Ht * 0.012
    H0 = max(q.B.vb[3] for q in pecas) or 1  # altura da arte original

    z_pessoas = min([p.z for p in pecas if p.B.papel == "pessoa"], default=0)
    for n in nomes:
        # enfeites por cima das fotos (painel, faixa) que não ficavam atrás deste nome no original
        novos = [p for p in pecas if p.B.papel == "decor" and p.z > z_pessoas and not _sobre(p.B.vb, n.B.vb)]

        def livre(nb, novos=novos):
            return (nb[0] >= 0 and nb[2] <= Wt and nb[1] >= 0 and nb[3] <= Ht
                    and not any(_sobre(nb, r, g * 0.5) for r in rostos)
                    and not any(_sobre(nb, (q.x0, q.y0, q.x1, q.y1), g * 0.5) for q in outros_todos)
                    and not any(_sobre(nb, (q.x0, q.y0, q.x1, q.y1)) for q in novos))

        cx = (n.x0, n.y0, n.x1, n.y1)
        # o que já encostava no original (como o designer fez) não conta como problema
        outros = [q for q in outros_todos if not _sobre(n.B.vb, q.B.vb, H0 * 0.006)]
        if not any(_sobre(cx, (q.x0, q.y0, q.x1, q.y1), g * 0.5) for q in outros) \
                and not any(_sobre(cx, (q.x0, q.y0, q.x1, q.y1)) for q in novos) \
                and not any(_sobre(cx, r) for r in rostos):
            continue  # está bem onde está
        cands, r = [], None
        for o in outros + novos:  # sobe ou desce o mínimo
            if _sobre(cx, (o.x0, o.y0, o.x1, o.y1), g * 0.5):
                cands += [(0, o.y0 - g - n.y1), (0, o.y1 + g - n.y0)]
        if rostos:  # ou fica ao lado do rosto dele, na altura do queixo
            ncx, ncy = (n.x0 + n.x1) / 2, (n.y0 + n.y1) / 2
            r = min(rostos, key=lambda r: ((r[0] + r[2]) / 2 - ncx) ** 2 + ((r[1] + r[3]) / 2 - ncy) ** 2)
            for y1 in (r[3], (r[1] + r[3]) / 2 + n.h / 2, r[3] + n.h + g):
                for x0 in (r[2] + g, r[0] - g - n.w):
                    cands.append((x0 - n.x0, y1 - n.y1))
        ok = [(dx, dy) for dx, dy in cands if livre((n.x0 + dx, n.y0 + dy, n.x1 + dx, n.y1 + dy))]
        if ok:
            if r is not None:  # o mais perto do rosto do preletor
                rc = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
                dx, dy = min(ok, key=lambda d: math.hypot((n.x0 + n.x1) / 2 + d[0] - rc[0], (n.y0 + n.y1) / 2 + d[1] - rc[1]))
            else:
                dx, dy = min(ok, key=lambda d: math.hypot(*d))
            n.mover(dx, dy)
    # e não fica em cima de rosto
    for n in nomes:
        for r in rostos:
            if _sobre((n.x0, n.y0, n.x1, n.y1), r):
                dx = (r[0] - g - n.x1) if (n.x0 + n.x1) / 2 < (r[0] + r[2]) / 2 else (r[2] + g - n.x0)
                n.mover(dx, 0)


def _transf_pessoas(pessoas, s, ox, oy):
    return [_uniforme(B, s, ox, oy) for B in pessoas]


def _decor_junto(blocos, W, H, Wt, Ht, s, ox, oy, pecas, em_pe=0.0):
    """Decoração em volta dos preletores e os nomes: vão junto com as fotos."""
    for B in blocos:
        if B.papel == "nome":
            pecas.append(_uniforme(B, s, ox, oy))
        elif B.papel == "decor":
            p = _uniforme(B, s, ox, oy)
            b, vb = B.box, B.vb
            if em_pe and B.esticavel and B.w >= W * 0.9 and vb[3] >= H - 2 and B.h <= H * 0.85:
                # sombra/degradê do pé da arte: fica embaixo, atrás dos textos de baixo (como no original)
                se = em_pe
                hh = (b[3] - b[1]) * se
                p = Peca(B, 0, Ht - (H - b[3]) * se - hh, Wt, Ht - (H - b[3]) * se)
                p.x0, p.x1 = Wt / 2 + (b[0] - W / 2) * max(se, Wt / W), Wt / 2 + (b[2] - W / 2) * max(se, Wt / W)
                pecas.append(p)
                continue
            if B.w >= W * 0.9 and B.esticavel:  # de lado a lado: estica para cobrir a largura
                cx = Wt / 2 + ((vb[0] + vb[2]) / 2 - W / 2) * max(s, Wt / W)
                frac = ((vb[0] + vb[2]) / 2 - b[0]) / max(1, b[2] - b[0])
                larg = (b[2] - b[0]) * max(s, Wt / W)
                p.x0, p.x1 = cx - frac * larg, cx - frac * larg + larg
            elif B.w >= W * 0.9:
                # desenho de lado a lado que não pode esticar: mantém a proporção e some nas pontas
                if p.x0 > 0:
                    p.fade.add("e")
                if p.x1 < Wt:
                    p.fade.add("d")
            # o que encostava numa borda continua encostado (sem buraco)
            if vb[3] >= H - 2:
                fundo_y = oy + vb[3] * s
                if fundo_y < Ht:
                    alt_vis = fundo_y - (oy + vb[1] * s)
                    if B.h >= H * 0.5 or Ht - fundo_y < alt_vis * 0.5:
                        p.y1 += Ht - fundo_y
                    else:
                        p.mover(0, Ht - fundo_y)
            if vb[1] <= 2:
                topo_y = oy + vb[1] * s
                if topo_y > 0:
                    p.y0 -= topo_y
            if B.w < W * 0.9:
                if vb[0] <= 2 and ox + vb[0] * s > 0:
                    p.mover(-(ox + vb[0] * s), 0)
                elif vb[2] >= W - 2 and ox + vb[2] * s < Wt:
                    p.mover(Wt - (ox + vb[2] * s), 0)
            pecas.append(p)


def _em_pe(blocos, pessoas, rostos, textos, W, H, Wt, Ht, area, lim_cima, lim_baixo, pecas):
    s = min(Wt / W, max(Ht / H, area))
    ref_y = (sum((f[1] + f[3]) / 2 for f in rostos) / len(rostos)) if rostos else H / 2
    topo, base = [], []
    for B in textos:
        (topo if B.cy < ref_y else base).append(B)
    pt = [(_com_ancora(B, s, Wt, Ht, W, H, "topo"), B) for B in topo]
    pb = [(_com_ancora(B, s, Wt, Ht, W, H, "base"), B) for B in base]
    # o que fica embaixo não pode subir por cima do que fica em cima: se faltar espaço, encolhe junto
    if pt and pb:
        fim_topo = max(p.y1 for p, _ in pt)
        ini_base = min(p.y0 for p, _ in pb)
        orig_gap = min(B.vb[1] for B in base) - max(B.vb[3] for B in topo)
        if orig_gap > 0 and ini_base - fim_topo < orig_gap * s * 0.25:
            f = max(0.6, (ini_base - fim_topo + orig_gap * s) / (orig_gap * s * 2))
            pt = [(_com_ancora(B, s * f, Wt, Ht, W, H, "topo"), B) for B in topo]
            pb = [(_com_ancora(B, s * f, Wt, Ht, W, H, "base"), B) for B in base]
    # nada de texto atrás da faixa de rodapé
    for p, B in pb:
        if p.y1 > lim_baixo and B.vb[3] <= min([F.vb[1] for F in blocos if F.papel == "faixa"] + [H]) + 2:
            p.mover(0, lim_baixo - p.y1 - 2)
    pecas.extend(p for p, _ in pt + pb)
    if not pessoas:
        for B in blocos:
            if B.papel in ("decor", "nome"):
                pecas.append(_uniforme(B, s, Wt / 2 - W / 2 * s, Ht / 2 - H / 2 * s))
        return
    P = _uniao([B.vb for B in pessoas])
    D = _uniao([B.box for B in pessoas])  # a foto inteira (inclui o que ficava fora da arte)
    topo_P = P[1]
    y_topo = topo_P * s  # cabeça mantém a distância do texto de cima
    if pt:
        orig = topo_P - max(B.vb[3] for _, B in pt)
        y_topo = max(p.y1 for p, _ in pt) + orig * s
    sp_min, sp_max = 0.0, 1.15
    # cobrir até embaixo
    if P[3] >= H - 2 and D[3] > topo_P:
        sp_min = max(sp_min, (Ht - y_topo) / (D[3] - topo_P))
    # cobrir as laterais que encostavam na borda
    if P[0] <= 2 and D[0] < W / 2:
        sp_min = max(sp_min, (Wt / 2) / (W / 2 - D[0]))
    if P[2] >= W - 2 and D[2] > W / 2:
        sp_min = max(sp_min, (Wt / 2) / (D[2] - W / 2))
    # rosto livre: queixo acima do primeiro texto de baixo que fica na mesma coluna
    for f in rostos:
        for p, B in pb:
            if B.vb[0] < f[2] and B.vb[2] > f[0] and B.vb[1] > f[1]:
                lim = (p.y0 - Ht * 0.012 - y_topo) / max(1, f[3] - topo_P)
                sp_max = min(sp_max, lim)
        sp_max = min(sp_max, (lim_baixo - Ht * 0.02 - y_topo) / max(1, f[3] - topo_P))
    sp = max(s, sp_min)
    sp = min(sp, sp_max) if sp_max > 0.2 else sp
    ox = Wt / 2 - (W / 2) * sp
    oy = y_topo - topo_P * sp
    pecas.extend(_transf_pessoas(pessoas, sp, ox, oy))
    _decor_junto(blocos, W, H, Wt, Ht, sp, ox, oy, pecas, em_pe=s)


def _deitado(blocos, pessoas, rostos, textos, W, H, Wt, Ht, lim_cima, lim_baixo, pecas):
    mx, my = Wt * 0.06, Ht * 0.08
    lado_pessoas = "d"
    if pessoas:
        P = _uniao([B.vb for B in pessoas])
        fx = sum((f[0] + f[2]) / 2 for f in rostos) / len(rostos)
        lado_pessoas = "e" if fx < W * 0.42 else "d"
        topo_P = P[1]
        # preletores ocupam a altura: cabeça perto do topo, corpo até embaixo
        m_topo = Ht * 0.07
        sp = (Ht - m_topo) / max(1, H - topo_P)
        larg_rostos = max(f[2] for f in rostos) - min(f[0] for f in rostos)
        sp = min(sp, Wt * 0.42 / max(1, P[2] - P[0]), 1.15)
        sp = max(sp, Ht * 0.5 / max(1, H - topo_P))
        cxr = (max(f[2] for f in rostos) + min(f[0] for f in rostos)) / 2
        alvo = Wt * (0.71 if lado_pessoas == "d" else 0.29)
        ox = alvo - cxr * sp
        oy = m_topo - topo_P * sp
        # foto que encostava na borda do lado de fora continua encostada (sem borda aparecendo)
        D = _uniao([B.box for B in pessoas])
        if lado_pessoas == "d" and P[2] >= W - 2 and ox + D[2] * sp < Wt:
            ox += min(Wt - (ox + D[2] * sp), Wt * 0.08)
        if lado_pessoas == "e" and P[0] <= 2 and ox + D[0] * sp > 0:
            ox -= min(ox + D[0] * sp, Wt * 0.08)
        pecas.extend(_transf_pessoas(pessoas, sp, ox, oy))
        _decor_junto(blocos, W, H, Wt, Ht, sp, ox, oy, pecas)
        borda_rostos = (min(f[0] for f in rostos) * sp + ox) if lado_pessoas == "d" else (max(f[2] for f in rostos) * sp + ox)
        del larg_rostos
    else:
        for B in blocos:
            if B.papel in ("decor", "nome"):
                s0 = max(Wt / W, Ht / H)
                pecas.append(_uniforme(B, s0, Wt / 2 - W / 2 * s0, Ht / 2 - H / 2 * s0))
    if not textos:
        return
    # coluna de textos do outro lado
    if pessoas:
        if lado_pessoas == "d":
            c0, c1 = mx, min(Wt * 0.54, borda_rostos - Wt * 0.03)
        else:
            c0, c1 = max(Wt * 0.46, borda_rostos + Wt * 0.03), Wt - mx
    else:
        c0, c1 = mx, Wt - mx
    if c1 - c0 < Wt * 0.3:
        c0, c1 = (mx, Wt * 0.45) if lado_pessoas == "d" else (Wt * 0.55, Wt - mx)
    y_ini, y_fim = max(my, lim_cima + my * 0.5), min(Ht - my, lim_baixo - my * 0.5)
    # cantinhos (textos miúdos nos cantos da arte) ficam nos cantos
    cantos, coluna = [], []
    for B in textos:
        perto_topo, perto_base = B.vb[1] <= H * 0.07, B.vb[3] >= H * 0.93
        perto_lado = B.vb[0] <= W * 0.12 or B.vb[2] >= W * 0.88
        if (perto_topo or perto_base) and perto_lado and B.w <= W * 0.45 and _alinh(B.vb, W) != "c":
            cantos.append(B)
        else:
            coluna.append(B)
    s_c = min(1.0, Ht / H * 1.3)
    for B in cantos:
        p = _com_ancora(B, s_c, Wt, Ht, W, H, "topo" if B.cy < H / 2 else "base")
        pecas.append(p)
        if B.cy < H / 2:
            y_ini = max(y_ini, p.y1 + my * 0.3)
    # linhas: textos lado a lado (mesma altura) andam juntos
    coluna.sort(key=lambda B: B.vb[1])
    linhas = []
    for B in coluna:
        if linhas:
            u = _uniao([x.vb for x in linhas[-1]])
            sob = min(u[3], B.vb[3]) - max(u[1], B.vb[1])
            if sob > min(u[3] - u[1], B.h) * 0.3:
                linhas[-1].append(B)
                continue
        linhas.append([B])
    caixas = [_uniao([x.vb for x in ln]) for ln in linhas]
    # espaços: mantém os pequenos; os grandes (onde ficava a foto) viram um respiro padrão
    gaps = [0.0]
    for i in range(1, len(caixas)):
        g = caixas[i][1] - caixas[i - 1][3]
        gaps.append(min(g, H * 0.03) if g > 0 else g)
    alt = sum(c[3] - c[1] for c in caixas) + sum(gaps)
    larg = max(c[2] - c[0] for c in caixas)
    st = min(1.0, (c1 - c0) / max(1, larg), (y_fim - y_ini) / max(1, alt))
    al = [_alinh(c, W) for c in caixas]
    centro = al.count("c") >= len(al) / 2
    esq0 = min(c[0] for c in caixas)
    y = y_ini + ((y_fim - y_ini) - alt * st) / 2
    for ln, c, g in zip(linhas, caixas, gaps):
        y += g * st
        if centro:
            x_lin = (c0 + c1) / 2 - (c[2] - c[0]) * st / 2
        elif lado_pessoas == "e" and all(a == "d" for a in al):
            x_lin = c1 - (c[2] - c[0]) * st
        else:
            x_lin = c0 + (c[0] - esq0) * st
        for B in ln:
            b = B.box
            x0 = x_lin + (b[0] - c[0]) * st
            y0 = y + (b[1] - c[1]) * st
            pecas.append(Peca(B, x0, y0, x0 + (b[2] - b[0]) * st, y0 + (b[3] - b[1]) * st))
        y += (c[3] - c[1]) * st


# ----------------------------------------------------------------------------- saída


def desenhar(pecas, Wt, Ht):
    tela = Image.new("RGBA", (Wt, Ht), (0, 0, 0, 0))
    camadas = []
    for p in pecas:
        w, h = max(1, round(p.w)), max(1, round(p.h))
        x, y = round(p.x0), round(p.y0)
        img = p.img.resize((w, h), Image.LANCZOS) if (w, h) != p.img.size else p.img
        if p.fade:
            img = _esmaecer(img, p.fade)
        l, t = max(0, x), max(0, y)
        r, b = min(Wt, x + w), min(Ht, y + h)
        if r <= l or b <= t:
            continue
        parte = img.crop((l - x, t - y, r - x, b - y))
        if p.B.mescla:
            _mesclar(tela, parte, l, t, p.B.mescla)
        else:
            tela.alpha_composite(parte, (l, t))
        camadas.append((p.nome, parte, l, t, p.B.mescla))
    return tela, camadas


def reformatar(psd, Wt, Ht, extras=()):
    blocos = analisar(psd)
    return montar(blocos, psd.width, psd.height, Wt, Ht, extras, psd)


_ANALISE = {}  # a mesma arte em vários formatos: analisa uma vez só


def _analise(psd_path):
    st = os.stat(psd_path)
    chave = (os.path.abspath(psd_path), st.st_mtime, st.st_size)
    if chave not in _ANALISE:
        _ANALISE.clear()
        psd = PSDImage.open(psd_path)
        _ANALISE[chave] = (psd, analisar(psd))
    return _ANALISE[chave]


def recriar(psd_path, saidas):
    res = []
    psd, blocos = _analise(psd_path)
    extras = [os.path.join(os.path.dirname(psd_path), "fontes")]
    for S in saidas:
        try:
            Wt, Ht = int(S["w"]), int(S["h"])
            pecas = montar(blocos, psd.width, psd.height, Wt, Ht, extras, psd)
            tela, camadas = desenhar(pecas, Wt, Ht)
            novo = PSDImage.new("RGB", (Wt, Ht))
            for nome, img, l, t, mescla in camadas:
                camada = PixelLayer.frompil(img, novo, nome, t, l)
                if mescla:
                    try:
                        from psd_tools.constants import BlendMode
                        camada.blend_mode = BlendMode[mescla]
                    except Exception:
                        pass
            novo.save(S["psd"])
            tela.save(S["png"], "PNG", compress_level=6)
            if S.get("preview"):
                p = tela.convert("RGB")
                p.thumbnail((700, 700))
                p.save(S["preview"], "JPEG", quality=88)
            res.append({"nome": S["nome"], "ok": True, "unidades": len(camadas), "camadas": len(camadas)})
        except Exception as e:
            import traceback
            traceback.print_exc()
            res.append({"nome": S["nome"], "ok": False, "erro": str(e)})
    return {"ok": True, "resultados": res}
