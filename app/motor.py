"""Motor próprio do Replicador: lê e monta os PSDs SEM o Photoshop.

Usa o psd-tools para ler as camadas e juntar a arte, e o Pillow para escrever os textos novos com a
fonte, o tamanho, o espaçamento, a cor e o alinhamento que estão gravados em cada camada de texto.
Tem as mesmas funções que o antigo photoshop.py (inspect, render, cutout, reformat), então o resto
do app não precisa saber quem monta a arte.
"""
import glob
import os
import shutil
import threading

from PIL import Image, ImageDraw, ImageFont, ImageOps
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

Image.MAX_IMAGE_PIXELS = None


class MotorError(Exception):
    pass


PhotoshopError = MotorError  # nome antigo, para quem ainda importa assim

_lock = threading.Lock()

# ---------------------------------------------------------------- fontes
PASTAS_FONTES = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
                 os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts")]
_indices = {}


def _indexar(pasta):
    """{nome PostScript: (arquivo, índice)} das fontes de uma pasta (com cache)."""
    if pasta in _indices:
        return _indices[pasta]
    from fontTools.ttLib import TTCollection, TTFont
    idx = {}
    for f in glob.glob(os.path.join(pasta, "*")):
        if not f.lower().endswith((".ttf", ".otf", ".ttc", ".otc")):
            continue
        try:
            fs = TTCollection(f, lazy=True).fonts if f.lower().endswith(("ttc", "otc")) else [TTFont(f, lazy=True)]
            for i, t in enumerate(fs):
                n = t["name"].getDebugName(6)
                if n:
                    idx.setdefault(n, (f, i))
                    idx.setdefault(n.lower().replace(" ", ""), (f, i))
        except Exception:
            pass
    _indices[pasta] = idx
    return idx


def achar_fonte(nome, extras=()):
    """Arquivo da fonte pelo nome PostScript: primeiro nas pastas do template, depois no Windows."""
    for p in list(extras) + PASTAS_FONTES:
        if p and os.path.isdir(p):
            idx = _indexar(p)
            r = idx.get(nome) or idx.get(nome.lower().replace(" ", ""))
            if r:
                return r
    return None


def fontes_do_psd(psd):
    nomes = set()
    for L in psd.descendants():
        if L.kind == "type":
            try:
                for f in L.resource_dict["FontSet"]:
                    n = str(f["Name"]).strip("'")
                    if n and n not in ("AdobeInvisFont",):
                        nomes.add(n)
            except Exception:
                pass
    return sorted(nomes)


def guardar_fontes(psd_path, pasta_fontes):
    """Copia para a pasta do template as fontes que o PSD usa (para funcionar em qualquer PC).
    Devolve a lista das que não foram encontradas neste computador."""
    psd = PSDImage.open(psd_path)
    faltando = []
    os.makedirs(pasta_fontes, exist_ok=True)
    for n in fontes_do_psd(psd):
        if n == "MyriadPro-Regular":  # fonte interna do Photoshop para texto vazio
            continue
        r = achar_fonte(n, [pasta_fontes])
        if not r:
            faltando.append(n)
            continue
        if os.path.dirname(r[0]) != pasta_fontes:
            try:
                shutil.copy2(r[0], os.path.join(pasta_fontes, os.path.basename(r[0])))
            except OSError:
                pass
    _indices.pop(pasta_fontes, None)
    return faltando


# ---------------------------------------------------------------- textos
def _f(v, padrao=0.0):
    try:
        return float(v)
    except Exception:
        return padrao


def _b(v):
    return str(v).strip().lower() in ("true", "1")


