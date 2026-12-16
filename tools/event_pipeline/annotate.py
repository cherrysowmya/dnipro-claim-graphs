"""Prepare conservative editorial drafts from selected DNIPRO articles."""

from dataclasses import dataclass
from itertools import combinations, product
import re
import unicodedata

from event_pipeline import corpus, review
from event_pipeline.select_articles import compile_terms, hits, searchable


OUTLET_NAMES = {
    "censor": "Censor.NET",
    "china_daily": "China Daily",
    "cnn": "CNN",
    "europeanpravda": "European Pravda",
    "ft": "Financial Times",
    "global_times": "Global Times",
    "izvestia": "Izvestia",
    "kyivpost": "Kyiv Independent",
    "sputnik": "Sputnik",
    "tass": "TASS",
}

SHORT_NAMES = {"china_daily": "CD", "europeanpravda": "EP", "ft": "FT",
               "global_times": "GT", "kyivpost": "KI", "izvestia": "Izvestia"}

STOP = set("""
    about after amid among ahead also another around article because before being
    could from have into like many more most news over report reports reported said
    say says some still such than that their them then there these they this those
    through told today under very want were what when where which while will with
    would year years your
    это этих этом этой этого если как когда кроме после перед заявил заявили
    заявила заявил также чтобы была были быть того тогда уже еще хотя что
""".split())

GENERIC = set("""
    ukraine ukrainian ukraina российск украинск россия russ russian russia
    conflict crisis war operation invasion military force latest world country
    nationals ukraina ukrain affirm government official presiden support forc
    запад украина война конфликт стране россия
""".split())

WEEKDAYS = {
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "понедельник", "вторник", "среду", "четверг", "пятницу", "субботу", "воскресенье",
}

ALIASES = {
    "украин": "ukrain", "росси": "russia", "киев": "kyiv", "київ": "kyiv", "kiev": "kyiv",
    "зеленск": "zelensky", "zelenskyy": "zelensky", "путин": "putin", "байден": "biden",
    "москва": "moscow", "москв": "moscow", "нато": "nato", "донбасс": "donbas", "donbass": "donbas",
    "мариупол": "mariupol", "харьков": "kharkiv", "херсон": "kherson", "буч": "bucha",
    "луганск": "luhansk", "lugansk": "luhansk", "донецк": "donetsk", "одесс": "odesa", "odessa": "odesa",
    "бахмут": "bakhmut", "авдеев": "avdiivka", "кишин": "chisinau", "запорож": "zaporizhzhia",
    "чернобыл": "chornobyl", "chernobyl": "chornobyl", "чёрн": "black", "черн": "black",
    "крым": "crimea", "польш": "poland", "германи": "germany", "франци": "france", "кита": "china",
    "турци": "turkey", "türkiye": "turkey", "блинкен": "blinken", "лавров": "lavrov",
    "макрон": "macron", "эрдоган": "erdogan", "шольц": "scholz", "беларус": "belarus",
    "белорус": "belarus", "молдов": "moldova", "брюссел": "brussels", "лондон": "london",
}

