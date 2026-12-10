"""Noticias económicas de Venezuela vía RSS, clasificadas por tema con palabras clave."""
from __future__ import annotations

import datetime as dt
import re
import calendar
import os
import json
import pathlib
import time

import feedparser

from .common import Run, clean_text, fetch, upsert
from .news_filter import VE_OUTLETS, evaluate
from .news_filter import category as nf_category

REJECTS: list[dict] = []  # titulares descartados en esta corrida (se guardan en news_rejects)


def is_ve_outlet(source: str | None, require_relevance: bool) -> bool:
    """Medio venezolano (o página de un medio dedicada a Venezuela): sus titulares sin otro país se toman como locales."""
    return not require_relevance or any(v.lower() in (source or "").lower() for v in VE_OUTLETS)


CONFIG = pathlib.Path(__file__).resolve().parent.parent / "config" / "news_feeds.json"


def load_feeds() -> list[dict]:
    return json.loads(CONFIG.read_text(encoding="utf-8"))["feeds"]


CATEGORIES = [  # orden = prioridad. Cambiario y precios van en economía; sanciones en política.
    ("deuda", r"bonos? (soberan|de la rep|de pdvsa|venz)|eurobono|deuda (externa|p[uú]blica|soberana)|reestructuraci[oó]n de (la )?deuda|acreedor|default|impago|riesgo pa[ií]s|\bembi\b|bondholder|debt restructuring|sovereign bond|creditors"),
    ("mineria", r"miner[ií]a|minero|\boro\b|coltan|coltán|hierro|bauxita|arco minero|ferrominera|\bcvg\b|mining|\bgold\b|iron ore"),
    ("petroleo", r"petr[oó]le|pdvsa|crudo|barril|chevron|opep|opec|\boil\b|crude|gas natural|\bgas\b|refiner|hidrocarbur|merey|faja|citgo|\blng\b"),
    ("economia", r"intervenci[oó]n cambiaria|tipo de cambio|d[oó]lar (oficial|paralelo|bcv)|tasa (bcv|oficial)|inflaci[oó]n|\binpc\b|liquidez|reservas internacionales|\bpib\b|devaluaci|exchange rate|inflation"),
    ("banca", r"\bbanc[oa]s?\b|cr[eé]dito|encaje|sudeban|dep[oó]sito|cartera crediticia|\bbank|\bloan|fintech|cashea"),
    ("mercados", r"bolsa de valores|\bbvc\b|\bibc\b|acciones|papeles comerciales|sunaval|casa de bolsa|stock|\bshares\b|bolpriaven"),
    ("agro", r"agr[ií]col|cosecha|ma[ií]z|arroz|caf[eé]|cacao|ganad|fedeagro|fertiliz|\bagro|siembra|alimentos"),
    ("politica", r"ofac|sanci[oó]n|licencia general|sanction|general license|elecci|asamblea nacional|tsj|gobierno|presiden|canciller|di[aá]logo|oposici|delcy|trump|rubio|embajad|ministr|diplomac|machado|maduro|cabello|political|election|government"),
    ("economia", r"inflaci[oó]n|\bpib\b|econom|import|export|liquidez|reservas|recaudaci|seniat|presupuesto|d[oó]lar|tipo de cambio|bol[ií]var|divisa|intervenci[oó]n cambiaria|salario|precios|gdp|inflation|economy|exchange rate"),
]
RELEVANT = re.compile(r"venezuel|venezolan|venezuelan|caracas|\bbcv\b|pdvsa|bol[ií]var|sudeban|seniat|sunaval|\bbvc\b|fedec[aá]maras|conindustria|consecomercio|"
                      r"delcy|maracaibo|zulia|carabobo|anzo[aá]tegui|monagas|guayana|orinoco|\bfaja\b|corpoelec|cantv|cashea|citgo|"
                      r"esequibo|bolpriaven|casa de bolsa|banesco|mercantil|provincial|bancaribe|banco de venezuela|\bbnc\b|maduro|machado", re.I)
# temas que no son de Venezuela (salvo que el titular también la mencione): se descartan aunque vengan de medios venezolanos
# temas que no son de Venezuela (salvo que el titular también la mencione)
FOREIGN_HARD = re.compile(r"\bir[aá]n\b|ormuz|hormuz|\bPIF\b|saud[ií]|arabia|emiratos|dub[aá]i|fenalco|israel|gaza|ucrania|ukraine|rusia\b|putin|zelensk|taiw[aá]n|corea del norte|"
                          r"bitcoin|ethereum|\bcripto|crypto|\bnft\b|blockchain|memecoin|solana|dogecoin|lazarus|trader ?traitor|"
                          r"champions|f[uú]tbol|mundial de|nba\b|mlb\b|hollywood|celebrity", re.I)
