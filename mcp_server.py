"""
Serveur MCP officiel (Model Context Protocol — SDK Python `mcp` v2) pour la PME B2B.

Ce serveur expose de manière standardisée :
- 4 Tools MCP :
  1. `lire_fiche_prospect(prospect_id)` : lecture minimisée RGPD (sans e-mail) + détection d'actualité vide.
  2. `consulter_offre_pme(secteur)` : recherche d'offre dans PostgreSQL (ou repli Offre Générale).
  3. `envoyer_email_prospect_valide(prospect_id, brouillon_valide)` : expédition réelle automatique
     (Gmail TLS via Mot de passe d'application 16 lettres, ou API HTTPS Brevo en option) verrouillée
     par contrôle humain préalable obligatoire (`statut == 'VALIDE_HUMAIN'`).
  4. `etat_pipeline_crm()` : synthèse temps réel des compteurs du pipeline commercial.
- 2 Resources MCP :
  - `pme://catalogue/offres` : référentiel complet des offres commerciales et sources PDF.
  - `pme://conformite/regles-rgpd-ai-act` : politique technique RGPD & AI Act appliquée par le serveur.
- 1 Prompt MCP :
  - `prompt_prospection_sourcee(prospect_id)` : gabarit officiel anti-hallucination.

Modes d'exécution :
- En mémoire ou sous-processus via `mcp.Client(mcp_pme)` depuis `agent.py` (latence nulle en Cloud).
- En serveur MCP `stdio` autonome : `python mcp_server.py` (compatible Claude Desktop / Cursor / IDE).
- En serveur MCP réseau `streamable-http` : `python mcp_server.py --http` (écoute sur `/mcp`).
"""

from __future__ import annotations

import argparse
import contextvars
from email.message import EmailMessage
import json
import os
from pathlib import Path
import re
import smtplib
import ssl
import urllib.parse
import urllib.request
from typing import Any

from dotenv import load_dotenv
from mcp.server import MCPServer

import database

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

# Permet aux tests unitaires (`test_golden_set.py`) d'isoler une base SQLite temporaire
ACTIVE_DB_PATH: contextvars.ContextVar[Path | str | None] = contextvars.ContextVar(
    "ACTIVE_DB_PATH", default=None
)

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

MENTION_OPPOSITION_RGPD = (
    "---\n"
    "Conformément au RGPD (intérêt légitime B2B), ce courriel vous est adressé en lien "
    "avec vos fonctions professionnelles. Pour ne plus être contacté, répondez simplement « STOP »."
)

# Instanciation du serveur MCP officiel (SDK `mcp` >= 2.0)
mcp_pme = MCPServer(
    name="pme-prospection-b2b-mcp",
    version="2.0.0",
    instructions=(
        "Serveur MCP officiel de prospection B2B sous contrôle humain (Human-in-the-Loop). "
        "Toujours appeler `lire_fiche_prospect` puis `consulter_offre_pme` avant toute rédaction."
    ),
)


def actualite_est_exploitable(actualite: str) -> bool:
    """Vérifie de façon déterministe si l'actualité du prospect contient un fait exploitable."""
    norm = database._normaliser_texte(actualite or "")
    if norm in ACTUALITES_VIDES_CONNUES:
        return False
    if norm.startswith("aucune actualite") or norm.startswith("pas d'actualite"):
        return False
    return len(norm) >= 15


def preparer_email_propre(brouillon_brut: str, entreprise: str) -> tuple[str, str]:
    """
    Nettoie un brouillon validé avant expédition réelle au prospect :
    1. Retire les encarts internes `[SIGNALEMENT REVUE : ...]` réservés au directeur commercial.
    2. Retire le bloc technique `SOURCES VÉRIFIABLES` (conservé dans l'audit en base).
    3. Extrait la ligne `Objet : ...` si présente.
    4. Ajoute la mention légale d'opposition B2B (RGPD Art. 21 / CPCE L.34-5).
    """
    texte = (brouillon_brut or "").strip()
    texte = re.split(r"\n---\s*\nSOURCES VÉRIFIABLES\s*:", texte, maxsplit=1)[0].strip()
    texte = re.sub(
        r"^\s*\[SIGNALEMENT REVUE\s*:[^\]]*\]\s*",
        "",
        texte,
        flags=re.IGNORECASE,
    ).strip()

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
    if "stop" not in corps_propre.lower():
        corps_propre = f"{corps_propre}\n\n{MENTION_OPPOSITION_RGPD}"

    return sujet, corps_propre


