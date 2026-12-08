"""
Interface Web Cloud & Locale (Streamlit v2) — Agent IA de Prospection B2B via MCP & PostgreSQL.

Nouveautés v2 :
1. Portail d'authentification RGPD (`APP_PASSWORD`) protégeant l'accès en ligne aux prospects.
2. Connexion en direct à PostgreSQL Cloud (Supabase UE `eu-west-1` avec RLS activé).
3. Orchestration complète par protocole **MCP (Model Context Protocol)** : découverte dynamique
   des outils MCP par l'agent Gemini et expédition réelle automatique par l'outil MCP
   `envoyer_email_prospect_valide` (Gmail TLS / Mot de passe d'application) dès validation humaine.
4. Inspecteur MCP en direct dans l'Onglet 3 (Tools, Resources, Prompts et journaux Cloud).
"""

from __future__ import annotations

import hmac
import os
from pathlib import Path

from dotenv import load_dotenv, set_key
import streamlit as st

import agent
import database

BASE_DIR = Path(__file__).resolve().parent
CHEMIN_GOLDEN_SET = BASE_DIR / "data" / "golden_set_prospects.csv"
CHEMIN_NOUVEAUX_CSV = BASE_DIR / "data" / "nouveaux_prospects_b2b.csv"
CHEMIN_ENV = BASE_DIR / ".env"

LIBELLES_STATUTS = {
    "A_TRAITER": ("À traiter", "#E2E8F0", "#0F172A", "#475569"),
    "EN_ATTENTE_CONTROLE": ("En attente de contrôle humain", "#FEF3C7", "#78350F", "#D97706"),
    "VALIDE_HUMAIN": ("Validé par humain (prêt)", "#DCFCE7", "#14532D", "#15803D"),
    "VALIDE_ET_ENVOYE_MCP": ("Validé & envoyé par MCP", "#D1FAE5", "#064E3B", "#059669"),
    "VALIDE_ET_ENVOYE_SMTP": ("Validé & envoyé par MCP", "#D1FAE5", "#064E3B", "#059669"),
    "REJETE": ("Rejeté par humain", "#FEE2E2", "#7F1D1D", "#B91C1C"),
}


def synchroniser_secrets_cloud() -> None:
    """Charge `.env` en local ou injecte `st.secrets` dans `os.environ` sur Streamlit Cloud."""
    if CHEMIN_ENV.exists():
        load_dotenv(dotenv_path=CHEMIN_ENV, override=False)
    try:
        for cle, valeur in st.secrets.items():
            if isinstance(valeur, (str, int, float, bool)):
                os.environ.setdefault(str(cle), str(valeur))
    except Exception:
        pass


