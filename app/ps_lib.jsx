// Biblioteca ExtendScript usada pelo Replicador de Agenda.
// O Python injeta "var JOB = {...};" e chama uma das funções main_*.

app.displayDialogs = DialogModes.NO;
app.preferences.rulerUnits = Units.PIXELS;
app.preferences.typeUnits = TypeUnits.PIXELS;

function jsonStr(v) {
    if (v === null || v === undefined) return "null";
    var t = typeof v;
    if (t === "number") return isFinite(v) ? String(v) : "null";
    if (t === "boolean") return v ? "true" : "false";
    if (t === "string") {
        var s = "";
        for (var i = 0; i < v.length; i++) {
            var c = v.charAt(i), code = v.charCodeAt(i);
            if (c === '"') s += '\\"';
            else if (c === "\\") s += "\\\\";
            else if (code < 32 || code > 126) {
                var h = code.toString(16);
                while (h.length < 4) h = "0" + h;
                s += "\\u" + h;
            } else s += c;
        }
        return '"' + s + '"';
    }
    if (v instanceof Array) {
        var a = [];
        for (var j = 0; j < v.length; j++) a.push(jsonStr(v[j]));
        return "[" + a.join(",") + "]";
    }
    var p = [];
    for (var k in v) if (v.hasOwnProperty(k)) p.push(jsonStr(k) + ":" + jsonStr(v[k]));
    return "{" + p.join(",") + "}";
}

function px(u) { return (typeof u === "number") ? u : u.as("px"); }

function layerBounds(layer) {
    var b;
    try { b = layer.boundsNoEffects; } catch (e) { b = layer.bounds; }
    return [px(b[0]), px(b[1]), px(b[2]), px(b[3])];
}

function walk(container, path, out) {
    for (var i = 0; i < container.layers.length; i++) {
        var L = container.layers[i];
        var p = path ? path + " / " + L.name : L.name;
        if (L.typename === "LayerSet") {
            out.push({ layer: L, path: p, kind: "group" });
            walk(L, p, out);
        } else {
            var kind = "other";
            try {
                if (L.kind === LayerKind.TEXT) kind = "text";
                else if (L.kind === LayerKind.SMARTOBJECT) kind = "smart";
            } catch (e) {}
            out.push({ layer: L, path: p, kind: kind });
        }
    }
}

function savePreview(doc, file, width) {
    var dup = doc.duplicate("preview", true);
    try {
        dup.flatten();
        if (px(dup.width) > width) {
            var h = Math.round(px(dup.height) * width / px(dup.width));
            dup.resizeImage(UnitValue(width, "px"), UnitValue(h, "px"), null, ResampleMethod.BICUBIC);
        }
        var o = new JPEGSaveOptions(); o.quality = 9;
        dup.saveAs(new File(file), o, true, Extension.LOWERCASE);
    } finally {
        dup.close(SaveOptions.DONOTSAVECHANGES);
    }
}

// ---------- Ler camadas de um PSD ----------
function main_inspect(job) {
    var doc = app.open(new File(job.psd));
    try {
        var all = [];
        walk(doc, "", all);
        var layers = [];
        for (var i = 0; i < all.length; i++) {
            var it = all[i], L = it.layer;
            if (it.kind === "group") continue;
            var info = { id: L.id, name: L.name, path: it.path, kind: it.kind, visible: L.visible };
            info.bounds = layerBounds(L);
            if (it.kind === "text") {
                try { info.text = L.textItem.contents; } catch (e) { info.text = ""; }
                try { info.paragraph = (L.textItem.kind === TextType.PARAGRAPHTEXT); } catch (e) {}
                try { info.font = L.textItem.font; } catch (e) {}
                info.just = "left";
                try {
                    var j = L.textItem.justification;
                    if (j === Justification.CENTER || j === Justification.CENTERJUSTIFIED) info.just = "center";
                    else if (j === Justification.RIGHT || j === Justification.RIGHTJUSTIFIED) info.just = "right";
                } catch (e) {}
            }
            layers.push(info);
        }
        if (job.preview) savePreview(doc, job.preview, 700);
        return jsonStr({ ok: true, width: px(doc.width), height: px(doc.height), layers: layers });
    } finally {
        doc.close(SaveOptions.DONOTSAVECHANGES);
    }
}