def construire_liens_messagerie(
    destinataire: str, sujet: str, corps_propre: str
) -> dict[str, str]:
    """Construit des liens de secours (`mailto:`, Gmail Web, Outlook Web)."""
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


def recuperer_configuration_envoi() -> dict[str, Any]:
    """Lit la configuration d'expédition Gmail SMTP (Mot de passe d'application) ou API Brevo."""
    if ENV_PATH.exists():
        load_dotenv(dotenv_path=ENV_PATH, override=False)

    brevo_key = (os.getenv("BREVO_API_KEY") or "").strip()
    hote = (os.getenv("SMTP_HOST") or "smtp.gmail.com").strip()
    port_brut = (os.getenv("SMTP_PORT") or "587").strip()
    utilisateur = (os.getenv("SMTP_USER") or "").strip()
    # Normalisation automatique : retire les espaces des mots de passe d'application Gmail (16 lettres)
    mot_de_passe = (os.getenv("SMTP_PASSWORD") or "").replace(" ", "").strip()
    nom_expediteur = (
        os.getenv("SMTP_FROM_NAME") or "Direction Commerciale - HexaConseil Digital"
    ).strip()

    if mot_de_passe.lower() in {"abcdefghijklmnop", "votre_mot_de_passe", "changeme"}:
        mot_de_passe = ""

    try:
        port = int(port_brut)
    except ValueError:
        port = 587

    smtp_actif = bool(hote and utilisateur and mot_de_passe)
    brevo_actif = bool(brevo_key and utilisateur)

    canal = "AUCUN"
    if brevo_actif:
        canal = "API_HTTPS_BREVO"
    elif smtp_actif:
        canal = "GMAIL_SMTP_TLS"

    return {
        "actif": smtp_actif or brevo_actif,
        "canal": canal,
        "host": hote,
        "port": port,
        "user": utilisateur,
        "password": mot_de_passe,
        "from_name": nom_expediteur,
        "brevo_api_key": brevo_key,
    }


def _est_domaine_fictif_test(email_destinataire: str) -> bool:
    """Bloque l'émission réseau vers les domaines fictifs `*-exemple.fr` du jeu de test."""
    domaine = (email_destinataire or "").strip().lower().split("@")[-1]
    return (
        domaine.endswith("-exemple.fr")
        or domaine.endswith(".example")
        or domaine in {"example.com", "example.org", "example.net", "exemple.fr", "test.fr"}
    )


# ============================================================================
# OUTILS MCP EXPOSÉS PAR LE SERVEUR (@mcp_pme.tool)
# ============================================================================


@mcp_pme.tool()
def lire_fiche_prospect(prospect_id: int) -> str:
    """
    Lit les données structurées minimales d'un prospect B2B depuis la base de données.
    Minimisation RGPD : l'adresse e-mail n'est jamais exposée au LLM lors de la rédaction.
    """
    db_path = ACTIVE_DB_PATH.get()
    prospect = database.obtenir_prospect(int(prospect_id), db_path=db_path)
    if not prospect:
        return json.dumps(
            {"erreur": f"Aucun prospect trouvé pour prospect_id={prospect_id}."},
            ensure_ascii=False,
        )

    actualite = prospect.get("actualite_source", "")
    exploitable = actualite_est_exploitable(actualite)

    charge = {
        "prospect_id": int(prospect["id"]),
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
                "en première ligne via [SIGNALEMENT REVUE : ...] sans inventer d'événement."
            )
        ),
    }
    return json.dumps(charge, ensure_ascii=False)


