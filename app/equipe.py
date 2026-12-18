"""A equipe do Replicador de Agenda.

Cada arte passa por três gerentes, nesta ordem:
  * Gerente de Criação  — decide o que vai em cada camada. Cada camada tem um TIPO
    (data, horário, localização, preletor...) e só recebe informação daquele tipo.
  * Gerente de Design   — cuida da composição da arte: fotos do mesmo tamanho,
    pregador sozinho centralizado, foto sem cobrir título/data, nome longe do rosto.
    (A parte que mexe nas camadas fica em design.py.)
  * Gerente de Revisão  — confere o resultado antes de entregar e aponta o que precisa
    de atenção.
Tudo por regras fixas: nada é enviado para fora do computador.
"""
import re

import agenda

CAMPOS_DATA = {"data", "dia", "dia_num", "mes", "mes_num", "mes_curto", "ano",
               "semana", "semana_longa", "semana_curta", "semana_do_mes"}
CAMPOS_SEMANA = {"semana", "semana_longa", "semana_curta", "semana_do_mes"}
CAMPOS_PRELETOR = {"nome", "nome_linhas", "cargo", "titulo", "primeiro_nome", "sobrenome", "nome_sem_titulo"}
CAMPOS_TITULO = {"culto", "culto_inicio", "culto_fim"}

# tipo de informação de cada camada de texto
PAPEIS = {
    "data": {"nome": "Data", "campos": CAMPOS_DATA, "padrao": "{dia_num} DE {mes|maiusculo}"},
    "horario": {"nome": "Horário", "campos": {"horario"}, "padrao": "{horario|maiusculo}"},
    "data_horario": {"nome": "Data e horário", "campos": CAMPOS_DATA | {"horario"},
                     "padrao": "{dia_num} DE {mes|maiusculo} - {horario|maiusculo}"},
    "semana": {"nome": "Dia da semana", "campos": CAMPOS_SEMANA, "padrao": "{semana_longa|minusculo}"},
    "titulo": {"nome": "Título do culto", "campos": CAMPOS_TITULO, "padrao": "{culto|maiusculo}"},
    "preletor": {"nome": "Preletor", "campos": CAMPOS_PRELETOR, "padrao": "{1.nome_linhas|maiusculo}"},
    "local": {"nome": "Localização", "campos": {"local", "unidade"}, "padrao": "{local|maiusculo}\n{unidade|maiusculo}"},
    "livre": {"nome": "Personalizado", "campos": None, "padrao": ""},
}
# tipos que o design protege (a foto não pode cobrir)
PROTEGIDOS = {"data", "horario", "data_horario", "semana", "titulo", "local"}

RE_HORA = re.compile(r"\b\d{1,2}\s*(?:h|:)\s*\d{0,2}\s*h?\b", re.I)
RE_SO_HORA = re.compile(r"^\s*\d{1,2}\s*(?:h|:)\s*\d{0,2}\s*(?:h|hs)?\s*$", re.I)
RE_MES = re.compile(r"\b(janeiro|fevereiro|mar[cç]o|abril|maio|junho|julho|agosto|setembro|outubro|"
                    r"novembro|dezembro|jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)\b", re.I)
RE_DATA_NUM = re.compile(r"\b\d{1,2}\s*[/.]\s*\d{1,2}\b")


def campos_do_modelo(modelo):
    return {m.group(2).lower() for m in agenda.RE_PH.finditer(modelo or "")}


def papel_sugerido(camada):
    """Tipo de informação pelo que a camada já usa (ou pelo nome do grupo, se ainda não usa nada)."""
    campos = campos_do_modelo(camada.get("modelo"))
    if not campos:
        caminho = agenda.sem_acento(camada.get("path", "")).lower()
        if re.search(r"\b(localiza|endere|local)", caminho):
            return "local"
        return ""
    for p in ("preletor", "titulo", "local", "horario", "semana", "data", "data_horario"):
        if campos <= PAPEIS[p]["campos"]:
            return p
    return "livre"


def papel_da_camada(camada):
    p = camada.get("papel")
    if p is None or (p and p not in PAPEIS):
        return papel_sugerido(camada)
    return p


def campos_proibidos(camada):
    """Campos que o modelo usa mas não combinam com o tipo da camada."""
    papel = papel_da_camada(camada)
    permitidos = PAPEIS.get(papel, {}).get("campos")
    if not papel or permitidos is None:
        return set()
    return campos_do_modelo(camada.get("modelo")) - permitidos


