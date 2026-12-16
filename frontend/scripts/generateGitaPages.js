const fs = require('fs');
const path = require('path');

const GITA_DATA_DIR = path.resolve(
  __dirname,
  '..',
  '..',
  'backend',
  'data',
  'bhavykhatri DharmicData bhavykhatri-AddTransForGita SrimadBhagvadGita'
);
const DIST_DIR = path.resolve(__dirname, '..', 'dist');
const GITA_OUT_DIR = path.join(DIST_DIR, 'gita');
const PUBLIC_SITEMAP = path.resolve(__dirname, '..', 'public', 'sitemap.xml');
const DIST_SITEMAP = path.join(DIST_DIR, 'sitemap.xml');

const APP_ICON = 'https://brahmandfeed23.b-cdn.net/assets/brahmand_app_icon_v2.png';
const BASE_URL = 'https://brahmand.app';

const CHAPTER_NAMES = {
  1: { en: 'Arjuna Vishada Yoga', hi: 'अर्जुन विषाद योग' },
  2: { en: 'Sankhya Yoga', hi: 'सांख्य योग' },
  3: { en: 'Karma Yoga', hi: 'कर्म योग' },
  4: { en: 'Jnana Karma Sanyasa Yoga', hi: 'ज्ञान कर्म संन्यास योग' },
  5: { en: 'Karma Sanyasa Yoga', hi: 'कर्म संन्यास योग' },
  6: { en: 'Dhyana Yoga', hi: 'ध्यान योग' },
  7: { en: 'Jnana Vijnana Yoga', hi: 'ज्ञान विज्ञान योग' },
  8: { en: 'Aksara Brahma Yoga', hi: 'अक्षर ब्रह्म योग' },
  9: { en: 'Raja Vidya Raja Guhya Yoga', hi: 'राजविद्या राजगुह्य योग' },
  10: { en: 'Vibhuti Yoga', hi: 'विभूति योग' },
  11: { en: 'Vishwaroopa Darshana Yoga', hi: 'विश्वरूप दर्शन योग' },
  12: { en: 'Bhakti Yoga', hi: 'भक्ति योग' },
  13: { en: 'Kshetra Kshetrajna Vibhaga Yoga', hi: 'क्षेत्र क्षेत्रज्ञ विभाग योग' },
  14: { en: 'Gunatraya Vibhaga Yoga', hi: 'गुणत्रय विभाग योग' },
  15: { en: 'Purushottama Yoga', hi: 'पुरुषोत्तम योग' },
  16: { en: 'Daivasura Sampad Vibhaga Yoga', hi: 'दैवासुर सम्पद् विभाग योग' },
  17: { en: 'Shraddhatraya Vibhaga Yoga', hi: 'श्रद्धात्रय विभाग योग' },
  18: { en: 'Moksha Sanyasa Yoga', hi: 'मोक्ष संन्यास योग' },
};

