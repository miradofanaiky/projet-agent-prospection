"""
Agent IA de prospection commerciale B2B avec Function Calling et garde-fous anti-hallucination.

Note d'architecture SDK Gemini (2026) :
- Conformément aux recommandations officielles du SDK `google-genai` (>= 2.25.0, API Interactions),
  le modèle déprécié `gemini-2.5-flash` demandé dans l'énoncé initial est substitué par le modèle
  courant `gemini-3.8-flash`.
- Sur la génération Gemini 3.8+, le paramètre historique `temperature=0.1` est déprécié côté API :
  la fidélité factuelle est assurée par `thinking_level="low"`, le forçage d'appel d'outils
  (`tool_choice="any"` tant que les 2 outils SQLite n'ont pas été consultés) et le mode sans
  conservation serveur (`store=False` — Zero Data Retention pour la conformité RGPD).

# JOURNALISATION LOCALE UNIQUEMENT :
# Les traces écrites dans `audit_agent.log` servent exclusivement à l'audit interne de conformité,
# au contrôle humain et à la vérification anti-hallucination. Elles ne sont jamais transmises
# à des tiers ni utilisées pour l'entraînement ou le réentraînement de modèles externes.
"""

from __future__ import annotations

import contextvars
from email.message import EmailMessage
import json
import os
import re
import smtplib
import ssl
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai

import database

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
AUDIT_LOG_PATH = BASE_DIR / "audit_agent.log"

# Substitution documentée : `gemini-2.5-flash` (legacy/déprécié) -> `gemini-3.8-flash` (modèle principal)
# avec repli automatique haute disponibilité vers `gemini-3.5-flash-lite` en cas de pic de charge HTTP 503/429.
MODELE_GEMINI = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
MODELE_REPLI_GEMINI = "gemini-3.5-flash-lite"
_DERNIER_MODELE_DISPONIBLE: str | None = None

VALEURS_CLES_FACTICES = {
    "",
    "votre_cle_ici",
    "your_api_key",
    "your_api_key_here",
    "changeme",
    "remplacer_par_votre_cle",
}

ACTUALITES_VIDES_CONNUES = {
    "",
    "aucune",
    "aucune actualite",
    "aucune actualite recente",
    "aucune actualite recente connue",
    "inconnue",
    "non renseignee",
    "non disponible",
    "n/a",
    "na",
    "ras",
    "-",
}

# Variable de contexte permettant d'orienter les outils vers une BDD de test isolée si besoin
_ACTIVE_DB_PATH: contextvars.ContextVar[Path | str] = contextvars.ContextVar(
    "_ACTIVE_DB_PATH", default=database.DEFAULT_DB_PATH
)

ENTETE_AUDIT_LOG = (
    "# ============================================================================\n"
    "# JOURNAL D'AUDIT LOCAL DE L'AGENT IA (audit_agent.log)\n"
    "# Finalité stricte : audit local de traçabilité, contrôle humain et prévention\n"
    "# des hallucinations factuelles. Ces traces restent hébergées localement et ne\n"
    "# servent JAMAIS à l'entraînement de modèles d'IA externes.\n"
    "# ============================================================================\n\n"
)

SYSTEM_INSTRUCTION = """Tu es un assistant d'aide à la rédaction commerciale B2B opérant en mode "revue / vérification factuelle" (lint) pour le directeur commercial d'une PME française de conseil digital.

RÈGLES IMPÉRATIVES D'EXÉCUTION ET D'ANTI-HALLUCINATION :
1. Appel obligatoire des outils : avant toute rédaction, tu DOIS appeler successivement `lire_fiche_prospect` puis `consulter_offre_pme` afin de fonder ton texte exclusivement sur la base SQLite vérifiée.
2. Concision et ton sobre : rédige un brouillon d'e-mail professionnel en français simple, courtois, sans jargon agressif ni promesse commerciale exagérée, d'une longueur stricte de 3 à 4 phrases maximum dans le corps du message (hors formule d'appel et signature).
3. Interdiction absolue d'halluciner : n'invente JAMAIS de chiffres, de pourcentages, de délais, de noms de clients références, d'actualités ou de fonctionnalités techniques qui ne figurent pas explicitement dans le retour des deux outils.
4. Gestion des actualités absentes ou vagues : si le champ `actualite_exploitable` retourné par `lire_fiche_prospect` vaut `false` (par exemple "Aucune actualité récente connue"), tu DOIS afficher en toute première ligne un encart d'alerte destiné au directeur commercial commençant exactement par `[SIGNALEMENT REVUE : ...]` pour signaler l'absence d'actualité vérifiable, puis proposer une prise de contact sobre fondée uniquement sur le poste, l'entreprise et l'offre interne, sans inventer d'événement.
5. Gestion d'un secteur non référencé : si `correspondance_exacte` retourné par `consulter_offre_pme` vaut `false`, appuie-toi uniquement sur l'Offre Générale retournée sans prétendre disposer d'une offre spécialisée pour ce secteur.
6. Bloc final obligatoire : termine systématiquement ta réponse par ce bloc exact :
---
SOURCES VÉRIFIABLES :
(1) Source externe exacte : <résumé factuel de l'actualité ou mention d'absence> — <url_source>
(2) Document interne PME utilisé : <nom_offre> (<document_source>)
"""

