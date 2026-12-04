# 📚 Light Novel Release Viewer

An Astro-powered website that aggregates and displays upcoming English light novel releases.  
This project automatically fetches release data on a scheduled basis (every Monday and the 1st of every month) from [lnrelease.github.io](https://github.com/LNRelease/lnrelease.github.io), parses it into structured JSON, and renders it in a searchable grid of novels with their corresponding covers.

This is a personal, open-source hobby project — built for convenience and discoverability of upcoming light novels.

---

## ✨ Features

- **Automatic scheduled updates** (Weekly & 1st of every month) via GitHub Actions  
- **Chronological grouping** (Month → Releases)
- **Search filtering**  
- **Dark / Light mode toggle** 
- **Publisher, volume, and date metadata**  
- **Direct links to official publisher pages**

---

## 🛠️ Tech Stack

- **Astro** for static site generation
- **Vanilla JS** for client-side filtering
- **GitHub Actions** for scheduled data updates
- **Python & Docker** for parsing data, handling Cloudflare-protected targets via FlareSolverr, and fetching covers
- **CSS variables** for theme support

---

## 🚀 Development

Clone the repo:

```bash
git clone [https://github.com/ln-release-viewer/ln-release-viewer.github.io.git](https://github.com/ln-release-viewer/ln-release-viewer.github.io.git)
cd ln-release-viewer
```
Install dependencies:
```bash
npm install
```
Run locally:
```bash
npm run dev
```
Build for production:
```bash
npm run build
```
Preview the build:
```bash
npm run preview
```

## 🔄 Automated Data Updates

A GitHub Action runs on a cron schedule to:

    1. Fetch the latest LNRelease data

    2. Spin up FlareSolverr and run the containerized Python scraper pipeline

    3. Parse metadata, generate `data/releases.json`, and fetch covers

    4. Commit and push changes

    5. Trigger a rebuild of the GitHub Pages site

This keeps the site up-to-date.

## 📁 Project Structure

```
/
├── .github/
│   └── workflows/
│       ├── deploy.yml              # Builds + deploys Astro site to GitHub Pages
│       └── update-releases.yml     # Weekly LNRelease data update pipeline
│
├── data/
│   └── releases.json               # Auto-generated release data (parsed weekly)
│
├── public/
│   ├── covers/                     # Auto-fetched cover images
│   ├── icons/                      # Page icons
│   ├── favicon.ico                 # Site favicon (ICO)
│   ├── favicon.svg                 # Site favicon (SVG)
│   └── og-banner.svg               # Site banner  (SVG)
│
├── scripts/
│   ├── scrapers/                   # Individual publisher scrapers
│   ├── add_isbns.py                # Adds ISBNs to releases
│   ├── add_vendors.py              # Adds vendor links to releases
│   ├── fetch_covers.py             # Fetches cover images from linked publishers and APIs
│   ├── parse_readme.py             # Parses LNRelease README into structured JSON
│   ├── scrape_covers.py            # Helper for scraper calls
│   └── run_all.sh                  # Bash script to run Python scripts in order
│
├── src/
│   ├── layouts/
│   │   └── Layout.astro            # Global layout wrapper
│   └── pages/
│       ├── releases/
|       |   └── [slug].astro        # Landing page for novels
│       └── index.astro             # Main release viewer page
│
├── Dockerfile                      # Container setup for scraper execution
├── LICENSE                         # MIT License
└── package.json                    # Dependencies + scripts

```

## ⚠️ Disclaimer

This repository is an unofficial, independent, open‑source hobby project.
It is not affiliated with, endorsed by, or partnered with the LNRelease project, its maintainers, or any official light novel publishers.

All book covers, illustrations, logos, and promotional assets are the exclusive intellectual property of their respective artists, creators, and licensing publishers.

Images are surfaced strictly for descriptive, identification, and cataloging purposes under fair use.
Each card links directly to the official publisher’s webpage to support discoverability and direct traffic to primary storefronts.

If you are a rights holder and would like an asset removed or credited differently, please open an issue.

## 📄 License

This project is licensed under the MIT License.  
See the [LICENSE](./LICENSE) file for details.