// ---------- Aplicar textos / fotos ----------
function setText(L, fill) {
    var ti = L.textItem;
    var isPara = false;
    try { isPara = (ti.kind === TextType.PARAGRAPHTEXT); } catch (e) {}
    var before = layerBounds(L);
    // \n vira quebra de linha do Photoshop
    ti.contents = String(fill.value).replace(/\r?\n/g, "\r");
    if (isPara || !fill.maxWidth || fill.maxWidth <= 0) return 100;
    var after = layerBounds(L);
    var w = after[2] - after[0];
    if (w <= fill.maxWidth) return 100;
    var anchor = AnchorPosition.MIDDLECENTER;
    try {
        if (ti.justification === Justification.LEFT) anchor = AnchorPosition.MIDDLELEFT;
        else if (ti.justification === Justification.RIGHT) anchor = AnchorPosition.MIDDLERIGHT;
    } catch (e) {}
    var pct = fill.maxWidth / w * 100;
    L.resize(pct, pct, anchor);
    return pct;
}

function replaceSmart(doc, L, fill) {
    var b0 = layerBounds(L);
    doc.activeLayer = L;
    // a máscara antiga tem o formato da pessoa anterior: tira (a foto nova já vem recortada)
    if (!fill.keepMask) {
        try {
            if (temMascara()) {
                var dm = new ActionDescriptor(), rm = new ActionReference();
                rm.putEnumerated(charIDToTypeID("Chnl"), charIDToTypeID("Chnl"), charIDToTypeID("Msk "));
                dm.putReference(charIDToTypeID("null"), rm);
                executeAction(charIDToTypeID("Dlt "), dm, DialogModes.NO);
            }
        } catch (e) {}
    }
    var d = new ActionDescriptor();
    d.putPath(charIDToTypeID("null"), new File(fill.path));
    executeAction(stringIDToTypeID("placedLayerReplaceContents"), d, DialogModes.NO);
    L = doc.activeLayer; // a camada continua a mesma, mas pegamos de novo por segurança
    var b1 = layerBounds(L);
    var w0 = b0[2] - b0[0], h0 = b0[3] - b0[1];
    var w1 = b1[2] - b1[0], h1 = b1[3] - b1[1];
    if (w1 <= 0 || h1 <= 0) return;
    var mode = fill.mode || "cover";
    var s;
    if (mode === "altura") s = h0 / h1;
    else if (mode === "largura") s = w0 / w1;
    else if (mode === "conter") s = Math.min(w0 / w1, h0 / h1);
    else s = Math.max(w0 / w1, h0 / h1);
    L.resize(s * 100, s * 100, AnchorPosition.MIDDLECENTER);
    var b2 = layerBounds(L);
    var dx = (b0[0] + b0[2]) / 2 - (b2[0] + b2[2]) / 2;
    var dy;
    if (mode === "altura") dy = b0[3] - b2[3];               // base alinhada
    else dy = (b0[1] + b0[3]) / 2 - (b2[1] + b2[3]) / 2;     // centralizado
    L.translate(dx, dy);
}

