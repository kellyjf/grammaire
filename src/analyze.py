"""Analyse a French sentence with spaCy and link every part of the analysis to the notions of data/grammar.db.

Usage: python3 src/analyze.py "Le chat que Marie a adopté dort sur le canapé."      (prints the analysis as JSON)
       used by src/gui/server.py (/api/analyze) and src/gui/desktop.py (Phrase tab).

Needs spaCy and a French pipeline:   pip install spacy && python -m spacy download fr_core_news_lg
(fr_core_news_md / _sm also work, less accurately; set SPACY_MODEL to choose).

spaCy follows Universal Dependencies (UD): parts of speech (NOUN, DET...), morphological features (Mood=Sub...) and
dependency relations (nsubj, obj, obl:arg, acl:relcl...). These are mapped here to the French school-grammar notions
of src/taxonomy.py:
  * nature   : UD part of speech + features   -> pos tree   (DET + PronType=Dem -> déterminant démonstratif)
  * verb     : Mood, Tense, VerbForm, Voice and the auxiliaries -> verbcat tree (avoir + participe -> passé composé)
  * fonction : the dependency relation (with the head and the preposition) -> function tree (obj -> COD,
               obl:arg introduced by 'à' -> COI, amod -> épithète, cop -> attribut du sujet...)
  * unités   : clauses (relative, complétive, circonstancielle by its conjunction, infinitive, participle) and
               groups (nominal, prepositional), and the sentence type (déclarative, interrogative...) -> unit tree
Each link says why it was made ('why'), so the reader can judge a parser error from a mapping choice.
"""
import os, sys, json, sqlite3

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

MODELS = [os.environ.get("SPACY_MODEL")] if os.environ.get("SPACY_MODEL") else ["fr_core_news_lg", "fr_core_news_md", "fr_core_news_sm"]
_nlp = None


def nlp():
    global _nlp
    if _nlp is None:
        import spacy
        last = None
        for m in MODELS:
            try:
                _nlp = spacy.load(m)
                break
            except OSError as e:
                last = e
        if _nlp is None:
            raise RuntimeError(f"no French spaCy model found ({', '.join(MODELS)}): run  python -m spacy download fr_core_news_lg") from last
    return _nlp


# ------------------------------------------------------------------ mappings
POS = {"NOUN": "nom-commun", "PROPN": "nom-propre", "ADJ": "adjectif-qualificatif", "VERB": "verbe", "AUX": "verbe-auxiliaire",
       "ADV": "adverbe", "ADP": "preposition", "CCONJ": "conjonction-coordination", "SCONJ": "conjonction-subordination",
       "INTJ": "interjection", "DET": "determinant", "PRON": "pronom", "NUM": "determinant-numeral"}
DET_TYPE = {"Dem": "determinant-demonstratif", "Int": "determinant-interrogatif", "Exc": "determinant-exclamatif",
            "Ind": "determinant-indefini", "Rel": "determinant-relatif"}
PRON_TYPE = {"Prs": "pronom-personnel", "Rel": "pronom-relatif", "Dem": "pronom-demonstratif", "Int": "pronom-interrogatif",
             "Ind": "pronom-indefini", "Neg": "pronom-indefini"}
MOOD = {"Ind": "indicatif", "Sub": "subjonctif", "Cnd": "conditionnel", "Imp": "imperatif"}
SIMPLE_TENSE = {("Ind", "Pres"): "present", ("Ind", "Imp"): "imparfait", ("Ind", "Past"): "passe-simple", ("Ind", "Fut"): "futur-simple",
                ("Sub", "Pres"): "present", ("Sub", "Imp"): "imparfait", ("Cnd", "Pres"): "present", ("Imp", "Pres"): "present"}
COMPOUND_TENSE = {("Ind", "Pres"): "passe-compose", ("Ind", "Imp"): "plus-que-parfait", ("Ind", "Past"): "passe-anterieur",
                  ("Ind", "Fut"): "futur-anterieur"}
