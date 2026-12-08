"""
Couche Base de Données Hybride v2 : PostgreSQL Cloud (Supabase UE) + Repli SQLite3.

- En production / mode connecté (`DATABASE_URL` défini dans `.env` ou les Secrets Cloud) :
  se connecte en TLS (`sslmode=require`) à PostgreSQL hébergé en Union Européenne (Supabase),
  active la sécurité Row-Level Security (RLS), révoque les accès publics `anon`/`authenticated`
  sur l'API REST PostgREST, indexe les clés étrangères et persiste les journaux d'audit MCP en base.
- En mode hors-ligne ou lors de tests unitaires isolés (`db_path` local explicite) :
  bascule de façon transparente sur SQLite3 (`PRAGMA foreign_keys = ON`).
"""

from __future__ import annotations

from contextlib import contextmanager
import csv
import io
import json
import os
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from dotenv import load_dotenv
import psycopg
from psycopg.rows import dict_row

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
DEFAULT_DB_PATH = BASE_DIR / "agent_pme.db"

STATUTS_VALIDES = (
    "A_TRAITER",
    "EN_ATTENTE_CONTROLE",
    "VALIDE_HUMAIN",
    "REJETE",
)

COLONNES_CSV_REQUISES = (
    "nom",
    "poste",
    "entreprise",
    "secteur",
    "email",
    "actualite_source",
    "url_source",
)

OFFRES_INITIALES: list[tuple[str, str, str, str]] = [
    (
        "Conseil IT & Logiciel",
        "Audit Architecture Cloud & FinOps PME",
        (
            "Accompagnement de 6 semaines pour auditer les coûts d'infrastructure cloud, "
            "sécuriser les environnements de production (préparation ISO 27001) et fiabiliser "
            "les chaînes de déploiement CI/CD des éditeurs logiciels et ESN."
        ),
        "Catalogue_Offres_2026.pdf - p.4",
    ),
    (
        "Transport & Logistique",
        "Traçabilité Flux & Interconnexion TMS/ERP",
        (
            "Intégration par API entre outils de gestion de transport (TMS), d'entrepôt (WMS) "
            "et ERP comptable afin de supprimer les ressaisies sur quai, dématérialiser les "
            "bons de livraison et fiabiliser le suivi temps réel des tournées."
        ),
        "Catalogue_Offres_2026.pdf - p.9",
    ),
    (
        "Industrie & BTP",
        "Digitalisation Chantiers & Suivi Qualité Terrain",
        (
            "Déploiement d'applications métiers sobres sur tablette (compatibles mode hors-ligne) "
            "reliées au système d'information central pour numériser les fiches d'autocontrôle "
            "qualité, les levées de réserves et les rapports d'intervention."
        ),
        "Catalogue_Offres_2026.pdf - p.14",
    ),
    (
        "Offre Générale",
        "Diagnostic Maturité Numérique & Automatisation Sobre",
        (
            "Diagnostic flash de 5 jours des processus administratifs et commerciaux d'une PME "
            "pour cartographier les tâches manuelles répétitives et livrer une feuille de route "
            "numérique pragmatique, chiffrée et conforme au RGPD."
        ),
        "Catalogue_Offres_2026.pdf - p.2",
    ),
]

_PG_INITIALISE: bool = False


def _normaliser_texte(valeur: str) -> str:
    """Normalise une chaîne (minuscules, sans accents superflus) pour la comparaison."""
    texte = unicodedata.normalize("NFKD", valeur or "")
    sans_accents = "".join(c for c in texte if not unicodedata.combining(c))
    return " ".join(sans_accents.lower().strip().split())


def obtenir_database_url() -> str:
    """Récupère `DATABASE_URL` depuis l'environnement ou `.env`."""
    if ENV_PATH.exists():
        load_dotenv(dotenv_path=ENV_PATH, override=False)
    url = (os.getenv("DATABASE_URL") or "").strip()
    if "[MOT_DE_PASSE]" in url or "[YOUR-PASSWORD]" in url:
        return ""
    if url.startswith(("postgresql://", "postgres://")):
        return url
    return ""


def _utiliser_postgres(db_path: Path | str | None = None) -> bool:
    """Utilise PostgreSQL Cloud sauf si un chemin SQLite de test explicite est fourni."""
    if db_path is not None and Path(db_path) != DEFAULT_DB_PATH:
        return False
    return bool(obtenir_database_url())