// ---------- Gerente de Design ----------
// 1) fotos com tamanho compatível (rosto do mesmo tamanho entre os pregadores, dentro de um limite)
// 2) a foto não sobe por cima de título, data, horário e localização
// 3) pregador sozinho: rosto no meio da arte (o nome vai junto)
// 4) nome nunca em cima do rosto
// 5) dois pregadores: um rosto não cobre o outro
// Devolve as ações feitas e as medidas finais (para o Gerente de Revisão).
function gerenteDesign(doc, byId, job, escalas, warnings) {
    var W = px(doc.width), D = job.design, GAP = 26, MARGEM = 40, MAXMOVE = 170;
    var rel = { W: W, acoes: [], textos: [], pessoas: [] };
    function cab(P) {
        var b = layerBounds(byId[String(P.foto)]), w = b[2] - b[0], h = b[3] - b[1], c = P.cabeca;
        return { l: b[0] + c.l * w, r: b[0] + c.r * w, t: b[1] + c.t * h, b: b[1] + c.b * h,
                 cx: b[0] + c.cx * w, lw: (c.lw || (c.r - c.l)) * w };
    }
    function visivel(L) { return L && L.visible; }
    function nomesDe(P) {
        var out = [];
        for (var n = 0; n < P.nomes.length; n++) { var NL = byId[String(P.nomes[n])]; if (visivel(NL)) out.push(NL); }
        return out;
    }
    var ps = [];
    for (var i = 0; i < (D.pessoas || []).length; i++) if (visivel(byId[String(D.pessoas[i].foto)])) ps.push(D.pessoas[i]);

    try {
        // 1) preletor GRANDE e bem visível (padrão da casa): rosto no tamanho alvo (dupla: os dois iguais).
        //    Como nas artes de referência: a cabeça fica presa logo abaixo da data e o corpo continua
        //    para baixo (sai pelo pé da arte, atrás do degradê) — por isso o rosto pode ficar grande.
        if (ps.length) {
            var FOLGA = D.folgaTopo || 34, Hd = px(doc.height);
            // alvo FIXO (largura do rosto): todas as artes com o preletor do mesmo tamanho
            var alvoRosto = (ps.length > 1 ? (D.rostoDupla || 0.18) : (D.rostoSolo || 0.25)) * W;
            for (var a = 0; a < ps.length; a++) {
                var hc0 = cab(ps[a]);
                if (!hc0.lw) continue;
                var base0 = layerBounds(byId[String(ps[a].foto)])[3];
                // teto = parte de baixo do texto protegido mais baixo que fica ACIMA da cabeça, numa faixa
                // larga em volta do rosto (a foto vai crescer para os lados; sozinho, vai para o centro)
                var meia = Math.max(alvoRosto * 1.6, W * 0.22), teto = 0;
                var x0 = hc0.cx, x1 = hc0.cx;
                if (job.sozinho) { x0 = Math.min(x0, W / 2); x1 = Math.max(x1, W / 2); }
                for (var t0 = 0; t0 < (D.protegidos || []).length; t0++) {
                    var T0 = byId[String(D.protegidos[t0])];
                    if (!visivel(T0)) continue;
                    var b0t = layerBounds(T0);
                    var acima = (b0t[1] + b0t[3]) / 2 < (hc0.t + hc0.b) / 2;
                    var cruza = b0t[0] < x1 + meia && b0t[2] > x0 - meia;
                    if (acima && cruza && b0t[3] > teto) teto = b0t[3];
                }
                var topo = teto ? teto + FOLGA : 0;
                if (!teto) {
                    // sem data/título em cima: usa qualquer outro texto do alto como referência (com mais
                    // folga), para a cabeça ficar na MESMA altura em todas as artes do template
                    var nomesTodos = {};
                    for (var pn = 0; pn < ps.length; pn++) for (var qn = 0; qn < ps[pn].nomes.length; qn++) nomesTodos[ps[pn].nomes[qn]] = 1;
                    var teto2 = 0;
                    for (var t1 = 0; t1 < (D.textos || []).length; t1++) {
                        if (nomesTodos[D.textos[t1]]) continue;
                        var T1 = byId[String(D.textos[t1])];
                        if (!visivel(T1)) continue;
                        var b1t = layerBounds(T1);
                        if (b1t[3] < Hd * 0.25 && b1t[3] > teto2) teto2 = b1t[3];
                    }
                    topo = Math.max(teto2 + FOLGA * 3, Hd * 0.12);
                }
                var s = alvoRosto / hc0.lw;
                if (s > 3) s = 3;
                if (s < 0.6) s = 0.6;
                var FL = byId[String(ps[a].foto)];
                if (Math.abs(s - 1) >= 0.03) FL.resize(s * 100, s * 100, AnchorPosition.TOPCENTER);
                var h1 = cab(ps[a]);
                FL.translate(hc0.cx - h1.cx, topo - h1.t);
                // a foto não pode "flutuar": a base não sobe acima de onde o template a deixava
                // (sem data em cima, a base pode subir um pouco: ela costuma ficar escondida pelo rodapé)
                var bb = layerBounds(FL)[3], baseMin = Math.min(base0, Hd) - (teto ? 0 : Hd * 0.1);
                if (bb < baseMin) FL.translate(0, baseMin - bb);
                rel.acoes.push("Foto de " + ps[a].nome + (Math.abs(s - 1) >= 0.03 ? " " + (s > 1 ? "ampliada" : "reduzida") + " " +
                               Math.round(Math.abs(s - 1) * 100) + "% para o rosto ficar no tamanho padrão" : " já estava no tamanho padrão") +
                               (teto ? " e posicionada com a cabeça abaixo do texto de cima." : "."));
            }
        }
        // 2) foto não sobe por cima de título/data/horário/local
        for (var q = 0; q < ps.length; q++) {
            var Pq = ps[q], h2 = cab(Pq), desce = 0;
            for (var t = 0; t < (D.protegidos || []).length; t++) {
                var TL = byId[String(D.protegidos[t])];
                if (!visivel(TL)) continue;
                var tb = layerBounds(TL);
                var cruzaX = tb[0] < h2.r && tb[2] > h2.l;
                var textoAcima = (tb[1] + tb[3]) / 2 < (h2.t + h2.b) / 2;
                if (cruzaX && textoAcima && h2.t < tb[3] + GAP) desce = Math.max(desce, tb[3] + GAP - h2.t);
            }
            if (desce > 0) {
                // diminui a foto pela base (a pessoa continua "apoiada" no mesmo lugar) até a cabeça
                // ficar abaixo do texto; se não der só diminuindo, desce o que faltar
                var Fq = byId[String(Pq.foto)], fb = layerBounds(Fq), base = fb[3];
                var limite = h2.t + desce, sq = (base - limite) / (base - h2.t);
                if (sq < 0.8) sq = 0.8;
                var cxq = h2.cx;
                Fq.resize(sq * 100, sq * 100, AnchorPosition.BOTTOMCENTER);
                Fq.translate(cxq - cab(Pq).cx, 0);
                var falta = limite - cab(Pq).t;
                if (falta > 1) Fq.translate(0, Math.min(falta, 160));
                rel.acoes.push("Foto de " + Pq.nome + " ajustada (" + Math.round((1 - sq) * 100) + "% menor" +
                               (falta > 1 ? ", " + Math.round(Math.min(falta, 160)) + " px mais baixa" : "") +
                               ") para não cobrir o texto de cima.");
            }
        }
        // 2b) dupla: cabeças na mesma linha (quem está mais alto desce; quem está mais baixo sobe um pouco)
        if (ps.length === 2) {
            var ca = cab(ps[0]), cb = cab(ps[1]);
            var alto = ca.t < cb.t ? ps[0] : ps[1], baixo = alto === ps[0] ? ps[1] : ps[0];
            var dif = Math.abs(ca.t - cb.t);
            if (dif > 30) {
                // quem está mais baixo sobe (sem a base da foto sair do pé da arte); o que faltar,
                // o mais alto desce — ninguém sobe acima do texto de cima
                var Hdoc = px(doc.height), baseB = layerBounds(byId[String(baixo.foto)])[3];
                var sobeBaixo = Math.max(0, Math.min(dif, baseB - Hdoc * 0.97));
                var desceAlto = Math.min(dif - sobeBaixo, 160);
                byId[String(alto.foto)].translate(0, desceAlto);
                byId[String(baixo.foto)].translate(0, -sobeBaixo);
                rel.acoes.push("Cabeças de " + alto.nome + " e " + baixo.nome + " alinhadas na mesma altura.");
            }
        }
        // 3) sozinho no centro
        if (job.sozinho && ps.length === 1) {
            var P0 = ps[0], dx = W / 2 - cab(P0).cx;
            if (Math.abs(dx) > 1) {
                byId[String(P0.foto)].translate(dx, 0);
                var nn = nomesDe(P0);
                for (var b1 = 0; b1 < nn.length; b1++) nn[b1].translate(dx, 0);
                rel.acoes.push("Pregador sozinho centralizado (rosto no meio da arte).");
            }
        }
        // 4) nome longe do rosto
        for (var k = 0; k < ps.length; k++) {
            var P = ps[k], hc = cab(P), nomes = nomesDe(P), mover = 0;
            for (var m = 0; m < nomes.length; m++) {
                var nb = layerBounds(nomes[m]);
                if (!(nb[1] < hc.b + GAP && nb[3] > hc.t - GAP)) continue;
                var d = 0;
                if (P.lado === "esq" && nb[2] > hc.l - GAP) d = (hc.l - GAP) - nb[2];
                else if (P.lado === "dir" && nb[0] < hc.r + GAP) d = (hc.r + GAP) - nb[0];
                if (!d) continue;
                if (job.sozinho) {
                    if (nb[0] + d < MARGEM) d = MARGEM - nb[0];
                    if (nb[2] + d > W - MARGEM) d = W - MARGEM - nb[2];
                    nomes[m].translate(d, 0);
                    rel.acoes.push("Nome de " + P.nome + " afastado do rosto.");
                } else if (Math.abs(d) > Math.abs(mover)) {
                    mover = -d; // com 2 pregadores quem anda é a foto: o nome fica no lugar do layout
                }
            }
            if (mover) {
                if (mover > MAXMOVE) mover = MAXMOVE;
                if (mover < -MAXMOVE) mover = -MAXMOVE;
                byId[String(P.foto)].translate(mover, 0);
                rel.acoes.push("Foto de " + P.nome + " ajustada para o nome não ficar no rosto.");
            }
        }
        // 5) dois rostos não se cobrem
        if (ps.length === 2) {
            var e = ps[0], dd = ps[1];
            if (cab(e).cx > cab(dd).cx) { var tmp = e; e = dd; dd = tmp; }
            var sobra = cab(e).r + GAP / 2 - cab(dd).l;
            if (sobra > 0) {
                var meia = Math.min(sobra / 2, MAXMOVE / 2);
                byId[String(e.foto)].translate(-meia, 0);
                byId[String(dd.foto)].translate(meia, 0);
                rel.acoes.push("Rostos afastados para um não cobrir o outro.");
            }
        }
    } catch (err) {
        warnings.push("Design: " + err.toString());
    }
    // medidas finais para a Revisão
    for (var x = 0; x < (D.textos || []).length; x++) {
        var L = byId[String(D.textos[x])];
        if (!visivel(L)) continue;
        rel.textos.push({ id: D.textos[x], b: layerBounds(L), escala: Math.round(escalas[String(D.textos[x])] || 100) });
    }
    for (var y = 0; y < ps.length; y++) {
        var cf = cab(ps[y]);
        rel.pessoas.push({ foto: ps[y].foto, nome: ps[y].nome, cab: { l: cf.l, r: cf.r, t: cf.t, b: cf.b, cx: cf.cx, lw: cf.lw } });
    }
    return rel;
}