def conferir_template(tpl):
    """Avisos para o editor: camada de data com horário dentro, etc."""
    avisos = []
    for c in tpl.get("camadas", []):
        if c.get("kind") != "text":
            continue
        papel = papel_da_camada(c)
        grupo = agenda.sem_acento(c.get("path", "")).lower()
        if c.get("modelo") and re.search(r"\b(localiza|endere)", grupo) and papel not in ("local", "livre"):
            avisos.append({"id": c["id"], "msg": "“%s” está no grupo de localização, mas recebe %s." % (
                c["name"][:40], PAPEIS.get(papel, {}).get("nome", "outra coisa").lower())})
        if not c.get("modelo"):
            amostra = c.get("name", "")
            if RE_MES.search(amostra) and re.search(r"\d", amostra) or RE_SO_HORA.match(amostra):
                avisos.append({"id": c["id"], "msg": "“%s” parece data/horário, mas não está marcada para mudar: "
                               "vai sair igual em todas as artes." % amostra[:40]})
            continue
        ruins = campos_proibidos(c)
        if ruins:
            avisos.append({"id": c["id"], "msg": "“%s” é de %s, mas usa %s." % (
                c["name"], PAPEIS[papel_da_camada(c)]["nome"],
                ", ".join("{%s}" % r for r in sorted(ruins)))})
    return avisos


# ---------------- Gerente de Criação ----------------

def criar_texto(camada, por_slot, gerais):
    """Valor de uma camada de texto. Respeita o tipo: tira o que não é daquele tipo.
    Devolve (valor, faltou_slot, pular, notas)."""
    notas = []
    papel = papel_da_camada(camada)
    modelo = camada.get("modelo") or ""
    ruins = campos_proibidos(camada)
    if ruins:
        # vira um campo vazio: o preencher limpa o separador que sobrar ("29 DE NOVEMBRO - ")
        modelo = agenda.RE_PH.sub(lambda m: "{__vazio}" if m.group(2).lower() in ruins else m.group(0), modelo)
        notas.append("Na camada “%s” (%s) tirei %s, que não é %s." % (
            camada["name"], PAPEIS[papel]["nome"], ", ".join("{%s}" % r for r in sorted(ruins)),
            PAPEIS[papel]["nome"].lower()))
    valor, faltou = agenda.preencher(modelo, por_slot, gerais)
    if papel == "local" and not valor.strip():
        notas.append("Localização sem endereço cadastrado para a unidade: mantive o texto do PSD.")
        return "", faltou, True, notas
    return valor, faltou, False, notas


# ---- observações: entende frases do dia a dia ----
# o que pode ser trocado, e as palavras que a pessoa usa para cada coisa
OBS_CHAVES = [
    ("local", r"localiza[cç](?:ao|oes)|local|endere[cç]os?|lugar"),
    ("unidade", r"unidade|igreja|sede|congrega[cç]ao"),
    ("horario", r"hor[aá]rios?|horas?"),
    ("data", r"data"),
    ("culto", r"t[ií]tulo(?:\s+d[oa]\s+(?:culto|arte))?|nome do culto|tema|evento"),
    ("culto", r"culto(?=\s*[:=])"),  # "culto: …" só com dois-pontos ("culto de adoração" é texto normal)
    ("nome", r"preletor(?:a|es)?|pregador(?:a|es)?|ministrante|quem prega|quem vai pregar"),
]
OBS_NOMES = {"local": "localização", "unidade": "unidade", "horario": "horário", "data": "data",
             "culto": "título", "nome": "preletor"}
_VERBO = (r"(?:alter\w*|mud\w*|troc\w*|coloc\w*|bot\w*|p[oô]r|ponha|p[oõ]e|us\w*|deix\w*|substitu\w*|"
          r"atualiz\w*|corrig\w*|defin\w*|escrev\w*|mudan[cç]a|altera[cç]ao|troca|corre[cç]ao)")
_ARTIGO = r"(?:(?:o|a|os|as|de|da|do|no|na)\s+)*"
_RESTO_CHAVE = r"(?:\s+(?:d[oa]s?|de)\s+(?:culto|arte|artes|evento|story|stories))?"
_LIGA = r"(?:\s*[:=–—-]\s*|\s+(?:para|pra|pro|p/|por|como|sera|vai ser|fica|ficar|e|sendo)\s*[:\-]?\s*|\s+)"
RE_OBS = [(campo, re.compile(r"^(?:(?:por favor|favor|pf|pfv)\s*,?\s*)?(?:%s\s+)?%s(?:%s)%s%s(?P<v>.+)$" % (
    _VERBO, _ARTIGO, chave, _RESTO_CHAVE, _LIGA), re.I)) for campo, chave in OBS_CHAVES]
