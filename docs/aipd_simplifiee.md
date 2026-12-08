# Analyse d'Impact relative à la Protection des Données — AIPD Simplifiée (v2 Cloud UE & MCP)

**Référence réglementaire** : Article 35 du RGPD & méthodologie PIA de la CNIL, croisée avec le Règlement européen sur l'IA (*AI Act*, UE 2024/1689).  
**Périmètre analysé** : Version `v2` déployée en ligne (Interface Streamlit sécurisée + Serveur MCP officiel + PostgreSQL Supabase UE `eu-west-1` + Expédition TLS après validation humaine).

---

## 1. Évolution du contexte entre la `v1` (locale) et la `v2` (Cloud & MCP)

Le passage d'un prototype mono-poste local (`SQLite`) à une architecture distribuée accessible en ligne introduit deux nouveaux vecteurs de risque qui ont fait l'objet de mesures d'ingénierie *Privacy & Security by Design* dès la conception de la `v2` :
1. **L'exposition réseau de l'interface et de la base de données** (compensée par le portail `APP_PASSWORD`, le chiffrement TLS `sslmode=require`, l'hébergement en **Irlande `eu-west-1`** et le verrouillage **RLS** de PostgreSQL).
2. **La capacité d'action réelle du serveur MCP** disposant désormais d'un outil d'expédition d'e-mails (compensée par une séparation stricte des privilèges MCP et un verrou transactionnel *Human-in-the-Loop* en base de données).

---

## 2. Cartographie et traitement technique des risques (v2)

| ID | Risque redouté | Risque brut | Garde-fous techniques codés dans la v2 (`mcp_server.py`, `database.py`, `agent.py`, `app.py`) | Risque résiduel |
|---|---|---|---|---|
| **R1** | **Accès non autorisé au CRM publié sur un serveur en ligne** | **Critique** | 1. Portail d'authentification obligatoire (`APP_PASSWORD` vérifié via `hmac.compare_digest` dans `app.py`).<br>2. Activation de `ROW LEVEL SECURITY` (`rowsecurity = true`) sur les 4 tables Supabase et `REVOKE ALL` sur les rôles publics `anon` / `authenticated`.<br>3. Secrets stockés hors dépôt Git (`.gitignore` + coffre *Secrets* de l'hébergeur). | **Faible** |
| **R2** | **Envoi autonome non désiré d'un e-mail par l'agent IA via MCP** | **Élevé** | 1. **Moindre privilège MCP** : lors de la génération, `agent.py` filtre `list_tools()` et ne transmet à Gemini que `lire_fiche_prospect` et `consulter_offre_pme`.<br>2. **Double clé dans `mcp_server.py`** : l'outil `envoyer_email_prospect_valide` vérifie en base PostgreSQL que `statut == 'VALIDE_HUMAIN'` et rejette tout appel non validé (`BLOCAGE_HITL_AI_ACT`, testé automatiquement dans `test_golden_set.py`).<br>3. Blocage anti-rebond automatique des domaines fictifs `*-exemple.fr`. | **Très faible** |
| **R3** | **Hallucination commerciale ou envoi de notes internes au prospect** | **Élevé** | 1. Forçage d'appel des 2 outils MCP (`tool_choice="any"`), repli sur l'*Offre Générale* et encart `[SIGNALEMENT REVUE]` sur actualité vide.<br>2. Nettoyage déterministe `preparer_email_propre()` retirant `[SIGNALEMENT REVUE]` et `SOURCES VÉRIFIABLES` avant expédition et ajoutant la mention d'opposition RGPD « STOP ». | **Faible** |
| **R4** | **Fuite d'adresse e-mail vers le LLM ou perte des logs au redémarrage du conteneur Cloud** | **Modéré à Élevé** | 1. L'outil MCP `lire_fiche_prospect` supprime le champ `email` du JSON transmis à Gemini.<br>2. Appel API Gemini avec `store=False` (zéro conservation serveur).<br>3. Persistance des traces d'audit dans la table PostgreSQL `journal_audit_mcp` en région UE (`eu-west-1`). | **Faible** |

---

## 3. Conclusion de conformité v2

L'architecture `v2` démontre qu'il est possible de déployer un **Serveur MCP en ligne connecté à une base Cloud et à un vrai canal d'envoi d'e-mails** sans sacrifier ni la conformité RGPD ni le principe *Human-in-the-Loop* de l'AI Act : le protocole MCP sert précisément de **couche de gouvernance auditable** entre le modèle génératif et le système d'information de l'entreprise.
