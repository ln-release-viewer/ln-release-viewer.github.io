import os
import re
from difflib import SequenceMatcher
from urllib.parse import quote_plus, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
}

STOPWORDS = {
    "a", "an", "the", "in", "on", "of", "to", "for", "with", "and", "or", "is", "at", "by"
}

NUM_WORDS = {
    "1": ["1", "one", "i"],
    "2": ["2", "two", "ii"],
    "3": ["3", "three", "iii"],
    "4": ["4", "four", "iv"],
    "5": ["5", "five", "v"],
    "6": ["6", "six", "vi"],
    "7": ["7", "seven", "vii"],
    "8": ["8", "eight", "viii"],
    "9": ["9", "nine", "ix"],
    "10": ["10", "ten", "x"],
}

BOOKWALKER_ICON_PATTERNS = [
    "favicon",
    "apple-icon",
    "/icon",
    "/icons/",
    "icon-",
    "ogp",
    "default",
    "logo",
]

BOOKWALKER_PLACEHOLDER_PATTERNS = [
    "noimage",
    "comingsoon",
    "coming-soon",
    "no-cover",
    "nocover",
    "placeholder",
]

SOS_DAN_SIZES = [1200, 1080, 960, 840, 720, 600, 480, 360, 240, 120]
SOS_DAN_SIZE_RE = re.compile(r"^(https?://img\.sos-dan\.net/)(\d+)(/.+)$", re.IGNORECASE)


def _build_sos_dan_candidates(url: str) -> list[str]:
    match = SOS_DAN_SIZE_RE.match(url.strip())
    if not match:
        return [url.strip()]

    prefix, _, rest = match.groups()
    ordered_sizes = [1200] + [s for s in SOS_DAN_SIZES if s != 1200]

    seen: set[str] = set()
    candidates: list[str] = []
    for raw in [f"{prefix}{s}{rest}" for s in ordered_sizes] + [url.strip()]:
        if raw not in seen:
            seen.add(raw)
            candidates.append(raw)
    return candidates