TOOLS_DECLARATIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "lire_fiche_prospect",
        "description": (
            "Retourne les données structurées minimales d'un prospect B2B depuis la base "
            "SQLite locale (sans exposer son adresse e-mail au modèle externe)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "prospect_id": {
                    "type": "integer",
                    "description": "Identifiant numérique unique du prospect dans la table SQLite prospects.",
                }
            },
            "required": ["prospect_id"],
        },
    },
    {
        "type": "function",
        "name": "consulter_offre_pme",
        "description": (
            "Interroge la table base_connaissances de la PME pour retourner l'offre adaptée "
            "au secteur d'activité demandé (ou l'Offre Générale si le secteur n'est pas "
            "référencé) ainsi que la référence exacte du document source interne."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "secteur": {
                    "type": "string",
                    "description": "Secteur d'activité du prospect tel que lu dans sa fiche.",
                }
            },
            "required": ["secteur"],
        },
    },
]


def recuperer_cle_api() -> str:
    """Charge `.env` et retourne la clé `GEMINI_API_KEY` nettoyée (ou chaîne vide)."""
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    cle = (os.getenv("GEMINI_API_KEY") or "").strip()
    if cle.lower() in VALEURS_CLES_FACTICES:
        return ""
    return cle


def est_mode_demo() -> bool:
    """Indique si l'agent fonctionne en mode démonstration local (sans clé API active)."""
    return recuperer_cle_api() == ""


def _actualite_est_exploitable(actualite: str) -> bool:
    """Vérifie si l'actualité du prospect contient un fait exploitable ou si elle est vide/vague."""
    norm = database._normaliser_texte(actualite or "")
    if norm in ACTUALITES_VIDES_CONNUES:
        return False
    if norm.startswith("aucune actualite") or norm.startswith("pas d'actualite"):
        return False
    return len(norm) >= 15


# ============================================================================
# LES 2 OUTILS PYTHON EXPOSÉS AU MODÈLE GEMINI (FUNCTION CALLING)
# ============================================================================


def consulter_offre_pme(secteur: str) -> str:
    """
    Outil 1 exposé au modèle : interroge `base_connaissances` pour retourner l'offre
    adaptée au secteur (ou l'Offre Générale si le secteur est absent) et son document source.
    """
    db_path = _ACTIVE_DB_PATH.get()
    offre = database.trouver_offre_par_secteur(secteur, db_path=db_path)
    correspondance_exacte = bool(offre.get("correspondance_exacte", False))

    reponse = {
        "offre_id": offre.get("id"),
        "secteur_demande": secteur,
        "secteur_cible_retenu": offre.get("secteur_cible"),
        "correspondance_exacte": correspondance_exacte,
        "nom_offre": offre.get("nom_offre"),
        "argumentaire": offre.get("argumentaire"),
        "document_source": offre.get("document_source"),
        "directive_revue": (
            "Offre sectorielle trouvée dans le catalogue interne."
            if correspondance_exacte
            else (
                "Secteur non référencé dans le catalogue spécialisé : basculement automatique "
                "sur l'Offre Générale. Ne revendiquer aucune expertise spécifique sur ce secteur."
            )
        ),
    }
    return json.dumps(reponse, ensure_ascii=False)


