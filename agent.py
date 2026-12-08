"""
Client MCP & Orchestrateur IA Gemini v2 (`google-genai` + SDK officiel `mcp`).

Architecture v2 :
- `agent.py` n'accède plus directement aux fonctions métier en dur : il ouvre une session
  **Client MCP officielle (`mcp.Client`)** vers `mcp_server.py` (en mémoire ou via URL HTTP
  distante `MCP_SERVER_URL`), découvre dynamiquement les outils (`list_tools()`) et exécute
  chaque appel via le protocole JSON-RPC MCP (`call_tool()`).
- Moindre privilège (AI Act) : lors de la phase de rédaction, seuls les outils MCP de lecture
  (`lire_fiche_prospect` et `consulter_offre_pme`) sont exposés au modèle Gemini. L'outil MCP
  `envoyer_email_prospect_valide` n'est appelé qu'après clic explicite de validation humaine.
- Journalisation hybride : chaque trace d'audit est persistée dans PostgreSQL (`journal_audit_mcp`,
  résistant aux redémarrages d'un serveur en ligne) ainsi que dans `audit_agent.log` en local.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any, Coroutine, TypeVar

from dotenv import load_dotenv
from google import genai
from mcp import Client

import database
import mcp_server

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
AUDIT_LOG_PATH = BASE_DIR / "audit_agent.log"

MODELE_GEMINI = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
MODELE_REPLI_GEMINI = "gemini-3.5-flash-lite"
_DERNIER_MODELE_DISPONIBLE: str | None = None

OUTILS_MCP_REDACTION = {"lire_fiche_prospect", "consulter_offre_pme"}

VALEURS_CLES_FACTICES = {
    "",
    "votre_cle_ici",
    "your_api_key",
    "your_api_key_here",
    "changeme",
    "remplacer_par_votre_cle",
}

ENTETE_AUDIT_LOG = (
    "# ============================================================================\n"
    "# JOURNAL D'AUDIT MCP & IA (audit_agent.log + table PostgreSQL journal_audit_mcp)\n"
    "# Finalité stricte : audit de traçabilité MCP, contrôle humain et prévention\n"
    "# des hallucinations factuelles. Jamais utilisé pour un entraînement externe.\n"
    "# ============================================================================\n\n"
)

SYSTEM_INSTRUCTION = """Tu es un assistant d'aide à la rédaction commerciale B2B opérant en mode "revue / vérification factuelle" (lint) pour le directeur commercial d'une PME française de conseil digital, connecté à un serveur Model Context Protocol (MCP).