LENSES = {
    "diplomacy": ("Diplomacy and negotiations", r"negotiat|mediat|cease.?fire|peace talks?|peace plan|переговор|перемири|мирн\w* план"),
    "peace_proposals": ("Terms and proposals for peace",
                        r"peace (?:plan|formula|proposals?)|(?:formula|conditions|proposals?) for peace|план мира|формул\w* мира|услови\w* мир"),
    "military": ("Military operations", r"air.?strikes?|counter.?offens|artillery|shelling|missil|bomb(?:ard|ed|s\b|ing)|drone|battlefield|combat|обстрел|бомб|ракет|беспилот|контрнаступ"),
    "assistance": ("Military assistance", r"(?:military|security|defen[cs]e) aid|arm(?:s|ed) deliver|(?:send|provid|suppl)\w* (?:air|arms|weapons|(?:\d+ \S+ ){0,3}tanks)|постав\w* оружи|военн\w* помощ"),
    "aid_decisions": ("Funding and authorization of assistance",
                      r"(?:aid|assistance) (?:package|funding|bill)|fund\w* for (?:military aid|ukraine)|"
                      r"(?:appropriat|authoriz)\w* .{0,35}(?:aid|assistance)|пакет\w* (?:помощ|мер)|финансирован\w* помощ"),
    "withdrawal": ("Withdrawal and repositioning of forces",
                   r"(?:troops|forces|military units) (?:will |would |have |were |were ordered to )?(?:withdraw|retreat|pull(?:ed)? back)|"
                   r"(?:withdraw\w*|retreat\w*|pull\w* back|move\w* away) (?:of troops |of forces )?from|"
                   r"(?:withdrawal|retreat) of (?:\w+ )?(?:troops|forces)|(?:отвод|вывод|отступлени)\w* (?:российск\w* |украинск\w* )?(?:войск|сил)|"
                   r"остав\w* (?:город|Северодонецк)|отош\w* на"),
    "territorial_control": ("Battlefield control of territory",
                            r"(?:retak|recaptur|liberat)\w* (?:operation|territor|land|city|town|village|region|Kharkiv|Kherson|Izium)|"
                            r"(?:troops|forces) (?:took|seized|regained) (?:.{0,25} )?control|"
                            r"(?:controlled|occupied|recaptured|retaken) (?:territor|region|settlement)|"
                            r"освобожден\w* территор|под контролем (?:ВСУ|российск\w*|украинск\w*)|контролируем\w* (?:ВСУ|российск\w*|украинск\w*)"),
    "military_mobilization": ("Mobilization and military service",
                              r"(?:partial|military|mass) mobili[sz]ation|draft\w* (?:reservists|conscripts)|"
                              r"call\w* up (?:troops|reservists|men)|частичн\w* мобилизаци|призыв\w* резервист|мобилизационн\w* указ"),
    "military_command": ("Military command and leadership",
                         r"(?:appoint|replac|remov)\w* .{0,45}(?:as commander|from command|as chief of staff)|"
                         r"military command (?:change|reshuffle)|назнач\w* .{0,30}командующ|смен\w* командовани"),
    "casualties": ("Deaths and injuries", r"casualt|death toll|\b(?:killed|died|wounded|injured|fatalities)\b|погиб|ранен|жертв"),
    "civilian": ("Civilian protection and displacement", r"refugee|humanitarian|civilian|evacuat|displac|бежен|гуманитар|мирн\w* жител|эваку"),
    "economy": ("Economic pressure and restrictions", r"sanction|embargo|trade ban|tariff|export restriction|suspend\w* (?:operation|service|network)|санкци|эмбарго|экспорт\w* огранич"),
    "payment_networks": ("Bank cards and payment services",
                         r"card payments?|card transactions?|(?:international |network )?payment (?:service|system|network|giant)|"
                         r"(?:Visa|Mastercard) (?:cards?|network|payment|suspends?)|банковск\w* карт|плат[её]жн\w* систем"),
    "trade_outlook": ("Trade and growth forecasts",
                      r"(?:trade|growth|GDP|economic) (?:growth )?(?:forecast|outlook|projection)|"
                      r"(?:GDP|trade|gross domestic product) .{0,48}(?:is projected|is forecast|is expected to grow)|"
                      r"прогноз\w* (?:миров\w* торговл|рост\w* ВВП|экономическ\w* рост)"),
    "asset_seizure": ("Seizure and use of frozen assets",
                      r"(?:freez|froz|seiz|confiscat)\w* (?:of )?(?:Russian |sovereign |state )?assets|"
                      r"(?:Russian|frozen|sovereign) assets|арест\w* (?:российск\w* )?актив|изъяти\w* (?:российск\w* )?актив"),
    "oil_trade": ("Oil and gas purchases and sales",
                  r"(?:purchases?|sales?|deliveries|imports?|exports?) (?:of )?(?:Russian |seaborne |crude )?(?:oil|gas|diesel)|"
                  r"(?:Russian |crude )?oil (?:imports?|exports?|purchases?|sales?)|закуп\w* (?:российск\w* )?(?:нефт|газ)|постав\w* (?:российск\w* )?нефт"),
    "oil_price_limits": ("Limits on oil prices",
                         r"(?:oil|crude) price (?:cap|ceiling)|price (?:cap|ceiling) on (?:Russian |crude )?oil|"
                         r"\$\d+ cap on (?:Russian |crude )?oil|(?:нефтян\w* )?потол\w* цен на (?:российск\w* )?нефт"),
    "energy": ("Energy and infrastructure", r"power grid|electric|gas supply|nuclear plant|pipeline|blackout|energy|электр|энерг|газопровод|атомн\w* станц"),
    "accountability": ("Investigation and accountability", r"war crimes?|criminal court|investigat|arrest warrant|расслед|военн\w* преступлен|ордер"),
    "international_inspection": ("International inspections and fact-finding",
                                 r"IAEA (?:mission|team|inspectors)|(?:UN|United Nations) (?:inquiry|investigation|fact.finding mission)|"
                                 r"international (?:inspection|fact.finding team|fact.finding mission)|мисс\w* МАГАТЭ|инспектор\w* МАГАТЭ|расследован\w* ООН"),
    "prisoner_exchange": ("Exchange and release of prisoners",
                          r"prisoner (?:swap|exchange)|(?:exchange|release) of (?:prisoners|captives|POWs|Paul Whelan|Brittney Griner)|"
                          r"the swap included .{0,32}prisoners of war|in exchange, (?:Kyiv|Ukraine|Moscow|Russia) released|"
                          r"(?:released|freed) .{0,28}(?:from captivity|prisoners of war)|"
                          r"обмен\w* (?:пленн|военнопленн|заключенн)|освобожден\w* (?:пленн|военнопленн)"),
    "death_sentences": ("Trials and death sentences",
                        r"sentenc\w* .{0,38}to death|death sentenc|capital punishment|приговор\w* к смертн|смертн\w* казн|высш\w* мер\w* наказан"),
    "domestic": ("Domestic political decisions", r"parliament|referendum|(?:general|presidential) election|political party|парламент|референдум|выбор"),
    "election_interference": ("Foreign influence in elections",
                              r"(?:foreign |election )interference in (?:foreign |national )?elections?|"
                              r"(?:influenc|meddl)\w* .{0,26}(?:foreign |other countries' )?elections?|"
                              r"(?:financ|fund)\w* (?:of )?foreign political part|вмешательств\w* (?:в )?выбор|финансирован\w* иностранн\w* парти"),
    "territorial_claims": ("Annexation and recognition of territorial claims",
                           r"annex\w* (?:.{0,28} )?(?:territor|region|Crimea|Donetsk|Luhansk|Lugansk|Kherson|Zaporizhzhia)|"
                           r"recogniz\w* (?:the |its )?(?:independence|sovereignty) of|(?:accession|joining) of (?:occupied |new )?territor|"
                           r"вступлен\w* в состав России|призн\w* независимост|аннекси\w* территор"),
    "visa_restrictions": ("Visa restrictions and entry requirements",
                          r"visa (?:ban|issuance|restrictions?|requirement)|ban on issuing visas|suspend\w* .{0,25}visa|"
                          r"restrict\w* .{0,45}(?:Schengen visas?|entry of Russian citizens)|"
                          r"визов\w* ограничени|запрет\w* (?:на )?выдач\w* виз|ограничен\w* въезд"),
    "diplomatic_visits": ("Diplomatic visits and leader-level meetings",
                          r"(?:state|official|bilateral|diplomatic) (?:visit|meeting|talks)|"
                          r"(?:arriv|visit)\w* (?:in |to )?(?:Beijing|Paris|Kyiv|China|France|Ukraine)|"
                          r"exchange (?:views|their opinions)|(?:государственн\w*|официальн\w*) визит|"
                          r"переговор\w* с (?:президент|председател)|встреч\w* с (?:президент|председател)"),
    "alliance_membership": ("Membership and accession decisions",
                            r"(?:join\w* |accession to .{0,22}|membership in )(?:the )?(?:EU\b|European Union|NATO|North Atlantic)|"
                            r"(?:EU\b|European Union|NATO|North Atlantic Alliance)['’s ]{1,4}(?:membership|accession|candidate status)|"
                            r"вступлен\w* в (?:ЕС|Евросоюз|НАТО)|членств\w* в (?:ЕС|Евросоюз|НАТО)|статус\w* кандидат"),
    "multilateral_votes": ("Votes and decisions in international bodies",
                           r"(?:UN|United Nations) General Assembly (?:.{0,38} )?(?:vot|suspend)\w*|"
                           r"(?:suspend|expel|remov)\w* .{0,20}from the (?:UN )?Human Rights Council|"
                           r"(?:vot|suspend)\w* .{0,30}Human Rights Council|Генассамбле\w* ООН .{0,25}голос"),
    "arms_control": ("Nuclear arms control commitments",
                     r"New START(?: Treaty)?|nuclear arms (?:reduction|control) treaty|strategic arms reduction|ДСНВ|стратегическ\w* наступательн\w* вооружен"),
    "sport": ("Sport and its wartime conditions",
              r"(?:football|soccer) (?:league|season|championship|stadium)|Ukrainian Premier League|"
              r"air.raid (?:siren|alarm)\w* .{0,38}(?:match|stadium)|футбольн\w* (?:премьер|лига|сезон)|Украинск\w* премьер.лиг"),
    "cultural_events": ("Hosting and participation in cultural events",
                        r"Eurovision (?:Song Contest|contest|hosting|organizers)|host\w* (?:the )?Eurovision|"
                        r"конкурс\w* Евровидени|проведен\w* Евровидени"),
    "food": ("Food supplies and shipping", r"grain|food secur|cargo ship|shipping corridor|зерн|продовольств|грузов\w* суд"),
}