def infos_moteur_bdd(db_path: Path | str | None = None) -> dict[str, Any]:
    """Retourne les métadonnées du moteur actif pour l'affichage de conformité dans l'UI."""
    if _utiliser_postgres(db_path):
        url = obtenir_database_url()
        hote = url.split("@")[-1].split("/")[0] if "@" in url else "PostgreSQL Cloud"
        region = "Union Européenne (eu-west-1)" if "eu-" in hote else "Cloud"
        return {
            "est_cloud": True,
            "moteur": "PostgreSQL Cloud (Supabase)",
            "hote": hote,
            "region": region,
        }
    return {
        "est_cloud": False,
        "moteur": "SQLite3 Local (repli hors-ligne)",
        "hote": str(db_path or DEFAULT_DB_PATH),
        "region": "Poste local",
    }


@contextmanager
def get_connection(
    db_path: Path | str | None = None,
) -> Iterator[Any]:
    """
    Ouvre une connexion transactionnelle :
    - PostgreSQL (`psycopg` avec `dict_row` et SSL) en mode Cloud,
    - SQLite3 (`PRAGMA foreign_keys = ON`) en mode local / tests isolés.
    """
    if _utiliser_postgres(db_path):
        conn = psycopg.connect(
            obtenir_database_url(),
            row_factory=dict_row,
            connect_timeout=15,
        )
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    else:
        cible = db_path or DEFAULT_DB_PATH
        conn_sq = sqlite3.connect(str(cible))
        conn_sq.row_factory = sqlite3.Row
        conn_sq.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn_sq
            conn_sq.commit()
        except Exception:
            conn_sq.rollback()
            raise
        finally:
            conn_sq.close()


