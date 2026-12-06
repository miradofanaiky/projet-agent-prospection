"""
Interface Web locale accessible (Streamlit) — Agent IA de Prospection B2B PME.

Conçue pour un directeur commercial (front office) selon trois principes directeurs :
1. Contrôle humain systématique (Human-in-the-Loop) : aucun envoi automatique par l'IA ;
   l'expédition (SMTP direct ou ouverture pré-remplie dans la messagerie) n'est possible
   qu'après relecture et clic explicite du responsable commercial sur « Valider l'envoi ».
2. Faible friction ergonomique : revue, édition et décision en ligne sans pop-ups répétitifs.
3. Accessibilité numérique : haut contraste (WCAG AA/AAA), navigation clavier visible (`:focus-visible`),
   libellés explicites en français simple et double codage (texte + symbole) des statuts.
"""

from __future__ import annotations

from pathlib import Path

from dotenv import set_key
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
    "VALIDE_HUMAIN": ("Validé par humain (prêt à envoyer)", "#DCFCE7", "#14532D", "#15803D"),
    "VALIDE_ET_ENVOYE_SMTP": ("Validé & envoyé par SMTP", "#D1FAE5", "#064E3B", "#059669"),
    "REJETE": ("Rejeté par humain", "#FEE2E2", "#7F1D1D", "#B91C1C"),
}


