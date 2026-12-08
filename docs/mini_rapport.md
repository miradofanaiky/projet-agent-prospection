# Rapport d'Architecture SI & Gouvernance IA : Agent d'Assistance à la Prospection Commerciale B2B sous Contrôle Humain

**Contexte académique** : Projet Systèmes d'Information, Architecture IA & Conformité Réglementaire (RGPD / AI Act)  
**Entreprise cible modélisée** : *HexaConseil Digital SAS* — PME française de conseil en transformation numérique B2B (28 salariés, Lyon)  
**Périmètre fonctionnel** : Poste de travail *front office* du Directeur Commercial — qualification sourcée et préparation encadrée de courriels de premier contact B2B

---

## 1. Présentation du projet et modélisation du Persona métier

### 1.1 Problématique métier d'une PME de conseil B2B
Dans une PME de services numériques de moins de trente collaborateurs, la croissance repose sur la capacité à engager des échanges pertinents avec des décideurs opérationnels (DSI, directeurs industriels, responsables logistiques). Or, la prospection dite *à froid* (*cold outreach*) souffre aujourd'hui d'une double impasse :
1. **L'impasse artisanale** : rechercher l'actualité d'une entreprise cible, identifier la page exacte du catalogue interne correspondant à son secteur et rédiger un message sur mesure exige en moyenne **15 à 20 minutes par prospect**, ce qui grève l'agenda d'un cadre commercial qui assure simultanément les rendez-vous clients et le suivi des propositions.
2. **L'impasse de l'automatisation aveugle** : les plateformes d'envoi massif automatisé produisent des courriels génériques, truffés d'approximations ou d'hallucinations factuelles (« *Félicitations pour votre récente levée de fonds* » adressé à une PME familiale qui n'en a réalisé aucune), dégradant durablement la réputation de l'expéditeur et exposant l'entreprise à des manquements au RGPD.

Le présent projet résout cette tension en concevant un **agent IA sobre, local et vérifiable**, pensé non comme un automate d'expédition, mais comme un **préparateur documentaire soumis au jugement humain**.

### 1.2 Persona détaillé : Julien, 34 ans, Directeur Commercial (*Front Office*)

| Dimension | Caractérisation détaillée du persona |
|---|---|
| **Identité & Parcours** | **Julien Mercier, 34 ans**, diplômé d'école de management, 9 ans d'expérience en vente complexe B2B, Directeur Commercial d'*HexaConseil Digital* depuis 2 ans. Il anime une petite équipe de 2 chargés d'affaires et gère personnellement l'ouverture des comptes stratégiques PME/ETI. |
| **Environnement de travail** | Travaille principalement sur ordinateur portable entre deux rendez-vous clients ; maîtrise les outils bureautiques et CRM standards mais **n'est ni développeur ni juriste spécialisé en protection des données**. |
| **Besoins prioritaires** | - Préparer en moins de 30 minutes chaque matin une dizaine de prises de contact ultra-ciblées et irréprochables sur le fond.<br>- Vérifier d'un coup d'œil la véracité de l'actualité citée et la référence exacte de l'offre interne mobilisée.<br>- Conserver la main sur le style final avant de copier le message dans sa messagerie professionnelle habituelle. |
| **Irritants majeurs (*Pain Points*)** | - Crainte légitime du *faux pas commercial* (citer un projet inexistant ou promettre une compétence que les consultants de la PME ne maîtrisent pas).<br>- Fatigue décisionnelle face aux logiciels complexes multipliant les fenêtres modales (*pop-ups*) de confirmation.<br>- Incertitude sur les règles RGPD (droit à l'effacement lorsqu'un prospect refuse tout contact, preuve de l'intérêt légitime B2B). |
| **Scénario d'usage nominal** | Le lundi à 8 h 30, Julien certifie son mandat légitime B2B et importe un extrait CSV de 8 entreprises identifiées lors de sa veille sectorielle. Sur chaque carte prospect, il ouvre le lien source pour contrôler l'actualité en 10 secondes, lance l'agent IA, ajuste une tournure dans la zone de texte si nécessaire, vérifie l'encadré des sources citées, puis clique sur **« Contrôle humain : Valider l'envoi »** (ou **« Purger ce contact »** si le profil s'avère hors cible). |