def init_db(db_path: Path | str | None = None, forcer: bool = False) -> None:
    """
    Crée les tables normalisées (avec RLS + index FK sous PostgreSQL Supabase)
    et pré-remplit les 4 offres PME si `base_connaissances` est vide.
    """
    global _PG_INITIALISE
    if _utiliser_postgres(db_path):
        if _PG_INITIALISE and not forcer:
            return
        with get_connection(db_path) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS base_connaissances (
                        id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                        secteur_cible TEXT NOT NULL,
                        nom_offre TEXT NOT NULL,
                        argumentaire TEXT NOT NULL,
                        document_source TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS prospects (
                        id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                        nom TEXT NOT NULL,
                        poste TEXT NOT NULL,
                        entreprise TEXT NOT NULL,
                        secteur TEXT NOT NULL,
                        email TEXT NOT NULL UNIQUE,
                        actualite_source TEXT NOT NULL,
                        url_source TEXT NOT NULL,
                        statut TEXT NOT NULL DEFAULT 'A_TRAITER'
                            CHECK (statut IN ('A_TRAITER', 'EN_ATTENTE_CONTROLE', 'VALIDE_HUMAIN', 'REJETE'))
                    );

                    CREATE TABLE IF NOT EXISTS journal_generations (
                        id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                        prospect_id BIGINT NOT NULL REFERENCES prospects(id) ON DELETE CASCADE,
                        offre_id BIGINT REFERENCES base_connaissances(id) ON DELETE SET NULL,
                        brouillon_genere TEXT NOT NULL,
                        sources_citees TEXT NOT NULL,
                        decision_humaine TEXT NOT NULL DEFAULT 'EN_ATTENTE_CONTROLE',
                        date_creation TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS journal_audit_mcp (
                        id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                        horodatage TEXT NOT NULL,
                        prospect_id BIGINT,
                        action TEXT NOT NULL,
                        outils_mcp TEXT NOT NULL,
                        details TEXT NOT NULL
                    );

                    -- Bonnes pratiques PostgreSQL : indexation explicite des clés étrangères et du filtre statut
                    CREATE INDEX IF NOT EXISTS idx_journal_gen_prospect_id ON journal_generations(prospect_id);
                    CREATE INDEX IF NOT EXISTS idx_journal_gen_offre_id ON journal_generations(offre_id);
                    CREATE INDEX IF NOT EXISTS idx_prospects_statut ON prospects(statut);

                    -- Bonnes pratiques sécurité Supabase : activation RLS sur tout le schéma public
                    ALTER TABLE base_connaissances ENABLE ROW LEVEL SECURITY;
                    ALTER TABLE prospects ENABLE ROW LEVEL SECURITY;
                    ALTER TABLE journal_generations ENABLE ROW LEVEL SECURITY;
                    ALTER TABLE journal_audit_mcp ENABLE ROW LEVEL SECURITY;
                    """
                )
                # Verrouillage de l'API publique PostgREST (accès réservé au serveur MCP authentifié)
                cur.execute(
                    """
                    DO $$
                    BEGIN
                        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                            REVOKE ALL ON TABLE base_connaissances, prospects, journal_generations, journal_audit_mcp FROM anon;
                        END IF;
                        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                            REVOKE ALL ON TABLE base_connaissances, prospects, journal_generations, journal_audit_mcp FROM authenticated;
                        END IF;
                    END
                    $$;
                    """
                )
                cur.execute("SELECT COUNT(*) AS n FROM base_connaissances;")
                nb_offres = int(cur.fetchone()["n"])
                if nb_offres == 0:
                    cur.executemany(
                        """
                        INSERT INTO base_connaissances (secteur_cible, nom_offre, argumentaire, document_source)
                        VALUES (%s, %s, %s, %s);
                        """,
                        OFFRES_INITIALES,
                    )
        _PG_INITIALISE = True
        return

    # Mode SQLite3 local / tests unitaires
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            PRAGMA foreign_keys = ON;

            CREATE TABLE IF NOT EXISTS base_connaissances (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                secteur_cible TEXT NOT NULL,
                nom_offre TEXT NOT NULL,
                argumentaire TEXT NOT NULL,
                document_source TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS prospects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nom TEXT NOT NULL,
                poste TEXT NOT NULL,
                entreprise TEXT NOT NULL,
                secteur TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                actualite_source TEXT NOT NULL,
                url_source TEXT NOT NULL,
                statut TEXT NOT NULL DEFAULT 'A_TRAITER'
                    CHECK (statut IN ('A_TRAITER', 'EN_ATTENTE_CONTROLE', 'VALIDE_HUMAIN', 'REJETE'))
            );

            CREATE TABLE IF NOT EXISTS journal_generations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prospect_id INTEGER NOT NULL,
                offre_id INTEGER,
                brouillon_genere TEXT NOT NULL,
                sources_citees TEXT NOT NULL,
                decision_humaine TEXT NOT NULL DEFAULT 'EN_ATTENTE_CONTROLE',
                date_creation TEXT NOT NULL,
                FOREIGN KEY (prospect_id) REFERENCES prospects(id) ON DELETE CASCADE,
                FOREIGN KEY (offre_id) REFERENCES base_connaissances(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS journal_audit_mcp (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                horodatage TEXT NOT NULL,
                prospect_id INTEGER,
                action TEXT NOT NULL,
                outils_mcp TEXT NOT NULL,
                details TEXT NOT NULL
            );
            """
        )
        nb_offres = conn.execute("SELECT COUNT(*) FROM base_connaissances;").fetchone()[0]
        if nb_offres == 0:
            conn.executemany(
                """
                INSERT INTO base_connaissances (secteur_cible, nom_offre, argumentaire, document_source)
                VALUES (?, ?, ?, ?);
                """,
                OFFRES_INITIALES,
            )


# ============================================================================
# JOURNAL D'AUDIT MCP PERSISTÉ EN BASE DE DONNÉES (SURVIT AUX REDÉMARRAGES CLOUD)
# ============================================================================


def enregistrer_trace_audit(
    action: str,
    outils_mcp: str,
    details: str,
    prospect_id: int | None = None,
    db_path: Path | str | None = None,
) -> None:
    """Enregistre une entrée d'audit horodatée en base (PostgreSQL ou SQLite)."""
    init_db(db_path)
    horodatage = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    pid = int(prospect_id) if prospect_id is not None else None
    with get_connection(db_path) as conn:
        if _utiliser_postgres(db_path):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO journal_audit_mcp (horodatage, prospect_id, action, outils_mcp, details)
                    VALUES (%s, %s, %s, %s, %s);
                    """,
                    (horodatage, pid, action, outils_mcp, details),
                )
        else:
            conn.execute(
                """
                INSERT INTO journal_audit_mcp (horodatage, prospect_id, action, outils_mcp, details)
                VALUES (?, ?, ?, ?, ?);
                """,
                (horodatage, pid, action, outils_mcp, details),
            )


def lister_traces_audit(
    limite: int = 40, db_path: Path | str | None = None
) -> list[dict[str, Any]]:
    """Retourne les dernières traces d'audit MCP enregistrées en base."""
    init_db(db_path)
    lim = max(1, int(limite))
    with get_connection(db_path) as conn:
        if _utiliser_postgres(db_path):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, horodatage, prospect_id, action, outils_mcp, details
                    FROM journal_audit_mcp
                    ORDER BY id DESC
                    LIMIT %s;
                    """,
                    (lim,),
                )
                lignes = [dict(r) for r in cur.fetchall()]
        else:
            lignes = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT id, horodatage, prospect_id, action, outils_mcp, details
                    FROM journal_audit_mcp
                    ORDER BY id DESC
                    LIMIT ?;
                    """,
                    (lim,),
                ).fetchall()
            ]
    lignes.reverse()
    return lignes