def estilo_texto(L):
    """Lê da camada de texto tudo o que é preciso para redesenhá-la."""
    e, rd = L.engine_dict, L.resource_dict
    fontset = [str(f["Name"]).strip("'") for f in rd["FontSet"]]
    base = {}
    try:
        base.update(rd["StyleSheetSet"][0]["StyleSheetData"])
    except Exception:
        pass
    runs = []
    for r, n in zip(e["StyleRun"]["RunArray"], e["StyleRun"]["RunLengthArray"]):
        d = dict(base)
        d.update(r["StyleSheet"]["StyleSheetData"])
        runs.append((int(n), d))
    pbase = {}
    try:
        pbase.update(rd["ParagraphSheetSet"][0]["Properties"])
    except Exception:
        pass
    pruns = []
    for r, n in zip(e["ParagraphRun"]["RunArray"], e["ParagraphRun"]["RunLengthArray"]):
        d = dict(pbase)
        d.update(r["ParagraphSheet"]["Properties"])
        pruns.append((int(n), d))
    xx, xy, yx, yy, tx, ty = [float(v) for v in L.transform]
    caixa = None
    try:
        sh = e["Rendered"]["Shapes"]["Children"][0]
        if int(sh["ShapeType"]) == 1:
            bb = sh["Cookie"]["Photoshop"]["BoxBounds"]
            caixa = [float(v) for v in bb]
    except Exception:
        pass
    texto = L.text.replace("\r\n", "\r")
    # estilo de cada linha do texto original = estilo do 1º caractere da linha
    linhas, pos = [], 0
    for ln in texto.split("\r"):
        linhas.append((_no_indice(runs, pos), _no_indice(pruns, pos)))
        pos += len(ln) + 1
    return {"fontset": fontset, "linhas": linhas, "escala": (xx, yy), "origem": (tx, ty),
            "caixa": caixa, "girado": abs(xy) > 1e-3 or abs(yx) > 1e-3}


def _no_indice(runs, pos):
    acc = 0
    for n, d in runs:
        if pos < acc + n:
            return d
        acc += n
    return runs[-1][1] if runs else {}


class _Linha:
    def __init__(self, st, par, info, extras):
        nome = info["fontset"][int(_f(st.get("Font", 0)))] if info["fontset"] else ""
        xx, yy = info["escala"]
        self.tam = max(1.0, _f(st.get("FontSize", 12), 12) * yy)
        self.fonte_nome = nome
        arq = achar_fonte(nome, extras)
        if not arq:
            raise MotorError("Fonte “%s” não está instalada neste computador." % nome)
        self.fonte = ImageFont.truetype(arq[0], max(1, round(self.tam)), index=arq[1])
        self.track = _f(st.get("Tracking", 0)) / 1000.0 * self.tam
        self.hscale = _f(st.get("HorizontalScale", 1), 1) or 1
        if _b(st.get("AutoLeading", True)):
            self.lead = self.tam * 1.2
        else:
            self.lead = _f(st.get("Leading", 0)) * yy or self.tam * 1.2
        cor = (0, 0, 0)
        try:
            v = st["FillColor"]["Values"]
            cor = tuple(max(0, min(255, round(float(c) * 255))) for c in list(v)[1:4])
        except Exception:
            pass
        self.cor = cor
        self.caps = int(_f(st.get("FontCaps", 0)))
        self.just = int(_f(par.get("Justification", 0)))

    def prep(self, s):
        return s.upper() if self.caps == 2 else s

    def largura(self, s):
        f, larg = self.fonte, 0.0
        for i, c in enumerate(s):
            prox = s[i + 1] if i + 1 < len(s) else ""
            larg += (f.getlength(c + prox) - f.getlength(prox) if prox else f.getlength(c)) + self.track
        return (larg - (self.track if s else 0)) * self.hscale