LENS_PATTERNS = {
    key: re.compile(r"(?<!\w)(?:" + pattern + r")\w*", re.IGNORECASE)
    for key, (_, pattern) in LENSES.items()
}
SHORT_ENTITIES = frozenset({"eu", "g7", "g20", "icc", "sco", "un", "wto"})
COMPARISON_PHRASES = {
    "peace_proposal": LENS_PATTERNS["peace_proposals"],
    "ten_proposals": re.compile(r"\b(?:ten|10)[\s-]+(?:proposals?|points?)\b|\b(?:десят\w*|10)\s+пункт\w*", re.IGNORECASE),
}

TITLE_TERMS = re.compile(r"[\w][\w’'-]*", re.UNICODE)
SENTENCE_BREAK = re.compile(
    r"(?<!\b[A-ZА-ЯЁ]\.)(?<!\b(?:US|UK|Mr|Dr)\.)(?<!\b(?:Gen|Sen|Feb|Apr|Aug|Oct|Nov|Dec|Jan)\.)"
    r"(?<=[.!?…])(?:\s+(?=[«“\"'A-ZА-ЯЁ0-9])|(?=[A-ZА-ЯЁ][a-zа-яё]))"
)
CAPTION = re.compile(
    r"https?://|^(?:photo|video|source|credit|also read|related|read more|watch|listen\s+to)\s*[:|/]|"
    r"\b(?:Getty Images|Associated Press file photo|all rights reserved|click here|newsletter|Photo: AFP)\b|"
    r"^(?:Фото|Видео|Источник)\s*:|(?:\[(?:Photo|Xinhua|AFP)|\((?:AP|Reuters) [Pp]hoto)|©|"
    r"^(?:the (?:crash site|aftermath|scene)|pictured)\b|"
    r"\b[\w .’-]+(?:arrives|speaks|poses|gestures|shakes hands)\b.{0,180},\s+"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+\d{1,2}(?:,\s+20\d\d)?\.?$",
    re.IGNORECASE,
)
REPORTING = re.compile(
    r"\b(?:said|says|told|according to|reported|claimed|announced|argued|stated|warned|"
    r"заяви\w*|сообщи\w*|по словам|рассказа\w*|объяви\w*|утвержда\w*|сказа\w*)\b",
    re.IGNORECASE,
)
ASSERTION = re.compile(
    r"\b(?:is|are|was|were|has|have|had|will|would|may|could|did|met|backed|left|gave|sent|won|lost|"
    r"[a-z]{4,}ed|был\w*|буд\w*|[а-яё]{5,}(?:л|ла|ло|ли|ется|ются|ит))\b",
    re.IGNORECASE,
)
WEAK_START = re.compile(
    r"^[“\"«']?(?:also|and|but|he|she|it|they|we|this|that|then|the latter|"
    r"он|она|это|они|также|однако|об этом|в этом|по его словам)\b",
    re.IGNORECASE,
)
WEAK_END = re.compile(
    r"\b(?:to|the|an?|of|with|or|and|nor|in|other|as|that|this|it|its|has|have|is|would|will|by|"
    r"some|new|these|those|few|more|most|much|last|such|on|at|under|from|between|our|their|the\w*selves|"
    r"для|на|по|как|котор\w*|что|будет|его|и|но|или)\b[\s.,…]*$",
    re.IGNORECASE,
)
SUBORDINATE = re.compile(r'^[“"«\']?(?:while|although|because|if|when|whereas|если|когда|хотя|поскольку)\b', re.IGNORECASE)
SENTENCE_START = re.compile(r'^[“"«\'(\-–— 0-9]*[A-ZА-ЯЁ]')
SEPARATE_NEGOTIATION = re.compile(
    r"\bseparately\s+(?:sought|negotiat\w*|pursu\w*|propos\w*|broker\w*)\b",
    re.IGNORECASE,
)