function main_render(job) {
    var doc = app.open(new File(job.psd));
    var warnings = [];
    try {
        var all = [];
        walk(doc, "", all);
        var byId = {};
        for (var i = 0; i < all.length; i++) byId[String(all[i].layer.id)] = all[i].layer;

        var escalas = {};
        for (var f = 0; f < job.fills.length; f++) {
            var fill = job.fills[f];
            var L = byId[String(fill.id)];
            if (!L) { warnings.push("Camada não encontrada: " + fill.name); continue; }
            try {
                if (fill.type === "text") escalas[String(fill.id)] = setText(L, fill);
                else if (fill.type === "image") {
                    if (fill.path) replaceSmart(doc, L, fill);
                    else if (fill.hideIfEmpty) L.visible = false;
                }
            } catch (e) {
                warnings.push(fill.name + ": " + e.toString());
            }
        }
        for (var h = 0; h < (job.hide || []).length; h++) {
            var HL = byId[String(job.hide[h])];
            if (HL) HL.visible = false;
        }

        var design = job.design ? gerenteDesign(doc, byId, job, escalas, warnings) : null;

        var out = new File(job.out);
        if (job.format === "jpg") {
            var jo = new JPEGSaveOptions(); jo.quality = 12;
            doc.saveAs(out, jo, true, Extension.LOWERCASE);
        } else {
            var po = new PNGSaveOptions(); po.compression = 6;
            doc.saveAs(out, po, true, Extension.LOWERCASE);
        }
        if (job.psdOut) doc.saveAs(new File(job.psdOut), new PhotoshopSaveOptions(), true, Extension.LOWERCASE);
        if (job.preview) savePreview(doc, job.preview, 520);
        return jsonStr({ ok: true, warnings: warnings, design: design });
    } finally {
        doc.close(SaveOptions.DONOTSAVECHANGES);
    }
}

