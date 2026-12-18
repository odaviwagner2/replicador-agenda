"""Leitura da agenda em texto livre, campos de cada culto e busca de fotos."""
import datetime as dt
import os
import re
import unicodedata

MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho",
         "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]
SEMANA = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
SEMANA_LONGA = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira",
                "Sexta-feira", "Sábado", "Domingo"]

TITULOS = r"(?:Ap(?:óstolo|ostolo|óstola|ostola)?\.?|Bp(?:o|a)?\.?|Bispo|Bispa|Pr(?:a)?\.?|Pastor(?:a)?|" \
          r"Ev(?:g)?\.?|Evangelista|Miss\.?|Mission[aá]ri[oa]|Dc(?:a)?\.?|Di[aá]con(?:o|isa)|" \
          r"Presb\.?|Presb[ií]tero|Profeta|Profetisa|Coop\.?|Lev\.?|Min\.?|Ministro|Ministra)"
RE_TITULO = re.compile(r"^\s*(" + TITULOS + r"(?:\s+e\s+" + TITULOS + r")?)\s+", re.I)
RE_DATA = re.compile(r"(?<!\d)(\d{1,2})\s*[/.\-]\s*(\d{1,2})(?:\s*[/.\-]\s*(\d{2,4}))?(?!\d)")
RE_DIA = re.compile(r"\bdia\s+(\d{1,2})\b", re.I)
RE_HORA = re.compile(r"(?<![\d/])(\d{1,2})\s*(?:h|hs|:)\s*(\d{2})?\s*(?:h|hs|min)?(?![\d/])", re.I)
RE_SEMANA = re.compile(r"\b(segunda|ter[cç]a|quarta|quinta|sexta|s[aá]bado|domingo)s?(?:\s*-?\s*feiras?)?\b\.?|"
                       r"\b(seg|ter|qua|qui|sex|s[aá]b|dom)\b\.?", re.I)
RE_SEP = re.compile(r"\s*[|•–—:\-]\s+|\s+[|•–—\-]\s*|\s*[|•]\s*")
PALAVRAS_CULTO = re.compile(r"culto|ceia|ebd|escola|jovens|juventude|mulheres|homens|fam[ií]lia|"
                            r"ora[cç][aã]o|louvor|vig[ií]lia|celebra|ensino|kids|crian|batismo|"
                            r"confer|semin|encontro|rede|c[eé]lula|miss[oõ]es|santa|consagra|adora[cç]|"
                            r"vit[oó]ria|cura|liberta|clamor|jejum|madrugada|congresso|retiro", re.I)


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def normaliza_nome(s):
    s = RE_TITULO.sub("", s or "")
    s = sem_acento(s).lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return " ".join(s.split())


def _mes_no_texto(linha):
    base = sem_acento(linha).lower()
    for i, m in enumerate(MESES):
        if sem_acento(m).lower() in base:
            return i + 1
    return None


RE_ROTULO = re.compile(r"\b(?:pregador(?:\s*\(a\)|a|es)?|preletor(?:\s*\(a\)|a|es)?|palavra|ministra[çc][aã]o|"
                       r"ministrante|preleitor)\s*:?\s*", re.I)
RE_DIA_MES = re.compile(r"\b(\d{1,2})\s+de\s+(janeiro|fevereiro|mar[cç]o|abril|maio|junho|julho|agosto|setembro|"
                        r"outubro|novembro|dezembro)\b(?:\s+de\s+\d{4})?", re.I)
RE_TEM_TITULO = re.compile(r"(?:^|\s)" + TITULOS + r"\s+[A-ZÀ-Ú]", re.I)
RE_MES_ANO = re.compile(r"\b(janeiro|fevereiro|mar[cç]o|abril|maio|junho|julho|agosto|setembro|outubro|"
                        r"novembro|dezembro)\b(?:\s*(?:de|/|-|–)?\s*(\d{4}))?", re.I)


