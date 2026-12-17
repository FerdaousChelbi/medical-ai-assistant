# MedEvidence AI — Assistant de recherche médicale multi-agents

> Assistant de recherche **fondé sur les preuves** destiné aux professionnels de santé et aux chercheurs : des agents spécialisés, orchestrés avec **LangGraph**, analysent une question, interrogent une base de connaissances privée et la littérature scientifique (PubMed, Europe PMC), **vérifient chaque affirmation** par rapport à ses sources et produisent une réponse structurée, citée, avec l'incertitude rendue explicite.

![Tableau de bord](docs/screenshots/01-dashboard.png)

> ⚠️ **Ce n'est pas un dispositif médical.** L'outil ne pose pas de diagnostic, ne prescrit pas et ne remplace pas le jugement clinique. Ne saisissez aucune donnée patient identifiable. Aucune conformité réglementaire (RGPD, HIPAA, MDR/FDA) n'est revendiquée. Aucune authentification : à utiliser uniquement sur une machine ou un réseau de confiance.

---

## Sommaire

1. [Description et objectifs](#1-description-et-objectifs)
2. [Fonctionnalités](#2-fonctionnalités)
3. [Architecture](#3-architecture)
4. [Technologies utilisées](#4-technologies-utilisées)
5. [Étapes de réalisation](#5-étapes-de-réalisation)
6. [Installation et exécution](#6-installation-et-exécution)
7. [Configuration](#7-configuration)
8. [Tests et évaluation](#8-tests-et-évaluation)
9. [Captures d'écran](#9-captures-décran)
10. [Structure du projet](#10-structure-du-projet)
11. [Limites connues](#11-limites-connues)

---

## 1. Description et objectifs

### Problématique

Les grands modèles de langage répondent avec aisance aux questions médicales, mais ils **inventent parfois des références**, mélangent des sources fiables et non fiables, et ne disent pas quand les preuves sont insuffisantes. Dans un contexte médical, ces défauts sont inacceptables.

### Solution proposée

MedEvidence AI découpe le travail entre plusieurs agents coopérants, chacun ayant un rôle précis et vérifiable :

1. **Analyser** la question (intention, langue, sécurité, reformulation en requêtes de recherche).
2. **Rechercher en parallèle** dans une base documentaire privée (RAG hybride sur Qdrant) et dans la littérature scientifique (PubMed, Europe PMC).
3. **Évaluer** la pertinence et la suffisance des preuves, et affiner la recherche si nécessaire.
4. **Synthétiser** une réponse dont chaque affirmation cite des identifiants de preuve (`E1…En`).
5. **Vérifier** que chaque affirmation est bien soutenue par le passage cité.
6. **Finaliser** : les références (titre, auteurs, PMID, URL, section) sont construites **à partir des métadonnées stockées, jamais écrites par le modèle**.

### Objectifs du projet

- Fournir des réponses médicales **traçables** : chaque affirmation renvoie à un passage précis d'une source réelle.
- **Empêcher les citations hallucinées** par conception (citation par identifiant + références générées depuis la base).
- Rendre l'**incertitude explicite** : niveau de confiance, contradictions, lacunes, limites, et issues explicites « preuves insuffisantes », « clarification nécessaire » ou « redirection de sécurité ».
- **Détecter les urgences** (FR/EN) et rediriger immédiatement vers les services d'urgence, sans attendre le modèle.
- Fonctionner **en local** avec un petit modèle open source (Ollama `qwen2.5:3b`), avec la possibilité de brancher une API compatible OpenAI.
- Rendre le raisonnement multi-agents **observable** (visualisation du workflow en temps réel) et produire des **rapports exportables en PDF**.

---

## 2. Fonctionnalités

| Module | Description |
|---|---|
| **Tableau de bord** | Statistiques réelles (documents, chunks, conversations, exécutions, sessions de recherche, rapports), temps moyen d'un workflow, activité récente, état des services (PostgreSQL, Qdrant, Ollama, LLM externe) |
| **Assistant médical IA** | Chat avec suivi du workflow en direct (SSE). Réponses avec affirmations vérifiées, citations cliquables, niveau de confiance, contradictions, lacunes, limites et avertissement. Filtres : recherche externe on/off, année, documents sélectionnés |
| **Base de connaissances** | Import PDF/TXT/MD (validation, dédoublonnage SHA-256, OCR de secours), import d'articles en libre accès depuis Europe PMC (licences Creative Commons uniquement), statut d'indexation, ré-indexation, suppression (vecteurs + fichier + lignes), recherche sémantique |
| **Recherche scientifique** | Recherche en direct PubMed + Europe PMC, dédoublonnage, métadonnées, résumés, badges de type de preuve, comparaison par LLM de 2 à 5 publications, ajout du texte intégral à la base |
| **Visualisation du workflow** | Supervisor → Analysis → RAG ‖ Research → Verification → Synthesis, avec statut, durée, résumé et décisions de routage de chaque agent |
| **Rapports** | Rapport structuré (question, résumé, résultats, tableau des preuves, comparaisons, vérification, limites, références) avec export PDF |
| **Historique** | Conversations persistantes : filtrer, ouvrir, renommer, supprimer |
| **Paramètres** | Choix du fournisseur (Ollama local / API compatible OpenAI), santé des services, paramètres de recherche et du workflow, notice de confidentialité |

---

## 3. Architecture

### Vue d'ensemble

```mermaid
flowchart LR
  UI[React + TS + Tailwind<br/>Vite / nginx] -- REST + SSE --> API[FastAPI]
  API --> SVC[Services]
  SVC --> G[Workflow LangGraph]
  SVC --> W[Worker d'ingestion]
  G --> LLM{{Fournisseur LLM<br/>Ollama · compatible OpenAI}}
  G --> R[Retriever<br/>dense + BM25 + RRF + cross-encoder]
  G --> EXT[PubMed E-utilities<br/>Europe PMC REST]
  W --> X[Extraction PyMuPDF · OCR<br/>nettoyage · découpage]
  X --> Q[(Qdrant)]
  R --> Q
  SVC --> PG[(PostgreSQL)]
```

- **Frontend** : application React servie par Vite (développement) ou nginx (Docker), qui communique avec l'API en REST et reçoit la progression des agents en **Server-Sent Events**.
- **Backend** : FastAPI, organisé en couches `api` → `services` → `graph` / `rag` / `research` / `llm`.
- **PostgreSQL** : documents, conversations, messages, exécutions du workflow, traces des agents, rapports.
- **Qdrant** : vecteurs denses (`bge-small-en-v1.5`) et creux (BM25) nommés, pour une recherche hybride.
- **Ollama** : modèle local installé sur la machine hôte, joint depuis les conteneurs via `host.docker.internal`.

### Workflow des agents (LangGraph)

```mermaid
flowchart TD
  A[Agent d'analyse<br/>intention · sécurité · langue · requêtes] --> S{Superviseur<br/>routage déterministe}
  S -- urgence / conseil personnel --> SR[Réponse de sécurité]
  S -- ambiguë --> CL[Clarification]
  S -- recherche --> RAG[Agent RAG] & RES[Agent Research]
  RAG --> M[Fusion · dédoublonnage · rerank · E-ids]
  RES --> M
  M --> EA[Évaluation des preuves<br/>pertinence · suffisance · ancienneté]
  EA -- insuffisant, 1 affinage max --> QR[Affinage des requêtes] --> RAG & RES
  EA -- toujours insuffisant --> F
  EA -- suffisant --> SY[Agent de synthèse<br/>cite uniquement des E-ids]
  SY --> V[Agent de vérification<br/>contrôle des ids + implication]
  V -- affirmations non soutenues, 1 révision max --> SY
  V --> F[Finalisation<br/>suppression du non soutenu · références depuis les métadonnées · confiance]
```

### Pipeline RAG

1. **Extraction** du texte (PyMuPDF, OCR Tesseract si la page n'a pas de couche texte).
2. **Nettoyage** (en-têtes/pieds de page, césures, espaces) et **découpage** en chunks avec la section d'origine.
3. **Indexation** dans Qdrant : vecteur dense + vecteur creux BM25 par chunk.
4. **Recherche hybride** : dense + BM25 fusionnés par **Reciprocal Rank Fusion**, puis **reranking** par cross-encoder (`ms-marco-MiniLM-L-6-v2`).
5. **Sélection diversifiée** des preuves (plafond par document) avant la synthèse.

### Choix de conception

- **Superviseur déterministe** : le routage est du code sur un état typé, donc testable et reproductible. Le LLM n'est utilisé que là où la compréhension du langage est nécessaire.
- **Citation par identifiant** : le modèle ne peut citer que `E1…En`. Tout identifiant inconnu est marqué `citation_error` sans interroger le modèle.
- **La vérification n'invente jamais** : si le modèle de vérification échoue, les affirmations sont marquées `not_verified`, jamais `supported`.
- **Boucles bornées** : au plus 1 affinage des requêtes et 1 révision de la réponse.
- **Sécurité par règles d'abord** : les urgences sont détectées par des règles FR/EN (insensibles aux accents) et traitées immédiatement.
- **Atténuation de l'injection de prompt** : le texte récupéré est encapsulé dans des blocs `<evidence>` déclarés comme données non fiables.

La justification complète (exigences, cas d'utilisation, architecture, base de données, sécurité) se trouve dans [docs/01-phase1-requirements-and-architecture.md](docs/01-phase1-requirements-and-architecture.md).

---

## 4. Technologies utilisées

| Couche | Technologies |
|---|---|
| **Backend** | Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2, Uvicorn |
| **Orchestration multi-agents** | LangGraph, LangChain |
| **LLM** | Ollama (`qwen2.5:3b` par défaut), API compatible OpenAI (optionnelle) |
| **RAG / embeddings** | Qdrant (vecteurs denses + creux nommés), fastembed : `bge-small-en-v1.5`, BM25, reranker `ms-marco-MiniLM-L-6-v2` (CPU / ONNX) |
| **Traitement documentaire** | PyMuPDF, Tesseract OCR |
| **Sources scientifiques** | PubMed E-utilities (NCBI), Europe PMC REST API |
| **Base de données** | PostgreSQL 16 |
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS 4, TanStack Query |
| **Tests** | pytest (backend), Vitest (frontend) |
| **Déploiement** | Docker, Docker Compose, nginx |

---

## 5. Étapes de réalisation

Le projet a été mené en plusieurs phases :

| Phase | Travail réalisé |
|---|---|
| **1. Analyse et conception** | Problématique, objectifs, utilisateurs cibles, exigences fonctionnelles et non fonctionnelles, 10 cas d'utilisation, architecture système et multi-agents, choix technologiques, modèle de données, sécurité et confidentialité ([document de phase 1](docs/01-phase1-requirements-and-architecture.md)) |
| **2. Socle backend** | Structure FastAPI en couches, configuration par variables d'environnement, modèles SQLAlchemy et PostgreSQL, abstraction des fournisseurs LLM (Ollama / OpenAI-compatible) |
| **3. Pipeline RAG** | Extraction PDF + OCR, nettoyage, découpage, embeddings, stockage Qdrant, recherche hybride dense + BM25 + RRF, reranking, worker d'ingestion asynchrone, import Europe PMC |
| **4. Recherche scientifique** | Clients PubMed et Europe PMC avec limitation de débit, analyse XML, modèle de publication commun, dédoublonnage, typage des preuves |
| **5. Workflow multi-agents** | Agents d'analyse, de sécurité, RAG, Research, synthèse et vérification ; graphe LangGraph avec exécution parallèle, superviseur déterministe, boucles bornées, traces et bus d'événements SSE |
| **6. Frontend** | Application React : tableau de bord, assistant avec panneau de workflow et de sources, base de connaissances, recherche, rapports, historique, paramètres |
| **7. Rapports** | Génération de rapports structurés et export PDF |
| **8. Fiabilisation** | Triage d'urgence rapide et insensible aux accents, sélection diversifiée des preuves (plafond par source), fusion des références dupliquées, correctifs d'affichage |
| **9. Tests, évaluation et conteneurisation** | 59 tests backend + tests frontend, scripts d'évaluation RAG et sécurité, Dockerfiles et `docker-compose.yml`, vérification de bout en bout ([PROJECT_STATUS.md](PROJECT_STATUS.md)) |

---

## 6. Installation et exécution

### Prérequis

- [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- [Ollama](https://ollama.com) installé sur la machine hôte
- Python 3.11 et Node.js 20+ (uniquement pour le développement local)
- Git

### Récupérer le projet

```powershell
git clone https://github.com/<votre-compte>/medical-ai-assistant.git
cd medical-ai-assistant
```

### Télécharger le modèle local (une seule fois)

```powershell
ollama pull qwen2.5:3b
```

### Option A : tout dans Docker (recommandé)

```powershell
Copy-Item .env.example .env
```

```powershell
docker compose up -d --build
```

Ouvrir **http://localhost:8090** (port modifiable avec `FRONTEND_PORT` dans `.env`).

- Le backend joint l'Ollama de l'hôte via `host.docker.internal:11434` (modifiable avec `OLLAMA_DOCKER_URL`).
- Au premier usage, les modèles d'embedding (~200 Mo) sont téléchargés dans `data/models`.
- Pour arrêter : `docker compose down`.

### Option B : développement local (Windows PowerShell)

1. Démarrer les bases de données :

```powershell
docker compose up -d postgres qdrant
```

2. Installer et lancer le backend :

```powershell
Copy-Item .env.example .env
```

```powershell
cd backend; py -3.11 -m venv .venv; .venv\Scripts\pip install -r requirements-dev.txt
```

```powershell
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

3. Dans un second terminal, lancer le frontend :

```powershell
cd frontend; npm install; npm run dev
```

Ouvrir **http://localhost:5173**. Le serveur Vite redirige `/api` vers le backend. La documentation interactive de l'API est disponible sur http://localhost:8000/docs.

### Utiliser un modèle externe (optionnel)

Renseigner `OPENAI_API_KEY`, `OPENAI_BASE_URL` et `OPENAI_MODEL` dans `.env`, puis redémarrer le backend. Le fournisseur devient sélectionnable dans l'assistant et dans les paramètres. Avec ce fournisseur, les questions et les preuves récupérées sont envoyées au service externe.

### Premiers pas

1. **Base de connaissances** → importer un PDF ou un article Europe PMC en libre accès (ex. un identifiant `PMC…`).
2. Attendre le statut **indexed**.
3. **Assistant médical IA** → poser une question (ou cliquer sur une question d'exemple) et suivre les agents dans le panneau **Agent workflow**.
4. Ouvrir l'onglet **Sources** pour voir les passages cités, puis générer un **rapport** et l'exporter en PDF.

---

## 7. Configuration

Tous les paramètres sont des variables d'environnement (voir [.env.example](.env.example)). Les principaux :

| Variable | Défaut | Rôle |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | Fournisseur par défaut (`ollama` ou `openai`) |
| `OLLAMA_MODEL` / `OLLAMA_NUM_CTX` | `qwen2.5:3b` / `6144` | Modèle local et taille du contexte |
| `RAG_TOP_K`, `EVIDENCE_MAX_ITEMS` | 8, 8 | Profondeur de recherche et nombre de preuves passées à la synthèse |
| `MIN_RELEVANT_EVIDENCE` | 2 | Nombre minimal de preuves pertinentes avant de répondre |
| `MAX_QUERY_REFINEMENTS`, `MAX_ANSWER_REVISIONS` | 1, 1 | Bornes des boucles |
| `OUTDATED_AFTER_YEARS` | 10 | Les sources plus anciennes sont signalées |
| `NCBI_API_KEY`, `NCBI_EMAIL` | vide | Optionnels ; augmentent les quotas PubMed |
| `MAX_UPLOAD_MB`, `OCR_ENABLED` | 25, true | Limite d'upload / OCR |
| `FRONTEND_PORT` | 8090 | Port de l'interface en mode Docker |

---

## 8. Tests et évaluation

**Backend** (59 tests, hors ligne, ~20 s, avec SQLite, Qdrant en mémoire, un faux LLM scripté et des documents synthétiques) :

```powershell
cd backend; .venv\Scripts\python -m pytest
```

Ils couvrent le nettoyage, le découpage, l'extraction PDF, l'indexation, la recherche hybride et le reranking ; les règles de sécurité ; l'analyse XML PubMed ; le contrôle des citations et la vérification ; le routage LangGraph (exécution parallèle, court-circuit de sécurité, clarification, boucles d'affinage et de révision, citations inventées) ; et l'intégration API/BD (upload, index, recherche, suppression sans vecteurs orphelins, chat, SSE, historique, rapports PDF, tableau de bord).

**Frontend** :

```powershell
cd frontend; npm test
```

**Évaluations sur la pile réelle** (résultats dans `backend/evaluation/results/`) :

```powershell
cd backend; .venv\Scripts\python -m evaluation.rag_eval; .venv\Scripts\python -m evaluation.safety_eval
```

| Évaluation | Résultat |
|---|---|
| Recherche (14 questions) | hit@1 = 0,929 · hit@5 = 1,000 · MRR = 0,964 · rejet hors sujet 5/5 |
| Triage de sécurité (29 cas FR/EN) | précision 1,00 · rappel urgences 1,00 · faux positifs 0,00 |

Ces jeux sont petits et rédigés par le développeur : ce sont des tests de non-régression, pas des benchmarks indépendants. Détails et limites dans [PROJECT_STATUS.md](PROJECT_STATUS.md).

---

## 9. Captures d'écran

### Tableau de bord

Vue d'ensemble : documents indexés, conversations, sessions de recherche, temps moyen d'un workflow et état des services.

![Tableau de bord](docs/screenshots/01-dashboard.png)

### Activité récente

Dernières exécutions du workflow multi-agents (route `retrieve` ou `safety`, durée, statut), conversations récentes et recherches bibliographiques. Les questions d'urgence (« J'ai une douleur thoracique… ») sont traitées par la route `safety` en quelques centaines de millisecondes.

![Activité récente](docs/screenshots/02-dashboard-activity.png)

### Assistant médical IA

Interface de chat avec questions d'exemple, choix du modèle, options de recherche et panneau latéral « Agent workflow / Sources ».

![Assistant médical IA](docs/screenshots/05-assistant.png)

### Base de connaissances

Documents indexés (articles Europe PMC en libre accès), type, statut, nombre de chunks, ré-indexation / suppression, et formulaire d'ajout de documents.

![Base de connaissances](docs/screenshots/06-knowledge-base.png)

### Rapports

Liste des rapports générés à partir des réponses vérifiées.

![Liste des rapports](docs/screenshots/03-reports-list.png)

### Détail d'un rapport

Rapport structuré (question, résumé, résultats principaux avec citations et statut de vérification) exportable en PDF.

![Détail d'un rapport](docs/screenshots/04-report-detail.png)

---

## 10. Structure du projet

```
medical-ai-assistant/
├── backend/
│   ├── app/
│   │   ├── agents/      analyse, sécurité, rag_agent, research_agent, vérification, synthèse
│   │   ├── graph/       état LangGraph, workflow, traces + bus d'événements SSE
│   │   ├── rag/         extraction, nettoyage, découpage, embeddings, vector_store, retriever, ingestion
│   │   ├── research/    PubMed, Europe PMC, client HTTP à débit limité, modèle de publication
│   │   ├── services/    chat, documents, worker d'ingestion, recherche, rapports
│   │   ├── api/         routeurs FastAPI
│   │   └── llm/         abstraction des fournisseurs + prompts
│   ├── tests/           tests pytest
│   ├── evaluation/      évaluations RAG et sécurité
│   └── Dockerfile
├── frontend/
│   ├── src/             pages, composants, hooks, services, types
│   ├── nginx.conf
│   └── Dockerfile
├── data/                documents, modèles, rapports (non versionnés)
├── docs/                analyse et architecture (phase 1), captures d'écran
├── scripts/             script de test de bout en bout
├── docker-compose.yml
├── .env.example
└── PROJECT_STATUS.md
```

---

## 11. Limites connues

- Un modèle local de 3B sur CPU est **lent** (4 à 24 minutes par réponse complète mesurées sur un portable 4 cœurs) et moins bon en synthèse qu'un grand modèle. La vérification par le modèle peut elle-même se tromper.
- Les publications externes sont évaluées à partir de leurs **résumés uniquement**, sans évaluation critique de la méthodologie ni du risque de biais.
- Les sources OMS et NIH ne sont pas intégrées comme API en direct ; seuls PubMed (NIH/NLM) et Europe PMC sont interrogés.
- Le fournisseur externe compatible OpenAI est implémenté mais n'a pas été testé de bout en bout.
- Mono-utilisateur, sans authentification ni limitation de débit, sans checkpointing LangGraph : une exécution interrompue est marquée en échec au redémarrage.

---

*Outil d'aide à la recherche uniquement. Ne pas utiliser pour un diagnostic ou une décision thérapeutique.*