FOREIGN_COUNTRY = re.compile(r"argentina|milei|chile\b|per[uú]\b|ecuador|bolivia|m[eé]xico|brasil|lula|colombia(?! .*venezuel)|petro\b", re.I)
# noticias internas de otros países (sin Venezuela en el titular): fuera, salvo mercados globales que mueven a Venezuela
OTHER_COUNTRY = re.compile(r"\b(francia|franc[eé]s|espa[nñ]a|espa[nñ]ol(a|es)?|alemania|alem[aá]n|italia|italian|reino unido|brit[aá]nic|portugal|"
                           r"china|chin[oa]s?|jap[oó]n|india|rusia|ucrania|turqu[ií]a|canad[aá]|panam[aá]|costa rica|rep[uú]blica dominicana|cuba|"
                           r"uruguay|paraguay|guatemala|honduras|nicaragua|el salvador|guyana|trinidad|europa|uni[oó]n europea|"
                           r"france|spain|germany|italy|united kingdom|britain|japan|russia|canada|europe)\b", re.I)
GLOBAL_MKT = re.compile(r"petr[oó]le|crudo|\boil\b|brent|\bwti\b|opep|opec|\boro\b|\bgold\b|\bfed\b|reserva federal|wall street|"
                        r"mercados globales|materias primas|commodit", re.I)
FOREIGN = re.compile(f"{FOREIGN_HARD.pattern}|{FOREIGN_COUNTRY.pattern}", re.I)
# noticias de empresas (p. ej. «Grupo Nutresa de Colombia registra utilidad»): en medios venezolanos se aceptan
BUSINESS = re.compile(r"empresa|compa[nñ][ií]a|grupo\b|adquiri|adquisici|utilidad|ganancia|ventas|inversi[oó]n|invertir|aerol[ií]nea|vuelos|"
                      r"planta|f[aá]brica|exportaci|importaci|comercio|acuerdo|alianza|franquicia|marca", re.I)


# Perfil inversor: la web solo muestra noticias útiles para quien sigue la economía y los mercados de Venezuela.
# NOISE = sucesos, crimen, migración, deportes, farándula, armamento: se descartan aunque mencionen a Venezuela,
# salvo que el titular tenga además un tema económico fuerte (p. ej. «ataque a oleoducto de PDVSA»).
NOISE = re.compile(r"\beln\b|guerrill|disidencias?\b|\bfarc\b|tren de aragua|homicid|asesin|femicid|feminicid|utopix|secuestr|sicari|tirote|balacera|"
                   r"\brob[oó]\b|hurto|estafa|\bcicpc\b|sucesos|abuso sexual|violaci[oó]n de una|"
                   r"deport|expulsi[oó]n|expulsad|repatriad|vuelta a la patria|caravana de migrantes|migrantes varados|"
                   r"accidente|choque|fallecid|incendio forestal|lluvias|inundaci|sismo|temblor|deslave|"
                   r"f[uú]tbol|b[eé]isbol|baloncesto|vinotinto|\blvbp\b|futve|copa (libertadores|sudamericana|am[eé]rica)|campeonato|torneo|\bgol(es)?\b|"
                   r"carabobo fc|deportivo t[aá]chira|caracas fc|magallanes|leones del caracas|navegantes|tiburones de la guaira|cardenales de lara|"
                   r"\bnba\b|\bmlb\b|grandes ligas|ol[ií]mpic|miss (venezuela|universo)|concierto|far[aá]ndula|telenovela|hor[oó]scopo|loter[ií]a|"
                   r"\bdron(es)?\b|\bdrones?\b|misiles?\b|soccer|baseball|football|murder|homicide|kidnap|deport|migrants? (stranded|deported)|"
                   r"\bgang\b|shooting|earthquake|flood|"
                   # protestas, reclamos vecinales y vida universitaria/escolar: no son noticias para inversionistas
                   r"protest|manifestaci[oó]n|marcha (de|por|hacia)|plant[oó]n|cacerolazo|vecinos|comunidad (universitaria|educativa)|universitari|"
                   r"estudiant|semestre|\bucla\b|\bucv\b|\bluz\b|\bula\b|liceo|escuela|docentes? (protest|exig)|exige[n]? (a|al|que)|reclaman|denuncian? (fallas|falta)|"
                   r"^video\b|#\d{1,2}(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\b|"
                   # sucesos, cárceles, premios y deportes que se colaban
                   r"incendio|cobr[oó] la vida|murieron|\bmuert[oe]s?\b|menores de edad|\bmenores\b|excarcel|\bpresos?\b|c[aá]rcel|el rodeo|tocor[oó]n|"
                   r"detenid|privad[oa] de libertad|liberar[aá]n?\b|premio|postulaci|concurso|certamen|festival|pitcheo|s[uú]per ronda|premier 12|"
                   r"jonr[oó]n|\binning|cl[aá]sico mundial|serie del caribe|tragedia|v[ií]ctimas|"
                   # gestión pública que no es económica: tránsito, motorizados, educación, salud, seguridad ciudadana
                   r"motorizad|tr[aá]nsito|seguridad vial|vialidad|ministerio (de|del poder popular para la) (educaci|salud|transporte)|"
                   r"educaci[oó]n|\bsalud\b|vacun|hospital|seguridad ciudadana|operativo|patrullaje|jornada (de|m[eé]dica)|cuadrantes de paz", re.I)