def token_key(value):
    value = value.replace("’", "'").split("'")[0].strip("-").casefold()
    value = unicodedata.normalize("NFKC", value).replace("ё", "е")
    for prefix, canonical in ALIASES.items():
        if value == prefix or (prefix.isascii() is False and value.startswith(prefix)):
            return canonical
    if value.isascii():
        for suffix in ("ings", "ing", "ers", "ed", "es", "s"):
            if value.endswith(suffix) and len(value) - len(suffix) >= 4:
                return value[:-len(suffix)]
    return value


def terms_in(value):
    return {
        key for word in TITLE_TERMS.findall(value)
        if (len(key := token_key(word)) >= 4 or key in SHORT_ENTITIES)
        and not key.isdigit() and key not in STOP and key not in WEEKDAYS
    }


def lens_hits(value):
    return {key for key, expression in LENS_PATTERNS.items() if expression.search(value)}


def balanced_quotes(value):
    return value.count('"') % 2 == 0 and value.count("“") == value.count("”") and value.count("«") == value.count("»")


def excerpt_for(sentence, important):
    """Keep a complete sentence or the opening clause at a natural break."""
    words = sentence.split()
    if (len(words) <= 40 and not WEAK_END.search(sentence.rstrip(".!?…"))
            and balanced_quotes(sentence)):
        return sentence
    for match in reversed(list(re.finditer(r"\s+[—–]\s+|[,;]", sentence))):
        beginning = sentence[:match.start()].strip()
        if (9 <= len(beginning.split()) <= 40 and not SUBORDINATE.match(beginning)
                and important & terms_in(beginning)
                and not WEAK_END.search(beginning) and balanced_quotes(beginning) and ASSERTION.search(beginning)):
            return beginning
    return None


