import React, { useState, useRef, useEffect, useMemo, useCallback } from 'react';
import { useSafeAreaInsets, SafeAreaView } from 'react-native-safe-area-context';
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  ScrollView,
  TextInput,
  Platform,
  Dimensions,
  Pressable,
  AppState,
  FlatList,
  Alert,
} from 'react-native';
import { Image } from 'expo-image';
import Animated, {
  useSharedValue,
  useAnimatedStyle,
  useAnimatedScrollHandler,
  withTiming,
  withRepeat,
  withSequence,
  interpolate,
  Extrapolation,
  Easing,
  SharedValue,
  cancelAnimation,
} from 'react-native-reanimated';
import Svg, { Circle, G, Path } from 'react-native-svg';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { useRouter, useFocusEffect, useIsFocused, Stack } from 'expo-router';
import { Ionicons, MaterialCommunityIcons } from '@expo/vector-icons';
import { LinearGradient } from 'expo-linear-gradient';
import { FONTS } from '../../src/constants/theme';
import { getThoughtOfTheDay } from '../../src/constants/dailyThoughts';
import { useLibraryStore } from '../../src/store/libraryStore';
import { useLanguageStore } from '../../src/utils/i18n';
import { scheduleDailyScriptureNotifications } from '../../src/services/pushNotifications';
import { gitaSpeechService } from '../../src/services/gita-speech-service';

const { width: SCREEN_WIDTH } = Dimensions.get('window');

const SAVED_BOOKS_STORAGE_KEY = 'library:saved_books:v1';

// ── Flowing Forward Arrows Animation (Lightweight, UI-thread worklet) ───────
const CHEVRONS = [0, 1, 2];

const ChevronItem = React.memo(function ChevronItem({
  index,
  waveProgress,
}: {
  index: number;
  waveProgress: SharedValue<number>;
}) {
  const animStyle = useAnimatedStyle(() => {
    'worklet';
    const phase = (waveProgress.value - index * 0.18 + 1) % 1;
    const opacity = 0.2 + 0.8 * Math.sin(phase * Math.PI);
    const translateX = Math.sin(phase * Math.PI) * 2.5;

    return {
      opacity,
      transform: [{ translateX }],
    };
  });

  return (
    <Animated.Text style={[{ fontSize: 13, fontWeight: '800', color: '#FF6B00', marginHorizontal: -1 }, animStyle]}>
      ❯
    </Animated.Text>
  );
});

const FlowingForwardArrows = React.memo(function FlowingForwardArrows({
  waveProgress,
}: {
  waveProgress: SharedValue<number>;
}) {
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'center', paddingRight: 10, paddingLeft: 4 }}>
      <Ionicons name="chevron-forward" size={16} color="#FF6B00" style={{ marginRight: -3 }} />
      {CHEVRONS.map((i) => (
        <ChevronItem key={i} index={i} waveProgress={waveProgress} />
      ))}
    </View>
  );
});

// ── Subtle Sacred Mandala Watermark ─────────────────────────────────────────
const MANDALA_ANGLES = Array.from({ length: 12 }, (_, i) => i * 30);

const SacredMandalaWatermark = React.memo(function SacredMandalaWatermark() {
  return (
    <View
      style={styles.mandalaBackdrop}
      pointerEvents="none"
      renderToHardwareTextureAndroid
      shouldRasterizeIOS
    >
      <Svg width={280} height={280} viewBox="0 0 280 280">
        {/* Warm luminous cream layer for top saffron gradient */}
        <G stroke="#FFF8EE" strokeOpacity={0.36} fill="none">
          <Circle cx={140} cy={140} r={132} strokeWidth={1.1} strokeDasharray="3 6" />
          <Circle cx={140} cy={140} r={124} strokeWidth={1.2} />
          <Circle cx={140} cy={140} r={98} strokeWidth={1.1} />
          <Circle cx={140} cy={140} r={54} strokeWidth={1} strokeDasharray="2 4" />
          <Circle cx={140} cy={140} r={46} strokeWidth={1.1} />
          <Circle cx={140} cy={140} r={14} strokeWidth={1.2} />
          <Circle cx={140} cy={140} r={4} fill="#FFF8EE" fillOpacity={0.36} stroke="none" />

          {MANDALA_ANGLES.map((deg) => (
            <G key={`primary-${deg}`} rotation={deg} origin="140, 140">
              {/* Inner 12-petal lotus (r=14 to r=44) */}
              <Path
                d="M140 126 C146 112, 146 102, 140 96 C134 102, 134 112, 140 126 Z"
                strokeWidth={1.1}
              />
              {/* Main 12-petal sacred lotus (r=54 to r=96) */}
              <Path
                d="M140 86 C153 68, 151 52, 140 44 C129 52, 127 68, 140 86 Z"
                strokeWidth={1.25}
              />
              {/* Outer bindu dot */}
              <Circle cx={140} cy={12} r={1.8} fill="#FFF8EE" fillOpacity={0.36} stroke="none" />
            </G>
          ))}

          {MANDALA_ANGLES.map((deg) => (
            <G key={`outer-${deg}`} rotation={deg + 15} origin="140, 140">
              {/* Staggered outer 12-petal crown (r=98 to r=122) */}
              <Path
                d="M140 42 C148 30, 146 22, 140 18 C134 22, 132 30, 140 42 Z"
                strokeWidth={1.05}
              />
            </G>
          ))}
        </G>

        {/* Subtle warm copper accent so lower petals remain visible over cream */}
        <G stroke="#9A3412" strokeOpacity={0.11} fill="none">
          <Circle cx={140} cy={140} r={124} strokeWidth={0.9} />
          <Circle cx={140} cy={140} r={98} strokeWidth={0.9} />
          <Circle cx={140} cy={140} r={46} strokeWidth={0.9} />
          {MANDALA_ANGLES.map((deg) => (
            <G key={`accent-${deg}`} rotation={deg} origin="140, 140">
              <Path
                d="M140 86 C153 68, 151 52, 140 44 C129 52, 127 68, 140 86 Z"
                strokeWidth={0.9}
              />
            </G>
          ))}
        </G>
      </Svg>
    </View>
  );
});