# ============================================================================
# GESTION DE LA BASE DE CONNAISSANCES PME
# ============================================================================


def lister_offres(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Retourne toutes les offres commerciales enregistrées."""
    init_db(db_path)
    requete = """
        SELECT id, secteur_cible, nom_offre, argumentaire, document_source
        FROM base_connaissances
        ORDER BY id ASC;
    """
    with get_connection(db_path) as conn:
        if _utiliser_postgres(db_path):
            with conn.cursor() as cur:
                cur.execute(requete)
                return [dict(r) for r in cur.fetchall()]
        return [dict(r) for r in conn.execute(requete).fetchall()]


def trouver_offre_par_secteur(
    secteur: str, db_path: Path | str | None = None
) -> dict[str, Any]:
    """
    Recherche l'offre adaptée au secteur cible dans `base_connaissances`.
    Si le secteur n'est pas référencé, bascule explicitement sur l'Offre Générale.
    """
    offres = lister_offres(db_path)
    secteur_norm = _normaliser_texte(secteur)

    for offre in offres:
        if _normaliser_texte(offre["secteur_cible"]) == secteur_norm:
            resultat = dict(offre)
            resultat["correspondance_exacte"] = True
            return resultat

    mots_cles_secteurs: list[tuple[tuple[str, ...], str]] = [
        (("conseil it", "logiciel", "saas", "cloud", "informatique", "numerique", "tech"), "conseil it"),
        (("transport", "logistique", "supply chain", "fret", "entrepot"), "transport"),
        (("industrie", "btp", "batiment", "chantier", "usinage", "genie civil"), "industrie"),
    ]
    for synonymes, cible_partielle in mots_cles_secteurs:
        if secteur_norm and any(mot in secteur_norm for mot in synonymes):
            for offre in offres:
                if cible_partielle in _normaliser_texte(offre["secteur_cible"]):
                    resultat = dict(offre)
                    resultat["correspondance_exacte"] = True
                    return resultat

    for offre in offres:
        if "generale" in _normaliser_texte(offre["secteur_cible"]):
            resultat = dict(offre)
            resultat["correspondance_exacte"] = False
            return resultat

    if offres:
        resultat = dict(offres[0])
        resultat["correspondance_exacte"] = False
        return resultat

    return {
        "id": None,
        "secteur_cible": "Offre Générale (par défaut)",
        "nom_offre": "Présentation générale du cabinet",
        "argumentaire": "Échange exploratoire de 20 minutes sur vos enjeux numériques prioritaires.",
        "document_source": "Aucun document actif en base",
        "correspondance_exacte": False,
    }


def ajouter_offre(
    secteur_cible: str,
    nom_offre: str,
    argumentaire: str,
    document_source: str,
    db_path: Path | str | None = None,
) -> int:
    """Ajoute une nouvelle offre interne et retourne son identifiant."""
    init_db(db_path)
    secteur_propre = (secteur_cible or "").strip()
    nom_propre = (nom_offre or "").strip()
    arg_propre = (argumentaire or "").strip()
    doc_propre = (document_source or "").strip()

    if not all([secteur_propre, nom_propre, arg_propre, doc_propre]):
        raise ValueError("Tous les champs de l'offre et sa source documentaire sont obligatoires.")

    with get_connection(db_path) as conn:
        if _utiliser_postgres(db_path):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO base_connaissances (secteur_cible, nom_offre, argumentaire, document_source)
                    VALUES (%s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (secteur_propre, nom_propre, arg_propre, doc_propre),
                )
                return int(cur.fetchone()["id"])
        curseur = conn.execute(
            """
            INSERT INTO base_connaissances (secteur_cible, nom_offre, argumentaire, document_source)
            VALUES (?, ?, ?, ?);
            """,
            (secteur_propre, nom_propre, arg_propre, doc_propre),
        )
        return int(curseur.lastrowid)


def supprimer_offre(offre_id: int, db_path: Path | str | None = None) -> bool:
    """Supprime une offre interne par son ID (les journaux existants passent offre_id à NULL)."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        if _utiliser_postgres(db_path):
            with conn.cursor() as cur:
                cur.execute("DELETE FROM base_connaissances WHERE id = %s;", (int(offre_id),))
                return cur.rowcount > 0
        curseur = conn.execute("DELETE FROM base_connaissances WHERE id = ?;", (int(offre_id),))
        return curseur.rowcount > 0


# ============================================================================
# IMPORT CSV SÉCURISÉ & GESTION DES PROSPECTS
# ============================================================================


def _lire_contenu_csv(source_csv: Path | str | bytes | io.IOBase) -> str:
    """Extrait le texte UTF-8 d'un chemin de fichier, de bytes ou d'un flux mémoire."""
    if isinstance(source_csv, Path):
        return source_csv.read_text(encoding="utf-8-sig")
    if isinstance(source_csv, bytes):
        return source_csv.decode("utf-8-sig")
    if isinstance(source_csv, str):
        chemin_potentiel = Path(source_csv)
        if "\n" not in source_csv and chemin_potentiel.exists():
            return chemin_potentiel.read_text(encoding="utf-8-sig")
        return source_csv
    if hasattr(source_csv, "getvalue"):
        brut = source_csv.getvalue()
        return brut.decode("utf-8-sig") if isinstance(brut, bytes) else str(brut)
    if hasattr(source_csv, "read"):
        brut = source_csv.read()
        return brut.decode("utf-8-sig") if isinstance(brut, bytes) else str(brut)
    raise TypeError("Format de source CSV non pris en charge.")


def importer_prospects_csv(
    source_csv: Path | str | bytes | io.IOBase,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """
    Importe un fichier CSV de prospects B2B avec validation stricte des colonnes,
    nettoyage des entrées et requêtes paramétrées (prévention des injections SQL).
    """
    init_db(db_path)
    contenu = _lire_contenu_csv(source_csv)
    lecteur = csv.DictReader(io.StringIO(contenu))

    if not lecteur.fieldnames:
        raise ValueError("Le fichier CSV est vide ou ne comporte pas d'en-tête.")

    colonnes_presentes = {col.strip() for col in lecteur.fieldnames if col}
    manquantes = [col for col in COLONNES_CSV_REQUISES if col not in colonnes_presentes]
    if manquantes:
        raise ValueError(
            f"Colonnes obligatoires manquantes dans le CSV : {', '.join(manquantes)}"
        )

    ajoutes = 0
    ignores_doublons = 0
    erreurs: list[str] = []
    est_pg = _utiliser_postgres(db_path)

    with get_connection(db_path) as conn:
        for index_ligne, ligne in enumerate(lecteur, start=2):
            donnees = {cle: (ligne.get(cle) or "").strip() for cle in COLONNES_CSV_REQUISES}

            if not all(
                [
                    donnees["nom"],
                    donnees["poste"],
                    donnees["entreprise"],
                    donnees["secteur"],
                    donnees["email"],
                    donnees["url_source"],
                ]
            ):
                erreurs.append(f"Ligne {index_ligne} ignorée : champs obligatoires incomplets.")
                continue

            if "@" not in donnees["email"] or "." not in donnees["email"].split("@")[-1]:
                erreurs.append(
                    f"Ligne {index_ligne} ignorée : format d'e-mail invalide ({donnees['email']})."
                )
                continue

            if not donnees["actualite_source"]:
                donnees["actualite_source"] = "Aucune actualité récente connue"

            valeurs = (
                donnees["nom"],
                donnees["poste"],
                donnees["entreprise"],
                donnees["secteur"],
                donnees["email"].lower(),
                donnees["actualite_source"],
                donnees["url_source"],
            )

            if est_pg:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO prospects
                            (nom, poste, entreprise, secteur, email, actualite_source, url_source, statut)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, 'A_TRAITER')
                        ON CONFLICT (email) DO NOTHING;
                        """,
                        valeurs,
                    )
                    nb_insere = cur.rowcount
            else:
                curseur = conn.execute(
                    """
                    INSERT OR IGNORE INTO prospects
                        (nom, poste, entreprise, secteur, email, actualite_source, url_source, statut)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'A_TRAITER');
                    """,
                    valeurs,
                )
                nb_insere = curseur.rowcount

            if nb_insere > 0:
                ajoutes += 1
            else:
                ignores_doublons += 1

    return {
        "ajoutes": ajoutes,
        "ignores_doublons": ignores_doublons,
        "erreurs": erreurs,
    }


def ajouter_prospect_manuel(
    nom: str,
    poste: str,
    entreprise: str,
    secteur: str,
    email: str,
    actualite_source: str,
    url_source: str,
    db_path: Path | str | None = None,
) -> int:
    """
    Ajoute (ou met à jour si l'e-mail existe déjà) un prospect B2B unitaire,
    avec valeurs par défaut sobres sur les champs secondaires pour limiter la friction.
    """
    init_db(db_path)
    nom_p = (nom or "").strip()
    ent_p = (entreprise or "").strip()
    email_p = (email or "").strip().lower()

    if not nom_p:
        raise ValueError("Veuillez renseigner le nom du contact.")
    if not ent_p:
        raise ValueError("Veuillez renseigner le nom de l'entreprise.")
    if not email_p or "@" not in email_p or "." not in email_p.split("@")[-1]:
        raise ValueError(
            "Veuillez saisir une adresse e-mail professionnelle valide (ex: nom@entreprise.fr)."
        )

    domaine = email_p.split("@")[-1]
    poste_p = (poste or "").strip() or "Dirigeant / Responsable métier"
    sec_p = (secteur or "").strip() or "Offre Générale"
    actu_p = (actualite_source or "").strip() or "Aucune actualité récente connue"
    url_p = (url_source or "").strip() or f"https://{domaine}"
    if not url_p.startswith(("http://", "https://")):
        url_p = f"https://{url_p}"

    with get_connection(db_path) as conn:
        if _utiliser_postgres(db_path):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO prospects
                        (nom, poste, entreprise, secteur, email, actualite_source, url_source, statut)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'A_TRAITER')
                    ON CONFLICT (email) DO UPDATE SET
                        nom = EXCLUDED.nom,
                        poste = EXCLUDED.poste,
                        entreprise = EXCLUDED.entreprise,
                        secteur = EXCLUDED.secteur,
                        actualite_source = EXCLUDED.actualite_source,
                        url_source = EXCLUDED.url_source,
                        statut = 'A_TRAITER'
                    RETURNING id;
                    """,
                    (nom_p, poste_p, ent_p, sec_p, email_p, actu_p, url_p),
                )
                return int(cur.fetchone()["id"])

        existant = conn.execute("SELECT id FROM prospects WHERE email = ?;", (email_p,)).fetchone()
        if existant:
            pid = int(existant["id"])
            conn.execute(
                """
                UPDATE prospects
                SET nom = ?, poste = ?, entreprise = ?, secteur = ?,
                    actualite_source = ?, url_source = ?, statut = 'A_TRAITER'
                WHERE id = ?;
                """,
                (nom_p, poste_p, ent_p, sec_p, actu_p, url_p, pid),
            )
            return pid

        curseur = conn.execute(
            """
            INSERT INTO prospects
                (nom, poste, entreprise, secteur, email, actualite_source, url_source, statut)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'A_TRAITER');
            """,
            (nom_p, poste_p, ent_p, sec_p, email_p, actu_p, url_p),
        )
        return int(curseur.lastrowid)


