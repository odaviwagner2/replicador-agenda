"""Gerente de Design (roda no motor próprio, sem Photoshop).

1) fotos do tamanho padrão: o ROSTO de todos os preletores com a mesma largura, cabeça logo abaixo
   do texto de cima (data/título) e o corpo saindo pelo pé da arte
2) a foto não sobe por cima de título, data, horário e localização
2b) dupla: cabeças na mesma altura
3) pregador sozinho: rosto no meio da arte (o nome vai junto)
4) nome nunca em cima do rosto
5) dois pregadores: um rosto não cobre o outro
Devolve as ações feitas e as medidas finais (para o Gerente de Revisão).
"""

GAP, MARGEM, MAXMOVE = 26, 40, 170


def gerente_design(doc, job, escalas, warnings):
    W, H = doc.W, doc.H
    D = job["design"]
    rel = {"W": W, "acoes": [], "textos": [], "pessoas": []}

    def cab(P):
        b = doc.bounds(P["foto"])
        w, h, c = b[2] - b[0], b[3] - b[1], P["cabeca"]
        return {"l": b[0] + c["l"] * w, "r": b[0] + c["r"] * w, "t": b[1] + c["t"] * h, "b": b[1] + c["b"] * h,
                "cx": b[0] + c["cx"] * w, "lw": (c.get("lw") or (c["r"] - c["l"])) * w}

    def nomes_de(P):
        return [n for n in P.get("nomes", []) if doc.visivel(n)]

    def mover(i, dx, dy):
        doc.objeto(i).translate(dx, dy)

    ps = [P for P in D.get("pessoas", []) if doc.visivel(P["foto"])]
    protegidos = [t for t in D.get("protegidos", []) if doc.visivel(t)]
    sozinho = bool(job.get("sozinho"))
    try:
        # 1) preletor GRANDE e bem visível, rosto no tamanho alvo
        if ps:
            FOLGA = D.get("folgaTopo") or 34
            alvo = (D.get("rostoDupla") or 0.18 if len(ps) > 1 else D.get("rostoSolo") or 0.25) * W
            nomes_todos = {n for P in ps for n in P.get("nomes", [])}
            for P in ps:
                h0 = cab(P)
                if not h0["lw"]:
                    continue
                base0 = doc.bounds(P["foto"])[3]
                meia = max(alvo * 1.6, W * 0.22)
                x0 = x1 = h0["cx"]
                if sozinho:
                    x0, x1 = min(x0, W / 2), max(x1, W / 2)
                teto = 0
                for t in protegidos:
                    bt = doc.bounds(t)
                    acima = (bt[1] + bt[3]) / 2 < (h0["t"] + h0["b"]) / 2
                    cruza = bt[0] < x1 + meia and bt[2] > x0 - meia
                    if acima and cruza and bt[3] > teto:
                        teto = bt[3]
                if teto:
                    topo = teto + FOLGA
                else:
                    teto2 = 0
                    for t in D.get("textos", []):
                        if t in nomes_todos or not doc.visivel(t):
                            continue
                        bt = doc.bounds(t)
                        if bt[3] < H * 0.25 and bt[3] > teto2:
                            teto2 = bt[3]
                    topo = max(teto2 + FOLGA * 3, H * 0.12)
                # reduzir não perde qualidade (pode bastante); ampliar demais borra (até 3x)
                s = min(3.0, max(0.2, alvo / h0["lw"]))
                o = doc.objeto(P["foto"])
                if abs(s - 1) >= 0.03:
                    o.resize(s, "topo-meio")
                h1 = cab(P)
                o.translate(h0["cx"] - h1["cx"], topo - h1["t"])
                bb = doc.bounds(P["foto"])[3]
                base_min = min(base0, H) - (0 if teto else H * 0.1)
                if bb < base_min:
                    o.translate(0, base_min - bb)
                rel["acoes"].append("Foto de %s%s%s" % (
                    P["nome"],
                    (" %s %d%% para o rosto ficar no tamanho padrão" % ("ampliada" if s > 1 else "reduzida", round(abs(s - 1) * 100)))
                    if abs(s - 1) >= 0.03 else " já estava no tamanho padrão",
                    " e posicionada com a cabeça abaixo do texto de cima." if teto else "."))
        # 2) foto não sobe por cima de título/data/horário/local
        for P in ps:
            h2, desce = cab(P), 0
            for t in protegidos:
                tb = doc.bounds(t)
                cruza = tb[0] < h2["r"] and tb[2] > h2["l"]
                acima = (tb[1] + tb[3]) / 2 < (h2["t"] + h2["b"]) / 2
                if cruza and acima and h2["t"] < tb[3] + GAP:
                    desce = max(desce, tb[3] + GAP - h2["t"])
            if desce > 0:
                o = doc.objeto(P["foto"])
                base = doc.bounds(P["foto"])[3]
                limite = h2["t"] + desce
                sq = max(0.8, (base - limite) / (base - h2["t"]))
                cx = h2["cx"]
                o.resize(sq, "base-meio")
                o.translate(cx - cab(P)["cx"], 0)
                falta = limite - cab(P)["t"]
                if falta > 1:
                    o.translate(0, min(falta, 160))
                rel["acoes"].append("Foto de %s ajustada (%d%% menor%s) para não cobrir o texto de cima." % (
                    P["nome"], round((1 - sq) * 100), (", %d px mais baixa" % round(min(falta, 160))) if falta > 1 else ""))
        # 2b) dupla: cabeças na mesma linha
        if len(ps) == 2:
            ca, cb = cab(ps[0]), cab(ps[1])
            alto, baixo = (ps[0], ps[1]) if ca["t"] < cb["t"] else (ps[1], ps[0])
            dif = abs(ca["t"] - cb["t"])
            if dif > 30:
                base_b = doc.bounds(baixo["foto"])[3]
                sobe = max(0, min(dif, base_b - H * 0.97))
                desce = min(dif - sobe, 160)
                mover(alto["foto"], 0, desce)
                mover(baixo["foto"], 0, -sobe)
                rel["acoes"].append("Cabeças de %s e %s alinhadas na mesma altura." % (alto["nome"], baixo["nome"]))
        # 3) sozinho no centro
        if sozinho and len(ps) == 1:
            P = ps[0]
            dx = W / 2 - cab(P)["cx"]
            if abs(dx) > 1:
                mover(P["foto"], dx, 0)
                for n in nomes_de(P):
                    mover(n, dx, 0)
                rel["acoes"].append("Pregador sozinho centralizado (rosto no meio da arte).")
        # 4) nome longe do rosto
        for P in ps:
            hc, mv = cab(P), 0
            for n in nomes_de(P):
                nb = doc.bounds(n)
                if not (nb[1] < hc["b"] + GAP and nb[3] > hc["t"] - GAP):
                    continue
                d = 0
                if P.get("lado") == "esq" and nb[2] > hc["l"] - GAP:
                    d = (hc["l"] - GAP) - nb[2]
                elif P.get("lado") == "dir" and nb[0] < hc["r"] + GAP:
                    d = (hc["r"] + GAP) - nb[0]
                if not d:
                    continue
                if sozinho:
                    if nb[0] + d < MARGEM:
                        d = MARGEM - nb[0]
                    if nb[2] + d > W - MARGEM:
                        d = W - MARGEM - nb[2]
                    mover(n, d, 0)
                    rel["acoes"].append("Nome de %s afastado do rosto." % P["nome"])
                elif abs(d) > abs(mv):
                    mv = -d  # com 2 pregadores quem anda é a foto
            if mv:
                mv = max(-MAXMOVE, min(MAXMOVE, mv))
                mover(P["foto"], mv, 0)
                rel["acoes"].append("Foto de %s ajustada para o nome não ficar no rosto." % P["nome"])
        # 5) dois rostos não se cobrem
        if len(ps) == 2:
            e, d = ps
            if cab(e)["cx"] > cab(d)["cx"]:
                e, d = d, e
            sobra = cab(e)["r"] + GAP / 2 - cab(d)["l"]
            if sobra > 0:
                meia = min(sobra / 2, MAXMOVE / 2)
                mover(e["foto"], -meia, 0)
                mover(d["foto"], meia, 0)
                rel["acoes"].append("Rostos afastados para um não cobrir o outro.")
    except Exception as err:
        warnings.append("Design: %s" % err)
    for t in D.get("textos", []):
        if doc.visivel(t):
            rel["textos"].append({"id": t, "b": doc.bounds(t), "escala": round(escalas.get(int(t), 100))})
    for P in ps:
        c = cab(P)
        rel["pessoas"].append({"foto": P["foto"], "nome": P["nome"],
                               "cab": {k: c[k] for k in ("l", "r", "t", "b", "cx", "lw")}})
    return rel