def injecter_styles_accessibles() -> None:
    """Applique une feuille de style à haut contraste et renforce le focus clavier."""
    st.markdown(
        """
        <style>
        /* Visibilité renforcée lors de la navigation au clavier (Tab / Shift+Tab) */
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
            padding: 0.9rem 1.1rem;
            margin-bottom: 0.9rem;
            font-size: 0.98rem;
            line-height: 1.5;
        }

        .banniere-demo {
            background-color: #FFFBEB;
            color: #451A03;
            border: 1px solid #FCD34D;
            border-left: 6px solid #B45309;
            border-radius: 8px;
            padding: 0.85rem 1.1rem;
            margin-bottom: 1rem;
            font-size: 0.95rem;
            line-height: 1.45;
        }

        .banniere-api-active {
            background-color: #ECFDF5;
            color: #064E3B;
            border: 1px solid #6EE7B7;
            border-left: 6px solid #059669;
            border-radius: 8px;
            padding: 0.75rem 1.1rem;
            margin-bottom: 1rem;
            font-size: 0.94rem;
            line-height: 1.45;
        }

        .banniere-hitl code,
        .banniere-demo code,
        .banniere-api-active code {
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


def badge_html(statut: str, decision_humaine: str | None = None) -> str:
    """Génère un badge HTML accessible à contraste élevé (> 7:1)."""
    cle = (
        "VALIDE_ET_ENVOYE_SMTP"
        if statut == "VALIDE_HUMAIN" and decision_humaine == "VALIDE_ET_ENVOYE_SMTP"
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
    """Affiche le contrôle de mandat B2B obligatoire, l'import CSV et le réglage SMTP."""
    with st.sidebar:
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
                "Cochez la déclaration ci-dessus pour déverrouiller l'importation ou l'ajout de contacts."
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
            "Charge directement les 8 prospects fictifs de `data/golden_set_prospects.csv` "
            "(soumis au même contrôle de mandat)."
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
        st.subheader("Envoi après validation")
        if cfg_smtp["actif"]:
            st.success(
                f"SMTP direct actif : `{cfg_smtp['user']}` ({cfg_smtp['host']}:{cfg_smtp['port']}). "
                "Un clic sur « Valider l'envoi » expédie directement l'e-mail."
            )
        else:
            st.caption(
                "Mode actuel : **Ouverture pré-remplie en 1 clic** (Messagerie / Gmail / Outlook) "
                "dès validation. Configurez un SMTP ci-dessous si vous souhaitez un départ direct."
            )

        with st.expander("Configurer l'envoi SMTP direct (.env)"):
            with st.form("form_config_smtp"):
                s_host = st.text_input(
                    "Serveur SMTP",
                    value=cfg_smtp["host"],
                    placeholder="smtp.gmail.com ou smtp.office365.com",
                )
                s_port = st.number_input(
                    "Port TLS/SSL",
                    min_value=1,
                    max_value=65535,
                    value=int(cfg_smtp["port"]),
                    step=1,
                )
                s_user = st.text_input(
                    "Adresse expéditeur (SMTP_USER)",
                    value=cfg_smtp["user"],
                    placeholder="prenom.nom@gmail.com",
                )
                s_pass = st.text_input(
                    "Mot de passe d'application (SMTP_PASSWORD)",
                    value=cfg_smtp["password"],
                    type="password",
                    help="Sur Gmail : Compte Google > Sécurité > Mots de passe des applications (16 caractères).",
                )
                s_name = st.text_input(
                    "Nom affiché",
                    value=cfg_smtp["from_name"],
                )
                enregistrer_smtp = st.form_submit_button(
                    "Enregistrer le SMTP dans .env",
                    width="stretch",
                )
                if enregistrer_smtp:
                    if not CHEMIN_ENV.exists():
                        CHEMIN_ENV.write_text("", encoding="utf-8")
                    set_key(str(CHEMIN_ENV), "SMTP_HOST", s_host.strip())
                    set_key(str(CHEMIN_ENV), "SMTP_PORT", str(int(s_port)))
                    set_key(str(CHEMIN_ENV), "SMTP_USER", s_user.strip())
                    set_key(str(CHEMIN_ENV), "SMTP_PASSWORD", s_pass.strip())
                    set_key(str(CHEMIN_ENV), "SMTP_FROM_NAME", s_name.strip())
                    st.success("Paramètres SMTP mis à jour dans `.env`.")
                    st.rerun()


def afficher_onglet_prospection() -> None:
    """Onglet 1 : Cartes prospects, vérification de source, génération IA et contrôle humain."""
    tous_les_prospects = database.lister_prospects()
    smtp_actif = agent.smtp_est_configure()

    # Compteurs synthétiques de pilotage commercial
    nb_total = len(tous_les_prospects)
    nb_a_traiter = sum(1 for p in tous_les_prospects if p["statut"] == "A_TRAITER")
    nb_attente = sum(1 for p in tous_les_prospects if p["statut"] == "EN_ATTENTE_CONTROLE")
    nb_valides = sum(1 for p in tous_les_prospects if p["statut"] == "VALIDE_HUMAIN")
    nb_rejetes = sum(1 for p in tous_les_prospects if p["statut"] == "REJETE")

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Total prospects", nb_total)
    m2.metric("À traiter", nb_a_traiter)
    m3.metric("À contrôler", nb_attente)
    m4.metric("Validés humain", nb_valides)
    m5.metric("Rejetés", nb_rejetes)

    # Formulaire spacieux d'ajout manuel directement dans l'onglet principal (sans bouton grisé caché)
    compteur_form = st.session_state.get("compteur_form_ajout", 0)
    with st.expander(
        "➕ Ajouter un prospect manuellement (ou tester l'envoi sur votre propre adresse e-mail)",
        expanded=(nb_total == 0),
    ):
        with st.form(f"form_ajout_manuel_{compteur_form}", clear_on_submit=False):
            c_nom, c_ent, c_mail = st.columns(3)
            with c_nom:
                p_nom = st.text_input(
                    "Nom et prénom *",
                    placeholder="Ex. : Wael Martin",
                )
            with c_ent:
                p_ent = st.text_input(
                    "Entreprise *",
                    placeholder="Ex. : Alpha Conseil",
                )
            with c_mail:
                p_mail = st.text_input(
                    "Adresse e-mail professionnelle *",
                    placeholder="Ex. : prenom.nom@domaine.fr",
                )

            c_poste, c_sec = st.columns(2)
            with c_poste:
                p_poste = st.text_input(
                    "Poste occupé (optionnel)",
                    placeholder="Ex. : Directeur Commercial",
                )
            with c_sec:
                p_sec = st.text_input(
                    "Secteur d'activité",
                    value="Conseil IT & Logiciel",
                    help="Ex. : Conseil IT & Logiciel, Transport & Logistique, Industrie & BTP, ou autre secteur.",
                )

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

            soumis_ajout = st.form_submit_button(
                "Enregistrer ce prospect en tête de liste",
                type="primary",
                width="stretch",
            )
            if soumis_ajout:
                if not mandat_unitaire:
                    st.error(
                        "Veuillez cocher la certification de mandat légitime B2B juste au-dessus du bouton."
                    )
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
                            "et affiché en toute première position ci-dessous."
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
        "VALIDE_HUMAIN": "Validés par humain",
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

    # Place automatiquement le dernier prospect ajouté manuellement en toute première position
    id_recent = st.session_state.get("id_prospect_recent")
    if id_recent is not None:
        prospects_affiches.sort(key=lambda p: (0 if p["id"] == id_recent else 1, p["id"]))

    if not prospects_affiches:
        st.info(
            "Aucun prospect à afficher pour ce filtre. Utilisez la barre latérale à gauche "
            "(après certification de votre mandat B2B) pour importer un fichier CSV."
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
                    help=f"Ouvre {prospect['url_source']} dans un nouvel onglet pour contrôle factuel.",
                )
            with col_agent:
                libelle_btn_ia = (
                    "Regénérer le brouillon IA"
                    if a_brouillon
                    else "Lancer l'agent IA"
                )
                if st.button(
                    libelle_btn_ia,
                    key=f"btn_lancer_ia_{pid}",
                    type="secondary" if a_brouillon else "primary",
                    width="stretch",
                ):
                    with st.spinner("Consultation des outils SQLite et rédaction sourcée en cours..."):
                        try:
                            agent.generer_brouillon_prospect(pid)
                            st.session_state.pop(f"retour_envoi_{pid}", None)
                            st.toast(
                                f"Brouillon généré pour {prospect['nom']} — en attente de votre relecture."
                            )
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Erreur lors de l'appel à l'agent IA : {exc}")

            # Zone de revue Human-in-the-Loop dès qu'un brouillon existe
            if a_brouillon:
                st.divider()
                cle_zone_texte = f"zone_brouillon_{pid}_{gen_id}"
                texte_edite = st.text_area(
                    f"Brouillon d'e-mail pour {prospect['nom']} (modifiable directement avant décision)",
                    value=prospect["brouillon_genere"],
                    height=220,
                    key=cle_zone_texte,
                )

                sources_txt = prospect.get("sources_citees") or "Sources non renseignées"
                st.markdown(
                    f'<div class="encadre-sources">'
                    f"<strong>Sources citées par l'agent (vérification anti-hallucination) :</strong>\n"
                    f"{sources_txt}</div>",
                    unsafe_allow_html=True,
                )

                libelle_validation = (
                    "Contrôle humain : Valider et envoyer (SMTP)"
                    if smtp_actif
                    else "Contrôle humain : Valider l'envoi"
                )

                # 3 boutons d'action sur une seule ligne pour limiter la friction utilisateur
                b_valider, b_rejeter, b_purger = st.columns([1.55, 0.75, 1.25])
                with b_valider:
                    if st.button(
                        libelle_validation,
                        key=f"btn_valider_{pid}",
                        type="primary",
                        width="stretch",
                        wrap=True,
                    ):
                        with st.spinner("Validation humaine et préparation de l'expédition..."):
                            try:
                                bilan_envoi = agent.envoyer_email_apres_validation_humaine(
                                    prospect_id=pid,
                                    destinataire=prospect["email"],
                                    entreprise=prospect["entreprise"],
                                    brouillon_valide=texte_edite,
                                )
                                decision_sql = (
                                    "VALIDE_ET_ENVOYE_SMTP"
                                    if bilan_envoi["envoye"]
                                    else "VALIDE_HUMAIN"
                                )
                                database.mettre_a_jour_statut_et_brouillon(
                                    prospect_id=pid,
                                    nouveau_statut="VALIDE_HUMAIN",
                                    brouillon_edite=texte_edite,
                                    decision_humaine=decision_sql,
                                )
                                st.session_state[f"retour_envoi_{pid}"] = bilan_envoi
                                st.toast(bilan_envoi["message"])
                                st.rerun()
                            except Exception as err_smtp:
                                database.mettre_a_jour_statut_et_brouillon(
                                    prospect_id=pid,
                                    nouveau_statut="VALIDE_HUMAIN",
                                    brouillon_edite=texte_edite,
                                    decision_humaine="VALIDE_HUMAIN",
                                )
                                st.session_state[f"retour_envoi_{pid}"] = {
                                    "envoye": False,
                                    "code": "ERREUR_SMTP",
                                    "message": (
                                        f"Validation enregistrée, mais échec d'envoi SMTP ({err_smtp}). "
                                        "Vous pouvez envoyer en 1 clic via votre messagerie ci-dessous."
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
                        st.toast(
                            f"Contact {prospect['nom']} et ses brouillons supprimés définitivement."
                        )
                        st.rerun()

                # Barre d'expédition post-validation humaine (SMTP + 1-clic Messagerie / Gmail / Outlook)
                if prospect["statut"] == "VALIDE_HUMAIN":
                    retour_envoi = st.session_state.get(f"retour_envoi_{pid}")
                    if retour_envoi:
                        if retour_envoi.get("envoye"):
                            st.success(retour_envoi["message"])
                        elif retour_envoi.get("code") == "ERREUR_SMTP":
                            st.error(retour_envoi["message"])
                        else:
                            st.info(retour_envoi["message"])

                    sujet_nettoye, corps_nettoye = agent.preparer_email_propre(
                        texte_edite, prospect["entreprise"]
                    )
                    liens_mail = agent.construire_liens_messagerie(
                        prospect["email"], sujet_nettoye, corps_nettoye
                    )

                    st.markdown(
                        '<div class="encadre-expedition">'
                        "<strong>Expédition autorisée par contrôle humain :</strong> "
                        "Le courriel ci-dessous a été nettoyé automatiquement des annotations internes "
                        "(<code>[SIGNALEMENT REVUE]</code> et <code>SOURCES VÉRIFIABLES</code>) et "
                        "complété par la mention légale d'opposition RGPD B2B (« STOP »)."
                        "</div>",
                        unsafe_allow_html=True,
                    )

                    l_mailto, l_gmail, l_outlook = st.columns(3)
                    with l_mailto:
                        st.link_button(
                            "Ouvrir dans Messagerie (mailto)",
                            url=liens_mail["mailto"],
                            type="primary",
                            width="stretch",
                        )
                    with l_gmail:
                        st.link_button(
                            "Ouvrir prêt dans Gmail Web",
                            url=liens_mail["gmail_web"],
                            type="secondary",
                            width="stretch",
                        )
                    with l_outlook:
                        st.link_button(
                            "Ouvrir prêt dans Outlook Web",
                            url=liens_mail["outlook_web"],
                            type="secondary",
                            width="stretch",
                        )

                    with st.expander("Voir / copier le courriel final nettoyé (destiné au prospect)"):
                        st.markdown(f"**Destinataire :** `{prospect['email']}`  \n**Objet :** {sujet_nettoye}")
                        st.code(corps_nettoye, language="text")
            else:
                # Même avant génération, droit à l'effacement accessible sans friction excessive
                if st.button(
                    "Purger ce contact (RGPD)",
                    key=f"btn_purger_initial_{pid}",
                    type="tertiary",
                ):
                    database.purger_prospect(pid)
                    st.toast(f"Contact {prospect['nom']} supprimé définitivement.")
                    st.rerun()


def afficher_onglet_connaissances() -> None:
    """Onglet 2 : Consultation, ajout et suppression des offres internes de la PME."""
    st.subheader("Catalogue des offres mémorisées par l'agent IA")
    st.write(
        "L'outil `consulter_offre_pme(secteur)` interroge exclusivement cette table SQLite "
        "pour ancrer ses propositions commerciales sur vos documents internes vérifiés."
    )

    offres = database.lister_offres()
    if not offres:
        st.warning("Aucune offre enregistrée dans la base de connaissances.")
    else:
        for offre in offres:
            with st.container(border=True):
                c_texte, c_action = st.columns([4, 1])
                with c_texte:
                    st.markdown(
                        f"**[{offre['secteur_cible']}] {offre['nom_offre']}**  \n"
                        f"{offre['argumentaire']}  \n"
                        f"📄 *Document interne de référence :* `{offre['document_source']}`"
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
            secteur_cible = st.text_input(
                "Secteur cible",
                placeholder="Ex. : Santé & Médico-social",
            )
        with col_n:
            nom_offre = st.text_input(
                "Nom de l'offre",
                placeholder="Ex. : Mise en conformité HDS & Messagerie Sécurisée",
            )

        argumentaire = st.text_area(
            "Argumentaire factuel autorisé (sans promesse non vérifiable)",
            placeholder="Décrivez précisément le périmètre et le livrable de l'offre...",
            height=100,
        )
        document_source = st.text_input(
            "Référence exacte du document interne",
            placeholder="Ex. : Catalogue_Offres_2026.pdf - p.18",
        )

        soumis = st.form_submit_button(
            "Enregistrer l'offre dans la base de connaissances",
            type="primary",
        )
        if soumis:
            try:
                database.ajouter_offre(
                    secteur_cible=secteur_cible,
                    nom_offre=nom_offre,
                    argumentaire=argumentaire,
                    document_source=document_source,
                )
                st.success(f"L'offre « {nom_offre} » a été ajoutée au référentiel interne.")
                st.rerun()
            except ValueError as err:
                st.error(str(err))


def afficher_onglet_conformite() -> None:
    """Onglet 3 : Journal d'audit local, portabilité JSON/CSV et purge globale RGPD."""
    st.subheader("1. Portabilité des données CRM (RGPD Art. 20)")
    st.write(
        "Téléchargez à tout moment une copie complète et structurée des prospects, des sources "
        "citées et des décisions humaines enregistrées dans `agent_pme.db`."
    )

    donnees_json = database.exporter_crm_json()
    donnees_csv = database.exporter_crm_csv()

    col_json, col_csv = st.columns(2)
    with col_json:
        st.download_button(
            label="Exporter le CRM (JSON)",
            data=donnees_json.encode("utf-8"),
            file_name="export_crm_prospection.json",
            mime="application/json",
            type="primary",
            width="stretch",
        )
    with col_csv:
        st.download_button(
            label="Exporter le CRM (CSV)",
            data=donnees_csv.encode("utf-8-sig"),
            file_name="export_crm_prospection.csv",
            mime="text/csv",
            type="secondary",
            width="stretch",
        )

    st.divider()
    st.subheader("2. Journal d'audit local (`audit_agent.log`)")
    st.markdown(
        '<div class="note-audit">'
        "<strong>Finalité stricte de gouvernance :</strong> Ce journal est stocké exclusivement "
        "en local pour tracer les outils appelés par le modèle et prévenir les hallucinations. "
        "Aucune entrée de ce fichier n'est transmise ni exploitée pour l'entraînement externe."
        "</div>",
        unsafe_allow_html=True,
    )

    nb_lignes = st.slider(
        "Nombre de lignes récentes à afficher",
        min_value=20,
        max_value=300,
        value=80,
        step=20,
    )
    st.code(agent.lire_derniers_logs(nb_lignes=nb_lignes), language="text")

    st.divider()
    st.subheader("3. Droit à l'effacement & Purge globale du CRM (RGPD Art. 17)")
    st.write(
        "Cette action supprime définitivement tous les contacts de la table `prospects` ainsi "
        "que tous leurs brouillons associés (`ON DELETE CASCADE`), tout en conservant le "
        "catalogue interne `base_connaissances`."
    )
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
        st.success(
            f"Purge RGPD effectuée : {nb_supprimes} fiche(s) prospect et leurs historiques "
            "de génération ont été intégralement effacés."
        )
        st.rerun()


def main() -> None:
    st.set_page_config(
        page_title="Agent IA Prospection B2B — Contrôle Humain",
        page_icon="📋",
        layout="wide",
    )
    database.init_db()
    injecter_styles_accessibles()

    st.title("Agent IA de Prospection Commerciale B2B — Poste Directeur Commercial")

    # Rappel permanent en haut de page : absence totale d'envoi automatique par l'IA
    st.markdown(
        '<div class="banniere-hitl" role="region" aria-label="Garantie contrôle humain">'
        "<strong>Garantie Contrôle Humain (Human-in-the-Loop) :</strong> "
        "Aucun e-mail n'est envoyé automatiquement par l'agent IA. "
        "L'expédition (par SMTP direct ou ouverture pré-remplie en 1 clic dans votre messagerie) "
        "ne peut être déclenchée qu'après relecture et clic explicite du responsable commercial "
        "sur <em>« Contrôle humain : Valider l'envoi »</em>."
        "</div>",
        unsafe_allow_html=True,
    )

    # Avertissement explicite et non bloquant si GEMINI_API_KEY est absente de .env
    if agent.est_mode_demo():
        st.markdown(
            '<div class="banniere-demo" role="status">'
            "<strong>Mode Démonstration Local actif (clé <code>GEMINI_API_KEY</code> non configurée dans <code>.env</code>) :</strong> "
            "L'interface reste 100 % fonctionnelle et testable. Lors d'un clic sur "
            "<em>« Lancer l'agent IA »</em>, le système exécute réellement les deux outils SQLite "
            "(<code>lire_fiche_prospect</code> et <code>consulter_offre_pme</code>) et simule un "
            "brouillon sourcé conforme aux règles anti-hallucination."
            "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div class="banniere-api-active" role="status">'
            "<strong>Moteur IA Google Gemini connecté (clé <code>.env</code> active) :</strong> "
            "Les brouillons sont générés en direct par l'API officielle <code>google-genai</code> "
            "avec Function Calling sur SQLite et mode <code>store=False</code> (aucune rétention serveur)."
            "</div>",
            unsafe_allow_html=True,
        )

    afficher_barre_laterale()

    onglet_1, onglet_2, onglet_3 = st.tabs(
        [
            "1. Prospection & Contrôle humain",
            "2. Base de connaissances PME",
            "3. Conformité, Logs & Portabilité",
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