def lister_prospects(
    statut_filtre: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """
    Retourne la liste des prospects accompagnée, le cas échéant, de leur dernier
    brouillon généré et des sources associées.
    """
    init_db(db_path)
    est_pg = _utiliser_postgres(db_path)
    marqueur = "%s" if est_pg else "?"

    requete = """
        SELECT
            p.id,
            p.nom,
            p.poste,
            p.entreprise,
            p.secteur,
            p.email,
            p.actualite_source,
            p.url_source,
            p.statut,
            jg.id AS generation_id,
            jg.offre_id,
            jg.brouillon_genere,
            jg.sources_citees,
            jg.decision_humaine,
            jg.date_creation AS date_generation
        FROM prospects p
        LEFT JOIN journal_generations jg
            ON jg.id = (
                SELECT j2.id
                FROM journal_generations j2
                WHERE j2.prospect_id = p.id
                ORDER BY j2.id DESC
                LIMIT 1
            )
    """
    parametres: tuple[Any, ...] = ()
    if statut_filtre and statut_filtre in STATUTS_VALIDES:
        requete += f" WHERE p.statut = {marqueur}"
        parametres = (statut_filtre,)

    requete += " ORDER BY p.id ASC;"

    with get_connection(db_path) as conn:
        if est_pg:
            with conn.cursor() as cur:
                cur.execute(requete, parametres)
                return [dict(r) for r in cur.fetchall()]
        return [dict(r) for r in conn.execute(requete, parametres).fetchall()]


def obtenir_prospect(
    prospect_id: int, db_path: Path | str | None = None
) -> dict[str, Any] | None:
    """Retourne les informations complètes d'un prospect par son ID."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        if _utiliser_postgres(db_path):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, nom, poste, entreprise, secteur, email, actualite_source, url_source, statut
                    FROM prospects
                    WHERE id = %s;
                    """,
                    (int(prospect_id),),
                )
                ligne = cur.fetchone()
                return dict(ligne) if ligne else None
        ligne_sq = conn.execute(
            """
            SELECT id, nom, poste, entreprise, secteur, email, actualite_source, url_source, statut
            FROM prospects
            WHERE id = ?;
            """,
            (int(prospect_id),),
        ).fetchone()
        return dict(ligne_sq) if ligne_sq else None