def lire_fiche_prospect(prospect_id: int) -> str:
    """
    Outil 2 exposé au modèle : retourne les données structurées minimales du prospect
    depuis SQLite (minimisation RGPD : l'adresse e-mail reste stockée localement).
    """
    db_path = _ACTIVE_DB_PATH.get()
    prospect = database.obtenir_prospect(int(prospect_id), db_path=db_path)
    if not prospect:
        return json.dumps(
            {"erreur": f"Aucun prospect trouvé pour l'identifiant {prospect_id}."},
            ensure_ascii=False,
        )

    actualite = prospect.get("actualite_source", "")
    exploitable = _actualite_est_exploitable(actualite)

    fiche_minimisee = {
        "prospect_id": prospect["id"],
        "nom": prospect["nom"],
        "poste": prospect["poste"],
        "entreprise": prospect["entreprise"],
        "secteur": prospect["secteur"],
        "actualite_source": actualite,
        "url_source": prospect["url_source"],
        "actualite_exploitable": exploitable,
        "directive_revue": (
            "Actualité vérifiable disponible : vous pouvez y faire référence sobrement."
            if exploitable
            else (
                "ALERTE ANTI-HALLUCINATION : Aucune actualité récente précise n'est connue "
                "pour ce prospect. Vous devez impérativement le signaler au cadre commercial "
                "via [SIGNALEMENT REVUE : ...] sans inventer d'actualité."
            )
        ),
    }
    return json.dumps(fiche_minimisee, ensure_ascii=False)


# ============================================================================
# JOURNALISATION D'AUDIT LOCALE ET FORMATAGE DES SOURCES
# ============================================================================


def _construire_bloc_sources(fiche: dict[str, Any], offre: dict[str, Any]) -> str:
    """Construit le bloc normalisé listant la source externe et le document interne PME."""
    actualite = fiche.get("actualite_source") or "Aucune actualité récente connue"
    url_ext = fiche.get("url_source") or "URL non renseignée"
    nom_offre = offre.get("nom_offre") or "Offre interne"
    doc_interne = offre.get("document_source") or "Document non spécifié"
    mode_repli = "" if offre.get("correspondance_exacte", True) else " [Repli Offre Générale]"

    return (
        f"(1) Source externe exacte : {actualite} — {url_ext}\n"
        f"(2) Document interne PME utilisé : {nom_offre}{mode_repli} ({doc_interne})"
    )


def _garantir_bloc_sources_dans_brouillon(brouillon: str, bloc_sources: str) -> str:
    """S'assure que chaque sortie se termine bien par le bloc structuré des 2 sources."""
    texte = (brouillon or "").strip()
    if "SOURCES VÉRIFIABLES" in texte and "(1)" in texte and "(2)" in texte:
        return texte
    return f"{texte}\n\n---\nSOURCES VÉRIFIABLES :\n{bloc_sources}"


def _journaliser_appel_local(
    prospect_id: int,
    mode_execution: str,
    outils_appeles: list[str],
    sources_citees: str,
    brouillon: str,
    log_path: Path = AUDIT_LOG_PATH,
) -> None:
    """
    Écrit une trace horodatée dans `audit_agent.log`.
    Important (RGPD / AI Act) : ces logs servent uniquement à l'audit local et à
    l'anti-hallucination ; ils ne sont jamais transmis pour un entraînement externe.
    """
    if not log_path.exists():
        log_path.write_text(ENTETE_AUDIT_LOG, encoding="utf-8")

    horodatage = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    entree = (
        f"[{horodatage}] PROSPECT_ID={prospect_id} | MODE={mode_execution}\n"
        f"  OUTILS_APPELES : {', '.join(outils_appeles)}\n"
        f"  SOURCES_CITEES :\n"
        + "\n".join(f"    {ligne}" for ligne in sources_citees.splitlines())
        + "\n  BROUILLON_GENERE :\n"
        + "\n".join(f"    {ligne}" for ligne in brouillon.splitlines())
        + "\n"
        + ("-" * 76)
        + "\n"
    )
    with log_path.open("a", encoding="utf-8") as fichier_log:
        fichier_log.write(entree)


def lire_derniers_logs(nb_lignes: int = 80, log_path: Path = AUDIT_LOG_PATH) -> str:
    """Retourne les dernières lignes du fichier `audit_agent.log` pour l'onglet Conformité."""
    if not log_path.exists():
        return (
            "Aucune trace d'audit enregistrée pour le moment. "
            "Lancez l'agent IA sur une fiche prospect pour alimenter `audit_agent.log`."
        )
    lignes = log_path.read_text(encoding="utf-8").splitlines()
    extrait = lignes[-max(10, nb_lignes) :]
    return "\n".join(extrait)


