# Putting NAEF on GitHub

The whole folder is about 15 MB and the largest file is 3.3 MB, so there is no need for Git LFS (GitHub blocks files over 100 MB).

## What goes in the repository, and what never does
- **In:** source (`src/`), tests, docs, deploy kit, `config/profiles.json` (demo), the NaijaSenti Hausa data, the models (`data/models`), the demo database (`data/demo/naef_demo.db`), CSV/JSON exports (`data/exports`), the demo field data, `.github/workflows/tests.yml`, `.devcontainer/`.
- **Never in (already in `.gitignore`, and the publish script refuses if they appear):** `.env`, `data/secret.key`, the live `data/naef.db` (user accounts, field tokens, audit log), `data/backups/`, real field data `data/field_samples.csv`.
- Decide where your **real** field measurements live. They are research data about people's networks. Keep them in a private repository or a private backup, not a public one.

## Before you publish
1. **Private first.** The NaijaSenti data has a licence conflict (see `NOTICE.md`). Keep the repository private, or delete `data/raw/naijasenti_hau` and let people run `python scripts/fetch_datasets.py w3`.
2. **Pick a licence for your code** and add a `LICENSE` file (none is included; that choice is yours). Without one, others have no right to reuse it.
3. Remove anything you do not want to share (thesis drafts, personal data).

## Option A: one script (needs git and the GitHub CLI)
```bash
# one-time: install git and the GitHub CLI (cli.github.com), then
gh auth login
cd naef
bash scripts/publish_to_github.sh my-naef          # private repository; add --public to make it public
```
It checks that no secrets or huge files are staged, runs the tests, commits, creates the repository and pushes. `DRY_RUN=1` shows the steps first.

## Option B: plain git
1. On github.com press **New repository**, name it (for example `naef`), choose **Private**, and do not tick "Add a README".
2. In the unzipped folder:
   ```bash
   git init -b main
   git add -A
   git status            # check: no .env, secret.key or data/naef.db
   git commit -m "Initial commit: NAEF"
   git remote add origin https://github.com/<you>/naef.git
   git push -u origin main
   ```
   When Git asks for a password, paste a **personal access token** (GitHub -> Settings -> Developer settings -> Personal access tokens), not your account password.

## Option C: GitHub Desktop (no command line)
Install GitHub Desktop, sign in, *File -> Add local repository* and choose the folder (it offers to create the repository), then *Publish repository* and tick *Keep this code private*. The browser's "upload files" button is limited to 100 files per upload, and this project has more, so avoid it.

## After the first push
- **Actions tab:** the `tests` workflow runs `pytest` on every push (about two minutes). A green tick means the application works on a clean machine.
- **Codespaces:** *Code -> Codespaces -> Create codespace* gives you a running copy with a URL (see `docs/DEPLOY_FREE_AFRICA.md`, section E).
- **Updating:** `git add -A && git commit -m "message" && git push`. Check `git status` first; never use `git add -f` on ignored files.
- **Releases:** for big files later (a large database, model checkpoints) attach them to a GitHub Release instead of committing them.

## If something goes wrong
- *Authentication failed:* use a token (Option B) or `gh auth login`. *File too large:* find it with `git ls-files -z | xargs -0 ls -S | head`. *Pushed a secret by mistake:* rotate it immediately (delete the field token, change passwords); removing the file in a later commit does not remove it from history.