# ============================================================================
# CONTRÔLE HUMAIN, ÉDITION DE BROUILLON ET JOURNALISATION
# ============================================================================


def enregistrer_generation(
    prospect_id: int,
    offre_id: int | None,
    brouillon_genere: str,
    sources_citees: str,
    decision_humaine: str = "EN_ATTENTE_CONTROLE",
    db_path: Path | str | None = None,
) -> int:
    """
    Enregistre un nouveau brouillon dans `journal_generations` et place
    automatiquement le prospect au statut `EN_ATTENTE_CONTROLE`.
    """
    init_db(db_path)
    horodatage = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    oid = int(offre_id) if offre_id is not None else None

    with get_connection(db_path) as conn:
        if _utiliser_postgres(db_path):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO journal_generations
                        (prospect_id, offre_id, brouillon_genere, sources_citees, decision_humaine, date_creation)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (
                        int(prospect_id),
                        oid,
                        brouillon_genere.strip(),
                        sources_citees.strip(),
                        decision_humaine,
                        horodatage,
                    ),
                )
                gen_id = int(cur.fetchone()["id"])
                cur.execute(
                    "UPDATE prospects SET statut = 'EN_ATTENTE_CONTROLE' WHERE id = %s;",
                    (int(prospect_id),),
                )
                return gen_id

        curseur = conn.execute(
            """
            INSERT INTO journal_generations
                (prospect_id, offre_id, brouillon_genere, sources_citees, decision_humaine, date_creation)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                int(prospect_id),
                oid,
                brouillon_genere.strip(),
                sources_citees.strip(),
                decision_humaine,
                horodatage,
            ),
        )
        conn.execute(
            "UPDATE prospects SET statut = 'EN_ATTENTE_CONTROLE' WHERE id = ?;",
            (int(prospect_id),),
        )
        return int(curseur.lastrowid)


def mettre_a_jour_statut_et_brouillon(
    prospect_id: int,
    nouveau_statut: str,
    brouillon_edite: str | None = None,
    decision_humaine: str | None = None,
    db_path: Path | str | None = None,
) -> bool:
    """
    Met à jour le statut du prospect ainsi que le texte et la décision humaine
    du dernier brouillon généré (Human-in-the-Loop).
    """
    if nouveau_statut not in STATUTS_VALIDES:
        raise ValueError(f"Statut invalide : {nouveau_statut}")

    init_db(db_path)
    decision_finale = decision_humaine or nouveau_statut

    with get_connection(db_path) as conn:
        if _utiliser_postgres(db_path):
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE prospects SET statut = %s WHERE id = %s;",
                    (nouveau_statut, int(prospect_id)),
                )
                if cur.rowcount == 0:
                    return False
                cur.execute(
                    """
                    SELECT id, brouillon_genere
                    FROM journal_generations
                    WHERE prospect_id = %s
                    ORDER BY id DESC
                    LIMIT 1;
                    """,
                    (int(prospect_id),),
                )
                derniere_gen = cur.fetchone()
                if derniere_gen:
                    texte_final = (
                        brouillon_edite.strip()
                        if brouillon_edite is not None
                        else derniere_gen["brouillon_genere"]
                    )
                    cur.execute(
                        """
                        UPDATE journal_generations
                        SET brouillon_genere = %s, decision_humaine = %s
                        WHERE id = %s;
                        """,
                        (texte_final, decision_finale, derniere_gen["id"]),
                    )
                return True

        curseur = conn.execute(
            "UPDATE prospects SET statut = ? WHERE id = ?;",
            (nouveau_statut, int(prospect_id)),
        )
        if curseur.rowcount == 0:
            return False

        derniere_gen_sq = conn.execute(
            """
            SELECT id, brouillon_genere
            FROM journal_generations
            WHERE prospect_id = ?
            ORDER BY id DESC
            LIMIT 1;
            """,
            (int(prospect_id),),
        ).fetchone()

        if derniere_gen_sq:
            texte_final = (
                brouillon_edite.strip()
                if brouillon_edite is not None
                else derniere_gen_sq["brouillon_genere"]
            )
            conn.execute(
                """
                UPDATE journal_generations
                SET brouillon_genere = ?, decision_humaine = ?
                WHERE id = ?;
                """,
                (texte_final, decision_finale, derniere_gen_sq["id"]),
            )
        return True


# ============================================================================
# PORTABILITÉ (JSON / CSV) ET DROIT À L'EFFACEMENT (PURGE RGPD)
# ============================================================================


def exporter_crm_json(db_path: Path | str | None = None) -> str:
    """Exporte l'intégralité du CRM et de ses journaux au format JSON structuré."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        if _utiliser_postgres(db_path):
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM prospects ORDER BY id ASC;")
                prospects = [dict(r) for r in cur.fetchall()]
                cur.execute("SELECT * FROM journal_generations ORDER BY id ASC;")
                generations = [dict(r) for r in cur.fetchall()]
                cur.execute("SELECT * FROM base_connaissances ORDER BY id ASC;")
                offres = [dict(r) for r in cur.fetchall()]
        else:
            prospects = [
                dict(r)
                for r in conn.execute("SELECT * FROM prospects ORDER BY id ASC;").fetchall()
            ]
            generations = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM journal_generations ORDER BY id ASC;"
                ).fetchall()
            ]
            offres = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM base_connaissances ORDER BY id ASC;"
                ).fetchall()
            ]

    infos_bdd = infos_moteur_bdd(db_path)
    charge_utile = {
        "date_export": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "moteur_stockage": f"{infos_bdd['moteur']} ({infos_bdd['region']})",
        "finalite": "Portabilité des données B2B et auditabilité (RGPD Art. 20)",
        "nb_prospects": len(prospects),
        "prospects": prospects,
        "journal_generations": generations,
        "base_connaissances": offres,
    }
    return json.dumps(charge_utile, ensure_ascii=False, indent=2)