# tema económico, empresarial o de política pública (lo que interesa a un inversionista)
ECON = re.compile(r"econom|crec|\bpib\b|inflaci|precio|d[oó]lar|bol[ií]vares\b|divisa|cambiari|petr[oó]le|crudo|barril|\bgas\b|oleoduct|gasoduct|refiner|pdvsa|"
                  r"chevron|repsol|\beni\b|maurel|ongc|reliance|citgo|opep|opec|miner|\boro\b|hierro|alumini|banc[oa]|cr[eé]dito|bolsa|acciones|bonos?\b|deuda|"
                  r"riesgo pa[ií]s|sanci|licencia|ofac|export|import|arancel|comercio|comercial|inversi[oó]n|inversiones|inversionista|invertir|invierte|\bempresas?\b|compa[nñ][ií]a|adquier|adquisi|"
                  r"negocio|mercado|salario|ingreso m[ií]nimo|impuest|seniat|recaudaci|presupuesto|fiscal|decreto|\bley\b|reforma|gaceta|"
                  r"consecomercio|fedec[aá]maras|conindustria|venamcham|cavecol|el[eé]ctric|medidas|corpoelec|megavatio|aerol[ií]nea|vuelos|turismo|agro|cosecha|"
                  r"alimento|industria|f[aá]brica|planta|producci[oó]n|construcci|vivienda|telecom|cantv|\bbcv\b|\bfmi\b|\bimf\b|\bbid\b|\bcaf\b|"
                  r"acuerdo comercial|acuerdo energ|acuerdo petrol|acuerdo miner|negociaci[oó]n (comercial|petrolera|de deuda)|"
                  r"growth|\bgdp\b|\boil\b|barrel|sanction|license|invest|\bbank|\bbond|\bdebt|market|stock|compan|deal|acquisi|tariff|trade|"
                  r"trade deal|energy|mining|gold|refin|shipping|tanker|cargo|\bfirms?\b|business", re.I)
# Política: solo designaciones, eventos diplomáticos y sanciones/licencias. El resto de la política (declaraciones,
# anuncios de dirigentes, polémicas) se descarta salvo que sea una medida económica concreta.
POL_OK = re.compile(r"design|nombra|nombramiento|juramenta|nuev[oa] (ministr|president|canciller|embajador|director|gobernador|vicepresident)|"
                    r"asume (como|la presidencia|el ministerio|el cargo)|ministr[oa] (de|para)|embajad|canciller|diplom|visita oficial|gira (por|oficial)|"
                    r"cumbre|bilateral|reuni[oó]n con|se re[uú]nen? con|cooperaci[oó]n|memorando|aprueb|aprobad|aprobaci[oó]n|sancion[oó] la ley|sancionad[oa] la ley|promulg|"
                    r"\bley (de|del|org[aá]nica)|reforma (de la )?ley|(primera|segunda) discusi[oó]n|restablec|relaciones con|ofac|sanci[oó]n(es)?\b|licencia general|"
                    r"appoint|named|ambassador|embassy|diplomat|summit|state visit|sanction|general license", re.I)
ECON_POLICY = re.compile(r"decreto|gaceta oficial|arancel|impuest|export|import|inversi|hidrocarbur|miner|bonos?\b|deuda|presupuesto|salari|"
                         r"\bbcv\b|petr[oó]le|crudo|tipo de cambio|inflaci|tariff|oil|crude|bond|debt|budget", re.I)