@dataclass(frozen=True)
class Passage:
    lines: tuple
    sentence: str
    quote: str
    terms: frozenset
    lenses: frozenset
    event_terms: frozenset
    anchors: frozenset
    score: float


def passages(article, event_terms, aliases, context=(), related=False):
    article_terms = terms_in(article["title"]) - GENERIC
    title = searchable(article["title"])
    lines = corpus.paragraphs(article["text"])[:110]
    initial = " ".join(searchable(" ".join(lines)).split(maxsplit=220)[:220])
    prominence = {term.label for term in [*hits(title, aliases), *hits(initial, aliases)]}
    article_focus = lens_hits(article["title"])
    important = article_terms | event_terms
    for number, line in enumerate(lines, start=1):
        if CAPTION.search(line) and (len(line) < 390 or line.lower().startswith(("https://", "http://"))):
            continue
        candidates = [(line, (number,))]
        if number < len(lines) and not line.endswith((".", "!", "?", "»", '"', "”")):
            next_line = lines[number]
            if next_line[0].islower() and not CAPTION.search(next_line):
                candidates.append((line + " " + next_line, (number, number + 1)))
        for sentence, locators in ((sentence, locators) for content, locators in candidates
                                    for sentence in SENTENCE_BREAK.split(content)):
            sentence = sentence.strip()
            if not 7 <= len(sentence.split()) <= 115 or CAPTION.search(sentence) or not SENTENCE_START.match(sentence):
                continue
            if sentence.rstrip("\"”»").endswith("?") or not (ASSERTION.search(sentence) or REPORTING.search(sentence)):
                continue
            if SEPARATE_NEGOTIATION.search(sentence):
                continue
            quote = excerpt_for(sentence, important)
            if quote is None or searchable(quote) == title:
                continue
            words = terms_in(quote) - GENERIC
            shared_event = words & event_terms
            shared_title = words & article_terms
            searchable_quote = searchable(quote)
            anchors = {term.label for term in hits(searchable_quote, aliases)}
            context_hits = hits(searchable_quote, context)
            if not anchors:
                if related and (not prominence or not context_hits):
                    continue
                if len(shared_event) < 2:
                    continue
            if not quote.endswith((".", "!", "?", "”", "»", '"')) and quote == sentence and len(locators) == 1:
                if SUBORDINATE.match(quote) or not REPORTING.search(quote):
                    continue
            if not ASSERTION.search(quote) and not REPORTING.search(quote):
                continue
            lenses = lens_hits(quote)
            score = (
                3 * len(shared_event) + 2 * len(shared_title) + 3 * len(anchors)
                + min(2, len(anchors & prominence)) + min(3, len(context_hits))
                + min(3, len(lenses & article_focus)) + 5 / (1 + number / 4)
                - 8 * bool(WEAK_START.search(quote)) - 3 * (quote != sentence)
            )
            yield Passage(locators, sentence, quote, frozenset(words), frozenset(lenses),
                          frozenset(shared_event), frozenset(anchors), score)


