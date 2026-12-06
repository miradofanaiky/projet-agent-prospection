# Modélisation de la Base de Données Locale (`agent_pme.db`)

Ce document présente l'architecture relationnelle implémentée dans `database.py` (SQLite 3), le Modèle Logique de Données (MLD), les règles d'intégrité référentielle et la justification du principe de **minimisation des données** (Article 5.1.c du RGPD).

---

## 1. Schéma Entités-Relations (Diagramme Mermaid)

```mermaid
erDiagram
    BASE_CONNAISSANCES {
        INTEGER id PK "Identifiant auto-incrémenté"
        TEXT secteur_cible "Secteur visé (ex: Transport & Logistique, Offre Générale)"
        TEXT nom_offre "Intitulé officiel de l'offre commerciale PME"
        TEXT argumentaire "Périmètre factuel autorisé à la rédaction"
        TEXT document_source "Référence interne exacte (ex: Catalogue_Offres_2026.pdf - p.9)"
    }

    PROSPECTS {
        INTEGER id PK "Identifiant auto-incrémenté"
        TEXT nom "Prénom et nom du contact professionnel B2B"
        TEXT poste "Fonction exercée dans l'entreprise cible"
        TEXT entreprise "Raison sociale ou enseigne de l'organisation"
        TEXT secteur "Secteur d'activité déclaré du prospect"
        TEXT email UK "Adresse professionnelle B2B unique (conservée en local)"
        TEXT actualite_source "Fait d'actualité public vérifiable (ou mention d'absence)"
        TEXT url_source "Lien HTTP(S) de vérification de la source externe"
        TEXT statut "A_TRAITER | EN_ATTENTE_CONTROLE | VALIDE_HUMAIN | REJETE"
    }

    JOURNAL_GENERATIONS {
        INTEGER id PK "Identifiant auto-incrémenté de la trace"
        INTEGER prospect_id FK "Référence vers PROSPECTS.id (ON DELETE CASCADE)"
        INTEGER offre_id FK "Référence vers BASE_CONNAISSANCES.id (ON DELETE SET NULL)"
        TEXT brouillon_genere "Texte soumis au contrôle humain (éditable en revue)"
        TEXT sources_citees "Couple structuré : URL externe + document interne PME"
        TEXT decision_humaine "EN_ATTENTE_CONTROLE | VALIDE_HUMAIN | REJETE"
        TEXT date_creation "Horodatage ISO 8601 de la génération"
    }

    PROSPECTS ||--o{ JOURNAL_GENERATIONS : "fait l'objet de (CASCADE)"
    BASE_CONNAISSANCES |o--o{ JOURNAL_GENERATIONS : "ancre factuellement (SET NULL)"
```

---

## 2. Modèle Logique de Données (MLD Relationnel)

- **`base_connaissances`** (`id`, `secteur_cible`, `nom_offre`, `argumentaire`, `document_source`)
  - Clé primaire : `id`.
  - Pré-remplie à l'initialisation avec **4 offres réalistes** couvrant *Conseil IT & Logiciel* (`p.4`), *Transport & Logistique* (`p.9`), *Industrie & BTP* (`p.14`) et *Offre Générale* (`p.2`).
- **`prospects`** (`id`, `nom`, `poste`, `entreprise`, `secteur`, `email` [UNIQUE], `actualite_source`, `url_source`, `statut` [CHECK])
  - Clé primaire : `id`.
  - Contrainte d'unicité sur `email` afin d'éviter la duplication de fiches lors d'imports CSV successifs (`INSERT OR IGNORE`).
  - Contrainte de domaine `CHECK` sur `statut` restreignant les valeurs à `'A_TRAITER'`, `'EN_ATTENTE_CONTROLE'`, `'VALIDE_HUMAIN'` et `'REJETE'`.
- **`journal_generations`** (`id`, `#prospect_id`, `#offre_id`, `brouillon_genere`, `sources_citees`, `decision_humaine`, `date_creation`)
  - Clé primaire : `id`.
  - Clé étrangère `#prospect_id` référençant `prospects(id)` avec **`ON DELETE CASCADE`**.
  - Clé étrangère `#offre_id` référençant `base_connaissances(id)` avec **`ON DELETE SET NULL`** (permet au directeur commercial de retirer une ancienne offre du catalogue dans l'Onglet 2 sans corrompre l'historique d'audit des brouillons déjà produits).

> **Point technique critique sous SQLite** : Par défaut, SQLite désactive le contrôle des clés étrangères à l'ouverture d'une connexion. Le gestionnaire de contexte `get_connection()` dans `database.py` exécute donc systématiquement `PRAGMA foreign_keys = ON;` à chaque connexion avant toute requête SQL.

---

## 3. Justification de la minimisation des données (RGPD Art. 5.1.c)

Le schéma exclut délibérément toute donnée superflue ou intrusive que l'on retrouve fréquemment dans les CRM commerciaux surdimensionnés :

| Catégorie d'attribut | Décision de modélisation | Justification métier et RGPD |
|---|---|---|
| `nom`, `poste`, `entreprise`, `secteur` | **Conservé** | Strictement indispensable pour vérifier l'adéquation B2B entre les missions professionnelles de l'interlocuteur et l'offre de la PME (exigence CNIL pour la prospection B2B). |
| `email` | **Conservé en local uniquement** | Nécessaire au cadre commercial après validation manuelle, mais **exclu du JSON retourné par `lire_fiche_prospect()` au LLM externe** (*Privacy by Design*). |
| `actualite_source`, `url_source` | **Conservé** | Indispensable à la lutte contre les hallucinations et à la vérification manuelle en un clic (*« Vérifier la source externe »*). |
| Téléphone mobile direct, âge, genre, photo, profil psychologique, réseaux sociaux privés | **Exclu** | Données disproportionnées au regard de la finalité de premier contact professionnel par courriel. |
| Scoring comportemental automatisé, tracking d'ouverture invisible (pixel espion) | **Exclu** | Prévient tout profilage intrusif et maintient une gouvernance *Human-in-the-Loop* transparente. |

---

## 4. Garanties techniques d'effacement et de portabilité

1. **Droit à l'effacement unitaire (`purger_prospect`)** : Un simple `DELETE FROM prospects WHERE id = ?` déclenche automatiquement la destruction immédiate de tous les brouillons rattachés dans `journal_generations` via `ON DELETE CASCADE`, ne laissant aucun enregistrement orphelin contenant le nom du prospect dans la base SQLite.
2. **Purge globale (`purger_tous_prospects`)** : Efface en une transaction atomique toutes les lignes de `prospects` et `journal_generations` et réinitialise les compteurs `sqlite_sequence`, tout en préservant le patrimoine documentaire non personnel de la PME (`base_connaissances`).
3. **Portabilité (`exporter_crm_json` / `exporter_crm_csv`)** : Restitue l'intégralité des tables dans des formats standards, ouverts et interopérables (UTF-8).