class BookWalkerScraper:
    def __init__(
        self,
        flaresolverr_url: str | None = None,
        session_id: str = "bw_cover_session",
    ):
        self.flaresolverr_url = flaresolverr_url or os.getenv(
            "FLARESOLVERR_URL", "http://localhost:8191/v1"
        )
        self.session_id = session_id
        self._init_session()

    def _init_session(self):
        payload = {"cmd": "sessions.create", "session": self.session_id}
        try:
            res = requests.post(self.flaresolverr_url, json=payload, timeout=10)
            if res.status_code == 200:
                print(f"[BW] Created/reused FlareSolverr session: {self.session_id}")
        except Exception as e:
            print(f"[BW] Warning: Could not create FlareSolverr session on {self.flaresolverr_url}: {e}")

    def fetch_page(self, url: str) -> str | None:
        payload = {
            "cmd": "request.get",
            "url": url,
            "session": self.session_id,
            "maxTimeout": 30000,
            "headers": HEADERS,
        }
        try:
            res = requests.post(self.flaresolverr_url, json=payload, timeout=35)
            if res.status_code == 200:
                data = res.json()
                if data.get("status") == "ok":
                    return data.get("solution", {}).get("response")
                print(f"[BW] FlareSolverr error status: {data.get('message')}")
        except Exception as e:
            print(f"[BW] FlareSolverr request failed for {url}: {e}")
        return None

    def destroy_session(self):
        payload = {"cmd": "sessions.destroy", "session": self.session_id}
        try:
            requests.post(self.flaresolverr_url, json=payload, timeout=5)
        except Exception:
            pass

    def tokenize(self, text: str) -> list[str]:
        text = text.lower()
        text = re.sub(r"[^a-z0-9\s]", " ", text)
        return [w for w in text.split() if w not in STOPWORDS and len(w) > 1]

    def _is_valid_cover_url(self, url: str | None) -> str | None:
        if not url:
            return None
        full_url = urljoin("https://bookwalker.com", url.strip())
        path_lower = urlparse(full_url).path.lower()
        full_lower = full_url.lower()

        if any(p in full_lower for p in BOOKWALKER_ICON_PATTERNS):
            return None
        if any(p in full_lower for p in BOOKWALKER_PLACEHOLDER_PATTERNS):
            return None
        if path_lower.endswith((".jxl", ".webp", ".svg")):
            return None

        return full_url

    def _pick_best_srcset_url(self, srcset: str | None) -> str | None:
        if not srcset:
            return None

        best_url = None
        best_width = -1

        for entry in srcset.split(","):
            parts = entry.strip().split()
            if not parts:
                continue
            candidate = parts[0]
            path_lower = urlparse(candidate).path.lower()
            if path_lower.endswith((".jxl", ".webp", ".svg")):
                continue

            width = 0
            if len(parts) > 1 and parts[1].endswith("w") and parts[1][:-1].isdigit():
                width = int(parts[1][:-1])

            if width >= best_width:
                best_width = width
                best_url = candidate

        return best_url

    def _resolve_best_cover_url(self, raw_url: str | None) -> str | None:
        base_url = self._is_valid_cover_url(raw_url)
        if not base_url:
            return None

        for candidate in _build_sos_dan_candidates(base_url):
            if self._is_valid_cover_url(candidate) is None:
                continue
            try:
                resp = requests.get(candidate, headers=HEADERS, timeout=10)
                content_type = (resp.headers.get("Content-Type") or "").lower()
                if resp.status_code == 200 and content_type.startswith("image/"):
                    return candidate
            except Exception:
                continue

        return None

    def _is_inside_unrelated_section(self, el) -> bool:
        unrelated_tokens = (
            "recommend",
            "related",
            "also-like",
            "also_like",
            "you-may-like",
            "similar",
            "other-volume",
            "other_volume",
            "series-volumes",
        )
        curr = el
        for _ in range(8):
            if not curr or getattr(curr, "name", None) in ("body", "html", "[document]"):
                break
            attrs_blob = " ".join(
                str(v)
                for k, v in (curr.attrs or {}).items()
                if k in ("id", "class", "data-testid", "data-track-category", "data-track-section", "aria-label")
            ).lower()
            if any(tok in attrs_blob for tok in unrelated_tokens):
                return True
            curr = curr.parent
        return False

    def _is_coming_soon_src(self, url: str | None) -> bool:
        if not url:
            return False
        u = url.lower()
        return "coming-soon" in u or "comingsoon" in u

    def parse(self, html: str) -> str | None:
        soup = BeautifulSoup(html, "html.parser")
        main_root = soup.find("main") or soup

        # Walk top-down through potential hero cover elements in document order,
        # stopping BEFORE any recommendation / series book-card tiles (data-track-tap="child").
        for el in main_root.descendants:
            if not getattr(el, "name", None):
                continue

            # Once we hit a child book card (e.g., "You may also like" or other volumes),
            # we have passed the hero section—stop immediately.
            if el.name == "div" and el.get("data-track-tap") == "child":
                break

            # Check for Coming Soon placeholder in the hero slot
            if el.name == "img" and self._is_coming_soon_src(el.get("src")):
                print("[BW] Hero cover slot is 'Coming Soon' placeholder; skipping")
                return None

            # Check for the hero cover <picture>
            if el.name == "picture":
                classes = " ".join(el.get("class") or [])
                if "cover" in classes.lower():
                    img = el.find("img")
                    if not img:
                        return None
                    raw_url = img.get("src") or self._pick_best_srcset_url(img.get("srcset"))
                    if self._is_coming_soon_src(raw_url):
                        print("[BW] Hero cover <picture> is 'Coming Soon'; skipping")
                        return None
                    return self._resolve_best_cover_url(raw_url)

        return None

    def _extract_novel_series_urls(self, soup: BeautifulSoup) -> list[str]:
        series_urls: list[str] = []
        seen: set[str] = set()

        for a in soup.select("a[href*='/series/']"):
            href = a.get("href")
            if not href:
                continue

            card = a
            container = a
            for _ in range(6):
                parent = container.parent
                if not parent or parent.name in ("body", "main", "[document]"):
                    break
                container = parent
                if len(container.select("a[href*='/series/']")) > 1:
                    break
                card = container

            card_text = card.get_text(" ", strip=True).upper()
            if "NOVEL" not in card_text:
                continue

            full_url = urljoin("https://bookwalker.com", href)
            if full_url not in seen:
                seen.add(full_url)
                series_urls.append(full_url)

        return series_urls

    def _matches_series_title(self, title: str, series_title: str) -> bool:
        ln_clean = re.sub(r"[^\w\s]", "", title.lower()).strip()
        bw_clean = re.sub(r"[^\w\s]", "", series_title.lower()).strip()
        ln_tokens = self.tokenize(title)
        bw_tokens = self.tokenize(series_title)

        if not ln_tokens or not bw_tokens:
            return False

        if ln_clean == bw_clean:
            return True

        overlap = set(ln_tokens) & set(bw_tokens)
        coverage = len(overlap) / len(set(ln_tokens))
        if len(ln_tokens) <= 2:
            reverse_coverage = len(overlap) / len(set(bw_tokens))
            seq_ratio = SequenceMatcher(None, ln_clean, bw_clean).ratio()
            if reverse_coverage < 0.50 and seq_ratio < 0.70:
                print(f"[BW] Series title rejected for '{title}' vs '{series_title}'")
                return False
            return True

        if coverage < 0.60:
            print(f"[BW] Token coverage too low ({coverage:.2f}) for {title}")
            return False

        return True

    def _extract_card_volume_token(self, card) -> str | None:
        for el in card.select("a[aria-label], [class*='title'] a, a[href*='/volume/']"):
            label = (el.get("aria-label") or el.get_text(" ", strip=True) or "").strip().lower()
            m = re.search(r"\bvol(?:ume)?\.?\s*([0-9]+(?:\.[0-9]+)?)\b", label)
            if m:
                return m.group(1)

        vol_chip = card.select_one("[class*='volumeDisplay']")
        if vol_chip:
            chip_text = vol_chip.get_text(" ", strip=True).lower()
            m = re.search(r"\bvol(?:ume)?\.?\s*([0-9]+(?:\.[0-9]+)?)\b", chip_text)
            if m:
                return m.group(1)

        return None

    def _matches_target_volume(
        self, href: str, combined_label: str, card_vol: str | None, volume: str
    ) -> bool:
        vol_norm = str(volume).lower().strip()
        vol_clean = re.sub(r"^(?:volume|vol\.?)\s*", "", vol_norm).strip()
        if not vol_clean:
            return False

        if card_vol is not None:
            return card_vol == vol_clean

        if "." in vol_clean:
            base, frac = vol_clean.split(".", 1)
            base_forms = NUM_WORDS.get(base, [base])
            frac_forms = NUM_WORDS.get(frac, [frac])
            base_re = "|".join(re.escape(x) for x in base_forms)
            frac_re = "|".join(re.escape(x) for x in frac_forms)
            kw_re = "part|pt|act|episode|side|bonus"
            frac_pat = (
                rf"(?:vol(?:ume)?[\s\-_:]*({base_re})|({base_re}))"
                rf"[\s\-_:,]*(?:({kw_re})[\s\-_:]*)?({frac_re})\b"
            )
            return bool(re.search(frac_pat, f"{href.lower()} {combined_label}", re.IGNORECASE))

        slug_pat = rf"(?:^|[\-/])(?:vol(?:ume)?[\-_]?)?{re.escape(vol_clean)}(?:$|[\-/?#])"
        label_pat = rf"\bvol(?:ume)?\.?\s*0*{re.escape(vol_clean)}\b"
        return bool(re.search(slug_pat, href.lower()) or re.search(label_pat, combined_label, re.IGNORECASE))

    def _find_volume_url(self, soup: BeautifulSoup, volume: str) -> str | None:
        cards = soup.select("div[data-track-tap='child'], div[class*='volumeCards'] > div")
        for card in cards:
            link = card.select_one("a[href*='/volume/']")
            if not link or not link.get("href"):
                continue
            href = link["href"]
            labels = " ".join(
                filter(
                    None,
                    [
                        link.get("aria-label", ""),
                        link.get_text(" ", strip=True),
                        " ".join(
                            a.get("aria-label", "") + " " + a.get_text(" ", strip=True)
                            for a in card.select("[class*='title'] a")
                        ),
                    ],
                )
            ).lower()
            card_vol = self._extract_card_volume_token(card)
            if self._matches_target_volume(href, labels, card_vol, volume):
                return urljoin("https://bookwalker.com", href)

        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "/volume/" not in href:
                continue
            combined = f"{a.get('aria-label', '')} {a.get_text(' ', strip=True)}".lower()
            if self._matches_target_volume(href, combined, None, volume):
                return urljoin("https://bookwalker.com", href)

        return None

    def fetch_cover(self, title: str, volume: str) -> str | None:
        print(f"[BW] Searching BookWalker for exact cover: {title} Vol {volume}")

        clean_q = re.sub(r"[’':,\(\)]", "", title).strip()
        search_url = f"https://bookwalker.com/browse?search={quote_plus(clean_q)}"
        search_html = self.fetch_page(search_url)
        if not search_html:
            return None

        soup = BeautifulSoup(search_html, "html.parser")
        series_urls = self._extract_novel_series_urls(soup)
        if not series_urls:
            print("[BW] No NOVEL series links matched")
            return None

        for series_url in series_urls[:3]:
            series_html = self.fetch_page(series_url)
            if not series_html:
                continue

            series_soup = BeautifulSoup(series_html, "html.parser")
            series_title_el = (
                series_soup.select_one("p[class*='title-page']")
                or series_soup.select_one("h1")
                or series_soup.select_one("title")
            )
            series_title = series_title_el.get_text(strip=True) if series_title_el else ""
            series_title = series_title.split(" | BookWalker")[0].split(" (Light Novel)")[0]

            if not self._matches_series_title(title, series_title):
                continue

            chosen_url = self._find_volume_url(series_soup, volume)
            if not chosen_url:
                print(f"[BW] Exact volume {volume} not found on {series_url}; no fallback")
                continue

            vol_html = self.fetch_page(chosen_url)
            if not vol_html:
                continue

            cover_url = self.parse(vol_html)
            if cover_url:
                return cover_url

        print(f"[BW] No valid exact-volume cover found for {title} Vol {volume}")
        return None