"""Replicador de Agenda — janela principal e lógica do app."""
import base64
import datetime as dt
import io
import json
import os
import re
import shutil
import threading
import traceback

import webview
from PIL import Image

import agenda
import equipe
import motor

APP_DIR = os.path.dirname(os.path.abspath(__file__))
# instalado: os dados ficam em Documentos\Sistema Agenda (o Replicador.exe avisa onde);
# rodando direto do código: a pasta acima de app\
BASE = os.environ.get("REPLICADOR_DADOS") or os.path.dirname(APP_DIR)
CONFIG = os.path.join(BASE, "config.json")  # preferências deste PC


def _pasta_equipe():
    """Pasta da equipe no OneDrive da igreja (templates, fotos, unidades e endereços de todos).
    Ordem: a escolhida nas Configurações deste PC; senão a que aparece sincronizada no OneDrive."""
    try:
        with open(CONFIG, encoding="utf-8") as f:
            escolhida = json.load(f).get("pasta_equipe", "")
        if escolhida and os.path.isdir(escolhida):
            return escolhida
    except Exception:
        pass
    try:
        import atualizador
        for p in atualizador.pastas_candidatas():
            cand = os.path.join(os.path.dirname(p), "Equipe")
            if os.path.isdir(os.path.join(cand, "templates")):
                return cand
    except Exception:
        pass
    return ""


PASTA_EQUIPE = _pasta_equipe()
DADOS_EQUIPE = PASTA_EQUIPE or BASE  # sem pasta da equipe: tudo fica neste PC, como antes
PASTA_TEMPLATES = os.path.join(DADOS_EQUIPE, "templates")
PASTA_FOTOS = os.path.join(DADOS_EQUIPE, "fotos")
PASTA_LIXEIRA = os.path.join(DADOS_EQUIPE, "lixeira")
PASTA_ORIGINAIS = os.path.join(PASTA_FOTOS, "_originais")
PASTA_THUMBS = os.path.join(BASE, ".miniaturas")  # cache deste PC (não precisa ir para o OneDrive)
PASTA_AGENDAS = os.path.join(BASE, "agendas")
PASTA_SAIDAS = os.path.join(BASE, "saidas")
PASTA_FORMATOS = os.path.join(BASE, "formatos")  # PSDs recriados em outros tamanhos
CONFIG_EQUIPE = os.path.join(PASTA_EQUIPE, "config_equipe.json") if PASTA_EQUIPE else ""
CHAVES_EQUIPE = ("unidades", "enderecos")  # configurações que valem para todo mundo
for _p in (PASTA_TEMPLATES, PASTA_FOTOS, PASTA_AGENDAS, PASTA_SAIDAS):
    os.makedirs(_p, exist_ok=True)

CAMPOS = ["data", "dia", "dia_num", "mes", "mes_num", "mes_curto", "ano", "semana", "semana_longa",
          "semana_curta", "semana_do_mes", "horario", "culto", "culto_inicio", "culto_fim",
          "nome", "nome_linhas", "cargo", "primeiro_nome", "sobrenome", "nome_sem_titulo", "local", "unidade",
          "extra"]

# Gerente de Design: tamanho do rosto (largura na altura dos olhos), em fração da largura da arte.
# Com 2 pregadores os rostos ficam iguais (a média), sempre dentro deste limite.
# Tamanho do rosto em fração da largura da arte. Padrão da casa: preletor GRANDE e bem visível,
# com a cabeça logo abaixo da data (como nas artes de referência: rosto ~22-28% da largura).
# Medida = largura do ROSTO (detector de rostos), fixa: todas as artes ficam com o preletor do mesmo tamanho.
DESIGN = {"rosto_solo": 0.25, "rosto_dupla": 0.18, "tolerancia": 0.10, "folga_topo": 34}


def slug(s):
    s = agenda.sem_acento(s).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "template"


def nome_arquivo(s):
    return re.sub(r'[<>:"/\\|?*\r\n]+', "", s).strip(" .") or "arte"


def b64(path):
    if not path or not os.path.exists(path):
        return ""
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    mime = "image/png" if ext == "png" else "image/jpeg"
    with open(path, "rb") as f:
        return "data:%s;base64,%s" % (mime, base64.b64encode(f.read()).decode())


def agora():
    return dt.datetime.now().strftime("%d/%m/%Y - %H:%M")


# ---------------- Configurações ----------------

UNIDADES_PADRAO = ["CRER+SER PRIMAVERA", "CRER+SER SARACURUNA", "CRER+SER CAMPOS ELÍSEOS", "CRER+SER JARDIM ANHANGÁ"]
PASTAS_FOTOS_PADRAO = ["Pregadores da Casa", "Pregadores de Fora"]
PADRAO_CONFIG = {"remover_fundo": True, "nome_usuario": "", "ultima_geracao": "", "unidades": UNIDADES_PADRAO,
                 "unidade_atual": "", "enderecos": {"CRER+SER PRIMAVERA": "ESTRADA DAS MIRINDIBAS, N° 12"}}


