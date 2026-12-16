const fs = require('fs');
const path = require('path');

const distIndexPath = path.resolve(__dirname, '..', 'dist', 'index.html');

if (!fs.existsSync(distIndexPath)) {
  console.error('dist/index.html not found. Run `npx expo export --platform web` first.');
  process.exit(1);
}

const SEO_TITLE = 'Brahmand: Bhagavad Gita, Jaap Counter, Kundli &amp; Sanatan Community App';
const SEO_TITLE_PLAIN = 'Brahmand: Bhagavad Gita, Jaap Counter, Kundli & Sanatan Community App';
const SEO_DESC =
  'Read Bhagavad Gita, Ramayan & Vedas, use the Jaap Counter & Live Jaap Rooms, check Daily Panchang & Kundli, and connect with your Sanatan community on Brahmand.';
const SEO_KEYWORDS =
  'Brahmand, Sanatan Lok, Bhagavad Gita app, Jaap counter, Live Jaap, Kundli app, Daily Panchang, Vedic library, Ramcharitmanas, Hindu community app, Live temple darshan';
const SEO_IMAGE = 'https://brahmandfeed23.b-cdn.net/assets/brahmand_app_icon_v2.png';
const SEO_URL = 'https://brahmand.app/';

const SEO_HEAD_TAGS = `
    <meta name="description" content="${SEO_DESC}" />
    <meta name="keywords" content="${SEO_KEYWORDS}" />
    <meta name="robots" content="index, follow" />
    <link rel="canonical" href="${SEO_URL}" />
    <meta property="og:title" content="${SEO_TITLE_PLAIN}" />
    <meta property="og:site_name" content="Brahmand" />
    <meta property="og:url" content="${SEO_URL}" />
    <meta property="og:description" content="${SEO_DESC}" />
    <meta property="og:type" content="website" />
    <meta property="og:image" content="${SEO_IMAGE}" />
    <meta property="og:image:secure_url" content="${SEO_IMAGE}" />
    <meta property="og:image:width" content="512" />
    <meta property="og:image:height" content="512" />
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:title" content="${SEO_TITLE_PLAIN}" />
    <meta name="twitter:description" content="${SEO_DESC}" />
    <meta name="twitter:image" content="${SEO_IMAGE}" />
    <meta name="apple-itunes-app" content="app-id=6765467224, app-argument=https://brahmand.app/" />
    <link rel="alternate" href="android-app://com.brahmand.app/https/brahmand.app/" />
    <link rel="alternate" href="ios-app://6765467224/https/brahmand.app/" />
    <link rel="manifest" href="/manifest.json" />
    <link rel="apple-touch-icon" href="${SEO_IMAGE}" />
    <script type="application/ld+json">
      ${JSON.stringify({
        '@context': 'https://schema.org',
        '@graph': [
          {
            '@type': 'WebSite',
            name: 'Brahmand',
            alternateName: ['Brahmand App', 'Sanatan Lok'],
            url: SEO_URL,
          },
          {
<<<<<<< HEAD
            '@type': 'Organization',
            name: 'Brahmand',
            alternateName: 'Sanatan Lok',
            url: SEO_URL,
            logo: SEO_IMAGE,
=======
            '@type': ['SoftwareApplication', 'MobileApplication'],
            name: 'Brahmand',
            alternateName: 'Sanatan Lok',
            applicationCategory: 'LifestyleApplication',
            operatingSystem: 'Android, iOS, Web',
            url: SEO_URL,
            downloadUrl: 'https://play.google.com/store/apps/details?id=com.brahmand.app',
            installUrl: 'https://brahmand.app/download/',
>>>>>>> 28263868c7f95b0f6ff854fdb5db486d7b7e282a
            sameAs: [
              'https://play.google.com/store/apps/details?id=com.brahmand.app',
              'https://apps.apple.com/in/app/brahmand-app/id6765467224',
            ],
<<<<<<< HEAD
          },
          {
            '@type': 'SoftwareApplication',
            name: 'Brahmand',
            alternateName: ['Brahmand App', 'Sanatan Lok'],
            applicationCategory: 'LifestyleApplication',
            operatingSystem: 'Android, iOS, Web',
            url: SEO_URL,
            downloadUrl: 'https://brahmand.app/download/',
            image: SEO_IMAGE,
            description: SEO_DESC,
=======
            image: SEO_IMAGE,
            description: SEO_DESC,
            featureList: [
              'Bhagavad Gita 3D & Audio in Sanskrit, Hindi, English',
              'Live Jaap Counter & Mantra Rooms',
              'Daily Panchang, Muhurat & Kundli',
              '1000+ Live Temple Darshan',
              'Sanatan Community',
            ],
>>>>>>> 28263868c7f95b0f6ff854fdb5db486d7b7e282a
            offers: {
              '@type': 'Offer',
              price: '0',
              priceCurrency: 'INR',
            },
          },
        ],
      })}
    </script>`;

let html = fs.readFileSync(distIndexPath, 'utf8');

// Replace the default <title>Brahmand</title> with keyword-rich title
html = html.replace(/<title>.*?<\/title>/i, `<title>${SEO_TITLE}</title>`);

// Avoid duplicating SEO tags if run multiple times
if (!html.includes('property="og:title"')) {
  html = html.replace('</title>', `</title>${SEO_HEAD_TAGS}`);
}

fs.writeFileSync(distIndexPath, html, 'utf8');
console.log('Injected SEO & Open Graph tags into dist/index.html');
