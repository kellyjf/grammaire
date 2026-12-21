"""User preferences and input history, kept outside the repository in ~/.config/grammaire/ (or $GRAMMAIRE_CONFIG_DIR).

config.toml   preferences, including the Claude API key (created on first use from TEMPLATE, readable by the user only)
history.json  recent searches, filters, sentences, questions, and Claude's answers per sentence
"""
import json, os, time

try:
    import tomllib
except ImportError:          # Python < 3.11
    tomllib = None

DIR = os.environ.get("GRAMMAIRE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".config", "grammaire")
CONFIG = os.path.join(DIR, "config.toml")
HISTORY = os.path.join(DIR, "history.json")

TEMPLATE = '''# Préférences de la base grammaticale (src/gui/desktop.py, src/ask.py).
# Ce fichier n'est lu que par vous : il est hors du dépôt git.

[claude]
# Clé d'API Claude (console.anthropic.com). Laissez vide pour utiliser ANTHROPIC_API_KEY ou `ant auth login`.
api_key = ""
# Modèle et effort de réflexion (low, medium, high, xhigh, max).
model = "claude-opus-5-5"
effort = "medium"
# Faire vérifier par Claude chaque nouvelle phrase analysée (erreurs, phrase corrigée) : un appel facturé par phrase.
check_sentence = true

[app]
# Base unifiée à ouvrir (vide : data/grammar.db du projet).
database = ""
# Vue par défaut d'une section : "pdf" ou "texte".
default_view = "pdf"
# Ajustement de la page du PDF : "page" (page entière) ou "width" (largeur).
fit = "page"
# Afficher les noms anglais des notions dans le diagramme.
english_names = false

[history]
# Nombre d'entrées gardées par liste (recherches, filtres, phrases, questions).
max_entries = 200
# Garder les réponses de Claude, pour les revoir sans nouvel appel quand la phrase revient.
keep_answers = true
'''

DEFAULTS = {"claude": {"api_key": "", "model": "claude-opus-5-5", "effort": "medium", "check_sentence": True},
            "app": {"database": "", "default_view": "pdf", "fit": "page", "english_names": False},
            "history": {"max_entries": 200, "keep_answers": True}}


def ensure_config():
    if not os.path.exists(CONFIG):
        os.makedirs(DIR, exist_ok=True)
        fd = os.open(CONFIG, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(TEMPLATE)
    return CONFIG


def load_config():
    cfg = {k: dict(v) for k, v in DEFAULTS.items()}
    try:
        ensure_config()
        if tomllib:
            with open(CONFIG, "rb") as f:
                for sect, vals in tomllib.load(f).items():
                    if isinstance(vals, dict):
                        cfg.setdefault(sect, {}).update(vals)
    except Exception as e:                       # a broken file must not stop the app
        cfg["error"] = f"{CONFIG} : {e}"
    return cfg


class History:
    """Lists of recent inputs (most recent first, no duplicates) and Claude answers keyed by sentence."""

    def __init__(self, max_entries=200):
        self.max = max_entries
        try:
            with open(HISTORY, encoding="utf-8") as f:
                self.data = json.load(f)
        except Exception:
            self.data = {}

    def get(self, kind):
        return list(self.data.get(kind, []))

    def add(self, kind, value):
        value = (value or "").strip()
        if len(value) < 2:
            return
        lst = [v for v in self.data.get(kind, []) if v != value]
        self.data[kind] = ([value] + lst)[:self.max]
        self.save()

    def answers(self, sentence):
        return list(self.data.get("answers", {}).get(sentence.strip(), []))

    def add_answer(self, sentence, question, result):
        a = self.data.setdefault("answers", {})
        a.setdefault(sentence.strip(), []).append({"question": question, "result": result, "time": time.strftime("%Y-%m-%d %H:%M")})
        if len(a) > self.max:                    # drop the oldest sentences
            for k in list(a)[:len(a) - self.max]:
                del a[k]
        self.save()

    def save(self):
        try:
            os.makedirs(DIR, exist_ok=True)
            tmp = HISTORY + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
            os.chmod(tmp, 0o600)
            os.replace(tmp, HISTORY)
        except OSError:
            pass
