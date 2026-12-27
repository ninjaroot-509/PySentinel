# PySentinel engineering rules

Run gh auth status and verify ninjaroot-509 owns PySentinel before writes.
Use only that active account and the existing legitimate Git author. Stop and
report unavailable permissions. Preserve required attribution. Add no AI
branding, signatures or unrequested co-author trailers.

Inspect status, issues and PRs first. Prioritize genuine gaps, deduplicate,
label and link issues. Use dedicated branches, atomic Conventional Commits
(feat, fix, test, docs, refactor, perf, chore) and focused PRs with evidence.
For substantial milestones consider 3–8 issues, 2–5 commits per PR and
1–3 PRs only where justified. Never inflate activity or rewrite history for it.
Follow existing architecture, minimize dependencies, ship working features
with tests, examples, documentation and Actions CI. Never commit credentials
or environment files. Run relevant checks before pushing authorized work.
Merge only with authorization, passing checks and review of high-risk work.
Report issues, commits, PRs, features, test outcomes, backlog and blockers.

## PySentinel — règles de contribution

- Compte GitHub autorisé : ninjaroot-509. Vérifier l'identité authentifiée, le propriétaire/remote, la branche et l'état Git avant chaque écriture. Respecter l'auteur Git légitime ; ne jamais falsifier l'auteur ou créer une autre identité.
- Ne pas ajouter d'attribution promotionnelle IA non demandée dans le code, README, commits, issues ou PR ; pas de trailer Co-authored-by inventé. Préserver toutes les attributions/licences requises, contributions existantes, et toute information imposée par GitHub, Codex ou une politique applicable. Ne jamais modifier les métadonnées pour masquer ou falsifier la provenance.
- Issues uniquement pour bugs, fonctionnalités, tests et améliorations réels. Rechercher les tickets/PR déjà ouverts avant de créer ; prioriser et lier chaque PR à l'issue pertinente. Aucun ticket artificiel ni répétitif.
- Branches dédiées ; commits atomiques et Conventional Commits (feat, fix, refactor, test, docs, perf, chore). Séparer implementation, tests et documentation uniquement lorsqu'il existe une distinction logique. Aucun commit vide, historique réécrit ou fractionnement artificiel.
- PRs ciblées, résumé honnête, résultats de tests réels, risques et limites. Pousser uniquement la branche autorisée ; ne pas forcer push ni fusionner sans autorisation et checks requis. Si une PR pertinente reste ouverte, l'améliorer plutôt que créer un doublon.
- Ne pas traiter le nombre de contributions comme un objectif. Préférence pour plusieurs livrables utiles et indépendants uniquement s'ils sont justifiés. Qualité, tests, CI, documentation, sécurité et maintenabilité avant volume.
- Pas de secrets, tokens, .env réels ni données clients dans Git, issues, logs ou PR. Exemples synthétiques seulement. Pas d'exécution sur un système de production sans autorisation explicite.
- En fin de session : liens vers issues/PRs, commits, tests exécutés (succès/échec/non exécutés), état CI et prochaine action. Si aucun changement utile n'est justifié, le dire et terminer sans commit ni PR.

## Plan

Stack : Python 3.12+, FastAPI, React TypeScript, PostgreSQL, WebSockets, Docker.
Objectif : monitoring Linux multi-serveurs. CPU/RAM/swap/disque/réseau, historique et métriques live, systemd et processus, règles d'alertes email/webhook, auth, API OpenAPI, dashboard responsive.
MVP : collecteur local de métriques en lecture seule + endpoint sécurisé + courbe simple + tests. Étendre ensuite aux alertes et multi-serveurs. Ne connecter aucun vrai serveur sans autorisation.

Critère de validation du MVP — Mesurer un hôte fictif, refuser un appel anonyme et tracer les points autorisés.

## Vérification

Sur feat/alerts ou feat/telemetry, utiliser PostgreSQL 16 jetable avec DATABASE_URL dédié puis uv sync --locked && uv run --locked pytest -q. Sur feat/dashboard, cd web && npm ci && npm test && npm run build. Sur main sans code, git diff --check origin/main.