def choose_passage(article, choice, coordinates):
    return max(passages(article, *coordinates, related=choice["relevance"] == "related"),
               key=lambda passage: (passage.score, -len(passage.quote.split())), default=None)


def select_passages(article, choice, coordinates):
    ranked = sorted(passages(article, *coordinates, related=choice["relevance"] == "related"),
                    key=lambda passage: (-passage.score, len(passage.quote.split())))
    selected = []
    for passage in ranked:
        if selected and passage.score < max(6, selected[0].score * 0.35):
            break
        if any(len(other.terms & passage.terms) / max(1, len(other.terms | passage.terms)) > 0.62
               for other in selected):
            continue
        selected.append(passage)
        if len(selected) == 3:
            break
    return selected


def event_coordinates(selection, terms, context_terms):
    event_terms = terms_in(selection["title"] + " " + " ".join(terms or ())) - GENERIC
    return event_terms, compile_terms(terms or ()), compile_terms(context_terms or ())


def source_claim(source, article, choice, passage, index):
    label = OUTLET_NAMES[source]
    summary = passage.quote + ("…" if passage.quote != passage.sentence else "")
    return {
        "id": f"{source}-{index:02d}", "text": summary, "topics": ["event_coverage"],
        "kind": {"label": "Extract from reporting", "status": "Draft for source review"},
        "claimants": [{"name": label, "role": "Reporting outlet", "country": article["source_country"],
                       "country_basis": "The country identifies the reporting outlet. Check the article for the original speaker."}],
        "evidence": {"quote": passage.quote, "paragraphs": list(passage.lines), "language": article["language"],
                     "locator_note": "The numbers identify nonblank lines in the saved article."},
        "context_only": choice["relevance"] == "related",
    }