function esc(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function cleanText(str) {
  return String(str || '')
    .replace(/^[।\s\d.\-–]+/, '')
    .trim();
}

function pickTranslation(translations, keys) {
  if (!translations || typeof translations !== 'object') return '';
  for (const key of keys) {
    const val = translations[key];
    if (val && !/no such translation|did not comment/i.test(val)) {
      return cleanText(val);
    }
  }
  return '';
}

const SHARED_STYLES = `
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background: #FDFBF7; color: #2C2C2C; line-height: 1.65; }
  header { background: #FFFFFF; border-bottom: 1px solid rgba(212, 175, 55, 0.35); padding: 14px 20px; position: sticky; top: 0; z-index: 20; }
  .nav { max-width: 840px; margin: 0 auto; display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .brand { display: flex; align-items: center; gap: 10px; text-decoration: none; color: #8F1C14; font-weight: 800; letter-spacing: 1px; font-size: 18px; }
  .brand img { width: 34px; height: 34px; border-radius: 8px; }
  .nav-cta { background: linear-gradient(135deg, #B8332A 0%, #8F1C14 100%); color: #FFFFFF; text-decoration: none; padding: 9px 16px; border-radius: 10px; font-size: 13px; font-weight: 700; }
  main { max-width: 840px; margin: 0 auto; padding: 24px 18px 56px; }
  .crumbs { font-size: 13px; color: #6B7280; margin-bottom: 14px; }
  .crumbs a { color: #8F1C14; text-decoration: none; font-weight: 600; }
  .card { background: #FFFFFF; border: 1px solid rgba(212, 175, 55, 0.4); border-radius: 18px; padding: 24px 20px; box-shadow: 0 8px 24px rgba(139, 46, 26, 0.06); margin-bottom: 20px; }
  .eyebrow { font-size: 12px; font-weight: 700; letter-spacing: 1.2px; text-transform: uppercase; color: #FF6B00; margin-bottom: 6px; }
  h1 { font-size: 24px; color: #8F1C14; line-height: 1.3; margin-bottom: 14px; }
  .sanskrit { font-size: 19px; font-weight: 600; color: #1F2937; background: #FDF6EC; border-left: 4px solid #FF6B00; padding: 16px; border-radius: 10px; white-space: pre-line; margin-bottom: 18px; }
  .block { margin-bottom: 16px; }
  .block-label { font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.8px; color: #8F1C14; margin-bottom: 4px; }
  .block p { font-size: 15px; color: #374151; }
  .cta-box { text-align: center; margin-top: 22px; padding-top: 18px; border-top: 1px solid rgba(212, 175, 55, 0.35); }
  .btn-primary { display: inline-block; background: linear-gradient(135deg, #B8332A 0%, #8F1C14 100%); color: #FFFFFF; text-decoration: none; padding: 13px 22px; border-radius: 12px; font-weight: 700; font-size: 15px; box-shadow: 0 6px 18px rgba(143, 28, 20, 0.25); }
  .pager { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-top: 16px; }
  .pager a { color: #8F1C14; text-decoration: none; font-weight: 700; font-size: 14px; background: #FFFFFF; border: 1px solid rgba(212, 175, 55, 0.45); padding: 10px 14px; border-radius: 10px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; margin-top: 14px; }
  .grid a { display: block; text-decoration: none; background: #FFFFFF; border: 1px solid rgba(212, 175, 55, 0.4); border-radius: 10px; padding: 12px; color: #8F1C14; font-weight: 700; font-size: 14px; }
  .grid a span { display: block; font-size: 12px; font-weight: 400; color: #4B5563; margin-top: 2px; }
  footer { text-align: center; padding: 20px; font-size: 13px; color: #6B7280; }
`;

function renderHeader() {
  return `<header><nav class="nav"><a class="brand" href="${BASE_URL}/"><img src="${APP_ICON}" alt="Brahmand Logo" /><span>BRAHMAND</span></a><a class="nav-cta" href="/download/">Download App</a></nav></header>`;
}

function renderVersePage({ chapter, verse, text, hindi, english, prevUrl, nextUrl }) {
  const chMeta = CHAPTER_NAMES[chapter] || { en: `Chapter ${chapter}`, hi: `अध्याय ${chapter}` };
  const pageUrl = `${BASE_URL}/gita/chapter-${chapter}/verse-${verse}/`;
  const title = `Bhagavad Gita Chapter ${chapter} Verse ${verse} Meaning in Hindi & English | Brahmand`;
  const descSource = english || hindi || text;
  const desc = `Bhagavad Gita ${chapter}.${verse} (${chMeta.en}): ${descSource.slice(0, 125).replace(/\s+/g, ' ')} Read Sanskrit shloka, Hindi & English meaning on Brahmand.`;

  const jsonLd = JSON.stringify([
    {
      '@context': 'https://schema.org',
      '@type': 'Article',
      headline: `Bhagavad Gita Chapter ${chapter} Verse ${verse}`,
      inLanguage: ['sa', 'hi', 'en'],
      url: pageUrl,
      publisher: { '@type': 'Organization', name: 'Brahmand', url: BASE_URL },
    },
    {
      '@context': 'https://schema.org',
      '@type': 'BreadcrumbList',
      itemListElement: [
        { '@type': 'ListItem', position: 1, name: 'Home', item: `${BASE_URL}/` },
        { '@type': 'ListItem', position: 2, name: 'Bhagavad Gita', item: `${BASE_URL}/gita/` },
        { '@type': 'ListItem', position: 3, name: `Chapter ${chapter}`, item: `${BASE_URL}/gita/chapter-${chapter}/` },
        { '@type': 'ListItem', position: 4, name: `Verse ${verse}`, item: pageUrl },
      ],
    },
  ]);

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>${esc(title)}</title>
  <meta name="description" content="${esc(desc)}" />
  <meta name="keywords" content="Bhagavad Gita Chapter ${chapter} Verse ${verse}, Gita ${chapter}.${verse} meaning in Hindi, Gita ${chapter}.${verse} English, ${esc(chMeta.en)}, Brahmand" />
  <meta name="robots" content="index, follow" />
  <link rel="canonical" href="${pageUrl}" />
  <meta property="og:title" content="${esc(title)}" />
  <meta property="og:site_name" content="Brahmand" />
  <meta property="og:url" content="${pageUrl}" />
  <meta property="og:description" content="${esc(desc)}" />
  <meta property="og:type" content="article" />
  <meta property="og:image" content="${APP_ICON}" />
  <meta name="twitter:card" content="summary" />
  <meta name="twitter:title" content="${esc(title)}" />
  <meta name="twitter:description" content="${esc(desc)}" />
  <meta name="twitter:image" content="${APP_ICON}" />
  <link rel="icon" href="${APP_ICON}" />
  <script type="application/ld+json">${jsonLd}</script>
  <style>${SHARED_STYLES}</style>
</head>
<body>
  ${renderHeader()}
  <main>
    <nav class="crumbs" aria-label="Breadcrumb">
      <a href="/">Home</a> › <a href="/gita/">Bhagavad Gita</a> › <a href="/gita/chapter-${chapter}/">Chapter ${chapter}: ${esc(chMeta.en)}</a> › Verse ${verse}
    </nav>
    <article class="card">
      <div class="eyebrow">Srimad Bhagavad Gita • Chapter ${chapter}, Verse ${verse} (${esc(chMeta.hi)})</div>
      <h1>Bhagavad Gita Chapter ${chapter} Verse ${verse} Meaning in Hindi &amp; English</h1>
      <div class="sanskrit">${esc(text)}</div>
      ${hindi ? `<div class="block"><div class="block-label">Hindi Meaning (हिंदी अर्थ)</div><p>${esc(hindi)}</p></div>` : ''}
      ${english ? `<div class="block"><div class="block-label">English Translation</div><p>${esc(english)}</p></div>` : ''}
      <div class="cta-box">
        <a class="btn-primary" href="/download/">Read &amp; Listen Audio Chapter ${chapter} in Brahmand App ➔</a>
      </div>
    </article>
    <nav class="pager" aria-label="Verse navigation">
      ${prevUrl ? `<a href="${prevUrl}">← Previous Shloka</a>` : `<a href="/gita/chapter-${chapter}/">← Chapter ${chapter}</a>`}
      <a href="/gita/chapter-${chapter}/">All Chapter ${chapter} Verses</a>
      ${nextUrl ? `<a href="${nextUrl}">Next Shloka →</a>` : `<a href="/gita/">All 18 Chapters →</a>`}
    </nav>
  </main>
  <footer>© Brahmand (Sanatan Lok) • <a href="/bhagavad-gita/" style="color:#8F1C14;">Bhagavad Gita Overview</a> · <a href="/jaap-counter/" style="color:#8F1C14;">Jaap Counter</a> · <a href="/kundli-panchang/" style="color:#8F1C14;">Kundli &amp; Panchang</a></footer>
</body>
</html>`;
}

function renderChapterPage(chapter, verses) {
  const chMeta = CHAPTER_NAMES[chapter] || { en: `Chapter ${chapter}`, hi: `अध्याय ${chapter}` };
  const pageUrl = `${BASE_URL}/gita/chapter-${chapter}/`;
  const title = `Bhagavad Gita Chapter ${chapter}: ${chMeta.en} (${verses.length} Shlokas) | Brahmand`;
  const desc = `Read all ${verses.length} shlokas of Bhagavad Gita Chapter ${chapter} (${chMeta.en} - ${chMeta.hi}) with Hindi & English meaning on Brahmand.`;

  const links = verses
    .map((v) => {
      const preview = (v.english || v.hindi || v.text).slice(0, 48).replace(/\s+/g, ' ');
      return `<a href="/gita/chapter-${chapter}/verse-${v.verse}/">Verse ${chapter}.${v.verse}<span>${esc(preview)}...</span></a>`;
    })
    .join('\n      ');

  const breadcrumbLd = JSON.stringify({
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: [
      { '@type': 'ListItem', position: 1, name: 'Home', item: `${BASE_URL}/` },
      { '@type': 'ListItem', position: 2, name: 'Bhagavad Gita', item: `${BASE_URL}/gita/` },
      { '@type': 'ListItem', position: 3, name: `Chapter ${chapter}`, item: pageUrl },
    ],
  });

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>${esc(title)}</title>
  <meta name="description" content="${esc(desc)}" />
  <meta name="robots" content="index, follow" />
  <link rel="canonical" href="${pageUrl}" />
  <meta property="og:title" content="${esc(title)}" />
  <meta property="og:description" content="${esc(desc)}" />
  <meta property="og:image" content="${APP_ICON}" />
  <link rel="icon" href="${APP_ICON}" />
  <script type="application/ld+json">${breadcrumbLd}</script>
  <style>${SHARED_STYLES}</style>
</head>
<body>
  ${renderHeader()}
  <main>
    <nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a> › <a href="/gita/">Bhagavad Gita</a> › Chapter ${chapter}</nav>
    <section class="card">
      <div class="eyebrow">Chapter ${chapter} • ${esc(chMeta.hi)}</div>
      <h1>${esc(chMeta.en)} (${verses.length} Shlokas)</h1>
      <p style="font-size:15px;color:#4B5563;">Select any shloka below to read its Sanskrit verse, Hindi translation, and English meaning.</p>
      <div class="cta-box" style="margin-top:16px;padding-top:14px;">
        <a class="btn-primary" href="/download/">Listen Audio Chapter ${chapter} in Brahmand App ➔</a>
      </div>
    </section>
    <div class="grid">${links}</div>
  </main>
  <footer>© Brahmand (Sanatan Lok) • Free Sanatan Spiritual Ecosystem</footer>
</body>
</html>`;
}

function renderRootIndex(chapters) {
  const title = 'Srimad Bhagavad Gita All 18 Chapters & 700 Shlokas | Brahmand';
  const desc = 'Browse all 18 chapters and 700+ shlokas of Srimad Bhagavad Gita with Sanskrit text, Hindi & English meaning on Brahmand.';
  const links = chapters
    .map(({ chapter, count }) => {
      const chMeta = CHAPTER_NAMES[chapter] || { en: `Chapter ${chapter}`, hi: '' };
      return `<a href="/gita/chapter-${chapter}/">Chapter ${chapter}: ${esc(chMeta.en)}<span>${esc(chMeta.hi)} • ${count} Shlokas</span></a>`;
    })
    .join('\n      ');

  const breadcrumbLd = JSON.stringify({
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: [
      { '@type': 'ListItem', position: 1, name: 'Home', item: `${BASE_URL}/` },
      { '@type': 'ListItem', position: 2, name: 'Bhagavad Gita', item: `${BASE_URL}/gita/` },
    ],
  });

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>${esc(title)}</title>
  <meta name="description" content="${esc(desc)}" />
  <meta name="robots" content="index, follow" />
  <link rel="canonical" href="${BASE_URL}/gita/" />
  <meta property="og:title" content="${esc(title)}" />
  <meta property="og:description" content="${esc(desc)}" />
  <meta property="og:image" content="${APP_ICON}" />
  <link rel="icon" href="${APP_ICON}" />
  <script type="application/ld+json">${breadcrumbLd}</script>
  <style>${SHARED_STYLES}</style>
</head>
<body>
  ${renderHeader()}
  <main>
    <nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a> › Bhagavad Gita</nav>
    <section class="card">
      <div class="eyebrow">श्रीमद्भगवद्गीता • Complete 18 Chapters</div>
      <h1>Srimad Bhagavad Gita Shlokas in Hindi &amp; English</h1>
      <p style="font-size:15px;color:#4B5563;">Explore every chapter and verse of the Bhagavad Gita with Sanskrit shlokas, Hindi &amp; English meanings.</p>
      <div class="cta-box" style="margin-top:16px;padding-top:14px;">
        <a class="btn-primary" href="/download/">Read &amp; Listen in Brahmand App ➔</a>
      </div>
    </section>
    <div class="grid">${links}</div>
  </main>
  <footer>© Brahmand (Sanatan Lok) • Free Sanatan Spiritual Ecosystem</footer>
</body>
</html>`;
}

function run() {
  if (!fs.existsSync(DIST_DIR)) {
    console.error('dist/ folder not found. Run `npx expo export --platform web` first.');
    process.exit(1);
  }
  if (!fs.existsSync(GITA_DATA_DIR)) {
    console.error('Gita JSON data directory not found:', GITA_DATA_DIR);
    process.exit(1);
  }

  const allChapters = [];
  for (let ch = 1; ch <= 18; ch++) {
    const filePath = path.join(GITA_DATA_DIR, `bhagavad_gita_chapter_${ch}.json`);
    if (!fs.existsSync(filePath)) continue;
    const raw = JSON.parse(fs.readFileSync(filePath, 'utf8'));
    const versesRaw = Array.isArray(raw.BhagavadGitaChapter) ? raw.BhagavadGitaChapter : [];
    const verses = versesRaw
      .map((item) => ({
        chapter: Number(item.chapter) || ch,
        verse: Number(item.verse),
        text: String(item.text || '').trim(),
        hindi: pickTranslation(item.translations, ['swami tejomayananda', 'swami ramsukhdas']),
        english: pickTranslation(item.translations, ['swami sivananda', 'shri purohit swami', 'dr. s. sankaranarayan']),
      }))
      .filter((v) => v.verse && v.text)
      .sort((a, b) => a.verse - b.verse);

    allChapters.push({ chapter: ch, verses });
  }

  // Flatten verses to compute cross-chapter prev/next links
  const flat = [];
  for (const chObj of allChapters) {
    for (const v of chObj.verses) flat.push(v);
  }

  fs.mkdirSync(GITA_OUT_DIR, { recursive: true });
  fs.writeFileSync(
    path.join(GITA_OUT_DIR, 'index.html'),
    renderRootIndex(allChapters.map((c) => ({ chapter: c.chapter, count: c.verses.length }))),
    'utf8'
  );

  const gitaSitemapUrls = [`${BASE_URL}/gita/`];

  for (const chObj of allChapters) {
    const chDir = path.join(GITA_OUT_DIR, `chapter-${chObj.chapter}`);
    fs.mkdirSync(chDir, { recursive: true });
    fs.writeFileSync(path.join(chDir, 'index.html'), renderChapterPage(chObj.chapter, chObj.verses), 'utf8');
    gitaSitemapUrls.push(`${BASE_URL}/gita/chapter-${chObj.chapter}/`);
  }

  for (let i = 0; i < flat.length; i++) {
    const cur = flat[i];
    const prev = i > 0 ? flat[i - 1] : null;
    const next = i < flat.length - 1 ? flat[i + 1] : null;
    const prevUrl = prev ? `/gita/chapter-${prev.chapter}/verse-${prev.verse}/` : null;
    const nextUrl = next ? `/gita/chapter-${next.chapter}/verse-${next.verse}/` : null;

    const verseDir = path.join(GITA_OUT_DIR, `chapter-${cur.chapter}`, `verse-${cur.verse}`);
    fs.mkdirSync(verseDir, { recursive: true });
    fs.writeFileSync(
      path.join(verseDir, 'index.html'),
      renderVersePage({ ...cur, prevUrl, nextUrl }),
      'utf8'
    );
    gitaSitemapUrls.push(`${BASE_URL}/gita/chapter-${cur.chapter}/verse-${cur.verse}/`);
  }

  // Merge Gita URLs into dist/sitemap.xml cleanly
  if (fs.existsSync(PUBLIC_SITEMAP)) {
    let sitemap = fs.readFileSync(PUBLIC_SITEMAP, 'utf8');
    const urlEntries = gitaSitemapUrls
      .map(
        (loc) =>
          `  <url>\n    <loc>${loc}</loc>\n    <changefreq>monthly</changefreq>\n    <priority>0.7</priority>\n  </url>`
      )
      .join('\n');
    sitemap = sitemap.replace('</urlset>', `${urlEntries}\n</urlset>`);
    fs.writeFileSync(DIST_SITEMAP, sitemap, 'utf8');
  }

  console.log(
    `Generated ${allChapters.length} Gita chapter pages, ${flat.length} verse pages, and updated dist/sitemap.xml (${gitaSitemapUrls.length} Gita URLs).`
  );
}

run();
