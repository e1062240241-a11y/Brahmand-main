"""Helpers for dynamic Open Graph link previews and SEO sitemap generation."""
import html
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote, urlparse

DEFAULT_BRAHMAND_LOGO = "https://brahmandfeed23.b-cdn.net/assets/brahmand_app_icon_v2.png"
APP_BASE_URL = "https://brahmand.app"
BACKEND_FALLBACK_BASE = "https://brahmand-backend-hi4rz6fdrq-uc.a.run.app"
PLAY_STORE_URL = "https://play.google.com/store/apps/details?id=com.brahmand.app"
APP_STORE_URL = "https://apps.apple.com/in/app/brahmand-app/id6765467224"

_VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".3gp", ".avi")
_IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp", ".heic")

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@lru_cache(maxsize=1)
def _load_temple_image_map() -> Dict[str, str]:
    path = _DATA_DIR / "temple_image_urls.json"
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


@lru_cache(maxsize=1)
def _load_normalized_temple_image_map() -> Dict[str, str]:
    raw = _load_temple_image_map()
    normalized: Dict[str, str] = {}
    for k, v in raw.items():
        if isinstance(v, str) and v:
            normalized[_normalize_slug(k)] = v
    return normalized


def _normalize_slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")


def normalize_public_url(url: Any, backend_base: str = BACKEND_FALLBACK_BASE) -> Optional[str]:
    """Return an absolute http(s) URL usable by social crawlers, or None."""
    if not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned or cleaned.startswith("data:") or cleaned.startswith("blob:") or cleaned.startswith("file:"):
        return None
    if cleaned.startswith("https://") or cleaned.startswith("http://"):
        return cleaned
    if cleaned.startswith("/"):
        base = (backend_base or BACKEND_FALLBACK_BASE).rstrip("/")
        return f"{base}{cleaned}"
    return None


def _is_video_url(url: str) -> bool:
    path = urlparse(url).path.lower()
    return any(path.endswith(ext) for ext in _VIDEO_EXTENSIONS)


def _is_probable_image_url(url: str) -> bool:
    if _is_video_url(url):
        return False
    path = urlparse(url).path.lower()
    if any(path.endswith(ext) for ext in _IMAGE_EXTENSIONS):
        return True
    # Firebase Storage / Bunny / CDN URLs without explicit extensions (not video)
    return True


def pick_post_preview_media(post: Optional[Dict[str, Any]], backend_base: str = BACKEND_FALLBACK_BASE) -> Tuple[str, Optional[str], bool]:
    """Return (og_image_url, og_video_url, is_custom_image) for a post."""
    if not post or not isinstance(post, dict):
        return DEFAULT_BRAHMAND_LOGO, None, False

    media_type = str(post.get("media_type") or post.get("mediaType") or "").strip().lower()
    raw_media_url = normalize_public_url(
        post.get("media_url") or post.get("mediaUrl") or post.get("video_url"),
        backend_base,
    )

    og_video_url: Optional[str] = None
    if raw_media_url and (media_type.startswith("video") or _is_video_url(raw_media_url)):
        og_video_url = raw_media_url

    # Prefer explicit thumbnail / poster / image fields first, then non-video media_url
    image_candidates: List[Any] = [
        post.get("thumbnail_url"),
        post.get("thumbnailUrl"),
        post.get("thumb_url"),
        post.get("poster_url"),
        post.get("cover_url"),
        post.get("preview_url"),
        post.get("image_url"),
        post.get("imageUrl"),
        post.get("image"),
    ]
    media_urls = post.get("media_urls") or post.get("images")
    if isinstance(media_urls, list):
        image_candidates.extend(media_urls)
    if raw_media_url and not og_video_url:
        image_candidates.append(raw_media_url)

    for candidate in image_candidates:
        resolved = normalize_public_url(candidate, backend_base)
        if resolved and _is_probable_image_url(resolved):
            return resolved, og_video_url, True

    return DEFAULT_BRAHMAND_LOGO, og_video_url, False