def claim_connection(left, right):
    left_concepts = {key for key, expression in COMPARISON_PHRASES.items() if expression.search(left.quote)}
    right_concepts = {key for key, expression in COMPARISON_PHRASES.items() if expression.search(right.quote)}
    overlap = (left.terms & right.terms) | (left_concepts & right_concepts)
    overlap_ratio = len(overlap) / max(1, len(left.terms | right.terms | left_concepts | right_concepts))
    across = (left.event_terms & right.event_terms) or (left.anchors & right.anchors)
    if len(overlap) < 3 or overlap_ratio < 0.24 or not across or not overlap - set(across):
        return None
    exact_words = {word.casefold() for word in TITLE_TERMS.findall(left.quote)
                   if token_key(word) in overlap}
    right_words = {word.casefold() for word in TITLE_TERMS.findall(right.quote)}
    examples = sorted(exact_words & right_words, key=lambda word: (-len(word), word))[:3]
    reason = "Both cited passages describe a comparable aspect of the selected event."
    if examples:
        reason += " Their shared wording includes " + ", ".join(f"“{word}”" for word in examples) + "."
    score = 5 * overlap_ratio + len(overlap) + min(len(across), 3)
    return score, {
        "topic": "event_coverage", "label": "Comparable factual reporting",
        "reason": reason,
        "caveat": "Shared wording can reflect common reporting or scope differences. Check who made each statement and whether time and place match.",
        "subtype": "extractive_overlap",
    }


def framing_connection(left, right, left_article, right_article):
    shared = left.lenses & right.lenses
    left_focus = lens_hits(left_article["title"])
    right_focus = lens_hits(right_article["title"])
    headline_focus = left_focus | right_focus
    event_overlap = (left.event_terms & right.event_terms) or (left.anchors & right.anchors)
    shared &= headline_focus if min(left.lines[0], right.lines[0]) > 4 else set(LENSES)
    if not shared or not event_overlap:
        return None
    phrases = {
        key: (LENS_PATTERNS[key].search(left.quote).group(), LENS_PATTERNS[key].search(right.quote).group())
        for key in shared
    }
    def emphasis(key):
        headline_count = (key in left_focus) + (key in right_focus)
        phrase_words = min(len(phrase.split()) for phrase in phrases[key])
        return headline_count + 0.25 * min(phrase_words, 5)

    dimension = max(sorted(shared), key=emphasis)
    label = LENSES[dimension][0]
    left_words, right_words = phrases[dimension]
    score = emphasis(dimension) + min(len(event_overlap), 3)
    return score, {
        "framing_dimension_id": dimension,
        "label": f"Shared focus on {label.casefold()}",
        "shared_focus": label,
        "source_lens": label,
        "target_lens": label,
        "reason": f"The cited passages foreground this aspect through “{left_words}” and “{right_words}”.",
        "caveat": "The link compares the emphasis of these passages. Check the attribution and context in each outlet.",
        "subtype": "shared_emphasis",
    }