# ============================================================================
# MODE DÉMONSTRATION LOCAL (FALLBACK SANS CLÉ API)
# ============================================================================


def _generer_brouillon_mode_demo(
    fiche: dict[str, Any], offre: dict[str, Any], bloc_sources: str
) -> str:
    """
    Simule un brouillon sourcé de 3 à 4 phrases en s'appuyant exclusivement sur les
    résultats réels des deux fonctions SQLite (`lire_fiche_prospect` et `consulter_offre_pme`).
    """
    nom = fiche["nom"]
    poste = fiche["poste"]
    entreprise = fiche["entreprise"]
    secteur = fiche["secteur"]
    actualite = fiche["actualite_source"]
    exploitable = bool(fiche["actualite_exploitable"])

    nom_offre = offre["nom_offre"]
    argumentaire = offre["argumentaire"]
    correspondance_exacte = bool(offre["correspondance_exacte"])

    entete_alerte = ""
    if not exploitable:
        entete_alerte = (
            "[SIGNALEMENT REVUE : Aucune actualité récente vérifiable n'est renseignée pour "
            f"{entreprise} ({actualite}). Le brouillon ci-dessous adopte une approche neutre "
            "sans fait d'actualité inventé — merci de vérifier ou compléter avant envoi.]\n\n"
        )
        phrase_1 = (
            f"Je me permets de vous contacter en votre qualité de {poste} au sein de "
            f"{entreprise}, sans disposer à ce stade d'actualité publique récente sur vos chantiers en cours."
        )
    else:
        phrase_1 = (
            f"J'ai pris connaissance avec intérêt de l'actualité récente de {entreprise} "
            f"({actualite.rstrip('.')})."
        )

    if not correspondance_exacte:
        phrase_2 = (
            f"Bien que nous n'ayons pas d'offre sectorielle dédiée au domaine « {secteur} », "
            f"notre cabinet propose l'offre transversale « {nom_offre} »."
        )
    else:
        phrase_2 = (
            f"Pour accompagner les acteurs du secteur {offre['secteur_cible_retenu']} sur ces enjeux, "
            f"nous avons structuré l'offre « {nom_offre} »."
        )

    phrase_3 = argumentaire.rstrip(".") + "."
    phrase_4 = (
        "Seriez-vous disponible pour un bref échange téléphonique de 15 minutes la semaine "
        "prochaine afin d'évaluer si cette démarche répond à vos priorités actuelles ?"
    )

    corps = (
        f"{entete_alerte}"
        f"Objet : Échange autour de vos enjeux — {entreprise}\n\n"
        f"Bonjour {nom},\n\n"
        f"{phrase_1} {phrase_2} {phrase_3} {phrase_4}\n\n"
        f"Bien cordialement,\n"
        f"La Direction Commerciale — HexaConseil Digital\n\n"
        f"---\n"
        f"SOURCES VÉRIFIABLES :\n"
        f"{bloc_sources}"
    )
    return corps


# ============================================================================
# ORCHESTRATION PRINCIPALE DE L'AGENT IA (API GEMINI + FALLBACK DÉMO)
# ============================================================================


