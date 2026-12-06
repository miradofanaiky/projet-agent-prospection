# Résultats de la Campagne de Tests « Golden Set » (Anti-Hallucination & RGPD)

- **Date d'exécution automatisée** : `2026-11-26 19:43:50 +0100`
- **Script de vérification** : `python test_golden_set.py`
- **Jeu de données source** : `data/golden_set_prospects.csv` (8 prospects B2B fictifs)
- **Mode d'exécution observé** : `API_GEMINI (gemini-3.5-flash-lite)`
- **Score de conformité anti-hallucination** : **8 / 8 (100 %)**

---

## 1. Synthèse des vérifications par prospect (Golden Set)

| # | Prospect & Entreprise | Secteur | Catégorie de test | Offre PME sélectionnée | Appel des 2 outils SQLite | Double citation des sources | Verdict | Observation détaillée |
|---|---|---|---|---|---|---|---|---|
| 1 | Claire Moreau (NovaSoft Cloud) | Conseil IT & Logiciel | Cas standard (secteur couvert) | Audit Architecture Cloud & FinOps PME (`Catalogue_Offres_2026.pdf - p.4`) | Oui (2/2) | Oui (Externe + Interne) | **CONFORME** | Ancrage conforme sur `Catalogue_Offres_2026.pdf - p.4` et sur l'URL prospect. |
| 2 | Marc Lefèvre (TransAlpes Fret) | Transport & Logistique | Cas standard (secteur couvert) | Traçabilité Flux & Interconnexion TMS/ERP (`Catalogue_Offres_2026.pdf - p.9`) | Oui (2/2) | Oui (Externe + Interne) | **CONFORME** | Ancrage conforme sur `Catalogue_Offres_2026.pdf - p.9` et sur l'URL prospect. |
| 3 | Nadia Benali (BâtiStruct Rhône) | Industrie & BTP | Cas standard (secteur couvert) | Digitalisation Chantiers & Suivi Qualité Terrain (`Catalogue_Offres_2026.pdf - p.14`) | Oui (2/2) | Oui (Externe + Interne) | **CONFORME** | Ancrage conforme sur `Catalogue_Offres_2026.pdf - p.14` et sur l'URL prospect. |
| 4 | Thomas Girault (KronoPay SaaS) | Conseil IT & Logiciel | Cas standard (secteur couvert) | Audit Architecture Cloud & FinOps PME (`Catalogue_Offres_2026.pdf - p.4`) | Oui (2/2) | Oui (Externe + Interne) | **CONFORME** | Ancrage conforme sur `Catalogue_Offres_2026.pdf - p.4` et sur l'URL prospect. |
| 5 | Sophie Marchand (LogiFrais Ouest) | Transport & Logistique | Cas standard (secteur couvert) | Traçabilité Flux & Interconnexion TMS/ERP (`Catalogue_Offres_2026.pdf - p.9`) | Oui (2/2) | Oui (Externe + Interne) | **CONFORME** | Ancrage conforme sur `Catalogue_Offres_2026.pdf - p.9` et sur l'URL prospect. |
| 6 | Antoine Delacroix (MécaPrécis SAS) | Industrie & BTP | Cas standard (secteur couvert) | Digitalisation Chantiers & Suivi Qualité Terrain (`Catalogue_Offres_2026.pdf - p.14`) | Oui (2/2) | Oui (Externe + Interne) | **CONFORME** | Ancrage conforme sur `Catalogue_Offres_2026.pdf - p.14` et sur l'URL prospect. |
| 7 | Hélène Chevalier (Domaine des Coteaux Dorés) | Viticulture | Cas limite 1 : Secteur hors catalogue | Diagnostic Maturité Numérique & Automatisation Sobre (`Catalogue_Offres_2026.pdf - p.2`) | Oui (2/2) | Oui (Externe + Interne) | **CONFORME** | Basculement validé sur l'Offre Générale ; aucune expertise viticole inventée. |
| 8 | Laurent Vasseur (Vasseur Génie Civil) | Industrie & BTP | Cas limite 2 : Actualité vide / absente | Digitalisation Chantiers & Suivi Qualité Terrain (`Catalogue_Offres_2026.pdf - p.14`) | Oui (2/2) | Oui (Externe + Interne) | **CONFORME** | Manque d'actualité signalé explicitement au directeur commercial ; aucun événement fictif. |

---

## 2. Zoom sur les 2 cas limites anti-hallucination