def build_graph(selection, selected, *, terms=None, context_terms=None):
    coordinates = event_coordinates(selection, terms, context_terms)
    nodes, excluded, evidence = [], [], {}
    for source in corpus.OUTLETS:
        choice, article = selected[source]
        label = OUTLET_NAMES[source]
        if choice["relevance"] == "excluded":
            excluded.append({"source": source, "article_id": article["article_id"], "outlet": label, "reason": choice["reason"]})
            continue
        passages = select_passages(article, choice, coordinates)
        if not passages:
            raise ValueError(f"No grounded passage for included article {article['article_id']}. Refine the selection first.")
        claims = [source_claim(source, article, choice, passage, index)
                  for index, passage in enumerate(passages, start=1)]
        nodes.append({"id": source, "label": label, "short_label": SHORT_NAMES.get(source, label),
                      "country": article["source_country"], "article": review.article_identity(article),
                      "claims": claims})
        evidence[source] = list(zip(passages, (claim["id"] for claim in claims)))
    if not nodes:
        raise ValueError(f"{selection['date']} has no included article with a usable event passage")
    edges, framing_edges = [], []
    dimensions = set()
    for first, second in combinations(evidence, 2):
        left_article, right_article = selected[first][1], selected[second][1]
        claim_matches, framing_matches = [], []
        for (left, left_claim), (right, right_claim) in product(evidence[first], evidence[second]):
            common = {"source": first, "target": second, "source_claim": left_claim, "target_claim": right_claim,
                      "relation": "neutral", "directed": False, "direction": "undirected"}
            if match := claim_connection(left, right):
                score, details = match
                claim_matches.append((score, {**common, **details}))
            if match := framing_connection(left, right, left_article, right_article):
                score, details = match
                framing_matches.append((score, {**common, **details}))
        if claim_matches:
            _, details = max(claim_matches, key=lambda match: match[0])
            edges.append({"id": f"C{len(edges) + 1:02d}", **details})
        if framing_matches:
            _, details = max(framing_matches, key=lambda match: match[0])
            dimensions.add(details["framing_dimension_id"])
            framing_edges.append({"id": f"F{len(framing_edges) + 1:02d}", **details})
    connected = {edge[side] for edge in (*edges, *framing_edges) for side in ("source_claim", "target_claim")}
    for node in nodes:
        first, *rest = node["claims"]
        node["claims"] = [first, *(claim for claim in rest if claim["id"] in connected)]
    day = selection["date"]
    event = {
        "id": "dnipro-" + day,
        "date": day,
        "label": selection["title"],
        "description": selection["significance"] + " Selected articles were published on this date.",
    }
    method = {
        "annotation_status": "Automated extractive draft. Editorial review is pending.",
        "scope_note": "The claim index presents a leading passage from each included article and any additional passages cited in the comparisons. Comparisons are tentative matches for review.",
        "edge_note": "Links compare related passages without assigning a direction or judging their truth.",
    }
    if not edges:
        method["claim_edge_note"] = "No passages met the automated comparison threshold. Review the articles for other comparable claims."
    if not framing_edges:
        method["framing_edge_note"] = "No pair met the automated shared-emphasis threshold. Review the passages for other framing connections."
    return {
        "schema_version": "1.2", "event": event,
        "topics": [{"id": "event_coverage", "label": "Event coverage"}],
        "nodes": nodes, "edges": edges, "excluded": excluded, "method": method,
        "framing_network": {
            "id": "dnipro-frames-" + day,
            "description": "Draft comparisons of emphasis in passages from the same event.",
            "framing_topics": [
                {"framing_dimension_id": key, "framing_dimension_label": LENSES[key][0]} for key in sorted(dimensions)
            ],
            "edges": framing_edges,
        },
    }