RE_OBS_SEM = re.compile(r"^(?:%s\s+)?(?:sem|tir\w*|remov\w*|apag\w*|nao\s+(?:colocar|por|usar|mostrar))\s+%s"
                        r"(hor[aá]rios?|horas?)\s*\.?$" % (_VERBO, _ARTIGO), re.I)
# "15/11 - local: …", "dia 15: horário 18h", "no dia 7/1, título …" → vale só para aquele dia
RE_OBS_DIA = re.compile(r"^(?:(?:no|na|para o|pro|pra)\s+)?(?:dia\s+)?(\d{1,2})(?:\s*[/.]\s*(\d{1,2})(?:\s*[/.]\s*\d{2,4})?)?"
                        r"(?!\s*(?:h|hs|horas?|:)\s*\d)(?!\d)(?:\s*[:\-–—,)]\s*|\s+)(?P<r>\D.*)$", re.I)


def dia_da_observacao(parte):
    """Se a observação começa com um dia ("15/11 - …"), devolve ((dia, mes|None), resto)."""
    m = RE_OBS_DIA.match(parte.strip())
    if not m:
        return None, parte
    dia, mes = int(m.group(1)), (int(m.group(2)) if m.group(2) else None)
    if not 1 <= dia <= 31 or (mes is not None and not 1 <= mes <= 12):
        return None, parte
    return (dia, mes), m.group("r").strip()


def partes_observacao(texto):
    return [p.strip(" -•*\t.") for p in re.split(r"[\n;]+", texto or "") if p.strip(" -•*\t.")]


def _valor_obs(v):
    v = v.strip().strip("\"'“”‘’").strip()
    return re.sub(r"\s*\.$", "", v)


def ler_instrucao(p):
    """Uma frase → (campo, valor) ou (None, None). Ex.: 'alterar a localização para Rua X' → ('local', 'Rua X')."""
    import unicodedata
    p = unicodedata.normalize("NFC", p)
    base = agenda.sem_acento(p)  # mesmo tamanho do original: dá para recortar o valor com as posições
    if RE_OBS_SEM.match(base):
        return "sem_horario", ""
    if RE_SO_HORA.match(base) or re.match(r"^(?:as|a partir das)\s+\d{1,2}\s*(?:h|:)\s*\d{0,2}\s*h?$", base, re.I):
        return "horario", re.sub(r"^(?:às|as|a partir das)\s+", "", p.strip(), flags=re.I)  # só "19H00" = horário
    for campo, rx in RE_OBS:
        m = rx.match(base)
        if m and m.group("v").strip():
            v = _valor_obs(p[m.start("v"):m.end("v")])
            if v:
                return campo, v
    return None, None


def aplicar_observacoes(linha, texto, so_gerais=False):
    """Aplica as observações numa linha da agenda, com fidelidade. Entende, por exemplo:
         localização: Rua X, 10   |  alterar a localização para Rua X   |  endereço Rua X
         horário: 18h  |  mudar horário pra 18h  |  sem horário
         título: Culto de Missões  |  trocar o título para …
         preletor: Pr. Fulano  |  data: 16/01  |  unidade: Saracuruna
         15/11 - local: …  (vale só para o dia 15/11)
       Uma instrução que começa com um dia só vale para o culto daquele dia.
       O que não for instrução fica anotado para a Revisão conferir.
    Devolve (aplicadas, nao_entendidas, dias_usados)."""
    aplicadas, resto, usados = [], [], set()
    data = linha.get("data") or ""
    try:
        d0, m0 = int(data[:2]), int(data[3:5])
    except ValueError:
        d0 = m0 = None
    for parte in partes_observacao(texto):
        dia, p = dia_da_observacao(parte)
        if dia:
            if so_gerais or d0 is None or dia[0] != d0 or (dia[1] and dia[1] != m0):
                continue  # é de outro dia
            usados.add(parte)
        campo, v = ler_instrucao(p)
        if campo == "sem_horario":
            linha["horario"] = ""
            linha["_sem_horario"] = True
            aplicadas.append("sem horário")
        elif campo == "culto":
            linha["culto"] = v
            linha["_culto_fixo"] = True
            aplicadas.append("título → %s" % v)
        elif campo == "horario":
            linha["horario"] = v
            linha.pop("_sem_horario", None)
            aplicadas.append("horário → %s" % v)
        elif campo == "local":
            linha["local"] = v
            linha["_local_obs"] = True
            aplicadas.append("localização → %s" % v)
        elif campo == "unidade":
            linha["unidade"] = v
            aplicadas.append("unidade → %s" % v)
        elif campo == "nome":
            linha["nome"] = v
            linha["_nome_mudou"] = True
            aplicadas.append("preletor → %s" % v)
        elif campo == "data":
            m = re.match(r"^(\d{1,2})\s*[/.\-]\s*(\d{1,2})(?:\s*[/.\-]\s*(\d{2,4}))?$", v)
            if m and data:
                ano = m.group(3) or data[6:]
                ano = ("20" + ano) if len(ano) == 2 else ano
                linha["data"] = "%02d/%02d/%s" % (int(m.group(1)), int(m.group(2)), ano)
                aplicadas.append("data → %s" % linha["data"])
            else:
                resto.append(parte)
        else:
            resto.append(parte)
    return aplicadas, resto, usados


