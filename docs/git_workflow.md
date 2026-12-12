# MediClaim AI — Git Workflow

## 1. Branching Strategy

MediClaim AI uses a three-tier branching model to keep `main` stable while five team members develop in parallel:

| Branch | Purpose | Who Merges |
| --- | --- | --- |
| `main` | Stable, verified milestone branch | Integration Lead (Member 1) only, from `integration` after integration testing |
| `integration` | Shared staging branch where feature branches combine and are tested together | Integration Lead (Member 1) only, via Pull Request |
| `feature/<scope>` | Isolated branch per team member/task | Feature owner develops and opens PR into `integration` |

### Team Branch Naming Convention

- Member 1 (Backend Architecture & Integration): `feature/backend-orchestration`
- Member 2 (Document Intelligence): `feature/document-intelligence`
- Member 3 (Medical Verification): `feature/medical-verification`
- Member 4 (Policy & Expense Assessment): `feature/policy-expense`
- Member 5 (Anomaly Detection & Frontend): `feature/anomaly-detection`, `feature/frontend-ui`

## 2. Workflow Rules

1. **Never commit directly to `main` or `integration`.**
2. **One feature branch per member/task**: Always branch off `integration` (once `integration` exists) or the initial `main` baseline.
3. **Pull Requests into `integration`**: When a feature is ready and tests pass locally, open a PR targeting `integration`.
4. **Single Merge Authority**: Only the Integration Lead (Member 1) merges PRs into `integration` and promotes `integration` to `main`.
5. **Main Updates After Integration Testing**: `main` is updated only after end-to-end integration tests pass on `integration`.

## 3. Initial Setup Commands (Integration Lead)

Inspect repository status before creating or switching branches:

```bash
git status
git branch -a
```

When `main` is initialized with the foundation commit, create `integration` and your feature branch:

```bash
# 1. Commit the initial foundation on main (or feature branch -> integration -> main)
# If initializing main first:
git add .
git commit -m "chore: initialize MediClaim AI project structure and documentation"
git push -u origin main

# 2. Create and push the shared integration branch from main
git checkout -b integration
git push -u origin integration

# 3. Create your working feature branch from integration
git checkout -b feature/backend-orchestration
git push -u origin feature/backend-orchestration
```

*(Alternatively, if committing directly on `feature/backend-orchestration` before `main` has commits, create `feature/backend-orchestration` first, make the initial commits, push it, and have the lead establish `integration` and `main`.)*

## 4. Daily Workflow for Team Members

```bash
# Start a new feature from up-to-date integration
git checkout integration
git pull origin integration
git checkout -b feature/<your-feature>

# Work, test, and commit small logical units
git add <files>
git commit -m "feat(<scope>): concise description"

# Keep your branch synced with integration before opening a PR
git fetch origin
git rebase origin/integration   # or: git merge origin/integration

# Push and open a Pull Request targeting integration
git push -u origin feature/<your-feature>
```