def exporter_crm_csv(db_path: Path | str | None = None) -> str:
    """Exporte la vue consolidée des prospects et décisions humaines au format CSV."""
    lignes = lister_prospects(db_path=db_path)
    tampon = io.StringIO()
    colonnes = [
        "id",
        "nom",
        "poste",
        "entreprise",
        "secteur",
        "email",
        "actualite_source",
        "url_source",
        "statut",
        "decision_humaine",
        "date_generation",
        "sources_citees",
        "brouillon_genere",
    ]
    ecrivain = csv.DictWriter(tampon, fieldnames=colonnes, extrasaction="ignore")
    ecrivain.writeheader()
    for ligne in lignes:
        ecrivain.writerow({cle: (ligne.get(cle) or "") for cle in colonnes})
    return tampon.getvalue()


def purger_prospect(prospect_id: int, db_path: Path | str | None = None) -> bool:
    """
    Droit à l'effacement (RGPD Art. 17) : supprime définitivement un contact
    ainsi que tous ses brouillons associés grâce à `ON DELETE CASCADE`.
    """
    init_db(db_path)
    with get_connection(db_path) as conn:
        if _utiliser_postgres(db_path):
            with conn.cursor() as cur:
                cur.execute("DELETE FROM prospects WHERE id = %s;", (int(prospect_id),))
                return cur.rowcount > 0
        curseur = conn.execute("DELETE FROM prospects WHERE id = ?;", (int(prospect_id),))
        return curseur.rowcount > 0


def purger_tous_prospects(db_path: Path | str | None = None) -> int:
    """
    Purge globale de la base CRM (`prospects` et `journal_generations` en cascade),
    tout en conservant le catalogue interne `base_connaissances` de la PME.
    """
    init_db(db_path)
    with get_connection(db_path) as conn:
        if _utiliser_postgres(db_path):
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS n FROM prospects;")
                nb_avant = int(cur.fetchone()["n"])
                cur.execute("TRUNCATE TABLE prospects RESTART IDENTITY CASCADE;")
                return nb_avant

        nb_avant_sq = conn.execute("SELECT COUNT(*) FROM prospects;").fetchone()[0]
        conn.execute("DELETE FROM prospects;")
        conn.execute(
            "DELETE FROM sqlite_sequence WHERE name IN ('prospects', 'journal_generations');"
        )
        return int(nb_avant_sq)
