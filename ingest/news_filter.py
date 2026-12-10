"""Filtro v2 de noticias: cada titular recibe un puntaje y entra solo si supera el umbral.

Por qué: con listas de palabras sueltas se colaban noticias de otros países (bastaba la palabra «inversión»),
sucesos con una cifra en dólares y titulares de sección. Ahora cada decisión deja su motivo, y lo descartado
se guarda en la tabla news_rejects para revisarlo en la web (Noticias → Descartadas).

Pasos (en orden):
  1. Titular basura (sección, «Tema:», video, menos de 4 palabras)  → fuera.
  2. Fuente bloqueada (config/news_quality.json)                    → fuera.
  3. Ancla Venezuela: el titular nombra a Venezuela o algo propio del país (+3). En medios venezolanos,
     un titular sin otro país se toma como noticia local (+2). Intermedio: energía regional (Colombia,
     Guyana, Trinidad, Aruba, Curazao, Caribe) cuenta aunque no nombre a Venezuela (+2).
  4. Sin ancla y con otro país o un tema de Wall Street: si es de mercados va a «Mercados globales»; si no, fuera.
  5. Tema: económico (+2, +1 por cada término extra, máx. +4) o político permitido (+1). Ninguno → fuera.
  6. Deportes → fuera. Petrolera internacional + acuerdo/inversión (+2).
     Restas: sucesos y crimen (−6), escándalos y corrupción (−6), salud o promoción de marcas (−5), temas sociales, educativos o de migración (−5),
     espectáculos (−6), notas de rutina como «dólar hoy» o «quiénes cobran el bono» (−5), cumbres y comunicados pagados (−4), historias personales (−3), seguridad (−3), ruido (−4), tono (−3);
     las de sucesos, seguridad y ruido se reducen a −1 si el titular trae un tema económico fuerte.
  7. Calidad de la fuente: nivel 1 (+2), medio con RSS propio (+1), desconocido que llega por Google News (−1).
  Umbral: 6 puntos. Sin un término del núcleo financiero (CORE) el tema no suma.
"""
from __future__ import annotations

import json
import pathlib
import re

QUALITY = pathlib.Path(__file__).resolve().parent.parent / "config" / "news_quality.json"
UMBRAL = 6  # calidad antes que cantidad (antes 5; antes 3)

JUNK = re.compile(r"^(tema|temas|etiqueta|secci[oó]n|en vivo|minuto a minuto|galer[ií]a|fotos?|podcast|opini[oó]n|editorial)\s*[:|\-–]|"
                  r"^(econom[ií]a|pol[ií]tica|internacionales?|nacionales?|deportes|sucesos|mercados?|negocios)$|hor[oó]scopo", re.I)
# otros países, regiones y ciudades (si el titular no nombra a Venezuela, la noticia es de allá)
ABROAD = re.compile(r"\b(argentin|milei|chile|chilen|per[uú]\b|peruan|ecuador|bolivia|m[eé]xic|brasil|brasile|lula\b|colombia|petro\b|"
                    r"eeuu|ee\.\s?uu|estados unidos|washington|trump|wall street|eurozona|europa|uni[oó]n europea|\bbce\b|"
                    r"espa[nñ]a|francia|alemania|italia|reino unido|portugal|china|jap[oó]n|india|rusia|ucrania|turqu[ií]a|canad[aá]|"
                    r"panam[aá]|costa rica|dominicana|cuba|uruguay|paraguay|guatemala|honduras|nicaragua|el salvador|"
                    r"buenos aires|bogot[aá]|madrid|lima\b|ciudad de m[eé]xico|s[aã]o paulo|"
                    r"france|spain|germany|italy|united kingdom|britain|japan|russia|canada|europe|u\.s\.|united states|"
                    r"espa[nñ]ol(a|es)?|estadounidense|mexican[oa]s?|colombian[oa]s?|brasile[nñ][oa]s?|"
                    r"spacex|tesla|elon musk|apple\b|microsoft|nvidia|amazon|openai|nueva york|new york|londres|"
                    r"naciones unidas|\bonu\b|\d+ pa[ií]ses|econom[ií]a mundial|aviaci[oó]n mundial)", re.I)