def ler_agenda(texto, mes, ano, info=None):
    """Transforma o texto colado em linhas {data, horario, culto, nome}.
    Se a agenda disser o mês/ano (ex.: 'NOVEMBRO 2026'), usa esse mês/ano e avisa em info."""
    linhas = []
    mes_atual = mes
    contexto = {"horario": "", "culto": ""}
    for bruta in texto.splitlines():
        linha = bruta.strip().strip("*_~").strip()
        linha = re.sub(r"^[^\w(]+", "", linha)  # emojis e marcadores no começo
        linha = RE_ROTULO.sub("", linha).strip()
        if not linha:
            continue
        if not RE_DATA.search(linha) and not RE_DIA_MES.search(linha) and not RE_TEM_TITULO.search(linha):
            mm = RE_MES_ANO.search(linha)
            if mm:  # linha de título tipo "ESCALA DE PREGAÇÃO – NOVEMBRO 2026"
                mes_atual = _mes_no_texto(mm.group(1)) or mes_atual
                if mm.group(2):
                    ano = int(mm.group(2))
                if info is not None:
                    info["mes"], info["ano"] = mes_atual, ano
                continue
        resto = linha
        data = None
        m = RE_DATA.search(resto)
        if m:
            d, mm = int(m.group(1)), int(m.group(2))
            yy = m.group(3)
            yy = int(yy) + (2000 if yy and len(yy) == 2 else 0) if yy else ano
            if 1 <= d <= 31 and 1 <= mm <= 12:
                data = (d, mm, yy)
                resto = resto[:m.start()] + " " + resto[m.end():]
        if not data:
            m = RE_DIA_MES.search(resto)  # "07 de dezembro"
            if m:
                data = (int(m.group(1)), _mes_no_texto(m.group(2)) or mes_atual, ano)
                resto = resto[:m.start()] + " " + resto[m.end():]
        if not data:
            m = RE_DIA.search(resto) or re.match(r"^(\d{1,2})(?=\s|[\-–—:|.)]|$)(?!\s*(?:h|hs|:)\d)", resto)
            if m and 1 <= int(m.group(1)) <= 31:
                data = (int(m.group(1)), mes_atual, ano)
                resto = resto[:m.start()] + " " + resto[m.end():]

        horario = ""
        m = RE_HORA.search(resto)
        if m:
            h, mi = int(m.group(1)), m.group(2)
            if h < 24:
                horario = "%dh%s" % (h, mi if mi and mi != "00" else "")
                resto = resto[:m.start()] + " " + resto[m.end():]
        resto = RE_SEMANA.sub(" ", resto)
        resto = re.sub(r"^\W+|\W+$", "", resto.strip())

        partes = [p.strip(" ,.;()") for p in RE_SEP.split(resto) if p and p.strip(" ,.;()")]
        culto = ""
        com_titulo = [p for p in partes if RE_TITULO.match(p + " ")]
        nome = " e ".join(com_titulo)  # vários preletores separados por "-" viram "A e B"
        for p in partes:
            if p not in com_titulo and not culto and PALAVRAS_CULTO.search(p):
                culto = p
        sobra = [p for p in partes if p not in com_titulo and p != culto]
        if not nome and sobra:
            nome = sobra.pop()
        if not culto and sobra:
            culto = sobra.pop(0)
        extra = " ".join(sobra)

        tem_titulo = bool(nome and RE_TITULO.match(nome + " "))
        if data:
            linhas.append({"data": "%02d/%02d/%04d" % (data[0], data[1], data[2]),
                           "horario": horario or contexto["horario"], "culto": culto or contexto["culto"],
                           "nome": nome, "extra": extra})
        elif (horario or culto or (nome and not linhas)) and not tem_titulo and (not linhas or linhas[-1]["nome"]):
            # cabeçalho tipo "Domingos – Culto | 19h": vale para as próximas linhas
            if horario:
                contexto["horario"] = horario
            if culto or (nome and not linhas):
                contexto["culto"] = culto or nome
        elif linhas and (nome or culto or horario):
            # linha de continuação: completa o último culto
            ult = linhas[-1]
            if horario and not ult["horario"]:
                ult["horario"] = horario
            if culto and not ult["culto"]:
                ult["culto"] = culto
            if nome and not ult["nome"]:
                ult["nome"] = nome
            elif nome:
                ult["extra"] = (ult["extra"] + " " + nome).strip()
    return linhas