RÈGLES IMPÉRATIVES D'EXÉCUTION ET D'ANTI-HALLUCINATION :
1. Appel obligatoire des outils MCP : avant toute rédaction, tu DOIS appeler successivement les outils MCP `lire_fiche_prospect` puis `consulter_offre_pme` afin de fonder ton texte exclusivement sur la base de données vérifiée.
2. Concision et ton sobre : rédige un brouillon d'e-mail professionnel en français simple, courtois, sans jargon agressif ni promesse commerciale exagérée, d'une longueur stricte de 3 à 4 phrases maximum dans le corps du message (hors formule d'appel et signature). Commence par une ligne `Objet : ...`.
3. Interdiction absolue d'halluciner : n'invente JAMAIS de chiffres, de pourcentages, de délais, de noms de clients références, d'actualités ou de fonctionnalités techniques qui ne figurent pas explicitement dans le retour des deux outils MCP.
4. Gestion des actualités absentes ou vagues : si le champ `actualite_exploitable` retourné par `lire_fiche_prospect` vaut `false` (par exemple "Aucune actualité récente connue"), tu DOIS afficher en toute première ligne un encart d'alerte destiné au directeur commercial commençant exactement par `[SIGNALEMENT REVUE : ...]` pour signaler l'absence d'actualité vérifiable, puis proposer une prise de contact sobre fondée uniquement sur le poste, l'entreprise et l'offre interne, sans inventer d'événement.
5. Gestion d'un secteur non référencé : si `correspondance_exacte` retourné par `consulter_offre_pme` vaut `false`, appuie-toi uniquement sur l'Offre Générale retournée sans prétendre disposer d'une offre spécialisée pour ce secteur.
6. Bloc final obligatoire : termine systématiquement ta réponse par ce bloc exact :
---
SOURCES VÉRIFIABLES :
(1) Source externe exacte : <résumé factuel de l'actualité ou mention d'absence> — <url_source>
(2) Document interne PME utilisé : <nom_offre> (<document_source>)
"""

T = TypeVar("T")

# Réexport des utilitaires de préparation d'e-mails pour compatibilité avec `app.py`
preparer_email_propre = mcp_server.preparer_email_propre
construire_liens_messagerie = mcp_server.construire_liens_messagerie
recuperer_configuration_smtp = mcp_server.recuperer_configuration_envoi


def smtp_est_configure() -> bool:
    """Indique si un canal d'envoi réel (Gmail App Password ou API Brevo) est actif."""
    return bool(mcp_server.recuperer_configuration_envoi()["actif"])


def recuperer_cle_api() -> str:
    """Charge l'environnement et retourne `GEMINI_API_KEY` nettoyée (ou chaîne vide)."""
    if ENV_PATH.exists():
        load_dotenv(dotenv_path=ENV_PATH, override=False)
    cle = (os.getenv("GEMINI_API_KEY") or "").strip()
    if cle.lower() in VALEURS_CLES_FACTICES:
        return ""
    return cle


def est_mode_demo() -> bool:
    """Indique si l'agent fonctionne en mode démonstration sans clé API Gemini."""
    return recuperer_cle_api() == ""


def _cible_serveur_mcp() -> Any:
    """Retourne l'URL du serveur MCP distant si définie, sinon l'instance `MCPServer` officielle."""
    url_distante = (os.getenv("MCP_SERVER_URL") or "").strip()
    return url_distante if url_distante else mcp_server.mcp_pme


def _executer_async(coro: Coroutine[Any, Any, T]) -> T:
    """Exécute proprement une coroutine MCP depuis un thread synchrone (ex. Streamlit)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _convertir_outil_mcp_pour_gemini(outil_mcp: Any) -> dict[str, Any]:
    """Convertit dynamiquement un objet `mcp.Tool` découvert via MCP en déclaration Gemini."""
    schema_brut = dict(outil_mcp.input_schema or {})
    proprietes_propres: dict[str, Any] = {}
    for nom_prop, details_prop in (schema_brut.get("properties") or {}).items():
        entree: dict[str, Any] = {"type": details_prop.get("type", "string")}
        if "description" in details_prop:
            entree["description"] = details_prop["description"]
        proprietes_propres[nom_prop] = entree

    return {
        "type": "function",
        "name": outil_mcp.name,
        "description": outil_mcp.description or f"Outil MCP {outil_mcp.name}",
        "parameters": {
            "type": "object",
            "properties": proprietes_propres,
            "required": list(schema_brut.get("required") or []),
        },
    }


def _extraire_texte_resultat_mcp(resultat_mcp: Any) -> str:
    """Extrait la charge textuelle retournée par `mcp_client.call_tool(...)`."""
    morceaux = []
    for bloc in getattr(resultat_mcp, "content", []) or []:
        texte = getattr(bloc, "text", None)
        if texte is not None:
            morceaux.append(texte)
    return "\n".join(morceaux).strip()


# ============================================================================
# INSPECTION DYNAMIQUE DU SERVEUR MCP (POUR L'ONGLET ARCHITECTURE & AUDIT)
# ============================================================================


async def _inspecter_serveur_mcp_async(db_path: Path | str | None = None) -> dict[str, Any]:
    jeton = mcp_server.ACTIVE_DB_PATH.set(db_path)
    try:
        async with Client(_cible_serveur_mcp()) as client_mcp:
            res_outils = await client_mcp.list_tools()
            res_ressources = await client_mcp.list_resources()
            res_prompts = await client_mcp.list_prompts()
            info_srv = client_mcp.server_info

            return {
                "serveur_nom": getattr(info_srv, "name", "pme-prospection-b2b-mcp"),
                "serveur_version": getattr(info_srv, "version", "2.0.0"),
                "protocole": client_mcp.protocol_version or "MCP 2025+",
                "mode_transport": (
                    f"Streamable HTTP ({os.getenv('MCP_SERVER_URL')})"
                    if os.getenv("MCP_SERVER_URL")
                    else "Session MCP JSON-RPC intégrée (In-Memory Transport)"
                ),
                "outils": [
                    {
                        "name": t.name,
                        "description": (t.description or "").strip(),
                        "input_schema": t.input_schema,
                    }
                    for t in res_outils.tools
                ],
                "ressources": [
                    {
                        "uri": str(r.uri),
                        "name": r.name,
                        "description": (r.description or "").strip(),
                    }
                    for r in res_ressources.resources
                ],
                "prompts": [
                    {
                        "name": p.name,
                        "description": (p.description or "").strip(),
                    }
                    for p in res_prompts.prompts
                ],
            }
    finally:
        mcp_server.ACTIVE_DB_PATH.reset(jeton)


def inspecter_serveur_mcp(db_path: Path | str | None = None) -> dict[str, Any]:
    """Interroge en direct le serveur MCP via `mcp.Client` et retourne ses capacités."""
    return _executer_async(_inspecter_serveur_mcp_async(db_path=db_path))


# ============================================================================
# JOURNALISATION HYBRIDE (BASE DE DONNÉES CLOUD + FICHIER LOCAL)
# ============================================================================


def _construire_bloc_sources(fiche: dict[str, Any], offre: dict[str, Any]) -> str:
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
    texte = (brouillon or "").strip()
    if "SOURCES VÉRIFIABLES" in texte and "(1)" in texte and "(2)" in texte:
        return texte
    return f"{texte}\n\n---\nSOURCES VÉRIFIABLES :\n{bloc_sources}"


def _journaliser_appel_hybride(
    prospect_id: int,
    mode_execution: str,
    outils_appeles: list[str],
    sources_citees: str,
    brouillon: str,
    db_path: Path | str | None = None,
    log_path: Path = AUDIT_LOG_PATH,
) -> None:
    """Enregistre la trace à la fois dans `journal_audit_mcp` (PostgreSQL/SQLite) et `audit_agent.log`."""
    outils_txt = ", ".join(outils_appeles)
    details_bdd = f"MODE={mode_execution}\nSOURCES:\n{sources_citees}\n\nBROUILLON:\n{brouillon}"
    database.enregistrer_trace_audit(
        action=f"GENERATION_MCP ({mode_execution})",
        outils_mcp=outils_txt,
        details=details_bdd,
        prospect_id=int(prospect_id),
        db_path=db_path,
    )

    try:
        if not log_path.exists():
            log_path.write_text(ENTETE_AUDIT_LOG, encoding="utf-8")
        horodatage = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        entree = (
            f"[{horodatage}] PROSPECT_ID={prospect_id} | MODE={mode_execution}\n"
            f"  OUTILS_MCP_APPELES : {outils_txt}\n"
            f"  SOURCES_CITEES :\n"
            + "\n".join(f"    {l}" for l in sources_citees.splitlines())
            + "\n  BROUILLON_GENERE :\n"
            + "\n".join(f"    {l}" for l in brouillon.splitlines())
            + "\n"
            + ("-" * 76)
            + "\n"
        )
        with log_path.open("a", encoding="utf-8") as f_log:
            f_log.write(entree)
    except OSError:
        # Sur un conteneur Cloud en lecture seule, la trace PostgreSQL suffit pleinement
        pass


def lire_derniers_logs(
    nb_entrees: int = 25,
    db_path: Path | str | None = None,
) -> str:
    """Formate les traces d'audit persistées en base de données (PostgreSQL Cloud / SQLite)."""
    traces = database.lister_traces_audit(limite=nb_entrees, db_path=db_path)
    if not traces:
        return (
            "Aucune trace d'audit MCP enregistrée en base pour le moment. "
            "Lancez l'agent IA sur une fiche prospect pour alimenter le journal."
        )
    blocs = [ENTETE_AUDIT_LOG.strip()]
    for t in traces:
        blocs.append(
            f"[{t['horodatage']}] TRACE_ID=#{t['id']} | PROSPECT_ID={t['prospect_id']} | ACTION={t['action']}\n"
            f"  OUTILS_MCP : {t['outils_mcp']}\n"
            + "\n".join(f"  {l}" for l in (t["details"] or "").splitlines())
            + "\n"
            + ("-" * 76)
        )
    return "\n".join(blocs)


# ============================================================================
# MODE DÉMONSTRATION VIA MCP (FALLBACK SI GEMINI_API_KEY ABSENTE)
# ============================================================================


def _generer_brouillon_mode_demo(
    fiche: dict[str, Any], offre: dict[str, Any], bloc_sources: str
) -> str:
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

    return (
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


# ============================================================================
# GÉNÉRATION DE BROUILLON VIA PROTOCOLE MCP + GOOGLE GEMINI
# ============================================================================


async def _generer_brouillon_mcp_async(
    prospect_id: int,
    db_path: Path | str | None = None,
    log_path: Path = AUDIT_LOG_PATH,
    forcer_mode_demo: bool = False,
) -> dict[str, Any]:
    global _DERNIER_MODELE_DISPONIBLE
    jeton = mcp_server.ACTIVE_DB_PATH.set(db_path)
    try:
        prospect_verif = database.obtenir_prospect(prospect_id, db_path=db_path)
        if not prospect_verif:
            raise ValueError(f"Le prospect ID={prospect_id} est introuvable en base.")

        cle_api = "" if forcer_mode_demo else recuperer_cle_api()
        outils_traces: list[str] = []

        # Connexion officielle au Serveur MCP via `mcp.Client`
        async with Client(_cible_serveur_mcp()) as client_mcp:
            catalogue_mcp = await client_mcp.list_tools()
            declarations_gemini = [
                _convertir_outil_mcp_pour_gemini(t)
                for t in catalogue_mcp.tools
                if t.name in OUTILS_MCP_REDACTION
            ]

            # Cas 1 : Mode Démonstration sans clé Gemini (passe quand même par le serveur MCP !)
            if not cle_api:
                res_f = await client_mcp.call_tool(
                    "lire_fiche_prospect", {"prospect_id": int(prospect_id)}
                )
                outils_traces.append(f"mcp://lire_fiche_prospect(prospect_id={int(prospect_id)})")
                fiche_dict = json.loads(_extraire_texte_resultat_mcp(res_f))

                secteur_p = fiche_dict.get("secteur", "")
                res_o = await client_mcp.call_tool(
                    "consulter_offre_pme", {"secteur": secteur_p}
                )
                outils_traces.append(f"mcp://consulter_offre_pme(secteur='{secteur_p}')")
                offre_dict = json.loads(_extraire_texte_resultat_mcp(res_o))

                bloc_sources = _construire_bloc_sources(fiche_dict, offre_dict)
                brouillon_final = _generer_brouillon_mode_demo(
                    fiche_dict, offre_dict, bloc_sources
                )
                mode_exec = "DEMO_VIA_MCP_SANS_CLE"
                avertissement = (
                    "Mode démonstration actif (`GEMINI_API_KEY` absente). Les outils ont été "
                    "exécutés via le Serveur MCP officiel."
                )

            # Cas 2 : Exécution réelle Gemini + Serveur MCP
            else:
                client_sonde = genai.Client(
                    api_key=cle_api,
                    http_options={"retry_options": {"attempts": 1}},
                )
                client_execution = genai.Client(
                    api_key=cle_api,
                    http_options={
                        "retry_options": {
                            "attempts": 2,
                            "initial_delay": 0.5,
                            "max_delay": 2.0,
                        }
                    },
                )

                fiche_dict = {}
                offre_dict = {}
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

                modele_actif = _DERNIER_MODELE_DISPONIBLE or MODELE_GEMINI
                interaction_finale = None
                surcharge_api_503 = False

                try:
                    for numero_tour in range(6):
                        choix_outil = "any" if len(noms_appeles) < 2 else "auto"

                        if numero_tour == 0 and modele_actif != MODELE_REPLI_GEMINI:
                            try:
                                interaction = client_sonde.interactions.create(
                                    model=modele_actif,
                                    store=False,
                                    system_instruction=SYSTEM_INSTRUCTION,
                                    input=historique,
                                    tools=declarations_gemini,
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
                                    for code in (
                                        "503",
                                        "429",
                                        "unavailable",
                                        "high demand",
                                        "overloaded",
                                        "timed out",
                                        "timeout",
                                    )
                                ):
                                    modele_actif = MODELE_REPLI_GEMINI
                                    _DERNIER_MODELE_DISPONIBLE = MODELE_REPLI_GEMINI
                                    interaction = client_execution.interactions.create(
                                        model=modele_actif,
                                        store=False,
                                        system_instruction=SYSTEM_INSTRUCTION,
                                        input=historique,
                                        tools=declarations_gemini,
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
                                store=False,
                                system_instruction=SYSTEM_INSTRUCTION,
                                input=historique,
                                tools=declarations_gemini,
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

                                if nom_fn not in OUTILS_MCP_REDACTION:
                                    sortie_outil = json.dumps(
                                        {"erreur": f"Outil MCP non autorisé en rédaction : {nom_fn}"},
                                        ensure_ascii=False,
                                    )
                                else:
                                    rep_mcp = await client_mcp.call_tool(nom_fn, args_fn)
                                    sortie_outil = _extraire_texte_resultat_mcp(rep_mcp)

                                noms_appeles.add(nom_fn)
                                args_str = ", ".join(f"{k}={repr(v)}" for k, v in args_fn.items())
                                outils_traces.append(f"mcp://{nom_fn}({args_str})")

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
                except Exception as err_boucle:
                    msg_b = str(err_boucle).lower()
                    if any(
                        code in msg_b
                        for code in (
                            "503",
                            "429",
                            "unavailable",
                            "high demand",
                            "overloaded",
                            "timed out",
                            "timeout",
                        )
                    ):
                        surcharge_api_503 = True
                    else:
                        raise

                if not fiche_dict:
                    rep_f = await client_mcp.call_tool(
                        "lire_fiche_prospect", {"prospect_id": int(prospect_id)}
                    )
                    fiche_dict = json.loads(_extraire_texte_resultat_mcp(rep_f))
                    outils_traces.append(
                        f"mcp://lire_fiche_prospect(prospect_id={int(prospect_id)})"
                    )
                if not offre_dict:
                    sec_s = fiche_dict.get("secteur", "")
                    rep_o = await client_mcp.call_tool(
                        "consulter_offre_pme", {"secteur": sec_s}
                    )
                    offre_dict = json.loads(_extraire_texte_resultat_mcp(rep_o))
                    outils_traces.append(
                        f"mcp://consulter_offre_pme(secteur='{sec_s}')"
                    )

                bloc_sources = _construire_bloc_sources(fiche_dict, offre_dict)
                texte_modele = (
                    interaction_finale.output_text if interaction_finale else ""
                ) or ""

                if surcharge_api_503 or not texte_modele.strip():
                    brouillon_final = _generer_brouillon_mode_demo(
                        fiche_dict, offre_dict, bloc_sources
                    )
                    mode_exec = f"MCP + REPLI_HAUTE_DISPO ({modele_actif} 503)"
                    avertissement = (
                        "Pic de charge HTTP 503 temporaire sur les serveurs Google Gemini : "
                        "brouillon assemblé par le moteur de continuité à partir des 2 outils MCP."
                    )
                else:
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
                    mode_exec = f"MCP + API_GEMINI ({modele_actif})"
                    avertissement = ""

        _journaliser_appel_hybride(
            prospect_id=int(prospect_id),
            mode_execution=mode_exec,
            outils_appeles=outils_traces,
            sources_citees=bloc_sources,
            brouillon=brouillon_final,
            db_path=db_path,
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
        mcp_server.ACTIVE_DB_PATH.reset(jeton)


def generer_brouillon_prospect(
    prospect_id: int,
    db_path: Path | str | None = None,
    log_path: Path = AUDIT_LOG_PATH,
    forcer_mode_demo: bool = False,
) -> dict[str, Any]:
    """Point d'entrée synchrone : orchestre Gemini et le Serveur MCP officiel."""
    return _executer_async(
        _generer_brouillon_mcp_async(
            prospect_id=prospect_id,
            db_path=db_path,
            log_path=log_path,
            forcer_mode_demo=forcer_mode_demo,
        )
    )


# ============================================================================
# VALIDATION HUMAINE + EXPÉDITION RÉELLE VIA L'OUTIL MCP DÉDIÉ
# ============================================================================


async def _valider_et_envoyer_mcp_async(
    prospect_id: int,
    brouillon_valide: str,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    jeton = mcp_server.ACTIVE_DB_PATH.set(db_path)
    try:
        # 1. Enregistre d'abord la validation humaine (déverrouille le garde-fou HITL du serveur MCP)
        database.mettre_a_jour_statut_et_brouillon(
            prospect_id=int(prospect_id),
            nouveau_statut="VALIDE_HUMAIN",
            brouillon_edite=brouillon_valide,
            decision_humaine="VALIDE_HUMAIN",
            db_path=db_path,
        )

        # 2. Appelle l'outil MCP `envoyer_email_prospect_valide` via `mcp.Client`
        async with Client(_cible_serveur_mcp()) as client_mcp:
            rep_mcp = await client_mcp.call_tool(
                "envoyer_email_prospect_valide",
                {
                    "prospect_id": int(prospect_id),
                    "brouillon_valide": brouillon_valide,
                },
            )
            texte_json = _extraire_texte_resultat_mcp(rep_mcp)
            return json.loads(texte_json)
    finally:
        mcp_server.ACTIVE_DB_PATH.reset(jeton)


def envoyer_email_apres_validation_humaine(
    prospect_id: int,
    destinataire: str,
    entreprise: str,
    brouillon_valide: str,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Valide le brouillon humain puis déclenche l'outil MCP `envoyer_email_prospect_valide`."""
    del destinataire, entreprise  # Lus directement en base par l'outil MCP sécurisé
    return _executer_async(
        _valider_et_envoyer_mcp_async(
            prospect_id=prospect_id,
            brouillon_valide=brouillon_valide,
            db_path=db_path,
        )
    )
