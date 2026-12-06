import re
from urllib.parse import urlparse
import aiohttp
from bs4 import BeautifulSoup

SPLIT_KEYWORDS = ["part", "pt", "pt.", "act", "episode", "interlude", "side", "bonus"]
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


class JNovelScraper:
    async def _url_exists(self, url: str) -> bool:
        """Verify image URL exists."""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.head(url, timeout=5) as resp:
                    return resp.status == 200
        except Exception:
            return False

    def _extract_anchor_volume_id(self, url: str) -> str | None:
        if not url:
            return None
        fragment = urlparse(url).fragment.strip().lower()
        match = re.fullmatch(r"volume-(\d+)", fragment)
        return match.group(1) if match else None

    def _find_by_anchor_id(self, soup: BeautifulSoup, anchor_num: str):
        anchor_id = f"volume-{anchor_num}"

        # Check direct element with id="volume-<n>"
        direct = soup.find(id=anchor_id)
        if direct:
            if direct.name == "div":
                return direct
            parent_div = direct.find_parent("div", id=re.compile(r"^volume-\d+$")) or direct.find_parent("div")
            if parent_div:
                return parent_div

        # Check anchor link pointing to href="#volume-<n>"
        anchor_link = soup.find("a", href=f"#{anchor_id}")
        if anchor_link:
            container = anchor_link.find_parent("div", id=re.compile(r"^volume-\d+$"))
            if container:
                return container
            curr = anchor_link.parent
            for _ in range(4):
                if not curr:
                    break
                if curr.name in ("div", "section", "article") and curr.find("img"):
                    return curr
                curr = curr.parent

        return None

    def _is_short_story_heading(self, text: str) -> bool:
        return "short story" in text or "short stories" in text

    def _target_collection_number(self, vol_str: str, title: str) -> str | None:
        match = re.search(r"\b(\d+)\b", vol_str)
        if match:
            return match.group(1)
        title_match = re.search(
            r"(?:short\s+stor(?:y|ies)(?:\s+collection)?|vol(?:ume)?)\s*#?\s*(\d+)\b",
            title.lower(),
        )
        return title_match.group(1) if title_match else None

    def _anchor_heading_conflicts(self, container, vol_str: str, short_story_mode: bool) -> bool:
        """
        Return True only when a non-short-story volume anchor points to a container
        whose heading explicitly names a DIFFERENT 'Volume <N>' (e.g., a stale #volume-1 link).
        Custom labels like 'Level 23' return False and are trusted.
        """
        if short_story_mode or not re.fullmatch(r"\d+", vol_str):
            return False

        header = container.find(["h1", "h2", "h3", "h4", "h5", "h6"])
        if not header:
            return False

        header_text = re.sub(r"\s+", " ", header.get_text(" ", strip=True).lower())
        if self._is_short_story_heading(header_text):
            return True

        vol_match = re.search(r"\bvolume\s+(\d+)\b", header_text)
        return bool(vol_match and vol_match.group(1) != vol_str)

    async def parse(
        self,
        html: str,
        url: str = "",
        volume: float | int | str | None = None,
        is_short_story: bool = False,
        title: str = "",
    ) -> dict | None:
        soup = BeautifulSoup(html, "html.parser")
        vol_str = str(volume).strip() if volume is not None else ""
        short_story_mode = bool(
            is_short_story
            or re.search(r"\bshort\s+stor(?:y|ies)\b", (title or "").lower())
            or "short-story" in (url or "").lower()
        )

        cover_url = None
        synopsis = None
        container = None
        containers = soup.find_all("div", id=re.compile(r"volume-\d+"))
        anchor_num = self._extract_anchor_volume_id(url)

        # 1. Short story path: trust #volume-<n> anchor first, then short-story headings
        if short_story_mode:
            if anchor_num:
                container = self._find_by_anchor_id(soup, anchor_num)

            if not container:
                target_num = self._target_collection_number(vol_str, title)
                for c in containers:
                    header = c.find(["h1", "h2", "h3", "h4", "h5", "h6"])
                    if not header:
                        continue
                    header_text = re.sub(r"\s+", " ", header.get_text(" ", strip=True).lower())
                    if not self._is_short_story_heading(header_text):
                        continue
                    if target_num:
                        if re.search(rf"\b{re.escape(target_num)}\b", header_text):
                            container = c
                            break
                    else:
                        container = c
                        break

        # 2. Standard whole-number volume path: match heading text first, then validated #volume-<n> anchor
        elif volume is not None and "." not in vol_str:
            for c in containers:
                header = c.find(["h1", "h2", "h3", "h4", "h5", "h6"])
                if not header:
                    continue

                header_text = re.sub(r"\s+", " ", header.get_text(" ", strip=True).lower())
                if self._is_short_story_heading(header_text):
                    continue

                if re.search(rf"\bvolume\s+{re.escape(vol_str)}\b", header_text):
                    if not any(k in header_text for k in SPLIT_KEYWORDS):
                        container = c
                        break

            # Do NOT match div#volume-{volume} by positional index; use URL anchor if non-conflicting
            if not container and anchor_num:
                candidate = self._find_by_anchor_id(soup, anchor_num)
                if candidate and not self._anchor_heading_conflicts(candidate, vol_str, short_story_mode):
                    container = candidate

        # 3. Fractional volume path: match heading text first, then #volume-<n> anchor
        elif "." in vol_str:
            base, frac = vol_str.split(".", 1)
            for c in containers:
                header = c.find("h2")
                if not header:
                    continue

                text = re.sub(r"\s+", " ", header.get_text(" ", strip=True).lower())
                if self._is_short_story_heading(text) or f"volume {base}" not in text:
                    continue

                has_keyword = any(re.search(rf"\b{re.escape(k)}\b", text) for k in SPLIT_KEYWORDS)
                if not has_keyword:
                    continue

                frac_forms = NUM_WORDS.get(frac, [frac])
                if any(re.search(rf"\b{re.escape(f)}\b", text) for f in frac_forms):
                    container = c
                    break

            if not container and anchor_num:
                container = self._find_by_anchor_id(soup, anchor_num)

        # 4. Extract cover URL and synopsis from the matched container
        if container:
            img = container.find("img")
            if img:
                src = img.get("src") or img.get("data-src")
                if src:
                    url_960 = src.replace("/240/", "/960/")
                    url_480 = src.replace("/240/", "/480/")
                    for candidate in (url_960, url_480, src):
                        if await self._url_exists(candidate):
                            cover_url = candidate
                            break

            p_nodes = container.find_all("p")
            synopsis_parts = [
                p.get_text(strip=True)
                for p in p_nodes
                if p.get_text(strip=True)
                and not p.get_text(strip=True).startswith("Published")
                and not p.get_text(strip=True).startswith("ISBN")
            ]
            if synopsis_parts:
                synopsis = "\n\n".join(synopsis_parts)

        # 5. Use og:image fallback only when not scraping a short story collection
        if not cover_url and not short_story_mode:
            tag = soup.find("meta", property="og:image")
            if tag and tag.get("content"):
                cover_url = tag["content"]

        return {
            "cover_url": cover_url,
            "synopsis": synopsis,
        }