def campos(linha):
    """Todos os valores que um template pode usar, ex: {nome}, {semana_curta}."""
    c = {k: (linha.get(k) or "") for k in ("horario", "culto", "nome", "extra")}
    try:
        d = dt.datetime.strptime(linha.get("data", ""), "%d/%m/%Y").date()
    except ValueError:
        d = None
    if d:
        c.update({
            "data": d.strftime("%d/%m"), "data_completa": d.strftime("%d/%m/%Y"),
            "dia": d.strftime("%d"), "dia_num": str(d.day),
            "mes": MESES[d.month - 1], "mes_num": "%02d" % d.month, "mes_curto": MESES[d.month - 1][:3],
            "ano": str(d.year),
            "semana": SEMANA[d.weekday()], "semana_longa": SEMANA_LONGA[d.weekday()],
            "semana_curta": SEMANA[d.weekday()][:3],
        })
        semana_mes = (d.day - 1) // 7 + 1
        c["semana_do_mes"] = "%dº" % semana_mes
    c["culto_inicio"], c["culto_fim"] = dividir_culto(c["culto"])
    pres = [campos_preletor(n) for n in separar_preletores(c["nome"])]
    c.update(pres[0] if pres else campos_preletor(""))
    c["nome"] = " e ".join(p["nome"] for p in pres)  # {nome} sem número = todos
    c["preletores"] = pres
    return c


def dividir_culto(culto):
    """Título em 2 partes para artes tipo 'CULTO DE' / 'ADORAÇÃO'.
    'Culto com Amigo' -> ('Culto com', 'Amigo'); 'Santa Ceia' -> ('Culto de', 'Santa Ceia');
    com '|' a divisão é manual: 'Noite de | Louvor'."""
    culto = " ".join((culto or "").split())
    if "|" in culto:
        a, b = culto.split("|", 1)
        return a.strip(), b.strip()
    p = culto.split()
    if not p:
        return "", ""
    if sem_acento(p[0]).lower() == "culto":
        if len(p) >= 3 and sem_acento(p[1]).lower() in ("de", "da", "do", "das", "dos", "com", "em", "na", "no", "para", "pela", "pelo"):
            return " ".join(p[:2]), " ".join(p[2:])
        return p[0], " ".join(p[1:])
    return "Culto de", culto


RE_SEP_PRELETOR = re.compile(r"\s*(?:&|\+|/|;|,|\s-\s)\s*|\s+e\s+(?=" + TITULOS + r"\s)", re.I)


def separar_preletores(nome):
    """'Pr. João e Pra. Maria' -> ['Pr. João', 'Pra. Maria']."""
    return [p.strip(" .-") for p in RE_SEP_PRELETOR.split(nome or "") if p and p.strip(" .-")]


def campos_preletor(nome):
    """Campos de um preletor. nome_linhas = 'CARGO PRIMEIRO' / 'RESTO DO NOME'."""
    nome = " ".join((nome or "").split())
    m = RE_TITULO.match(nome + " ")
    cargo = m.group(1).strip() if m else ""
    sem = nome[m.end():].strip() if m else nome
    partes = sem.split()
    primeiro = partes[0] if partes else ""
    sobrenome = " ".join(partes[1:])
    linha1 = (cargo + " " + primeiro).strip()
    return {"nome": nome, "cargo": cargo, "titulo": cargo, "nome_sem_titulo": sem,
            "primeiro_nome": primeiro, "sobrenome": sobrenome,
            "nome_linhas": linha1 + ("\n" + sobrenome if sobrenome else "")}


# ---------- Regras escritas na descrição do template ----------
ORDINAIS = {"primeiro": 1, "primeira": 1, "1": 1, "segundo": 2, "segunda": 2, "2": 2,
            "terceiro": 3, "terceira": 3, "3": 3, "quarto": 4, "quarta": 4, "4": 4,
            "quinto": 5, "quinta": 5, "5": 5, "ultimo": -1, "ultima": -1}
DIAS = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6}
RE_REGRA = re.compile(
    r"(primeir[oa]|segund[oa]|terceir[oa]|quart[oa]|quint[oa]|[uú]ltim[oa]|[1-5])\s*[ºª°o]?\s*"
    r"(segunda|ter[cç]a|quarta|quinta|sexta|s[aá]bado|domingo)(?:-feira)?"
    r"[^\-–—:=>\n/]*?(?:\([^)]*\))?\s*(?:[-–—:=]+>?|→)\s*([^/\n;]+)", re.I)


def ler_regras(texto):
    """'PRIMEIRO DOMINGO DO MÊS - CULTO DE ADORAÇÃO / ...' -> [{ordem, dia, culto}]."""
    regras = []
    for m in RE_REGRA.finditer(texto or ""):
        ordem = ORDINAIS.get(sem_acento(m.group(1)).lower())
        dia = DIAS.get(sem_acento(m.group(2)).lower())
        culto = m.group(3).strip(" .-–—")
        if ordem and dia is not None and culto:
            regras.append({"ordem": ordem, "dia": dia, "culto": culto})
    return regras