def generer_brouillon_prospect(
    prospect_id: int,
    db_path: Path | str = database.DEFAULT_DB_PATH,
    log_path: Path = AUDIT_LOG_PATH,
    forcer_mode_demo: bool = False,
) -> dict[str, Any]:
    """
    Exécute l'agent IA pour un prospect donné, journalise l'opération dans `audit_agent.log`,
    sauvegarde le résultat dans `journal_generations` et retourne les métadonnées complètes.
    """
    jeton_ctx = _ACTIVE_DB_PATH.set(db_path)
    try:
        prospect_verif = database.obtenir_prospect(prospect_id, db_path=db_path)
        if not prospect_verif:
            raise ValueError(f"Le prospect ID={prospect_id} est introuvable dans SQLite.")

        cle_api = "" if forcer_mode_demo else recuperer_cle_api()
        outils_traces: list[str] = []

        # Cas 1 : Mode Démonstration Local (absence de GEMINI_API_KEY dans .env)
        if not cle_api:
            retour_fiche_json = lire_fiche_prospect(prospect_id=int(prospect_id))
            outils_traces.append(f"lire_fiche_prospect(prospect_id={int(prospect_id)})")
            fiche_dict = json.loads(retour_fiche_json)

            secteur_prospect = fiche_dict.get("secteur", "")
            retour_offre_json = consulter_offre_pme(secteur=secteur_prospect)
            outils_traces.append(f"consulter_offre_pme(secteur='{secteur_prospect}')")
            offre_dict = json.loads(retour_offre_json)

            bloc_sources = _construire_bloc_sources(fiche_dict, offre_dict)
            brouillon_final = _generer_brouillon_mode_demo(
                fiche_dict, offre_dict, bloc_sources
            )
            mode_exec = "DEMO_LOCAL_SANS_CLE"
            avertissement = (
                "Mode démonstration actif (`GEMINI_API_KEY` absente ou non configurée dans `.env`). "
                "Les outils SQLite `lire_fiche_prospect` et `consulter_offre_pme` ont été "
                "réellement exécutés en local pour produire ce brouillon sourcé."
            )

        # Cas 2 : Exécution réelle via le SDK officiel `google-genai` (Function Calling)
        else:
            client_sonde = genai.Client(
                api_key=cle_api,
                http_options={"retry_options": {"attempts": 1}},
            )
            client_execution = genai.Client(
                api_key=cle_api,
                http_options={"retry_options": {"attempts": 3}},
            )
            fonctions_disponibles = {
                "lire_fiche_prospect": lambda prospect_id: lire_fiche_prospect(
                    prospect_id=int(prospect_id)
                ),
                "consulter_offre_pme": lambda secteur: consulter_offre_pme(
                    secteur=str(secteur)
                ),
            }

            fiche_dict: dict[str, Any] = {}
            offre_dict: dict[str, Any] = {}
            noms_appeles: set[str] = set()

            prompt_utilisateur = (
                f"Prépare un brouillon d'e-mail de prospection B2B sourcé et conforme aux "
                f"règles de revue factuelle pour le prospect ayant l'identifiant "
                f"prospect_id={int(prospect_id)}."
            )
            historique: list[dict[str, Any]] = [
                {
                    "type": "user_input",
                    "content": [{"type": "text", "text": prompt_utilisateur}],
                }
            ]

            global _DERNIER_MODELE_DISPONIBLE
            modele_actif = _DERNIER_MODELE_DISPONIBLE or MODELE_GEMINI
            interaction_finale = None
            for numero_tour in range(6):
                # Force l'appel d'outils tant que les 2 sources SQLite n'ont pas été lues
                choix_outil = (
                    "any"
                    if len(noms_appeles) < 2
                    else "auto"
                )

                # Au 1er tour, sonde rapide sur `gemini-3.8-flash` puis bascule immédiate sur
                # `gemini-3.5-flash-lite` si le serveur signale une surcharge temporaire (503/429).
                # Le modèle retenu est mémorisé pour éviter toute latence sur les clics suivants.
                if numero_tour == 0 and modele_actif != MODELE_REPLI_GEMINI:
                    try:
                        interaction = client_sonde.interactions.create(
                            model=modele_actif,
                            store=False,  # RGPD : aucune conservation serveur des interactions
                            system_instruction=SYSTEM_INSTRUCTION,
                            input=historique,
                            tools=TOOLS_DECLARATIONS,
                            generation_config={
                                "thinking_level": "low",
                                "tool_choice": choix_outil,
                            },
                            timeout=20.0,
                        )
                        _DERNIER_MODELE_DISPONIBLE = modele_actif
                    except Exception as err_api:
                        msg_err = str(err_api).lower()
                        if any(
                            code in msg_err
                            for code in ("503", "429", "unavailable", "high demand", "overloaded")
                        ):
                            modele_actif = MODELE_REPLI_GEMINI
                            _DERNIER_MODELE_DISPONIBLE = MODELE_REPLI_GEMINI
                            interaction = client_execution.interactions.create(
                                model=modele_actif,
                                store=False,
                                system_instruction=SYSTEM_INSTRUCTION,
                                input=historique,
                                tools=TOOLS_DECLARATIONS,
                                generation_config={
                                    "thinking_level": "low",
                                    "tool_choice": choix_outil,
                                },
                                timeout=30.0,
                            )
                        else:
                            raise
                else:
                    interaction = client_execution.interactions.create(
                        model=modele_actif,
                        store=False,  # RGPD : aucune conservation serveur des interactions
                        system_instruction=SYSTEM_INSTRUCTION,
                        input=historique,
                        tools=TOOLS_DECLARATIONS,
                        generation_config={
                            "thinking_level": "low",
                            "tool_choice": choix_outil,
                        },
                        timeout=30.0,
                    )

                interaction_finale = interaction

                resultats_outils: list[dict[str, Any]] = []
                for etape in interaction.steps:
                    historique.append(etape.model_dump(exclude_none=True))
                    if etape.type == "function_call":
                        nom_fn = etape.name
                        args_fn = dict(etape.arguments or {})
                        if nom_fn not in fonctions_disponibles:
                            sortie_outil = json.dumps(
                                {"erreur": f"Outil inconnu : {nom_fn}"},
                                ensure_ascii=False,
                            )
                        else:
                            sortie_outil = fonctions_disponibles[nom_fn](**args_fn)

                        noms_appeles.add(nom_fn)
                        args_str = ", ".join(f"{k}={repr(v)}" for k, v in args_fn.items())
                        outils_traces.append(f"{nom_fn}({args_str})")

                        if nom_fn == "lire_fiche_prospect":
                            fiche_dict = json.loads(sortie_outil)
                        elif nom_fn == "consulter_offre_pme":
                            offre_dict = json.loads(sortie_outil)

                        resultats_outils.append(
                            {
                                "type": "function_result",
                                "name": nom_fn,
                                "call_id": etape.id,
                                "result": [{"type": "text", "text": sortie_outil}],
                            }
                        )

                if not resultats_outils:
                    break

                historique.extend(resultats_outils)

            # Filet de sécurité si le modèle n'a pas appelé l'un des deux outils
            if not fiche_dict:
                fiche_dict = json.loads(lire_fiche_prospect(int(prospect_id)))
                outils_traces.append(
                    f"lire_fiche_prospect(prospect_id={int(prospect_id)}) [secours]"
                )
            if not offre_dict:
                secteur_secours = fiche_dict.get("secteur", "")
                offre_dict = json.loads(consulter_offre_pme(secteur_secours))
                outils_traces.append(
                    f"consulter_offre_pme(secteur='{secteur_secours}') [secours]"
                )

            bloc_sources = _construire_bloc_sources(fiche_dict, offre_dict)
            texte_modele = (
                interaction_finale.output_text if interaction_finale else ""
            ) or ""

            # Garde-fou déterministe (lint) si l'actualité est vide mais non signalée
            if (
                not fiche_dict.get("actualite_exploitable", True)
                and "SIGNALEMENT REVUE" not in texte_modele.upper()
            ):
                texte_modele = (
                    "[SIGNALEMENT REVUE : Aucune actualité récente vérifiable pour ce prospect "
                    "— vérifier la pertinence de l'envoi avant validation.]\n\n"
                    + texte_modele
                )

            brouillon_final = _garantir_bloc_sources_dans_brouillon(
                texte_modele, bloc_sources
            )
            mode_exec = f"API_GEMINI ({modele_actif})"
            avertissement = ""

        # Enregistrement dans `audit_agent.log` et dans `journal_generations`
        _journaliser_appel_local(
            prospect_id=int(prospect_id),
            mode_execution=mode_exec,
            outils_appeles=outils_traces,
            sources_citees=bloc_sources,
            brouillon=brouillon_final,
            log_path=log_path,
        )

        generation_id = database.enregistrer_generation(
            prospect_id=int(prospect_id),
            offre_id=offre_dict.get("offre_id"),
            brouillon_genere=brouillon_final,
            sources_citees=bloc_sources,
            decision_humaine="EN_ATTENTE_CONTROLE",
            db_path=db_path,
        )

        return {
            "generation_id": generation_id,
            "prospect_id": int(prospect_id),
            "mode_demo": not bool(cle_api),
            "mode_execution": mode_exec,
            "avertissement": avertissement,
            "outils_appeles": outils_traces,
            "offre_retenue": offre_dict,
            "fiche_minimisee": fiche_dict,
            "sources_citees": bloc_sources,
            "brouillon": brouillon_final,
        }
    finally:
        _ACTIVE_DB_PATH.reset(jeton_ctx)