# noticias de mercados internacionales (van a su pestaña si no nombran a Venezuela)
GLOBAL_LEAD = re.compile(r"s&p\s?500|wall street|nasdaq|dow jones|goldman|jp\s?morgan|morgan stanley|\bfed\b|reserva federal|tesoro de ee|"
                         r"bonos del tesoro|bitcoin|cripto|\boro\b|\bgold\b|brent|\bwti\b|petr[oó]leo|crudo|\boil\b|bolsas? (de|europe|asi)|"
                         r"inflaci[oó]n|\bpib\b|econom[ií]a|tasas de inter[eé]s|d[oó]lar|euro\b|yen\b|mercados?", re.I)
# intermedio: energía regional que afecta a Venezuela aunque no la nombre
REGIONAL = re.compile(r"colombia|ecopetrol|guyana|exxon|staatsolie|surinam|trinidad|tobago|dragon gas|aruba|curazao|cura[cç]ao|caribe|petrocaribe|esequibo", re.I)
ENERGY = re.compile(r"petr[oó]le|crudo|\bgas\b|gasoduct|oleoduct|refiner|energ|el[eé]ctric|\boil\b|lng|bloque", re.I)
# temas propiamente venezolanos aunque el titular no diga «Venezuela»
VE_SPECIFIC = re.compile(r"\bbcv\b|seniat|sudeban|sunaval|\bbvc\b|bolpriaven|pdvsa|corpoelec|cantv|fedec[aá]maras|conindustria|consecomercio|"
                         r"chevron.{0,40}licencia|licencia.{0,40}chevron|chevron.{0,40}license|license.{0,40}chevron|"
                         r"venamcham|cavecol|bol[ií]var(es)?\b|ingreso (integral|m[ií]nimo)|bono de (guerra|fin de a)|patria\b|cashea|"
                         r"banesco|bancaribe|mercantil|provincial|\bbnc\b|banplus|delcy|cabello|maduro|machado|asamblea nacional|\btsj\b|"
                         r"caracas|maracaibo|zulia|carabobo|anzo[aá]tegui|monagas|bol[ií]var\b|guayana|orinoco|\bfaja\b|esequibo", re.I)
CRIME = re.compile(r"magnicidio|atentado|asesin|homicid|crimen|criminal|narco|sicari|secuestr|extorsi|lavado de|capturad|detenid|detien|arrest|"
                   r"tiroteo|balacera|fallec|muert|cad[aá]ver|v[ií]ctima|violaci|abuso|kidnap|murder|killed|"
                   r"hurt[oó]|hurtaron|\brob[oó]\b|robaron|asalt|estaf|caen? (dos|tres|cuatro|empleada|sujetos?|banda|hombre|mujer|pareja|integrantes)\b|"
                   r"incendio|consumi[oó] (en su totalidad|la vivienda)", re.I)
PERSONAL = re.compile(r"\(\d{1,2} a[nñ]os\)|\b\d{1,2} a[nñ]os,|cuenta c[oó]mo|su historia|lloraba|hallar a|paradero|desaparecid|"
                      r"de polic[ií]a (en|a)|emigr[oó]|migrante|reencuentro|conmovedor|viral|tiktok|influencer", re.I)
SECURITY = re.compile(r"seguridad|frontera|fronteriz|polic[ií]a|militar|fuerza armada|\bfanb\b|narcotr|contrabando|guerrilla|\beln\b", re.I)
# «acciones» como verbo/gestión (no como títulos valores)
NOT_SHARES = re.compile(r"acciones (de|para|conjuntas|contra|coordinadas)\s+(seguridad|coordinaci|frente|lucha|combat|prevenci|gobierno|protecci)|"
                        r"acciones (conjuntas|coordinadas|contra)", re.I)

# deportes: fuera siempre («Venezuela se trajo el oro del Mundial de Béisbol» no es minería)
SPORTS = re.compile(r"b[eé]isbol|\bmlb\b|\bnba\b|yankees|dodgers|\bmets\b|red sox|astros|agente libre|magallanes|leones del caracas|tiburones de la guaira|cardenales de lara|navegantes|caribes de anzo|tigres de aragua|bravos de margarita|f[uú]tbol|baloncesto|voleibol|softbol|atletismo|nataci[oó]n|boxeo|ciclismo|tenis\b|"
                    r"mundial (de|sub)|sub-?\d{2}\b|campe[oó]n|campeones|campeonato|medalla|medallista|podio|selecci[oó]n (nacional|venezolana|vinotinto)|"
                    r"juegos (ol[ií]mpicos|panamericanos|centroamericanos|bolivarianos|suramericanos)|vinotinto|pelotero|grandes ligas|\blvbp\b|"
                    r"se (trajo|llev[oó]|colg[oó]) (el|la) (oro|plata|bronce)|\b(oro|plata|bronce) (en|del|de la) (mundial|copa|torneo|juegos|campeonato)", re.I)
