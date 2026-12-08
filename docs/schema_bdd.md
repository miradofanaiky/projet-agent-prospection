# Modélisation de la Base de Données Cloud v2 (`PostgreSQL Supabase UE` & `MCP`)

Ce document présente l'architecture relationnelle `v2` implémentée dans `database.py` sur **PostgreSQL managé (Supabase, région Union Européenne `eu-west-1` Irlande)**, sécurisée par **Row-Level Security (RLS)** et interrogée via le **Serveur MCP officiel (`mcp_server.py`)**. Un repli automatique SQLite3 est conservé pour les tests unitaires hors-ligne.

---

## 1. Schéma Entités-Relations v2 (Diagramme Mermaid)

```mermaid
erDiagram
    BASE_CONNAISSANCES {
        BIGINT id PK "Identité auto-générée"
        TEXT secteur_cible "Secteur visé (ex: Transport & Logistique, Offre Générale)"
        TEXT nom_offre "Intitulé officiel de l'offre commerciale PME"
        TEXT argumentaire "Périmètre factuel autorisé à la rédaction"
        TEXT document_source "Référence interne exacte (ex: Catalogue_Offres_2026.pdf - p.9)"
    }

    PROSPECTS {
        BIGINT id PK "Identité auto-générée"
        TEXT nom "Prénom et nom du contact professionnel B2B"
        TEXT poste "Fonction exercée dans l'entreprise cible"
        TEXT entreprise "Raison sociale de l'organisation"
        TEXT secteur "Secteur d'activité déclaré du prospect"
        TEXT email UK "Adresse professionnelle B2B unique (filtrée par MCP lors de la rédaction)"
        TEXT actualite_source "Fait d'actualité public vérifiable (ou mention d'absence)"
        TEXT url_source "Lien HTTP(S) de vérification de la source externe"
        TEXT statut "A_TRAITER | EN_ATTENTE_CONTROLE | VALIDE_HUMAIN | REJETE"
    }

    JOURNAL_GENERATIONS {
        BIGINT id PK "Identité auto-générée"
        BIGINT prospect_id FK "Référence vers PROSPECTS.id (ON DELETE CASCADE + Index)"
        BIGINT offre_id FK "Référence vers BASE_CONNAISSANCES.id (ON DELETE SET NULL + Index)"
        TEXT brouillon_genere "Texte soumis au contrôle humain (éditable en revue)"
        TEXT sources_citees "Couple structuré : URL externe + document interne PME"
        TEXT decision_humaine "EN_ATTENTE_CONTROLE | VALIDE_HUMAIN | VALIDE_ET_ENVOYE_MCP | REJETE"
        TEXT date_creation "Horodatage ISO 8601"
    }

    JOURNAL_AUDIT_MCP {
        BIGINT id PK "Identité auto-générée"
        TEXT horodatage "Horodatage ISO 8601"
        BIGINT prospect_id "Identifiant du prospect concerné"
        TEXT action "GENERATION_MCP | ENVOI_REEL_MCP_SUCCES | ENVOI_MCP_BLOQUE_DOMAINE_FICTIF"
        TEXT outils_mcp "Liste exacte des Tools MCP invoqués (mcp://...)"
        TEXT details "Trace complète d'audit anti-hallucination (persiste aux redémarrages Cloud)"
    }

    PROSPECTS ||--o{ JOURNAL_GENERATIONS : "fait l'objet de (CASCADE)"
    BASE_CONNAISSANCES |o--o{ JOURNAL_GENERATIONS : "ancre factuellement (SET NULL)"
```

---

## 2. Sécurité Cloud PostgreSQL & Bonnes Pratiques Supabase

1. **Row-Level Security (RLS) activé sur 100 % des tables (`rowsecurity = true`)** :
   - `ALTER TABLE ... ENABLE ROW LEVEL SECURITY;` est appliqué sur `base_connaissances`, `prospects`, `journal_generations` et `journal_audit_mcp`.
   - Les privilèges des rôles publics PostgREST (`anon` et `authenticated`) sont explicitement révoqués (`REVOKE ALL`) : aucune donnée ne peut être interrogée depuis Internet via une clé publique REST ; seul le **Serveur MCP backend** authentifié en TLS (`sslmode=require`) accède aux tables.
2. **Indexation explicite des clés étrangères** :
   - Contrairement aux clés primaires, PostgreSQL n'indexe pas automatiquement les colonnes de clés étrangères. Deux index (`idx_journal_gen_prospect_id` et `idx_journal_gen_offre_id`) garantissent des performances constantes lors des jointures et des purges RGPD `ON DELETE CASCADE`.
3. **Persistance Cloud des journaux d'audit (`journal_audit_mcp`)** :
   - Sur un serveur Cloud (Streamlit Cloud / Cloud Run / Render), le système de fichiers local du conteneur est éphémère. La table `journal_audit_mcp` garantit la conservation intègre des preuves d'appels d'outils MCP et des décisions humaines.