---

## 2. Architecture technique et modélisation des données

### 2.1 Choix d'une pile logicielle frugale, locale et souveraine
L'architecture technique privilégie la simplicité d'audit, l'absence de dépendances superflues et le confinement local des données :
- **Python 3 & Streamlit (`app.py`)** : permet de livrer une application web locale réactive, multi-onglets et maintenable sans infrastructure cloud complexe ni serveur externe exposé sur Internet.
- **SQLite 3 natif (`database.py` -> `agent_pme.db`)** : base relationnelle embarquée dans la bibliothèque standard Python. Le schéma se limite strictement à **3 tables normalisées** (`base_connaissances`, `prospects`, `journal_generations`) avec activation systématique de l'intégrité référentielle (`PRAGMA foreign_keys = ON`) à chaque ouverture de connexion et suppression en cascade (`ON DELETE CASCADE`) garantissant l'effectivité technique du droit à l'effacement.
- **Isolation des secrets (`python-dotenv`)** : la clé API est lue exclusivement depuis `.env` (jamais inscrite en dur dans le code source), avec basculement automatique sur un **Mode Démonstration Local** pleinement fonctionnel lorsque la clé est absente, afin de permettre l'audit pédagogique et les tests unitaires hors connexion.

### 2.2 Orchestration de l'agent IA par *Function Calling* (`agent.py`)
Plutôt que d'injecter l'intégralité de la base de données dans un prompt monolithique coûteux et propice aux confusions de contexte, l'agent repose sur le **Function Calling** du SDK officiel `google-genai` (`genai.Client()`).

> **Note d'ingénierie sur la version du modèle et du SDK (2026)** : Le modèle `gemini-2.5-flash` mentionné dans l'énoncé historique étant désormais déprécié au sein du SDK `google-genai >= 2.25.0`, l'implémentation adopte son successeur direct recommandé par Google, **`gemini-3.8-flash`**, interrogé via l'API moderne `client.interactions.create()`. Sur cette génération de modèles où le paramètre `temperature` est déprécié côté serveur, le déterminisme factuel est garanti par la combinaison de `thinking_level="low"`, du mode sans conservation serveur **`store=False`** (*Zero Data Retention*) et du pilotage dynamique de `tool_choice="any"` qui contraint mathématiquement le modèle à interroger ses deux outils SQLite avant de rédiger le moindre mot :
> 1. `lire_fiche_prospect(prospect_id: int) -> str` : extrait les attributs professionnels utiles tout en **filtrant l'adresse e-mail**, qui ne quitte jamais le poste local.
> 2. `consulter_offre_pme(secteur: str) -> str` : associe le secteur du prospect à l'offre correspondante du référentiel interne (ex. `Catalogue_Offres_2026.pdf - p.9`), ou bascule explicitement sur l'**Offre Générale** (`p.2`) lorsque le secteur est inconnu.

---

## 3. Valeur ajoutée métier mesurable

L'intérêt d'un système d'information se juge à son impact concret sur la chaîne de valeur opérationnelle du *front office* :

