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