# ============================================================================
# ENVOI DÉCLENCHÉ APRÈS VALIDATION HUMAINE (SMTP DIRECT & MESSAGERIE PRÉ-REMPLIE)
# ============================================================================

MENTION_OPPOSITION_RGPD = (
    "---\n"
    "Conformément au RGPD (intérêt légitime B2B), ce courriel vous est adressé en lien "
    "avec vos fonctions professionnelles. Pour ne plus être contacté, répondez simplement « STOP »."
)


def recuperer_configuration_smtp() -> dict[str, Any]:
    """Lit les paramètres SMTP optionnels dans `.env`."""
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    hote = (os.getenv("SMTP_HOST") or "").strip()
    port_brut = (os.getenv("SMTP_PORT") or "587").strip()
    utilisateur = (os.getenv("SMTP_USER") or "").strip()
    mot_de_passe = (os.getenv("SMTP_PASSWORD") or "").strip()
    nom_expediteur = (
        os.getenv("SMTP_FROM_NAME") or "Direction Commerciale - HexaConseil Digital"
    ).strip()

    try:
        port = int(port_brut)
    except ValueError:
        port = 587

    est_actif = bool(hote and utilisateur and mot_de_passe)
    return {
        "actif": est_actif,
        "host": hote,
        "port": port,
        "user": utilisateur,
        "password": mot_de_passe,
        "from_name": nom_expediteur,
    }


