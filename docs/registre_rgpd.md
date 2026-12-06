# Registre des Activités de Traitement (Conformité RGPD — Article 30)

**Entité fictive de référence** : *HexaConseil Digital SAS* (PME de conseil en transformation numérique B2B, 28 collaborateurs, Lyon)  
**Nom du traitement** : Assistance IA locale à la préparation et au contrôle humain de courriels de prospection commerciale B2B  
**Version / Date de mise à jour** : Version 1.0 — Novembre 2026

---

## 1. Fiche synthétique du registre (Article 30 du RGPD)

| Rubrique réglementaire | Description détaillée applicable au projet |
|---|---|
| **1. Responsable du traitement** | Direction Générale d'*HexaConseil Digital SAS*, représentée opérationnellement par le Directeur Commercial (métier *front office*). Contact référent protection des données : `dpo@hexaconseil-exemple.fr`. |
| **2. Finalité(s) du traitement** | 1. Centraliser localement une liste restreinte de contacts professionnels B2B qualifiés.<br>2. Assister le directeur commercial dans la rédaction de brouillons d'e-mails courts et sourcés à l'aide d'un agent IA.<br>3. Garantir la relecture humaine systématique (*Human-in-the-Loop*) et la traçabilité anti-hallucination **sans aucun envoi automatisé**. |
| **3. Base légale (Art. 6 RGPD & doctrine CNIL B2B)** | **Intérêt légitime de l'entreprise** (Article 6.1.f du RGPD), encadré par les règles françaises de prospection électronique B2B (CPCE art. L.34-5 / doctrine CNIL) :<br>- L'objet de la sollicitation doit être **en rapport direct avec la profession / fonction** de la personne contactée.<br>- Validation préalable dans l'interface via la case obligatoire certifiant l'existence d'un **mandat légitime** avant tout import CSV.<br>- Information claire et faculté d'opposition immédiate dès le premier envoi manuel effectué par le commercial. |
| **4. Catégories de personnes concernées** | Cadres et dirigeants d'entreprises cibles (interlocuteurs professionnels B2B en activité sur le territoire européen). Aucun consommateur particulier (B2C) ni mineur. |
| **5. Catégories de données personnelles traitées (Minimisation)** | **Données d'identification professionnelle strictement minimisées** :<br>- Identité et fonction : `nom`, `poste`, `entreprise`, `secteur`.<br>- Coordonnée professionnelle : `email` (stocké uniquement dans SQLite en local, **non transmis à l'API Gemini** par l'outil `lire_fiche_prospect`).<br>- Contexte public de l'entreprise : `actualite_source`, `url_source`.<br>- Statut de validation et brouillon associé (`statut`, `brouillon_genere`, `decision_humaine`).<br>**Aucune donnée sensible (Art. 9)** ni donnée personnelle privée. |
| **6. Origine des données** | Collecte indirecte licite à partir de sources professionnelles publiques vérifiables (communiqués de presse d'entreprise, annuaires officiels, pages d'actualités institutionnelles citées dans `url_source`), importées via fichier CSV qualifié. |
| **7. Catégories de destinataires** | - **En interne** : Directeur commercial habilité uniquement (exécution locale sur poste de travail).<br>- **Sous-traitant technologique (en mode API uniquement)** : Google LLC / Google Cloud (fournisseur de l'API Gemini via le SDK `google-genai`), destinataire uniquement des champs non identifiants par e-mail (`nom`, `poste`, `entreprise`, `secteur`, `actualite_source`) le temps strict de l'inférence avec `store=False` (aucune rétention serveur, aucun réentraînement sur API payante). |
| **8. Transferts hors Union Européenne** | En mode Démonstration Local : **aucun transfert** (100 % local).<br>En mode API Gemini : transfert encadré par le *Data Processing Addendum* Google Cloud / Clauses Contractuelles Types (CCT) de la Commission européenne et le cadre *EU-US Data Privacy Framework*, complété par la désactivation explicite du stockage d'interactions (`store=False`) et l'exclusion de l'adresse e-mail de la requête IA. |
| **9. Durées de conservation et politique de purge** | - **Prospects actifs (`A_TRAITER`, `EN_ATTENTE_CONTROLE`, `VALIDE_HUMAIN`)** : conservation maximale de **12 mois** à compter du dernier contact effectif (bien en deçà du plafond de 3 ans toléré par la CNIL en prospection), puis purge.<br>- **Prospects rejetés ou opposés (`REJETE` / opposition)** : suppression immédiate via le bouton *« Purger ce contact (RGPD) »* (ou maintien sur liste d'opposition minimale hors outil de rédaction si nécessaire pour ne plus resolliciter).<br>- **Journal d'audit local (`audit_agent.log`)** : rotation et purge trimestrielle (90 jours), usage exclusivement dédié à l'audit anti-hallucination local. |
| **10. Mesures de sécurité techniques et organisationnelles (Art. 32)** | - Hébergement **100 % local** de `agent_pme.db` (pas d'exposition sur Internet public).<br>- Requêtes SQL intégralement paramétrées (`?`) contre l'injection SQL.<br>- Séparation des secrets par variable d'environnement (`.env` exclu du dépôt de code).<br>- Verrouillage ergonomique de l'import CSV par case à cocher de mandat.<br>- Intégrité référentielle `PRAGMA foreign_keys = ON` + `ON DELETE CASCADE`.<br>- Absence totale de connecteur SMTP/envoi automatique. |

---

## 2. Modalités concrètes d'exercice des droits des personnes (Articles 15 à 21 du RGPD)

L'application intègre nativement dans son code (`database.py` et `app.py`) les mécanismes permettant au directeur commercial de répondre sans délai (et bien avant le délai légal d'un mois) à toute demande d'une personne concernée :

1. **Droit d'accès et de portabilité (Art. 15 & Art. 20)** :
   - Depuis l'**Onglet 3 (*Conformité, Logs & Portabilité*)**, les boutons **« Exporter le CRM (JSON) »** et **« Exporter le CRM (CSV) »** extraient instantanément l'ensemble des données détenues ainsi que l'historique des brouillons et sources citées.
2. **Droit de rectification (Art. 16)** :
   - Le brouillon est directement modifiable dans la zone de texte de l'**Onglet 1** avant toute validation ; une fiche erronée peut être purgée puis réimportée corrigée.
3. **Droit à l'effacement / « droit à l'oubli » et droit d'opposition (Art. 17 & Art. 21)** :
   - **Effacement individuel immédiat** : bouton **« Purger ce contact (RGPD) »** présent directement sur chaque carte prospect (Onglet 1), exécutant `database.purger_prospect(id)` avec suppression en cascade dans `journal_generations`.
   - **Effacement intégral de fin de campagne** : bouton **« Purger toute la base de prospects (RGPD) »** (Onglet 3, protégé par case de confirmation), exécutant `database.purger_tous_prospects()`.
