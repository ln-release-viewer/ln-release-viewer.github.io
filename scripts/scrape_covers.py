from scrapers.yen_press_scraper import YenPressScraper
from scrapers.jnovel_scraper import JNovelScraper
from scrapers.bookwalker_scraper import BookWalkerScraper
from scrapers.seven_seas_scraper import SevenSeasScraper
from scrapers.crossinfinite_scraper import CrossInfiniteScraper
from scrapers.squareenix_scraper import SquareEnixScraper
from scrapers.hanashimedia_scraper import HanashiMediaScraper
from scrapers.generic_scraper import GenericScraper
from urllib.parse import quote_plus
from urllib.parse import urljoin
from PIL import Image
import numpy as np
import requests
import io
import re

STOPWORDS = {"the", "a", "an", "of", "and", "to", "in", "on", "for"}

def normalize_title(t: str) -> list[str]:
    t = t.lower()
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    return [w for w in t.split() if w]

def image_entropy(img: Image.Image) -> float:
    """Compute Shannon entropy of an image."""
    if img.mode != "RGB":
        img = img.convert("RGB")

    histogram = np.array(img.histogram())
    histogram = histogram / histogram.sum()
    histogram = histogram[histogram > 0]

    return -np.sum(histogram * np.log2(histogram))

def is_placeholder_image(content: bytes) -> bool:
    try:
        img = Image.open(io.BytesIO(content)).convert("RGB")

        ent = image_entropy(img)
        uniq = len(img.getcolors(maxcolors=256*256*256) or [])
        var = np.array(img.convert("L")).var()

        print(f"[IMG] Entropy={ent:.2f}, UniqueColors={uniq}, Variance={var:.0f}")

        # Strongest signals first
        if uniq < 8000:
            return True
        if var < 1000:
            return True

        # Entropy is weakest, but still useful
        if ent < 3.0:
            return True

        return False
    
    except Exception as e:
        print(f"[IMG] Error checking entropy: {e}")
        return False