# salud y notas de aniversario/promoción de clínicas, tiendas o marcas: no son noticias para un inversionista
HEALTH_PR = re.compile(r"urol[oó]g|cl[ií]nica|hospital|centro m[eé]dico|tom[oó]grafo|resonador|paciente|cirug[ií]a|m[eé]dicos?\b|odontol|oftalm|"
                       r"pediatr|cardiolog|oncolog|aniversario|celebra (sus|su)|nueva sede|inaugura (su|una nueva) (tienda|sucursal|sede)|"
                       r"promoci[oó]n (especial|navide)|descuentos? de hasta|\bsorteos?\b|\brifas?\b|feliz navidad|en esta navidad", re.I)
# temas sociales y de educación (vocación docente, universidades, liceos): no son noticias para un inversionista
SOCIAL = re.compile(r"migraci|migrator|\boim\b|\boms\b|\bops\b|acnur|unicef|humanitari|retorno de (los )?venezolanos|vuelta a la patria|deportad|deportaci|repatriad|repatriaci|docente|docencia|\bmaestr[oa]s\b|profesor(es|as)?\b|bachiller|educaci|educativ|universi|escuela|liceo|estudiant|"
                    r"vocaci[oó]n|carrera (docente|universitaria)|matr[ií]cula escolar|deserci[oó]n escolar", re.I)
# … salvo que sea una medida económica concreta (aumento salarial, bono, presupuesto, financiamiento)
SOCIAL_ECON = re.compile(r"aumento salarial|ajuste salarial|ingreso m[ií]nimo|salario m[ií]nimo|\bbonos?\b|presupuesto|financiamiento|cr[eé]dito|inversi[oó]n", re.I)
# escándalos, sobornos y corrupción: tono judicial/político, no financiero
SCANDAL = re.compile(r"soborn|cohecho|corrupci|agasaj|malvers|peculado|desfalc|lavado de (dinero|activos)|acusad[oa]s? de|imputad|"
                     r"enjuiciad|esc[aá]ndalo|bribe|bribery|corruption|kickback|embezzl", re.I)
# grandes acuerdos de petroleras internacionales: lo que más interesa (Chevron, Shell, Repsol… firmando, invirtiendo, produciendo)
MAJORS = re.compile(r"chevron|shell|repsol|\beni\b|maurel|exxon|conocophillips|\bbp\b|totalenergies|equinor|ongc|reliance|cnpc|rosneft|"
                    r"harbour|vitol|trafigura|gunvor|glencore", re.I)
DEALS = re.compile(r"acuerdo|contrato|pacto|firma|licencia|empresa mixta|joint venture|participaci[oó]n|invert|inversi[oó]n|producci[oó]n|"
                   r"bloque|campo|deal|contract|license|stake|invest|production|output|agreement|sign", re.I)

# núcleo financiero/económico: sin al menos uno de estos términos, el tema cuenta poco (calidad > cantidad)
CORE = re.compile(r"\bbcv\b|inflaci|\bpib\b|d[oó]lar|divisa|cambiari|tipo de cambio|bol[ií]var(es)?\b|petr[oó]le|crudo|barril|\bgas\b|pdvsa|"
                  r"chevron|shell|repsol|\beni\b|maurel|opep|opec|refiner|miner|\boro\b|bonos?\b|deuda|acreedor|riesgo pa[ií]s|embi|"
                  r"sanci|licencia|ofac|export|import|arancel|inversi[oó]n|inversiones|inversionista|invertir|invierte|"
                  r"\bbanc(a|o|os|as)\b|banquer|captaci|cartera|empresari|cr[eé]dito|encaje|liquidez|reservas|bolsa|acciones|\bbvc\b|sunaval|casa de bolsa|papeles comerciales|"
                  r"salari|ingreso m[ií]nimo|automotr|veh[ií]culos|mercado automotor|multinacional|ensambladora|impuest|seniat|recaudaci|presupuesto|fiscal|\bfmi\b|\bimf\b|\bbid\b|\bcaf\b|"
                  r"adquisi|adquier|fusi[oó]n|resultados|ganancia|utilidad|ventas|facturaci|producci[oó]n petrolera|megavatio|"
                  r"\boil\b|crude|barrel|sanction|license|invest|\bbank|\bbond|\bdebt|stock|acquisi|tariff|inflation|\bgdp\b", re.I)