def injecter_styles_accessibles() -> None:
    """Applique une feuille de style à haut contraste et renforce le focus clavier."""
    st.markdown(
        """
        <style>
        button:focus-visible,
        a:focus-visible,
        input:focus-visible,
        textarea:focus-visible,
        [role="tab"]:focus-visible {
            outline: 3px solid #1D4ED8 !important;
            outline-offset: 2px !important;
            box-shadow: 0 0 0 4px rgba(29, 78, 216, 0.25) !important;
        }

        .banniere-hitl {
            background-color: #EFF6FF;
            color: #0F172A;
            border: 1px solid #93C5FD;
            border-left: 6px solid #1D4ED8;
            border-radius: 8px;
            padding: 0.85rem 1.1rem;
            margin-bottom: 0.75rem;
            font-size: 0.96rem;
            line-height: 1.48;
        }

        .barre-architecture {
            background-color: #ECFDF5;
            color: #064E3B;
            border: 1px solid #6EE7B7;
            border-left: 6px solid #059669;
            border-radius: 8px;
            padding: 0.75rem 1.1rem;
            margin-bottom: 1rem;
            font-size: 0.92rem;
            line-height: 1.5;
        }

        .banniere-demo {
            background-color: #FFFBEB;
            color: #451A03;
            border: 1px solid #FCD34D;
            border-left: 6px solid #B45309;
            border-radius: 8px;
            padding: 0.8rem 1.1rem;
            margin-bottom: 1rem;
            font-size: 0.94rem;
            line-height: 1.45;
        }

        .banniere-hitl code,
        .banniere-demo code,
        .barre-architecture code {
            background-color: rgba(15, 23, 42, 0.1);
            color: #0F172A;
            padding: 0.1rem 0.35rem;
            border-radius: 4px;
            font-weight: 600;
        }

        .badge-statut {
            display: inline-block;
            padding: 0.28rem 0.7rem;
            border-radius: 999px;
            font-weight: 700;
            font-size: 0.85rem;
            border: 1.5px solid;
        }

        .encadre-sources {
            background-color: #F8FAFC;
            color: #0F172A;
            border: 1px solid #CBD5E1;
            border-left: 5px solid #0F766E;
            border-radius: 6px;
            padding: 0.8rem 1rem;
            margin-top: 0.5rem;
            margin-bottom: 0.85rem;
            font-size: 0.92rem;
            line-height: 1.5;
            white-space: pre-wrap;
        }

        .encadre-expedition {
            background-color: #F0FDF4;
            color: #14532D;
            border: 1px solid #86EFAC;
            border-left: 5px solid #16A34A;
            border-radius: 6px;
            padding: 0.8rem 1rem;
            margin-top: 0.75rem;
            margin-bottom: 0.65rem;
            font-size: 0.92rem;
            line-height: 1.45;
        }

        .note-audit {
            background-color: #F1F5F9;
            color: #0F172A;
            border-left: 4px solid #334155;
            padding: 0.7rem 0.95rem;
            border-radius: 6px;
            margin-bottom: 0.8rem;
            font-size: 0.9rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def verifier_acces_securise() -> bool:
    """
    Portail de contrôle d'accès RGPD pour déploiement sur serveur en ligne :
    bloque la lecture des prospects tant que `APP_PASSWORD` n'a pas été saisi.
    """
    mdp_attendu = (os.getenv("APP_PASSWORD") or "").strip()
    if not mdp_attendu or mdp_attendu == "votre_mot_de_passe_acces_site":
        return True

    if st.session_state.get("authentifie_rgpd", False):
        return True

    col_g, col_centre, col_d = st.columns([1, 1.5, 1])
    with col_centre:
        with st.container(border=True):
            st.subheader("🔒 Accès sécurisé — Poste Directeur Commercial")
            st.write(
                "Ce serveur étant accessible en ligne, l'accès aux données B2B et au serveur MCP "
                "est protégé par authentification conformément à l'**Article 32 du RGPD**."
            )
            with st.form("form_connexion_rgpd"):
                saisie = st.text_input(
                    "Mot de passe d'accès",
                    type="password",
                    placeholder="Saisissez le code d'accès...",
                )
                valider = st.form_submit_button(
                    "Accéder à l'application",
                    type="primary",
                    width="stretch",
                )
                if valider:
                    if hmac.compare_digest(saisie.strip(), mdp_attendu):
                        st.session_state["authentifie_rgpd"] = True
                        st.rerun()
                    else:
                        st.error("Mot de passe incorrect.")
    return False


def badge_html(statut: str, decision_humaine: str | None = None) -> str:
    """Génère un badge HTML accessible à contraste élevé (> 7:1)."""
    cle = (
        decision_humaine
        if statut == "VALIDE_HUMAIN" and decision_humaine in LIBELLES_STATUTS
        else statut
    )
    libelle, fond, texte, bordure = LIBELLES_STATUTS.get(
        cle, (statut, "#E2E8F0", "#0F172A", "#475569")
    )
    return (
        f'<span class="badge-statut" '
        f'style="background-color:{fond}; color:{texte}; border-color:{bordure};">'
        f"{libelle}</span>"
    )


def afficher_barre_laterale() -> None:
    """Affiche le contrôle de mandat B2B obligatoire, l'import CSV et l'état d'envoi MCP."""
    with st.sidebar:
        if (os.getenv("APP_PASSWORD") or "").strip() and st.session_state.get("authentifie_rgpd"):
            if st.button("🔒 Verrouiller la session", width="stretch"):
                st.session_state["authentifie_rgpd"] = False
                st.rerun()
            st.divider()

        st.header("Importation B2B & Mandat")
        st.caption(
            "Conformément au principe de licéité (intérêt légitime B2B, RGPD Art. 6.1.f), "
            "l'importation de contacts est verrouillée tant que votre mandat n'est pas certifié."
        )

        mandat_certifie = st.checkbox(
            "Je certifie disposer d'un mandat légitime pour traiter ces données professionnelles B2B",
            key="chk_mandat_legitime_b2b",
        )

        if not mandat_certifie:
            st.info(
                "Cochez la déclaration ci-dessus pour déverrouiller l'importation CSV."
            )

        if CHEMIN_NOUVEAUX_CSV.exists():
            st.download_button(
                label="📥 Télécharger un CSV de test (6 prospects)",
                data=CHEMIN_NOUVEAUX_CSV.read_bytes(),
                file_name="nouveaux_prospects_b2b.csv",
                mime="text/csv",
                width="stretch",
                help="Télécharge un fichier CSV prêt à être glissé-déposé dans la zone d'import ci-dessous.",
            )

        fichier_televerse = st.file_uploader(
            "Sélectionner un fichier CSV de prospects",
            type=["csv"],
            disabled=not mandat_certifie,
            help=(
                "Colonnes attendues : nom, poste, entreprise, secteur, email, "
                "actualite_source, url_source"
            ),
        )

        if st.button(
            "Importer le fichier CSV sélectionné",
            type="primary",
            disabled=(not mandat_certifie) or (fichier_televerse is None),
            width="stretch",
        ):
            try:
                bilan = database.importer_prospects_csv(fichier_televerse)
                st.session_state["message_import"] = (
                    f"Import réussi : {bilan['ajoutes']} prospect(s) ajouté(s), "
                    f"{bilan['ignores_doublons']} doublon(s) ignoré(s)."
                )
                if bilan["erreurs"]:
                    st.session_state["erreurs_import"] = bilan["erreurs"]
                else:
                    st.session_state.pop("erreurs_import", None)
                st.rerun()
            except Exception as exc:
                st.error(f"Erreur d'importation CSV : {exc}")

        st.divider()
        st.subheader("Jeu d'essai universitaire")
        st.caption(
            "Charge les 8 prospects fictifs de `data/golden_set_prospects.csv` dans PostgreSQL."
        )
        if st.button(
            "Importer golden_set_prospects.csv",
            disabled=not mandat_certifie,
            width="stretch",
        ):
            try:
                bilan = database.importer_prospects_csv(CHEMIN_GOLDEN_SET)
                st.session_state["message_import"] = (
                    f"Jeu Golden Set chargé : {bilan['ajoutes']} prospect(s) ajouté(s), "
                    f"{bilan['ignores_doublons']} déjà présent(s)."
                )
                st.session_state.pop("erreurs_import", None)
                st.rerun()
            except Exception as exc:
                st.error(f"Impossible de charger le Golden Set : {exc}")

        if "message_import" in st.session_state:
            st.success(st.session_state["message_import"])
        if "erreurs_import" in st.session_state:
            for err in st.session_state["erreurs_import"]:
                st.warning(err)

        st.divider()
        cfg_smtp = agent.recuperer_configuration_smtp()
        st.subheader("Outil MCP d'expédition")
        if cfg_smtp["actif"]:
            st.success(
                f"Envoi direct MCP actif : `{cfg_smtp['user']}` ({cfg_smtp['canal']}). "
                "Cliquer sur « Valider et envoyer (MCP) » expédie réellement le mail en 1 seconde."
            )
        else:
            st.caption(
                "Aucun compte expéditeur configuré — ouverture pré-remplie en 1 clic active."
            )

        if CHEMIN_ENV.exists():
            with st.expander("Modifier l'expéditeur Gmail (.env local)"):
                with st.form("form_config_smtp"):
                    s_host = st.text_input("Serveur SMTP", value=cfg_smtp["host"])
                    s_port = st.number_input(
                        "Port TLS",
                        min_value=1,
                        max_value=65535,
                        value=int(cfg_smtp["port"]),
                        step=1,
                    )
                    s_user = st.text_input("Adresse Gmail", value=cfg_smtp["user"])
                    s_pass = st.text_input(
                        "Mot de passe d'application (16 lettres)",
                        value=cfg_smtp["password"],
                        type="password",
                    )
                    s_name = st.text_input("Nom affiché", value=cfg_smtp["from_name"])
                    if st.form_submit_button("Mettre à jour .env", width="stretch"):
                        set_key(str(CHEMIN_ENV), "SMTP_HOST", s_host.strip())
                        set_key(str(CHEMIN_ENV), "SMTP_PORT", str(int(s_port)))
                        set_key(str(CHEMIN_ENV), "SMTP_USER", s_user.strip())
                        set_key(str(CHEMIN_ENV), "SMTP_PASSWORD", s_pass.replace(" ", "").strip())
                        set_key(str(CHEMIN_ENV), "SMTP_FROM_NAME", s_name.strip())
                        os.environ["SMTP_HOST"] = s_host.strip()
                        os.environ["SMTP_PORT"] = str(int(s_port))
                        os.environ["SMTP_USER"] = s_user.strip()
                        os.environ["SMTP_PASSWORD"] = s_pass.replace(" ", "").strip()
                        os.environ["SMTP_FROM_NAME"] = s_name.strip()
                        st.success("Configuration mise à jour.")
                        st.rerun()


def afficher_onglet_prospection() -> None:
    """Onglet 1 : Cartes prospects, appels MCP Gemini et envoi réel après validation humaine."""
    tous_les_prospects = database.lister_prospects()
    envoi_mcp_actif = agent.smtp_est_configure()

    nb_total = len(tous_les_prospects)
    nb_a_traiter = sum(1 for p in tous_les_prospects if p["statut"] == "A_TRAITER")
    nb_attente = sum(1 for p in tous_les_prospects if p["statut"] == "EN_ATTENTE_CONTROLE")
    nb_valides = sum(1 for p in tous_les_prospects if p["statut"] == "VALIDE_HUMAIN")
    nb_rejetes = sum(1 for p in tous_les_prospects if p["statut"] == "REJETE")

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Total prospects", nb_total)
    m2.metric("À traiter", nb_a_traiter)
    m3.metric("À contrôler", nb_attente)
    m4.metric("Validés / Envoyés", nb_valides)
    m5.metric("Rejetés", nb_rejetes)

    compteur_form = st.session_state.get("compteur_form_ajout", 0)
    with st.expander(
        "➕ Ajouter un prospect manuellement (ou tester un vrai envoi d'e-mail sur votre adresse)",
        expanded=(nb_total == 0),
    ):
        with st.form(f"form_ajout_manuel_{compteur_form}", clear_on_submit=False):
            c_nom, c_ent, c_mail = st.columns(3)
            with c_nom:
                p_nom = st.text_input("Nom et prénom *", placeholder="Ex. : Wael Martin")
            with c_ent:
                p_ent = st.text_input("Entreprise *", placeholder="Ex. : Alpha Conseil")
            with c_mail:
                p_mail = st.text_input(
                    "Adresse e-mail réelle *",
                    placeholder="Ex. : votre.adresse@gmail.com",
                )

            c_poste, c_sec = st.columns(2)
            with c_poste:
                p_poste = st.text_input(
                    "Poste occupé (optionnel)",
                    placeholder="Ex. : Directeur Commercial",
                )
            with c_sec:
                p_sec = st.text_input("Secteur d'activité", value="Conseil IT & Logiciel")

            c_actu, c_url = st.columns([2, 1])
            with c_actu:
                p_actu = st.text_input(
                    "Actualité récente vérifiable (laisser vide si aucune)",
                    value="Déploiement d'une nouvelle feuille de route numérique et cloud en 2026.",
                )
            with c_url:
                p_url = st.text_input(
                    "URL de la source (optionnel)",
                    placeholder="https://site-entreprise.fr",
                )

            mandat_unitaire = st.checkbox(
                "Je certifie disposer d'un mandat légitime B2B pour traiter ce contact professionnel",
                value=True,
            )

            if st.form_submit_button(
                "Enregistrer ce prospect dans PostgreSQL (en tête de liste)",
                type="primary",
                width="stretch",
            ):
                if not mandat_unitaire:
                    st.error("Veuillez cocher la certification de mandat légitime B2B.")
                else:
                    try:
                        nouveau_pid = database.ajouter_prospect_manuel(
                            nom=p_nom,
                            poste=p_poste,
                            entreprise=p_ent,
                            secteur=p_sec,
                            email=p_mail,
                            actualite_source=p_actu,
                            url_source=p_url,
                        )
                        st.session_state["id_prospect_recent"] = nouveau_pid
                        st.session_state["msg_prospect_recent"] = (
                            f"Prospect « {p_nom.strip()} » ({p_mail.strip().lower()}) enregistré "
                            "dans PostgreSQL et placé tout en haut de la liste !"
                        )
                        st.session_state["compteur_form_ajout"] = compteur_form + 1
                        st.rerun()
                    except Exception as err_ajout:
                        st.error(f"Impossible d'ajouter ce prospect : {err_ajout}")

    if "msg_prospect_recent" in st.session_state:
        st.success(st.session_state["msg_prospect_recent"])

    options_filtre = {
        "TOUS": "Tous les statuts",
        "A_TRAITER": "À traiter",
        "EN_ATTENTE_CONTROLE": "En attente de contrôle humain",
        "VALIDE_HUMAIN": "Validés / Envoyés",
        "REJETE": "Rejetés",
    }
    choix_statut = st.selectbox(
        "Filtrer la liste par statut de traitement",
        options=list(options_filtre.keys()),
        format_func=lambda code: options_filtre[code],
    )

    prospects_affiches = (
        list(tous_les_prospects)
        if choix_statut == "TOUS"
        else [p for p in tous_les_prospects if p["statut"] == choix_statut]
    )

    id_recent = st.session_state.get("id_prospect_recent")
    if id_recent is not None:
        prospects_affiches.sort(key=lambda p: (0 if p["id"] == id_recent else 1, p["id"]))

    if not prospects_affiches:
        st.info(
            "Aucun prospect à afficher pour ce filtre. Importez le jeu d'essai depuis la barre "
            "latérale ou ajoutez un contact via le panneau ci-dessus."
        )
        return

    for prospect in prospects_affiches:
        pid = prospect["id"]
        gen_id = prospect.get("generation_id") or 0
        a_brouillon = bool(prospect.get("brouillon_genere"))

        with st.container(border=True):
            col_infos, col_statut = st.columns([3, 1])
            with col_infos:
                st.subheader(f"{prospect['nom']} — {prospect['poste']}")
                st.markdown(
                    f"**Entreprise :** {prospect['entreprise']} &nbsp;|&nbsp; "
                    f"**Secteur :** `{prospect['secteur']}` &nbsp;|&nbsp; "
                    f"**Contact :** `{prospect['email']}`"
                )
            with col_statut:
                st.markdown(
                    f"<div style='text-align:right; margin-top:0.4rem;'>"
                    f"{badge_html(prospect['statut'], prospect.get('decision_humaine'))}</div>",
                    unsafe_allow_html=True,
                )

            st.markdown(f"**Actualité déclarée :** {prospect['actualite_source']}")

            col_lien, col_agent = st.columns(2)
            with col_lien:
                st.link_button(
                    "Vérifier la source externe",
                    url=prospect["url_source"],
                    width="stretch",
                )
            with col_agent:
                libelle_btn_ia = (
                    "Regénérer le brouillon IA (via MCP)"
                    if a_brouillon
                    else "Lancer l'agent IA (via MCP)"
                )
                if st.button(
                    libelle_btn_ia,
                    key=f"btn_lancer_ia_{pid}",
                    type="secondary" if a_brouillon else "primary",
                    width="stretch",
                ):
                    with st.spinner("Session MCP ouverte : appel des Tools PostgreSQL et rédaction Gemini..."):
                        try:
                            agent.generer_brouillon_prospect(pid)
                            st.session_state.pop(f"retour_envoi_{pid}", None)
                            st.toast(
                                f"Brouillon généré via MCP pour {prospect['nom']} — en attente de validation."
                            )
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Erreur Agent / MCP : {exc}")

            if a_brouillon:
                st.divider()
                cle_zone_texte = f"zone_brouillon_{pid}_{gen_id}"
                texte_edite = st.text_area(
                    f"Brouillon d'e-mail pour {prospect['nom']} (modifiable directement avant validation)",
                    value=prospect["brouillon_genere"],
                    height=220,
                    key=cle_zone_texte,
                )

                sources_txt = prospect.get("sources_citees") or "Sources non renseignées"
                st.markdown(
                    f'<div class="encadre-sources">'
                    f"<strong>Sources vérifiées via les Tools MCP (anti-hallucination) :</strong>\n"
                    f"{sources_txt}</div>",
                    unsafe_allow_html=True,
                )

                libelle_validation = (
                    "Contrôle humain : Valider et envoyer l'e-mail (MCP)"
                    if envoi_mcp_actif
                    else "Contrôle humain : Valider l'envoi"
                )

                b_valider, b_rejeter, b_purger = st.columns([1.6, 0.7, 1.2])
                with b_valider:
                    if st.button(
                        libelle_validation,
                        key=f"btn_valider_{pid}",
                        type="primary",
                        width="stretch",
                        wrap=True,
                    ):
                        with st.spinner("Validation humaine enregistrée — exécution de l'outil MCP d'expédition..."):
                            try:
                                bilan_envoi = agent.envoyer_email_apres_validation_humaine(
                                    prospect_id=pid,
                                    destinataire=prospect["email"],
                                    entreprise=prospect["entreprise"],
                                    brouillon_valide=texte_edite,
                                )
                                st.session_state[f"retour_envoi_{pid}"] = bilan_envoi
                                st.toast(bilan_envoi["message"])
                                st.rerun()
                            except Exception as err_env:
                                st.session_state[f"retour_envoi_{pid}"] = {
                                    "envoye": False,
                                    "code": "ERREUR_ENVOI_MCP",
                                    "message": (
                                        f"Validation enregistrée, mais erreur lors de l'envoi MCP : {err_env}"
                                    ),
                                }
                                st.rerun()

                with b_rejeter:
                    if st.button(
                        "Rejeter",
                        key=f"btn_rejeter_{pid}",
                        type="secondary",
                        width="stretch",
                        wrap=True,
                    ):
                        database.mettre_a_jour_statut_et_brouillon(
                            prospect_id=pid,
                            nouveau_statut="REJETE",
                            brouillon_edite=texte_edite,
                            decision_humaine="REJETE",
                        )
                        st.session_state.pop(f"retour_envoi_{pid}", None)
                        st.toast(f"Brouillon rejeté pour {prospect['nom']}.")
                        st.rerun()

                with b_purger:
                    if st.button(
                        "Purger ce contact (RGPD)",
                        key=f"btn_purger_carte_{pid}",
                        type="secondary",
                        width="stretch",
                        wrap=True,
                    ):
                        database.purger_prospect(pid)
                        st.session_state.pop(f"retour_envoi_{pid}", None)
                        st.toast(f"Contact {prospect['nom']} et ses brouillons purgés de PostgreSQL.")
                        st.rerun()

                if prospect["statut"] == "VALIDE_HUMAIN":
                    retour_envoi = st.session_state.get(f"retour_envoi_{pid}")
                    if retour_envoi:
                        if retour_envoi.get("envoye"):
                            st.success(retour_envoi["message"])
                        elif retour_envoi.get("code") == "ERREUR_ENVOI_MCP":
                            st.error(retour_envoi["message"])
                        else:
                            st.info(retour_envoi["message"])
                    elif prospect.get("decision_humaine") == "VALIDE_ET_ENVOYE_MCP":
                        st.success(
                            f"E-mail déjà expédié avec succès via le serveur MCP à `{prospect['email']}`."
                        )

                    sujet_nettoye, corps_nettoye = agent.preparer_email_propre(
                        texte_edite, prospect["entreprise"]
                    )
                    with st.expander("Voir le courriel final nettoyé par le serveur MCP (sans notes internes)"):
                        st.markdown(f"**Destinataire :** `{prospect['email']}`  \n**Objet :** {sujet_nettoye}")
                        st.code(corps_nettoye, language="text")
            else:
                if st.button(
                    "Purger ce contact (RGPD)",
                    key=f"btn_purger_initial_{pid}",
                    type="tertiary",
                ):
                    database.purger_prospect(pid)
                    st.toast(f"Contact {prospect['nom']} supprimé définitivement.")
                    st.rerun()


def afficher_onglet_connaissances() -> None:
    """Onglet 2 : Offres commerciales stockées dans PostgreSQL et exposées en Resource MCP."""
    st.subheader("Catalogue des offres PME (Table PostgreSQL & Resource MCP `pme://catalogue/offres`)")
    st.write(
        "L'outil MCP `consulter_offre_pme(secteur)` et la ressource MCP `pme://catalogue/offres` "
        "lisent directement cette table en ligne pour ancrer chaque proposition commerciale."
    )

    offres = database.lister_offres()
    for offre in offres:
        with st.container(border=True):
            c_texte, c_action = st.columns([4, 1])
            with c_texte:
                st.markdown(
                    f"**[{offre['secteur_cible']}] {offre['nom_offre']}**  \n"
                    f"{offre['argumentaire']}  \n"
                    f"📄 *Document interne :* `{offre['document_source']}`"
                )
            with c_action:
                if st.button(
                    "Supprimer",
                    key=f"btn_suppr_offre_{offre['id']}",
                    type="secondary",
                    width="stretch",
                ):
                    database.supprimer_offre(offre["id"])
                    st.toast(f"Offre « {offre['nom_offre']} » supprimée.")
                    st.rerun()

    st.divider()
    st.subheader("Ajouter une nouvelle offre interne référencée")
    with st.form("formulaire_ajout_offre", clear_on_submit=True):
        col_s, col_n = st.columns(2)
        with col_s:
            secteur_cible = st.text_input("Secteur cible", placeholder="Ex. : Santé & Médico-social")
        with col_n:
            nom_offre = st.text_input("Nom de l'offre", placeholder="Ex. : Conformité HDS & Cloud")
        argumentaire = st.text_area("Argumentaire factuel autorisé", height=100)
        document_source = st.text_input(
            "Référence exacte du document interne",
            placeholder="Ex. : Catalogue_Offres_2026.pdf - p.18",
        )
        if st.form_submit_button("Enregistrer l'offre dans PostgreSQL", type="primary"):
            try:
                database.ajouter_offre(secteur_cible, nom_offre, argumentaire, document_source)
                st.success(f"L'offre « {nom_offre} » a été ajoutée dans la base Cloud.")
                st.rerun()
            except ValueError as err:
                st.error(str(err))


def afficher_onglet_conformite() -> None:
    """Onglet 3 : Inspecteur MCP en direct, Journaux Cloud PostgreSQL, Portabilité et Purge."""
    st.subheader("1. Inspecteur du Serveur MCP en direct (`mcp.Client` handshake)")
    etat_mcp = agent.inspecter_serveur_mcp()
    st.markdown(
        f"**Serveur :** `{etat_mcp['serveur_nom']}` (`v{etat_mcp['serveur_version']}`) &nbsp;|&nbsp; "
        f"**Protocole :** `{etat_mcp['protocole']}` &nbsp;|&nbsp; "
        f"**Transport :** `{etat_mcp['mode_transport']}`"
    )

    col_tools, col_res = st.columns(2)
    with col_tools:
        with st.expander(f"🛠️ Tools MCP exposés ({len(etat_mcp['outils'])})", expanded=True):
            for outil in etat_mcp["outils"]:
                st.markdown(f"- **`{outil['name']}`** : {outil['description']}")
    with col_res:
        with st.expander(
            f"📚 Resources ({len(etat_mcp['ressources'])}) & Prompts ({len(etat_mcp['prompts'])}) MCP",
            expanded=True,
        ):
            for res in etat_mcp["ressources"]:
                st.markdown(f"- **Resource** `{res['uri']}` : {res['description']}")
            for prm in etat_mcp["prompts"]:
                st.markdown(f"- **Prompt** `{prm['name']}` : {prm['description']}")

    st.divider()
    st.subheader("2. Portabilité des données CRM (RGPD Art. 20)")
    donnees_json = database.exporter_crm_json()
    donnees_csv = database.exporter_crm_csv()

    col_json, col_csv = st.columns(2)
    with col_json:
        st.download_button(
            label="Exporter le CRM Cloud (JSON)",
            data=donnees_json.encode("utf-8"),
            file_name="export_crm_prospection_v2.json",
            mime="application/json",
            type="primary",
            width="stretch",
        )
    with col_csv:
        st.download_button(
            label="Exporter le CRM Cloud (CSV)",
            data=donnees_csv.encode("utf-8-sig"),
            file_name="export_crm_prospection_v2.csv",
            mime="text/csv",
            width="stretch",
        )

    st.divider()
    st.subheader("3. Journal d'audit MCP persisté en base (`journal_audit_mcp`)")
    st.markdown(
        '<div class="note-audit">'
        "<strong>Persistance Cloud & Gouvernance :</strong> Contrairement à un simple fichier "
        "local éphémère, chaque appel d'outil MCP et chaque expédition validée par un humain "
        "sont enregistrés dans la table sécurisée <code>journal_audit_mcp</code> (RLS activé), "
        "uniquement pour l'audit anti-hallucination (jamais pour l'entraînement de modèles)."
        "</div>",
        unsafe_allow_html=True,
    )
    nb_entrees = st.slider("Nombre d'entrées d'audit à afficher", 5, 100, 25, 5)
    st.code(agent.lire_derniers_logs(nb_entrees=nb_entrees), language="text")

    st.divider()
    st.subheader("4. Droit à l'effacement & Purge globale du CRM (RGPD Art. 17)")
    confirmation_purge = st.checkbox(
        "Je confirme demander la suppression définitive et irréversible de tous les prospects en base",
        key="chk_confirmation_purge_globale",
    )
    if st.button(
        "Purger toute la base de prospects (RGPD)",
        type="primary",
        disabled=not confirmation_purge,
    ):
        nb_supprimes = database.purger_tous_prospects()
        st.success(f"Purge RGPD effectuée : {nb_supprimes} prospect(s) et leurs brouillons effacés.")
        st.rerun()


def main() -> None:
    st.set_page_config(
        page_title="Agent IA Prospection B2B v2 — MCP & Cloud UE",
        page_icon="📋",
        layout="wide",
    )
    synchroniser_secrets_cloud()
    injecter_styles_accessibles()

    st.title("Agent IA de Prospection Commerciale B2B v2 — MCP & Cloud UE")

    if not verifier_acces_securise():
        return

    database.init_db()
    infos_bdd = database.infos_moteur_bdd()
    cfg_envoi = agent.recuperer_configuration_smtp()

    st.markdown(
        '<div class="banniere-hitl" role="region" aria-label="Garantie contrôle humain">'
        "<strong>Garantie Contrôle Humain (AI Act — Human-in-the-Loop) :</strong> "
        "Lors de la rédaction, l'agent Gemini n'a accès qu'aux outils MCP de lecture "
        "(<code>lire_fiche_prospect</code> et <code>consulter_offre_pme</code>). "
        "L'outil MCP d'expédition réelle (<code>envoyer_email_prospect_valide</code>) est "
        "verrouillé en base et ne s'exécute qu'après votre clic sur <em>« Valider et envoyer »</em>."
        "</div>",
        unsafe_allow_html=True,
    )

    etat_ia = (
        "Mode Démo MCP sans clé Gemini"
        if agent.est_mode_demo()
        else "Google Gemini actif (<code>store=False</code>)"
    )
    etat_mail = (
        f"Envoi direct Gmail TLS actif (<code>{cfg_envoi['user']}</code>)"
        if cfg_envoi["actif"]
        else "Envoi direct non configuré"
    )
    st.markdown(
        f'<div class="barre-architecture" role="status">'
        f"<strong>Architecture v2 connectée :</strong> "
        f"🔌 <strong>MCP :</strong> <code>pme-prospection-b2b-mcp v2.0.0</code> &nbsp;|&nbsp; "
        f"🗄️ <strong>BDD :</strong> <code>{infos_bdd['moteur']} — {infos_bdd['region']}</code> (RLS actif) &nbsp;|&nbsp; "
        f"🤖 <strong>IA :</strong> {etat_ia} &nbsp;|&nbsp; "
        f"✉️ <strong>Mail :</strong> {etat_mail}"
        f"</div>",
        unsafe_allow_html=True,
    )

    afficher_barre_laterale()

    onglet_1, onglet_2, onglet_3 = st.tabs(
        [
            "1. Prospection & Contrôle humain (MCP)",
            "2. Base de connaissances PME",
            "3. Architecture MCP, Logs Cloud & RGPD",
        ]
    )
    with onglet_1:
        afficher_onglet_prospection()
    with onglet_2:
        afficher_onglet_connaissances()
    with onglet_3:
        afficher_onglet_conformite()


if __name__ == "__main__":
    main()