# tono de confrontación o amarillista: fuera, salvo tema económico fuerte en el titular
TONE = re.compile(r"\badmite\b|arremete|\bacusa|critica|cuestiona|pol[eé]mic|esc[aá]ndalo|responde a|amenaza|arremeti|lanza (dura|fuerte)|"
                  r"querell|demanda (contra|a)\b|se robaron|robaron|corrupci|a oscuras|opositor|oposici[oó]n|campamento|desmantel|denuncia|"
                  r"enfrentamiento|conflicto|tensi[oó]n|rechaza|condena|exige|"
                  r"blasts|slams|lashes out|accuses|opposition|lawsuit|sues|corruption|condemn|"
                  # conflictos bélicos y operaciones militares: nunca
                  r"bombarde|\bbomb|militar|military|operaci[oó]n(es)? (militar|armada|encubierta)|ataque|atac[oó]|atacan|misil|\bdron|drone|tropas|troops|"
                  r"soldad|guerra\b|\bwar\b|b[eé]lic|invasi[oó]n|invasion|invadir|despliegue|deploy|buque de guerra|warship|portaaviones|aircraft carrier|"
                  r"\bnavy\b|armada\b|fuerzas armadas|\bfanb\b|pent[aá]gono|pentagon|ofensiva|strikes? on|airstrike|intervenci[oó]n militar|"
                  r"narcolancha|lanchas? (con droga|del narco)|drug boats?|cartel de los soles|terroris", re.I)
STRONG = re.compile(r"petr[oó]le|crudo|oleoduct|gasoduct|pdvsa|chevron|econom|inversi[oó]n|inversiones|empresa|export|import|sanci[oó]n(es)?\b|bonos|deuda|\bbcv\b|\boil\b|pipeline|sanction|\binvest(s|ment|ments|or|ors|ing)?\b", re.I)


FOOTER = re.compile(r"(la entrada|the post)\s.*?(apareci[oó] primero en|appeared first on)\s.*$|\[…\]|\[\.\.\.\]", re.I | re.S)


def clean_summary(summary: str | None, title: str = "") -> str | None:
    """Quita el pie de los RSS de WordPress («La entrada … apareció primero en Banca y Negocios»), que
    confundía la clasificación (la palabra «Banca») y la relevancia."""
    if not summary:
        return None
    import html as _html
    s_ = FOOTER.sub("", _html.unescape(summary).replace("\xa0", " ")).strip()
    if not s_ or (title and s_.startswith(title[:40])):
        return None
    return s_


def is_relevant(title: str, summary: str | None, strict: bool) -> bool:
    """Perfil inversor: fuera sucesos, crimen, migración, deportes y armamento; hace falta un tema económico,
    empresarial o de política pública. Medios venezolanos (strict=False): se acepta todo salvo temas claramente extranjeros que no mencionen
    a Venezuela en el titular. Medios internacionales y búsquedas (strict=True): el titular o el resumen deben
    mencionar Venezuela o algo propio del país."""
    blob = f"{title} {summary or ''}"
    if NOISE.search(title) and not STRONG.search(title):
        return False
    if re.fullmatch(r"[\w.]+(-[\w.]+)+", title.strip()):  # titulares rotos tipo «Maduro-Ley-Emprendimientos»
        return False
    if not ECON.search(title) and not POL_OK.search(title):  # tema económico o político permitido, en el titular
        return False
    if TONE.search(title):  # conflicto o tono amarillista: fuera siempre
        return False
    if categorize(blob) == "politica" and not POL_OK.search(blob) and not ECON_POLICY.search(title):
        return False
    if OTHER_COUNTRY.search(title) and not RELEVANT.search(title) and not GLOBAL_MKT.search(title):
        return False
    if RELEVANT.search(title):
        return True
    if FOREIGN_HARD.search(title):
        return False
    if FOREIGN_COUNTRY.search(title) and (strict or not BUSINESS.search(title)):
        return False
    if strict:
        return bool(summary and RELEVANT.search(summary))
    return True