def _norm(s):
    return re.sub(r"[^a-z0-9]+", "", agenda.sem_acento(s or "").lower())


def conferir_observacoes(tpl, valores, aplicadas):
    """Revisão: cada observação aplicada precisa aparecer na arte, na camada do tipo certo."""
    av = []
    camadas = {c["id"]: c for c in tpl.get("camadas", [])}
    por_papel = {}
    for cid, v in valores.items():
        c = camadas.get(cid)
        if c:
            por_papel.setdefault(papel_da_camada(c), []).append(v or "")
    onde = {"localização": ["local"], "horário": ["horario", "data_horario"], "título": ["titulo"],
            "preletor": ["preletor"], "data": ["data", "data_horario"], "unidade": ["local"]}
    for a in aplicadas:
        if " → " not in a:
            continue
        chave, valor = a.split(" → ", 1)
        papeis = onde.get(chave)
        if not papeis:
            continue
        textos = [v for p in papeis for v in por_papel.get(p, [])]
        if not textos:
            av.append("Você pediu %s “%s”, mas este template não tem camada de %s marcada — "
                      "marque o Tipo da camada no editor do template." % (chave, valor, PAPEIS[papeis[0]]["nome"].lower()))
            continue
        tudo = _norm(" ".join(textos))
        alvo = _norm(valor)
        if chave == "data":
            alvo = _norm(str(int(valor[:2])))
        if chave == "preletor":  # o nome vai em 2 linhas e às vezes sem o cargo
            alvo = _norm(agenda.normaliza_nome(valor))
        if alvo and alvo not in tudo:
            av.append("A observação “%s: %s” não apareceu na arte. Confira." % (chave, valor))
    return av


# ---------------- Gerente de Revisão ----------------

def revisar_valor(camada, valor):
    """Confere se o texto que vai na camada é do tipo certo."""
    papel = papel_da_camada(camada)
    v = (valor or "").strip()
    nome = camada["name"]
    av = []
    if papel == "data":
        if not v:
            av.append("Data vazia em “%s”." % nome)
        elif RE_HORA.search(v) and not RE_MES.search(v) and not RE_DATA_NUM.search(v):
            av.append("A camada de data “%s” ficou com horário: “%s”." % (nome, v))
        elif RE_HORA.search(re.sub(RE_DATA_NUM, "", v)):
            av.append("A camada de data “%s” tem horário junto: “%s”." % (nome, v))
    elif papel == "horario":
        if not v:
            av.append("Sem horário em “%s” (a agenda não informou)." % nome)
        elif not RE_SO_HORA.match(v):
            av.append("A camada de horário “%s” não ficou só com horário: “%s”." % (nome, v))
    elif papel == "data_horario":
        if not RE_HORA.search(v):
            av.append("Sem horário na data (“%s”): a agenda não informou." % v)
    elif papel == "local":
        if RE_HORA.search(v) or RE_DATA_NUM.search(v):
            av.append("A localização “%s” tem data ou horário: “%s”." % (nome, v))
    elif papel == "preletor":
        if re.search(r"\d", v):
            av.append("O nome do preletor tem números: “%s”." % v.replace("\n", " "))
    elif papel == "titulo":
        if not v:
            av.append("Título vazio em “%s”." % nome)
        elif re.search(r"\d", v):
            av.append("O título tem números: “%s”." % v)
    return av