def regra_para(data, regras):
    """Devolve o culto da regra que vale para a data (dd/mm/aaaa), ou None."""
    try:
        d = dt.datetime.strptime(data, "%d/%m/%Y").date()
    except (ValueError, TypeError):
        return None
    ordem = (d.day - 1) // 7 + 1
    ultimo = (d + dt.timedelta(days=7)).month != d.month
    for r in regras:
        if r["dia"] == d.weekday() and (r["ordem"] == ordem or (r["ordem"] == -1 and ultimo)):
            return r["culto"]
    return None


def descrever_regra(r):
    nomes = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
    ordem = "último" if r["ordem"] == -1 else "%dº" % r["ordem"]
    return "%s %s do mês → %s" % (ordem, nomes[r["dia"]], r["culto"])


GENERICOS = {"", "culto", "cultos", "culto de domingo", "culto domingo"}


def culto_generico(culto):
    return normaliza_nome(culto) in GENERICOS


RE_PH = re.compile(r"\{\s*(?:(\d+)\.)?([a-z_]+)\s*(?:\|\s*([a-z]+))?\s*\}", re.I)


def preencher(modelo, linhas_por_slot, gerais):
    """Troca {campo}, {2.campo} e {campo|maiusculo} pelos valores."""
    vazio = [False]
    campo_vazio = [False]

    def troca(m):
        slot, nome, filtro = m.group(1), m.group(2).lower(), (m.group(3) or "").lower()
        fonte = linhas_por_slot.get(int(slot)) if slot else gerais
        if fonte is None:
            vazio[0] = True
            return ""
        v = fonte.get(nome, "")
        if not v:
            campo_vazio[0] = True
        if filtro in ("maiusculo", "upper", "caixa_alta"):
            v = v.upper()
        elif filtro in ("minusculo", "lower"):
            v = v.lower()
        elif filtro in ("titulo", "title"):
            v = " ".join(w.capitalize() if len(w) > 2 else w.lower() for w in v.split())
        return v

    texto = RE_PH.sub(troca, modelo)
    if campo_vazio[0]:
        # campo vazio deixa separador sobrando: "29 DE NOVEMBRO - " -> "29 DE NOVEMBRO"
        linhas = []
        for ln in texto.split("\n"):
            ln = re.sub(r"(\s*[-–—|•·,/]\s*){2,}", " - ", ln)
            ln = re.sub(r"^\s*[-–—|•·,/]\s*|\s*[-–—|•·,/]\s*$", "", ln)
            linhas.append(" ".join(ln.split()))
        texto = "\n".join(linhas)
    return texto, vazio[0]


def slots_usados(modelo):
    return {int(m.group(1)) for m in RE_PH.finditer(modelo or "") if m.group(1)}


EXT_FOTO = (".png", ".jpg", ".jpeg", ".psd", ".tif", ".tiff", ".webp")


def arquivos_de_fotos(pasta):
    """Todas as fotos do banco, inclusive nas subpastas (menos _originais, _lixeira, .miniaturas)."""
    if not os.path.isdir(pasta):
        return []
    out = []
    for raiz, dirs, arqs in os.walk(pasta):
        dirs[:] = sorted(d for d in dirs if not d.startswith(("_", ".")))
        for a in sorted(arqs):
            if os.path.splitext(a)[1].lower() in EXT_FOTO:
                out.append(os.path.join(raiz, a))
    return out


def achar_foto(nome, pasta):
    alvo = normaliza_nome(nome)
    if not alvo:
        return ""
    tokens = set(alvo.split())
    melhor, melhor_pontos = "", 0
    for caminho in arquivos_de_fotos(pasta):
        base = os.path.splitext(os.path.basename(caminho))[0]
        n = normaliza_nome(base)
        if n == alvo:
            return caminho
        t = set(n.split())
        if t and t <= tokens:
            pontos = len(t) * 10 + (5 if n.split()[0] == alvo.split()[0] else 0)
            if pontos > melhor_pontos:
                melhor, melhor_pontos = caminho, pontos
    # exige pelo menos 2 palavras em comum, ou o nome inteiro ser 1 palavra
    if melhor and (melhor_pontos >= 20 or len(tokens) == 1):
        return melhor
    return ""
