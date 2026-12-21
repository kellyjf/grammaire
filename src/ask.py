"""Ask Claude a question about a French sentence, with the spaCy analysis and the grammar notions as context.

The answer comes back as JSON (structured outputs): a French explanation in Markdown in which notions of the
unified database are written [[slug]], plus the list of notions it relies on. The GUIs turn the slugs into links
to the notions and to the book sections aligned with them.

Credentials: ANTHROPIC_API_KEY, else api_key in ~/.config/grammaire/config.toml, else an `ant auth login`
(Claude Console) sign-in. Model and effort come from the same file; GRAMMAR_LLM_MODEL and GRAMMAR_LLM_EFFORT override them.

    python src/ask.py "Je crois qu'il ment." "Pourquoi « ment » est-il à l'indicatif ?"
"""
import json, os, re, sqlite3, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prefs as P


def settings():
    """(model, effort, api_key or None): environment variables first, then ~/.config/grammaire/config.toml."""
    c = P.load_config().get("claude", {})
    model = os.environ.get("GRAMMAR_LLM_MODEL") or c.get("model") or "claude-opus-5-5"
    effort = os.environ.get("GRAMMAR_LLM_EFFORT") or c.get("effort") or "medium"
    key = None if (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")) else (c.get("api_key") or None)
    return model, effort, key

SYSTEM = """Tu es un grammairien du français qui répond aux questions d'un lecteur sur une phrase précise.
Tu disposes de l'analyse automatique de la phrase (spaCy, qui peut se tromper : corrige-la si besoin, en le disant)
et de la liste des notions de la base grammaticale du lecteur, chacune avec son identifiant (slug).

Réponds en français, de façon précise et pédagogique, en t'appuyant sur les mots de la phrase.
Quelle que soit la question, vérifie aussi la phrase elle-même : relève dans "errors" chaque erreur (orthographe, accord,
conjugaison, construction, ponctuation, emploi d'un mot, registre inadapté), avec le passage fautif, sa correction et une
explication courte ; mets "correct" à false s'il y en a,
et donne dans "corrected" la phrase entière corrigée, en changeant le moins possible (la phrase telle quelle si elle est correcte). Dans "better", propose une à trois formulations plus correctes,
plus naturelles ou plus élégantes (laisse la liste vide si la phrase est déjà bonne et que tu n'as rien de mieux).
Ne compte pas comme erreur un choix de style acceptable ; signale-le plutôt dans la réponse.
Chaque fois que tu emploies une notion de la liste, écris-la [[slug]] (par exemple [[subordonnee-relative]]) :
l'interface en fera un lien vers la notion et les sections des grammaires qui la traitent. N'invente pas de slug.
Utilise du Markdown simple (paragraphes, listes, *italique* pour les mots cités). Reste concis : quelques paragraphes.
Dans "notions", donne les notions les plus utiles pour approfondir la question (de 1 à 8), avec pour chacune une courte
raison liée à la phrase.

Notions de la base (slug — nom — arbre) :
"""


def concepts(db_path):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("select c.id, c.slug, c.name, c.tree, c.depth from concepts c order by c.tree, c.ord")]
    con.close()
    return rows


def analysis_text(a):
    """A compact text version of analyze.analyze()'s result."""
    if not a:
        return "(pas d'analyse)"
    out = ["Mots (n°, forme, lemme, nature, fonction, tête) :"]
    for t in a["tokens"]:
        nat = ", ".join(n["name"] for n in t["nature"] + t["verb"])
        fn = ", ".join(n["name"] for n in t["function"])
        out.append(f"{t['i']}. {t['text']} ({t['lemma']}) — {nat or t['pos']} — {fn or t['dep']} — tête {t['head']}")
    if a.get("spans"):
        out.append("Groupes et propositions :")
        for s in a["spans"]:
            out.append(f"- {s['notion']['name'] if s.get('notion') else s['layer']} : « {s['text']} »")
    if a.get("sentence"):
        out.append("Phrase : " + ", ".join(n["name"] for n in a["sentence"]))
    return "\n".join(out)


def ask(sentence, question, analysis, db_path, history=None):
    """Returns {answer, notions:[{slug, why}], model}. history: earlier [(question, result dict)] about the same sentence."""
    import anthropic
    cs = concepts(db_path)
    slugs = [c["slug"] for c in cs]
    system = SYSTEM + "\n".join(f"{c['slug']} — {c['name']} — {c['tree']}" for c in cs)
    schema = {
        "type": "object",
        "properties": {
            "answer": {"type": "string", "description": "Réponse en Markdown, notions écrites [[slug]]."},
            "correct": {"type": "boolean", "description": "La phrase est-elle correcte ?"},
            "errors": {"type": "array", "items": {
                "type": "object",
                "properties": {"passage": {"type": "string"}, "correction": {"type": "string"},
                               "explanation": {"type": "string", "description": "Courte, notions écrites [[slug]]."}},
                "required": ["passage", "correction", "explanation"], "additionalProperties": False}},
            "corrected": {"type": "string", "description": "La phrase entière, corrigée a minima."},
            "better": {"type": "array", "items": {"type": "string"}, "description": "Meilleures formulations de la phrase."},
            "notions": {"type": "array", "items": {
                "type": "object",
                "properties": {"slug": {"type": "string", "enum": slugs}, "why": {"type": "string"}},
                "required": ["slug", "why"], "additionalProperties": False}},
        },
        "required": ["answer", "correct", "errors", "corrected", "better", "notions"], "additionalProperties": False,
    }
    context = f"Phrase : {sentence}\n\nAnalyse automatique :\n{analysis_text(analysis)}"
    messages = []
    for i, (q, ans) in enumerate(history or []):
        messages += [{"role": "user", "content": (context + "\n\n" if i == 0 else "") + "Question : " + q},
                     {"role": "assistant", "content": json.dumps({k: v for k, v in ans.items() if k != "model"}, ensure_ascii=False)}]
    messages.append({"role": "user", "content": ("" if history else context + "\n\n") + "Question : " + question})

    model, effort, key = settings()
    client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
    r = client.beta.messages.create(
        model=model, max_tokens=16000,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],   # the notion list is stable
        messages=messages,
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default",   # another model answers if this one declines
    )
    if r.stop_reason == "refusal":
        raise RuntimeError("Le modèle a refusé de répondre à cette question.")
    if r.stop_reason == "max_tokens":
        raise RuntimeError("Réponse tronquée (limite de longueur atteinte).")
    text = next(b.text for b in r.content if b.type == "text")
    data = json.loads(text)
    known = set(slugs)
    data["notions"] = [n for n in data.get("notions", []) if n.get("slug") in known]
    data["model"] = r.model
    return data


def link_slugs(md, by_slug, fmt):
    """Replace [[slug]] by fmt(concept) (a Markdown or HTML link); unknown slugs become plain text."""
    def sub(m):
        c = by_slug.get(m.group(1).strip())
        return fmt(c) if c else m.group(1).replace("-", " ")
    return re.sub(r"\[\[([^\]]+)\]\]", sub, md)


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import common as C, analyze as A
    s, q = sys.argv[1], sys.argv[2]
    a = A.analyze(s, A.concept_index(C.UNIFIED_DB))
    print(json.dumps(ask(s, q, a, C.UNIFIED_DB), ensure_ascii=False, indent=2))
