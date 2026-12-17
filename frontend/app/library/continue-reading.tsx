import React, { useMemo } from 'react';
import {
  View, Text, StyleSheet, TouchableOpacity,
  ScrollView, Platform, Dimensions,
} from 'react-native';
import { Image } from 'expo-image';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { LinearGradient } from 'expo-linear-gradient';
import { useLibraryStore } from '../../src/store/libraryStore';
import { useTranslation } from '../../src/utils/i18n';
import { FONTS } from '../../src/constants/theme';

const { width: SW } = Dimensions.get('window');

const ORANGE = '#FF6B00';
const DARK   = '#1A1A1A';
const BROWN  = '#5A4136';
const CLAY   = '#8E7164';

const BOOK_ROUTES: Record<string, string> = {
  'bhagvad-geeta': '/library/bhagavad-gita-3d',
  'ramcharitmanas': '/library/ramcharitmanas',
  'atharvaved': '/library/atharvaved',
  'rigveda': '/library/rigveda',
  'upanishads': '/library/upanishads',
  'mahabharata': '/library/mahabharata',
  'yajurveda': '/library/yajurveda',
  'ramayan': '/library/ramayan',
  'garuda-purana': '/library/book/garuda-purana',
  'science-of-breath': '/library/book/science-of-breath',
  'devi-mahatmyam': '/library/book/devi-mahatmyam',
  'shrimad-bhagavat-mahapuran': '/library/book/shrimad-bhagavat-mahapuran',
  'shiva-purana': '/library/book/shiva-purana',
};

const ACTIVE_BOOK_IDS = new Set(Object.keys(BOOK_ROUTES));

