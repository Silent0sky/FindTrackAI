# Publishing FindTrack AI on GitHub (and enabling GitHub Pages)

Step-by-step guide for turning this project folder into the public
`FindTrack-AI` repository. All commands are Windows-friendly; run them in
PowerShell or CMD inside the project folder.

---

## 0. Pre-flight checklist (do this before uploading)

- [ ] `config\.env` does **not** exist in the folder (only
      `config\.env.example` + root `.env.example` ship).
- [ ] No model weights: `models\yolo\` contains only `.gitkeep`.
- [ ] No private media: `storage\private\` subfolders contain only `.gitkeep`.
- [ ] No logs: `storage\logs\` contains only `.gitkeep`.
- [ ] The ZIP you extracted contained only fictional demo data.
- [ ] `git status` (after step 2) shows **no** `.env`, no `venv/`, no `*.pt`
      files — `.gitignore` handles this, but verify once.

---

## 1. Create the repository on GitHub

1. Sign in at <https://github.com> → **New repository**.
2. Repository name: **`FindTrack-AI`** (exactly this, so README badge links match).
3. Short description: `AI-Powered Missing Person Sighting Assistance System — BCA final-year project (local-first, Python AI + PHP + MySQL)`.
4. Visibility: **Public** (academic showcase) or Private while polishing.
5. **Do NOT** tick "Add a README" / ".gitignore" / license — this project
   already ships all of them; initializing with them causes conflicts.

---

## 2. Connect the local folder and push

```bat
:: inside C:\FindTrackAI (the project folder)
git init
git add .
git status
:: verify nothing sensitive is listed, then commit
git commit -m "FindTrack AI - initial public release (v2.1.0)"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/FindTrack-AI.git
git push -u origin main
```

Replace `YOUR-USERNAME` everywhere it appears (README footer, `docs/index.html`
doc links). A quick way:

```bat
:: PowerShell: update the placeholder in all files
Get-ChildItem -Recurse -Include *.md,*.html | ForEach-Object {
  (Get-Content $_.FullName) -replace 'YOUR-USERNAME', 'your-real-username' |
    Set-Content $_.FullName
}
```

---

## 3. Rename links / repository references

- README "View on GitHub" → fine after the replace above.
- `docs/index.html` documentation card links → same replace.
- Update `README.md` section 14 links if you rename any documentation file.

---

## 4. Enable GitHub Pages (the documentation website)

The `docs/` folder is a static site (no PHP/MySQL needed).

1. On GitHub: **Settings → Pages**.
2. *Build and deployment → Source*: **Deploy from a branch**.
3. *Branch*: choose **main**, folder **`/docs`** → **Save**.
4. Wait ~1 minute; the site appears at
   `https://YOUR-USERNAME.github.io/FindTrack-AI/`.
5. Link it from the repository: About ⚙ → Website → paste the Pages URL.

Dark/light theme, mobile navigation and the screenshot gallery work out of
the box; drop your captures into `docs/screenshots/` (fictional demo data
only) and extend `docs/index.html`'s gallery section if needed.

---

## 5. (Optional) Add the repo topics + social preview

- About ⚙ → Topics: `bca-project`, `missing-persons`, `yolov8`, `dinov2`,
  `pytorch`, `fastapi`, `php`, `mysql`, `telegram-bot`, `xampp`.
- About ⚙ → Social preview: upload a 1280×640 banner (optional).

---

## 6. (Optional) Verify the published page

```bat
:: clone your fresh repo into a temp folder and confirm cleanliness
git clone https://github.com/YOUR-USERNAME/FindTrack-AI.git %TEMP%\ft-check
cd /d %TEMP%\ft-check
:: these should print "File not found" / empty:
type config\.env 2>nul
dir /b models\yolo\*.pt 2>nul
:: this should exist:
type LICENSE
```

---

## 7. Keep the ZIP and the repo in sync

The release ZIP (`FindTrackAI-Final-Updated.zip`) and this repository contain
the same tree. When you change code:

1. Update `CHANGELOG.md` (new version or date entry).
2. Re-run the test suite: `tests\run_all.bat` → update
   `documentation\TEST_REPORT.md` with the new honest numbers.
3. Commit + push, then rebuild the ZIP excluding the same paths as
   `.gitignore` (no `.env`, no venv, no weights, no private media, no logs).

---

## 8. GitHub Pages troubleshooting

| Symptom | Fix |
|---------|-----|
| 404 on the Pages URL | Settings → Pages: confirm branch `main` + folder `/docs`; wait for the green deployment |
| CSS not loading | The site must be opened under the repository path — all asset links are relative already; avoid opening via file:// |
| Theme toggle resets | localStorage is per-origin; it persists after the first visit in the same browser |
| Old version cached | Hard refresh (Ctrl+F5); Pages caching is a few minutes |