def desenhar_texto(L, valor=None, extras=(), max_largura=0):
    """Desenha o texto da camada (ou o valor novo). Devolve (imagem RGBA, esquerda, topo, % de escala)."""
    info = estilo_texto(L)
    texto = (L.text if valor is None else str(valor)).replace("\r\n", "\n").replace("\r", "\n")
    novas = texto.split("\n")
    estilos = info["linhas"]
    tx, ty = info["origem"]
    xx, yy = info["escala"]
    caixa = info["caixa"]
    linhas = []  # (texto, _Linha)
    for i, ln in enumerate(novas):
        st, par = estilos[min(i, len(estilos) - 1)]
        lf = _Linha(st, par, info, extras)
        ln = lf.prep(ln)
        if caixa:  # texto de parágrafo: quebra as palavras na largura da caixa
            larg_caixa = (caixa[2] - caixa[0]) * xx
            atual = ""
            for palavra in ln.split(" "):
                tenta = (atual + " " + palavra) if atual else palavra
                if atual and lf.largura(tenta) > larg_caixa:
                    linhas.append((atual, lf))
                    atual = palavra
                else:
                    atual = tenta
            linhas.append((atual, lf))
        else:
            linhas.append((ln, lf))
    # posições: na linha de base, como o Photoshop
    pos, y = [], ty
    if caixa:
        y = ty + caixa[1] * yy + linhas[0][1].fonte.getmetrics()[0]
    for n, (s, lf) in enumerate(linhas):
        if n:
            y += lf.lead
        w = lf.largura(s)
        if caixa:
            x0, x1 = tx + caixa[0] * xx, tx + caixa[2] * xx
            x = x0 if lf.just == 0 else (x1 - w if lf.just == 1 else (x0 + x1 - w) / 2)
        else:
            x = tx - (w / 2 if lf.just == 2 else w if lf.just == 1 else 0)
        pos.append((s, lf, x, y, w))
    asc = max(lf.fonte.getmetrics()[0] for _, lf in linhas) * 1.3
    desc = max(lf.fonte.getmetrics()[1] for _, lf in linhas) * 1.3 + 4
    l0 = min(p[2] for p in pos) - 20
    r0 = max(p[2] + p[4] for p in pos) + 20
    t0, b0 = pos[0][3] - asc, pos[-1][3] + desc
    W, H = max(1, int(r0 - l0) + 2), max(1, int(b0 - t0) + 2)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for s, lf, x, y, w in pos:
        camada = Image.new("RGBA", (W, H), (0, 0, 0, 0)) if lf.hscale != 1 else img
        d = ImageDraw.Draw(camada)
        cx = x - l0
        for i, c in enumerate(s):
            d.text((cx, y - t0), c, font=lf.fonte, fill=lf.cor + (255,), anchor="ls")
            prox = s[i + 1] if i + 1 < len(s) else ""
            cx += (lf.fonte.getlength(c + prox) - lf.fonte.getlength(prox) if prox else lf.fonte.getlength(c)) + lf.track
        if camada is not img:  # escala horizontal do caractere
            camada = camada.resize((int(W * lf.hscale), H), Image.LANCZOS)
            ox = int((x - l0) * (1 - lf.hscale))
            img.alpha_composite(camada.crop((0, 0, min(W, camada.width), H)), (max(0, ox), 0))
    bb = img.getchannel("A").getbbox()
    if not bb:
        return img.crop((0, 0, 1, 1)), int(l0), int(t0), 100.0
    img = img.crop(bb)
    esq, topo = l0 + bb[0], t0 + bb[1]
    pct = 100.0
    if max_largura and max_largura > 0 and img.width > max_largura and not caixa:
        s = max_largura / img.width
        just = linhas[0][1].just
        nw, nh = max(1, round(img.width * s)), max(1, round(img.height * s))
        cxm = esq + (0 if just == 0 else img.width if just == 1 else img.width / 2)
        cym = topo + img.height / 2
        img = img.resize((nw, nh), Image.LANCZOS)
        esq = cxm - (0 if just == 0 else nw if just == 1 else nw / 2)
        topo = cym - nh / 2
        pct = s * 100
    return img, esq, topo, pct


# ---------------------------------------------------------------- documento editável
class Obj:
    """Um elemento que o motor desenha por conta própria (texto novo ou foto nova)."""

    def __init__(self, img, x, y, s=1.0, efeitos=True):
        self.src = img
        self.x, self.y, self.s = float(x), float(y), float(s)
        self.ab = img.getchannel("A").getbbox() or (0, 0, 1, 1)
        self.efeitos = efeitos
        self.mascara = None

    def bounds(self):
        l, t, r, b = self.ab
        return [self.x + l * self.s, self.y + t * self.s, self.x + r * self.s, self.y + b * self.s]

    def translate(self, dx, dy):
        self.x += dx
        self.y += dy

    def resize(self, f, ancora="meio"):
        b = self.bounds()
        ax = {"esq": b[0], "dir": b[2]}.get(ancora.split("-")[-1], (b[0] + b[2]) / 2)
        ay = {"topo": b[1], "base": b[3]}.get(ancora.split("-")[0], (b[1] + b[3]) / 2)
        self.x = ax - (ax - self.x) * f
        self.y = ay - (ay - self.y) * f
        self.s *= f

    def raster(self):
        img = self.src
        if abs(self.s - 1) > 1e-3:
            img = img.resize((max(1, round(img.width * self.s)), max(1, round(img.height * self.s))), Image.LANCZOS)
        return img, round(self.x), round(self.y)


# blocos que guardam efeitos/opções da camada (sombra, sobreposição de cor, opacidade do preenchimento...)
_BLOCOS_COPIAR = ("OBJECT_BASED_EFFECTS_LAYER_INFO", "OBJECT_BASED_EFFECTS_LAYER_INFO_V0",
                  "OBJECT_BASED_EFFECTS_LAYER_INFO_V1", "EFFECTS_LAYER", "BLEND_FILL_OPACITY",
                  "BLEND_CLIPPING_ELEMENTS", "BLEND_INTERIOR_ELEMENTS", "KNOCKOUT_SETTING")