def pick_profile_preview_image(user_doc: Optional[Dict[str, Any]], backend_base: str = BACKEND_FALLBACK_BASE) -> Tuple[str, bool]:
    """Return (og_image_url, is_custom_image) for a user profile."""
    if not user_doc or not isinstance(user_doc, dict):
        return DEFAULT_BRAHMAND_LOGO, False

    for field in ("photo", "photo_url", "photoUrl", "avatar", "profile_image", "image_url"):
        resolved = normalize_public_url(user_doc.get(field), backend_base)
        if resolved and _is_probable_image_url(resolved):
            return resolved, True

    return DEFAULT_BRAHMAND_LOGO, False


def pick_temple_preview_image(
    temple_doc: Optional[Dict[str, Any]],
    temple_id: str = "",
    backend_base: str = BACKEND_FALLBACK_BASE,
) -> Tuple[str, bool]:
    """Return (og_image_url, is_custom_image) for a temple."""
    if temple_doc and isinstance(temple_doc, dict):
        candidates: List[Any] = [
            temple_doc.get("image_url"),
            temple_doc.get("imageUrl"),
            temple_doc.get("banner_url"),
            temple_doc.get("photo"),
            temple_doc.get("image"),
        ]
        images = temple_doc.get("images")
        if isinstance(images, list):
            candidates.extend(images)
        for candidate in candidates:
            resolved = normalize_public_url(candidate, backend_base)
            if resolved and _is_probable_image_url(resolved):
                return resolved, True

    image_map = _load_temple_image_map()
    norm_map = _load_normalized_temple_image_map()

    lookup_keys = [temple_id]
    if temple_doc and isinstance(temple_doc, dict):
        lookup_keys.extend([
            str(temple_doc.get("temple_id") or ""),
            str(temple_doc.get("id") or ""),
            str(temple_doc.get("slug") or ""),
            str(temple_doc.get("name") or ""),
        ])

    for raw_key in lookup_keys:
        key = raw_key.strip()
        if not key:
            continue
        if key in image_map:
            return image_map[key], True
        norm = _normalize_slug(key)
        if norm in norm_map:
            return norm_map[norm], True

    return DEFAULT_BRAHMAND_LOGO, False


async def resolve_temple_for_preview(db: Any, temple_id: str) -> Optional[Dict[str, Any]]:
    """Find temple metadata from Firestore or TEMPLE_SEED_DATA."""
    clean_id = str(temple_id or "").strip()
    if not clean_id:
        return None

    if db is not None:
        try:
            doc = await db.get_document("temples", clean_id)
            if doc:
                return doc
        except Exception:
            pass
        for field in ("temple_id", "slug"):
            try:
                doc = await db.find_one("temples", [(field, "==", clean_id)])
                if doc:
                    return doc
            except Exception:
                pass

    try:
        from data.temple_seed_data import TEMPLE_SEED_DATA
        target_norm = _normalize_slug(clean_id)
        for item in TEMPLE_SEED_DATA:
            tid = str(item.get("temple_id") or "")
            if tid == clean_id or _normalize_slug(tid) == target_norm:
                return item
            if _normalize_slug(str(item.get("name") or "")) == target_norm:
                return item
    except Exception:
        pass

    return None