// ---------- Remover fundo de uma foto ----------
function temMascara() {
    var r = new ActionReference();
    r.putEnumerated(charIDToTypeID("Lyr "), charIDToTypeID("Ordn"), charIDToTypeID("Trgt"));
    return executeActionGet(r).getBoolean(stringIDToTypeID("hasUserMask"));
}

function aplicarMascara() {
    var d = new ActionDescriptor(), r = new ActionReference();
    r.putEnumerated(charIDToTypeID("Chnl"), charIDToTypeID("Chnl"), charIDToTypeID("Msk "));
    d.putReference(charIDToTypeID("null"), r);
    d.putBoolean(charIDToTypeID("Aply"), true);
    executeAction(charIDToTypeID("Dlt "), d, DialogModes.NO);
}

function mascaraDaSelecao() {
    var d = new ActionDescriptor(), r = new ActionReference();
    d.putClass(charIDToTypeID("Nw  "), charIDToTypeID("Chnl"));
    r.putEnumerated(charIDToTypeID("Chnl"), charIDToTypeID("Chnl"), charIDToTypeID("Msk "));
    d.putReference(charIDToTypeID("At  "), r);
    d.putEnumerated(charIDToTypeID("Usng"), charIDToTypeID("UsrM"), charIDToTypeID("RvlS"));
    executeAction(charIDToTypeID("Mk  "), d, DialogModes.NO);
}