# circumstantial clauses and complements by their introducing word(s)
CIRC = [("parce que", "cause"), ("puisque", "cause"), ("comme", "cause"), ("étant donné que", "cause"), ("vu que", "cause"),
        ("pour que", "but"), ("afin que", "but"), ("de peur que", "but"), ("de crainte que", "but"),
        ("quand", "temps"), ("lorsque", "temps"), ("dès que", "temps"), ("avant que", "temps"), ("après que", "temps"),
        ("pendant que", "temps"), ("tandis que", "temps"), ("depuis que", "temps"), ("jusqu'à ce que", "temps"), ("aussitôt que", "temps"),
        ("si bien que", "consequence"), ("de sorte que", "consequence"), ("si", "condition"), ("à condition que", "condition"),
        ("pourvu que", "condition"), ("au cas où", "condition"), ("bien que", "concession"), ("quoique", "concession"),
        ("même si", "concession"), ("alors que", "concession"), ("ainsi que", "comparaison"), ("de même que", "comparaison")]
PREP_CC = {"pendant": "temps", "depuis": "temps", "avant": "temps", "après": "temps", "dans": "lieu", "sur": "lieu", "sous": "lieu",
           "chez": "lieu", "vers": "lieu", "devant": "lieu", "derrière": "lieu", "à cause de": "cause", "grâce à": "cause",
           "pour": "but", "afin de": "but", "avec": "maniere", "sans": "maniere", "malgré": "concession", "en dépit de": "concession"}
NEG_WORDS = {"ne", "n'", "pas", "plus", "jamais", "rien", "personne", "guère", "aucun", "nullement", "point"}
FR_DEP = {"det": "déterminant", "case": "préposition", "mark": "subordonnant", "aux:tense": "auxiliaire (temps)",
          "aux:pass": "auxiliaire (passif)", "cop": "copule", "punct": "ponctuation", "fixed": "locution", "flat:name": "nom composé",
          "flat:foreign": "mot étranger", "compound": "composé", "cc": "coordonnant", "conj": "coordonné", "expl:pv": "pronom réfléchi",
          "expl:subj": "sujet (il)", "expl:comp": "pronom explétif", "advmod": "adverbe", "nummod": "numéral", "dep": "dépendant",
          "parataxis": "juxtaposé", "ROOT": "noyau"}


# short labels for the arcs of the diagram
SHORT = {"sujet": "sujet", "predicat": "prédicat", "cod": "COD", "coi": "COI", "complement-second": "COS", "attribut-sujet": "attribut",
         "attribut-cod": "attribut du COD", "complement-agent": "agent", "complement-essentiel-circ": "compl. essentiel",
         "complements-phrase": "CC", "cc-temps": "CC temps", "cc-lieu": "CC lieu", "cc-cause": "CC cause", "cc-but": "CC but",
         "cc-consequence": "CC conséquence", "cc-maniere": "CC manière", "cc-moyen": "CC moyen", "cc-condition": "CC condition",
         "cc-concession": "CC concession", "cc-comparaison": "CC comparaison", "fonction-determinant": "dét.", "epithete": "épithète",
         "epithete-detachee": "épith. détachée", "complement-du-nom": "CdN", "complement-antecedent": "compl. antécédent",
         "apposition": "apposition", "complement-du-pronom": "compl. pronom", "complement-adjectif": "compl. adj.",
         "complement-adverbe": "compl. adv.", "modificateur": "modificateur", "apostrophe": "apostrophe", "element-detache": "détaché",
         "mot-expletif": "explétif"}
POS_SHORT = {"NOUN": "nom", "PROPN": "nom propre", "DET": "dét.", "ADJ": "adj.", "VERB": "verbe", "AUX": "aux.", "PRON": "pron.",
             "ADV": "adv.", "ADP": "prép.", "CCONJ": "conj. coord.", "SCONJ": "conj. sub.", "INTJ": "interj.", "NUM": "num.",
             "PUNCT": "", "SYM": "", "X": ""}