class CoverScraper:
    def __init__(self, context):
        self.context = context

        # Scrapers
        self.bookwalker = BookWalkerScraper()
        self.yen = YenPressScraper()
        self.jnovel = JNovelScraper()
        self.seven = SevenSeasScraper()
        self.crossinf = CrossInfiniteScraper()
        self.squareenix = SquareEnixScraper()
        self.hanashimedia = HanashiMediaScraper()
        self.generic = GenericScraper()

    # PLAYWRIGHT FETCH
    async def fetch_page(self, url: str) -> str | None:
        page = await self.context.new_page()
        html = None

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)

            # BOOKWALKER hydration
            if "bookwalker.com" in url:
                try:
                    # Wait for React-rendered book cards or detail sections
                    await page.wait_for_selector(
                        "div.book-card-grid-view-module__A8__ha__root, "
                        "a[href*='/series/'], "
                        "a[href*='/volume/'], "
                        "p[class*='title-page']",
                        timeout=3000
                    )
                except:
                    pass

            # YEN PRESS hydration
            elif "yenpress.com" in url:
                try:
                    await page.wait_for_selector(
                        "img[src*='cover'], div[class*='BookDetail'], div.content-heading-txt, div.buy-from",
                        timeout=3000
                    )
                except:
                    pass

            # J-NOVEL hydration (very light)
            elif "j-novel.club" in url:
                try:
                    await page.wait_for_selector(
                        "img, h1, picture",
                        timeout=2000
                    )
                except:
                    pass

            # HANASHI MEDIA hydration
            elif "hanashi.media" in url:
                try:
                    # 1. Target the exact elements from the inspected DOM
                    # Wait for BOTH the image and the story div to land in the DOM
                    await page.wait_for_selector("img[src*='store-api.hanashi.media/ebooks/cover']", timeout=7000)
                    await page.wait_for_selector("div.whitespace-pre-wrap", timeout=7000)
                    
                    # 2. Give SvelteKit a short buffer (500ms - 1000ms) to finish reactivity/binding
                    await page.wait_for_timeout(750)
                except Exception as e:
                    # Fallback log to see if it timed out waiting for dynamic JS content
                    print(f"⚠️ Hanashi Media hydration wait timed out or failed: {e}")

            # GENERIC: no hydration needed
            else:
                await page.wait_for_timeout(200)

            html = await page.content()

        except Exception as e:
            print(f"⚠ Exception while fetching {url}: {e}")
            html = None

        finally:
            await page.close()

        return html


    async def get_cover(
        self,
        url: str,
        title: str = None,
        volume: str = None,
        is_short_story: bool = False,
    ) -> dict | str | None:
        # 1. Seven Seas (Selenium)
        if "sevenseasentertainment.com" in url:
            data = self.seven.get_cover(url)  # Returns dict: {"cover_url", "synopsis", "vendors"}
            if data and data.get("cover_url"):
                print(f"✔ Seven Seas cover & metadata fetched for {title} vol {volume}")
                return data
            elif data:
                # In case image failed/missing, but synopsis/vendors were extracted
                print(f"⚠️ Seven Seas metadata fetched without image for {title} vol {volume}")
                return data

            print(f"❌ Seven Seas failed to scrape {title} vol {volume}")
            return None

        html = await self.fetch_page(url)
        if not html:
            print(f"❌ No HTML fetched for {title} vol {volume} ({url}), skipping")
            return None

        # PLAYWRIGHT PARSERS
        # 2. Yen Press - Note: returns cover images
        if "yenpress.com" in url:
            yen_data = self.yen.parse(html)
            img_url = yen_data.get("cover_url")
            synopsis = yen_data.get("synopsis")
            vendors = yen_data.get("vendors")

            # Validate image if present
            valid_cover_url = None
            if img_url:
                try:
                    resp = requests.get(img_url, timeout=10)
                    if resp.status_code == 200 and not is_placeholder_image(resp.content):
                        valid_cover_url = img_url
                    else:
                        print("❌ Yen Press placeholder detected")
                except Exception as e:
                    print(f"❌ Error downloading Yen Press image: {e}")

            # Always log status accurately
            if valid_cover_url or synopsis:
                print(f"✔ Yen Press metadata fetched for {title} vol {volume}")

            # ALWAYS return structured payload as long as we parsed the page
            return {
                "cover_url": valid_cover_url,
                "synopsis": synopsis,
                "vendors": vendors
            }

        # 3. J-Novel Club
        if "j-novel.club" in url and volume:
            result = await self.jnovel.parse(
                html,
                url=url,
                volume=volume,
                is_short_story=is_short_story,
                title=title or "",
            )
            if result and result.get("cover_url"):
                print(f"✔ J-Novel Club cover & metadata saved for {title} vol {volume}")
                return result

        # 4. Cross Infinite World
        if "crossinfworld.com" in url:
            result = self.crossinf.parse(html, url=url)
            if result and result.get("cover_url"):
                print(f"✔ Cross Infinite World metadata saved for {title} vol {volume}")
                return result

        # 5. Square Enix
        if "squareenixmangaandbooks.square-enix-games.com" in url:
            result = await self.squareenix.parse(html, url=url)
            if result and result.get("cover_url"):
                print(f"✔ Square Enix metadata saved for {title} vol {volume}")
                return result

        # 6. Hanashi Media
        if "hanashi.media" in url:
            # Pass base_url instead of url
            data = self.hanashimedia.parse(html, base_url=url)
            
            if isinstance(data, dict):
                cover = data.get("cover_url")
                synopsis = data.get("synopsis")

                if cover or synopsis:
                    print(f"✔ Hanashi Media cover & metadata saved for {title} vol {volume}")
                    return data

            print(f"⚠️ Hanashi Media scraper completed, but no cover/synopsis found for {title} vol {volume}")

        # 7. BookWalker search fallback
        # BookWalker cover lookup (exact volume only, no fallback)
        if title and volume:
            bw_cover = self.bookwalker.fetch_cover(title, volume)
            if bw_cover:
                try:
                    resp = requests.get(bw_cover, timeout=10)
                    if resp.status_code == 200 and not is_placeholder_image(resp.content):
                        print(f"✔ BookWalker cover found for {title} Vol {volume}")
                        return bw_cover
                    print("[BW] Rejected placeholder cover image bytes")
                except Exception as e:
                    print(f"[BW] Error validating cover image: {e}")

        # 8. Generic fallback
        return self.generic.parse(html, expected_title=title)