function main_cutout(job) {
    var doc = app.open(new File(job.src));
    try {
        if (doc.mode !== DocumentMode.RGB) doc.changeMode(ChangeMode.RGB);
        if (doc.layers.length > 1) doc.flatten();
        var L = doc.layers[0];
        if (L.isBackgroundLayer) L.isBackgroundLayer = false;
        // fotos muito grandes deixam o PSD pesado: limita a 2400 px de altura
        if (px(doc.height) > 2400) {
            var w = Math.round(px(doc.width) * 2400 / px(doc.height));
            doc.resizeImage(UnitValue(w, "px"), UnitValue(2400, "px"), null, ResampleMethod.BICUBIC);
        }
        doc.activeLayer = doc.layers[0];
        var metodo = "removeBackground";
        try {
            executeAction(stringIDToTypeID("removeBackground"), new ActionDescriptor(), DialogModes.NO);
            if (!temMascara()) throw new Error("sem máscara");
        } catch (e1) {
            metodo = "autoCutout";
            doc.activeLayer = doc.layers[0];
            var d = new ActionDescriptor();
            d.putBoolean(stringIDToTypeID("sampleAllLayers"), false);
            executeAction(stringIDToTypeID("autoCutout"), d, DialogModes.NO);
            mascaraDaSelecao();
        }
        doc.activeLayer = doc.layers[0];
        aplicarMascara();
        doc.trim(TrimType.TRANSPARENT, true, true, true, true);
        var po = new PNGSaveOptions(); po.compression = 6;
        doc.saveAs(new File(job.out), po, true, Extension.LOWERCASE);
        return jsonStr({ ok: true, metodo: metodo });
    } finally {
        doc.close(SaveOptions.DONOTSAVECHANGES);
    }
}

