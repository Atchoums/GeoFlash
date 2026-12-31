import errno
import json
import os
import random
import socket
import sys
import time
import unicodedata
import urllib.error
import urllib.request

# Chemin vers la base de données des sujets
JSON_PATH = "sujets.json"
MAX_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 600
TRANSIENT_NETWORK_ERRNOS = {
    getattr(errno, name)
    for name in (
        "ECONNABORTED",
        "ECONNREFUSED",
        "ECONNRESET",
        "EHOSTUNREACH",
        "ENETUNREACH",
        "ETIMEDOUT",
        "EPIPE",
    )
    if hasattr(errno, name)
}
API_KEY = os.environ.get("GEMINI_API_KEY")

if not API_KEY:
    raise RuntimeError("La variable d'environnement GEMINI_API_KEY est manquante.")


def is_transient_network_error(reason):
    if isinstance(reason, (TimeoutError, socket.timeout)):
        return True
    if isinstance(reason, socket.gaierror):
        return reason.errno == socket.EAI_AGAIN
    return isinstance(reason, OSError) and (
        isinstance(reason, ConnectionError)
        or reason.errno in TRANSIENT_NETWORK_ERRNOS
    )


def request_gemini(req):
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(req) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                error_body = e.read().decode("utf-8")
            finally:
                e.close()
            error_message = f"Erreur API Gemini ({e.code}) : {error_body}"
            retryable = e.code in (408, 425, 429) or 500 <= e.code <= 599
            if not retryable or attempt == MAX_ATTEMPTS:
                raise RuntimeError(error_message) from e
        except urllib.error.URLError as e:
            if not is_transient_network_error(e.reason):
                raise RuntimeError(f"Erreur réseau Gemini : {e.reason}") from e
            error_message = f"Erreur réseau Gemini : {e.reason}"
            if attempt == MAX_ATTEMPTS:
                raise RuntimeError(error_message) from e
        except OSError as e:
            if not is_transient_network_error(e):
                raise RuntimeError(f"Erreur réseau Gemini : {e}") from e
            error_message = f"Erreur réseau Gemini : {e}"
            if attempt == MAX_ATTEMPTS:
                raise RuntimeError(error_message) from e

        print(
            f"{error_message}; nouvelle tentative {attempt + 1}/{MAX_ATTEMPTS} "
            f"dans {RETRY_DELAY_SECONDS} secondes.",
            file=sys.stderr,
        )
        time.sleep(RETRY_DELAY_SECONDS)


def validate_topic(topic):
    if not isinstance(topic, dict):
        raise ValueError("Le sujet généré doit être un objet JSON.")

    title = topic.get("titre")
    if not isinstance(title, str) or not title.strip():
        raise ValueError(
            'Le sujet généré doit contenir un champ "titre" sous forme de '
            "chaîne non vide."
        )


def normalize_text(value):
    """Minuscules, sans accents ni ponctuation, pour comparer les sujets."""
    if not isinstance(value, str):
        return ""
    # ł, ø, æ… ne se décomposent pas en lettre + accent : on les
    # remplace d'abord, sinon « Suwałki » et « Suwalki » différeraient.
    folded = value.lower().translate(
        str.maketrans(
            {"ł": "l", "đ": "d", "ø": "o", "æ": "ae", "œ": "oe", "ß": "ss"}
        )
    )
    decomposed = unicodedata.normalize("NFKD", folded)
    without_accents = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    alphanumeric = "".join(
        char if char.isalnum() else " " for char in without_accents
    )
    return " ".join(alphanumeric.split())


def is_duplicate_topic(topic, existing_topics):
    """Vrai si le sujet reprend un thème déjà publié.

    Le modèle reçoit la liste des titres existants, mais il lui arrive
    de l'ignorer (le Jour 16 reprenait le Jour 13, titre identique) :
    on compare donc aussi de notre côté le titre complet, le thème
    avant les deux-points, l'identifiant et le lieu affiché sur la
    carte, sans tenir compte des accents ni de la casse.
    """
    title = normalize_text(topic.get("titre"))
    theme = normalize_text(str(topic.get("titre", "")).split(":")[0])
    topic_id = normalize_text(topic.get("id"))
    map_label = normalize_text((topic.get("map") or {}).get("label"))

    for existing in existing_topics:
        existing_title = normalize_text(existing.get("titre"))
        existing_theme = normalize_text(
            str(existing.get("titre", "")).split(":")[0]
        )
        existing_id = normalize_text(existing.get("id"))
        existing_label = normalize_text(
            (existing.get("map") or {}).get("label")
        )
        if title and title == existing_title:
            return True
        if theme and theme == existing_theme:
            return True
        if topic_id and topic_id == existing_id:
            return True
        if map_label and map_label == existing_label:
            return True
    return False


