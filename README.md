# token-view

Pro, clean, zero-auth local & GitHub Pages dashboard to monitor token usage across **Antigravity (AGY)**, **Trae AI**, and **9Router** accounts.

## Quick Start

### 1. Refresh latest local data
```powershell
py -3 collect_tokens.py
```

### 2. View locally
```powershell
py -3 serve.py
```
Open `http://localhost:4799`.

### 3. Sync & push latest data to GitHub Pages
```powershell
.\sync-and-push.ps1
```