def _ler_json(caminho):
    if caminho and os.path.exists(caminho):
        try:
            with open(caminho, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def ler_config():
    cfg = dict(PADRAO_CONFIG)
    cfg.update(_ler_json(CONFIG))
    equipe_cfg = _ler_json(CONFIG_EQUIPE)
    for k in CHAVES_EQUIPE:  # unidades e endereços: os da equipe valem
        if k in equipe_cfg:
            cfg[k] = equipe_cfg[k]
    return cfg


def gravar_config(cfg):
    local = {k: v for k, v in cfg.items() if not (CONFIG_EQUIPE and k in CHAVES_EQUIPE)}
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(local, f, ensure_ascii=False, indent=2)
    if CONFIG_EQUIPE:
        eq = _ler_json(CONFIG_EQUIPE)
        novo = dict(eq, **{k: cfg[k] for k in CHAVES_EQUIPE if k in cfg})
        if novo != eq:
            with open(CONFIG_EQUIPE, "w", encoding="utf-8") as f:
                json.dump(novo, f, ensure_ascii=False, indent=2)


# ---------------- Fotos ----------------

def tem_fundo(path):
    """True se a foto não tem transparência (precisa recortar)."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".psd", ".psb"):
        return False
    try:
        with Image.open(path) as im:
            if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                a = im.convert("RGBA").getchannel("A")
                w, h = a.size
                cantos = [a.getpixel((x, y)) for x, y in ((2, 2), (w - 3, 2), (2, h - 3), (w - 3, h - 3))]
                return min(cantos) > 250
            return True
    except Exception:
        return False


def miniatura(path, lado=360):
    """Miniatura em PNG (guarda cache em fotos/.miniaturas)."""
    os.makedirs(PASTA_THUMBS, exist_ok=True)
    rel = os.path.relpath(path, PASTA_FOTOS) if path.startswith(PASTA_FOTOS) else os.path.basename(path)
    base = re.sub(r"[\\/:]+", "__", os.path.splitext(rel)[0])
    thumb = os.path.join(PASTA_THUMBS, base + ".png")
    try:
        if not os.path.exists(thumb) or os.path.getmtime(thumb) < os.path.getmtime(path):
            with Image.open(path) as im:
                im = im.convert("RGBA")
                im.thumbnail((lado, lado))
                im.save(thumb)
        return b64(thumb)
    except Exception:
        return ""


def recortar_foto(path):
    """Remove o fundo da foto (sem Photoshop). A original vai para fotos/_originais."""
    os.makedirs(PASTA_ORIGINAIS, exist_ok=True)
    base, ext = os.path.splitext(os.path.basename(path))
    original = os.path.join(PASTA_ORIGINAIS, base + ext)
    if os.path.exists(original):
        original = os.path.join(PASTA_ORIGINAIS, "%s %s%s" % (base, dt.datetime.now().strftime("%H%M%S"), ext))
    shutil.move(path, original)
    destino = os.path.join(os.path.dirname(path), base + ".png")  # fica na mesma pasta
    try:
        motor.cutout(original, destino)
    except Exception:
        shutil.move(original, path)  # devolve a foto se der erro
        raise
    return destino


def preparar_foto(path):
    if path and os.path.exists(path) and ler_config().get("remover_fundo") and tem_fundo(path):
        return recortar_foto(path)
    return path


_DETECTORES = None


def _detectores():
    global _DETECTORES
    if _DETECTORES is None:
        try:
            import cv2
            d = cv2.data.haarcascades
            _DETECTORES = (cv2, [cv2.CascadeClassifier(os.path.join(d, n)) for n in
                                 ("haarcascade_frontalface_alt2.xml", "haarcascade_frontalface_default.xml")],
                           cv2.CascadeClassifier(os.path.join(d, "haarcascade_profileface.xml")))
        except Exception:
            _DETECTORES = False
    return _DETECTORES


def rosto_na_foto(path):
    """Acha o ROSTO de verdade (olhos/nariz/boca) na foto recortada, com um detector de rostos que
    roda no computador. Devolve a caixa do rosto e o topo da cabeça, em frações (0 a 1) da área
    visível da foto: {l, r, t (topo da cabeça), ft (topo do rosto), b (queixo), cx, lw (largura do
    rosto), px (largura do rosto em pixels da foto)}. None se não achar."""
    det = _detectores()
    if not det:
        return None
    cv2, frontais, perfil = det
    import numpy as np
    with Image.open(path) as im:
        im = im.convert("RGBA")
        caixa = im.getchannel("A").getbbox()
        if not caixa:
            return None
        im = im.crop(caixa)
        W0, H0 = im.size
        esc = min(1.0, 900 / max(W0, H0))
        pq = im.resize((max(1, int(W0 * esc)), max(1, int(H0 * esc))))
        fundo = Image.new("RGBA", pq.size, (128, 128, 128, 255))
        fundo.alpha_composite(pq)
        cinza = cv2.equalizeHist(np.array(fundo.convert("L")))
        alfa = np.array(pq.getchannel("A"))
    w, h = cinza.shape[1], cinza.shape[0]
    achados = []
    minimo = (max(24, w // 12),) * 2
    for d in frontais:
        for (x, y, fw, fh) in d.detectMultiScale(cinza, 1.08, 5, minSize=minimo):
            achados.append((x, y, fw, fh))
        if achados:
            break
    if not achados:  # rosto de lado (olhando para o público)
        for espelho in (False, True):
            img = cv2.flip(cinza, 1) if espelho else cinza
            for (x, y, fw, fh) in perfil.detectMultiScale(img, 1.08, 5, minSize=minimo):
                achados.append((w - x - fw if espelho else x, y, fw, fh))
    # o rosto do preletor: o maior que fica na metade de cima da silhueta
    achados = [a for a in achados if a[1] + a[3] / 2 < h * 0.55]
    if not achados:
        return None
    x, y, fw, fh = max(achados, key=lambda a: a[2] * a[3])
    # topo da cabeça: primeira linha opaca acima do rosto, na faixa do rosto
    faixa = alfa[:y + 1, x + fw // 4: x + fw - fw // 4]
    linhas = np.where((faixa > 128).any(axis=1))[0]
    topo = int(linhas[0]) if len(linhas) else max(0, y - fh // 3)
    return {"l": x / w, "r": (x + fw) / w, "t": topo / h, "ft": y / h, "b": (y + fh) / h,
            "cx": (x + fw / 2) / w, "lw": fw / w, "px": fw / esc, "rosto": True}


def cabeca(path):
    """Caixa do rosto/cabeça na foto recortada, em frações (0 a 1) da área visível da foto.
    Primeiro tenta o detector de rostos (medida certa, igual para todos); se não achar o rosto,
    usa a silhueta (topo da transparência)."""
    try:
        r = rosto_na_foto(path)
        if r:
            return r
    except Exception:
        pass
    return cabeca_pela_silhueta(path)


def cabeca_pela_silhueta(path):
    """Caixa da cabeça na foto recortada, em frações (0 a 1) da área visível da foto:
    {l, r, t, b, cx}. Usa a transparência: a cabeça é o topo da silhueta."""
    padrao = {"l": 0.35, "r": 0.65, "t": 0.0, "b": 0.18, "cx": 0.5, "lw": 0}
    try:
        with Image.open(path) as im:
            if im.mode not in ("RGBA", "LA", "P"):
                return padrao
            a = im.convert("RGBA").getchannel("A")
            caixa = a.getbbox()
            if not caixa:
                return padrao
            a = a.crop(caixa)
            a.thumbnail((500, 500))
            w, h = a.size
            px_ = a.load()
            # 1) onde está o topo da cabeça: bloco opaco mais "pesado" no alto da silhueta
            topo = max(3, int(h * 0.06))
            cols = [sum(1 for y in range(topo) if px_[x, y] > 128) for x in range(w)]
            xs = [x for x, c in enumerate(cols) if c > 0]
            if not xs:
                return padrao
            blocos, ini = [], xs[0]
            for p, q in zip(xs, xs[1:] + [None]):
                if q is None or q > p + 2:
                    blocos.append((ini, p))
                    ini = q
            l0, r0 = max(blocos, key=lambda b: sum(cols[b[0]:b[1] + 1]))
            cx = (l0 + r0) / 2
            # 2) desce linha por linha seguindo a faixa opaca que contém o centro da cabeça;
            #    a cabeça acaba quando a largura "explode" (ombros)
            y0 = next((y for y in range(h) if any(px_[x, y] > 128 for x in range(l0, r0 + 1))), 0)
            faixas = []  # (y, esquerda, direita) da faixa opaca que contém o centro da cabeça
            for y in range(y0, min(h, y0 + int(h * 0.5))):
                c = int(round(cx))
                if px_[c, y] <= 128:  # centro transparente: procura o opaco mais perto
                    viz = [x for x in range(max(0, c - 40), min(w, c + 41)) if px_[x, y] > 128]
                    if not viz:
                        continue
                    c = min(viz, key=lambda x: abs(x - c))
                a_, b_ = c, c
                while a_ > 0 and px_[a_ - 1, y] > 128:
                    a_ -= 1
                while b_ < w - 1 and px_[b_ + 1, y] > 128:
                    b_ += 1
                faixas.append((y, a_, b_))
                if len(faixas) < 12:
                    cx = (cx * 3 + (a_ + b_) / 2) / 4  # acompanha a cabeça se estiver inclinada
            if len(faixas) < 5:
                return padrao
            # 3) largura da cabeça: maior largura até a altura ficar ~igual à largura
            larg_cab = 0
            for y, a_, b_ in faixas:
                larg_cab = max(larg_cab, b_ - a_ + 1)
                if y - y0 >= 0.8 * larg_cab:
                    break
            # 4) o pescoço é a parte mais estreita entre 0,8 e 1,9 larguras de cabeça abaixo do topo
            janela = [(b_ - a_ + 1, y) for y, a_, b_ in faixas if 0.8 * larg_cab <= y - y0 <= 1.9 * larg_cab]
            fim = y0 + int(1.3 * larg_cab)
            if janela:
                lmin, ymin = min(janela)
                if lmin < 0.95 * larg_cab:
                    fim = ymin
            cab = [(a_, b_) for y, a_, b_ in faixas if y <= fim and (b_ - a_ + 1) <= 1.25 * larg_cab]
            if not cab:
                return padrao
            esq, dir_ = min(a for a, _ in cab), max(b for _, b in cab)
            # lw = largura da cabeça na altura dos olhos (medida para igualar o tamanho das pessoas)
            # px = essa largura em pixels da foto original (para saber se a foto aguenta ser ampliada)
            return {"l": esq / w, "r": (dir_ + 1) / w, "t": y0 / h, "b": fim / h,
                    "cx": (esq + dir_ + 1) / 2 / w, "lw": larg_cab / w,
                    "px": larg_cab / w * (caixa[2] - caixa[0])}
    except Exception:
        return padrao


def enderecos_da_descricao(descricao):
    """Endereços por unidade escritos na descrição do template, no formato:
         CRER+SER SARACURUNA
         LOCAL: Rua Uruguaiana, Lt. 36, Qd. 15 – Saracuruna
    Devolve {nome da unidade normalizado: endereço}."""
    out, atual = {}, ""
    for linha in (descricao or "").splitlines():
        s = linha.strip()
        if not s:
            continue
        m = re.match(r"(?i)^(?:local|localiza[cç][aã]o|endere[cç]o)\s*[:\-–]\s*(.+)$", s)
        if m and atual:
            out[atual] = m.group(1).strip()
        elif not m:
            atual = agenda.normaliza_nome(s)
    return out


def caminho_foto(rel):
    """Caminho seguro dentro de fotos/ a partir de um caminho relativo vindo da tela."""
    p = os.path.normpath(os.path.join(PASTA_FOTOS, rel))
    if not p.startswith(PASTA_FOTOS + os.sep):
        raise ValueError("caminho fora da pasta de fotos")
    return p


def pastas_fotos():
    return sorted(d for d in os.listdir(PASTA_FOTOS)
                  if os.path.isdir(os.path.join(PASTA_FOTOS, d)) and not d.startswith(("_", ".")))


for _d in PASTAS_FOTOS_PADRAO:
    os.makedirs(os.path.join(PASTA_FOTOS, _d), exist_ok=True)


def preletores_da_linha(nome):
    return [{"nome": n, "foto": agenda.achar_foto(n, PASTA_FOTOS)} for n in agenda.separar_preletores(nome)]


# ---------------- Templates ----------------

def caminho_tpl(tid):
    return os.path.join(PASTA_TEMPLATES, tid, "template.json")


def normalizar_template(t):
    t.setdefault("descricao", "")
    t.setdefault("palavras", "")
    t.setdefault("unidade", "")
    t.setdefault("horario_padrao", "")
    # versões antigas: regras escritas no campo de palavras-chave viram descrição
    if not t["descricao"] and agenda.ler_regras(t["palavras"]):
        t["descricao"], t["palavras"] = t["palavras"], ""
    t["regras"] = agenda.ler_regras(t["descricao"])
    t["regras_texto"] = [agenda.descrever_regra(r) for r in t["regras"]]
    for c in t.get("camadas", []):
        if c.get("kind") == "text" and "papel" not in c:
            c["papel"] = equipe.papel_sugerido(c) if c.get("modelo") else ""
    t["avisos"] = equipe.conferir_template(t)
    return t


def carregar_templates():
    out = []
    for tid in sorted(os.listdir(PASTA_TEMPLATES)):
        p = caminho_tpl(tid)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                out.append(normalizar_template(json.load(f)))
    return out


def gravar_template(tpl):
    tpl = normalizar_template(dict(tpl))
    tpl.pop("preview_img", None)
    with open(caminho_tpl(tpl["id"]), "w", encoding="utf-8") as f:
        json.dump(tpl, f, ensure_ascii=False, indent=2)
    return tpl


RE_HORA_TXT = re.compile(r"^\s*\d{1,2}\s*(h|:)\s*\d{0,2}\s*h?\s*$", re.I)
RE_DATA_TXT = re.compile(r"^\s*\d{1,2}\s*[/.]\s*\d{1,2}(\s*[/.]\s*\d{2,4})?\s*$")
RE_SEMANA_TXT = re.compile(r"^\s*(segunda|ter[cç]a|quarta|quinta|sexta|s[aá]bado|domingo)(-feira)?\s*$", re.I)
RE_DATA_EXT_TXT = re.compile(r"^\s*\d{1,2}\s+de\s+[a-zç]+\s*([-–—|•]\s*\d{1,2}\s*h\s*\d{0,2})?\s*$", re.I)


def largura_auto(camada, largura_doc):
    """Largura máxima padrão: o texto pode crescer até 6% da borda da arte."""
    x1, _, x2, _ = camada["bounds"]
    margem = largura_doc * 0.06
    just = camada.get("just", "left")
    if just == "center":
        meio = (x1 + x2) / 2
        w = 2 * min(meio - margem, largura_doc - margem - meio)
    elif just == "right":
        w = x2 - margem
    else:
        w = largura_doc - margem - x1
    w = max(int(w), int(x2 - x1))
    if "\r" in (camada.get("text") or "") or "\n" in (camada.get("text") or ""):
        w = min(w, int((x2 - x1) * 1.9))  # nomes em 2 linhas: não deixa crescer demais
    return w


def eh_grupo_foto(camada):
    p = agenda.sem_acento(camada.get("path", "")).lower()
    return bool(re.search(r"\b(fotos?|pregador(es)?|preletor(es)?|pastor(es)?)\b", p))


def sugerir(camada, largura_doc):
    """Adivinha o que cada camada é, pelo nome da camada ou pelo texto de exemplo."""
    for k, v in (("modelo", ""), ("maxWidth", 0), ("foto", False), ("modo", "cover"),
                 ("slot", 0), ("ocultar_vazio", True)):
        camada.setdefault(k, v)
    if camada["kind"] == "text":
        camada["maxAuto"] = largura_auto(camada, largura_doc)
    nome = agenda.sem_acento(camada["name"]).lower().strip().replace(" ", "_")
    m = re.match(r"^(?:(\d+)[\s._-]*)?([a-z_]+?)(?:[\s._-]*(\d+))?$", nome)
    if camada["kind"] == "smart":
        if (m and m.group(2) in ("foto", "pregador", "preletor", "imagem", "pastor")) or eh_grupo_foto(camada):
            camada["foto"] = True
            camada["modo"] = "altura"
            camada["slot"] = int((m and (m.group(1) or m.group(3))) or 0)
        return camada
    if camada["kind"] != "text":
        return camada
    if m and m.group(2) in CAMPOS:
        n = m.group(1) or m.group(3)
        camada["modelo"] = "{%s%s}" % (n + "." if n else "", m.group(2))
    else:
        txt = (camada.get("text") or "").strip()
        caixa_alta = txt and txt == txt.upper() and any(c.isalpha() for c in txt)
        up = "|maiusculo" if caixa_alta else ""
        if RE_DATA_TXT.match(txt):
            camada["modelo"] = "{data}"
        elif RE_HORA_TXT.match(txt):
            camada["modelo"] = "{horario%s}" % up
        elif RE_SEMANA_TXT.match(txt):
            camada["modelo"] = "{semana%s}" % up
        elif RE_DATA_EXT_TXT.match(txt):
            camada["modelo"] = ("{dia_num} DE {mes|maiusculo} - {horario|maiusculo}" if caixa_alta
                                else "{dia_num} de {mes} - {horario}")
        elif agenda.RE_TITULO.match(txt.replace("\r", " ") + " ") and len(txt) < 50:
            camada["modelo"] = "{nome_linhas%s}" % up
        elif equipe.papel_sugerido(camada) == "local":
            camada["modelo"] = equipe.PAPEIS["local"]["padrao"] if caixa_alta else "{local}\n{unidade}"
    if camada["modelo"]:
        camada["maxWidth"] = camada["maxAuto"]
        camada["papel"] = equipe.papel_sugerido(camada)
    return camada


def numerar_preletores(camadas):
    """Com 2+ nomes ou fotos, o da esquerda é o preletor 1, o próximo o 2..."""
    def centro(c):
        return (c["bounds"][0] + c["bounds"][2]) / 2
    nomes = [c for c in camadas if c["kind"] == "text" and re.match(r"^\{nome", c.get("modelo") or "")]
    if len(nomes) > 1:
        for i, c in enumerate(sorted(nomes, key=centro), 1):
            c["modelo"] = c["modelo"].replace("{", "{%d." % i, 1)
    fotos = [c for c in camadas if c["kind"] == "smart" and c.get("foto") and not c.get("slot")]
    for i, c in enumerate(sorted(fotos, key=centro), 1):
        c["slot"] = i
    return camadas


# ---------------- API exposta para a janela ----------------

class Api:
    def __init__(self):
        self._window = None
        self._gerando = False

    def _js(self, fn, data):
        if self._window:
            self._window.evaluate_js("window.%s && window.%s(%s)" % (fn, fn, json.dumps(data, ensure_ascii=False)))

    def _dialogo(self, tipos, multiplo=False):
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=multiplo, file_types=tipos)
        return list(r) if r else []

    def abrir_pasta(self, qual):
        os.makedirs(PASTA_FORMATOS, exist_ok=True)
        alvo = {"templates": PASTA_TEMPLATES, "fotos": PASTA_FOTOS, "saidas": PASTA_SAIDAS, "formatos": PASTA_FORMATOS,
                "agendas": PASTA_AGENDAS, "base": BASE, "equipe": DADOS_EQUIPE}.get(qual, qual)
        if os.path.exists(alvo):
            os.startfile(alvo)

    # --- versão / atualizações (pasta do OneDrive da igreja)
    def versao_info(self):
        import atualizador
        return {"versao": atualizador.versao_local(APP_DIR),
                "instalado": bool(os.environ.get("REPLICADOR_RAIZ")),
                "pronta": os.environ.get("REPLICADOR_ATUALIZACAO_PRONTA", ""),
                "fonte": atualizador.achar_fonte(ler_config().get("atualizacao_fonte", ""))}

    def verificar_atualizacao(self):
        import atualizador
        info = atualizador.verificar(ler_config().get("atualizacao_fonte", ""), APP_DIR)
        info.pop("_dados", None) if not info.get("tem") else None
        if info.get("tem"):
            raiz = os.environ.get("REPLICADOR_RAIZ")
            if not raiz:
                return {"msg": "Versão %s disponível. (Este app está rodando direto do código; atualize pelo "
                               "instalador.)" % info["remota"]}
            try:
                atualizador.preparar(info, raiz)
            except Exception as e:
                return {"msg": "Não consegui baixar a atualização: %s" % e, "erro": True}
            os.environ["REPLICADOR_ATUALIZACAO_PRONTA"] = info["remota"]
            return {"msg": "Versão %s baixada! Feche e abra o app para usar.%s" % (
                info["remota"], ("\n\nNovidades: " + info["notas"]) if info.get("notas") else ""), "pronta": True}
        if info.get("precisa_instalador"):
            return {"msg": "A versão %s precisa do instalador novo: abra a pasta de atualizações do OneDrive e "
                           "rode o “Instalar Replicador de Agenda.exe”." % info["remota"], "erro": True}
        if info.get("erro"):
            return {"msg": info["erro"], "erro": True}
        return {"msg": "Você já está com a versão mais nova (%s)." % info["local"]}

    def abrir_arquivo(self, caminho):
        if os.path.exists(caminho):
            os.startfile(caminho)

    # --- estado / configurações
    def estado(self):
        hoje = dt.date.today()
        prox = (hoje.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
        cfg = ler_config()
        return {"templates": self.listar_templates(), "fotos": len(self._fotos()),
                "mes": prox.month, "ano": prox.year, "campos": CAMPOS, "base": BASE, "equipe": PASTA_EQUIPE, "config": cfg,
                "papeis": {k: {"nome": v["nome"], "padrao": v["padrao"]} for k, v in equipe.PAPEIS.items()},
                "artes_total": sum(1 for p in self._pastas_saida() for a in os.listdir(p)
                                   if a.lower().endswith((".png", ".jpg")))}

    def salvar_config(self, cfg):
        atual = ler_config()
        atual.update(cfg)
        gravar_config(atual)
        return atual

    # --- unidades (pastas dos templates)
    def criar_unidade(self, nome):
        nome = " ".join((nome or "").split()).upper()
        cfg = ler_config()
        if nome and nome not in cfg["unidades"]:
            cfg["unidades"] = cfg["unidades"] + [nome]
            gravar_config(cfg)
        return cfg["unidades"]

    def excluir_unidade(self, nome):
        if any(t.get("unidade") == nome for t in carregar_templates()):
            return {"erro": "Essa unidade ainda tem templates. Mude os templates de unidade antes."}
        cfg = ler_config()
        cfg["unidades"] = [u for u in cfg["unidades"] if u != nome]
        gravar_config(cfg)
        return cfg["unidades"]

    # --- templates
    def listar_templates(self):
        lista = []
        for t in carregar_templates():
            t["preview_img"] = b64(os.path.join(PASTA_TEMPLATES, t["id"], "preview.jpg"))
            lista.append(t)
        return lista

    # --- formatos: recriar um PSD em outros tamanhos
    def escolher_psd_formato(self):
        arqs = self._dialogo(("Photoshop (*.psd;*.psb)",))
        if not arqs:
            return None
        origem = arqs[0]
        prev = os.path.join(PASTA_FORMATOS, ".previews", slug(os.path.basename(origem)) + ".jpg")
        os.makedirs(os.path.dirname(prev), exist_ok=True)
        try:
            info = motor.inspect(origem, prev)
        except Exception as e:
            return {"erro": str(e)}
        return {"psd": origem, "nome": os.path.splitext(os.path.basename(origem))[0],
                "w": info.get("width"), "h": info.get("height"), "img": b64(prev) if os.path.exists(prev) else ""}

    def recriar_formatos(self, psd, formatos):
        """formatos = [{nome, w, h}]. Roda em segundo plano e avisa a tela por onFormato."""
        if self._gerando:
            return False
        self._gerando = True
        threading.Thread(target=self._recriar_formatos, args=(psd, formatos), daemon=True).start()
        return True

    def _recriar_formatos(self, psd, formatos):
        try:
            nome = os.path.splitext(os.path.basename(psd))[0]
            pasta = os.path.join(PASTA_FORMATOS, nome_arquivo(nome))
            os.makedirs(os.path.join(pasta, ".previews"), exist_ok=True)
            self._js("onFormato", {"etapa": "inicio", "total": len(formatos), "pasta": pasta})
            for i, f in enumerate(formatos, 1):
                w, h = int(f["w"]), int(f["h"])
                rotulo = nome_arquivo("%s %dx%d" % (f.get("nome") or "Formato", w, h))
                base = os.path.join(pasta, "%s - %s" % (nome_arquivo(nome), rotulo))
                saida = {"nome": rotulo, "w": w, "h": h, "psd": base + ".psd", "png": base + ".png",
                         "preview": os.path.join(pasta, ".previews", rotulo + ".jpg")}
                self._js("onFormato", {"etapa": "item", "i": i, "total": len(formatos), "nome": rotulo, "status": "gerando"})
                try:
                    r = motor.reformat(psd, [saida])["resultados"][0]
                    if not r.get("ok"):
                        raise RuntimeError(r.get("erro"))
                    self._js("onFormato", {"etapa": "item", "i": i, "total": len(formatos), "nome": rotulo, "status": "ok",
                                           "img": b64(saida["preview"]), "psd": saida["psd"], "png": saida["png"],
                                           "info": "%d elementos reposicionados" % r.get("unidades", 0)})
                except Exception as e:
                    self._js("onFormato", {"etapa": "item", "i": i, "total": len(formatos), "nome": rotulo,
                                           "status": "erro", "erro": str(e)})
            self._js("onFormato", {"etapa": "fim", "pasta": pasta})
        except Exception as e:
            self._js("onFormato", {"etapa": "fim", "erro": str(e)})
        finally:
            self._gerando = False

    def importar_psd(self):
        arqs = self._dialogo(("Photoshop (*.psd;*.psb)",))
        if not arqs:
            return None
        origem = arqs[0]
        nome = os.path.splitext(os.path.basename(origem))[0]
        tid, i = slug(nome), 2
        while os.path.exists(os.path.join(PASTA_TEMPLATES, tid)):
            tid, i = "%s-%d" % (slug(nome), i), i + 1
        pasta = os.path.join(PASTA_TEMPLATES, tid)
        os.makedirs(pasta)
        destino = os.path.join(pasta, os.path.basename(origem))
        shutil.copy2(origem, destino)
        try:
            info = motor.inspect(destino, os.path.join(pasta, "preview.jpg"))
        except Exception as e:
            shutil.rmtree(pasta, ignore_errors=True)
            return {"erro": str(e)}
        camadas = numerar_preletores([sugerir(c, info["width"]) for c in info["layers"]])
        tem_slots = any(agenda.slots_usados(c.get("modelo")) for c in camadas) and \
            not any("nome" in (c.get("modelo") or "") for c in camadas if c.get("slot"))
        tpl = {"id": tid, "nome": nome, "psd": os.path.basename(destino), "tipo": "culto",
               "palavras": "", "descricao": "", "padrao": not carregar_templates(),
               "formato": "png", "salvar_psd": False, "largura": info["width"], "altura": info["height"],
               "camadas": camadas}
        tpl = gravar_template(tpl)
        tpl["preview_img"] = b64(os.path.join(pasta, "preview.jpg"))
        tpl["fontes_faltando"] = motor.guardar_fontes(destino, os.path.join(pasta, "fontes"))
        return tpl

    def reanalisar_template(self, tid):
        """Relê o PSD (depois de editado) mantendo o que já foi configurado."""
        with open(caminho_tpl(tid), encoding="utf-8") as f:
            tpl = json.load(f)
        pasta = os.path.join(PASTA_TEMPLATES, tid)
        try:
            info = motor.inspect(os.path.join(pasta, tpl["psd"]), os.path.join(pasta, "preview.jpg"))
        except Exception as e:
            return {"erro": str(e)}
        antigas = {c["id"]: c for c in tpl["camadas"]}
        novas = []
        for c in info["layers"]:
            if c["id"] in antigas:
                velha = antigas[c["id"]]
                for k in ("modelo", "maxWidth", "foto", "modo", "slot", "ocultar_vazio"):
                    c[k] = velha.get(k)
                if c["kind"] == "text":
                    c["maxAuto"] = largura_auto(c, info["width"])
                novas.append(c)
            else:
                novas.append(sugerir(c, info["width"]))
        tpl["camadas"] = novas
        tpl["largura"], tpl["altura"] = info["width"], info["height"]
        tpl = gravar_template(tpl)
        tpl["preview_img"] = b64(os.path.join(pasta, "preview.jpg"))
        tpl["fontes_faltando"] = motor.guardar_fontes(os.path.join(pasta, tpl["psd"]), os.path.join(pasta, "fontes"))
        return tpl

    def salvar_template(self, tpl):
        if tpl.get("padrao"):
            for outro in carregar_templates():
                if (outro["id"] != tpl["id"] and outro.get("padrao") and outro.get("tipo") == tpl.get("tipo")
                        and (outro.get("unidade") or "") == (tpl.get("unidade") or "")):
                    outro["padrao"] = False
                    gravar_template(outro)
        t = gravar_template(tpl)
        t["preview_img"] = b64(os.path.join(PASTA_TEMPLATES, t["id"], "preview.jpg"))
        return t

    def entender_descricao(self, texto):
        return [agenda.descrever_regra(r) for r in agenda.ler_regras(texto)]

    def conferir_template(self, tpl):
        """Avisos do editor: camada com informação que não é do tipo dela."""
        return equipe.conferir_template(tpl)

    def excluir_template(self, tid):
        pasta = os.path.join(PASTA_TEMPLATES, tid)
        lixo = os.path.join(PASTA_LIXEIRA, tid + dt.datetime.now().strftime("-%Y%m%d%H%M%S"))
        os.makedirs(os.path.dirname(lixo), exist_ok=True)
        shutil.move(pasta, lixo)
        return True

    def abrir_psd_template(self, tid):
        with open(caminho_tpl(tid), encoding="utf-8") as f:
            tpl = json.load(f)
        os.startfile(os.path.join(PASTA_TEMPLATES, tid, tpl["psd"]))

    # --- fotos
    def _fotos(self):
        return agenda.arquivos_de_fotos(PASTA_FOTOS)

    def listar_fotos(self):
        """Fotos com a pasta de cada uma ('' = sem pasta). 'arquivo' é o caminho relativo."""
        out = []
        for p in self._fotos():
            rel = os.path.relpath(p, PASTA_FOTOS)
            pasta = os.path.dirname(rel)
            out.append({"arquivo": rel, "pasta": pasta, "nome": os.path.splitext(os.path.basename(p))[0],
                        "img": miniatura(p), "com_fundo": tem_fundo(p)})
        return {"pastas": pastas_fotos(), "fotos": out}

    def criar_pasta_fotos(self, nome):
        nome = nome_arquivo(" ".join((nome or "").split()))
        if nome and not nome.startswith(("_", ".")):
            os.makedirs(os.path.join(PASTA_FOTOS, nome), exist_ok=True)
        return pastas_fotos()

    def excluir_pasta_fotos(self, nome):
        p = caminho_foto(nome)
        if agenda.arquivos_de_fotos(p):
            return {"erro": "A pasta ainda tem fotos. Mova ou apague as fotos antes."}
        shutil.rmtree(p, ignore_errors=True)
        return pastas_fotos()

    def adicionar_fotos(self, pasta=""):
        arqs = self._dialogo(("Imagens (*.png;*.jpg;*.jpeg;*.psd;*.tif;*.webp)",), multiplo=True)
        destino_dir = caminho_foto(pasta) if pasta else PASTA_FOTOS
        os.makedirs(destino_dir, exist_ok=True)
        novos = []
        for a in arqs:
            d = os.path.join(destino_dir, os.path.basename(a))
            shutil.copy2(a, d)
            novos.append(os.path.relpath(d, PASTA_FOTOS))
        return novos

    def remover_fundo(self, arquivo):
        try:
            novo = recortar_foto(caminho_foto(arquivo))
        except Exception as e:
            return {"erro": str(e)}
        return {"arquivo": os.path.relpath(novo, PASTA_FOTOS)}

    def mover_foto(self, arquivo, pasta):
        origem = caminho_foto(arquivo)
        destino_dir = caminho_foto(pasta) if pasta else PASTA_FOTOS
        destino = os.path.join(destino_dir, os.path.basename(origem))
        if os.path.abspath(destino) == os.path.abspath(origem):
            return True
        if os.path.exists(destino):
            return {"erro": "Já existe uma foto com esse nome em %s." % (pasta or "Sem pasta")}
        shutil.move(origem, destino)
        return True

    def apagar_foto(self, arquivo):
        """Não apaga de vez: manda para fotos/_lixeira."""
        origem = caminho_foto(arquivo)
        lixo = os.path.join(PASTA_FOTOS, "_lixeira")
        os.makedirs(lixo, exist_ok=True)
        base, ext = os.path.splitext(os.path.basename(origem))
        destino = os.path.join(lixo, base + ext)
        if os.path.exists(destino):
            destino = os.path.join(lixo, "%s %s%s" % (base, dt.datetime.now().strftime("%Y%m%d%H%M%S"), ext))
        shutil.move(origem, destino)
        return True

    def escolher_foto(self, nome):
        """Escolhe uma foto para um nome e guarda no banco já com o nome certo."""
        arqs = self._dialogo(("Imagens (*.png;*.jpg;*.jpeg;*.psd;*.tif;*.webp)",))
        if not arqs:
            return None
        c = agenda.campos_preletor(nome)
        base = nome_arquivo(c["nome_sem_titulo"] or os.path.splitext(os.path.basename(arqs[0]))[0])
        destino = os.path.join(PASTA_FOTOS, base + os.path.splitext(arqs[0])[1].lower())
        shutil.copy2(arqs[0], destino)
        return destino

    def renomear_foto(self, arquivo, novo):
        origem = caminho_foto(arquivo)
        ext = os.path.splitext(origem)[1]
        destino = os.path.join(os.path.dirname(origem), nome_arquivo(novo) + ext)
        if os.path.abspath(destino) != os.path.abspath(origem) and os.path.exists(destino):
            return {"erro": "Já existe uma foto com esse nome."}
        os.rename(origem, destino)
        return True

    def miniatura_de(self, caminho):
        return miniatura(caminho, 120) if caminho and os.path.exists(caminho) else ""

    # --- agenda
    def _template_para(self, linha, templates, unidade=""):
        alvo = agenda.normaliza_nome(linha.get("culto", ""))
        por_culto = [t for t in templates if t.get("tipo") == "culto"
                     and (not unidade or not t.get("unidade") or t.get("unidade") == unidade)]
        for t in por_culto:
            for p in re.split(r"[,;]", t.get("palavras") or ""):
                p = agenda.normaliza_nome(p)
                if p and p in alvo:
                    return t
        # culto com o mesmo nome de um template (ex.: "CONSAGRAÇÃO" → template "CONSAGRAÇÃO NOVA");
        # entre vários, o padrão e depois o mais configurado (com descrição/regras)
        if alvo:
            mesmos = [t for t in por_culto if alvo in agenda.normaliza_nome(t.get("nome", ""))]
            if mesmos:
                return sorted(mesmos, key=lambda t: (not t.get("padrao"), -len(t.get("descricao") or "")))[0]
        for t in por_culto:
            if t.get("regras") and agenda.regra_para(linha.get("data"), t["regras"]):
                return t
        for t in sorted(por_culto, key=lambda t: not t.get("unidade")):  # padrão da unidade antes do geral
            if t.get("padrao"):
                return t
        return por_culto[0] if por_culto else None

    def _completar(self, l, templates, unidade=""):
        t = self._template_para(l, templates, unidade)
        l["template"] = t["id"] if t else ""
        if t and t.get("regras"):
            # o título segue sempre a regra do template (ex.: 1º domingo = Santa Ceia)
            culto = agenda.regra_para(l.get("data"), t["regras"])
            if culto:
                l["culto"] = culto
        if t and not l.get("horario") and t.get("horario_padrao"):
            l["horario"] = t["horario_padrao"]
        l["preletores"] = preletores_da_linha(l.get("nome", ""))
        for p in l["preletores"]:
            p["thumb"] = self.miniatura_de(p["foto"])
        return l

    def ler_agenda(self, texto, mes, ano, unidade=""):
        mes, ano = int(mes), int(ano)
        info = {}
        templates = carregar_templates()
        linhas = agenda.ler_agenda(texto, mes, ano, info)
        mes, ano = info.get("mes", mes), info.get("ano", ano)  # a agenda pode dizer o mês (ex.: NOVEMBRO 2026)
        with open(os.path.join(PASTA_AGENDAS, "%04d-%02d.txt" % (ano, mes)), "w", encoding="utf-8") as f:
            f.write(texto)
        for l in linhas:
            l["incluir"] = True
            self._completar(l, templates, unidade)
        cfg = ler_config()
        cfg["unidade_atual"] = unidade
        gravar_config(cfg)
        return {"linhas": linhas, "mes": mes, "ano": ano}

    def recalcular_linha(self, linha, trocar_template=False, unidade=""):
        antigos = {p["nome"]: p for p in linha.get("preletores", [])}
        linha["preletores"] = preletores_da_linha(linha.get("nome", ""))
        for p in linha["preletores"]:
            if not p["foto"] and antigos.get(p["nome"], {}).get("foto"):
                p["foto"] = antigos[p["nome"]]["foto"]
            p["thumb"] = self.miniatura_de(p["foto"])
        if trocar_template:
            self._completar(linha, carregar_templates(), unidade)
        return linha

    def ultima_agenda(self, mes, ano):
        p = os.path.join(PASTA_AGENDAS, "%04d-%02d.txt" % (int(ano), int(mes)))
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return f.read()
        return ""

    # --- projetos (artes já geradas)
    def _pastas_saida(self):
        """Pastas de artes: saidas/AAAA-MM e saidas/UNIDADE/AAAA-MM (mais recentes primeiro)."""
        achadas = []
        for d in os.listdir(PASTA_SAIDAS):
            p = os.path.join(PASTA_SAIDAS, d)
            if not os.path.isdir(p):
                continue
            if re.match(r"\d{4}-\d{2}$", d):
                achadas.append((d, "", p))
            else:
                for s in os.listdir(p):
                    if re.match(r"\d{4}-\d{2}$", s) and os.path.isdir(os.path.join(p, s)):
                        achadas.append((s, d, os.path.join(p, s)))
        achadas.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [p for _, _, p in achadas]

    def listar_projetos(self, limite_artes=0):
        out = []
        for pasta in self._pastas_saida():
            nome = os.path.basename(pasta)
            pai = os.path.basename(os.path.dirname(pasta))
            m = re.match(r"(\d{4})-(\d{2})", nome)
            rotulo = "%s de %s" % (agenda.MESES[int(m.group(2)) - 1], m.group(1)) if m else nome
            if os.path.dirname(pasta) != PASTA_SAIDAS:
                rotulo += " · " + pai
            artes = []
            for a in sorted(os.listdir(pasta)):
                if a.lower().endswith((".png", ".jpg")):
                    prev = os.path.join(pasta, ".previews", os.path.splitext(a)[0] + ".jpg")
                    artes.append({"nome": os.path.splitext(a)[0], "arquivo": os.path.join(pasta, a),
                                  "img": b64(prev) if os.path.exists(prev) else ""})
            if artes:
                out.append({"pasta": pasta, "rotulo": rotulo, "total": len(artes),
                            "artes": artes[:limite_artes] if limite_artes else artes})
        return out

    # --- geração
    def gerar(self, linhas, mensais, mes, ano, unidade="", observacoes=""):
        if self._gerando:
            return False
        self._gerando = True
        threading.Thread(target=self._gerar, args=(linhas, mensais, int(mes), int(ano), unidade, observacoes),
                         daemon=True).start()
        return True

    def _montar_fills(self, tpl, por_slot, gerais, foto_de_slot, notas=None, valores=None):
        """Gerente de Criação: o que vai em cada camada (cada uma só com o seu tipo de informação)."""
        fills, hide = [], []
        notas = [] if notas is None else notas
        for c in tpl["camadas"]:
            if c["kind"] == "text" and c.get("modelo"):
                valor, faltou, pular, n = equipe.criar_texto(c, por_slot, gerais)
                notas.extend(n)
                if faltou and c.get("ocultar_vazio", True):
                    hide.append(c["id"])
                    continue
                if pular:
                    continue
                if valores is not None:
                    valores[c["id"]] = valor
                fills.append({"id": c["id"], "name": c["name"], "type": "text", "value": valor,
                              "maxWidth": int(c.get("maxWidth") or 0)})
            elif c["kind"] == "smart" and c.get("foto"):
                foto, existe = foto_de_slot(int(c.get("slot") or 0))
                if not existe:
                    if c.get("ocultar_vazio", True):
                        hide.append(c["id"])
                    continue
                fills.append({"id": c["id"], "name": c["name"], "type": "image", "path": foto,
                              "mode": c.get("modo", "cover"), "keepMask": bool(c.get("manter_mascara"))})
        return fills, hide

    def _pessoas(self, tpl, fills, pres=None):
        """Para cada foto preenchida: a cabeça da pessoa e os nomes que ficam ao lado dela."""
        pres = pres or []
        ids_fill = {f["id"]: f for f in fills}
        meio = (tpl.get("largura") or 1080) / 2
        out = []
        for c in tpl["camadas"]:
            if not (c["kind"] == "smart" and c.get("foto") and c["id"] in ids_fill):
                continue
            slot = max(int(c.get("slot") or 0), 1)
            nomes = [t for t in tpl["camadas"] if t["kind"] == "text" and t["id"] in ids_fill
                     and agenda.slots_usados(t.get("modelo")) == {slot}]
            lado = "esq"
            if nomes:
                b = nomes[0]["bounds"]
                lado = "esq" if (b[0] + b[2]) / 2 < meio else "dir"
            quem = pres[slot - 1]["nome"] if slot <= len(pres) else "preletor %d" % slot
            out.append({"foto": c["id"], "slot": slot, "nome": quem, "nomes": [t["id"] for t in nomes],
                        "lado": lado, "cabeca": cabeca(ids_fill[c["id"]]["path"])})
        return out

    def _render(self, tpl, saida, fills, hide, pessoas=None, sozinho=False):
        pasta = os.path.dirname(saida)
        prev = os.path.join(pasta, ".previews", os.path.splitext(os.path.basename(saida))[0] + ".jpg")
        os.makedirs(os.path.dirname(prev), exist_ok=True)
        job = {"psd": os.path.join(PASTA_TEMPLATES, tpl["id"], tpl["psd"]), "out": saida,
               "format": tpl.get("formato", "png"), "fills": fills, "hide": hide, "preview": prev}
        textos = [f["id"] for f in fills if f["type"] == "text"]
        camadas = {c["id"]: c for c in tpl["camadas"]}
        job["design"] = {  # instruções para o Gerente de Design (roda no motor próprio)
            "pessoas": pessoas or [],
            "textos": textos,
            "protegidos": [i for i in textos if equipe.papel_da_camada(camadas[i]) in equipe.PROTEGIDOS],
            "rostoSolo": DESIGN["rosto_solo"], "rostoDupla": DESIGN["rosto_dupla"],
            "folgaTopo": DESIGN["folga_topo"],
        }
        job["sozinho"] = bool(sozinho)
        if tpl.get("salvar_psd"):
            job["psdOut"] = os.path.splitext(saida)[0] + ".psd"
        r = motor.render(job)
        return prev, r.get("warnings", []), r.get("design") or {}

    def _preparar_fotos(self, linhas, avisar):
        """Recorta (remove o fundo) das fotos que ainda têm fundo, uma vez cada."""
        feitas = {}
        for l in linhas:
            for p in l.get("preletores", []):
                f = p.get("foto")
                if not f:
                    continue
                if f not in feitas:
                    if os.path.exists(f) and ler_config().get("remover_fundo") and tem_fundo(f):
                        avisar("Removendo o fundo da foto de %s…" % p["nome"])
                        try:
                            feitas[f] = recortar_foto(f)
                        except Exception as e:
                            avisar("Não consegui remover o fundo de %s: %s" % (p["nome"], e))
                            feitas[f] = f
                    else:
                        feitas[f] = f
                p["foto"] = feitas[f]

    @staticmethod
    def _unidade_conhecida(texto):
        """'Saracuruna' → 'CRER+SER SARACURUNA' (se for uma unidade cadastrada)."""
        alvo = agenda.normaliza_nome(texto)
        for u in ler_config().get("unidades") or []:
            nome = agenda.normaliza_nome(u)
            curto = agenda.normaliza_nome(re.sub(r"(?i)^crer\s*\+?\s*ser\s*", "", u))
            if alvo and (alvo == nome or alvo == curto or (curto and curto in alvo)):
                return u
        return ""

    @staticmethod
    def _unidade_do_endereco(local, tpl):
        """'Rua Uruguaiana, Lt. 36' → 'CRER+SER SARACURUNA' (pelo endereço cadastrado da unidade)."""
        def n(s):
            return re.sub(r"[^a-z0-9]+", "", agenda.sem_acento(s or "").lower())
        alvo = n(local)
        if len(alvo) < 8:
            return ""
        cfg = ler_config()
        da_desc = enderecos_da_descricao(tpl.get("descricao"))
        for u in cfg.get("unidades") or []:
            for end in ((cfg.get("enderecos") or {}).get(u, ""), da_desc.get(agenda.normaliza_nome(u), "")):
                e = n(end)
                if len(e) >= 8 and (e in alvo or alvo in e):
                    return u
        return ""

    def _local_da_arte(self, tpl, unidade, endereco, l, rel):
        """Localização e unidade que vão na arte. Ordem de prioridade:
        1) observação ("localização: …", "unidade: …");  2) endereço da unidade escrito na descrição
        do template ("CRER+SER SARACURUNA / LOCAL: …");  3) endereço da unidade nas Configurações."""
        un = unidade
        if l.get("unidade"):
            un = self._unidade_conhecida(l["unidade"]) or l["unidade"].strip()
        if l.get("_local_obs"):
            if not l.get("unidade"):
                outra = self._unidade_conhecida(l["local"]) or self._unidade_do_endereco(l["local"], tpl)
                if outra and outra != un:
                    un = outra
                    rel["criacao"].append("A localização pedida é da unidade %s: usei essa unidade na arte." % outra)
            return {"local": l["local"], "unidade": un}
        loc = enderecos_da_descricao(tpl.get("descricao")).get(agenda.normaliza_nome(un))
        if loc:
            return {"local": loc, "unidade": un}
        if un != unidade:
            loc = (ler_config().get("enderecos") or {}).get(un, "")
            return {"local": loc, "unidade": un}
        return {"local": endereco, "unidade": un}

    def _gerar(self, linhas, mensais, mes, ano, unidade="", observacoes=""):
        try:
            templates = {t["id"]: t for t in carregar_templates()}
            # o mês da pasta vem das datas dos cultos (se todos forem do mesmo mês), não só do seletor
            meses = {(l.get("data") or "")[3:] for l in linhas if l.get("incluir", True) and len(l.get("data") or "") == 10}
            if len(meses) == 1:
                try:
                    mm, aa = next(iter(meses)).split("/")
                    mes, ano = int(mm), int(aa)
                except ValueError:
                    pass
            raiz = os.path.join(PASTA_SAIDAS, nome_arquivo(unidade)) if unidade else PASTA_SAIDAS
            pasta = os.path.join(raiz, "%04d-%02d" % (ano, mes))
            os.makedirs(pasta, exist_ok=True)
            cfg0 = ler_config()
            endereco = (cfg0.get("enderecos") or {}).get(unidade, "")
            relatorio_txt = []  # vai para "relatório da equipe.txt" na pasta das artes
            if (observacoes or "").strip():
                relatorio_txt.append("OBSERVAÇÕES GERAIS:\n" + observacoes.strip() + "\n")

            def data_ord(l):
                try:
                    return dt.datetime.strptime(l["data"], "%d/%m/%Y")
                except (KeyError, ValueError):
                    return dt.datetime.max
            ativas = sorted([dict(l) for l in linhas if l.get("incluir", True)],
                            key=lambda l: (data_ord(l), l.get("horario", "")))
            # Gerente de Criação: observações primeiro (gerais + do culto). Instrução que começa
            # com um dia ("15/11 - local: …") só vale para aquele dia.
            obs_de, dias_usados = {}, set()
            for l in ativas:
                texto_obs = "\n".join(x for x in ((observacoes or ""), l.get("obs", "")) if x.strip())
                aplicadas, soltas, usados = equipe.aplicar_observacoes(l, texto_obs)
                dias_usados |= usados
                obs_de[id(l)] = (aplicadas, soltas)
                if l.pop("_nome_mudou", False):
                    l.pop("preletores", None)
            dias_perdidos = [p for p in equipe.partes_observacao(observacoes)
                             if equipe.dia_da_observacao(p)[0] and p not in dias_usados]
            for l in ativas:
                if "preletores" not in l:
                    l["preletores"] = preletores_da_linha(l.get("nome", ""))
            self._preparar_fotos(ativas, lambda msg: self._js("onProgresso", {"etapa": "aviso", "msg": msg}))

            tarefas = [("culto", templates[l["template"]], [l]) for l in ativas if l.get("template") in templates]
            for tid in mensais:
                tpl = templates.get(tid)
                if not tpl:
                    continue
                n = max([s for c in tpl["camadas"] for s in agenda.slots_usados(c.get("modelo"))] +
                        [int(c.get("slot") or 0) for c in tpl["camadas"]] + [1])
                for i in range(0, max(len(ativas), 1), n):
                    tarefas.append(("mensal", tpl, ativas[i:i + n]))
            total = len(tarefas)
            self._js("onProgresso", {"etapa": "inicio", "total": total})
            gerais_mes = {"mes": agenda.MESES[mes - 1], "mes_num": "%02d" % mes,
                          "mes_curto": agenda.MESES[mes - 1][:3], "ano": str(ano),
                          "local": endereco, "unidade": unidade}
            # observações gerais também valem para os templates mensais (localização, unidade...)
            obs_mes = {}
            aplicadas_mes = equipe.aplicar_observacoes(obs_mes, observacoes, so_gerais=True)[0]
            usados, tpl_conferidos = set(), set()
            def fase(qual, nome, i_=None):
                # a tela acende o gerente que está trabalhando AGORA nesta arte
                self._js("onProgresso", {"etapa": "fase", "fase": qual, "nome": nome, "i": i_ or fase.i, "total": total})
            for i, (tipo, tpl, grupo) in enumerate(tarefas, 1):
                fase.i = i
                fase("criacao", "arte %d de %d" % (i, total))
                try:
                    rel = {"criacao": [], "design": [], "revisao": []}
                    valores = {}
                    if tpl["id"] not in tpl_conferidos:  # problemas de configuração do template: uma vez
                        tpl_conferidos.add(tpl["id"])
                        rel["revisao"] += ["Template “%s”: %s" % (tpl["nome"], a["msg"])
                                           for a in equipe.conferir_template(tpl)]
                    if i == 1 and dias_perdidos:
                        rel["revisao"] += ["Observação de um dia que não está na agenda (não usei): " + p
                                           for p in dias_perdidos]
                    if tipo == "culto":
                        aplicadas, soltas = obs_de.get(id(grupo[0]), ([], []))
                        l = dict(grupo[0])
                        rel["criacao"] += ["Observação aplicada: " + a for a in aplicadas]
                        rel["revisao"] += ["Observação para conferir: " + s for s in soltas]
                        c = dict(gerais_mes)
                        c.update(self._local_da_arte(tpl, unidade, endereco, l, rel))
                        c.update(agenda.campos(l))
                        if not l.get("horario") and tpl.get("horario_padrao") and not l.get("_sem_horario"):
                            c["horario"] = tpl["horario_padrao"]
                            rel["criacao"].append("Horário padrão do template usado: %s." % tpl["horario_padrao"])
                        pres = l.get("preletores", [])
                        # {1.nome} = 1º preletor, {2.nome} = 2º preletor...
                        por_slot = {}
                        for k, p in enumerate(c.pop("preletores"), 1):
                            d = dict(c)
                            d.update(p)
                            por_slot[k] = d

                        def foto_slot(s, pres=pres):
                            k = max(s, 1)
                            if k <= len(pres) and pres[k - 1].get("foto"):
                                return pres[k - 1]["foto"], True
                            return "", False
                        fills, hide = self._montar_fills(tpl, por_slot, c, foto_slot, rel["criacao"], valores)
                        pessoas = self._pessoas(tpl, fills, pres)
                        sozinho = len(pres) == 1
                        rel["criacao"].insert(0, "%s · %s · %s" % (
                            l.get("data", ""), l.get("culto", "") or "—",
                            " e ".join(p["nome"] for p in pres) or "sem preletor"))
                        sem_foto = [p["nome"] for p in pres if not p.get("foto")]
                        if sem_foto:
                            rel["revisao"].append("Sem foto: %s." % ", ".join(sem_foto))
                        nome = "%s.%s" % (c.get("dia", ""), c.get("mes_num", ""))  # ex.: 29.11
                    else:
                        pessoas, sozinho = None, False
                        por_slot = {}
                        rel["criacao"] += ["Observação aplicada: " + a for a in aplicadas_mes]
                        local_mes = self._local_da_arte(tpl, unidade, endereco, obs_mes, rel)
                        gerais_mes = dict(gerais_mes, **local_mes)
                        for k, l in enumerate(grupo, 1):
                            c = dict(gerais_mes)
                            c.update(agenda.campos(l))
                            c.pop("preletores", None)
                            por_slot[k] = c

                        def foto_slot(s, grupo=grupo):
                            if 1 <= s <= len(grupo):
                                pres = grupo[s - 1].get("preletores") or []
                                if pres and pres[0].get("foto"):
                                    return pres[0]["foto"], True
                            return "", False
                        fills, hide = self._montar_fills(tpl, por_slot, gerais_mes, foto_slot, rel["criacao"], valores)
                        nome = "%s - %s %s" % (tpl["nome"], gerais_mes["mes"], ano)
                    base = nome_arquivo(nome)
                    nome_final, k = base, 2
                    while nome_final.lower() in usados:
                        nome_final, k = "%s (%d)" % (base, k), k + 1
                    usados.add(nome_final.lower())
                    saida = os.path.join(pasta, nome_final + "." + tpl.get("formato", "png"))
                    self._js("onProgresso", {"etapa": "item", "i": i, "total": total, "nome": nome_final,
                                             "status": "gerando"})
                    fase("design", nome_final)
                    prev, avisos, medidas = self._render(tpl, saida, fills, hide, pessoas, sozinho)
                    # Gerente de Design: o que ele mexeu
                    rel["design"] = medidas.get("acoes") or ["Layout do template mantido, nada precisou ser ajustado."]
                    # Gerente de Revisão: MEDE a arte pronta e confere de verdade
                    fase("revisao", nome_final)
                    camadas = {cc["id"]: cc for cc in tpl["camadas"]}
                    for cid, valor in valores.items():
                        for a in equipe.revisar_valor(camadas[cid], valor):
                            if "Sem horário" in a and (tipo == "culto" and l.get("_sem_horario")):
                                continue
                            rel["revisao"].append(a)
                    fonte = {p["foto"]: p.get("cabeca") or {} for p in (pessoas or [])}
                    alvo = (DESIGN["rosto_solo"] if sozinho else DESIGN["rosto_dupla"]) if pessoas else None
                    conferido, problemas = equipe.conferir_arte(tpl, medidas, sozinho, fonte, alvo, DESIGN["tolerancia"])
                    rel["conferido"] = conferido
                    rel["revisao"] += problemas
                    if tipo == "culto":
                        rel["revisao"] += equipe.conferir_observacoes(tpl, valores, aplicadas)
                    else:
                        rel["revisao"] += equipe.conferir_observacoes(
                            tpl, valores, [a for a in aplicadas_mes if a.startswith(("localização", "unidade"))])
                    rel["revisao"] += avisos
                    relatorio_txt.append("== %s ==\nCriação:\n  %s\nDesign:\n  %s\nRevisão (medido na arte pronta):\n  %s\n"
                                         "Precisa de atenção:\n  %s\n" % (
                        nome_final, "\n  ".join(rel["criacao"]) or "-", "\n  ".join(rel["design"]),
                        "\n  ".join(rel.get("conferido") or ["-"]), "\n  ".join(rel["revisao"]) or "Nada."))
                    self._js("onProgresso", {"etapa": "item", "i": i, "total": total, "nome": nome_final,
                                             "status": "ok", "img": b64(prev), "avisos": rel["revisao"],
                                             "equipe": rel, "arquivo": saida})
                except Exception as e:
                    self._js("onProgresso", {"etapa": "item", "i": i, "total": total, "nome": tpl["nome"],
                                             "status": "erro", "erro": str(e)})
            if relatorio_txt:
                with open(os.path.join(pasta, "relatório da equipe.txt"), "w", encoding="utf-8") as f:
                    f.write("Gerado em %s\n\n" % agora() + "\n".join(relatorio_txt))
            cfg = ler_config()
            cfg["ultima_geracao"] = agora()
            gravar_config(cfg)
            self._js("onProgresso", {"etapa": "fim", "pasta": pasta, "quando": cfg["ultima_geracao"]})
        except Exception as e:
            traceback.print_exc()
            self._js("onProgresso", {"etapa": "fim", "erro": str(e)})
        finally:
            self._gerando = False


ICONE = os.path.join(APP_DIR, "ui", "icone.ico")


def _por_icone(janela):
    """Coloca o ícone do app na janela e na barra de tarefas (Windows)."""
    try:
        import clr  # pythonnet, que o pywebview já usa no Windows
        clr.AddReference("System.Drawing")
        from System.Drawing import Icon
        form = janela.native
        form.Invoke(__import__("System").Action(lambda: setattr(form, "Icon", Icon(ICONE))))
    except Exception:
        traceback.print_exc()


def main():
    try:  # a barra de tarefas mostra o app separado do Python, com o ícone próprio
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("IgrejaCrerSer.ReplicadorDeAgenda")
    except Exception:
        pass
    api = Api()
    janela = webview.create_window("Replicador de Agenda", os.path.join(APP_DIR, "ui", "index.html"),
                                   js_api=api, width=1440, height=900, min_size=(1180, 720),
                                   background_color="#0b0a0c")
    api._window = janela
    janela.events.shown += lambda: _por_icone(janela)
    webview.start(debug=os.environ.get("AGENDA_DEBUG") == "1", icon=ICONE)


if __name__ == "__main__":
    main()
