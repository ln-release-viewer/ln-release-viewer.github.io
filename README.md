# Light Novel Release Viewer

**Live site:** [ln-release-viewer.github.io](https://ln-release-viewer.github.io)

An Astro-powered website that aggregates and displays upcoming English light novel releases. Data is automatically fetched on a schedule (every Monday and the 1st of the month) from [lnrelease.github.io](https://github.com/LNRelease/lnrelease.github.io), parsed into structured JSON via a containerized Python/FlareSolverr pipeline, and rendered as a searchable grid with covers and publisher links.

Built as a personal hobby project to pair text-only release calendars with book covers, making upcoming releases easier to scan at a glance.

## Project Structure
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
│   ├── utils/
│   │   └── favorites.js            # Helper function for normalizing series names
│   └── pages/
│       ├── releases/
|       |   └── [slug].astro        # Landing page for novels
|       ├── favorites.astro         # Page for viewing bookmarked series
│       └── index.astro             # Main release viewer page
│
├── Dockerfile                      # Container setup for scraper execution
├── LICENSE                         # MIT License
└── package.json                    # Dependencies + scripts

```
## Issues & Feedback

If you notice a missing or mismatched cover, broken link, or incorrect metadata for a series, please open an issue with the title, publisher, and what looks off. Since this is a solo project, it's easy to miss scraper edge cases for series I don't follow. Feature suggestions or small fixes are also welcome via issues.

## Disclaimer

This repository is an unofficial, independent, open-source hobby project. It is not affiliated with, endorsed by, or partnered with the LNRelease project, its maintainers, or any official light novel publishers.

All book covers, illustrations, logos, and promotional assets are the exclusive intellectual property of their respective artists, creators, and licensing publishers. Images are surfaced strictly for descriptive, identification, and cataloging purposes under fair use, and each card links directly to the official publisher’s webpage to support discoverability and direct traffic to primary storefronts.

If you are a rights holder and would like an asset removed or credited differently, please open an issue.

## License

This project is licensed under the MIT License. See the [LICENSE](./LICENSE) file for details.