// ---------- Exportar uma camada como PNG (logo do app) ----------
function main_export_layer(job) {
    var doc = app.open(new File(job.psd));
    try {
        var all = [];
        walk(doc, "", all);
        for (var i = 0; i < all.length; i++) {
            var L = all[i].layer;
            if (String(L.id) === String(job.id)) {
                var nd = app.documents.add(doc.width, doc.height, doc.resolution, "camada", NewDocumentMode.RGB, DocumentFill.TRANSPARENT);
                app.activeDocument = doc;
                L.duplicate(nd, ElementPlacement.PLACEATBEGINNING);
                app.activeDocument = nd;
                nd.trim(TrimType.TRANSPARENT, true, true, true, true);
                if (job.width && px(nd.width) > job.width) {
                    var h = Math.round(px(nd.height) * job.width / px(nd.width));
                    nd.resizeImage(UnitValue(job.width, "px"), UnitValue(h, "px"), null, ResampleMethod.BICUBIC);
                }
                nd.saveAs(new File(job.out), new PNGSaveOptions(), true, Extension.LOWERCASE);
                nd.close(SaveOptions.DONOTSAVECHANGES);
                return jsonStr({ ok: true });
            }
        }
        return jsonStr({ ok: false, error: "camada não encontrada" });
    } finally {
        doc.close(SaveOptions.DONOTSAVECHANGES);
    }
}

// ---------- Recriar um PSD em outro formato (feed, quadrado, telão...) ----------
// Para cada formato: abre o PSD, muda o tamanho da tela e reposiciona cada elemento:
//  * fundo (ocupa a arte toda): cresce até cobrir a nova tela inteira;
//  * elementos encostados numa borda (logo no topo, faixa no rodapé...) continuam encostados nela;
//  * o resto mantém a posição proporcional, com o tamanho ajustado para caber;
//  * camadas com máscara de corte andam junto com a camada base.
function destravar(L) {
    try { if (L.isBackgroundLayer) L.isBackgroundLayer = false; } catch (e) {}
    try { L.allLocked = false; } catch (e) {}
    try { L.positionLocked = false; } catch (e) {}
}

function unidadesDoLayout(container, W, H, out) {
    var pendentes = [];
    for (var i = 0; i < container.layers.length; i++) {
        var L = container.layers[i];
        destravar(L);
        var b = layerBounds(L), bw = b[2] - b[0], bh = b[3] - b[1];
        if (bw <= 0 || bh <= 0) { pendentes = []; continue; }  // ajuste/preenchimento global: fica como está
        if (L.typename === "LayerSet") {
            // grupo que é a arte inteira: entra nele e trata cada parte
            if (bw >= W * 0.85 && bh >= H * 0.85 && L.layers.length > 1 && !temFundoUnico(L, W, H)) {
                unidadesDoLayout(L, W, H, out);
                continue;
            }
            out.push({ base: L, membros: [L], b: b });
            continue;
        }
        var clipada = false;
        try { clipada = L.grouped; } catch (e) {}
        if (clipada) { pendentes.push(L); continue; }       // vai junto com a base (logo abaixo)
        out.push({ base: L, membros: pendentes.concat([L]), b: b });
        pendentes = [];
    }
}

function temFundoUnico(G, W, H) {
    // grupo com uma camada só cobrindo tudo = é um fundo, não um layout
    return G.layers.length === 1;
}

