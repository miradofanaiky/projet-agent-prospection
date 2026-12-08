# Agent IA de Prospection Commerciale B2B (PME) — v2 : Protocole MCP, PostgreSQL Cloud UE & Serveur en ligne

Application complète d'assistance à la prospection commerciale B2B conçue pour le **directeur commercial (front office)** d'une PME de conseil digital (*HexaConseil Digital*).

Cette **version `v2`** (la version initiale locale `v1.0.0` demeure archivée sur la branche Git `v1` et dans la Release `v1.0.0`) fait évoluer l'architecture vers un déploiement **Cloud conforme RGPD / AI Act** :
1. **Serveur MCP officiel (`mcp_server.py`, SDK Python `mcp` v2)** exposant 4 *Tools*, 2 *Resources* et 1 *Prompt* standardisés.
2. **Base de données PostgreSQL Cloud en Union Européenne (`database.py`, Supabase `eu-west-1` Irlande)** sécurisée par **Row-Level Security (RLS)**, indexation des clés étrangères et journalisation d'audit persistée en base (`journal_audit_mcp`).
3. **Client MCP & Agent Google Gemini (`agent.py`, SDK `google-genai`)** découvrant dynamiquement les outils via `mcp.Client`, avec `store=False` (*Zero Data Retention*) et principe du moindre privilège.
4. **Expédition réelle automatique après validation humaine** : dès le clic du responsable commercial sur *« Contrôle humain : Valider et envoyer l'e-mail (MCP) »*, l'outil MCP `envoyer_email_prospect_valide` nettoie les annotations internes, insère la mention d'opposition RGPD (« STOP ») et expédie réellement le courriel en TLS (Gmail *Mot de passe d'application* ou API HTTPS Brevo).
5. **Contrôle d'accès RGPD en ligne (`APP_PASSWORD`)** verrouillant l'interface Streamlit publiée sur le Web.

---

## 1. Structure du projet (`v2`)

```text
projet-agent-prospection/
├── app.py                        # Interface Streamlit sécurisée (portail RGPD, 3 onglets, inspecteur MCP)
├── mcp_server.py                 # Serveur MCP officiel (4 Tools, 2 Resources, 1 Prompt, stdio & HTTP)
├── agent.py                      # Client MCP officiel + Orchestrateur Gemini (store=False, anti-hallucination)
├── database.py                   # Couche PostgreSQL Cloud (Supabase UE + RLS) avec repli SQLite3 hors-ligne
├── test_golden_set.py            # Campagne automatisée Golden Set (8 prospects + tests MCP & RGPD)
├── Dockerfile                    # Image Docker prête pour Google Cloud Run / Render
├── requirements.txt              # Dépendances (streamlit, google-genai, python-dotenv, mcp, psycopg)
├── .env.example                  # Modèle des variables secrètes (.env local ou Secrets Cloud)
└── data/ & docs/                 # Jeux CSV de test + Livrables RGPD, AIPD, Schéma BDD et Rapport
```

---

## 2. Installation et exécution locale

```bash
pip install -r requirements.txt
streamlit run app.py
```

Pour lancer également le serveur MCP de manière autonome (compatible Claude Desktop, Cursor, Antigravity) :
```bash
python mcp_server.py          # Mode transport stdio
python mcp_server.py --http   # Mode réseau Streamable HTTP (/mcp)
```

---

## 3. Déploiement sur un Serveur en ligne (Streamlit Community Cloud / Cloud Run)

1. Connectez votre dépôt GitHub (`branche v2`) sur **https://share.streamlit.io** (fichier principal : `app.py`).
2. Dans **Advanced settings -> Secrets**, collez vos variables au format TOML :
   ```toml
   GEMINI_API_KEY = "votre_cle_gemini"
   DATABASE_URL = "postgresql://postgres.projet:motdepasse@aws-0-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require"
   APP_PASSWORD = "votre_mot_de_passe_site"
   SMTP_HOST = "smtp.gmail.com"
   SMTP_PORT = "587"
   SMTP_USER = "votre.adresse@gmail.com"
   SMTP_PASSWORD = "vos16lettresapppassword"
   SMTP_FROM_NAME = "Direction Commerciale - HexaConseil Digital"
   ```
3. Cliquez sur **Deploy** : l'application est immédiatement accessible en HTTPS et protégée par `APP_PASSWORD`.