def render_og_html(
    *,
    title: str,
    description: str,
    canonical_url: str,
    og_image: str,
    is_custom_image: bool,
    deep_link_url: str,
    og_type: str = "website",
    og_video: Optional[str] = None,
    badge_label: str = "BRAHMAND • DAILY SANATAN COMMUNITY",
    avatar_style: bool = False,
) -> str:
    """Render an escaped HTML page with Open Graph + Twitter cards and app deep-link CTA."""
    safe_title = html.escape(title or "Brahmand", quote=True)
    safe_desc = html.escape(description or "Connect with your daily Sanatan community on Brahmand.", quote=True)
    safe_url = html.escape(canonical_url or APP_BASE_URL, quote=True)
    safe_image = html.escape(og_image or DEFAULT_BRAHMAND_LOGO, quote=True)
    safe_logo = html.escape(DEFAULT_BRAHMAND_LOGO, quote=True)
    safe_deep_link = html.escape(deep_link_url or "sanatanlok://home", quote=True)
    safe_og_type = html.escape(og_type or "website", quote=True)
    safe_badge = html.escape(badge_label, quote=True)
    safe_play = html.escape(PLAY_STORE_URL, quote=True)
    safe_apple = html.escape(APP_STORE_URL, quote=True)

    video_meta = ""
    if og_video:
        safe_video = html.escape(og_video, quote=True)
        video_meta = f"""
    <meta property="og:video" content="{safe_video}" />
    <meta property="og:video:secure_url" content="{safe_video}" />
    <meta property="og:video:type" content="video/mp4" />"""

    if is_custom_image:
        hero_cls = "hero-avatar" if avatar_style else "hero-media"
        hero_markup = f'<img src="{safe_image}" alt="{safe_title}" class="{hero_cls}" />'
    else:
        hero_markup = f'<img src="{safe_logo}" alt="Brahmand App Logo" class="hero-logo" />'

    js_deep_link = json.dumps(deep_link_url or "sanatanlok://home")
    js_play = json.dumps(PLAY_STORE_URL)
    js_apple = json.dumps(APP_STORE_URL)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_title}</title>
  <meta name="description" content="{safe_desc}" />
  <meta name="robots" content="index, follow" />
  <link rel="canonical" href="{safe_url}" />
  <meta property="og:title" content="{safe_title}" />
  <meta property="og:site_name" content="Brahmand" />
  <meta property="og:description" content="{safe_desc}" />
  <meta property="og:type" content="{safe_og_type}" />
  <meta property="og:url" content="{safe_url}" />
  <meta property="og:image" content="{safe_image}" />
  <meta property="og:image:secure_url" content="{safe_image}" />{video_meta}
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{safe_title}" />
  <meta name="twitter:description" content="{safe_desc}" />
  <meta name="twitter:image" content="{safe_image}" />
  <link rel="icon" href="{safe_logo}" />
  <link rel="apple-touch-icon" href="{safe_logo}" />
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
      background: #FDFBF7;
      color: #2C1810;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 24px 16px;
    }}
    .card {{
      background: #FFFFFF;
      max-width: 440px;
      width: 100%;
      border-radius: 24px;
      padding: 24px;
      text-align: center;
      box-shadow: 0 12px 36px rgba(139, 46, 26, 0.10);
      border: 1px solid rgba(212, 175, 55, 0.35);
    }}
    .brand-bar {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      background: #FFF6EC;
      border: 1px solid rgba(255, 107, 0, 0.22);
      border-radius: 999px;
      padding: 6px 12px;
      margin-bottom: 18px;
    }}
    .brand-bar img {{
      width: 22px;
      height: 22px;
      border-radius: 6px;
      object-fit: cover;
    }}
    .brand-bar span {{
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.6px;
      color: #8F1C14;
    }}
    .hero-media {{
      width: 100%;
      max-height: 360px;
      object-fit: cover;
      border-radius: 16px;
      margin-bottom: 18px;
      background: #FFF3E6;
    }}
    .hero-avatar {{
      width: 112px;
      height: 112px;
      border-radius: 56px;
      object-fit: cover;
      margin: 0 auto 16px;
      display: block;
      border: 3px solid #FF6B00;
    }}
    .hero-logo {{
      width: 96px;
      height: 96px;
      border-radius: 22px;
      object-fit: cover;
      margin: 0 auto 16px;
      display: block;
      box-shadow: 0 8px 20px rgba(184, 51, 42, 0.18);
    }}
    h1 {{
      font-size: 20px;
      line-height: 1.35;
      color: #3D1A0E;
      margin-bottom: 10px;
    }}
    p.desc {{
      font-size: 14px;
      line-height: 1.5;
      color: #5E4B43;
      margin-bottom: 20px;
      word-break: break-word;
    }}
    .btn-primary {{
      display: block;
      width: 100%;
      background: linear-gradient(135deg, #FF7B00, #C93A12);
      color: #FFFFFF;
      text-decoration: none;
      font-size: 15px;
      font-weight: 700;
      padding: 14px 18px;
      border-radius: 12px;
      margin-bottom: 12px;
    }}
    .store-row {{
      display: flex;
      gap: 10px;
      justify-content: center;
    }}
    .btn-secondary {{
      flex: 1;
      display: inline-block;
      background: #FDF6EC;
      color: #802E17;
      text-decoration: none;
      font-size: 12px;
      font-weight: 600;
      padding: 10px 12px;
      border-radius: 10px;
      border: 1px solid rgba(212, 175, 55, 0.35);
    }}
  </style>
</head>
<body>
  <div class="card">
    <div class="brand-bar">
      <img src="{safe_logo}" alt="Brahmand" />
      <span>{safe_badge}</span>
    </div>
    {hero_markup}
    <h1>{safe_title}</h1>
    <p class="desc">{safe_desc}</p>
    <a id="openAppBtn" href="{safe_deep_link}" class="btn-primary">Open in Brahmand App</a>
    <div class="store-row">
      <a href="{safe_play}" class="btn-secondary">Google Play</a>
      <a href="{safe_apple}" class="btn-secondary">App Store</a>
    </div>
  </div>
  <script>
    (function() {{
      var ua = navigator.userAgent || '';
      var isMobile = /android|iphone|ipad|ipod/i.test(ua);
      var deepLink = {js_deep_link};
      var isIOS = /iPad|iPhone|iPod/.test(ua);
      var fallbackStore = isIOS ? {js_apple} : {js_play};
      if (isMobile) {{
        var hidden = false;
        document.addEventListener('visibilitychange', function() {{
          if (document.hidden) hidden = true;
        }});
        window.location.href = deepLink;
        setTimeout(function() {{
          if (!hidden) {{
            var btn = document.getElementById('openAppBtn');
            if (btn) btn.href = fallbackStore;
          }}
        }}, 1400);
      }}
    }})();
  </script>
</body>
</html>"""


def build_sitemap_xml(extra_temples: Optional[Iterable[Dict[str, Any]]] = None) -> str:
    """Generate a comprehensive sitemap.xml for Google Search indexing."""
    static_entries = [
        ("/", "daily", "1.0"),
        ("/download/", "weekly", "0.9"),
        ("/library", "weekly", "0.9"),
        ("/library/bhagavad-gita-3d", "weekly", "0.9"),
        ("/library/ramcharitmanas", "weekly", "0.9"),
        ("/library/ramayan", "weekly", "0.8"),
        ("/library/mahabharata", "weekly", "0.8"),
        ("/library/rigveda", "weekly", "0.8"),
        ("/library/yajurveda", "weekly", "0.8"),
        ("/library/atharvaved", "weekly", "0.8"),
        ("/library/upanishads", "weekly", "0.8"),
        ("/library/yoga-sutras", "weekly", "0.8"),
        ("/library/katha", "weekly", "0.8"),
        ("/library/featured", "weekly", "0.8"),
        ("/jaap", "daily", "0.8"),
        ("/live-mantra", "daily", "0.8"),
        ("/panchang", "daily", "0.9"),
        ("/astrology", "daily", "0.8"),
        ("/horoscope", "daily", "0.8"),
        ("/festivals", "weekly", "0.8"),
        ("/my-krishna", "weekly", "0.8"),
        ("/shravan-paath", "weekly", "0.7"),
        ("/privacy-policy/", "monthly", "0.3"),
    ]

    seen_locs = set()
    url_blocks: List[str] = []

    def _add_url(path: str, changefreq: str, priority: str) -> None:
        loc = f"{APP_BASE_URL}{path}"
        if loc in seen_locs:
            return
        seen_locs.add(loc)
        safe_loc = html.escape(loc, quote=False)
        url_blocks.append(
            f"  <url>\n"
            f"    <loc>{safe_loc}</loc>\n"
            f"    <changefreq>{changefreq}</changefreq>\n"
            f"    <priority>{priority}</priority>\n"
            f"  </url>"
        )

    for path, freq, prio in static_entries:
        _add_url(path, freq, prio)

    try:
        from data.temple_seed_data import TEMPLE_SEED_DATA
        for t in TEMPLE_SEED_DATA:
            tid = str(t.get("temple_id") or "").strip()
            if tid:
                _add_url(f"/temple/{quote(tid, safe='-._~')}", "weekly", "0.7")
    except Exception:
        pass

    if extra_temples:
        for t in extra_temples:
            if not isinstance(t, dict):
                continue
            tid = str(t.get("slug") or t.get("temple_id") or t.get("id") or "").strip()
            if tid:
                _add_url(f"/temple/{quote(tid, safe='-._~')}", "weekly", "0.7")

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(url_blocks)
        + "\n</urlset>\n"
    )