# términos de negocio que contienen palabras de la lista de ruido
BUSINESS_OK = re.compile(r"pre-?concurso|concurso de acreedores|concurso p[uú]blico|licitaci[oó]n", re.I)

# espectáculos, cultura y farándula: no son noticias para un inversionista
SHOWBIZ = re.compile(r"james bond|pel[ií]cula|\bcine\b|netflix|\bactor(es)?\b|\bactriz\b|cantante|concierto|\bgira\b|festival de|\bmiss (venezuela|universe|universo|mundo|world)|reina de belleza|"
                     r"far[aá]ndula|\b[aá]lbum\b|reggaet|salsa\b|telenovela|premios? (grammy|oscar|emmy)|grammy|oscar\b", re.I)
# notas de rutina que se repiten a diario en varios medios (la web ya muestra el dato): dólar de hoy, precio del pasaporte…
ROUTINE = re.compile(r"(precio|cotizaci[oó]n|valor) (oficial )?del (d[oó]lar|euro)( bcv| oficial)? (hoy|para (este|hoy))|d[oó]lar (bcv )?hoy|"
                     r"(tasa|dólar) (bcv|oficial) (de )?hoy|as[ií] (cotiza|abre|cierra) el d[oó]lar|precio del pasaporte|"
                     r"(cotizaci[oó]n|precio) del d[oó]lar .{0,30}(lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo) \d|"
                     r"qui[eé]nes (lo )?cobran|c[oó]mo cobrar|cu[aá]ndo pagan|fecha de pago|patria (paga|entrega|activa)|bono .{0,30}(patria|cobrar)|"
                     r"horario (comercial|bancario|de atenci)", re.I)
# cumbres, foros y comunicados de prensa pagados
PROMO = re.compile(r"\bsummit\b|webinar|register now|press release|to examine how|cumbre empresarial|foro de inversi", re.I)

_q: dict | None = None