class Doc:
    def __init__(self, path):
        self.path = path
        self.psd = PSDImage.open(path)
        self.W, self.H = self.psd.width, self.psd.height
        self.byId = {L.layer_id: L for L in self.psd.descendants()}
        self.obj = {}
        self.ocultos = set()
        self._bcache = {}
        pasta = os.path.dirname(path)
        self.extras = [os.path.join(pasta, "fontes")]

    def layer(self, i):
        return self.byId.get(int(i))

    def visivel(self, i):
        L = self.layer(i)
        if not L or int(i) in self.ocultos:
            return False
        return L.is_visible()

    def bounds(self, i):
        i = int(i)
        if i in self.obj:
            return self.obj[i].bounds()
        if i not in self._bcache:
            L = self.byId[i]
            b = list(L.bbox)
            if L.kind not in ("type", "shape", "group"):
                try:  # parte visível (com máscara), como o Photoshop mede
                    im = L.composite()
                    if im is not None:
                        ab = im.getchannel("A").getbbox() if im.mode == "RGBA" else None
                        if ab:
                            b = [L.bbox[0] + ab[0], L.bbox[1] + ab[1], L.bbox[0] + ab[2], L.bbox[1] + ab[3]]
                except Exception:
                    pass
            self._bcache[i] = b
        return list(self._bcache[i])

    def objeto(self, i):
        """O elemento editável da camada (cria a partir dos pixels dela se ainda não existir)."""
        i = int(i)
        if i not in self.obj:
            L = self.byId[i]
            im = L.composite()
            self.obj[i] = Obj(im.convert("RGBA"), L.bbox[0], L.bbox[1], efeitos=False)
        return self.obj[i]

    def ocultar(self, i):
        self.ocultos.add(int(i))

    # --- preencher
    def texto(self, i, valor, max_largura=0):
        L = self.byId[int(i)]
        img, x, y, pct = desenhar_texto(L, valor, self.extras, max_largura)
        self.obj[int(i)] = Obj(img, x, y)
        return pct

    def foto(self, i, caminho, modo="cover", manter_mascara=False):
        L = self.byId[int(i)]
        b0 = self.bounds(i)
        img = ImageOps.exif_transpose(Image.open(caminho)).convert("RGBA")
        if img.height > 2600:
            img = img.resize((round(img.width * 2600 / img.height), 2600), Image.LANCZOS)
        o = Obj(img, 0, 0)
        l, t, r, b = o.ab
        w1, h1 = r - l, b - t
        w0, h0 = b0[2] - b0[0], b0[3] - b0[1]
        if modo == "altura":
            s = h0 / h1
        elif modo == "largura":
            s = w0 / w1
        elif modo == "conter":
            s = min(w0 / w1, h0 / h1)
        else:
            s = max(w0 / w1, h0 / h1)
        o.s = s
        nb = o.bounds()
        dx = (b0[0] + b0[2]) / 2 - (nb[0] + nb[2]) / 2
        dy = (b0[3] - nb[3]) if modo == "altura" else ((b0[1] + b0[3]) / 2 - (nb[1] + nb[3]) / 2)
        o.translate(dx, dy)
        if manter_mascara and L.has_mask():
            o.mascara = L.mask
        self.obj[int(i)] = o

    # --- montar
    def _aplicar(self):
        for i, o in self.obj.items():
            L = self.byId[i]
            img, x, y = o.raster()
            if o.mascara is not None:  # mantém a máscara antiga da camada
                m = o.mascara
                mt = m.topil()
                if mt is not None:
                    full = Image.new("L", img.size, int(m.background_color))
                    full.paste(mt.convert("L"), (m.left - x, m.top - y))
                    a = Image.composite(img.getchannel("A"), Image.new("L", img.size, 0), full)
                    img.putalpha(a)
            novo = PixelLayer.frompil(img, self.psd, L.name, y, x)
            pai = L.parent
            try:
                if novo in self.psd:
                    self.psd.remove(novo)
            except Exception:
                pass
            idx = pai.index(L)
            pai.insert(idx, novo)
            pai.remove(L)
            novo.visible = L.visible
            novo.opacity = L.opacity
            novo.blend_mode = L.blend_mode
            try:
                novo.clipping = L.clipping
            except Exception:
                pass
            for k, v in L.tagged_blocks.items():
                nome = getattr(k, "name", str(k))
                if nome in _BLOCOS_COPIAR and (o.efeitos or not nome.startswith(("OBJECT", "EFFECTS"))):
                    try:
                        novo.tagged_blocks[k] = v
                    except Exception:
                        pass
            self.byId[i] = novo
        self.obj = {}
        for i in self.ocultos:
            L = self.byId.get(i)
            if L is not None:
                L.visible = False

    def imagem(self):
        self._aplicar()
        return self.psd.composite(force=True)

    def salvar_psd(self, caminho):
        self._aplicar()
        self.psd.save(caminho)


