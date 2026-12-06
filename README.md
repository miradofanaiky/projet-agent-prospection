# Agent IA de Prospection Commerciale B2B (PME) — Contrôle Humain & Conformité RGPD / AI Act

Prototype universitaire complet d'assistant d'aide à la rédaction commerciale B2B conçu pour le **directeur commercial (front office)** d'une PME de conseil digital (*HexaConseil Digital*).

L'application combine une base CRM locale **SQLite3** strictement minimisée, une interface **Streamlit** accessible à faible friction, et un agent **Google Gemini** utilisant le **Function Calling** (`tools`) pour ancrer chaque brouillon sur deux sources vérifiables (actualité externe du prospect + document d'offre interne de la PME), sous **contrôle humain obligatoire (*Human-in-the-Loop*)** et **sans aucun envoi automatique d'e-mail**.

---

## 1. Structure du projet

```text
projet-agent-prospection/
├── app.py                        # Interface Streamlit accessible (3 onglets, contrôle humain)
├── database.py                   # Modélisation SQLite (3 tables), CRUD, export JSON/CSV, purge RGPD
├── agent.py                      # Agent IA Gemini (Function Calling, anti-hallucination, logs)
├── test_golden_set.py            # Campagne de tests automatisés sur le Golden Set (8 prospects)
├── requirements.txt              # Dépendances Python (streamlit, google-genai, python-dotenv)
├── .env.example                  # Modèle de fichier d'environnement pour GEMINI_API_KEY
├── README.md                     # Guide d'installation, de configuration et d'utilisation
├── data/
│   └── golden_set_prospects.csv  # 8 prospects B2B fictifs (6 standards + 2 cas limites)
└── docs/
    ├── mini_rapport.md           # Rapport d'architecture, UX, RGPD et AI Act (équiv. 4 pages)
    ├── schema_bdd.md             # Schéma Entités-Relations (Mermaid erDiagram) + MLD & minimisation
    ├── registre_rgpd.md          # Registre des activités de traitement (Article 30 RGPD)
    ├── aipd_simplifiee.md        # Analyse d'impact simplifiée (AIPD) & mesures techniques
    └── resultats_golden_set.md   # Résultats générés automatiquement par test_golden_set.py
```

*(À l'exécution, la base locale `agent_pme.db` et le journal local `audit_agent.log` sont créés automatiquement à la racine de `projet-agent-prospection/`.)*

---

## 2. Prérequis et installation

1. **Python 3.10+** installé sur le poste.
2. Ouvrir un terminal dans le dossier `projet-agent-prospection/` :

```bash
cd projet-agent-prospection
pip install -r requirements.txt
```

---

## 3. Configuration de la clé API Gemini (`.env`) et Mode Démonstration

### Activer l'API Gemini réelle
1. Copiez le fichier modèle `.env.example` sous le nom `.env` à la racine de `projet-agent-prospection/` :
   ```bash
   cp .env.example .env
   ```
   *(Sous Windows PowerShell : `Copy-Item .env.example .env`)*
2. Ouvrez `.env` et collez votre clé Google AI Studio sur la ligne :
   ```env
   GEMINI_API_KEY=AIzaSyVotreCleReelleIci
   ```

> **Note technique sur le modèle Gemini (2026)** : Le modèle `gemini-2.5-flash` mentionné dans le cahier des charges initial étant désormais déprécié dans le SDK officiel `google-genai >= 2.25.0`, `agent.py` utilise son remplaçant actif **`gemini-3.8-flash`** via l'API `client.interactions.create(...)` avec `store=False` (*Zero Data Retention* côté serveur) et `thinking_level="low"` pour garantir une fidélité factuelle maximale.

### Tester sans clé API (Mode Démonstration Local)
Si le fichier `.env` est absent ou contient encore `GEMINI_API_KEY=votre_cle_ici`, l'application **ne plante pas** : elle affiche un bandeau d'information explicite et active le **Mode Démonstration Local**, qui exécute réellement les deux outils SQLite (`lire_fiche_prospect` et `consulter_offre_pme`), applique les règles anti-hallucination et alimente `audit_agent.log`.

---

## 4. Exécution des tests automatisés (« Golden Set »)

Pour lancer la vérification des 8 prospects (dont le cas secteur hors catalogue *Viticulture* et le cas sans actualité *Aucune actualité récente connue*) ainsi que les contrôles RGPD (portabilité et purge en cascade) :

```bash
python test_golden_set.py
```

Ce script met automatiquement à jour le tableau de preuve dans `docs/resultats_golden_set.md`.

---

## 5. Lancement de l'interface web locale

```bash
streamlit run app.py
```

Parcours recommandé dans l'application :
1. **Barre latérale gauche** : Cochez la case obligatoire de certification de mandat légitime B2B pour débloquer l'import CSV, puis importez `data/golden_set_prospects.csv`.
2. **Onglet 1 — Prospection & Contrôle humain** : Filtrez les fiches, cliquez sur *« Vérifier la source externe »*, puis sur *« Lancer l'agent IA »*. Relisez ou modifiez le brouillon directement dans la carte, inspectez l'encadré des sources citées, puis cliquez sur *« Contrôle humain : Valider l'envoi »* :
   - **Si un serveur SMTP est configuré** dans `.env` (ou depuis le menu latéral *Configurer l'envoi SMTP direct*), l'e-mail nettoyé des annotations internes (`[SIGNALEMENT REVUE]` et `SOURCES VÉRIFIABLES`) et complété de la mention légale d'opposition B2B (« STOP ») est expédié immédiatement en TLS/SSL.
   - **Dans tous les cas**, trois boutons d'ouverture pré-remplie en 1 clic (**Messagerie `mailto:`**, **Gmail Web**, **Outlook Web**) ainsi qu'un bloc de copie propre s'affichent sous la carte validée.
3. **Onglet 2 — Base de connaissances PME** : Consultez les 4 offres pré-remplies associées au `Catalogue_Offres_2026.pdf`, ajoutez une offre ou supprimez-en une.
4. **Onglet 3 — Conformité, Logs & Portabilité** : Inspectez `audit_agent.log`, téléchargez l'export complet du CRM en **JSON** ou **CSV**, ou exécutez une purge globale des prospects.