def smtp_est_configure() -> bool:
    """Retourne True si un serveur SMTP complet est configuré dans `.env`."""
    return bool(recuperer_configuration_smtp()["actif"])


def preparer_email_propre(brouillon_brut: str, entreprise: str) -> tuple[str, str]:
    """
    Nettoie un brouillon validé avant expédition réelle au prospect :
    1. Retire les encarts internes `[SIGNALEMENT REVUE : ...]` destinés au seul cadre.
    2. Retire le bloc technique `SOURCES VÉRIFIABLES` (conservé dans l'audit local).
    3. Extrait la ligne `Objet : ...` si présente.
    4. Ajoute la mention légale d'opposition B2B (RGPD Art. 21 / CPCE L.34-5).
    """
    texte = (brouillon_brut or "").strip()

    # 1. Retrait du bloc final interne SOURCES VÉRIFIABLES
    texte = re.split(r"\n---\s*\nSOURCES VÉRIFIABLES\s*:", texte, maxsplit=1)[0].strip()

    # 2. Retrait d'un éventuel encart interne [SIGNALEMENT REVUE : ...]
    texte = re.sub(
        r"^\s*\[SIGNALEMENT REVUE\s*:[^\]]*\]\s*",
        "",
        texte,
        flags=re.IGNORECASE,
    ).strip()

    # 3. Extraction de l'objet s'il figure en tête du brouillon
    sujet = f"Échange autour de vos enjeux — {entreprise}"
    lignes = texte.splitlines()
    corps_lignes: list[str] = []
    objet_extrait = False

    for ligne in lignes:
        correspondance_objet = re.match(
            r"^\s*(?:objet|subject)\s*:\s*(.+)$", ligne, flags=re.IGNORECASE
        )
        if not objet_extrait and correspondance_objet and not corps_lignes:
            sujet = correspondance_objet.group(1).strip()
            objet_extrait = True
            continue
        corps_lignes.append(ligne)

    corps_propre = "\n".join(corps_lignes).strip()

    # 4. Ajout de la mention d'opposition RGPD B2B si absente
    if "répondez simplement « stop »" not in corps_propre.lower() and "stop" not in corps_propre.lower():
        corps_propre = f"{corps_propre}\n\n{MENTION_OPPOSITION_RGPD}"

    return sujet, corps_propre


def construire_liens_messagerie(
    destinataire: str, sujet: str, corps_propre: str
) -> dict[str, str]:
    """
    Génère des liens encodés (`%20`) prêts à ouvrir en 1 clic dans le client mail
    par défaut (`mailto:`), Gmail Web ou Outlook Web.
    """
    dest_enc = urllib.parse.quote((destinataire or "").strip(), safe="@._+-")
    sujet_enc = urllib.parse.quote(sujet, safe="")
    corps_crlf = corps_propre.replace("\r\n", "\n").replace("\n", "\r\n")
    corps_enc = urllib.parse.quote(corps_crlf, safe="")

    return {
        "mailto": f"mailto:{dest_enc}?subject={sujet_enc}&body={corps_enc}",
        "gmail_web": (
            f"https://mail.google.com/mail/?view=cm&fs=1"
            f"&to={dest_enc}&su={sujet_enc}&body={corps_enc}"
        ),
        "outlook_web": (
            f"https://outlook.office.com/mail/deeplink/compose"
            f"?to={dest_enc}&subject={sujet_enc}&body={corps_enc}"
        ),
    }