def shuffle_quiz_options(topic):
    """Mélange les réponses de chaque question du quiz.

    Le modèle place presque toujours la bonne réponse au milieu
    (index 1) : on redistribue les options au hasard avant
    l'enregistrement, en recalculant l'index de la bonne réponse.
    Les questions mal formées sont laissées telles quelles.
    """
    quiz = topic.get("quiz")
    if not isinstance(quiz, list):
        return
    for question in quiz:
        if not isinstance(question, dict):
            continue
        options = question.get("options")
        reponse = question.get("reponse")
        if (
            not isinstance(options, list)
            or len(options) < 2
            or not isinstance(reponse, int)
            or isinstance(reponse, bool)
            or not 0 <= reponse < len(options)
        ):
            continue
        indexed_options = list(enumerate(options))
        random.shuffle(indexed_options)
        question["options"] = [option for _, option in indexed_options]
        question["reponse"] = next(
            index
            for index, (original_index, _) in enumerate(indexed_options)
            if original_index == reponse
        )


# 1. Charger les sujets existants pour éviter les doublons et incrémenter le jour
with open(JSON_PATH, "r", encoding="utf-8") as f:
    sujets = json.load(f)

next_jour = max((s.get("jour", 0) for s in sujets), default=0) + 1
titres_existants = [s.get("titre", "") for s in sujets]

# 2. Construire le prompt strictement au format de GéoFlash
prompt = f"""
Tu es un expert en géopolitique qui crée des capsules quotidiennes courtes et captivantes en français pour l'application GéoFlash.
Génère UN NOUVEAU sujet géopolitique inédit (différent de cette liste : {json.dumps(titres_existants, ensure_ascii=False)}).
Ne reprends aucun lieu ni thème principal déjà présent dans cette liste, même sous un autre angle ou avec un titre reformulé.

Exemples de thèmes intéressants, s'ils ne sont pas déjà dans la liste : détroit du Bosphore, Bab el-Mandeb et la mer Rouge, détroit de Gibraltar, canal de Kiel, îles Malouines, Cachemire, détroit de Torrès, barrage du Mékong, etc.

Réponds UNIQUEMENT avec un objet JSON valide (sans texte autour, sans balises markdown ```json) respectant exactement cette structure :
{{
  "id": "identifiant-en-kebab-case",
  "jour": {next_jour},
  "categorie": "Économie | Climat | Tech | Ressources | Sécurité | Espace",
  "tempsLecture": "2 min",
  "localisation": "Zone géographique précise",
  "map": {{ "lat": 0.0, "lng": 0.0, "zoom": 5, "label": "Nom court sur la carte" }},
  "titre": "Titre accrocheur et clair",
  "resume": "Une phrase de résumé percutante.",
  "contexte": {{
    "chiffre": "Un chiffre clé (ex: 99%, 12 000, 3x)",
    "legende": "Explication courte du chiffre clé.",
    "details": "Un paragraphe de 2-3 phrases pour bien poser le contexte."
  }},
  "acteurs": [
    {{ "nom": "Acteur 1", "role": "Son rôle et ses intérêts en 1-2 phrases." }},
    {{ "nom": "Acteur 2", "role": "Son rôle et ses intérêts en 1-2 phrases." }},
    {{ "nom": "Acteur 3", "role": "Son rôle et ses intérêts en 1-2 phrases." }}
  ],
  "enjeuDemain": {{
    "titre": "Titre de l'enjeu futur",
    "texte": "Pourquoi ce sujet est crucial pour l'avenir (2-3 phrases)."
  }},
  "pourAllerPlusLoin": [
    {{
      "type": "Vidéo",
      "titre": "Titre de recherche YouTube pertinent",
      "url": "https://www.youtube.com/results?search_query=..."
    }},
    {{
      "type": "Article",
      "titre": "Titre d'article Wikipédia ou de référence",
      "url": "https://fr.wikipedia.org/wiki/..."
    }}
  ],
  "quiz": [
    {{
      "question": "Question 1 ?",
      "options": ["Option A", "Option B", "Option C"],
      "reponse": 0,
      "explication": "Explication concise."
    }},
    {{
      "question": "Question 2 ?",
      "options": ["Option A", "Option B", "Option C"],
      "reponse": 1,
      "explication": "Explication concise."
    }},
    {{
      "question": "Question 3 ?",
      "options": ["Option A", "Option B", "Option C"],
      "reponse": 2,
      "explication": "Explication concise."
    }}
  ]
}}
"""