def concept_index(db_path=None):
    con = sqlite3.connect(f"file:{db_path or C.UNIFIED_DB}?mode=ro", uri=True)
    return {slug: dict(id=i, slug=slug, name=n, tree=t) for i, slug, n, t in con.execute("select id, slug, name, tree from concepts")}


def text_of(tokens):
    return " ".join(t.text for t in tokens).replace("' ", "'").replace(" ,", ",")


def intro_word(tok):
    """The words introducing a clause or a complement: 'parce que', 'à cause de', 'pour'..."""
    words = []
    for c in tok.children:
        if c.dep_ in ("mark", "case") and c.i < tok.i:
            words.append(c.text.lower().replace("’", "'"))
            words += [f.text.lower() for f in c.children if f.dep_ == "fixed"]
    s = " ".join(words).replace("qu'", "que").replace("s'", "si").replace("' ", "'")
    return s.strip()


def lookup(table, s):
    for k, v in sorted(table, key=lambda kv: -len(kv[0])):
        if s == k or s.startswith(k + " ") or s.endswith(" " + k):
            return v
    return None


# ------------------------------------------------------------------ analysis
def analyze(text, concepts=None):
    concepts = concepts or concept_index()
    doc = nlp()(text)
    out = dict(text=text, model=nlp().meta.get("lang", "fr") + "_" + nlp().meta.get("name", ""), tokens=[], spans=[], sentence=[])

    def notion(slug, why):
        c = concepts.get(slug)
        return dict(c, why=why) if c else None

    for t in doc:
        m = t.morph.to_dict()
        nat, fun, verb = [], [], []
        # --- nature
        slug = POS.get(t.pos_)
        if t.pos_ == "DET":
            if m.get("PronType") == "Art":
                slug = "article-defini" if m.get("Definite") == "Def" else "article-indefini"
                if t.lower_ in ("du", "de la", "des") and t.head.pos_ == "NOUN" and m.get("Definite") != "Def":
                    slug = "article-partitif" if t.lower_ != "des" else slug
            elif m.get("Poss") == "Yes":
                slug = "determinant-possessif"
            else:
                slug = DET_TYPE.get(m.get("PronType"), "determinant")
        elif t.pos_ == "PRON":
            if m.get("Reflex") == "Yes" or t.dep_ in ("expl:pv", "expl:comp"):
                slug = "pronom-reflechi"
            elif m.get("Poss") == "Yes":
                slug = "pronom-possessif"
            elif t.lower_ in ("en", "y"):
                slug = "pronom-adverbial"
            else:
                slug = PRON_TYPE.get(m.get("PronType"), "pronom-personnel" if "Person" in m else "pronom")
        elif t.pos_ == "ADV" and (m.get("Polarity") == "Neg" or t.lower_ in NEG_WORDS):
            slug = "adverbe-negation"
        elif t.pos_ == "ADJ" and m.get("NumType") == "Ord":
            slug = "adjectif-numeral-ordinal"
        elif t.pos_ == "NUM":
            slug = "determinant-numeral" if t.dep_ == "nummod" else "pronom-numeral"
        elif t.pos_ == "AUX" and t.dep_ == "cop":
            slug = "verbe-attributif"
        if slug:
            nat.append(notion(slug, f"{t.pos_}" + (f" {t.morph}" if str(t.morph) else "")))
        # --- verb categories
        imperative = (t.dep_ == "ROOT" and t.pos_ == "VERB" and m.get("VerbForm") == "Fin" and t.i <= 2
                      and not any(c.dep_ in ("nsubj", "expl:subj", "nsubj:pass") for c in t.children))
        if imperative:                                   # the French models often read imperatives as indicatives
            m = dict(m, Mood="Imp")
        if (t.pos_ in ("VERB", "AUX") or (t.pos_ == "ADJ" and m.get("VerbForm") == "Part")) and not t.dep_.startswith("aux"):
            auxes = [c for c in t.children if c.dep_ in ("aux:tense", "aux:pass")]
            tense_aux = next((c for c in auxes if c.dep_ == "aux:tense"), None)
            pass_aux = next((c for c in auxes if c.dep_ == "aux:pass"), None)
            src = tense_aux or pass_aux
            am = src.morph.to_dict() if src is not None else m
            vf = m.get("VerbForm")
            if src is not None:
                if am.get("Mood"):
                    verb.append(notion(MOOD.get(am["Mood"]), f"auxiliaire « {src.text} » Mood={am['Mood']}"))
                if tense_aux is not None:
                    ct = COMPOUND_TENSE.get((am.get("Mood"), am.get("Tense")))
                    if ct:
                        verb.append(notion(ct, f"auxiliaire « {tense_aux.text} » ({am.get('Tense')}) + participe passé"))
                if pass_aux is not None:
                    verb.append(notion("voix-passive", f"auxiliaire « {pass_aux.text} » + participe passé (aux:pass)"))
            elif vf == "Inf":
                verb.append(notion("infinitif", "VerbForm=Inf"))
            elif vf == "Part":
                if m.get("Tense") == "Pres":
                    g = any(c.lower_ == "en" and c.dep_ in ("mark", "case") for c in t.children)
                    verb.append(notion("gerondif" if g else "participe-present", "VerbForm=Part Tense=Pres" + (" + en" if g else "")))
                elif t.dep_ not in ("amod",) and t.pos_ != "ADJ":
                    verb.append(notion("participe-passe", "VerbForm=Part Tense=Past"))
            elif m.get("Mood") and t.dep_ not in ("aux:tense", "aux:pass"):
                verb.append(notion(MOOD.get(m["Mood"]), "pas de sujet exprimé en tête de phrase : impératif" if imperative else f"Mood={m['Mood']}"))
                st = SIMPLE_TENSE.get((m["Mood"], m.get("Tense")))
                if st:
                    verb.append(notion(st, f"Tense={m.get('Tense')}"))
            if t.pos_ == "VERB" and pass_aux is None:
                kids = {c.dep_ for c in t.children}
                ind = any(c.dep_ == "iobj" or (c.dep_ == "obl:arg" and intro_word(c) in ("à", "de", "au", "aux", "du", "des", "à la", "de la"))
                          for c in t.children)
                if any(c.dep_ in ("expl:pv", "expl:comp") and c.pos_ == "PRON" for c in t.children):
                    nat.append(notion("verbe-pronominal", "pronom réfléchi (expl:pv)"))
                if "obj" in kids or "ccomp" in kids:
                    nat.append(notion("verbe-transitif-direct", "a un complément d'objet direct"))
                elif ind:
                    nat.append(notion("verbe-transitif-indirect", "a un complément d'objet indirect"))
                elif t.lemma_ in ("falloir", "pleuvoir", "neiger", "grêler", "venter") and any(c.lower_ == "il" for c in t.children):
                    nat.append(notion("verbe-impersonnel", "sujet « il » impersonnel"))
                elif not kids & {"xcomp", "cop"}:
                    nat.append(notion("verbe-intransitif", "sans complément d'objet"))
        # --- function
        d, h = t.dep_, t.head
        intro = intro_word(t)
        if d in ("nsubj", "nsubj:pass", "csubj", "csubj:pass") or (d == "expl:subj" and t.lower_ in ("il", "ce", "c'", "cela", "ça")):
            fun.append(notion("sujet", d))
        elif d == "ROOT":
            if t.pos_ in ("VERB", "AUX") or any(c.dep_ == "cop" for c in t.children):
                fun.append(notion("predicat", "noyau de la phrase (ROOT)"))
        elif d == "obj":
            fun.append(notion("cod", "obj"))
        elif d == "iobj":
            has_obj = any(c.dep_ == "obj" for c in h.children)
            fun.append(notion("complement-second" if has_obj else "coi", "iobj" + (" (le verbe a aussi un COD)" if has_obj else "")))
        elif d == "obl:agent":
            fun.append(notion("complement-agent", f"obl:agent (« {intro} »)"))
        elif d == "obl:arg":
            has_obj = any(c.dep_ == "obj" for c in h.children)
            if intro in ("à", "de", "au", "aux", "du", "des", "à la", "de la") or not intro:
                fun.append(notion("complement-second" if has_obj else "coi", f"obl:arg introduit par « {intro or '∅'} »"))
            else:
                fun.append(notion("complement-essentiel-circ", f"obl:arg introduit par « {intro} »"))
        elif d in ("obl:mod", "obl") and intro == "par" and any(c.dep_ == "aux:pass" for c in h.children):
            fun.append(notion("complement-agent", "introduit par « par » après un verbe au passif"))
        elif d in ("obl:mod", "obl", "advcl") or (d == "advmod" and h.pos_ in ("VERB", "AUX") and t.pos_ != "ADV"):
            kind = lookup(CIRC, intro) if d == "advcl" else (PREP_CC.get(intro) if intro else None)
            fun.append(notion(f"cc-{kind}" if kind else "complements-phrase", f"{d}" + (f" introduit par « {intro} »" if intro else "")))
        elif d == "advmod" and t.pos_ == "ADV":
            if h.pos_ in ("ADJ", "ADV") and t.lower_ in ("très", "trop", "si", "assez", "peu", "plus", "moins", "aussi", "tellement", "fort", "bien"):
                fun.append(notion("modificateur", f"adverbe de degré sur « {h.text} »"))
            elif h.pos_ in ("VERB", "AUX") and t.lower_ not in NEG_WORDS:
                fun.append(notion("complements-phrase", f"advmod du verbe « {h.text} »"))
        elif d == "amod":
            detached = any(c.dep_ == "punct" and c.text == "," for c in t.children) or (t.i > 0 and doc[t.i - 1].text == "," and t.i < h.i)
            fun.append(notion("epithete-detachee" if detached else "epithete", f"amod de « {h.text} »"))
        elif d == "nmod":
            target = "complement-du-pronom" if h.pos_ == "PRON" else "complement-adjectif" if h.pos_ == "ADJ" else "complement-du-nom"
            fun.append(notion(target, f"nmod de « {h.text} »" + (f" introduit par « {intro} »" if intro else "")))
        elif d == "appos":
            fun.append(notion("apposition", f"appos de « {h.text} »"))
        elif d == "acl:relcl":
            fun.append(notion("complement-antecedent", f"relative rattachée à « {h.text} »"))
        elif d == "acl":
            fun.append(notion("complement-du-nom", f"acl de « {h.text} »"))
        elif d == "det":
            fun.append(notion("fonction-determinant", f"det de « {h.text} »"))
        elif d == "ccomp":
            fun.append(notion("cod", f"ccomp de « {h.text} » (proposition complément d'objet)"))
        elif d == "xcomp":
            has_obj = any(c.dep_ == "obj" for c in h.children)
            if t.pos_ in ("ADJ", "NOUN", "PROPN"):
                fun.append(notion("attribut-cod" if has_obj else "attribut-sujet", f"xcomp de « {h.text} »"))
            elif t.pos_ == "VERB":
                fun.append(notion("cod", f"infinitif complément de « {h.text} » (xcomp)"))
        elif d == "vocative":
            fun.append(notion("apostrophe", "vocative"))
        elif d == "dislocated":
            fun.append(notion("element-detache", "dislocated"))
        elif d == "expl:comp" and t.pos_ != "PRON":
            fun.append(notion("mot-expletif", "expl:comp"))
        if any(c.dep_ == "cop" for c in t.children) and d != "ROOT":
            fun.append(notion("attribut-sujet", "partie nominale d'une phrase à copule"))
        elif any(c.dep_ == "cop" for c in t.children):
            fun.append(notion("attribut-sujet", f"relié au sujet par la copule « {next(c.text for c in t.children if c.dep_ == 'cop')} »"))
        f0 = next((x for x in fun if x), None)
        label = SHORT.get(f0["slug"], f0["name"]) if f0 else FR_DEP.get(d, d)
        out["tokens"].append(dict(i=t.i, text=t.text, lemma=t.lemma_, pos=t.pos_, pos_fr=POS_SHORT.get(t.pos_, t.pos_.lower()),
                                  dep=d, head=h.i, morph=str(t.morph), label=label, arc_notion=f0, nature=[x for x in nat if x], verb=[x for x in verb if x], function=[x for x in fun if x],
                                  ws=bool(t.whitespace_)))
    # --- clauses and groups
    spans = out["spans"]

    def add_span(tok_list, slug, why, layer):
        toks = sorted(tok_list, key=lambda x: x.i)
        while toks and toks[-1].pos_ == "PUNCT":
            toks.pop()
        while toks and toks[0].pos_ == "PUNCT":
            toks.pop(0)
        if not toks or not concepts.get(slug):
            return
        spans.append(dict(start=toks[0].i, end=toks[-1].i, tokens=[x.i for x in toks], layer=layer, text=text_of(toks), notion=notion(slug, why)))

    CLAUSE_DEPS = ("ccomp", "advcl", "acl:relcl", "csubj", "parataxis", "conj")
    is_clause = lambda t: t.dep_ in CLAUSE_DEPS and any(c.dep_ in ("nsubj", "nsubj:pass", "expl:subj", "mark", "cop") for c in t.children)
    finite = [t for t in doc if (t.morph.get("VerbForm") == ["Fin"] and t.dep_ not in ("aux:tense", "aux:pass", "cop")) or is_clause(t)]
    finite += [t for t in doc if any(c.dep_ == "cop" for c in t.children) and t not in finite]
    for t in doc:
        d = t.dep_
        intro = intro_word(t)
        sub = list(t.subtree)
        if d == "acl:relcl":
            rel = next((c for c in t.subtree if c.morph.get("PronType") == ["Rel"]), None)
            add_span(sub, "subordonnee-relative", f"acl:relcl de « {t.head.text} »" + (f", pronom relatif « {rel.text} »" if rel else ""), "proposition")
        elif d in ("ccomp", "csubj") and t.morph.get("VerbForm") != ["Inf"]:
            if intro in ("si",) or any(c.morph.get("PronType") == ["Int"] for c in t.children):
                add_span(sub, "interrogative-indirecte", f"{d} introduite par « {intro or 'un mot interrogatif'} »", "proposition")
            else:
                add_span(sub, "completive-conjonctive" if intro.startswith("que") else "subordonnee-completive",
                         f"{d} de « {t.head.text} »" + (f" introduite par « {intro} »" if intro else ""), "proposition")
        elif d == "advcl":
            vf = t.morph.get("VerbForm")
            if vf == ["Part"] and not intro and any(c.dep_.startswith("nsubj") for c in t.children):
                add_span(sub, "subordonnee-participiale", "participe avec son propre sujet", "proposition")
            elif vf == ["Inf"] or (vf == ["Part"] and not intro):
                add_span(sub, "groupe-infinitif" if vf == ["Inf"] else "subordonnee-participiale", f"advcl au {'infinitif' if vf == ['Inf'] else 'participe'}", "proposition")
            else:
                kind = lookup(CIRC, intro)
                add_span(sub, f"circ-{kind}" if kind and concepts.get(f"circ-{kind}") else "subordonnee-circonstancielle",
                         f"advcl introduite par « {intro or '?'} »", "proposition")
        elif d in ("xcomp", "ccomp") and t.morph.get("VerbForm") == ["Inf"]:
            has_subj = any(c.dep_.startswith("nsubj") for c in t.children) or any(c.dep_ == "obj" and c.i < t.i for c in t.head.children)
            add_span(sub, "subordonnee-infinitive" if has_subj else "groupe-infinitif", f"{d} à l'infinitif", "groupe")
        elif d == "conj" and t.pos_ in ("VERB", "AUX"):
            cc = next((c for c in t.children if c.dep_ == "cc"), None)
            add_span([x for x in sub], "proposition-coordonnee" if cc else "proposition-juxtaposee",
                     f"coordonnée par « {cc.text} »" if cc else "juxtaposée", "proposition")
        elif d == "parataxis":
            add_span(sub, "proposition-incise" if any(x.text == "," for x in doc[max(0, t.left_edge.i - 1):t.left_edge.i]) else "proposition-juxtaposee",
                     "parataxis", "proposition")
        clause_head = any(c.dep_ in ("nsubj", "nsubj:pass", "expl:subj", "mark", "cop", "aux:tense") for c in t.children)
        if t.pos_ in ("NOUN", "PROPN") and d not in ("flat:name", "fixed", "compound") and not clause_head:
            gn = [x for x in sub if not (x.dep_ == "case" and x.head == t)]
            case = [x for x in t.children if x.dep_ == "case"]
            if case:
                add_span(sub, "groupe-prepositionnel", f"« {case[0].text} » + groupe nominal", "groupe")
            if len(gn) > 1:
                add_span(gn, "groupe-nominal", f"nom « {t.text} » et ses expansions", "groupe")
        if t.pos_ == "ADJ" and len(sub) > 1 and d != "ROOT" and not clause_head:
            add_span(sub, "groupe-adjectival", f"adjectif « {t.text} » et ses compléments", "groupe")
    # --- the sentence
    sent = out["sentence"]
    last = doc[-1].text if len(doc) else ""
    root = next((t for t in doc if t.dep_ == "ROOT"), None)
    if last == "?" or any(t.morph.get("PronType") == ["Int"] for t in doc if t.dep_ != "mark") and last != ".":
        sent.append(notion("phrase-interrogative", "point d'interrogation" if last == "?" else "mot interrogatif"))
    elif last == "!" and not (root is not None and any(x["slug"] == "imperatif" for x in out["tokens"][root.i]["verb"])):
        sent.append(notion("phrase-exclamative", "point d'exclamation"))
    elif root is not None and (root.morph.get("Mood") == ["Imp"] or any(x["slug"] == "imperatif" for x in out["tokens"][root.i]["verb"])):
        sent.append(notion("phrase-injonctive", "verbe principal à l'impératif"))
    else:
        sent.append(notion("phrase-declarative", "ni question, ni ordre, ni exclamation"))
    if any(t.lower_ in ("ne", "n'") or t.morph.get("Polarity") == ["Neg"] for t in doc):
        sent.append(notion("phrase-negative", "ne … pas / jamais / plus / rien"))
    if any(t.dep_ == "aux:pass" for t in doc):
        sent.append(notion("phrase-passive", "auxiliaire du passif"))
    if root is not None and not (root.pos_ in ("VERB", "AUX") or any(c.dep_ == "cop" for c in root.children)):
        sent.append(notion("phrase-non-verbale", "pas de verbe noyau"))
    elif len(finite) > 1:
        sent.append(notion("phrase-complexe", f"{len(finite)} verbes conjugués : " + ", ".join(t.text for t in finite)))
        has_sub = any(s["layer"] == "proposition" and s["notion"]["slug"] not in ("proposition-coordonnee", "proposition-juxtaposee") for s in spans)
        if has_sub and root is not None:
            inside = {i for s in spans if s["layer"] == "proposition" for i in s["tokens"]}
            main = [t for t in doc if t.i not in inside and t.pos_ != "PUNCT"]
            if main:
                spans.append(dict(start=main[0].i, end=main[-1].i, tokens=[t.i for t in main], layer="proposition", text=text_of(main),
                                  notion=notion("proposition-principale", "la phrase sans ses subordonnées")))
    else:
        sent.append(notion("phrase-simple", "un seul verbe conjugué"))
    out["sentence"] = [x for x in sent if x]
    out["spans"].sort(key=lambda s: (s["start"], -s["end"]))
    return out


if __name__ == "__main__":
    print(json.dumps(analyze(" ".join(sys.argv[1:]) or "Le chat que Marie a adopté dort sur le canapé."), ensure_ascii=False, indent=1))