def conferir_arte(tpl, medidas, sozinho, fonte=None, alvo=None, tolerancia=0.10):
    """Gerente de Revisão: MEDE a arte pronta (posições finais que o motor devolveu) e confere
    se o que o Design se propôs aconteceu de verdade. Nada aqui é suposição: tudo vem das medidas.
    Devolve (conferido, problemas): conferido = linhas "✓ …"/"✗ …" do que foi verificado;
    problemas = o que precisa da atenção da pessoa."""
    conf, prob = [], []
    if not medidas:
        return conf, ["O motor não devolveu as medidas da arte: não deu para conferir o design."]
    W = medidas.get("W") or tpl.get("largura") or 1080
    camadas = {c["id"]: c for c in tpl.get("camadas", [])}
    textos = [(t, camadas[t["id"]]) for t in medidas.get("textos", []) if t["id"] in camadas]

    def nome_texto(c):
        papel = papel_da_camada(c)
        return PAPEIS[papel]["nome"].lower() if papel in PAPEIS and papel != "livre" else "“%s”" % c["name"][:30]

    for t, c in textos:
        b0, b = c.get("bounds") or [0, 0, W, 0], t["b"]
        if b0[0] >= -2 and b0[2] <= W + 2 and (b[0] < -2 or b[2] > W + 2):
            prob.append("O texto de %s ficou saindo da arte." % nome_texto(c))
        if t.get("escala", 100) < 70:
            prob.append("O texto de %s precisou ser reduzido para %d%% para caber." % (nome_texto(c), t["escala"]))

    def marca(ok, texto):
        conf.append(("✓ " if ok else "✗ ") + texto)
        if not ok:
            prob.append(texto)

    pes = [p for p in medidas.get("pessoas", []) if p.get("cab") and p["cab"].get("lw")]
    for p in pes:
        h, quem = p["cab"], p.get("nome") or "o pregador"
        pct = h["lw"] / W
        if alvo:
            ok = abs(pct - alvo) <= alvo * tolerancia
            marca(ok, "Rosto de %s com %d%% da largura da arte (padrão: %d%%)." % (quem, round(pct * 100), round(alvo * 100))
                  if ok else "Rosto de %s ficou com %d%% da largura, fora do padrão de %d%%." % (quem, round(pct * 100), round(alvo * 100)))
        if sozinho:
            desvio = abs(h["cx"] - W / 2)
            marca(desvio <= W * 0.03, "%s no centro da arte (desvio de %d px)." % (quem, desvio)
                  if desvio <= W * 0.03 else "%s não ficou no centro (desvio de %d px)." % (quem, desvio))
        # cabeça x textos de cima (data/horário/título/local): espaço medido
        acima = []
        for t, c in textos:
            b = t["b"]
            if papel_da_camada(c) in PROTEGIDOS and b[0] < h["r"] and b[2] > h["l"] and (b[1] + b[3]) / 2 < h["b"]:
                acima.append((h["t"] - b[3], c))
        if acima:
            folga, c = min(acima, key=lambda x: x[0])
            marca(folga >= 0, "Cabeça de %s a %d px abaixo do texto de %s." % (quem, folga, nome_texto(c))
                  if folga >= 0 else "A cabeça de %s está %d px por cima do texto de %s." % (quem, -folga, nome_texto(c)))
            if folga > 120:
                prob.append("A foto de %s é curta embaixo (corta na cintura) e precisou descer para não ficar "
                            "“flutuando”: a cabeça ficou %d px abaixo do texto de %s. Uma foto com mais corpo "
                            "fica melhor." % (quem, folga, nome_texto(c)))
        # nenhum texto em cima do rosto
        em_cima = [c for t, c in textos if t["b"][0] < h["r"] and t["b"][2] > h["l"] and t["b"][1] < h["b"]
                   and t["b"][3] > max(h["t"], h.get("ft", h["t"])) and (papel_da_camada(c) in PROTEGIDOS or papel_da_camada(c) == "preletor")]
        marca(not em_cima, "Nenhum texto em cima do rosto de %s." % quem if not em_cima else
              "O texto de %s ficou em cima do rosto de %s." % (", ".join(nome_texto(c) for c in em_cima), quem))
        orig = (fonte or {}).get(p.get("foto"), {}).get("px")
        if orig and h["lw"] > orig * 1.25:
            prob.append("A foto de %s foi ampliada além da resolução dela e pode ficar sem nitidez. "
                        "Se tiver, use uma foto maior." % quem)
    if len(pes) == 2:
        a, b = pes[0]["cab"], pes[1]["cab"]
        dif = max(a["lw"], b["lw"]) / min(a["lw"], b["lw"]) - 1
        marca(dif <= tolerancia, "Os dois rostos do mesmo tamanho (diferença de %d%%)." % round(dif * 100)
              if dif <= tolerancia else "Os rostos ficaram com tamanhos diferentes (%d%%)." % round(dif * 100))
        cobre = a["l"] < b["r"] and b["l"] < a["r"] and a["t"] < b["b"] and b["t"] < a["b"]
        marca(not cobre, "Um rosto não cobre o outro." if not cobre else "Um rosto ficou cobrindo o outro.")
    return conf, prob
