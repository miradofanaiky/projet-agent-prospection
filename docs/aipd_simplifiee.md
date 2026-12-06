# Analyse d'Impact relative à la Protection des Données — AIPD Simplifiée

**Référence réglementaire** : Article 35 du RGPD & guide méthodologique PIA de la CNIL, croisé avec les exigences de maîtrise des risques du Règlement européen sur l'IA (*AI Act*, UE 2024/1689).  
**Périmètre analysé** : Agent IA de préparation de brouillons de prospection commerciale B2B (`projet-agent-prospection`).

---

## 1. Contexte, nécessité et proportionnalité du traitement

### 1.1 Pourquoi réaliser une AIPD simplifiée ?
Bien que le traitement porte sur un faible volume de coordonnées strictement professionnelles (B2B) et n'entraîne aucune décision automatisée produisant des effets juridiques au sens de l'Article 22 du RGPD, il mobilise une **technologie d'IA générative externe (LLM avec appel d'outils)**. Selon la doctrine de la CNIL relative aux systèmes d'IA déployés en entreprise, une analyse d'impact simplifiée constitue une bonne pratique indispensable de *Privacy by Design* pour maîtriser les risques d'hallucination, de détournement de finalité et d'exposition de données via API.

### 1.2 Proportionnalité et minimisation
- **Volume restreint** : Traitement unitaire à la demande (*clic par clic* par le directeur commercial), à l'opposé d'un traitement massif automatisé en tâche de fond.
- **Données strictement nécessaires** : Seuls le nom, la fonction, l'entreprise, le secteur et l'actualité publique de l'entreprise sont transmis au modèle lors de l'appel à `lire_fiche_prospect()`. **L'adresse e-mail du prospect demeure confinée dans SQLite en local.**

---

## 2. Distinction stricte : Environnement de test vs Environnement de production

Une erreur fréquente dans les projets IA consiste à tester des prototypes avec de véritables fichiers clients sur des offres gratuites d'API susceptibles de réutiliser les requêtes pour l'amélioration des modèles. Le projet opère une séparation étanche entre les deux contextes :

| Critère de gouvernance | Environnement de Test / Évaluation (actuel) | Environnement de Production cible (PME) |
|---|---|---|
| **Nature des données** | **100 % fictives** (`data/golden_set_prospects.csv` utilisant des domaines réservés `*-exemple.fr`). Aucune personne physique réelle n'est exposée. | Coordonnées professionnelles B2B réelles collectées sous mandat légitime certifié et vérifié. |
| **Clé API & Réentraînement** | Exécutable **sans clé API** grâce au Mode Démonstration Local (zéro appel réseau) ou avec une clé de test sur données synthétiques uniquement. | Utilisation obligatoire d'une **clé API Gemini sur compte facturé (Paid Tier / Workspace Enterprise)** garantissant contractuellement l'**absence totale de réentraînement** des modèles Google sur les prompts et retours d'outils. |
| **Rétention côté fournisseur IA** | Sans objet en mode démo ; `store=False` activé dans le code dès qu'une clé est présente. | Paramètre `store=False` codé en dur dans `agent.py` (`client.interactions.create(..., store=False)`), désactivant la conservation serveur des interactions. |
| **Journalisation (`audit_agent.log`)** | Traces locales de validation du *Golden Set*. | Traces d'audit stockées uniquement sur le poste chiffré du directeur commercial, purgées tous les 90 jours, jamais partagées à l'externe. |

---

## 3. Cartographie, évaluation et atténuation technique des risques

Échelle de cotation retenue : *Faible (1)*, *Modéré (2)*, *Élevé (3)*, *Critique (4)*.

| ID | Risque identifié | Conséquence pour les personnes & la PME | Risque brut (Gravité × Vraisemblance) | Mesures d'atténuation techniques implémentées dans le code | Risque résiduel |
|---|---|---|---|---|---|
| **R1** | **Hallucination factuelle sur le prospect ou l'offre** (invention d'un chiffre, d'un contrat, d'une actualité ou d'une fonctionnalité inexistante) | Information trompeuse envers le prospect (inexactitude Art. 5.1.d RGPD) ; discrédit commercial immédiat et perte de confiance pour la PME. | **Élevé** (G=3, V=3) | 1. Forçage d'appel d'outils (`tool_choice="any"`) sur `lire_fiche_prospect` et `consulter_offre_pme` dans `agent.py`.<br>2. Détection déterministe des actualités vides (`_actualite_est_exploitable`) injectant `[SIGNALEMENT REVUE]` au lieu d'inventer.<br>3. Repli automatique sur l'`Offre Générale` si le secteur est inconnu (`Viticulture`).<br>4. Citation obligatoire des 2 sources + bouton *« Vérifier la source externe »* dans `app.py`. | **Faible** (G=2, V=1) |
| **R2** | **Atteinte à l'image et prospection agressive / spam automatisé** | Sollicitations intrusives en rafale, nuisance pour les cadres contactés, inscription du domaine de la PME sur liste noire anti-spam. | **Élevé** (G=3, V=3) | 1. **Absence totale de module SMTP ou d'API d'envoi d'e-mail** dans le code.<br>2. Statut intermédiaire obligatoire `EN_ATTENTE_CONTROLE`.<br>3. Consigne système imposant 3 à 4 phrases sobres sans jargon agressif.<br>4. Validation unitaire explicite par le cadre (*Human-in-the-Loop*). | **Très faible** (G=1, V=1) |
| **R3** | **Prospection B2B non désirée ou hors mandat légitime** | Traitement illicite de coordonnées importées sans vérification préalable ; difficulté pour un contact d'obtenir son effacement. | **Modéré à Élevé** (G=3, V=2) | 1. Verrouillage technique du composant `st.file_uploader` et des boutons d'import tant que la case de mandat légitime n'est pas cochée (`app.py`).<br>2. Bouton **« Purger ce contact (RGPD) »** sur chaque carte supprimant en cascade prospect et brouillons (`ON DELETE CASCADE` dans `database.py`). | **Faible** (G=2, V=1) |
| **R4** | **Fuite ou conservation excessive de données personnelles via l'API IA ou les fichiers locaux** | Exposition de l'adresse e-mail à un tiers externe, persistance d'interactions sur des serveurs distants ou injection SQL lors d'un import CSV malveillant. | **Élevé** (G=3, V=2) | 1. `lire_fiche_prospect()` **omet volontairement le champ `email`** du JSON envoyé au modèle Gemini.<br>2. Paramètre `store=False` imposé à chaque appel `client.interactions.create()`.<br>3. Clé API isolée dans `.env` (`python-dotenv`).<br>4. Requêtes SQLite 100 % paramétrées et purge globale disponible dans l'Onglet 3. | **Faible** (G=2, V=1) |

---

## 4. Conclusion et avis de conformité du concepteur

Au terme de cette analyse, le risque résiduel est ramené à un niveau **faible et maîtrisé** sur l'ensemble des scénarios étudiés. L'architecture retenue démontre que la performance opérationnelle d'un agent IA en *front office* commercial ne nécessite ni collecte massive de données personnelles, ni automatisation intégrale sans filet : la combinaison **SQLite local minimisé + Function Calling borné + Human-in-the-Loop obligatoire** satisfait conjointement les principes du RGPD et les exigences de transparence de l'AI Act européen.