# ---- Mercados globales (Yahoo Finance, CNBC, MarketWatch, Reuters...): pestaña aparte con su propio filtro
GLOBAL_OK = re.compile(r"stock|shares|equit|wall street|s&p|nasdaq|dow\b|index|futures|market|rally|sell-?off|bond|treasur|yield|\bfed\b|federal reserve|powell|"
                       r"rate (cut|hike)|interest rate|inflation|\bcpi\b|\bpce\b|jobs report|payroll|unemployment|gdp|recession|economy|earnings|revenue|profit|"
                       r"guidance|forecast|ipo|merger|acquisi|deal|buyback|dividend|oil|crude|brent|opec|gold|silver|copper|commodit|bitcoin|crypto|dollar|"
                       r"currency|euro\b|yen|ecb|bank of (japan|england)|tariff|trade|investor|analyst|upgrade|downgrade|etf|fund|"
                       r"bolsa|acciones|mercado|bonos|tasas|inflaci|reserva federal|petr[oó]leo|d[oó]lar|econom|empresa|resultados|ganancias", re.I)
GLOBAL_NOISE = re.compile(r"celebrit|royal|murder|shooting|killed|dies at|obituar|recipe|travel tips|horoscope|lottery|football|soccer|nba|nfl|mlb|"
                          r"election (results|poll)|campaign trail|ukraine war|missile|drone strike|airstrike|troops|military|gaza|hamas|hezbollah|"
                          r"best credit card|mortgage rates today|savings rates today|cd rates|personal finance|how to|you should|ways to", re.I)


# pestaña de mercados globales: solo lo que mueve el mercado en su conjunto (bancos centrales, tasas, datos macro, índices,
# petróleo, oro, dólar, aranceles). Fuera resultados de empresas sueltas, recomendaciones de acciones y finanzas personales.
GLOBAL_CORE = re.compile(r"\bfed\b|federal reserve|powell|fomc|rate (cut|hike)s?|interest rates?|treasur|yields?\b|inflation|\bcpi\b|\bpce\b|"
                         r"jobs report|payrolls?|unemployment|\bgdp\b|recession|wall street|s&p|nasdaq|\bdow\b|stock market|global (markets|stocks)|"
                         r"stocks? (rally|fall|slide|slump|jump|surge|tumble|close|end|open|futures)|\boil\b|crude|brent|\bwti\b|opec|\bgold\b|copper|"
                         r"dollar|\becb\b|bank of (japan|england)|central banks?|china'?s? (economy|exports|stimulus)|tariffs?|trade (war|deal)|"
                         r"emerging markets|latin america|bitcoin|"
                         r"reserva federal|tasas? de inter[eé]s|inflaci[oó]n|petr[oó]leo|crudo|d[oó]lar|bolsas?|wall street|bancos? centrales?|"
                         r"mercados (globales|emergentes)|aranceles?|recesi[oó]n|\bpib\b", re.I)
GLOBAL_JUNK = re.compile(r"stocks? to (buy|watch|own)|should you (buy|sell)|buy now|top \d+ (stocks|etfs)|best (stocks|etfs|dividend)|dividend stocks|"
                         r"millionaire|retire(ment|e)?\b|social security|motley|penny stocks?|price prediction|is it time to|here'?s why|what to know|"
                         r"could soar|undervalued|\d+ reasons|my (portfolio|favorite)|i'?m buying|analyst (says|sees)|price target", re.I)


def is_global_relevant(title: str) -> bool:
    return (bool(GLOBAL_OK.search(title)) and bool(GLOBAL_CORE.search(title)) and not GLOBAL_NOISE.search(title)
            and not GLOBAL_JUNK.search(title) and not TONE.search(title))


def categorize(text: str) -> str:
    t = text.lower()
    for cat, rx in CATEGORIES:
        if re.search(rx, t):
            return cat
    return "economia"