def _salvar(img, caminho, formato):
    if formato == "jpg":
        img.convert("RGB").save(caminho, "JPEG", quality=95)
    else:
        img.save(caminho, "PNG", compress_level=6)


def _preview(img, caminho, largura):
    p = img.convert("RGB")
    if p.width > largura:
        p = p.resize((largura, round(p.height * largura / p.width)), Image.LANCZOS)
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    p.save(caminho, "JPEG", quality=88)


# ---------------------------------------------------------------- API (mesma do photoshop.py)
def inspect(psd_path, preview_path=None):
    with _lock:
        psd = PSDImage.open(psd_path)
        layers = []

        def caminho(L):
            nomes, p = [L.name], L.parent
            while p is not None and p is not psd and getattr(p, "name", None) is not None and p.kind == "group":
                nomes.insert(0, p.name)
                p = p.parent
            return " / ".join(nomes)

        for L in psd.descendants():
            if L.kind == "group":
                continue
            kind = {"type": "text", "smartobject": "smart"}.get(L.kind, "other")
            info = {"id": L.layer_id, "name": L.name, "path": caminho(L), "kind": kind,
                    "visible": L.is_visible(), "bounds": list(L.bbox)}
            if kind == "text":
                info["text"] = L.text.replace("\r\n", "\r")
                try:
                    st = estilo_texto(L)
                    info["paragraph"] = bool(st["caixa"])
                    s0, p0 = st["linhas"][0]
                    info["font"] = st["fontset"][int(_f(s0.get("Font", 0)))]
                    info["just"] = {0: "left", 1: "right", 2: "center"}.get(int(_f(p0.get("Justification", 0))), "center")
                except Exception:
                    info["just"] = "left"
            layers.append(info)
        # partes visíveis das fotos (como o Photoshop mede)
        doc = Doc(psd_path)
        for info in layers:
            if info["kind"] == "smart" or info["kind"] == "other":
                try:
                    info["bounds"] = [round(v) for v in doc.bounds(info["id"])]
                except Exception:
                    pass
        if preview_path:
            _preview(psd.composite(force=True), preview_path, 700)
        return {"ok": True, "width": psd.width, "height": psd.height, "layers": layers,
                "fontes": fontes_do_psd(psd)}


def render(job):
    import design
    with _lock:
        doc = Doc(job["psd"])
        warnings, escalas = [], {}
        for fill in job.get("fills", []):
            i = int(fill["id"])
            if doc.layer(i) is None:
                warnings.append("Camada não encontrada: " + fill.get("name", str(i)))
                continue
            try:
                if fill["type"] == "text":
                    escalas[i] = doc.texto(i, fill["value"], fill.get("maxWidth") or 0)
                elif fill["type"] == "image":
                    if fill.get("path"):
                        doc.foto(i, fill["path"], fill.get("mode") or "cover", fill.get("keepMask"))
                    elif fill.get("hideIfEmpty"):
                        doc.ocultar(i)
            except MotorError as e:
                raise
            except Exception as e:
                warnings.append("%s: %s" % (fill.get("name", i), e))
        for i in job.get("hide", []):
            doc.ocultar(i)
        rel = design.gerente_design(doc, job, escalas, warnings) if job.get("design") else None
        img = doc.imagem()
        _salvar(img, job["out"], job.get("format", "png"))
        if job.get("psdOut"):
            try:
                doc.psd.save(job["psdOut"])
            except Exception as e:
                warnings.append("Não consegui salvar o PSD: %s" % e)
        if job.get("preview"):
            _preview(img, job["preview"], 520)
        return {"ok": True, "warnings": warnings, "design": rel}


def cutout(src, out):
    import recorte
    return recorte.remover_fundo(src, out)


def reformat(psd, saidas):
    import formatos
    with _lock:
        return formatos.recriar(psd, saidas)


def export_layer(psd, layer_id, out, width=None):
    with _lock:
        doc = PSDImage.open(psd)
        for L in doc.descendants():
            if L.layer_id == int(layer_id):
                im = L.composite()
                bb = im.getchannel("A").getbbox()
                if bb:
                    im = im.crop(bb)
                if width and im.width > width:
                    im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
                im.save(out, "PNG")
                return {"ok": True}
        return {"ok": False, "error": "camada não encontrada"}