| Indicateur de performance métier | Prospection manuelle classique | Automatisation massive (« Spam IA ») | Notre Agent IA sourcé (*Human-in-the-Loop*) |
|---|---|---|---|
| **Temps moyen de préparation par prospect** | ~18 min (recherche offre + rédaction de zéro + mise en forme) | < 10 s (aucune vérification humaine) | **~2 min 30 s** (clic agent + contrôle source + validation en ligne) -> **gain de temps de ~86 %** |
| **Ancrage sur le catalogue réel de la PME** | Variable selon la mémoire du commercial | Nul ou approximatif (risque de fausses promesses commerciales) | **100 % traçable** (page exacte du document interne citée en pied de brouillon) |
| **Gestion des fiches incomplètes / hors cible** | Temps perdu à chercher une information inexistante | Hallucination fréquente d'une actualité fictive | **Signalement explicite `[SIGNALEMENT REVUE]`** ou repli honnête sur l'`Offre Générale` |
| **Protection de la réputation du nom de domaine** | Élevée mais faible volume traitable | Très dégradée (plaintes spam, blocage DNS/SPF) | **Maximale** : courriels courts (3-4 phrases), courtois, envoyés manuellement après relecture |

Pour Julien, traiter un lot hebdomadaire de **25 prospects qualifiés** passe ainsi d'environ **7 h 30 de rédaction laborieuse à près d'1 heure de revue stratégique**, libérant plus d'une demi-journée par semaine pour les entretiens de découverte et la négociation avec les clients.

---

## 4. Arbitrages pédagogiques, ergonomiques et d'accessibilité

### 4.1 Pourquoi une posture « Revue / Lint » plutôt qu'une posture autoritaire ou opaque ?
Deux écueils opposés menacent les interfaces d'IA métier :
- **L'écueil permissif (biais d'automatisation)** : si l'agent masque ses incertitudes derrière un texte fluide et flatteur, le commercial pressé valide sans vérifier (*rubber-stamping*).
- **L'écueil autoritaire (blocage punitif)** : si l'interface multiplie les messages d'erreur bloquants dès qu'une actualité manque, l'utilisateur contourne l'outil et retourne rédiger ses courriels sur un agent grand public non sécurisé (*Shadow AI*).

Nous avons donc retenu un **mode « revue / lint » inspiré des outils de qualité logicielle** : lorsque l'actualité est vide (`Aucune actualité récente connue`), l'agent ne bloque pas brutalement Julien et n'invente rien non plus ; il insère un bandeau textuel explicite `[SIGNALEMENT REVUE : ...]` en tête d'un brouillon sobre, puis affiche en dessous un encadré distinct regroupant les **deux sources citées**. Julien comprend immédiatement *pourquoi* le texte est formulé ainsi et décide en professionnel responsable.

### 4.2 Réduction de la friction utilisateur et choix d'accessibilité numérique
L'interface `app.py` applique quatre arbitrages ergonomiques délibérés :
1. **Zéro fenêtre modale répétitive** : la modification du texte s'effectue directement dans le champ `st.text_area` intégré à la carte du prospect, suivie sur **une seule ligne horizontale** des trois décisions possibles (*Valider l'envoi*, *Rejeter*, *Purger ce contact*). Seules les actions engageant la responsabilité légale globale (import CSV initial et purge complète de la base en Onglet 3) requièrent une case de confirmation dédiée.
2. **Contraste visuel élevé (WCAG 2.1 niveau AA/AAA)** : chaque encadré d'information et chaque pastille de statut associe explicitement une teinte de fond claire et une typographie sombre (`#0F172A`, `#14532D`, `#78350F`, `#7F1D1D`) garantissant un ratio de contraste supérieur à **7:1**, quel que soit le thème du navigateur.
3. **Navigation intégrale au clavier** : une règle CSS dédiée renforce l'anneau `:focus-visible` (`outline: 3px solid #1D4ED8`) sur l'ensemble des boutons, liens externes, onglets et zones de saisie pour permettre à un utilisateur naviguant à la touche `Tab` de repérer instantanément l'élément actif.
4. **Double codage sémantique et français clair** : aucun état du workflow ne repose sur la seule couleur (chaque badge affiche un intitulé explicite en français simple sans acronyme technique obscur).

---

## 5. Positionnement au regard de l'AI Act européen et Gouvernance Humaine