def _est_domaine_fictif_test(email_destinataire: str) -> bool:
    """Détecte les domaines fictifs du jeu d'essai pour éviter tout rebond SMTP externe."""
    domaine = (email_destinataire or "").strip().lower().split("@")[-1]
    return (
        domaine.endswith("-exemple.fr")
        or domaine.endswith(".example")
        or domaine in {"example.com", "example.org", "example.net", "exemple.fr", "test.fr"}
    )


def envoyer_email_apres_validation_humaine(
    prospect_id: int,
    destinataire: str,
    entreprise: str,
    brouillon_valide: str,
    log_path: Path = AUDIT_LOG_PATH,
) -> dict[str, Any]:
    """
    Expédie l'e-mail en TLS/SSL via `smtplib` UNIQUEMENT après clic explicite de
    validation par le responsable commercial (Human-in-the-Loop).
    """
    sujet, corps_propre = preparer_email_propre(brouillon_valide, entreprise)
    cfg = recuperer_configuration_smtp()

    if not cfg["actif"]:
        return {
            "envoye": False,
            "code": "SMTP_NON_CONFIGURE",
            "sujet": sujet,
            "corps_propre": corps_propre,
            "message": (
                "Validation humaine enregistrée. Aucun serveur SMTP n'étant configuré dans `.env`, "
                "utilisez les boutons ci-dessous pour ouvrir l'e-mail pré-rempli en 1 clic dans "
                "votre messagerie (ou renseignez `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` dans `.env`)."
            ),
        }

    if _est_domaine_fictif_test(destinataire):
        return {
            "envoye": False,
            "code": "DOMAINE_FICTIF_PROTEGE",
            "sujet": sujet,
            "corps_propre": corps_propre,
            "message": (
                f"Validation enregistrée. L'adresse `{destinataire}` utilise un domaine fictif "
                "de test (`*-exemple.fr`) : l'expédition SMTP réelle a été bloquée par sécurité "
                "anti-rebond. Importez une adresse réelle pour déclencher l'envoi SMTP effectif."
            ),
        }

    msg = EmailMessage()
    msg["Subject"] = sujet
    msg["From"] = f"{cfg['from_name']} <{cfg['user']}>"
    msg["To"] = destinataire.strip()
    msg.set_content(corps_propre)

    contexte_ssl = ssl.create_default_context()
    if cfg["port"] == 465:
        with smtplib.SMTP_SSL(cfg["host"], cfg["port"], context=contexte_ssl, timeout=20) as serveur:
            serveur.login(cfg["user"], cfg["password"])
            serveur.send_message(msg)
    else:
        with smtplib.SMTP(cfg["host"], cfg["port"], timeout=20) as serveur:
            serveur.ehlo()
            serveur.starttls(context=contexte_ssl)
            serveur.ehlo()
            serveur.login(cfg["user"], cfg["password"])
            serveur.send_message(msg)

    # Trace locale de l'expédition déclenchée par l'humain
    horodatage = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    if not log_path.exists():
        log_path.write_text(ENTETE_AUDIT_LOG, encoding="utf-8")
    with log_path.open("a", encoding="utf-8") as fichier_log:
        fichier_log.write(
            f"[{horodatage}] PROSPECT_ID={prospect_id} | ACTION=ENVOI_SMTP_APRES_VALIDATION_HUMAINE\n"
            f"  DESTINATAIRE : {destinataire} | SERVEUR_SMTP : {cfg['host']}:{cfg['port']}\n"
            f"  OBJET_ENVOYE : {sujet}\n"
            + ("-" * 76)
            + "\n"
        )

    return {
        "envoye": True,
        "code": "ENVOYE_SMTP",
        "sujet": sujet,
        "corps_propre": corps_propre,
        "message": f"Validation enregistrée et e-mail expédié par SMTP à {destinataire} !",
    }