def parse_feed(content: bytes, default_source: str | None, lang: str, require_relevance: bool, scope: str = "ve") -> list[dict]:
    feed = feedparser.parse(content)
    out = []
    # solo lo reciente: 3 días (2 en mercados globales). Antes 10 días: cada corrida re-evaluaba y consultaba cientos de notas viejas
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2 if scope == "global" else 3)
    for e in feed.entries:
        title = clean_text(e.get("title"), 300)
        link = e.get("link")
        if not title or not link:
            continue
        source = default_source
        src = e.get("source")
        if not source and src:
            source = src.get("title") if isinstance(src, dict) else getattr(src, "title", None)
        google = "news.google.com" in link
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3].strip()
        elif google:  # Google añade « - Medio» al titular: se quita antes de evaluarlo (si no, «Juvencio Molina - Banca y Negocios» pasaba por titular)
            title = re.sub(r"\s+-\s+[^-]{2,40}$", "", title).strip()
        tp = e.get("published_parsed") or e.get("updated_parsed")
        published = dt.datetime.fromtimestamp(calendar.timegm(tp), dt.timezone.utc) if tp else dt.datetime.now(dt.timezone.utc)
        if published < cutoff:
            continue
        # Google News no trae resumen propio (repite titulares de otras notas): se ignora
        summary = None if (not default_source or google) else clean_summary(clean_text(e.get("summary"), 400), title)
        blob = f"{title} {summary or ''}"
        if scope == "global":
            if not is_global_relevant(title):
                continue
            out.append({"url": link, "title": title, "source": source or "—", "published_at": published.isoformat(),
                        "summary": summary, "category": "global", "lang": lang})
            continue
        # filtro v2 por puntaje (ingest/news_filter.py): lo descartado se guarda con su motivo en news_rejects
        v = evaluate(title, summary, source, ve_outlet=is_ve_outlet(source, require_relevance), aggregator=default_source is None)
        row = {"url": link, "title": title, "source": source or "—", "published_at": published.isoformat(), "summary": summary, "lang": lang}
        if not v["ok"]:
            if v["score"] >= 2:  # solo los casi-aceptados se guardan para revisión (lo demás es ruido evidente)
                REJECTS.append({**row, "reason": v["reason"][:300], "score": v["score"]})
            continue
        out.append({**row, "category": "global" if v["scope"] == "global" else nf_category(blob)})
    return out


def google_fallback(f: dict) -> list[dict] | None:
    """Si el RSS propio del medio no responde (bloqueo a GitHub), busca el mismo medio en Google News."""
    from urllib.parse import quote, urlparse
    if f.get("kind") == "agregador":
        return None
    dom = urlparse(f["url"]).netloc.removeprefix("www.")
    es = f.get("lang", "es") == "es"
    q = quote(f"site:{dom} when:3d")
    url = (f"https://news.google.com/rss/search?q={q}&hl=es-419&gl=VE&ceid=VE:es-419" if es
           else f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en")
    try:
        got = parse_feed(fetch(url, timeout=30, retries=2).content, f["name"], f.get("lang", "es"), f.get("filter", True), f.get("scope", "ve"))
    except Exception:  # noqa: BLE001
        return None
    for it in got:  # Google añade " - Medio" al titular
        it["title"] = re.sub(r"\s+-\s+[^-]{2,40}$", "", it["title"]).strip()
    return got


OLD_CATS = ("cambiario", "precios", "sanciones")


def cleanup(days: int = 45) -> int:
    """Quita de la base las noticias recientes que no son sobre Venezuela (reglas actuales)."""
    from .common import delete, select
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).isoformat()
    feeds = load_feeds()
    ve = {re.sub(r"\s*\((RSS|búsqueda|economía)\)$", "", f["name"]) for f in feeds if not f.get("filter", True)}
    own = {re.sub(r"\s*\((RSS|búsqueda|economía)\)$", "", f["name"]) for f in feeds if f.get("kind") != "agregador"}
    cols = "url,title,summary,source,symbols,category,published_at,lang"
    bad = [x["url"] for x in select("news", {"select": cols, "published_at": f"gte.{since}"})
           if x.get("category") == "global" and not is_global_relevant(x["title"])]
    # filtro v2 también sobre lo ya guardado: lo que no pasa se mueve a news_rejects (se puede recuperar) y lo que es
    # de mercados internacionales pasa a su pestaña
    moved, to_global = [], []
    for x in select("news", {"select": cols, "published_at": f"gte.{since}", "category": "neq.global"}):
        if x.get("symbols"):
            from .news_filter import company_ok
            if not company_ok(x["title"], x.get("source")):  # homónimo de otro país etiquetado con un símbolo
                bad.append(x["url"])
                moved.append({k: x.get(k) for k in ("url", "title", "source", "published_at", "summary", "lang")} | {"reason": "emisor: medio desconocido sin mención a Venezuela", "score": 0})
            continue
        v = evaluate(x["title"], clean_summary(x.get("summary"), x["title"]), x.get("source"),
                     ve_outlet=is_ve_outlet(x.get("source"), x.get("source") not in ve), aggregator=x.get("source") not in own)
        if v["ok"] and v["scope"] == "global":
            to_global.append({k: x[k] for k in ("url", "title", "source", "published_at", "summary", "lang")} | {"category": "global"})
        elif not v["ok"]:
            bad.append(x["url"])
            moved.append({k: x.get(k) for k in ("url", "title", "source", "published_at", "summary", "lang")} | {"reason": v["reason"][:300], "score": v["score"]})
    if to_global:
        upsert("news", to_global, "url")
    if moved:
        try:
            upsert("news_rejects", moved, "url")
        except Exception:  # noqa: BLE001
            pass
    # se borran en lotes de 40 (antes era una por una y, con muchas, la corrida se hacía larga)
    import time
    t0 = time.time()
    for i in range(0, len(bad), 40):
        if time.time() - t0 > 60:
            break  # el resto se borra en la próxima corrida
        chunk = [u for u in bad[i:i + 40] if '"' not in u]
        try:
            delete("news", {"url": "in.(" + ",".join(f'"{u}"' for u in chunk) + ")"})
        except Exception:  # noqa: BLE001
            for u in chunk:
                try:
                    delete("news", {"url": f"eq.{u}"})
                except Exception:  # noqa: BLE001
                    pass
    return len(bad)


