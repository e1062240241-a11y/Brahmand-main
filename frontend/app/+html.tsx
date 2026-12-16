// @ts-nocheck
// accessibility: placeholder
import { ScrollViewStyleReset } from "expo-router/html";
import type { PropsWithChildren } from "react";

export default function Root({ children }: PropsWithChildren) {
  return (
    <html lang="en" style={{ height: "100%" }}>
      <head>
        <meta charSet="utf-8" />
        <title>Brahmand: Bhagavad Gita, Jaap Counter, Kundli &amp; Sanatan Community App</title>
        <meta
          name="description"
          content="Read Bhagavad Gita, Ramayan & Vedas, use the Jaap Counter & Live Jaap Rooms, check Daily Panchang & Kundli, and connect with your Sanatan community on Brahmand."
        />
        <meta
          name="keywords"
          content="Brahmand, Sanatan Lok, Bhagavad Gita app, Jaap counter, Live Jaap, Kundli app, Daily Panchang, Vedic library, Ramcharitmanas, Hindu community app, Live temple darshan"
        />
        <meta name="robots" content="index, follow" />
        <link rel="canonical" href="https://brahmand.app/" />
        <meta property="og:title" content="Brahmand: Bhagavad Gita, Jaap Counter, Kundli & Sanatan Community App" />
        <meta property="og:site_name" content="Brahmand" />
        <meta property="og:url" content="https://brahmand.app/" />
        <meta
          property="og:description"
          content="Read Bhagavad Gita, Ramayan & Vedas, use the Jaap Counter & Live Jaap Rooms, check Daily Panchang & Kundli, and connect with your Sanatan community on Brahmand."
        />
        <meta property="og:type" content="website" />
        <meta property="og:image" content="https://brahmandfeed23.b-cdn.net/assets/brahmand_app_icon_v2.png" />
        <meta property="og:image:secure_url" content="https://brahmandfeed23.b-cdn.net/assets/brahmand_app_icon_v2.png" />
        <meta property="og:image:width" content="512" />
        <meta property="og:image:height" content="512" />
        <meta name="twitter:card" content="summary_large_image" />
        <meta name="twitter:title" content="Brahmand: Bhagavad Gita, Jaap Counter, Kundli & Sanatan Community App" />
        <meta
          name="twitter:description"
          content="Read Bhagavad Gita, Ramayan & Vedas, use the Jaap Counter & Live Jaap Rooms, check Daily Panchang & Kundli, and connect with your Sanatan community on Brahmand."
        />
        <meta name="twitter:image" content="https://brahmandfeed23.b-cdn.net/assets/brahmand_app_icon_v2.png" />
        <meta name="apple-itunes-app" content="app-id=6765467224, app-argument=https://brahmand.app/" />
        <link rel="alternate" href="android-app://com.brahmand.app/https/brahmand.app/" />
        <link rel="alternate" href="ios-app://6765467224/https/brahmand.app/" />
        <link rel="manifest" href="/manifest.json" />
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify({
              "@context": "https://schema.org",
              "@graph": [
                {
                  "@type": "WebSite",
                  name: "Brahmand",
                  alternateName: ["Brahmand App", "Sanatan Lok"],
                  url: "https://brahmand.app/",
                },
                {
                  "@type": "Organization",
                  name: "Brahmand",
                  alternateName: "Sanatan Lok",
                  url: "https://brahmand.app/",
                  logo: "https://brahmandfeed23.b-cdn.net/assets/brahmand_app_icon_v2.png",
                  sameAs: [
                    "https://play.google.com/store/apps/details?id=com.brahmand.app",
                    "https://apps.apple.com/in/app/brahmand-app/id6765467224",
                  ],
                },
                {
                  "@type": ["SoftwareApplication", "MobileApplication"],
                  name: "Brahmand",
                  alternateName: ["Brahmand App", "Sanatan Lok"],
                  applicationCategory: "LifestyleApplication",
                  operatingSystem: "Android, iOS, Web",
                  url: "https://brahmand.app/",
                  downloadUrl: "https://play.google.com/store/apps/details?id=com.brahmand.app",
                  installUrl: "https://brahmand.app/download/",
                  image: "https://brahmandfeed23.b-cdn.net/assets/brahmand_app_icon_v2.png",
                  description:
                    "Read Bhagavad Gita, Ramayan & Vedas, use the Jaap Counter & Live Jaap Rooms, check Daily Panchang & Kundli, and connect with your Sanatan community on Brahmand.",
                  featureList: [
                    "Bhagavad Gita 3D & Audio in Sanskrit, Hindi, English",
                    "Live Jaap Counter & Mantra Rooms",
                    "Daily Panchang, Muhurat & Kundli",
                    "1000+ Live Temple Darshan",
                    "Sanatan Community",
                  ],
                  offers: {
                    "@type": "Offer",
                    price: "0",
                    priceCurrency: "INR",
                  },
                },
              ],
            }),
          }}
        />
        <link rel="icon" href="https://brahmandfeed23.b-cdn.net/assets/brahmand_app_icon_v2.png" />
        <link rel="apple-touch-icon" href="https://brahmandfeed23.b-cdn.net/assets/brahmand_app_icon_v2.png" />
        <meta httpEquiv="X-UA-Compatible" content="IE=edge" />
        <meta
          name="viewport"
          content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, shrink-to-fit=no, viewport-fit=cover"
        />
        
        {/* Preload Ionicons font for web */}
        <link
          rel="preload"
          href="https://cdn.jsdelivr.net/npm/@expo/vector-icons@15.0.3/build/vendor/react-native-vector-icons/Fonts/Ionicons.ttf"
          as="font"
          type="font/ttf"
          crossOrigin="anonymous"
        />
        
        <ScrollViewStyleReset />
        
        <style
          dangerouslySetInnerHTML={{
            __html: `
              /* Load Ionicons font */
              @font-face {
                font-family: 'Ionicons';
                src: url('https://cdn.jsdelivr.net/npm/@expo/vector-icons@15.0.3/build/vendor/react-native-vector-icons/Fonts/Ionicons.ttf') format('truetype');
                font-weight: normal;
                font-style: normal;
                font-display: swap;
              }
              
              /* Load Material Icons */
              @font-face {
                font-family: 'MaterialIcons';
                src: url('https://cdn.jsdelivr.net/npm/@expo/vector-icons@15.0.3/build/vendor/react-native-vector-icons/Fonts/MaterialIcons.ttf') format('truetype');
                font-weight: normal;
                font-style: normal;
                font-display: swap;
              }
              
              /* Load FontAwesome */
              @font-face {
                font-family: 'FontAwesome';
                src: url('https://cdn.jsdelivr.net/npm/@expo/vector-icons@15.0.3/build/vendor/react-native-vector-icons/Fonts/FontAwesome.ttf') format('truetype');
                font-weight: normal;
                font-style: normal;
                font-display: swap;
              }
              
              /* Global mobile fixes */
              * {
                -webkit-tap-highlight-color: transparent;
                -webkit-touch-callout: none;
              }
              
              /* Fix body container */
              body > div:first-child { 
                position: fixed !important; 
                top: 0; 
                left: 0; 
                right: 0; 
                bottom: 0; 
              }
              
              /* Fix overflow for tabs and headings */
              [role="tablist"] [role="tab"] * { overflow: visible !important; }
              [role="heading"], [role="heading"] * { overflow: visible !important; }
              
              /* Ensure border-radius works on all mobile browsers */
              * {
                -webkit-border-radius: inherit;
              }
              
              /* Fix input sizing on iOS */
              input, textarea {
                -webkit-appearance: none;
                -moz-appearance: none;
                appearance: none;
                font-size: 16px !important; /* Prevent iOS zoom on focus */
              }
              
              /* Fix keyboard-related viewport issues on mobile */
              html, body {
                overscroll-behavior: none;
                -webkit-overflow-scrolling: touch;
              }
              
              /* Prevent zoom on double-tap */
              html {
                touch-action: manipulation;
              }
              
              /* Ensure cards have proper border-radius */
              [style*="borderRadius"] {
                overflow: hidden;
              }
            `,
          }}
        />
      </head>
      <body
        style={{
          margin: 0,
          height: "100%",
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
          fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
        }}
      >
        {children}
      </body>
    </html>
  );
}