// ── Assets ────────────────────────────────────────────────────────────────
const geetaCover = { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_6.webp' };
const ramcharitmanasCover = { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_1.webp' };
const atharvavedCover = { uri: 'https://brahmandfeed23.b-cdn.net/assets/user_upload_0.webp' };
const mahabharataCover = { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_4.webp' };
const rigvedaCover = { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_2.webp' };
const ramayanCover = { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_5.webp' };
const yajurvedaCover = { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_3.webp' };
const garudaPuranaCover = require('../../assets/images/library/garuda_puran.webp');
const deviBhagavatamCover = require('../../assets/images/library/devi_bhagavatam.webp');
const advaitaBodhaDeepikaCover = require('../../assets/images/library/advaita_bodha_deepika.webp');
const scienceOfBreathCover = require('../../assets/images/library/science_of_breath.webp');
const diyaImage = { uri: 'https://brahmandfeed23.b-cdn.net/assets/library_diya_new.webp' };

// ── Constants ─────────────────────────────────────────────────────────────
const CARD_W = 192;
const CARD_GAP = 16;
const CARD_STEP = CARD_W + CARD_GAP;
const CARD_COVER_H = 292;
const H_PADDING = 22;
const ORANGE = '#FF6B00';
const DARK = '#1B1C1C';
const BROWN = '#5A4136';

type BookCategory = 'all' | 'epics' | 'vedic' | 'saved';

interface LibraryBookItem {
  id: string;
  title: string;
  titleHi: string;
  subtitle: string;
  cover: any;
  route: string;
  category: 'epics' | 'vedic';
  hasTranslations: boolean;
  badgeLabel?: string;
  keywords: string;
}

// ── Book data ─────────────────────────────────────────────────────────────
const BOOKS: LibraryBookItem[] = [
  {
    id: 'bhagvad-geeta',
    title: 'Bhagavad Gita',
    titleHi: 'श्रीमद्भगवद्गीता',
    subtitle: 'THE SONG OF GOD',
    cover: geetaCover,
    route: '/library/bhagavad-gita-3d',
    category: 'epics',
    hasTranslations: true,
    keywords: 'gita geeta krishna arjuna karma bhakti अध्याय',
  },
  {
    id: 'mahabharata',
    title: 'Mahabharata',
    titleHi: 'महाभारत',
    subtitle: 'THE GREAT EPIC',
    cover: mahabharataCover,
    route: '/library/mahabharata',
    category: 'epics',
    hasTranslations: true,
    keywords: 'mahabharat mahabharata parva pandava vyasa पर्व',
  },
  {
    id: 'ramayan',
    title: 'Ramayan',
    titleHi: 'वाल्मीकि रामायण',
    subtitle: 'VALMIKI RAMAYAN',
    cover: ramayanCover,
    route: '/library/ramayan',
    category: 'epics',
    hasTranslations: true,
    keywords: 'ramayan ramayana valmiki rama sita hanuman kaanda रामायण',
  },
  {
    id: 'ramcharitmanas',
    title: 'Ramcharitmanas',
    titleHi: 'श्रीरामचरितमानस',
    subtitle: 'TULSIDAS',
    cover: ramcharitmanasCover,
    route: '/library/ramcharitmanas',
    category: 'epics',
    hasTranslations: true,
    keywords: 'ramcharitmanas tulsidas chaupai doha sundarkand रामचरितमानस चौपाई',
  },
  {
    id: 'upanishads',
    title: 'Upanishads',
    titleHi: 'उपनिषद',
    subtitle: 'VEDIC TEXTS',
    cover: { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_7.webp' },
    route: '/library/upanishads',
    category: 'vedic',
    hasTranslations: true,
    keywords: 'upanishad vedanta brahman mantra उपनिषद',
  },
  {
    id: 'rigveda',
    title: 'Rigveda',
    titleHi: 'ऋग्वेद',
    subtitle: 'RIGVEDA SAMHITA',
    cover: rigvedaCover,
    route: '/library/rigveda',
    category: 'vedic',
    hasTranslations: true,
    keywords: 'rigveda rig veda mandala sukta ऋग्वेद वेद',
  },
  {
    id: 'yajurveda',
    title: 'Yajurveda',
    titleHi: 'यजुर्वेद',
    subtitle: 'YAJURVEDA',
    cover: yajurvedaCover,
    route: '/library/yajurveda',
    category: 'vedic',
    hasTranslations: true,
    keywords: 'yajurveda yajur veda samhita यजुर्वेद वेद',
  },
  {
    id: 'atharvaved',
    title: 'Atharvaved',
    titleHi: 'अथर्ववेद',
    subtitle: 'THE ATHARVA VEDA',
    cover: atharvavedCover,
    route: '/library/atharvaved',
    category: 'vedic',
    hasTranslations: true,
    keywords: 'atharvaved atharvaveda veda अथर्ववेद वेद',
  },
  {
    id: 'garuda-purana',
    title: 'Garuda Purana',
    titleHi: 'गरुड़ पुराण',
    subtitle: 'SĀRODDHĀRA · VISHNU & GARUDA',
    cover: garudaPuranaCover,
    route: '/library/book/garuda-purana',
    category: 'epics',
    hasTranslations: false,
    badgeLabel: 'EN · Audio',
    keywords: 'garuda purana garud saroddhara vishnu dharma liberation गरुड़ पुराण',
  },
];

interface UpcomingBookItem {
  id: string;
  title: string;
  titleHi: string;
  subtitle: string;
  cover: any;
  category: 'epics' | 'vedic';
  keywords: string;
}

const UPCOMING_BOOKS: UpcomingBookItem[] = [
  {
    id: 'devi-bhagavatam',
    title: 'Sri Devi Bhagavatam',
    titleHi: 'देवी भागवत महापुराण',
    subtitle: '12 SKANDHAS · DIVINE MOTHER',
    cover: deviBhagavatamCover,
    category: 'epics',
    keywords: 'devi bhagavatam bhagavata purana shakti durga gayatri देवी भागवत',
  },
  {
    id: 'advaita-bodha-deepika',
    title: 'Advaita Bodha Deepika',
    titleHi: 'अद्वैत बोध दीपिका',
    subtitle: 'LAMP OF NON-DUAL KNOWLEDGE',
    cover: advaitaBodhaDeepikaCover,
    category: 'vedic',
    keywords: 'advaita bodha deepika vedanta non dual self atman brahman अद्वैत बोध दीपिका',
  },
  {
    id: 'science-of-breath',
    title: 'Science of Breath',
    titleHi: 'प्राण और श्वास विज्ञान',
    subtitle: 'YOGIC PRĀṆĀYĀMA PHILOSOPHY',
    cover: scienceOfBreathCover,
    category: 'vedic',
    keywords: 'science of breath pranayama prana yoga breathing yogi प्राण श्वास',
  },
];

const UPCOMING_BOOK_IDS = new Set(UPCOMING_BOOKS.map((b) => b.id));

const BOOK_COVERS: Record<string, any> = {
  atharvaved: atharvavedCover,
  mahabharata: mahabharataCover,
  ramayan: ramayanCover,
  upanishads: { uri: 'https://brahmandfeed23.b-cdn.net/assets/featured_book_7.webp' },
  rigveda: rigvedaCover,
  yajurveda: yajurvedaCover,
  ramcharitmanas: ramcharitmanasCover,
  'bhagvad-geeta': geetaCover,
  gita: geetaCover,
  'garuda-purana': garudaPuranaCover,
  'devi-bhagavatam': deviBhagavatamCover,
  'advaita-bodha-deepika': advaitaBodhaDeepikaCover,
  'science-of-breath': scienceOfBreathCover,
};

// ── 3D Parallax Book Card ───────────────────────────────────────────────────
const ParallaxBookCard = React.memo(function ParallaxBookCard({
  book,
  index,
  scrollX,
  progressPercent,
  isSaved,
  isHindi,
  onPressRoute,
  onToggleSaveId,
}: {
  book: LibraryBookItem;
  index: number;
  scrollX: SharedValue<number>;
  progressPercent: number;
  isSaved: boolean;
  isHindi: boolean;
  onPressRoute: (route: string) => void;
  onToggleSaveId: (id: string) => void;
}) {
  const animStyle = useAnimatedStyle(() => {
    'worklet';
    const inputRange = [
      (index - 1) * CARD_STEP,
      index * CARD_STEP,
      (index + 1) * CARD_STEP,
    ];
    const scale = interpolate(
      scrollX.value,
      inputRange,
      [0.94, 1.03, 0.94],
      Extrapolation.CLAMP
    );
    const translateY = interpolate(
      scrollX.value,
      inputRange,
      [8, 0, 8],
      Extrapolation.CLAMP
    );
    return {
      transform: [{ scale }, { translateY }],
    };
  });

  const clampedProgress = Math.min(Math.max(progressPercent, 0), 100);

  return (
    <Animated.View style={[styles.bookCard, animStyle]}>
      <TouchableOpacity onPress={() => onPressRoute(book.route)} activeOpacity={0.92}>
        <View style={styles.coverBox}>
          <Image
            source={book.cover}
            style={styles.coverImg}
            contentFit="cover"
            cachePolicy="memory-disk"
            transition={120}
          />

          {/* Subtle 3D Book Spine Shadow & Edge Highlight */}
          <LinearGradient
            colors={['rgba(0,0,0,0.42)', 'rgba(255,255,255,0.16)', 'rgba(0,0,0,0)']}
            locations={[0, 0.35, 1]}
            start={{ x: 0, y: 0.5 }}
            end={{ x: 1, y: 0.5 }}
            style={styles.bookSpineShadow}
            pointerEvents="none"
          />

          {/* Bottom Scrim for Contrast */}
          <LinearGradient
            colors={['transparent', 'rgba(18, 10, 4, 0.55)']}
            style={styles.coverBottomScrim}
            pointerEvents="none"
          />

          {/* Top-left Language / Audio Badge */}
          <View style={styles.langPillBadge}>
            <Ionicons
              name={book.hasTranslations || book.badgeLabel ? 'volume-high' : 'book-outline'}
              size={10}
              color="#FFF6E9"
              style={{ marginRight: 4 }}
            />
            <Text style={styles.langPillText}>
              {book.badgeLabel ? book.badgeLabel : book.hasTranslations ? 'HI · EN' : (isHindi ? 'मूल पाठ' : 'Sanskrit')}
            </Text>
          </View>

          {/* Heart / Favourite */}
          <TouchableOpacity
            style={styles.heartBtn}
            onPress={() => onToggleSaveId(book.id)}
            hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
          >
            <Ionicons
              name={isSaved ? 'heart' : 'heart-outline'}
              size={15}
              color={isSaved ? ORANGE : '#FFF'}
            />
          </TouchableOpacity>

          {/* Real Reading Progress Bar at Bottom of Cover */}
          <View style={styles.progressTrack}>
            <View style={[styles.progressFill, { width: `${clampedProgress}%` }]} />
          </View>
        </View>

        {/* Book info */}
        <View style={styles.bookMeta}>
          <Text style={styles.bookName} numberOfLines={1}>
            {isHindi ? book.titleHi : book.title}
          </Text>
          <Text style={styles.bookSub} numberOfLines={1}>
            {clampedProgress > 0
              ? `${Math.round(clampedProgress)}% ${isHindi ? 'पूर्ण' : 'read'}`
              : book.subtitle}
          </Text>
        </View>
      </TouchableOpacity>
    </Animated.View>
  );
});

// ─────────────────────────────────────────────────────────────────────────
function LibraryPage() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const isFocused = useIsFocused();
  const language = useLanguageStore((state) => state.language);
  const isHindi = language === 'hi';

  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [activeCategory, setActiveCategory] = useState<BookCategory>('all');
  const [showFilters, setShowFilters] = useState(true);
  const [saved, setSaved] = useState<Set<string>>(new Set());
  const [showCursorCircle, setShowCursorCircle] = useState(false);
  const [cursorX, setCursorX] = useState(0);
  const [appActive, setAppActive] = useState(AppState.currentState === 'active');
  const [renderTimestamp, setRenderTimestamp] = useState(() => Date.now());

  const [isSpotlightSpeaking, setIsSpotlightSpeaking] = useState(false);

  const lastTapRef = useRef(0);
  const cursorTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const shelfListRef = useRef<FlatList<LibraryBookItem>>(null);
  const scrollX = useSharedValue(0);
  const diyaGlow = useSharedValue(0);
  const waveProgress = useSharedValue(0);

  const progresses = useLibraryStore(s => s.progresses);

  const recentBooks = useMemo(() => {
    const sorted = Object.values(progresses || {})
      .map((p: any) => {
        const bookId = p.bookId || p.id;
        return {
          id: bookId === 'gita' ? 'bhagvad-geeta' : bookId,
          chapterName: p.chapterName,
          chapterNum: p.chapterNum,
          lastReadPage: p.lastReadPage,
          totalPages: p.totalPages,
          progressPercent: Number(p.progressPercent) || 0,
          lastOpenedTime: Number(p.lastOpenedTime) || 0,
        };
      })
      .sort((a, b) => b.lastOpenedTime - a.lastOpenedTime);

    const seenIds = new Set<string>();
    return sorted.filter((b) => {
      if (UPCOMING_BOOK_IDS.has(b.id) || seenIds.has(b.id)) return false;
      seenIds.add(b.id);
      return true;
    });
  }, [progresses]);

  const progressByBookId = useMemo(() => {
    const map: Record<string, number> = {};
    for (const item of recentBooks) {
      map[item.id] = item.progressPercent;
    }
    return map;
  }, [recentBooks]);

  // Load persisted favorite books
  useEffect(() => {
    AsyncStorage.getItem(SAVED_BOOKS_STORAGE_KEY)
      .then((raw) => {
        if (!raw) return;
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          setSaved(new Set(parsed.filter((x) => typeof x === 'string')));
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    const sub = AppState.addEventListener('change', (nextState) => {
      setAppActive(nextState === 'active');
    });
    return () => sub.remove();
  }, []);

  // Gentle breathing Diya halo & shared Continue Reading arrow wave — paused when blurred/backgrounded
  const hasRecentBooks = recentBooks.length > 0;
  useEffect(() => {
    if (!isFocused || !appActive) {
      cancelAnimation(diyaGlow);
      cancelAnimation(waveProgress);
      return;
    }

    diyaGlow.value = withRepeat(
      withSequence(
        withTiming(1, { duration: 1800, easing: Easing.inOut(Easing.sin) }),
        withTiming(0, { duration: 1800, easing: Easing.inOut(Easing.sin) })
      ),
      -1,
      true
    );

    if (hasRecentBooks) {
      waveProgress.value = withRepeat(
        withTiming(1, { duration: 1200, easing: Easing.linear }),
        -1,
        false
      );
    } else {
      cancelAnimation(waveProgress);
    }

    return () => {
      cancelAnimation(diyaGlow);
      cancelAnimation(waveProgress);
    };
  }, [isFocused, appActive, hasRecentBooks, diyaGlow, waveProgress]);

  const diyaHaloStyle = useAnimatedStyle(() => {
    const scale = interpolate(diyaGlow.value, [0, 1], [1, 1.18]);
    const opacity = interpolate(diyaGlow.value, [0, 1], [0.22, 0.48]);
    return {
      transform: [{ scale }],
      opacity,
    };
  });

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(query), 200);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    scheduleDailyScriptureNotifications(language).catch(err => {
      console.warn('[Library] Failed to schedule daily scripture reading notifications:', err);
    });
  }, [language]);

  // Stop spotlight audio on blur/navigation or unmount
  const spotlightSessionRef = useRef(0);

  useFocusEffect(
    useCallback(() => {
      setRenderTimestamp(Date.now());
      return () => {
        spotlightSessionRef.current += 1;
        setIsSpotlightSpeaking(false);
        gitaSpeechService.stop().catch(() => {});
      };
    }, [])
  );

  useEffect(() => {
    return () => {
      if (cursorTimerRef.current) {
        clearTimeout(cursorTimerRef.current);
        cursorTimerRef.current = null;
      }
      spotlightSessionRef.current += 1;
      gitaSpeechService.stop().catch(() => {});
    };
  }, []);

  const toggleSaveBook = useCallback((id: string) => {
    setSaved(prev => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      AsyncStorage.setItem(SAVED_BOOKS_STORAGE_KEY, JSON.stringify(Array.from(next))).catch(() => {});
      return next;
    });
  }, []);

  const handleOpenBookRoute = useCallback(
    (route: string) => {
      router.push(route as any);
    },
    [router]
  );

  const handleSearchPress = () => {
    const now = Date.now();
    if (now - lastTapRef.current < 300) {
      setShowCursorCircle(true);
      if (cursorTimerRef.current) clearTimeout(cursorTimerRef.current);
      cursorTimerRef.current = setTimeout(() => {
        cursorTimerRef.current = null;
        setShowCursorCircle(false);
      }, 800);
    }
    lastTapRef.current = now;
  };

  const handleSelectionChange = (e: any) => {
    if (!showCursorCircle) return;
    const { start } = e.nativeEvent.selection;
    const textBeforeCursor = query.substring(0, start);
    const charWidth = 8.5;
    const xOffset = 28;
    setCursorX(Math.min(xOffset + textBeforeCursor.length * charWidth, SCREEN_WIDTH - 80));
  };

  const books = useMemo(() => {
    const q = debouncedQuery.trim().toLowerCase();
    return BOOKS.filter((b) => {
      if (activeCategory === 'epics' && b.category !== 'epics') return false;
      if (activeCategory === 'vedic' && b.category !== 'vedic') return false;
      if (activeCategory === 'saved' && !saved.has(b.id)) return false;
      if (!q) return true;
      return (
        b.title.toLowerCase().includes(q) ||
        b.titleHi.toLowerCase().includes(q) ||
        b.subtitle.toLowerCase().includes(q) ||
        b.keywords.toLowerCase().includes(q)
      );
    });
  }, [debouncedQuery, activeCategory, saved]);

  const upcomingBooks = useMemo(() => {
    if (activeCategory === 'saved') return [];
    const q = debouncedQuery.trim().toLowerCase();
    return UPCOMING_BOOKS.filter((b) => {
      if (activeCategory === 'epics' && b.category !== 'epics') return false;
      if (activeCategory === 'vedic' && b.category !== 'vedic') return false;
      if (!q) return true;
      return (
        b.title.toLowerCase().includes(q) ||
        b.titleHi.toLowerCase().includes(q) ||
        b.subtitle.toLowerCase().includes(q) ||
        b.keywords.toLowerCase().includes(q)
      );
    });
  }, [debouncedQuery, activeCategory]);

  const handleUpcomingBookPress = useCallback(
    (item: UpcomingBookItem) => {
      const bookTitle = isHindi ? item.titleHi : item.title;
      Alert.alert(
        isHindi ? '🪔 शीघ्र आ रहा है' : '🪔 Coming Soon',
        isHindi
          ? `${bookTitle} जल्द ही ब्रह्मांड पुस्तकालय में उपलब्ध होगा।`
          : `${bookTitle} will be available soon in Brahmand Library.`
      );
    },
    [isHindi]
  );

  const activeVerse = useMemo(() => getThoughtOfTheDay(), []);

  const handleToggleSpotlightAudio = useCallback(() => {
    if (isSpotlightSpeaking) {
      spotlightSessionRef.current += 1;
      setIsSpotlightSpeaking(false);
      gitaSpeechService.stop().catch(() => {});
      return;
    }
    const sessionId = ++spotlightSessionRef.current;
    setIsSpotlightSpeaking(true);
    gitaSpeechService
      .speak({
        text: activeVerse.original,
        secondaryText: isHindi ? `भावार्थ: ${activeVerse.hindi}` : `Meaning: ${activeVerse.english}`,
        type: 'sanskrit',
        rate: 0.85,
        voiceGender: 'female',
        onStart: () => {
          if (spotlightSessionRef.current !== sessionId) return;
          setIsSpotlightSpeaking(true);
        },
        onDone: () => {
          if (spotlightSessionRef.current !== sessionId) return;
          setIsSpotlightSpeaking(false);
        },
        onStopped: () => {
          if (spotlightSessionRef.current !== sessionId) return;
          setIsSpotlightSpeaking(false);
        },
        onError: () => {
          if (spotlightSessionRef.current !== sessionId) return;
          setIsSpotlightSpeaking(false);
        },
      })
      .catch(() => {
        if (spotlightSessionRef.current === sessionId) {
          setIsSpotlightSpeaking(false);
        }
      });
  }, [isSpotlightSpeaking, activeVerse, isHindi]);

  // Reset shelf scroll position when filter or search query changes so filtered lists never appear scrolled blank
  useEffect(() => {
    shelfListRef.current?.scrollToOffset({ offset: 0, animated: false });
  }, [activeCategory, debouncedQuery]);

  const scrollHandler = useAnimatedScrollHandler({
    onScroll: (event) => {
      scrollX.value = event.contentOffset.x;
    },
  });

  const renderShelfItem = useCallback(
    ({ item, index }: { item: LibraryBookItem; index: number }) => (
      <ParallaxBookCard
        book={item}
        index={index}
        scrollX={scrollX}
        progressPercent={progressByBookId[item.id] || 0}
        isSaved={saved.has(item.id)}
        isHindi={isHindi}
        onPressRoute={handleOpenBookRoute}
        onToggleSaveId={toggleSaveBook}
      />
    ),
    [scrollX, progressByBookId, saved, isHindi, handleOpenBookRoute, toggleSaveBook]
  );

  const getShelfItemLayout = useCallback(
    (_: ArrayLike<LibraryBookItem> | null | undefined, index: number) => ({
      length: CARD_STEP,
      offset: CARD_STEP * index,
      index,
    }),
    []
  );

  const CATEGORIES: { key: BookCategory; labelHi: string; labelEn: string }[] = [
    { key: 'all', labelHi: 'सभी ग्रंथ', labelEn: 'All' },
    { key: 'epics', labelHi: 'महाकाव्य व पुराण', labelEn: 'Epics & Puranas' },
    { key: 'vedic', labelHi: 'वेद, वेदांत व योग', labelEn: 'Vedas & Yoga' },
    { key: 'saved', labelHi: `पसंदीदा${saved.size > 0 ? ` (${saved.size})` : ''}`, labelEn: `Saved${saved.size > 0 ? ` (${saved.size})` : ''}` },
  ];

  return (
    <View style={{ flex: 1, backgroundColor: '#FF8D57' }}>
      <Stack.Screen options={{ headerShown: false }} />
      <SafeAreaView style={{ flex: 1 }} edges={['top', 'left', 'right']}>
        <LinearGradient
          colors={['#FF8D57', '#EA9B76', '#FFEEE5']}
          locations={[0, 0.12, 0.34]}
          style={styles.screen}
        >
          {/* Sacred Mandala Watermark behind top fold */}
          <SacredMandalaWatermark />

          {/* ── Header ── */}
          <View style={[styles.header, { paddingTop: 6 }]}>
            <TouchableOpacity
              style={styles.backBtn}
              onPress={() => router.back()}
              hitSlop={{ top: 12, bottom: 12, left: 12, right: 12 }}
            >
              <Ionicons name="chevron-back" size={28} color={DARK} />
            </TouchableOpacity>
            <View style={{ alignItems: 'center' }}>
              <Text style={styles.headerTitle}>
                {isHindi ? 'ब्रह्मांड पुस्तकालय' : 'Brahmand Library'}
              </Text>
              <Text style={styles.headerSub}>
                {isHindi ? 'सनातन ज्ञान एवं स्वाध्याय' : 'Sanatan Wisdom & Swadhyaya'}
              </Text>
            </View>
            <View style={styles.headerSpacer} />
          </View>

          <ScrollView
            showsVerticalScrollIndicator={false}
            contentContainerStyle={{ paddingBottom: 56 + insets.bottom }}
          >
            {/* ── Search Bar ── */}
            <View style={styles.searchWrapper}>
              <Pressable
                onPress={handleSearchPress}
                android_ripple={{ color: 'rgba(255, 107, 0, 0.15)', borderless: false }}
                style={({ pressed }) => [
                  styles.searchBar,
                  pressed && Platform.OS === 'ios' && { opacity: 0.92, transform: [{ scale: 0.98 }] },
                ]}
              >
                <Ionicons name="search-outline" size={19} color="#9E8878" style={{ marginRight: 10 }} />
                <TextInput
                  value={query}
                  onChangeText={setQuery}
                  onSelectionChange={handleSelectionChange}
                  placeholder={
                    isHindi
                      ? 'गीता, मानस, रामायण या वेद खोजें...'
                      : 'Search Gita, Ramayan, Vedas...'
                  }
                  placeholderTextColor="#A09090"
                  style={styles.searchInput}
                />
                {query.length > 0 && (
                  <TouchableOpacity
                    onPress={() => setQuery('')}
                    hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                    style={{ marginRight: 8 }}
                  >
                    <Ionicons name="close-circle" size={18} color="#B8A89A" />
                  </TouchableOpacity>
                )}
                <TouchableOpacity
                  style={styles.filterBtn}
                  onPress={() => setShowFilters((prev) => !prev)}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                >
                  <MaterialCommunityIcons
                    name="tune-vertical"
                    size={20}
                    color={activeCategory !== 'all' || showFilters ? ORANGE : '#8A7060'}
                  />
                  {activeCategory !== 'all' && <View style={styles.filterActiveDot} />}
                </TouchableOpacity>
              </Pressable>
              {showCursorCircle && (
                <View style={[styles.cursorCircleContainer, { left: cursorX }]}>
                  <View style={styles.cursorCircle} />
                </View>
              )}
            </View>

            {/* ── Category Filter Pills ── */}
            {showFilters && (
              <ScrollView
                horizontal
                showsHorizontalScrollIndicator={false}
                contentContainerStyle={styles.categoryRow}
              >
                {CATEGORIES.map((cat) => {
                  const isActive = activeCategory === cat.key;
                  return (
                    <TouchableOpacity
                      key={cat.key}
                      style={[styles.categoryChip, isActive && styles.categoryChipActive]}
                      onPress={() => {
                        setActiveCategory(cat.key);
                        scrollX.value = 0;
                      }}
                      activeOpacity={0.85}
                    >
                      <Text style={[styles.categoryChipText, isActive && styles.categoryChipTextActive]}>
                        {isHindi ? cat.labelHi : cat.labelEn}
                      </Text>
                    </TouchableOpacity>
                  );
                })}
              </ScrollView>
            )}

            {/* ── Thought of the Day Spotlight Card ── */}
            <View style={styles.quoteWrapper}>
              <LinearGradient
                colors={['#FFFDF9', '#FFF6EA']}
                start={{ x: 0, y: 0 }}
                end={{ x: 1, y: 1 }}
                style={styles.quoteCard}
              >
                <View style={styles.spotlightTopRow}>
                  <View style={styles.spotlightHeaderRule} />
                  <View style={styles.spotlightBadge}>
                    <Text style={styles.spotlightBadgeText}>
                      {isHindi ? 'आज का पावन विचार' : 'THOUGHT OF THE DAY'}
                    </Text>
                  </View>
                  <View style={styles.spotlightHeaderRule} />
                </View>

                <View style={styles.spotlightVerseBox}>
                  <Text style={styles.spotlightOriginal}>{activeVerse.original}</Text>
                </View>

                <View style={styles.spotlightDividerRow}>
                  <View style={styles.spotlightDividerLine} />
                  <View style={styles.spotlightDividerDiamond} />
                  <View style={styles.spotlightDividerLine} />
                </View>

                <Text style={styles.spotlightMeaning}>
                  {isHindi ? activeVerse.hindi : activeVerse.english}
                </Text>

                {/* Diya + Actions Footer */}
                <View style={styles.spotlightFooter}>
                  <View style={styles.diyaRow}>
                    <View style={styles.diyaContainer}>
                      <Animated.View style={[styles.diyaHalo, diyaHaloStyle]} />
                      <View style={styles.diyaRing}>
                        <Image
                          source={diyaImage}
                          style={styles.diyaImg}
                          contentFit="cover"
                          cachePolicy="memory-disk"
                        />
                      </View>
                    </View>
                    <View style={styles.spotlightMetaCol}>
                      <Text style={styles.spotlightBookName} numberOfLines={1}>
                        {isHindi ? activeVerse.bookTitleHi : activeVerse.bookTitleEn}
                      </Text>
                      <Text style={styles.spotlightRef} numberOfLines={1}>
                        {isHindi ? activeVerse.refHi : activeVerse.refEn}
                      </Text>
                    </View>
                  </View>

                  <View style={styles.spotlightActions}>
                    <TouchableOpacity
                      style={[styles.spotlightListenBtn, isSpotlightSpeaking && styles.spotlightListenBtnActive]}
                      onPress={handleToggleSpotlightAudio}
                      activeOpacity={0.85}
                    >
                      <Ionicons
                        name={isSpotlightSpeaking ? 'stop' : 'volume-high'}
                        size={15}
                        color={isSpotlightSpeaking ? '#FFFFFF' : ORANGE}
                      />
                    </TouchableOpacity>
                    <TouchableOpacity
                      style={styles.spotlightReadBtn}
                      onPress={() => router.push(activeVerse.route as any)}
                      activeOpacity={0.88}
                    >
                      <Text style={styles.spotlightReadText}>
                        {isHindi ? 'पढ़ें' : 'Read'}
                      </Text>
                      <Ionicons name="arrow-forward" size={13} color="#FFFFFF" style={{ marginLeft: 4 }} />
                    </TouchableOpacity>
                  </View>
                </View>
              </LinearGradient>
            </View>

            {/* ── Dynamic Continue Reading (All Books) ── */}
            {recentBooks.length > 0 && (
              <View style={[styles.sectionWrapper, { marginTop: 8 }]}>
                <View style={styles.sectionHead}>
                  <View style={styles.headLeft}>
                    <View style={styles.accentBar} />
                    <Text style={styles.sectionTitle}>
                      {isHindi ? 'पठन जारी रखें' : 'Continue Reading'}
                    </Text>
                  </View>
                </View>

                <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingHorizontal: H_PADDING, gap: 16 }}>
                  {recentBooks.map((book, index) => {
                    const timeAgo = Math.max(0, Math.round((renderTimestamp - book.lastOpenedTime) / 60000));
                    const timeString =
                      timeAgo < 1
                        ? (isHindi ? 'अभी' : 'Just now')
                        : timeAgo < 60
                        ? `${timeAgo}m ago`
                        : timeAgo < 1440
                        ? `${Math.floor(timeAgo / 60)}h ago`
                        : `${Math.floor(timeAgo / 1440)}d ago`;
                    const bookMeta = BOOKS.find(b => b.id === book.id);
                    const targetRoute = bookMeta ? bookMeta.route : `/library/${book.id}`;
                    return (
                      <TouchableOpacity
                        key={`${book.id}-${index}`}
                        style={[styles.gitaProgressCard, { marginHorizontal: 0, width: Math.min(SCREEN_WIDTH * 0.74, 285) }]}
                        onPress={() => router.push(targetRoute as any)}
                        activeOpacity={0.9}
                      >
                        <Image
                          source={BOOK_COVERS[book.id] || BOOK_COVERS.upanishads}
                          style={styles.gitaProgressImg}
                          contentFit="cover"
                          cachePolicy="memory-disk"
                        />
                        <View style={styles.gitaProgressContent}>
                          <Text style={styles.gitaProgressTitle} numberOfLines={1}>
                            {isHindi ? (bookMeta?.titleHi || book.id) : (bookMeta?.title || book.id)}
                          </Text>
                          <Text style={styles.gitaProgressSub} numberOfLines={1}>
                            {book.chapterName} • {isHindi ? `पृष्ठ ${book.lastReadPage}` : `Page ${book.lastReadPage}`}
                          </Text>

                          <View style={styles.gitaProgressBarContainer}>
                            <View style={[styles.gitaProgressBarFill, { width: `${Math.min(100, Math.max(book.progressPercent, 5))}%` }]} />
                          </View>
                          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                            <Text style={styles.gitaProgressText}>
                              {isHindi
                                ? `${Math.min(100, Math.max(0, Math.round(book.progressPercent)))}% स्वाध्याय पूर्ण`
                                : `${Math.min(100, Math.max(0, Math.round(book.progressPercent)))}% Studied`}
                            </Text>
                            <Text style={[styles.gitaProgressText, { opacity: 0.6 }]}>{timeString}</Text>
                          </View>
                        </View>
                        <FlowingForwardArrows waveProgress={waveProgress} />
                      </TouchableOpacity>
                    );
                  })}
                </ScrollView>
              </View>
            )}

            {/* ── Featured Collection (3D Parallax Book Shelf) ── */}
            <View style={styles.sectionWrapper}>
              <View style={styles.sectionHead}>
                <View style={styles.headLeft}>
                  <View style={styles.accentBar} />
                  <Text style={styles.sectionTitle}>
                    {isHindi ? 'पवित्र ग्रंथ संग्रह' : 'Featured Collection'}
                  </Text>
                </View>
                <TouchableOpacity onPress={() => router.push('/library/featured' as any)}>
                  <Text style={styles.viewAll}>
                    {isHindi ? 'सभी देखें ›' : 'View All ›'}
                  </Text>
                </TouchableOpacity>
              </View>

              {books.length === 0 ? (
                <View style={styles.emptyShelfCard}>
                  <Ionicons name="book-outline" size={32} color="#B89B84" />
                  <Text style={styles.emptyShelfText}>
                    {activeCategory === 'saved'
                      ? (isHindi ? 'अभी कोई ग्रंथ पसंदीदा में नहीं सहेजा गया है।' : 'No saved scriptures yet. Tap the heart on any book.')
                      : (isHindi ? 'कोई मेल खाने वाला ग्रंथ नहीं मिला।' : 'No matching scriptures found.')}
                  </Text>
                  {activeCategory !== 'all' && (
                    <TouchableOpacity
                      style={styles.emptyShelfResetBtn}
                      onPress={() => {
                        setActiveCategory('all');
                        setQuery('');
                      }}
                    >
                      <Text style={styles.emptyShelfResetText}>
                        {isHindi ? 'सभी ग्रंथ दिखाएँ' : 'Show All Books'}
                      </Text>
                    </TouchableOpacity>
                  )}
                </View>
              ) : (
                <Animated.FlatList
                  ref={shelfListRef}
                  data={books}
                  keyExtractor={(item) => item.id}
                  renderItem={renderShelfItem}
                  getItemLayout={getShelfItemLayout}
                  horizontal
                  showsHorizontalScrollIndicator={false}
                  contentContainerStyle={styles.booksRow}
                  snapToInterval={CARD_STEP}
                  decelerationRate="fast"
                  onScroll={scrollHandler}
                  scrollEventThrottle={16}
                  initialNumToRender={3}
                  maxToRenderPerBatch={3}
                  windowSize={3}
                  removeClippedSubviews={Platform.OS === 'android'}
                />
              )}
            </View>

            {/* ── Upcoming Books ── */}
            {upcomingBooks.length > 0 && (
              <View style={[styles.sectionWrapper, { marginBottom: 12 }]}>
                <View style={styles.sectionHead}>
                  <View style={styles.headLeft}>
                    <View style={styles.accentBar} />
                    <Text style={styles.sectionTitle}>
                      {isHindi ? 'आगामी ग्रंथ' : 'Upcoming'}
                    </Text>
                  </View>
                  <View style={styles.upcomingCountPill}>
                    <Text style={styles.upcomingCountText}>
                      {isHindi ? 'शीघ्र उपलब्ध' : 'Coming Soon'}
                    </Text>
                  </View>
                </View>

                <ScrollView
                  horizontal
                  showsHorizontalScrollIndicator={false}
                  contentContainerStyle={styles.upcomingRow}
                >
                  {upcomingBooks.map((item) => (
                    <TouchableOpacity
                      key={item.id}
                      style={styles.upcomingCard}
                      onPress={() => handleUpcomingBookPress(item)}
                      activeOpacity={0.88}
                    >
                      <View style={styles.upcomingCoverBox}>
                        <Image
                          source={item.cover}
                          style={styles.coverImg}
                          contentFit="cover"
                          cachePolicy="memory-disk"
                          transition={120}
                        />
                        <LinearGradient
                          colors={['rgba(18, 10, 4, 0.15)', 'rgba(18, 10, 4, 0.62)']}
                          style={StyleSheet.absoluteFill}
                          pointerEvents="none"
                        />
                        <View style={styles.upcomingBadge}>
                          <Ionicons name="time-outline" size={10} color="#FFE4B5" style={{ marginRight: 4 }} />
                          <Text style={styles.upcomingBadgeText}>
                            {isHindi ? 'आगामी' : 'UPCOMING'}
                          </Text>
                        </View>
                      </View>
                      <View style={styles.upcomingMeta}>
                        <Text style={styles.upcomingBookName} numberOfLines={1}>
                          {isHindi ? item.titleHi : item.title}
                        </Text>
                        <Text style={styles.upcomingBookSub} numberOfLines={1}>
                          {item.subtitle}
                        </Text>
                      </View>
                    </TouchableOpacity>
                  ))}
                </ScrollView>
              </View>
            )}
          </ScrollView>
        </LinearGradient>
      </SafeAreaView>
    </View>
  );
}

// ── Styles ─────────────────────────────────────────────────────────────────
const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: '#FFEEE5',
  },
  mandalaBackdrop: {
    position: 'absolute',
    top: -28,
    right: -44,
  },

  /* Header */
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: H_PADDING,
    paddingBottom: 12,
  },
  backBtn: {
    width: 40,
    height: 40,
    justifyContent: 'center',
    alignItems: 'flex-start',
  },
  headerTitle: {
    fontSize: 20,
    fontWeight: '700',
    color: DARK,
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
    letterSpacing: -0.3,
    lineHeight: 26,
  },
  headerSub: {
    fontSize: 11,
    fontWeight: '600',
    color: '#6E3213',
    opacity: 0.85,
    letterSpacing: 0.3,
  },
  headerSpacer: {
    width: 40,
    height: 40,
  },

  /* Search */
  searchWrapper: {
    paddingHorizontal: H_PADDING,
    marginBottom: 12,
  },
  searchBar: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#FFFFFF',
    borderRadius: 24,
    height: 52,
    paddingHorizontal: 16,
    shadowColor: '#5A4136',
    shadowOpacity: 0.08,
    shadowRadius: 16,
    shadowOffset: { width: 0, height: 4 },
    elevation: 4,
  },
  searchInput: {
    flex: 1,
    fontSize: 14.5,
    color: DARK,
    fontFamily: FONTS.medium,
    lineHeight: 20,
  },
  filterBtn: {
    paddingLeft: 10,
    position: 'relative',
  },
  filterActiveDot: {
    position: 'absolute',
    top: -1,
    right: -2,
    width: 7,
    height: 7,
    borderRadius: 3.5,
    backgroundColor: ORANGE,
  },
  cursorCircleContainer: {
    position: 'absolute',
    bottom: -12,
    transform: [{ translateX: -6 }],
    alignItems: 'center',
    justifyContent: 'center',
  },
  cursorCircle: {
    width: 12,
    height: 12,
    borderRadius: 6,
    backgroundColor: 'rgba(255, 107, 0, 0.6)',
  },

  /* Category Filter Pills */
  categoryRow: {
    paddingHorizontal: H_PADDING,
    paddingBottom: 14,
    gap: 8,
  },
  categoryChip: {
    paddingHorizontal: 14,
    paddingVertical: 7,
    borderRadius: 18,
    backgroundColor: 'rgba(255, 255, 255, 0.72)',
    borderWidth: 1,
    borderColor: 'rgba(160, 65, 0, 0.14)',
  },
  categoryChipActive: {
    backgroundColor: '#743B27',
    borderColor: '#743B27',
  },
  categoryChipText: {
    fontSize: 12.5,
    fontWeight: '600',
    color: BROWN,
  },
  categoryChipTextActive: {
    color: '#FFF8F0',
    fontWeight: '700',
  },

  /* Sacred Verse Spotlight Card */
  quoteWrapper: {
    paddingHorizontal: H_PADDING,
    marginBottom: 18,
  },
  quoteCard: {
    borderRadius: 24,
    paddingTop: 18,
    paddingBottom: 18,
    paddingHorizontal: 18,
    borderWidth: 1,
    borderColor: 'rgba(198, 161, 107, 0.42)',
    shadowColor: '#743B27',
    shadowOpacity: 0.11,
    shadowRadius: 16,
    shadowOffset: { width: 0, height: 6 },
    elevation: 5,
  },
  spotlightTopRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 14,
    gap: 10,
  },
  spotlightHeaderRule: {
    flex: 1,
    height: 1,
    backgroundColor: 'rgba(198, 161, 107, 0.38)',
  },
  spotlightBadge: {
    backgroundColor: '#FFF0DF',
    paddingHorizontal: 12,
    paddingVertical: 5,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: 'rgba(255, 107, 0, 0.2)',
  },
  spotlightBadgeText: {
    fontSize: 10.5,
    fontWeight: '800',
    color: '#A04100',
    letterSpacing: 1.1,
  },
  spotlightVerseBox: {
    backgroundColor: 'rgba(247, 234, 214, 0.42)',
    borderRadius: 16,
    paddingVertical: 12,
    paddingHorizontal: 14,
    borderWidth: 1,
    borderColor: 'rgba(214, 181, 134, 0.28)',
  },
  spotlightOriginal: {
    fontSize: 16,
    fontWeight: '700',
    color: '#6A2E14',
    textAlign: 'center',
    lineHeight: 25,
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
  },
  spotlightDividerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    marginVertical: 12,
    gap: 8,
  },
  spotlightDividerLine: {
    width: 34,
    height: 1,
    backgroundColor: 'rgba(198, 161, 107, 0.55)',
  },
  spotlightDividerDiamond: {
    width: 6,
    height: 6,
    backgroundColor: '#C69249',
    transform: [{ rotate: '45deg' }],
    borderRadius: 1,
  },
  spotlightMeaning: {
    fontSize: 13.5,
    color: '#4B3B32',
    lineHeight: 21,
    textAlign: 'center',
    paddingHorizontal: 6,
    marginBottom: 16,
  },
  spotlightFooter: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingTop: 12,
    borderTopWidth: 1,
    borderTopColor: 'rgba(227, 212, 188, 0.6)',
  },
  diyaRow: {
    flexDirection: 'row',
    alignItems: 'center',
    flex: 1,
    marginRight: 8,
  },
  diyaContainer: {
    position: 'relative',
    width: 44,
    height: 44,
    justifyContent: 'center',
    alignItems: 'center',
  },
  diyaHalo: {
    position: 'absolute',
    width: 46,
    height: 46,
    borderRadius: 23,
    backgroundColor: '#FF9A3C',
  },
  diyaRing: {
    width: 40,
    height: 40,
    borderRadius: 20,
    overflow: 'hidden',
    backgroundColor: '#FFF',
    borderWidth: 1.5,
    borderColor: '#FFD6A5',
  },
  diyaImg: {
    width: '100%',
    height: '100%',
  },
  spotlightMetaCol: {
    marginLeft: 10,
    flex: 1,
  },
  spotlightBookName: {
    fontSize: 13,
    fontWeight: '700',
    color: DARK,
  },
  spotlightRef: {
    fontSize: 11,
    color: '#8A705C',
    marginTop: 1,
  },
  spotlightActions: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  spotlightListenBtn: {
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: '#FFF1E3',
    borderWidth: 1,
    borderColor: 'rgba(255, 107, 0, 0.25)',
    justifyContent: 'center',
    alignItems: 'center',
  },
  spotlightListenBtnActive: {
    backgroundColor: ORANGE,
    borderColor: ORANGE,
  },
  spotlightReadBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: ORANGE,
    paddingHorizontal: 13,
    paddingVertical: 8,
    borderRadius: 16,
    shadowColor: ORANGE,
    shadowOpacity: 0.28,
    shadowRadius: 6,
    shadowOffset: { width: 0, height: 3 },
    elevation: 3,
  },
  spotlightReadText: {
    color: '#FFFFFF',
    fontSize: 12.5,
    fontWeight: '700',
  },

  /* Continue Reading */
  gitaProgressCard: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#FFFFFF',
    borderRadius: 16,
    padding: 12,
    marginHorizontal: H_PADDING,
    borderWidth: 1,
    borderColor: '#EFE7DE',
    overflow: 'hidden',
    shadowColor: '#5A4136',
    shadowOpacity: 0.08,
    shadowRadius: 8,
    shadowOffset: { width: 0, height: 2 },
    elevation: 2,
  },
  gitaProgressImg: {
    width: 60,
    height: 80,
    borderRadius: 8,
  },
  gitaProgressContent: {
    flex: 1,
    marginLeft: 16,
    justifyContent: 'center',
  },
  gitaProgressTitle: {
    fontSize: 16,
    fontWeight: '700',
    color: DARK,
    marginBottom: 4,
  },
  gitaProgressSub: {
    fontSize: 13,
    color: BROWN,
    marginBottom: 10,
  },
  gitaProgressBarContainer: {
    height: 6,
    backgroundColor: '#EED9C4',
    borderRadius: 3,
    overflow: 'hidden',
    width: '80%',
    marginBottom: 6,
  },
  gitaProgressBarFill: {
    height: '100%',
    backgroundColor: ORANGE,
    borderRadius: 3,
  },
  gitaProgressText: {
    fontSize: 11,
    color: BROWN,
    fontWeight: '500',
  },

  /* Section */
  sectionWrapper: {
    marginBottom: 26,
  },
  sectionHead: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: H_PADDING,
    marginBottom: 16,
  },
  headLeft: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  accentBar: {
    width: 4,
    height: 22,
    borderRadius: 2,
    backgroundColor: ORANGE,
    marginRight: 10,
  },
  sectionTitle: {
    fontSize: 19,
    fontWeight: '700',
    color: DARK,
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
    letterSpacing: 0.1,
  },
  viewAll: {
    fontSize: 14.5,
    color: '#A04100',
    fontFamily: FONTS.medium,
  },

  /* Books row */
  booksRow: {
    paddingLeft: H_PADDING,
    paddingRight: H_PADDING,
    paddingTop: 4,
    paddingBottom: 8,
  },
  bookCard: {
    width: CARD_W,
    marginRight: CARD_GAP,
  },
  coverBox: {
    width: '100%',
    height: CARD_COVER_H,
    position: 'relative',
    borderRadius: 20,
    overflow: 'hidden',
    backgroundColor: '#2A1810',
    shadowColor: '#4A2410',
    shadowOpacity: 0.22,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 8 },
    elevation: 8,
  },
  coverImg: {
    width: '100%',
    height: '100%',
  },
  bookSpineShadow: {
    position: 'absolute',
    top: 0,
    bottom: 0,
    left: 0,
    width: 14,
  },
  coverBottomScrim: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    height: 52,
  },
  langPillBadge: {
    position: 'absolute',
    top: 12,
    left: 12,
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: 'rgba(28, 15, 8, 0.72)',
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 10,
    borderWidth: 0.8,
    borderColor: 'rgba(255, 214, 165, 0.35)',
  },
  langPillText: {
    fontSize: 10,
    fontWeight: '700',
    color: '#FFF6E9',
    letterSpacing: 0.3,
  },
  progressTrack: {
    position: 'absolute',
    bottom: 0,
    left: 0,
    right: 0,
    height: 4,
    backgroundColor: 'rgba(255, 255, 255, 0.22)',
  },
  progressFill: {
    height: '100%',
    backgroundColor: ORANGE,
    borderRadius: 2,
  },
  heartBtn: {
    position: 'absolute',
    top: 10,
    right: 10,
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: 'rgba(0,0,0,0.58)',
    justifyContent: 'center',
    alignItems: 'center',
  },
  bookMeta: {
    paddingHorizontal: 4,
    paddingTop: 12,
    paddingBottom: 6,
    backgroundColor: 'transparent',
    alignItems: 'center',
  },
  bookName: {
    fontSize: 15.5,
    fontWeight: '700',
    color: DARK,
    fontFamily: FONTS.medium,
    marginBottom: 2,
    lineHeight: 22,
    textAlign: 'center',
  },
  bookSub: {
    fontSize: 11.5,
    color: BROWN,
    fontFamily: FONTS.medium,
    letterSpacing: 0.3,
    lineHeight: 16,
    textAlign: 'center',
  },

  /* Empty Shelf State */
  emptyShelfCard: {
    marginHorizontal: H_PADDING,
    backgroundColor: 'rgba(255, 255, 255, 0.82)',
    borderRadius: 20,
    paddingVertical: 32,
    paddingHorizontal: 20,
    alignItems: 'center',
    borderWidth: 1,
    borderColor: 'rgba(198, 161, 107, 0.3)',
  },
  emptyShelfText: {
    fontSize: 13.5,
    color: BROWN,
    textAlign: 'center',
    marginTop: 10,
    marginBottom: 12,
  },
  emptyShelfResetBtn: {
    backgroundColor: ORANGE,
    paddingHorizontal: 16,
    paddingVertical: 8,
    borderRadius: 14,
  },
  emptyShelfResetText: {
    color: '#FFFFFF',
    fontSize: 12.5,
    fontWeight: '700',
  },

  /* Upcoming Books */
  upcomingCountPill: {
    backgroundColor: 'rgba(255, 107, 0, 0.12)',
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: 'rgba(255, 107, 0, 0.22)',
  },
  upcomingCountText: {
    fontSize: 11,
    fontWeight: '700',
    color: '#A04100',
  },
  upcomingRow: {
    paddingHorizontal: H_PADDING,
    gap: 14,
    paddingBottom: 6,
  },
  upcomingCard: {
    width: 146,
  },
  upcomingCoverBox: {
    width: '100%',
    height: 214,
    borderRadius: 16,
    overflow: 'hidden',
    backgroundColor: '#2A1810',
    shadowColor: '#4A2410',
    shadowOpacity: 0.16,
    shadowRadius: 8,
    shadowOffset: { width: 0, height: 5 },
    elevation: 5,
  },
  upcomingBadge: {
    position: 'absolute',
    top: 10,
    left: 10,
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: 'rgba(26, 14, 7, 0.82)',
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 10,
    borderWidth: 0.8,
    borderColor: 'rgba(255, 214, 165, 0.4)',
  },
  upcomingBadgeText: {
    fontSize: 9.5,
    fontWeight: '700',
    color: '#FFE4B5',
    letterSpacing: 0.5,
  },
  upcomingMeta: {
    paddingHorizontal: 2,
    paddingTop: 9,
    alignItems: 'center',
  },
  upcomingBookName: {
    fontSize: 13.5,
    fontWeight: '700',
    color: DARK,
    fontFamily: FONTS.medium,
    textAlign: 'center',
    marginBottom: 2,
  },
  upcomingBookSub: {
    fontSize: 10,
    color: BROWN,
    fontFamily: FONTS.medium,
    textAlign: 'center',
    letterSpacing: 0.2,
  },
});

export default LibraryPage;