# 3. Appel à l'API Gemini Interactions (aucune dépendance externe requise)
url = "https://generativelanguage.googleapis.com/v1beta/interactions"
payload = {
    "model": "gemini-3.5-flash-lite",
    "input": prompt,
    "generation_config": {"temperature": 0.7},
    "response_format": {
        "type": "text",
        "mime_type": "application/json",
        "schema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "jour": {"type": "integer"},
                "categorie": {"type": "string"},
                "tempsLecture": {"type": "string"},
                "localisation": {"type": "string"},
                "map": {
                    "type": "object",
                    "properties": {
                        "lat": {"type": "number"},
                        "lng": {"type": "number"},
                        "zoom": {"type": "integer"},
                        "label": {"type": "string"},
                    },
                    "required": ["lat", "lng", "zoom", "label"],
                },
                "titre": {"type": "string", "minLength": 1},
                "resume": {"type": "string"},
                "contexte": {
                    "type": "object",
                    "properties": {
                        "chiffre": {"type": "string"},
                        "legende": {"type": "string"},
                        "details": {"type": "string"},
                    },
                    "required": ["chiffre", "legende", "details"],
                },
                "acteurs": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "nom": {"type": "string"},
                            "role": {"type": "string"},
                        },
                        "required": ["nom", "role"],
                    },
                },
                "enjeuDemain": {
                    "type": "object",
                    "properties": {
                        "titre": {"type": "string"},
                        "texte": {"type": "string"},
                    },
                    "required": ["titre", "texte"],
                },
                "pourAllerPlusLoin": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {"type": "string"},
                            "titre": {"type": "string"},
                            "url": {"type": "string"},
                        },
                        "required": ["type", "titre", "url"],
                    },
                },
                "quiz": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "question": {"type": "string"},
                            "options": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                            "reponse": {"type": "integer"},
                            "explication": {"type": "string"},
                        },
                        "required": [
                            "question",
                            "options",
                            "reponse",
                            "explication",
                        ],
                    },
                },
            },
            "required": [
                "id",
                "jour",
                "categorie",
                "tempsLecture",
                "localisation",
                "map",
                "titre",
                "resume",
                "contexte",
                "acteurs",
                "enjeuDemain",
                "pourAllerPlusLoin",
                "quiz",
            ],
        },
    }
}

# Le modèle peut ignorer la liste des sujets existants et proposer un
# doublon : on vérifie chaque proposition et on redemande un autre
# sujet, jusqu'à 3 essais, plutôt que de publier un thème déjà vu.
new_topic = None
for generation_attempt in range(1, MAX_ATTEMPTS + 1):
    payload["input"] = prompt
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": API_KEY
        },
        method="POST"
    )

    data = request_gemini(req)

    raw_text = "".join(
        content["text"]
        for step in data["steps"]
        if step.get("type") == "model_output"
        for content in step.get("content", [])
        if content.get("type") == "text"
    ).strip()
    candidate = json.loads(raw_text)
    validate_topic(candidate)

    if not is_duplicate_topic(candidate, sujets):
        new_topic = candidate
        break

    print(
        f"Sujet en doublon rejeté (essai {generation_attempt}/"
        f"{MAX_ATTEMPTS}) : {candidate['titre']}",
        file=sys.stderr,
    )
    prompt += (
        "\nATTENTION : le sujet "
        f"« {candidate['titre']} » est déjà publié. Choisis un lieu et "
        "un thème complètement différents de tous ceux déjà listés."
    )

if new_topic is None:
    raise RuntimeError(
        "Le modèle n'a proposé que des sujets déjà publiés après "
        f"{MAX_ATTEMPTS} essais ; aucun sujet ajouté."
    )

shuffle_quiz_options(new_topic)

# Sécurité : forcer le numéro du jour
new_topic["jour"] = next_jour

# 4. Ajouter le nouveau sujet et sauvegarder
sujets.append(new_topic)
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump(sujets, f, ensure_ascii=False, indent=2)

print(f"✅ Nouveau sujet ajouté (Jour {next_jour}) : {new_topic['titre']}")