function reformatar(doc, Wt, Ht) {
    var W = px(doc.width), H = px(doc.height);
    var unidades = [];
    unidadesDoLayout(doc, W, H, unidades);
    doc.resizeCanvas(UnitValue(Wt, "px"), UnitValue(Ht, "px"), AnchorPosition.MIDDLECENTER);
    var ox = (Wt - W) / 2, oy = (Ht - H) / 2;       // quanto tudo andou com a mudança de tela
    var s = Math.min(Wt / W, Ht / H);               // escala que faz o layout caber
    var kx = s, ky = s;   // a composição continua junta, no meio (só o que é pequeno e encosta na borda vai para a borda)
    var M = 0.04, feitos = 0;
    for (var u = 0; u < unidades.length; u++) {
        var U = unidades[u], b = U.b, bw = b[2] - b[0], bh = b[3] - b[1];
        var cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2, su, tx, ty, sx = 0, sy = 0;
        // só camada simples (forma, degradê, pixels) pode esticar; texto, foto e grupo nunca deformam
        var ehTexto = true;
        try { ehTexto = U.base.typename !== "ArtLayer" || U.base.kind === LayerKind.TEXT || U.base.kind === LayerKind.SMARTOBJECT; } catch (e) {}
        if (bw >= W * 0.85 && bh >= H * 0.85) {                       // fundo: cobre a tela nova
            su = Math.max(Wt / W, Ht / H);
            tx = Wt / 2 + (cx - W / 2) * su; ty = Ht / 2 + (cy - H / 2) * su;
        } else {
            su = s;
            // faixa/degradê de lado a lado (que não é texto nem foto): estica para cobrir a largura toda
            if (bw >= W * 0.9 && !ehTexto && U.membros.length === 1) { sx = Math.max(Wt / W, s) * (bw >= W ? 1 : 1.02); sy = s; }
            else if (bh >= H * 0.9 && !ehTexto && U.membros.length === 1) { sy = Math.max(Ht / H, s); sx = s; }
            var nw = bw * (sx || su), nh = bh * (sy || su);
            var pequenoX = bw < W * 0.5, pequenoY = bh < H * 0.5;
            var esq = pequenoX && b[0] <= W * M, dir = pequenoX && b[2] >= W * (1 - M);
            var cima = pequenoY && b[1] <= H * M, baixo = (pequenoY || sx) && b[3] >= H * (1 - M);
            if (sx && sx !== s) tx = Wt / 2 + (cx - W / 2) * sx;
            else if (esq && !dir) tx = b[0] * su + nw / 2;
            else if (dir && !esq) tx = Wt - (W - b[2]) * su - nw / 2;
            else tx = Wt / 2 + (cx - W / 2) * kx;
            if (cima && !baixo) ty = b[1] * su + nh / 2;
            else if (baixo && !cima) ty = Ht - (H - b[3]) * (sy || su) - nh / 2;
            else ty = Ht / 2 + (cy - H / 2) * ky;
            // quem cabia inteiro na arte continua inteiro dentro dela
            if (b[0] >= 0 && b[2] <= W && nw <= Wt) tx = Math.max(nw / 2, Math.min(Wt - nw / 2, tx));
            if (b[1] >= 0 && b[3] <= H && nh <= Ht) ty = Math.max(nh / 2, Math.min(Ht - nh / 2, ty));
        }
        for (var m = 0; m < U.membros.length; m++) {
            var L = U.membros[m];
            try {
                var mb = layerBounds(L);
                var mcx = (mb[0] + mb[2]) / 2 - ox, mcy = (mb[1] + mb[3]) / 2 - oy;  // centro na tela antiga
                var fx = sx || su, fy = sy || su;
                if (Math.abs(fx - 1) > 0.001 || Math.abs(fy - 1) > 0.001) L.resize(fx * 100, fy * 100, AnchorPosition.MIDDLECENTER);
                var nb = layerBounds(L);
                var querX = tx + (mcx - cx) * fx, querY = ty + (mcy - cy) * fy;
                L.translate(querX - (nb[0] + nb[2]) / 2, querY - (nb[1] + nb[3]) / 2);
                feitos++;
            } catch (e) {}
        }
    }
    return { unidades: unidades.length, camadas: feitos };
}

function main_reformat(job) {
    var res = [];
    for (var i = 0; i < job.saidas.length; i++) {
        var S = job.saidas[i];
        var doc = app.open(new File(job.psd));
        try {
            if (doc.mode !== DocumentMode.RGB) doc.changeMode(ChangeMode.RGB);
            var info = reformatar(doc, S.w, S.h);
            doc.saveAs(new File(S.psd), new PhotoshopSaveOptions(), true, Extension.LOWERCASE);
            var po = new PNGSaveOptions(); po.compression = 6;
            doc.saveAs(new File(S.png), po, true, Extension.LOWERCASE);
            if (S.preview) savePreview(doc, S.preview, 700);
            res.push({ nome: S.nome, ok: true, unidades: info.unidades, camadas: info.camadas });
        } catch (e) {
            res.push({ nome: S.nome, ok: false, erro: e.toString() });
        } finally {
            doc.close(SaveOptions.DONOTSAVECHANGES);
        }
    }
    return jsonStr({ ok: true, resultados: res });
}

function run(fn) {
    try { return fn(JOB); }
    catch (e) { return jsonStr({ ok: false, error: e.toString() + (e.line ? " (linha " + e.line + ")" : "") }); }
}