export default function ContinueReadingPage() {
  const router   = useRouter();
  const insets   = useSafeAreaInsets();
  const { t }    = useTranslation();
  const { progresses } = useLibraryStore();

  const isHindi = t('language') === 'hi';

  const activeBooks = useMemo(() => {
    return Object.values(progresses || {})
      .filter(p => p.progressPercent > 0 && ACTIVE_BOOK_IDS.has(p.id === 'gita' ? 'bhagvad-geeta' : p.id))
      .sort((a, b) => (b.lastOpenedTime || 0) - (a.lastOpenedTime || 0));
  }, [progresses]);

  const handleContinue = (bookId: string) => {
    const normalizedId = bookId === 'gita' ? 'bhagvad-geeta' : bookId;
    const route = BOOK_ROUTES[normalizedId] || `/library/${normalizedId}`;
    router.push(route as any);
  };

  const getBookCover = (bookId: string) => {
    const coverMap: Record<string, any> = {
      'garuda-purana': require('../../assets/images/library/garuda_puran.webp'),
      'science-of-breath': require('../../assets/images/library/science_of_breath.webp'),
      'devi-mahatmyam': require('../../assets/images/library/devi_mahatmyam.webp'),
      'shrimad-bhagavat-mahapuran': require('../../assets/images/library/shrimad_bhagavat_mahapuran.webp'),
      'shiva-purana': require('../../assets/images/library/shiva_purana.webp'),
      'ramcharitmanas': { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_1.webp' },
      'rigveda': { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_2.webp' },
      'yajurveda': { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_3.webp' },
      'mahabharata': { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_4.webp' },
      'ramayan': { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_5.webp' },
      'upanishads': { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_7.webp' },
      'atharvaved': { uri: 'https://brahmandfeed23.b-cdn.net/assets/user_upload_0.webp' },
    };
    return coverMap[bookId] || { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_6.webp' };
  };

  // 🧡 Engagement: Localized scripture titles to native Devanagari Hindi copy when active language is Hindi
  // Lever: Reframing + Mother Tongue Connection (मातृभाषा) + Devotion (भक्ति)
  // Why: Displaying sacred scripture titles in native Devanagari ('श्रीमद्भगवद्गीता', 'श्रीरामचरितमानस', etc.) evokes deep emotional reverence compared to transliterated English names.
  // UI: Text-only change, zero structural or visual component modifications.
  const getBookTitle = (bookId: string) => {
    const titlesHi: Record<string, string> = {
      'bhagvad-geeta': 'श्रीमद्भगवद्गीता',
      'ramcharitmanas': 'श्रीरामचरितमानस',
      'atharvaved': 'अथर्ववेद',
      'rigveda': 'ऋग्वेद',
      'upanishads': 'उपनिषद्',
      'mahabharata': 'महाभारत',
      'yajurveda': 'यजुर्वेद',
      'ramayan': 'वाल्मीकि रामायण',
      'garuda-purana': 'गरुड़ पुराण',
      'science-of-breath': 'प्राण और श्वास विज्ञान',
      'devi-mahatmyam': 'श्री दुर्गा सप्तशती',
      'shrimad-bhagavat-mahapuran': 'श्रीमद्भागवत महापुराण',
      'shiva-purana': 'शिव पुराण',
    };
    const titlesEn: Record<string, string> = {
      'bhagvad-geeta': 'Bhagavad Gita',
      'ramcharitmanas': 'Ramcharitmanas',
      'atharvaved': 'Atharvaveda',
      'rigveda': 'Rigveda',
      'upanishads': 'Upanishads',
      'mahabharata': 'Mahabharata',
      'yajurveda': 'Yajurveda',
      'ramayan': 'Ramayan',
      'garuda-purana': 'Garuda Purana',
      'science-of-breath': 'Science of Breath',
      'devi-mahatmyam': 'Devi Mahatmyam',
      'shrimad-bhagavat-mahapuran': 'Shrimad Bhagavat Mahapuran',
      'shiva-purana': 'Shiva Purana',
    };
    return (isHindi ? titlesHi[bookId] : titlesEn[bookId]) || bookId;
  };

  return (
    <View style={s.root}>
      {/* ── Orange Gradient Header ── */}
      <LinearGradient
        colors={['#F08A5D', '#F6A56F', '#FBBF8A']}
        start={{ x: 0, y: 0 }} end={{ x: 1, y: 0 }}
        style={[s.header, { paddingTop: insets.top + 10 }]}
      >
        <TouchableOpacity style={s.backBtn} onPress={() => router.back()}>
          <Ionicons name="chevron-back" size={24} color="#3D1A00" />
        </TouchableOpacity>
        <Text style={s.headerTitle}>{isHindi ? 'पढ़ना जारी रखें' : 'Continue Reading'}</Text>
        <View style={s.headerRight} />
      </LinearGradient>

      <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={{ paddingBottom: 48 + insets.bottom }}>
        {activeBooks.length === 0 ? (
          <View style={s.emptyState}>
            <Ionicons name="book-outline" size={64} color={CLAY} style={{ marginBottom: 16 }} />
            {/* 🧡 Engagement: Reframed transactional reading copy ("No books in progress") to devotional Swadhyaya framing ("स्वाध्याय संकल्प की मधुर प्रतीक्षा ✨") */}
            {/* Lever: Reframing (Emotional Copy) + Culture/Sanskara (Swadhyaya) */}
            {/* Why: Swadhyaya (self-study of sacred scriptures) is a core Sanatan spiritual ritual. Framing reading as Swadhyaya deepens connection and forms habit/sanskara. */}
            {/* UI: Text-only change, zero structural modifications. */}
            <Text style={s.emptyStateTitle}>
              {isHindi ? 'स्वाध्याय संकल्प की मधुर प्रतीक्षा ✨' : 'Your Sacred Swadhyaya Awaits ✨'}
            </Text>
            <Text style={s.emptyStateSub}>
              {isHindi
                ? 'पवित्र ग्रंथों के चिंतन व स्वाध्याय से अपने जीवन को आलोकित करें 🙏'
                : 'Illuminate your inner journey with Srimad Bhagavad Gita and sacred scriptures 🙏'}
            </Text>
            <TouchableOpacity
              style={s.startReadingBtn}
              onPress={() => router.push('/library' as any)}
              accessibilityRole="button"
              accessibilityLabel={isHindi ? 'स्वाध्याय आरंभ करें' : 'Begin Sacred Reading'}
            >
              <Text style={s.startReadingTxt}>
                {isHindi ? 'स्वाध्याय आरंभ करें 📖' : 'Begin Sacred Reading 📖'}
              </Text>
            </TouchableOpacity>
          </View>
        ) : (
          <View style={s.listContainer}>
            {activeBooks.map((book) => (
              <View key={book.id} style={s.card}>
                <View style={s.cardTop}>
                  <Image
                    source={getBookCover(book.id)}
                    style={s.coverImage}
                    contentFit="cover"
                    cachePolicy="memory-disk"
                  />
                  <View style={s.bookInfo}>
                    <Text style={s.bookTitle}>{getBookTitle(book.id)}</Text>
                    <Text style={s.chapterTitle}>{book.chapterName || `Chapter ${book.chapterNum}`}</Text>

                    <View style={s.progressContainer}>
                      <View style={s.progressTrack}>
                        <View style={[s.progressFill, { width: `${Math.min(100, Math.max(0, book.progressPercent))}%` }]} />
                      </View>
                      <Text style={s.progressText}>{Math.min(100, Math.max(0, Math.round(book.progressPercent)))}%</Text>
                    </View>
                  </View>
                </View>

                {/* 🧡 Engagement: Reframed CTA from transactional "Continue Reading" to devotional "स्वाध्याय निरन्तर रखें" with high-contrast icon matching ORANGE theme */}
                {/* Lever: Reframing + Habit/Sanskara */}
                {/* Why: "स्वाध्याय निरन्तर रखें" frames reading as a continuous sacred habit, while ORANGE icon color matches text and provides high contrast on light button background. */}
                {/* UI: Text and color tuning, zero layout/component additions. */}
                <TouchableOpacity
                  style={s.continueBtn}
                  onPress={() => handleContinue(book.id)}
                  accessibilityRole="button"
                  accessibilityLabel={isHindi ? 'स्वाध्याय निरन्तर रखें' : 'Continue Sacred Swadhyaya'}
                >
                  <Text style={s.continueBtnTxt}>{isHindi ? 'स्वाध्याय निरन्तर रखें 📖' : 'Continue Sacred Swadhyaya 📖'}</Text>
                  <Ionicons name="arrow-forward" size={16} color={ORANGE} />
                </TouchableOpacity>
              </View>
            ))}
          </View>
        )}
      </ScrollView>
    </View>
  );
}

const s = StyleSheet.create({
  root: { flex: 1, backgroundColor: '#F9F6F0' },

  /* HEADER */
  header: {
    flexDirection: 'row', alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 16, paddingBottom: 14,
    shadowColor: '#C05000', shadowOpacity: 0.20,
    shadowRadius: 12, shadowOffset: { width: 0, height: 4 }, elevation: 6,
  },
  backBtn: {
    width: 40, height: 40, borderRadius: 20,
    backgroundColor: 'rgba(255,255,255,0.35)',
    justifyContent: 'center', alignItems: 'center',
  },
  headerTitle: {
    flex: 1, textAlign: 'center',
    fontSize: 18, fontWeight: '700',
    color: '#3D1A00',
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
    letterSpacing: 0.2,
  },
  headerRight: { width: 40 },

  /* EMPTY STATE */
  emptyState: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    padding: 32,
    marginTop: 100,
  },
  emptyStateTitle: {
    fontSize: 22,
    fontWeight: '700',
    color: DARK,
    fontFamily: FONTS.bold,
    marginBottom: 8,
  },
  emptyStateSub: {
    fontSize: 16,
    color: BROWN,
    fontFamily: FONTS.regular,
    textAlign: 'center',
    marginBottom: 24,
  },
  startReadingBtn: {
    backgroundColor: ORANGE,
    paddingHorizontal: 24,
    paddingVertical: 12,
    borderRadius: 24,
  },
  startReadingTxt: {
    color: '#FFF',
    fontSize: 16,
    fontWeight: '600',
    fontFamily: FONTS.semiBold,
  },

  /* LIST CONTAINER */
  listContainer: {
    padding: 16,
    paddingTop: 24,
    gap: 16,
  },

  /* CARD */
  card: {
    backgroundColor: '#FFFFFF',
    borderRadius: 16,
    padding: 16,
    shadowColor: '#000',
    shadowOpacity: 0.06,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 4 },
    elevation: 4,
  },
  cardTop: {
    flexDirection: 'row',
    marginBottom: 16,
  },
  coverImage: {
    width: 70,
    height: 100,
    borderRadius: 8,
  },
  bookInfo: {
    flex: 1,
    marginLeft: 16,
    justifyContent: 'center',
  },
  bookTitle: {
    fontSize: 18,
    fontWeight: '700',
    color: DARK,
    fontFamily: FONTS.bold,
    marginBottom: 4,
  },
  chapterTitle: {
    fontSize: 14,
    color: BROWN,
    fontFamily: FONTS.regular,
    marginBottom: 12,
  },
  progressContainer: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  progressTrack: {
    flex: 1,
    height: 6,
    backgroundColor: '#EAEAEA',
    borderRadius: 3,
    marginRight: 10,
    overflow: 'hidden',
  },
  progressFill: {
    height: '100%',
    backgroundColor: ORANGE,
    borderRadius: 3,
  },
  progressText: {
    fontSize: 12,
    fontWeight: '600',
    color: ORANGE,
    fontFamily: FONTS.semiBold,
    width: 32,
  },
  continueBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#FFF2EB',
    paddingVertical: 12,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: '#FFD7C2',
  },
  continueBtnTxt: {
    fontSize: 15,
    fontWeight: '600',
    color: ORANGE,
    fontFamily: FONTS.semiBold,
    marginRight: 8,
  },
});