def recategorize(days: int = 30) -> int:
    """Vuelve a clasificar las noticias de los últimos días con las reglas actuales (solo guarda las que cambian)."""
    from .common import select
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).isoformat()
    rows = select("news", {"select": "url,title,summary,source,published_at,category,lang", "published_at": f"gte.{since}"})
    # fuentes de mercados globales: siempre a su pestaña (antes se colaban en Inicio como noticias de Venezuela)
    glob = {re.sub(r"\s*\((RSS|búsqueda)\)$", "", f["name"]) for f in load_feeds() if f.get("scope") == "global"}
    changed = []
    for x in rows:
        if x.get("category") == "global":
            continue
        if x.get("source") in glob:
            x["category"] = "global"
            changed.append(x)
            continue
        c = categorize(f"{x['title']} {clean_summary(x.get('summary'), x['title']) or ''}")
        if c != x.get("category"):
            x["category"] = c
            changed.append(x)
    return upsert("news", changed, "url") if changed else 0


def keep_first_seen(items: list[dict]) -> list[dict]:
    """Noticias recicladas: algunos medios (y Google News) vuelven a fechar notas viejas. Sin esto, la nota
    «renacía» con fecha de hoy, subía en la web y salía otra vez por Telegram.
    - Enlace ya guardado → no se vuelve a escribir (conserva su fecha original).
    - Enlace nuevo que cuenta una historia ya guardada hace más de 3 días → se guarda con la fecha de la primera."""
    from .common import select
    from .alerts import near_same as same_story  # titular casi idéntico: una noticia nueva del mismo tema no se re-fecha
    if not items:
        return items
    known: set[str] = set()
    urls = [it["url"] for it in items]
    for i in range(0, len(urls), 30):
        try:
            got = select("news", {"select": "url", "url": "in.(" + ",".join('"' + u.replace('"', '') + '"' for u in urls[i:i + 30]) + ")"})
            known |= {x["url"] for x in got}
        except Exception:  # noqa: BLE001
            pass
    fresh = [it for it in items if it["url"] not in known]
    if not any(it.get("category") != "global" for it in fresh):
        return fresh
    now = dt.datetime.now(dt.timezone.utc)
    try:
        old = select("news", {"select": "title,published_at", "published_at": f"gte.{(now - dt.timedelta(days=14)).isoformat()}",
                              "created_at": f"lt.{(now - dt.timedelta(days=3)).isoformat()}", "category": "neq.global"})
    except Exception:  # noqa: BLE001
        old = []
    for it in fresh:
        if it.get("category") == "global":
            continue
        prev = [o for o in old if same_story(it["title"], o["title"])]
        if prev:
            first = min(o["published_at"] for o in prev)
            if first < it["published_at"]:
                it["published_at"] = first
    return fresh


def _too_soon() -> bool:
    """La corrida frecuente llega cada ~15 min; las noticias bastan cada 30 min en horario de mercado (lun-vie 8 a. m.–7 p. m.
    de Caracas) y cada hora el resto del tiempo. Menos consultas a Supabase y a Google News. NEWS_FORCE=1 la fuerza."""
    if os.environ.get("NEWS_FORCE") or os.environ.get("NEWS_DEEP"):
        return False
    from .common import select
    now = dt.datetime.now(dt.timezone.utc)
    gap = 25 if (now.weekday() < 5 and 12 <= now.hour < 23) else 55
    try:
        last = select("ingest_runs", {"select": "started_at", "job": "eq.news", "order": "started_at.desc", "limit": 1})
    except Exception:  # noqa: BLE001
        return False
    if not last:
        return False
    t = dt.datetime.fromisoformat(last[0]["started_at"].replace("Z", "+00:00"))
    return (now - t).total_seconds() < gap * 60


