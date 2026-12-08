# Registre des Activités de Traitement v2 (RGPD Art. 30 — Architecture Cloud UE & MCP)

**Entité de référence** : *HexaConseil Digital SAS* (PME de conseil en transformation numérique B2B, Lyon)  
**Nom du traitement** : Plateforme Web sécurisée et Serveur MCP d'assistance IA à la prospection commerciale B2B sous contrôle humain  
**Version** : Version 2.0 (Cloud PostgreSQL UE & Model Context Protocol) — Décembre 2026

---

## 1. Fiche synthétique du registre (Article 30 du RGPD)

| Rubrique réglementaire | Description détaillée applicable à la version v2 |
|---|---|
| **1. Responsable du traitement** | Direction Générale d'*HexaConseil Digital SAS*, représentée opérationnellement par le Directeur Commercial (*front office*). Contact DPO : `dpo@hexaconseil-exemple.fr`. |
| **2. Finalité(s) du traitement** | 1. Centraliser dans une base PostgreSQL sécurisée en Union Européenne des contacts professionnels B2B qualifiés.<br>2. Exposer via un **Serveur MCP standardisé** des outils bornés de lecture minimisée et d'expédition.<br>3. Assister le directeur commercial dans la rédaction de brouillons courts et sourcés, puis expédier le courriel **uniquement après validation humaine unitaire** (*Human-in-the-Loop*). |
| **3. Base légale (Art. 6 RGPD & doctrine CNIL B2B)** | **Intérêt légitime** (Article 6.1.f du RGPD) conforme au cadre CPCE art. L.34-5 :<br>- Sollicitation en rapport direct avec la fonction professionnelle de la personne.<br>- Certification préalable obligatoire du **mandat légitime B2B** avant tout import CSV.<br>- Insertion automatique par le serveur MCP de la mention d'opposition immédiate (**« STOP »**) au bas de chaque courriel envoyé. |
| **4. Catégories de données minimisées** | - Identité professionnelle : `nom`, `poste`, `entreprise`, `secteur`.<br>- Coordonnée B2B : `email` (stocké chiffré dans PostgreSQL UE, **exclu de la réponse de l'outil MCP `lire_fiche_prospect`** transmise au LLM Gemini).<br>- Contexte public : `actualite_source`, `url_source`.<br>- Traces de gouvernance : `statut`, `brouillon_genere`, `decision_humaine` et `journal_audit_mcp`. |
| **5. Sous-traitants & Localisation géographique** | 1. **Base de données Cloud** : *Supabase Inc.* — Instance PostgreSQL hébergée en **Union Européenne (`eu-west-1`, Irlande)**, connexion chiffrée TLS (`sslmode=require`) et Row-Level Security (`RLS`) actif.<br>2. **Moteur d'inférence IA** : *Google Cloud / Gemini API* (`google-genai`), appelé en mode sans rétention serveur (**`store=False`**) et sans transmission de l'adresse e-mail.<br>3. **Hébergement applicatif HTTPS** : Serveur Web protégé par authentification applicative (`APP_PASSWORD`).<br>4. **Canal d'expédition** : Serveur SMTP TLS authentifié par Mot de passe d'application dédié (ou API HTTPS Brevo UE), déclenché uniquement sur action humaine. |
| **6. Durées de conservation** | - Prospects actifs : **12 mois maximum** après le dernier échange, puis purge.<br>- Prospects opposés ou hors cible : effacement immédiat via le bouton *« Purger ce contact (RGPD) »* (`ON DELETE CASCADE`).<br>- Journal d'audit MCP (`journal_audit_mcp`) : rotation trimestrielle (90 jours). |
| **7. Mesures de sécurité (Art. 32 RGPD)** | - **Contrôle d'accès en ligne** : portail par mot de passe (`APP_PASSWORD`, comparaison en temps constant `hmac.compare_digest`) bloquant tout accès public.<br>- **Isolation PostgreSQL** : `ENABLE ROW LEVEL SECURITY` sur les 4 tables + `REVOKE ALL` sur les rôles publics `anon`/`authenticated`.<br>- **Séparation des privilèges MCP** : l'agent IA de rédaction n'a accès qu'aux outils MCP de lecture ; l'outil MCP d'envoi vérifie en base `statut == 'VALIDE_HUMAIN'`.<br>- **Secrets hors code** : variables isolées dans `.env` / gestionnaire de *Secrets* Cloud. |

---

## 2. Exercice effectif des droits RGPD dans l'interface v2

- **Accès & Portabilité (Art. 15 & 20)** : téléchargement instantané en **JSON** et **CSV** depuis l'Onglet 3.
- **Rectification (Art. 16)** : édition libre du brouillon en ligne et mise à jour sans doublon par adresse e-mail.
- **Effacement & Opposition (Art. 17 & 21)** : purge unitaire en cascade sur chaque carte prospect (Onglet 1) et purge globale `TRUNCATE ... CASCADE` (Onglet 3).