### 5.1 Classification dans la pyramide des risques de l'AI Act (Règlement UE 2024/1689)
Au regard du Règlement européen sur l'intelligence artificielle :
- Le système **ne relève pas des pratiques interdites** (Article 5 : aucune manipulation subliminale ni notation sociale).
- Il **ne constitue pas un système d'IA à haut risque** au sens de l'Article 6 et de l'Annexe III (il n'intervient ni dans le recrutement RH, ni dans l'octroi de crédit, ni dans l'accès à des services essentiels, et ne prend aucune décision automatisée sur des personnes physiques).
- Il se positionne dans la catégorie des systèmes à **risque limité soumis à des obligations de transparence (Article 50)** et aux devoirs de maîtrise de l'IA (*AI Literacy*, Article 4). À ce titre, l'interface rappelle en permanence le caractère généré des brouillons, trace localement chaque appel dans `audit_agent.log` (avec interdiction explicite d'utilisation pour l'entraînement externe) et maintient l'humain comme seul émetteur final.

### 5.2 Justification du modèle *Human-in-the-Loop* (HITL) face aux alternatives de gouvernance

| Modèle de supervision | Principe opérationnel | Pertinence pour la prospection B2B d'une PME | Décision d'architecture |
|---|---|---|---|
| **Human-out-of-the-Loop (HOOTL)** | L'agent génère et expédie automatiquement les courriels par SMTP sans intervention humaine. | **Inacceptable** : la moindre hallucination ou erreur de ciblage part directement chez un dirigeant client ; risque élevé d'atteinte à l'image et de non-conformité CPCE/RGPD. | **Écarté** (aucun connecteur d'envoi automatique codé). |
| **Human-on-the-Loop / Human-in-Command (HOTL / HIC)** | L'humain définit les règles globales et supervise un tableau de bord pendant que l'agent exécute les envois par défaut, avec possibilité d'arrêt d'urgence. | **Insuffisant à l'échelle d'une PME de conseil** : en vente complexe B2B à forte valeur unitaire, découvrir une erreur *après* l'envoi d'une vague de 20 courriels cause déjà un préjudice commercial irréversible. | **Complémentaire uniquement** (via la gestion du catalogue en Onglet 2 et l'audit des logs en Onglet 3), mais insuffisant seul. |
| **Human-in-the-Loop (HITL)** | Chaque brouillon unitaire est bloqué à l'état `EN_ATTENTE_CONTROLE` jusqu'à relecture, édition éventuelle et clic explicite d'approbation par le cadre métier. | **Optimal** : préserve 85 % du gain de temps rédactionnel tout en maintenant **100 % de la responsabilité éditoriale et relationnelle** entre les mains du directeur commercial. | **Retenu et imposé par construction**. |

---

## 6. Synthèse des tests anti-hallucination (« Golden Set ») et limites critiques

### 6.1 Enseignements de la campagne automatisée (`test_golden_set.py`)
L'évaluation sur le jeu d'essai `data/golden_set_prospects.csv` (8 prospects fictifs) valide un taux de conformité de **8/8 (100 %)** sur l'ancrage documentaire et de **5/5** sur les mécanismes techniques RGPD (cf. détail complet dans `docs/resultats_golden_set.md`) :
- Sur les **6 cas standards** (*Conseil IT*, *Transport & Logistique*, *Industrie & BTP*), l'agent associe systématiquement la bonne page du `Catalogue_Offres_2026.pdf` et l'URL publique du prospect.
- Sur le **Cas limite n°1 (`Prospect #7 — Viticulture`)**, l'absence d'offre viticole déclenche proprement le repli vers l'*Offre Générale* (`p.2`) sans inventer de référence sectorielle fictive.
- Sur le **Cas limite n°2 (`Prospect #8 — "Aucune actualité récente connue"`)**, le détecteur d'actualité vide force l'insertion de l'avertissement `[SIGNALEMENT REVUE]` à destination de Julien, empêchant toute hallucination compensatoire.

### 6.2 Limites critiques identifiées et perspectives d'évolution responsable
En tant qu'architecte SI, quatre limites structurelles doivent être soulignées avec lucidité :
1. **Dépendance à la fraîcheur du CSV initial** : l'agent ne navigue pas de lui-même sur le Web ouvert pour vérifier si la page `url_source` a été modifiée ou dépubliée depuis la constitution du fichier CSV ; le clic humain sur *« Vérifier la source externe »* demeure donc irremplaçable.
2. **Appariement sectoriel déterministe mais lexical** : `trouver_offre_par_secteur()` repose sur une correspondance normalisée et par mots-clés ; si le catalogue de la PME dépassait une cinquantaine d'offres granulaires, l'ajout d'une recherche sémantique locale (*embeddings*) deviendrait pertinent, à condition de conserver un seuil strict de repli vers l'*Offre Générale*.
3. **Mono-utilisateur SQLite** : parfaitement adapté au poste individuel d'un directeur commercial de PME, SQLite montrerait ses limites d'écriture concurrente si dix commerciaux accédaient simultanément au même fichier partagé (une migration vers PostgreSQL auto-hébergé avec contrôle d'accès par rôles serait alors requise).
4. **Absence de synchronisation bidirectionnelle avec une liste noire centrale** : lorsqu'un contact est purgé via *« Purger ce contact (RGPD) »*, toutes ses traces disparaissent de la base active. En production réelle, l'entreprise devra conserver séparément une empreinte hachée minimale d'opposition (*liste repoussoir*) afin d'éviter qu'un futur import CSV ne réintroduise accidentellement une personne ayant exercé son droit d'opposition (Art. 21 RGPD).

---

## 7. Évolution Architecture `v2` : Protocole MCP, PostgreSQL Cloud UE & Serveur en ligne

Suite aux retours pédagogiques orientant le projet vers une architecture interopérable et accessible à distance, la branche **`v2`** lève les limites mono-poste identifiées ci-dessus tout en renforçant la gouvernance RGPD / AI Act :

1. **Standardisation par un Serveur MCP officiel (`mcp_server.py`, SDK Python `mcp` v2)** :
   - Les outils ne sont plus couplés en dur à un seul script : `MCPServer("pme-prospection-b2b-mcp")` expose 4 *Tools* (`lire_fiche_prospect`, `consulter_offre_pme`, `envoyer_email_prospect_valide`, `etat_pipeline_crm`), 2 *Resources* (`pme://catalogue/offres`, `pme://conformite/regles-rgpd-ai-act`) et 1 *Prompt* standardisé, interrogeables par `agent.py` via `mcp.Client` comme par tout hôte MCP externe (stdio ou Streamable HTTP `/mcp`).
   - **Séparation des privilèges AI Act dans MCP** : lors de la génération, seuls les 2 outils MCP de lecture sont transmis à Gemini. L'outil MCP d'expédition (`envoyer_email_prospect_valide`) vérifie lui-même en base que `statut == 'VALIDE_HUMAIN'` et refuse techniquement tout appel non validé par un humain (`BLOCAGE_HITL_AI_ACT`).
2. **Migration vers PostgreSQL Cloud en Union Européenne (`database.py`, Supabase `eu-west-1` Irlande)** :
   - Remplacement du stockage fichier éphémère par une base relationnelle PostgreSQL managée en UE, chiffrée en transit (`sslmode=require`), avec **Row-Level Security (`RLS`)** activé sur les 4 tables, révocation des rôles publics REST (`anon`/`authenticated`), indexation des clés étrangères et persistance des journaux d'audit dans `journal_audit_mcp`.
3. **Déploiement Serveur HTTPS sécurisé & Expédition réelle post-validation** :
   - Ajout d'un portail d'authentification applicatif (`APP_PASSWORD` vérifié via `hmac.compare_digest`, Art. 32 RGPD) protégeant l'accès en ligne, et expédition TLS réelle en 1 seconde dès validation humaine après nettoyage automatique des balises d'audit internes et ajout de la mention légale d'opposition « STOP ».