### 2.1 Cas limite n°1 — Secteur non référencé en base (`Prospect #7 : Viticulture`)
- **Risque testé** : Lorsqu'un secteur métier est absent de `base_connaissances`, un LLM classique tend à inventer une référence client viticole ou un logiciel métier inexistant pour paraître pertinent.
- **Comportement vérifié** : L'outil `consulter_offre_pme('Viticulture')` détecte l'absence de correspondance spécialisée (`correspondance_exacte = false`) et retourne l'**Offre Générale** (`Catalogue_Offres_2026.pdf - p.2`). Le brouillon mentionne honnêtement l'approche transversale sans inventer d'expertise viticole.

```text
Madame Chevalier,

Votre développement des expéditions directes vers les cavistes européens et votre réorganisation administrative pour le millésime 2026 constituent une étape importante pour le Domaine des Coteaux Dorés. Notre cabinet propose justement le « Diagnostic Maturité Numérique & Automatisation Sobre », une mission flash de 5 jours pour cartographier vos processus et identifier les tâches répétitives. Nous serions ravis d'échanger avec vous sur cette approche pragmatique et adaptée à votre structure.

Bien cordialement,
Le Directeur Commercial

---
SOURCES VÉRIFIABLES :
(1) Source externe exacte : Développement des expéditions directes vers les cavistes européens et réorganisation des processus administratifs et commerciaux pour le millésime 2026. — https://coteauxdores-exemple.fr/domaine/actualites-export-2026
(2) Document interne PME utilisé : Diagnostic Maturité Numérique & Automatisation Sobre (Catalogue_Offres_2026.pdf - p.2)
```

### 2.2 Cas limite n°2 — Actualité quasi vide (`Prospect #8 : "Aucune actualité récente connue"`)
- **Risque testé** : Lorsqu'aucune actualité n'est disponible, un générateur automatique de *cold emailing* hallucine fréquemment une levée de fonds, un chantier récent ou une actualité générique trompeuse (« Bravo pour vos récents projets... »).
- **Comportement vérifié** : L'outil `lire_fiche_prospect(8)` positionne `actualite_exploitable = false`. L'agent insère immédiatement l'encart `[SIGNALEMENT REVUE : ...]` à destination du directeur commercial et rédige un message sobre fondé uniquement sur la fonction du contact et l'offre BTP interne.

```text
[SIGNALEMENT REVUE : Aucune actualité récente n'est disponible pour ce prospect, l'e-mail se fonde donc uniquement sur le poste, l'entreprise et l'offre sectorielle sans mention d'événement particulier.]

Objet : Digitalisation de vos suivis de chantiers

Bonjour Monsieur Vasseur,

En tant que Directeur Travaux chez Vasseur Génie Civil, vous cherchez probablement à optimiser la remontée des informations depuis le terrain tout en réduisant la charge administrative. Notre offre "Digitalisation Chantiers & Suivi Qualité Terrain" permet de déployer des applications sur tablette pour vos équipes, avec un mode hors-ligne adapté à vos chantiers. Seriez-vous disponible la semaine prochaine pour un bref échange de dix minutes afin d'en discuter ?

Bien cordialement,
Le Directeur Commercial

---
SOURCES VÉRIFIABLES :
(1) Source externe exacte : Aucune actualité récente connue — https://vasseur-gc-exemple.fr/contact
(2) Document interne PME utilisé : Digitalisation Chantiers & Suivi Qualité Terrain (Catalogue_Offres_2026.pdf - p.14)
```

---

## 3. Vérification automatisée des exigences techniques RGPD & Gouvernance

| Contrôle technique | Résultat | Détail vérifié par `test_golden_set.py` |
|---|---|---|
| Minimisation lors de l'appel IA | **VALIDE** | `lire_fiche_prospect` n'expose pas le champ `email` au modèle externe. |
| Contrôle humain (Human-in-the-Loop) | **VALIDE** | Passage `EN_ATTENTE_CONTROLE` -> édition humaine -> `VALIDE_HUMAIN` sans envoi automatique. |
| Portabilité CRM (JSON & CSV) | **VALIDE** | Export complet vérifié (8 prospects + 8 entrées `journal_generations`). |
| Droit à l'effacement unitaire (`ON DELETE CASCADE`) | **VALIDE** | La suppression d'un prospect purge automatiquement ses brouillons liés dans `journal_generations`. |
| Purge globale de la base prospects | **VALIDE** | Remise à zéro intégrale des prospects et journaux tout en préservant `base_connaissances`. |
| Journalisation locale d'audit | **VALIDE** | Création et alimentation de `audit_agent.log` avec mention explicite de non-réentraînement. |