def quality() -> dict:
    global _q
    if _q is None:
        try:
            _q = json.loads(QUALITY.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _q = {}
    return _q


def _in(name: str, lst: list[str]) -> bool:
    n = (name or "").lower()
    return any(x.lower() in n for x in lst)


def evaluate(title: str, summary: str | None, source: str | None, *, ve_outlet: bool, aggregator: bool) -> dict:
    """Decide si un titular entra. Devuelve {ok, scope ('ve'|'global'), score, reason}."""
    from . import news as N  # reglas existentes (ruido, tono, tema); import aquí para evitar el ciclo
    t = re.sub(r"^\(?(video|videos|fotos?|en vivo)\)?\s*[:|\-–]?\s*", "", (title or "").strip(), flags=re.I)  # «(VIDEO) …» es noticia
    q = quality()
    if len(re.findall(r"\w+", t)) < 4 or JUNK.search(t):
        return {"ok": False, "scope": "ve", "score": 0, "reason": "titular de sección o sin contenido"}
    if _in(source or "", q.get("bloqueadas", [])):
        return {"ok": False, "scope": "ve", "score": 0, "reason": "fuente bloqueada"}

    if SPORTS.search(t):
        return {"ok": False, "scope": "ve", "score": 0, "reason": "deportes"}

    score, why = 0, []
    t_econ = NOT_SHARES.sub(" ", t)
    t_noise = BUSINESS_OK.sub(" ", t)  # «preconcurso de acreedores» no es un concurso de belleza
    anchor_title = bool(N.RELEVANT.search(t) or VE_SPECIFIC.search(t))
    abroad = bool(ABROAD.search(t))
    if anchor_title:
        score += 3; why.append("Venezuela en el titular +3")
    elif REGIONAL.search(t) and ENERGY.search(t):
        score += 2; why.append("energía regional +2")
    elif abroad or GLOBAL_LEAD.search(t) and re.search(r"s&p|wall street|nasdaq|dow|goldman|morgan|\bfed\b|reserva federal|bitcoin|tesoro de ee", t, re.I):
        if N.is_global_relevant(t) or GLOBAL_LEAD.search(t):
            return {"ok": True, "scope": "global", "score": 0, "reason": "otro país o Wall Street: a Mercados globales"}
        return {"ok": False, "scope": "ve", "score": 0, "reason": "otro país sin mención a Venezuela"}
    elif ve_outlet:
        score += 2; why.append("medio venezolano, tema local +2")
    elif summary and N.RELEVANT.search(summary):
        score += 1; why.append("Venezuela solo en el resumen +1")
    else:
        return {"ok": False, "scope": "ve", "score": 0, "reason": "sin mención a Venezuela"}

    econ = len({m.group(0).lower() for m in N.ECON.finditer(t_econ)} | {m.group(0).lower() for m in CORE.finditer(t_econ)})
    pol = bool(N.POL_OK.search(t))
    strong = bool(N.STRONG.search(t_econ))
    core = bool(CORE.search(t_econ))
    if econ and core:
        pts = min(4, 1 + econ); score += pts; why.append(f"tema económico +{pts}")
    elif econ:  # solo palabras generales («empresa», «mercado», «industria»…): cuenta poco
        why.append("tema económico general +0")
    elif pol and anchor_title:
        score += 1; why.append("política permitida +1")
    elif pol:
        why.append("política sin Venezuela en el titular +0")
    else:
        return {"ok": False, "scope": "ve", "score": score, "reason": "sin tema económico ni político permitido"}
    if N.categorize(f"{t} {summary or ''}") == "politica" and not pol and not N.ECON_POLICY.search(t):
        return {"ok": False, "scope": "ve", "score": score, "reason": "política sin medida económica"}

    if MAJORS.search(t) and DEALS.search(t):
        score += 2; why.append("petrolera internacional con acuerdo o inversión +2")
    for rx, pen, label, softens in ((CRIME, 6, "suceso o crimen", True), (PERSONAL, 3, "historia personal", False), (HEALTH_PR, 5, "salud o promoción", False),
                                     (SOCIAL, 5, "tema social o educativo", False), (SCANDAL, 6, "escándalo o corrupción", False),
                                     (SHOWBIZ, 6, "espectáculos", False), (ROUTINE, 5, "nota de rutina", False), (PROMO, 4, "promoción o evento", False),
                                     (SECURITY, 3, "seguridad", True), (N.NOISE, 4, "ruido", True), (N.TONE, 3, "tono", True)):
        if rx.search(t_noise if rx is N.NOISE else t):
            p = 1 if ((softens and (strong or (rx is SECURITY and (econ or pol)))) or (rx is SOCIAL and SOCIAL_ECON.search(t))) else pen
            score -= p; why.append(f"{label} −{p}")

    if _in(source or "", q.get("nivel1", [])):
        score += 2; why.append("fuente de nivel 1 +2")
    elif not aggregator:
        score += 1; why.append("medio con RSS propio +1")
    elif not _in(source or "", q.get("conocidas", [])):
        score -= 2; why.append("fuente desconocida −2")

    ok = score >= UMBRAL
    return {"ok": ok, "scope": "ve", "score": score, "reason": ("; ".join(why) if ok else f"puntaje {score} < {UMBRAL}: " + "; ".join(why))}


def category(text: str) -> str:
    """Tema de la noticia, sin confundir «acciones de seguridad» con acciones de bolsa."""
    from . import news as N
    return N.categorize(NOT_SHARES.sub(" ", text))


# medios venezolanos (misma lista que lib/newsgroup.ts → VE_SOURCES, más algunos regionales)
VE_OUTLETS = ["Banca y Negocios", "Finanzas Digital", "Tal Cual", "El Estímulo", "Ecosistema", "Bitácora Económica", "Venevisión",
              "Efecto Cocuyo", "El Nacional", "Noticias Venevision", "El Universal", "Últimas Noticias", "Globovisión", "Descifrado",
              "Petroguía", "El Pitazo", "Runrunes", "2001", "Crónica Uno", "Prodavinci", "El Periodiquito", "Diario La Calle", "Unión Radio",
              "La Patilla", "Panorama", "El Carabobeño", "Notitarde", "Caracas Chronicles", "Aporrea", "VTV", "Radio America"]


def company_ok(title: str, source: str | None) -> bool:
    """Noticia de un emisor de la BVC: el nombre de la empresa no basta («Banco Provincial» también es un banco argentino
    con equipo de básquet). Entra si el medio es venezolano o conocido, o si el titular nombra a Venezuela."""
    q = quality()
    if _in(source or "", q.get("bloqueadas", [])) or SPORTS.search(title or ""):
        return False
    # (RELEVANT y VE_SPECIFIC no sirven aquí: incluyen los nombres de los propios emisores)
    if re.search(r"venezuel|venezolan|caracas|bol[ií]var(es)?\b|\bbcv\b|\bbvc\b|sudeban|sunaval", title or "", re.I):
        return True
    return _in(source or "", VE_OUTLETS) or _in(source or "", q.get("nivel1", [])) or _in(source or "", q.get("conocidas", []))