def _title_key(t: str) -> str:
    return re.sub(r"[^a-z0-9áéíóúñ]+", " ", (t or "").lower()).strip()[:90]


def run():
    if _too_soon():
        return
    with Run("news") as r:
        seen_titles: set[str] = set()
        seen_keys: set[str] = set()  # mismo titular en varios sitios (comunicados sindicados, granjas que copian): se guarda una vez
        items: list[dict] = []
        health: list[dict] = []
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        for f in load_feeds():
            agg = f.get("kind") == "agregador"
            st = {"name": f["name"], "url": f["url"], "lang": f.get("lang", "es"), "last_run": now,
                  "last_ok": None, "last_items": 0, "last_error": None}
            try:
                content = fetch(f["url"], timeout=30, retries=2).content
                got = parse_feed(content, None if agg else re.sub(r"\s*\((RSS|búsqueda)\)$", "", f["name"]), f.get("lang", "es"), f.get("filter", True),
                                 f.get("scope", "ve"))  # medios de mercados globales: pestaña aparte
                if f.get("scope") == "global":  # mercados globales: las 10 más recientes por fuente bastan
                    got = sorted(got, key=lambda x: x["published_at"], reverse=True)[:10]
                for it in got:
                    # el mismo titular en varios medios: se guarda solo la primera vez que aparece (antes se guardaban todos)
                    k = _title_key(it["title"])
                    if it["url"] not in seen_titles and k not in seen_keys:
                        seen_titles.add(it["url"])
                        seen_keys.add(k)
                        items.append(it)
                st.update(last_ok=now, last_items=len(got))
            except Exception as e:  # noqa: BLE001
                got = google_fallback(f)
                if got is not None:
                    for it in got:
                        k = _title_key(it["title"])
                        if it["url"] not in seen_titles and k not in seen_keys:
                            seen_titles.add(it["url"])
                            seen_keys.add(k)
                            items.append(it)
                    st.update(last_ok=now, last_items=len(got), last_error="RSS propio bloqueado; vía Google News")
                else:
                    st["last_error"] = str(e)[:300]
                    r.note(f"{f['name']}: sin respuesta")
            health.append(st)
        items = keep_first_seen(items)
        r.rows = upsert("news", items, "url")
        if REJECTS:
            try:  # tabla de descartadas (Noticias → Descartadas): para revisar qué deja fuera el filtro
                upsert("news_rejects", list({x["url"]: x for x in REJECTS}.values()), "url")
                from .common import delete
                delete("news_rejects", {"seen_at": "lt." + (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=21)).isoformat()})
            except Exception as e:  # noqa: BLE001
                r.note(f"news_rejects: {str(e)[:120]}")
        try:
            # repaso de lo ya guardado con las reglas actuales: completo (45 y 30 días) una vez al día, a las
            # 5 a. m. (9 UTC); en las demás corridas solo los últimos 2 días (ahorra tráfico de Supabase)
            # (lo que entra en cada corrida ya pasó el filtro actual: el repaso solo hace falta cuando cambian las reglas)
            if dt.datetime.now(dt.timezone.utc).hour == 9 or os.environ.get("NEWS_DEEP"):
                n = cleanup(45)
                if n:
                    r.log.info("Noticias fuera de tema retiradas: %d", n)
                r.rows += recategorize(30)
        except Exception as e:  # noqa: BLE001
            r.log.info("recategorizar: %s", e)
        try:  # titulares en español e inglés para la web
            from .translate import run as translate
            n = translate()
            r.log.info("Titulares traducidos: %d", n)
        except Exception as e:  # noqa: BLE001
            r.note(f"Traducción: {str(e)[:120]}")
        try:  # cifras oficiales anunciadas en los titulares (PIB, inflación): entran a la página enseguida
            from .press import from_headlines
            n = from_headlines(2)
            if n:
                r.log.info("Datos tomados de titulares: %d", n)
        except Exception as e:  # noqa: BLE001
            r.note(f"Datos de titulares: {str(e)[:120]}")
        ok = [h for h in health if h["last_ok"]]
        upsert("news_sources", ok, "name")
        upsert("news_sources", [{k: v for k, v in h.items() if k != "last_ok"} for h in health if not h["last_ok"]], "name")
