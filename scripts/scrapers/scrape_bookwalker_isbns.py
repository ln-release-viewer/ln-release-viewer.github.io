import os
import re
from difflib import SequenceMatcher
from urllib.parse import quote_plus, urljoin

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


class BookWalkerProvider:
    def __init__(self, flaresolverr_url: str | None = None, session_id: str = "bw_scraper_session"):
        # Dynamically pull from FLARESOLVERR_URL env var, or fallback to localhost
        self.flaresolverr_url = flaresolverr_url or os.getenv("FLARESOLVERR_URL", "http://localhost:8191/v1")
        self.session_id = session_id
        self._init_session()

    def _init_session(self):
        """Creates a persistent session in FlareSolverr to store Cloudflare cookies."""
        payload = {
            "cmd": "sessions.create",
            "session": self.session_id
        }
        try:
            res = requests.post(self.flaresolverr_url, json=payload, timeout=10)
            if res.status_code == 200:
                print(f"[BW] Created/reused FlareSolverr session: {self.session_id}")
        except Exception as e:
            print(f"[BW] Warning: Could not create FlareSolverr session on {self.flaresolverr_url}: {e}")

    def fetch_page_flaresolverr(self, url: str) -> str | None:
        """Executes GET request using the persistent FlareSolverr session."""
        payload = {
            "cmd": "request.get",
            "url": url,
            "session": self.session_id,
            "maxTimeout": 30000,
            "headers": HEADERS
        }
        try:
            res = requests.post(self.flaresolverr_url, json=payload, timeout=35)
            if res.status_code == 200:
                data = res.json()
                if data.get("status") == "ok":
                    return data["solution"]["response"]
                else:
                    print(f"[BW] FlareSolverr error status: {data.get('message')}")
        except Exception as e:
            print(f"[BW] FlareSolverr request failed for {url}: {e}")
        return None

    def destroy_session(self):
        """Clean up the FlareSolverr session when processing finishes."""
        payload = {"cmd": "sessions.destroy", "session": self.session_id}
        try:
            requests.post(self.flaresolverr_url, json=payload, timeout=5)
        except Exception:
            pass

    def tokenize(self, text: str) -> list[str]:
        text = text.lower()
        text = re.sub(r"[^a-z0-9\s]", " ", text)
        return [w for w in text.split() if w not in STOPWORDS and len(w) > 1]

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

        # A. Exact normalized match (e.g. "GATE" == "GATE") -> Always accept
        if ln_clean == bw_clean:
            return True

        # B. Calculate directional token coverage
        overlap = set(ln_tokens) & set(bw_tokens)
        coverage = len(overlap) / len(set(ln_tokens))

        # C. Guard against short/one-word false positives (e.g. "GATE" vs "Panguan: The Twelfth Gate")
        if len(ln_tokens) <= 2:
            reverse_coverage = len(overlap) / len(set(bw_tokens))
            seq_ratio = SequenceMatcher(None, ln_clean, bw_clean).ratio()

            if reverse_coverage < 0.50 and seq_ratio < 0.70:
                print(
                    f"[BW] Token match rejected for short title '{title}' vs '{series_title}' "
                    f"(rev_cov: {reverse_coverage:.2f}, seq_ratio: {seq_ratio:.2f})"
                )
                return False
            return True

        if coverage < 0.60:
            print(f"[BW] Token coverage too low ({coverage:.2f}) for {title}")
            return False

        return True

    def _extract_card_volume_token(self, card) -> str | None:
        for el in card.select("a[aria-label], [class*='title'] a, a[href*='/volume/'], a[href*='/de']"):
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
            link = card.select_one("a[href*='/volume/'], a[href*='/de']")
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
            if not ("/de" in href or "/volume/" in href):
                continue
            combined = f"{a.get('aria-label', '')} {a.get_text(' ', strip=True)}".lower()
            if self._matches_target_volume(href, combined, None, volume):
                return urljoin("https://bookwalker.com", href)

        return None

    def fetch_isbn(self, title: str, volume: str) -> tuple[str | None, str] | None:
        """
        Extracts ISBN-13/10 and product URL from BookWalker NOVEL volume listings.
        Returns tuple of (cleaned_isbn, target_url/series_url) or None if no series match.
        """
        print(f"[BW] Searching BookWalker for: {title} Vol {volume}")

        clean_q = re.sub(r"[’':,\(\)]", "", title).strip()
        search_url = f"https://bookwalker.com/browse?search={quote_plus(clean_q)}"

        search_html = self.fetch_page_flaresolverr(search_url)
        if not search_html:
            return None

        soup = BeautifulSoup(search_html, "html.parser")

        # 1. Match NOVEL Series Links without relying on hashed card/label class names
        series_links = self._extract_novel_series_urls(soup)
        if not series_links:
            print("[BW] No NOVEL series links matched")
            return None

        series_url = series_links[0]
        series_html = self.fetch_page_flaresolverr(series_url)
        if not series_html:
            return None

        series_soup = BeautifulSoup(series_html, "html.parser")

        # 2. Verify Title Similarity
        series_title_el = (
            series_soup.select_one("p[class*='title-page']")
            or series_soup.select_one("h1")
            or series_soup.select_one("title")
        )
        series_title = series_title_el.get_text(strip=True) if series_title_el else ""
        series_title = series_title.split(" | BookWalker")[0].split(" (Light Novel)")[0]

        if not self._matches_series_title(title, series_title):
            return None

        # 3. Locate Target Volume Page via card metadata/labels + slug
        chosen_url = self._find_volume_url(series_soup, volume)
        if not chosen_url:
            print(f"[BW] Vol {volume} not found on series page. Falling back to series URL.")
            return None, series_url

        # 4. Parse Details Page for ISBN
        vol_html = self.fetch_page_flaresolverr(chosen_url)
        if not vol_html:
            return None, series_url

        vol_soup = BeautifulSoup(vol_html, "html.parser")
        text_content = vol_soup.get_text()

        isbn_match = re.search(r"ISBN\s*:?\s*(978[0-9\-]{10,14}|979[0-9\-]{10,14})", text_content, re.IGNORECASE)
        if isbn_match:
            cleaned = re.sub(r"[^0-9X]", "", isbn_match.group(1).upper())
            if len(cleaned) in (10, 13):
                return cleaned, chosen_url

        # Fall back to series URL if ISBN extraction fails on the volume page
        return None, series_url

    def fetch_product_url(self, title: str, volume: str) -> str | None:
        """Resolves exact /volume/ URL if available, or /series/ URL without extra ISBN page fetches."""
        print(f"[BW] Resolving BookWalker link for: {title} Vol {volume}")

        clean_q = re.sub(r"[’':,\(\)]", "", title).strip()
        search_url = f"https://bookwalker.com/browse?search={quote_plus(clean_q)}"
        search_html = self.fetch_page_flaresolverr(search_url)
        if not search_html:
            return None

        soup = BeautifulSoup(search_html, "html.parser")
        series_links = self._extract_novel_series_urls(soup)
        if not series_links:
            print("[BW] No NOVEL series links matched")
            return None

        for series_url in series_links[:3]:
            series_html = self.fetch_page_flaresolverr(series_url)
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
            if chosen_url:
                return chosen_url

            # Volume not yet listed on matched series page: return exact matched series URL
            return series_url

        return None