@mcp_pme.tool()
def consulter_offre_pme(secteur: str) -> str:
    """
    Interroge la table `base_connaissances` pour retourner l'offre commerciale de la PME
    adaptée au secteur du prospect (ou l'Offre Générale si le secteur est non référencé)
    ainsi que la référence exacte du document interne.
    """
    db_path = ACTIVE_DB_PATH.get()
    offre = database.trouver_offre_par_secteur(str(secteur), db_path=db_path)
    correspondance_exacte = bool(offre.get("correspondance_exacte", False))

    charge = {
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
    return json.dumps(charge, ensure_ascii=False)


@mcp_pme.tool()
def envoyer_email_prospect_valide(prospect_id: int, brouillon_valide: str) -> str:
    """
    Outil MCP d'expédition réelle d'un courriel B2B.
    Garde-fou AI Act (Human-in-the-Loop) : refuse techniquement tout envoi si le prospect
    n'a pas préalablement été passé au statut `VALIDE_HUMAIN` par un opérateur humain.
    """
    db_path = ACTIVE_DB_PATH.get()
    prospect = database.obtenir_prospect(int(prospect_id), db_path=db_path)
    if not prospect:
        return json.dumps(
            {"envoye": False, "code": "PROSPECT_INTROUVABLE", "message": "Prospect introuvable."},
            ensure_ascii=False,
        )

    # Verrou de sécurité AI Act dans le serveur MCP lui-même
    if prospect["statut"] != "VALIDE_HUMAIN":
        return json.dumps(
            {
                "envoye": False,
                "code": "BLOCAGE_HITL_AI_ACT",
                "message": (
                    "Refus du serveur MCP (Gouvernance Human-in-the-Loop) : un e-mail ne peut "
                    "être expédié que si le prospect a d'abord été validé par un humain."
                ),
            },
            ensure_ascii=False,
        )

    destinataire = prospect["email"].strip()
    entreprise = prospect["entreprise"]
    sujet, corps_propre = preparer_email_propre(brouillon_valide, entreprise)
    cfg = recuperer_configuration_envoi()

    if not cfg["actif"]:
        return json.dumps(
            {
                "envoye": False,
                "code": "CANAL_NON_CONFIGURE",
                "sujet": sujet,
                "corps_propre": corps_propre,
                "message": (
                    "Validation enregistrée en base Cloud. Aucun identifiant d'envoi n'étant "
                    "configuré, utilisez les boutons d'ouverture en 1 clic ci-dessous."
                ),
            },
            ensure_ascii=False,
        )

    if _est_domaine_fictif_test(destinataire):
        database.enregistrer_trace_audit(
            action="ENVOI_MCP_BLOQUE_DOMAINE_FICTIF",
            outils_mcp=f"envoyer_email_prospect_valide(prospect_id={int(prospect_id)})",
            details=f"Destinataire fictif {destinataire} protégé contre tout rebond DNS.",
            prospect_id=int(prospect_id),
            db_path=db_path,
        )
        return json.dumps(
            {
                "envoye": False,
                "code": "DOMAINE_FICTIF_PROTEGE",
                "sujet": sujet,
                "corps_propre": corps_propre,
                "message": (
                    f"Validation enregistrée dans PostgreSQL ! L'adresse `{destinataire}` est une "
                    "adresse fictive de démonstration (`*-exemple.fr`) : le serveur MCP a bloqué "
                    "l'émission réseau pour éviter un rebond. Ajoutez une vraie adresse e-mail "
                    "(ex. la vôtre) en haut de l'Onglet 1 pour recevoir le vrai mail en direct !"
                ),
            },
            ensure_ascii=False,
        )

    # Canal 1 : API HTTPS Brevo (port 443) si configurée
    if cfg["canal"] == "API_HTTPS_BREVO":
        payload_brevo = json.dumps(
            {
                "sender": {"name": cfg["from_name"], "email": cfg["user"]},
                "to": [{"email": destinataire, "name": prospect["nom"]}],
                "subject": sujet,
                "textContent": corps_propre,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://api.brevo.com/v3/smtp/email",
            data=payload_brevo,
            headers={
                "accept": "application/json",
                "content-type": "application/json",
                "api-key": cfg["brevo_api_key"],
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            corps_resp = resp.read().decode("utf-8", errors="replace")
        detail_canal = f"API HTTPS Brevo ({corps_resp})"

    # Canal 2 : Gmail / SMTP TLS avec Mot de passe d'application 16 lettres
    else:
        msg = EmailMessage()
        msg["Subject"] = sujet
        msg["From"] = f"{cfg['from_name']} <{cfg['user']}>"
        msg["To"] = destinataire
        msg.set_content(corps_propre)

        contexte_ssl = ssl.create_default_context()
        if cfg["port"] == 465:
            with smtplib.SMTP_SSL(
                cfg["host"], cfg["port"], context=contexte_ssl, timeout=20
            ) as serveur:
                serveur.login(cfg["user"], cfg["password"])
                serveur.send_message(msg)
        else:
            with smtplib.SMTP(cfg["host"], cfg["port"], timeout=20) as serveur:
                serveur.ehlo()
                serveur.starttls(context=contexte_ssl)
                serveur.ehlo()
                serveur.login(cfg["user"], cfg["password"])
                serveur.send_message(msg)
        detail_canal = f"{cfg['host']}:{cfg['port']} depuis {cfg['user']}"

    database.mettre_a_jour_statut_et_brouillon(
        prospect_id=int(prospect_id),
        nouveau_statut="VALIDE_HUMAIN",
        brouillon_edite=brouillon_valide,
        decision_humaine="VALIDE_ET_ENVOYE_MCP",
        db_path=db_path,
    )
    database.enregistrer_trace_audit(
        action="ENVOI_REEL_MCP_SUCCES",
        outils_mcp=f"envoyer_email_prospect_valide(prospect_id={int(prospect_id)})",
        details=f"E-mail envoyé à {destinataire} via {detail_canal} | Objet: {sujet}",
        prospect_id=int(prospect_id),
        db_path=db_path,
    )

    return json.dumps(
        {
            "envoye": True,
            "code": "ENVOYE_MCP",
            "canal": cfg["canal"],
            "sujet": sujet,
            "corps_propre": corps_propre,
            "message": (
                f"E-mail réellement envoyé via le serveur MCP à {destinataire} "
                f"(expéditeur : {cfg['user']}) !"
            ),
        },
        ensure_ascii=False,
    )


@mcp_pme.tool()
def etat_pipeline_crm() -> str:
    """Retourne un résumé statistique du pipeline CRM et du moteur de base de données actif."""
    db_path = ACTIVE_DB_PATH.get()
    prospects = database.lister_prospects(db_path=db_path)
    infos_bdd = database.infos_moteur_bdd(db_path=db_path)
    compteurs = {statut: 0 for statut in database.STATUTS_VALIDES}
    for p in prospects:
        st_code = p.get("statut", "A_TRAITER")
        compteurs[st_code] = compteurs.get(st_code, 0) + 1
    return json.dumps(
        {
            "moteur_bdd": infos_bdd,
            "total_prospects": len(prospects),
            "repartition_statuts": compteurs,
        },
        ensure_ascii=False,
    )


# ============================================================================
# RESSOURCES & PROMPTS MCP (@mcp_pme.resource / @mcp_pme.prompt)
# ============================================================================


@mcp_pme.resource("pme://catalogue/offres")
def ressource_catalogue_offres() -> str:
    """Expose l'intégralité du catalogue d'offres PME comme ressource documentaire MCP."""
    db_path = ACTIVE_DB_PATH.get()
    return json.dumps(database.lister_offres(db_path=db_path), ensure_ascii=False, indent=2)


@mcp_pme.resource("pme://conformite/regles-rgpd-ai-act")
def ressource_politique_conformite() -> str:
    """Expose les garde-fous techniques RGPD et AI Act appliqués par le serveur MCP."""
    return json.dumps(
        {
            "classification_ai_act": "Risque limité — Article 50 (Obligation de transparence)",
            "gouvernance": "Human-in-the-Loop obligatoire avant appel de envoyer_email_prospect_valide",
            "minimisation_rgpd": "Exclusion du champ email dans lire_fiche_prospect + store=False côté LLM",
            "hebergement_bdd": database.infos_moteur_bdd(ACTIVE_DB_PATH.get()),
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp_pme.prompt()
def prompt_prospection_sourcee(prospect_id: int) -> str:
    """Gabarit de prompt MCP standardisé pour générer un brouillon B2B sans hallucination."""
    return (
        f"Utilise obligatoirement les outils MCP `lire_fiche_prospect(prospect_id={prospect_id})` "
        "puis `consulter_offre_pme(secteur=...)` afin de rédiger un brouillon d'e-mail B2B "
        "de 3 à 4 phrases sobres, sans aucun fait inventé, terminé par les 2 sources vérifiables."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Serveur MCP officiel — Prospection B2B PME")
    parser.add_argument(
        "--http",
        action="store_true",
        help="Démarre le serveur MCP en mode réseau Streamable HTTP (/mcp) au lieu de stdio.",
    )
    args = parser.parse_args()
    if args.http:
        mcp_pme.run(transport="streamable-http")
    else:
        mcp_pme.run(transport="stdio")


if __name__ == "__main__":
    main()
