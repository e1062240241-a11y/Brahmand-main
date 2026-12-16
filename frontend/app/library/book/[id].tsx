import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  AppState,
  BackHandler,
  FlatList,
  Platform,
  Pressable,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
  useWindowDimensions,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useFocusEffect, useIsFocused, useLocalSearchParams, useNavigation, useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { LinearGradient } from 'expo-linear-gradient';
import { Image } from 'expo-image';
import * as Haptics from 'expo-haptics';
import Animated, {
  Easing,
  cancelAnimation,
  interpolate,
  useAnimatedStyle,
  useSharedValue,
  withRepeat,
  withSequence,
  withTiming,
} from 'react-native-reanimated';
import {
  applyTranslationMapToSections,
  CLASSIC_BOOKS_META,
  ClassicBookChapter,
  ClassicBookId,
  ClassicChapterIndexItem,
  ClassicSection,
  fetchClassicBookChapter,
  fetchClassicBookChapters,
  fetchClassicBookTranslations,
  isClassicBookId,
} from '../../../src/services/classic-books-service';
import { gitaSpeechService } from '../../../src/services/gita-speech-service';
import { useLibraryStore } from '../../../src/store/libraryStore';
import { useLanguageStore } from '../../../src/utils/i18n';

const BOOK_COVERS: Record<ClassicBookId, any> = {
  'garuda-purana': require('../../../assets/images/library/garuda_puran.png'),
  'devi-bhagavatam': require('../../../assets/images/library/devi_bhagavatam.webp'),
  'advaita-bodha-deepika': require('../../../assets/images/library/advaita_bodha_deepika.webp'),
  'science-of-breath': require('../../../assets/images/library/science_of_breath.png'),
  'devi-mahatmyam': require('../../../assets/images/library/devi_mahatmyam.webp'),
  'shrimad-bhagavat-mahapuran': require('../../../assets/images/library/shrimad_bhagavat_mahapuran.png'),
  'shiva-purana': require('../../../assets/images/library/shiva_purana.png'),
};

const convertToHindiNumerals = (num: number): string => {
  const hindiNumerals = ['०', '१', '२', '३', '४', '५', '६', '७', '८', '९'];
  return String(num)
    .split('')
    .map((digit) => hindiNumerals[parseInt(digit, 10)] ?? digit)
    .join('');
};

type ClassicReciteMode = 'sanskrit' | 'hindi' | 'english' | 'both';

interface SectionCardProps {
  item: ClassicSection;
  index: number;
  isLast: boolean;
  chapterNum: number;
  nightMode: boolean;
  fontSizeScale: number;
  isBookmarked: boolean;
  isAudioActive: boolean;
  isHindi: boolean;
  isTranslating: boolean;
  onTogglePlay: (index: number) => void;
  onToggleBookmark: (item: ClassicSection, index: number) => void;
}

const ClassicSectionCard = React.memo(function ClassicSectionCard({
  item,
  index,
  isLast,
  chapterNum,
  nightMode,
  fontSizeScale,
  isBookmarked,
  isAudioActive,
  isHindi,
  isTranslating,
  onTogglePlay,
  onToggleBookmark,
}: SectionCardProps) {
  const sanskritText = item.sanskrit?.trim() || '';
  const hasSanskrit = sanskritText.length > 0;
  const hindiText = (item.hindi || item.translations?.hindi || '').trim();
  const hasHindi = hindiText.length > 0 && /[\u0900-\u097F]/.test(hindiText);
  const englishText = (item.translations?.english || item.text || '').trim();

  const [activeTab, setActiveTab] = useState<'hindi' | 'english'>(isHindi ? 'hindi' : 'english');
  const [isExpanded, setIsExpanded] = useState(true);

  const hindiParagraphs = useMemo(
    () => (hasHindi ? hindiText.split(/\n{2,}/) : []),
    [hasHindi, hindiText]
  );
  const englishParagraphs = useMemo(
    () => (englishText ? englishText.split(/\n{2,}/) : []),
    [englishText]
  );
  const refBadgeLabel =
    item.number === 'Intro'
      ? isHindi
        ? 'प्रस्तावना'
        : 'Intro'
      : `${isHindi ? 'अनुभाग' : 'Section'} ${chapterNum}.${item.number}`;

  return (
    <View>
      <View
        style={[
          styles.cardContainer,
          nightMode && styles.cardContainerNight,
          isAudioActive && (nightMode ? styles.cardContainerPlayingNight : styles.cardContainerPlaying),
        ]}
      >
        {/* Top Metadata Row */}
        <View style={styles.cardHeader}>
          <View style={styles.refBadge}>
            <Text style={[styles.refText, nightMode && styles.refTextNight]}>{refBadgeLabel}</Text>
          </View>

          <View style={styles.cardHeaderRight}>
            <TouchableOpacity
              onPress={() => onTogglePlay(index)}
              hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
              style={[
                styles.listenPillBtn,
                nightMode && styles.listenPillBtnNight,
                isAudioActive && (nightMode ? styles.listenPillBtnActiveNight : styles.listenPillBtnActive),
              ]}
              accessibilityLabel={isAudioActive ? 'Stop audio' : 'Listen to section'}
            >
              <Ionicons
                name={isAudioActive ? 'volume-high' : 'play-circle-outline'}
                size={16}
                color={isAudioActive ? '#FF9933' : nightMode ? '#E8D5C4' : '#743B27'}
              />
              <Text
                style={[
                  styles.listenPillText,
                  nightMode && styles.listenPillTextNight,
                  isAudioActive && styles.listenPillTextActive,
                ]}
              >
                {isAudioActive ? (isHindi ? 'रोकें' : 'Stop') : isHindi ? 'सुनें' : 'Listen'}
              </Text>
            </TouchableOpacity>

            <TouchableOpacity
              onPress={() => onToggleBookmark(item, index)}
              hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
              style={styles.cardBookmarkBtn}
              accessibilityLabel="Bookmark section"
            >
              <Ionicons
                name={isBookmarked ? 'bookmark' : 'bookmark-outline'}
                size={18}
                color={isBookmarked ? '#C6A16B' : nightMode ? '#A8927F' : '#9E8674'}
              />
            </TouchableOpacity>
          </View>
        </View>

        {/* Optional Heading Badge */}
        {item.heading ? (
          <View style={styles.speakerBadgeWrapper}>
            <Text style={[styles.speakerText, nightMode && styles.speakerTextNight]}>
              ॥ {item.heading} ॥
            </Text>
          </View>
        ) : null}

        {/* Optional Original Sanskrit Shloka (when source text is available) */}
        {hasSanskrit ? (
          <Text
            style={[
              styles.sanskritVerse,
              {
                fontSize: 18 * fontSizeScale,
                lineHeight: 30 * fontSizeScale,
              },
              nightMode && styles.sanskritVerseNight,
            ]}
            selectable
          >
            {sanskritText}
          </Text>
        ) : null}

        {/* Ornamental Verse Ending Badge */}
        <View style={styles.verseNumberRow}>
          <View style={[styles.decorativeDash, nightMode && styles.decorativeDashNight]} />
          <Text style={[styles.verseEndingBadge, nightMode && styles.verseEndingBadgeNight]}>
            ॥ {chapterNum}.{item.number} ॥
          </Text>
          <View style={[styles.decorativeDash, nightMode && styles.decorativeDashNight]} />
        </View>

        {/* Bilingual Meaning / Translation Box (matches Gita / Mahabharata VerseCard) */}
        <View style={[styles.translationCard, nightMode && styles.translationCardNight]}>
          <View style={[styles.tabBar, nightMode && styles.tabBarNight]}>
            <TouchableOpacity
              onPress={() => {
                setActiveTab('hindi');
                setIsExpanded(true);
              }}
              style={[
                styles.tabButton,
                activeTab === 'hindi' && (nightMode ? styles.tabButtonActiveNight : styles.tabButtonActive),
              ]}
            >
              <Text
                style={[
                  styles.tabText,
                  nightMode && styles.tabTextNight,
                  activeTab === 'hindi' && (nightMode ? styles.tabTextActiveNight : styles.tabTextActive),
                ]}
              >
                हिन्दी
              </Text>
            </TouchableOpacity>

            <TouchableOpacity
              onPress={() => {
                setActiveTab('english');
                setIsExpanded(true);
              }}
              style={[
                styles.tabButton,
                activeTab === 'english' && (nightMode ? styles.tabButtonActiveNight : styles.tabButtonActive),
              ]}
            >
              <Text
                style={[
                  styles.tabText,
                  nightMode && styles.tabTextNight,
                  activeTab === 'english' && (nightMode ? styles.tabTextActiveNight : styles.tabTextActive),
                ]}
              >
                English
              </Text>
            </TouchableOpacity>

            <TouchableOpacity
              onPress={() => setIsExpanded((v) => !v)}
              style={styles.collapseBtn}
              hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
              accessibilityLabel={isExpanded ? 'Collapse translation' : 'Expand translation'}
            >
              <Ionicons
                name={isExpanded ? 'chevron-up' : 'chevron-down'}
                size={16}
                color={nightMode ? '#CBBAA8' : '#743B27'}
              />
            </TouchableOpacity>
          </View>

          {isExpanded ? (
            <View style={styles.translationBody}>
              {activeTab === 'hindi' ? (
                hasHindi ? (
                  hindiParagraphs.map((para, pIdx) => (
                    <Text
                      key={`${item.number}-hi-${pIdx}`}
                      style={[
                        styles.passageText,
                        {
                          fontSize: 16 * fontSizeScale,
                          lineHeight: 26 * fontSizeScale,
                          marginTop: pIdx === 0 ? 0 : 10,
                        },
                        nightMode && styles.passageTextNight,
                      ]}
                      selectable
                    >
                      {para}
                    </Text>
                  ))
                ) : isTranslating ? (
                  <View style={{ paddingVertical: 8 }}>
                    <Text style={[styles.translationPendingText, nightMode && styles.translationPendingTextNight]}>
                      हिन्दी अनुवाद तैयार हो रहा है…
                    </Text>
                  </View>
                ) : (
                  <View>
                    <Text style={[styles.translationPendingText, nightMode && styles.translationPendingTextNight]}>
                      हिन्दी अनुवाद अभी उपलब्ध नहीं है (अंग्रेज़ी पाठ नीचे है):
                    </Text>
                    {englishParagraphs.map((para, pIdx) => (
                      <Text
                        key={`${item.number}-hi-fb-${pIdx}`}
                        style={[
                          styles.passageText,
                          {
                            fontSize: 15.5 * fontSizeScale,
                            lineHeight: 25 * fontSizeScale,
                            marginTop: pIdx === 0 ? 6 : 10,
                          },
                          nightMode && styles.passageTextNight,
                        ]}
                        selectable
                      >
                        {para}
                      </Text>
                    ))}
                  </View>
                )
              ) : (
                englishParagraphs.map((para, pIdx) => (
                  <Text
                    key={`${item.number}-en-${pIdx}`}
                    style={[
                      styles.passageText,
                      {
                        fontSize: 16 * fontSizeScale,
                        lineHeight: 26 * fontSizeScale,
                        marginTop: pIdx === 0 ? 0 : 10,
                      },
                      nightMode && styles.passageTextNight,
                    ]}
                    selectable
                  >
                    {para}
                  </Text>
                ))
              )}
            </View>
          ) : null}
        </View>
      </View>

      {!isLast && (
        <View style={styles.dividerRow}>
          <View style={[styles.dividerHairline, nightMode && styles.dividerHairlineNight]} />
          <View style={[styles.mandalaDot, nightMode && styles.mandalaDotNight]} />
          <View style={[styles.dividerHairline, nightMode && styles.dividerHairlineNight]} />
        </View>
      )}
    </View>
  );
});

export default function ClassicBookReaderScreen() {
  const router = useRouter();
  const navigation = useNavigation();
  const insets = useSafeAreaInsets();
  const isFocused = useIsFocused();
  const { width: screenWidth, height: screenHeight } = useWindowDimensions();
  const isCompact = screenWidth < 360;

  const params = useLocalSearchParams<{ id?: string; chapter?: string }>();
  const bookIdRaw = Array.isArray(params.id) ? params.id[0] : params.id || '';
  const initialChapterParam = Array.isArray(params.chapter) ? params.chapter[0] : params.chapter;

  const language = useLanguageStore((state) => state.language);
  const isHindi = language === 'hi';

  const { getBookProgress, setLastRead, updateProgress, toggleBookmark } = useLibraryStore();

  const validBookId = isClassicBookId(bookIdRaw) ? bookIdRaw : null;
  const meta = validBookId ? CLASSIC_BOOKS_META[validBookId] : null;
  const coverImage = validBookId ? BOOK_COVERS[validBookId] : null;

  const bookProgress = useLibraryStore((state) =>
    validBookId ? state.progresses[validBookId] : undefined
  );
  const bookmarks = useMemo(() => bookProgress?.bookmarks ?? [], [bookProgress?.bookmarks]);

  const [isOpened, setIsOpened] = useState(false);
  const [isOpening, setIsOpening] = useState(false);
  const [chaptersIndex, setChaptersIndex] = useState<ClassicChapterIndexItem[]>([]);
  const [currentChapter, setCurrentChapter] = useState<number>(() => {
    const parsed = Number(initialChapterParam);
    if (Number.isFinite(parsed) && parsed >= 1) return Math.floor(parsed);
    if (validBookId) {
      const saved = getBookProgress(validBookId);
      if (saved?.chapterNum >= 1) return saved.chapterNum;
    }
    return 1;
  });

  const currentChapterRef = useRef(currentChapter);
  useEffect(() => {
    currentChapterRef.current = currentChapter;
  }, [currentChapter]);

  const [reloadTick, setReloadTick] = useState(0);

  const [chapterData, setChapterData] = useState<ClassicBookChapter | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [showChapterIndex, setShowChapterIndex] = useState(false);
  const [showBookmarksMenu, setShowBookmarksMenu] = useState(false);
  const [scrollProgress, setScrollProgress] = useState(0);
  const [nightMode, setNightMode] = useState(false);
  const [fontSizeScale, setFontSizeScale] = useState<number>(1.0);

  // Audio playback state
  const [activeAudioIndex, setActiveAudioIndex] = useState<number | null>(null);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [isAudioPlayerVisible, setIsAudioPlayerVisible] = useState(false);
  const [continuousPlay, setContinuousPlay] = useState(true);
  const [speechRate, setSpeechRate] = useState<number>(0.85);
  const [reciteMode, setReciteMode] = useState<ClassicReciteMode>(isHindi ? 'hindi' : 'english');
  const [isFetchingTranslations, setIsFetchingTranslations] = useState(false);

  const listRef = useRef<FlatList<ClassicSection>>(null);
  const chapterScrollRef = useRef<ScrollView>(null);
  const openTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const scrollRestoreTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const audioAdvanceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const initialScrollRestoredRef = useRef(false);
  const fetchSeqRef = useRef(0);

  const speechSessionRef = useRef<number>(0);
  const activeAudioIndexRef = useRef<number | null>(null);
  const isSpeakingRef = useRef<boolean>(false);
  const continuousPlayRef = useRef<boolean>(true);
  const speechRateRef = useRef<number>(0.85);
  const reciteModeRef = useRef<ClassicReciteMode>(isHindi ? 'hindi' : 'english');
  const sectionsRef = useRef<ClassicSection[]>([]);
  const requestedTranslationsRef = useRef<Set<string>>(new Set());
  const pendingReciteChapterRef = useRef<{ chapter: number; index: number } | null>(null);
  const startAudioRef = useRef<(idx: number, rate?: number) => Promise<void>>(async () => {});

  const pendingProgressRef = useRef<{
    scrollY: number;
    clampedProgress: number;
    contentH: number;
    layoutH: number;
  } | null>(null);
  const lastProgressUiRef = useRef<number>(-1);

  useEffect(() => {
    activeAudioIndexRef.current = activeAudioIndex;
  }, [activeAudioIndex]);

  useEffect(() => {
    isSpeakingRef.current = isSpeaking;
  }, [isSpeaking]);

  useEffect(() => {
    continuousPlayRef.current = continuousPlay;
  }, [continuousPlay]);

  useEffect(() => {
    speechRateRef.current = speechRate;
  }, [speechRate]);

  useEffect(() => {
    reciteModeRef.current = reciteMode;
  }, [reciteMode]);

  const sections = useMemo(() => chapterData?.sections || [], [chapterData]);
  const chapterHasSanskrit = useMemo(
    () => sections.some((s) => Boolean(s.sanskrit?.trim())),
    [sections]
  );
  useEffect(() => {
    sectionsRef.current = sections;
  }, [sections]);

  const isChapterBookmarked = bookmarks.some((b) => b.chapter === currentChapter);
  const totalChapters = chapterData?.total_chapters || meta?.totalChapters || 1;
  const chapterLabel = chapterData?.chapter_label || meta?.chapterLabel || 'Chapter';

  const chapterTabs = useMemo(() => {
    if (chaptersIndex.length > 0) return chaptersIndex;
    return Array.from({ length: totalChapters }, (_, i) => ({
      chapter: i + 1,
      title: `${chapterLabel} ${i + 1}`,
      section_count: 0,
    }));
  }, [chaptersIndex, totalChapters, chapterLabel]);

  const currentTabTitle =
    chapterData?.title ||
    chapterTabs.find((c) => c.chapter === currentChapter)?.title ||
    `${chapterLabel} ${currentChapter}`;

  const stopAudio = useCallback(() => {
    if (audioAdvanceTimerRef.current) {
      clearTimeout(audioAdvanceTimerRef.current);
      audioAdvanceTimerRef.current = null;
    }
    speechSessionRef.current += 1;
    isSpeakingRef.current = false;
    setIsSpeaking(false);
    setActiveAudioIndex(null);
    gitaSpeechService.stop().catch(() => {});
  }, []);

  const commitProgress = useCallback(() => {
    if (!validBookId || !meta || !pendingProgressRef.current) return;
    const { scrollY, clampedProgress, contentH, layoutH } = pendingProgressRef.current;
    const ch = currentChapterRef.current;
    const pagesTotal = Math.max(1, Math.ceil(contentH / (layoutH || 1)));
    const pageNum = Math.max(
      1,
      Math.min(pagesTotal, Math.ceil((clampedProgress / 100) * Math.max(1, pagesTotal - 1)) + 1)
    );

    setLastRead(validBookId, ch, scrollY, clampedProgress);
    updateProgress({
      id: validBookId,
      title: meta.title,
      chapterName: chapterData?.title || `${chapterLabel} ${ch}`,
      chapterNum: ch,
      lastReadPage: pageNum,
      totalPages: pagesTotal,
      progressPercent: clampedProgress,
      lastOpenedTime: Date.now(),
    });
    pendingProgressRef.current = null;
  }, [validBookId, meta, chapterData?.title, chapterLabel, setLastRead, updateProgress]);

  const startAudioAt = useCallback(
    async (idx: number, rate = speechRateRef.current) => {
      const list = sectionsRef.current;
      if (!list || idx < 0 || idx >= list.length) {
        setIsSpeaking(false);
        setActiveAudioIndex(null);
        return;
      }
      const item = list[idx];
      const mode = reciteModeRef.current;
      const sanskritText = item.sanskrit?.trim() || '';
      const hindiRaw = (item.hindi || item.translations?.hindi || '').trim();
      const englishRaw = (item.translations?.english || item.text || '').trim();
      const hindiSpoken = [item.heading, hindiRaw].filter(Boolean).join('. ');
      const englishSpoken = [item.heading, englishRaw].filter(Boolean).join('. ');

      let speechText = englishSpoken;
      let speechSecondary: string | undefined;
      let speechType: 'sanskrit' | 'hindi' | 'english' = 'english';

      if (mode === 'sanskrit' && sanskritText) {
        speechText = sanskritText;
        speechType = 'sanskrit';
      } else if (mode === 'both' && sanskritText) {
        speechText = sanskritText;
        speechSecondary = hindiSpoken || englishSpoken;
        speechType = 'sanskrit';
      } else if (mode === 'hindi' && hindiSpoken) {
        speechText = hindiSpoken;
        speechType = 'hindi';
      } else {
        speechText = englishSpoken || hindiSpoken || sanskritText;
        speechType = englishSpoken ? 'english' : hindiSpoken ? 'hindi' : 'sanskrit';
      }

      if (!speechText.trim()) {
        stopAudio();
        return;
      }

      if (audioAdvanceTimerRef.current) {
        clearTimeout(audioAdvanceTimerRef.current);
        audioAdvanceTimerRef.current = null;
      }

      const sessionId = ++speechSessionRef.current;
      isSpeakingRef.current = true;
      setIsSpeaking(true);
      setActiveAudioIndex(idx);
      setIsAudioPlayerVisible(true);

      try {
        listRef.current?.scrollToIndex({ index: idx, animated: true, viewPosition: 0.2 });
      } catch {
        // Ignore if index not yet measured
      }

      await gitaSpeechService.speak({
        text: speechText,
        secondaryText: speechSecondary,
        type: speechType,
        rate,
        voiceGender: 'female',
        onStart: () => {
          if (speechSessionRef.current !== sessionId) return;
          setIsSpeaking(true);
        },
        onDone: () => {
          if (speechSessionRef.current !== sessionId || !isSpeakingRef.current) return;
          if (continuousPlayRef.current && idx + 1 < sectionsRef.current.length) {
            audioAdvanceTimerRef.current = setTimeout(() => {
              audioAdvanceTimerRef.current = null;
              if (speechSessionRef.current === sessionId && isSpeakingRef.current) {
                startAudioRef.current(idx + 1, rate);
              }
            }, 500);
          } else {
            setIsSpeaking(false);
          }
        },
        onStopped: () => {
          if (speechSessionRef.current !== sessionId) return;
          setIsSpeaking(false);
        },
        onError: () => {
          if (speechSessionRef.current !== sessionId) return;
          setIsSpeaking(false);
        },
      });
    },
    [stopAudio]
  );

  useEffect(() => {
    startAudioRef.current = startAudioAt;
  }, [startAudioAt]);

  const handleTogglePlaySection = useCallback(
    (idx: number) => {
      Haptics.selectionAsync().catch(() => {});
      if (isSpeakingRef.current && activeAudioIndexRef.current === idx) {
        stopAudio();
      } else {
        startAudioAt(idx);
      }
    },
    [startAudioAt, stopAudio]
  );

  const togglePlayPauseAudio = useCallback(() => {
    if (isSpeaking) {
      speechSessionRef.current += 1;
      isSpeakingRef.current = false;
      setIsSpeaking(false);
      gitaSpeechService.stop().catch(() => {});
    } else {
      startAudioAt(activeAudioIndex ?? 0);
    }
  }, [isSpeaking, activeAudioIndex, startAudioAt]);

  const cycleSpeechRate = useCallback(() => {
    const prev = speechRateRef.current;
    const next = prev === 0.85 ? 1.0 : prev === 1.0 ? 1.15 : 0.85;
    speechRateRef.current = next;
    setSpeechRate(next);
    if (isSpeaking && activeAudioIndex !== null) {
      startAudioAt(activeAudioIndex, next);
    }
  }, [isSpeaking, activeAudioIndex, startAudioAt]);

  const cycleReciteMode = useCallback(() => {
    const hasSkt = sectionsRef.current.some((s) => Boolean(s.sanskrit?.trim()));
    const order: ClassicReciteMode[] = hasSkt
      ? ['sanskrit', 'hindi', 'english', 'both']
      : ['hindi', 'english'];
    const currIdx = order.indexOf(reciteModeRef.current);
    const next = order[(currIdx + 1) % order.length];
    reciteModeRef.current = next;
    setReciteMode(next);
    if (isSpeaking && activeAudioIndex !== null) {
      startAudioAt(activeAudioIndex, speechRateRef.current);
    }
  }, [isSpeaking, activeAudioIndex, startAudioAt]);

  const cycleFontSize = useCallback(() => {
    setFontSizeScale((prev) => {
      if (prev === 1.0) return 1.15;
      if (prev === 1.15) return 0.9;
      return 1.0;
    });
  }, []);

  const handleToggleChapterBookmark = useCallback(() => {
    if (!validBookId) return;
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
    toggleBookmark(validBookId, currentChapter, 0, currentTabTitle);
  }, [validBookId, currentChapter, currentTabTitle, toggleBookmark]);

  const handleToggleSectionBookmark = useCallback(
    (item: ClassicSection, index: number) => {
      if (!validBookId) return;
      Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
      const numVal = parseInt(item.number, 10);
      const marker = Number.isFinite(numVal) && numVal > 0 ? numVal : index + 1;
      const title = `${chapterLabel} ${currentChapter} · § ${item.number}`;
      toggleBookmark(validBookId, currentChapter, marker, title);
    },
    [validBookId, chapterLabel, currentChapter, toggleBookmark]
  );

  // Load chapter index once
  useEffect(() => {
    if (!validBookId) return;
    let cancelled = false;
    fetchClassicBookChapters(validBookId)
      .then((res) => {
        if (!cancelled && Array.isArray(res.chapters)) {
          setChaptersIndex(res.chapters);
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [validBookId]);

  // Load current chapter content and prefetch next chapter in background
  useEffect(() => {
    if (!validBookId || !meta) return;
    let isCurrent = true;
    const seq = ++fetchSeqRef.current;
    const chNum = currentChapter;
    let prefetchTimer: ReturnType<typeof setTimeout> | null = null;

    fetchClassicBookChapter(validBookId, chNum)
      .then((data) => {
        if (!isCurrent || fetchSeqRef.current !== seq || currentChapterRef.current !== chNum) return;
        setChapterData(data);
        setErrorMsg(null);
        initialScrollRestoredRef.current = false;

        const saved = useLibraryStore.getState().getBookProgress(validBookId);
        const hasResume = saved.chapterNum === chNum && (saved.progressPercent || 0) > 0;
        const maxCh = Math.max(1, data.total_chapters || meta.totalChapters);
        const pct = hasResume
          ? saved.progressPercent
          : Math.min(100, Math.max(5, Math.round((data.chapter / maxCh) * 100)));

        updateProgress({
          id: validBookId,
          title: meta.title,
          chapterName: data.title,
          chapterNum: data.chapter,
          lastReadPage: Math.max(1, saved.lastReadPage || 1),
          totalPages: maxCh,
          progressPercent: pct,
          lastOpenedTime: Date.now(),
        });

        if (chNum < maxCh) {
          prefetchTimer = setTimeout(() => {
            if (isCurrent && fetchSeqRef.current === seq) {
              fetchClassicBookChapter(validBookId, chNum + 1).catch(() => {});
            }
          }, 600);
        }
      })
      .catch((err: any) => {
        if (isCurrent && fetchSeqRef.current === seq) {
          setErrorMsg(err?.message || 'Could not load chapter. Please check your connection.');
        }
      })
      .finally(() => {
        if (isCurrent && fetchSeqRef.current === seq) {
          setLoading(false);
        }
      });

    return () => {
      isCurrent = false;
      if (prefetchTimer) clearTimeout(prefetchTimer);
    };
  }, [validBookId, meta, currentChapter, reloadTick, updateProgress]);

  // Progressively fetch and cache missing Hindi translations for current chapter
  useEffect(() => {
    if (!validBookId || !chapterData || chapterData.chapter !== currentChapter) return;
    const list = chapterData.sections;
    if (!Array.isArray(list) || list.length === 0) return;

    const chNum = chapterData.chapter;
    const missing: { index: number; text: string }[] = [];
    for (let idx = 0; idx < list.length; idx++) {
      const sec = list[idx];
      const hiVal = (sec.hindi || sec.translations?.hindi || '').trim();
      const hasHi = Boolean(hiVal && /[\u0900-\u097F]/.test(hiVal));
      const eng = (sec.translations?.english || sec.text || '').trim();
      const reqKey = `${validBookId}:${chNum}:${reloadTick}:${idx}`;
      if (!hasHi && eng && !requestedTranslationsRef.current.has(reqKey)) {
        missing.push({ index: idx, text: eng });
        requestedTranslationsRef.current.add(reqKey);
        if (missing.length >= 45) break;
      }
    }

    if (missing.length === 0) return;

    let cancelled = false;
    const loadMissing = async () => {
      await Promise.resolve();
      if (cancelled) return;
      setIsFetchingTranslations(true);
      try {
        const transMap = await fetchClassicBookTranslations(validBookId, chNum, missing);
        if (cancelled) {
          for (const item of missing) {
            requestedTranslationsRef.current.delete(`${validBookId}:${chNum}:${reloadTick}:${item.index}`);
          }
          return;
        }
        if (currentChapterRef.current !== chNum) return;
        for (const item of missing) {
          if (!transMap[item.index]?.hindi) {
            requestedTranslationsRef.current.delete(`${validBookId}:${chNum}:${reloadTick}:${item.index}`);
          }
        }
        if (Object.keys(transMap).length > 0) {
          setChapterData((prev) => {
            if (!prev || prev.chapter !== chNum) return prev;
            const { sections: merged, updatedCount } = applyTranslationMapToSections(
              prev.sections,
              transMap
            );
            if (updatedCount === 0) return prev;
            return { ...prev, sections: merged };
          });
        }
      } catch {
        for (const item of missing) {
          requestedTranslationsRef.current.delete(`${validBookId}:${chNum}:${reloadTick}:${item.index}`);
        }
      } finally {
        if (!cancelled) {
          setIsFetchingTranslations(false);
        }
      }
    };
    loadMissing();

    return () => {
      cancelled = true;
    };
  }, [validBookId, currentChapter, chapterData, reloadTick]);

  // Resume pending continuous audio across chapters
  useEffect(() => {
    const pending = pendingReciteChapterRef.current;
    if (!pending || pending.chapter !== currentChapter || loading || sections.length === 0) return;
    pendingReciteChapterRef.current = null;
    const targetIdx = Math.min(Math.max(0, pending.index), sections.length - 1);
    sectionsRef.current = sections;
    startAudioAt(targetIdx);
  }, [currentChapter, loading, sections, startAudioAt]);

  // Restore scroll position once loaded
  useEffect(() => {
    if (loading || sections.length === 0 || initialScrollRestoredRef.current) return;
    initialScrollRestoredRef.current = true;
    const saved = validBookId ? useLibraryStore.getState().getBookProgress(validBookId) : null;
    const targetY = saved?.chapterNum === currentChapter ? saved?.lastReadScrollY || 0 : 0;
    if (targetY > 0) {
      if (scrollRestoreTimerRef.current) clearTimeout(scrollRestoreTimerRef.current);
      scrollRestoreTimerRef.current = setTimeout(() => {
        scrollRestoreTimerRef.current = null;
        listRef.current?.scrollToOffset({ offset: targetY, animated: false });
      }, 220);
    }
  }, [loading, sections.length, validBookId, currentChapter]);

  const handleChapterChange = useCallback(
    (chNum: number) => {
      if (chNum === currentChapter || chNum < 1 || chNum > totalChapters) return;
      commitProgress();
      pendingProgressRef.current = null;
      if (isSpeakingRef.current || activeAudioIndexRef.current !== null || isAudioPlayerVisible) {
        stopAudio();
      }
      if (!pendingReciteChapterRef.current || pendingReciteChapterRef.current.chapter !== chNum) {
        setIsAudioPlayerVisible(false);
      }
      initialScrollRestoredRef.current = false;
      setScrollProgress(0);
      lastProgressUiRef.current = -1;
      setLoading(true);
      setErrorMsg(null);
      setChapterData(null);
      setCurrentChapter(chNum);
      if (validBookId) {
        setLastRead(validBookId, chNum, 0, Math.min(100, Math.max(5, Math.round((chNum / totalChapters) * 100))));
      }
      listRef.current?.scrollToOffset({ offset: 0, animated: false });

      if (chapterScrollRef.current) {
        const approxTabW = 128;
        chapterScrollRef.current.scrollTo({ x: Math.max(0, (chNum - 1) * approxTabW - 80), animated: true });
      }
    },
    [currentChapter, totalChapters, commitProgress, isAudioPlayerVisible, stopAudio, validBookId, setLastRead]
  );

  const handleScroll = useCallback((event: any) => {
    const scrollY = event.nativeEvent.contentOffset.y;
    const contentH = event.nativeEvent.contentSize.height;
    const layoutH = event.nativeEvent.layoutMeasurement.height;
    const scrollableHeight = contentH - layoutH;
    const progressVal = scrollableHeight > 0 ? (scrollY / scrollableHeight) * 100 : 0;
    const clampedProgress = Math.min(Math.max(progressVal, 0), 100);
    const rounded = Math.round(clampedProgress);

    if (rounded === 0 || rounded === 100 || Math.abs(rounded - lastProgressUiRef.current) >= 2) {
      lastProgressUiRef.current = rounded;
      setScrollProgress(clampedProgress);
    }

    pendingProgressRef.current = { scrollY, clampedProgress, contentH, layoutH };
  }, []);

  // Unmount cleanup
  useEffect(() => {
    return () => {
      if (openTimerRef.current) clearTimeout(openTimerRef.current);
      if (scrollRestoreTimerRef.current) clearTimeout(scrollRestoreTimerRef.current);
      if (audioAdvanceTimerRef.current) clearTimeout(audioAdvanceTimerRef.current);
      commitProgress();
      speechSessionRef.current += 1;
      gitaSpeechService.stop().catch(() => {});
    };
  }, [commitProgress]);

  // Blur cleanup
  useFocusEffect(
    useCallback(() => {
      return () => {
        if (openTimerRef.current) {
          clearTimeout(openTimerRef.current);
          openTimerRef.current = null;
        }
        setShowChapterIndex(false);
        setShowBookmarksMenu(false);
        setIsAudioPlayerVisible(false);
        stopAudio();
        commitProgress();
        if (typeof (navigation as any)?.setOptions === 'function') {
          (navigation as any).setOptions({ gestureEnabled: true });
        }
      };
    }, [navigation, stopAudio, commitProgress])
  );

  useEffect(() => {
    if (typeof (navigation as any)?.setOptions === 'function') {
      (navigation as any).setOptions({
        gestureEnabled: !showChapterIndex && !showBookmarksMenu,
      });
    }
  }, [navigation, showChapterIndex, showBookmarksMenu]);

  // 3D Cover Opening Animation (identical to Mahabharata / Gita / Ramayan)
  const floatingY = useSharedValue(0);
  const openProgress = useSharedValue(0);

  useEffect(() => {
    if (isOpened || isOpening || !isFocused) {
      if (isOpening) {
        cancelAnimation(floatingY);
        floatingY.value = withTiming(0, { duration: 300 });
        openProgress.value = withTiming(1, {
          duration: 1500,
          easing: Easing.bezier(0.25, 1, 0.5, 1),
        });
      } else {
        cancelAnimation(floatingY);
      }
      return;
    }

    const startFloating = () => {
      floatingY.value = withRepeat(
        withSequence(
          withTiming(-12, { duration: 2000, easing: Easing.inOut(Easing.sin) }),
          withTiming(0, { duration: 2000, easing: Easing.inOut(Easing.sin) })
        ),
        -1,
        true
      );
    };

    if (AppState.currentState === 'active') {
      startFloating();
    }

    const subscription = AppState.addEventListener('change', (nextAppState) => {
      if (nextAppState === 'active') {
        startFloating();
      } else {
        commitProgress();
        cancelAnimation(floatingY);
      }
    });

    return () => {
      subscription.remove();
      cancelAnimation(floatingY);
    };
  }, [isOpened, isOpening, isFocused, floatingY, openProgress, commitProgress]);

  useEffect(() => {
    StatusBar.setBarStyle(nightMode && isOpened ? 'light-content' : 'dark-content');
  }, [nightMode, isOpened]);

  const handleOpenBook = () => {
    if (isOpened || isOpening || openTimerRef.current) return;
    setIsOpening(true);
    openTimerRef.current = setTimeout(() => {
      openTimerRef.current = null;
      setIsOpened(true);
    }, 1200);
  };

  const navigateExit = useCallback(() => {
    if (openTimerRef.current) {
      clearTimeout(openTimerRef.current);
      openTimerRef.current = null;
    }
    commitProgress();
    stopAudio();
    if (router.canGoBack()) {
      router.back();
    } else {
      router.replace('/library' as any);
    }
  }, [router, commitProgress, stopAudio]);

  const handleHeaderBack = useCallback(() => {
    if (showBookmarksMenu) {
      setShowBookmarksMenu(false);
      return;
    }
    if (showChapterIndex) {
      setShowChapterIndex(false);
      return;
    }
    navigateExit();
  }, [showBookmarksMenu, showChapterIndex, navigateExit]);

  useEffect(() => {
    const onBackPress = () => {
      if (showBookmarksMenu) {
        setShowBookmarksMenu(false);
        return true;
      }
      if (showChapterIndex) {
        setShowChapterIndex(false);
        return true;
      }
      navigateExit();
      return true;
    };
    const sub = BackHandler.addEventListener('hardwareBackPress', onBackPress);
    return () => sub.remove();
  }, [showBookmarksMenu, showChapterIndex, navigateExit]);

  const bookAnimatedStyle = useAnimatedStyle(() => {
    const rotateY = interpolate(openProgress.value, [0, 1], [0, -110]);
    const translateX = interpolate(openProgress.value, [0, 1], [0, -screenWidth * 0.6]);
    const scale = interpolate(openProgress.value, [0, 0.5, 1], [1, 1.15, 1.4]);
    const opacity = interpolate(openProgress.value, [0, 0.7, 1], [1, 1, 0]);
    return {
      opacity,
      transform: [
        { perspective: 1200 },
        { translateY: floatingY.value },
        { translateX },
        { scale },
        { rotateY: `${rotateY}deg` },
      ],
    };
  });

  const renderSectionItem = useCallback(
    ({ item, index }: { item: ClassicSection; index: number }) => {
      const numVal = parseInt(item.number, 10);
      const marker = Number.isFinite(numVal) && numVal > 0 ? numVal : index + 1;
      const isSectionBookmarked = bookmarks.some(
        (b) => b.chapter === currentChapter && b.scrollY === marker
      );
      return (
        <ClassicSectionCard
          item={item}
          index={index}
          isLast={index === sections.length - 1}
          chapterNum={currentChapter}
          nightMode={nightMode}
          fontSizeScale={fontSizeScale}
          isBookmarked={isSectionBookmarked}
          isAudioActive={activeAudioIndex === index && isSpeaking}
          isHindi={isHindi}
          isTranslating={isFetchingTranslations}
          onTogglePlay={handleTogglePlaySection}
          onToggleBookmark={handleToggleSectionBookmark}
        />
      );
    },
    [
      bookmarks,
      currentChapter,
      sections.length,
      nightMode,
      fontSizeScale,
      activeAudioIndex,
      isSpeaking,
      isHindi,
      isFetchingTranslations,
      handleTogglePlaySection,
      handleToggleSectionBookmark,
    ]
  );

  if (!validBookId || !meta) {
    return (
      <View style={[styles.root, styles.centerFallback, { paddingTop: insets.top }]}>
        <Ionicons name="book-outline" size={44} color="#743B27" />
        <Text style={styles.fallbackTitle}>Sacred Text Not Found</Text>
        <TouchableOpacity style={styles.fallbackBtn} onPress={() => router.back()}>
          <Text style={styles.fallbackBtnText}>Return to Library</Text>
        </TouchableOpacity>
      </View>
    );
  }

  return (
    <View style={[styles.root, nightMode && styles.rootNight]}>
      {!isOpened ? (
        <LinearGradient
          colors={['#FF8D57', '#EA9B76', '#FFEEE5', '#FFEEE5']}
          locations={[0, 0.0913, 0.25, 1]}
          style={styles.contentContainer}
        >
          {/* Opening Header */}
          <View style={[styles.header, { position: 'absolute', top: insets.top + 10, left: 0, right: 0 }]}>
            <TouchableOpacity style={styles.backBtnCover} onPress={handleHeaderBack}>
              <Ionicons name="chevron-back" size={24} color="#5C250A" />
            </TouchableOpacity>
          </View>

          <Animated.View style={bookAnimatedStyle}>
            <Pressable onPress={handleOpenBook}>
              <Image
                source={coverImage}
                style={{
                  width: Math.min(screenWidth * 0.82, 420),
                  height: Math.min(screenHeight * 0.54, 520),
                }}
                contentFit="contain"
                cachePolicy="memory-disk"
              />
            </Pressable>
          </Animated.View>

          <View style={styles.instructionBadge}>
            <Ionicons name="sparkles" size={16} color="#B85D19" style={{ marginRight: 6 }} />
            <Text style={styles.instructionText}>
              {isHindi ? 'स्वाध्याय आरंभ करने हेतु स्पर्श करें ✨' : 'Tap to start journey'}
            </Text>
          </View>
        </LinearGradient>
      ) : (
        <View
          style={{
            flex: 1,
            backgroundColor: nightMode ? '#140E0C' : '#F6EBDD',
          }}
        >
          {/* ── Top Header and Navigation ── */}
          <View
            style={[
              styles.navHeaderContainer,
              { paddingTop: insets.top + 4 },
              nightMode && styles.navHeaderContainerNight,
            ]}
          >
            <View style={styles.headerRow}>
              <TouchableOpacity
                style={[styles.compactBackBtn, nightMode && styles.compactBackBtnNight]}
                onPress={handleHeaderBack}
                hitSlop={{ top: 12, bottom: 12, left: 12, right: 12 }}
              >
                <Ionicons name="chevron-back" size={22} color={nightMode ? '#E8D5C4' : '#743B27'} />
              </TouchableOpacity>

              <TouchableOpacity
                style={styles.titleColumn}
                activeOpacity={0.8}
                onPress={() => setShowChapterIndex(true)}
              >
                <Text
                  style={[styles.mainScriptureTitle, nightMode && styles.mainScriptureTitleNight]}
                  numberOfLines={1}
                  ellipsizeMode="tail"
                >
                  {isHindi ? meta.titleHi : meta.title}
                </Text>
                <Text
                  style={[styles.subChapterSubtitle, nightMode && styles.subChapterSubtitleNight]}
                  numberOfLines={1}
                  ellipsizeMode="tail"
                >
                  {`${isHindi ? 'अध्याय' : chapterLabel} ${currentChapter} · ${currentTabTitle}`}
                </Text>
              </TouchableOpacity>

              <View style={styles.headerRightActions}>
                <TouchableOpacity
                  style={[
                    styles.headerIconBtn,
                    nightMode && styles.headerIconBtnNight,
                    (isSpeaking || isAudioPlayerVisible) &&
                      (nightMode ? styles.headerIconBtnActiveNight : styles.headerIconBtnActive),
                  ]}
                  onPress={() => {
                    if (isSpeaking) {
                      stopAudio();
                    } else if (isAudioPlayerVisible) {
                      setIsAudioPlayerVisible(false);
                    } else {
                      setIsAudioPlayerVisible(true);
                      startAudioAt(activeAudioIndex ?? 0);
                    }
                  }}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                  accessibilityLabel={isHindi ? 'पाठ सुनें' : 'Listen to reading'}
                >
                  <Ionicons
                    name={isSpeaking ? 'volume-high' : 'volume-medium-outline'}
                    size={20}
                    color={isSpeaking ? '#FF9933' : nightMode ? '#E8D5C4' : '#743B27'}
                  />
                </TouchableOpacity>

                <TouchableOpacity
                  style={[styles.headerIconBtn, nightMode && styles.headerIconBtnNight]}
                  onPress={() => setShowChapterIndex(true)}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                  accessibilityLabel="Index"
                >
                  <Ionicons name="list-outline" size={20} color={nightMode ? '#E8D5C4' : '#743B27'} />
                </TouchableOpacity>

                <TouchableOpacity
                  style={[styles.headerIconBtn, nightMode && styles.headerIconBtnNight]}
                  onPress={handleToggleChapterBookmark}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                  accessibilityLabel="Bookmark chapter"
                >
                  <Ionicons
                    name={isChapterBookmarked ? 'bookmark' : 'bookmark-outline'}
                    size={20}
                    color={isChapterBookmarked ? '#C6A16B' : nightMode ? '#E8D5C4' : '#743B27'}
                  />
                </TouchableOpacity>
              </View>
            </View>

            {/* Horizontally Scrollable Chapter Selector */}
            <ScrollView
              ref={chapterScrollRef}
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={styles.chapterSelectorRow}
            >
              {chapterTabs.map((tab) => {
                const isActive = currentChapter === tab.chapter;
                return (
                  <TouchableOpacity
                    key={tab.chapter}
                    style={[
                      styles.chapterPill,
                      isActive && styles.chapterPillActive,
                      nightMode && styles.chapterPillNight,
                      isActive && nightMode && styles.chapterPillActiveNight,
                    ]}
                    onPress={() => handleChapterChange(tab.chapter)}
                    activeOpacity={0.85}
                  >
                    <Text
                      style={[
                        styles.chapterPillNumber,
                        isActive && styles.chapterPillNumberActive,
                        nightMode && styles.chapterPillNumberNight,
                        isActive && nightMode && styles.chapterPillNumberActiveNight,
                      ]}
                    >
                      {isHindi ? convertToHindiNumerals(tab.chapter) : tab.chapter}
                    </Text>
                    <Text
                      numberOfLines={1}
                      style={[
                        styles.chapterPillText,
                        isActive && styles.chapterPillTextActive,
                        nightMode && styles.chapterPillTextNight,
                        isActive && nightMode && styles.chapterPillTextActiveNight,
                      ]}
                    >
                      {tab.title}
                    </Text>
                  </TouchableOpacity>
                );
              })}
            </ScrollView>
          </View>

          {/* ── Main Scrollable Reading Area ── */}
          <View style={styles.storyCanvas}>
            {loading ? (
              <View style={styles.loadingContainer}>
                <ActivityIndicator size="large" color="#C6A16B" style={{ marginBottom: 14 }} />
                <Text style={[styles.loadingText, nightMode && styles.loadingTextNight]}>
                  {isHindi
                    ? 'पवित्र अध्याय प्रस्तुत हो रहा है... ✨'
                    : `Opening ${chapterLabel} ${currentChapter}... ✨`}
                </Text>
              </View>
            ) : errorMsg ? (
              <View style={styles.loadingContainer}>
                <Ionicons
                  name="cloud-offline-outline"
                  size={40}
                  color={nightMode ? '#C6A16B' : '#743B27'}
                  style={{ marginBottom: 12 }}
                />
                <Text style={[styles.loadingText, nightMode && styles.loadingTextNight]}>{errorMsg}</Text>
                <TouchableOpacity
                  style={styles.retryBtn}
                  onPress={() => {
                    setLoading(true);
                    setErrorMsg(null);
                    setReloadTick((t) => t + 1);
                  }}
                  activeOpacity={0.85}
                >
                  <Text style={styles.retryBtnText}>{isHindi ? 'पुनः प्रयास करें' : 'Retry'}</Text>
                </TouchableOpacity>
              </View>
            ) : (
              <FlatList
                ref={listRef}
                data={sections}
                keyExtractor={(item, idx) => `${currentChapter}-${item.number}-${idx}`}
                renderItem={renderSectionItem}
                showsVerticalScrollIndicator={false}
                keyboardShouldPersistTaps="handled"
                initialNumToRender={8}
                maxToRenderPerBatch={8}
                windowSize={7}
                removeClippedSubviews={Platform.OS === 'android'}
                onScroll={handleScroll}
                onScrollEndDrag={commitProgress}
                onMomentumScrollEnd={commitProgress}
                scrollEventThrottle={100}
                onScrollToIndexFailed={() => {}}
                contentContainerStyle={[
                  styles.scrollContent,
                  {
                    paddingHorizontal: isCompact ? 12 : 18,
                    paddingTop: 16,
                    paddingBottom: insets.bottom + 90,
                    maxWidth: 740,
                    width: '100%',
                    alignSelf: 'center',
                  },
                ]}
                ListHeaderComponent={
                  <View style={styles.chapterIntroBanner}>
                    <View style={styles.introOrnamentRow}>
                      <View style={[styles.introLine, nightMode && styles.introLineNight]} />
                      <Text style={[styles.introOmText, nightMode && styles.introOmTextNight]}>ॐ</Text>
                      <View style={[styles.introLine, nightMode && styles.introLineNight]} />
                    </View>
                    <Text style={[styles.introChapterNumber, nightMode && styles.introChapterNumberNight]}>
                      {isHindi ? `अथ अध्याय ${convertToHindiNumerals(currentChapter)}` : `${chapterLabel} ${currentChapter} of ${totalChapters}`}
                    </Text>
                    <Text style={[styles.introChapterTitle, nightMode && styles.introChapterTitleNight]}>
                      {currentTabTitle}
                    </Text>
                    <Text style={[styles.introSubtitle, nightMode && styles.introSubtitleNight]}>
                      {meta.author} • {sections.length} {isHindi ? 'अनुभाग' : 'sections'}
                    </Text>
                  </View>
                }
                ListFooterComponent={
                  <View style={styles.chapterFooterNav}>
                    {currentChapter > 1 ? (
                      <TouchableOpacity
                        style={[styles.footerNavButton, nightMode && styles.footerNavButtonNight]}
                        onPress={() => handleChapterChange(currentChapter - 1)}
                        activeOpacity={0.85}
                      >
                        <Ionicons name="arrow-back" size={16} color={nightMode ? '#C6A16B' : '#743B27'} />
                        <Text style={[styles.footerNavText, nightMode && styles.footerNavTextNight]}>
                          {isHindi ? 'पिछला अध्याय' : `Previous ${chapterLabel}`}
                        </Text>
                      </TouchableOpacity>
                    ) : (
                      <View style={{ width: 120 }} />
                    )}

                    {currentChapter < totalChapters ? (
                      <TouchableOpacity
                        style={[styles.footerNavButton, nightMode && styles.footerNavButtonNight]}
                        onPress={() => handleChapterChange(currentChapter + 1)}
                        activeOpacity={0.85}
                      >
                        <Text style={[styles.footerNavText, nightMode && styles.footerNavTextNight]}>
                          {isHindi ? 'अगला अध्याय' : `Next ${chapterLabel}`}
                        </Text>
                        <Ionicons name="arrow-forward" size={16} color={nightMode ? '#C6A16B' : '#743B27'} />
                      </TouchableOpacity>
                    ) : (
                      <View style={{ width: 120 }} />
                    )}
                  </View>
                }
              />
            )}
          </View>

          {/* ── Floating Sacred Audio Recitation Bar ── */}
          {isAudioPlayerVisible && (
            <View
              style={[
                styles.floatingAudioBar,
                { bottom: insets.bottom + 65 },
                nightMode && styles.floatingAudioBarNight,
              ]}
            >
              <View style={styles.audioBarLeft}>
                <View style={[styles.audioPulseDot, isSpeaking && styles.audioPulseDotActive]}>
                  <Ionicons name={isSpeaking ? 'volume-high' : 'volume-mute'} size={14} color="#FFFFFF" />
                </View>
                <View style={styles.audioBarTextCol}>
                  <Text numberOfLines={1} style={[styles.audioBarTitle, nightMode && styles.audioBarTitleNight]}>
                    {sections.length > 0
                      ? `§ ${sections[activeAudioIndex ?? 0]?.number || (activeAudioIndex ?? 0) + 1} · ${(activeAudioIndex ?? 0) + 1}/${sections.length}`
                      : isHindi
                      ? 'पाठ तैयार है'
                      : 'Ready'}
                  </Text>
                  <Text numberOfLines={1} style={[styles.audioBarModeLabel, nightMode && styles.audioBarModeLabelNight]}>
                    {`${
                      reciteMode === 'sanskrit' && chapterHasSanskrit
                        ? 'Sanskrit'
                        : reciteMode === 'both' && chapterHasSanskrit
                        ? 'Skt + Meaning'
                        : reciteMode === 'hindi'
                        ? 'हिन्दी'
                        : 'English'
                    } · ${speechRate === 0.85 ? '0.8x' : speechRate === 1.0 ? '1.0x' : '1.2x'}`}
                  </Text>
                </View>
              </View>

              <View style={styles.audioBarControls}>
                <TouchableOpacity
                  style={styles.audioControlBtn}
                  disabled={!activeAudioIndex || activeAudioIndex <= 0}
                  onPress={() =>
                    activeAudioIndex !== null && activeAudioIndex > 0 && startAudioAt(activeAudioIndex - 1)
                  }
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                >
                  <Ionicons
                    name="play-skip-back"
                    size={16}
                    color={!activeAudioIndex || activeAudioIndex <= 0 ? '#D0C2AF' : nightMode ? '#E8D5C4' : '#743B27'}
                  />
                </TouchableOpacity>

                <TouchableOpacity
                  style={[styles.audioPlayPauseBtn, nightMode && styles.audioPlayPauseBtnNight]}
                  onPress={togglePlayPauseAudio}
                  activeOpacity={0.8}
                >
                  <Ionicons name={isSpeaking ? 'pause' : 'play'} size={18} color="#FFFFFF" />
                </TouchableOpacity>

                <TouchableOpacity
                  style={styles.audioControlBtn}
                  disabled={
                    sections.length === 0 ||
                    ((activeAudioIndex ?? 0) >= sections.length - 1 && currentChapter >= totalChapters)
                  }
                  onPress={() => {
                    if (sections.length === 0) return;
                    const curIdx = activeAudioIndex ?? 0;
                    if (curIdx < sections.length - 1) {
                      startAudioAt(curIdx + 1);
                    } else if (currentChapter < totalChapters) {
                      const nextCh = currentChapter + 1;
                      pendingReciteChapterRef.current = { chapter: nextCh, index: 0 };
                      handleChapterChange(nextCh);
                    }
                  }}
                  hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
                >
                  <Ionicons
                    name="play-skip-forward"
                    size={16}
                    color={
                      sections.length === 0 ||
                      ((activeAudioIndex ?? 0) >= sections.length - 1 && currentChapter >= totalChapters)
                        ? '#D0C2AF'
                        : nightMode
                        ? '#E8D5C4'
                        : '#743B27'
                    }
                  />
                </TouchableOpacity>
              </View>

              <View style={styles.audioBarRightActions}>
                <TouchableOpacity
                  style={[styles.audioPillBtn, nightMode && styles.audioPillBtnNight]}
                  onPress={cycleReciteMode}
                  hitSlop={{ top: 6, bottom: 6, left: 6, right: 6 }}
                >
                  <Text style={[styles.audioPillText, nightMode && styles.audioPillTextNight]}>
                    {reciteMode === 'sanskrit' && chapterHasSanskrit
                      ? 'Skt'
                      : reciteMode === 'both' && chapterHasSanskrit
                      ? 'Both'
                      : reciteMode === 'hindi'
                      ? 'हिन्दी'
                      : 'Eng'}
                  </Text>
                </TouchableOpacity>

                <TouchableOpacity
                  style={[
                    styles.audioPillBtn,
                    nightMode && styles.audioPillBtnNight,
                    continuousPlay && styles.audioPillBtnActive,
                  ]}
                  onPress={() => setContinuousPlay((v) => !v)}
                  hitSlop={{ top: 6, bottom: 6, left: 6, right: 6 }}
                >
                  <Text style={[styles.audioPillText, nightMode && styles.audioPillTextNight]}>
                    {continuousPlay ? 'Auto' : '1x'}
                  </Text>
                </TouchableOpacity>

                <TouchableOpacity
                  style={[styles.audioPillBtn, nightMode && styles.audioPillBtnNight]}
                  onPress={cycleSpeechRate}
                  hitSlop={{ top: 6, bottom: 6, left: 6, right: 6 }}
                >
                  <Text style={[styles.audioPillText, nightMode && styles.audioPillTextNight]}>
                    {speechRate === 0.85 ? '0.8x' : speechRate === 1.0 ? '1.0x' : '1.2x'}
                  </Text>
                </TouchableOpacity>

                <TouchableOpacity
                  style={styles.audioCloseBtn}
                  onPress={() => {
                    stopAudio();
                    setIsAudioPlayerVisible(false);
                  }}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                >
                  <Ionicons name="close" size={17} color={nightMode ? '#B5A496' : '#8A7568'} />
                </TouchableOpacity>
              </View>
            </View>
          )}

          {/* ── Slim, Organized Bottom Reading Toolbar ── */}
          <View
            style={[
              styles.bottomToolbar,
              { paddingBottom: insets.bottom + 8 },
              nightMode && styles.bottomToolbarNight,
            ]}
          >
            <View style={styles.progressLineTrack}>
              <View
                style={[
                  styles.progressLineFill,
                  { width: `${scrollProgress}%` },
                  nightMode && styles.progressLineFillNight,
                ]}
              />
            </View>

            <View style={styles.toolbarContent}>
              <TouchableOpacity
                style={[
                  styles.toolbarBtn,
                  currentChapter <= 1 && styles.toolbarBtnDisabled,
                  nightMode && styles.toolbarBtnNight,
                ]}
                disabled={currentChapter <= 1}
                onPress={() => handleChapterChange(currentChapter - 1)}
              >
                <Ionicons
                  name="chevron-back"
                  size={18}
                  color={currentChapter <= 1 ? '#C4B49A' : nightMode ? '#E8D5C4' : '#743B27'}
                />
              </TouchableOpacity>

              <TouchableOpacity style={styles.progressCenterBadge} onPress={() => setShowChapterIndex(true)}>
                <Text style={[styles.progressNumberText, nightMode && styles.progressNumberTextNight]}>
                  {isHindi
                    ? `अध्याय ${convertToHindiNumerals(currentChapter)} / ${convertToHindiNumerals(totalChapters)}`
                    : `${chapterLabel} ${currentChapter} / ${totalChapters}`}
                </Text>
                <Text style={[styles.progressPercentSub, nightMode && styles.progressPercentSubNight]}>
                  {isHindi ? `${Math.round(scrollProgress)}% पूर्ण` : `${Math.round(scrollProgress)}% read`}
                </Text>
              </TouchableOpacity>

              <TouchableOpacity
                style={[
                  styles.toolbarBtn,
                  currentChapter >= totalChapters && styles.toolbarBtnDisabled,
                  nightMode && styles.toolbarBtnNight,
                ]}
                disabled={currentChapter >= totalChapters}
                onPress={() => handleChapterChange(currentChapter + 1)}
              >
                <Ionicons
                  name="chevron-forward"
                  size={18}
                  color={currentChapter >= totalChapters ? '#C4B49A' : nightMode ? '#E8D5C4' : '#743B27'}
                />
              </TouchableOpacity>

              <View style={styles.toolbarDivider} />

              <TouchableOpacity
                style={[styles.toolbarBtn, nightMode && styles.toolbarBtnNight]}
                onPress={cycleFontSize}
                hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
              >
                <Ionicons name="text-outline" size={17} color={nightMode ? '#C6A16B' : '#743B27'} />
                <Text style={[styles.fontSizeLabel, nightMode && styles.fontSizeLabelNight]}>
                  {fontSizeScale === 1.15 ? 'L' : fontSizeScale === 0.9 ? 'S' : 'M'}
                </Text>
              </TouchableOpacity>

              <TouchableOpacity
                style={[styles.toolbarBtn, nightMode && styles.toolbarBtnNight]}
                onPress={() => setNightMode((v) => !v)}
                hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
              >
                <Ionicons
                  name={nightMode ? 'sunny' : 'moon-outline'}
                  size={18}
                  color={nightMode ? '#FFDBB5' : '#743B27'}
                />
              </TouchableOpacity>

              <TouchableOpacity
                style={[
                  styles.toolbarBtn,
                  nightMode && styles.toolbarBtnNight,
                  (isSpeaking || isAudioPlayerVisible) &&
                    (nightMode ? styles.toolbarBtnActiveNight : styles.toolbarBtnActive),
                ]}
                onPress={() => {
                  if (isSpeaking) {
                    stopAudio();
                  } else if (isAudioPlayerVisible) {
                    setIsAudioPlayerVisible(false);
                  } else {
                    setIsAudioPlayerVisible(true);
                    startAudioAt(activeAudioIndex ?? 0);
                  }
                }}
                hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
              >
                <Ionicons
                  name={isSpeaking ? 'volume-high' : 'volume-medium-outline'}
                  size={18}
                  color={isSpeaking ? '#FF9933' : nightMode ? '#E8D5C4' : '#743B27'}
                />
              </TouchableOpacity>

              <TouchableOpacity
                style={[styles.toolbarBtn, nightMode && styles.toolbarBtnNight]}
                onPress={() => setShowBookmarksMenu(true)}
                hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
              >
                <Ionicons name="bookmarks-outline" size={18} color={nightMode ? '#E8D5C4' : '#743B27'} />
              </TouchableOpacity>
            </View>
          </View>
        </View>
      )}

      {/* ── Chapter Index In-Tree Sheet (avoids iOS Modal dismiss freeze) ── */}
      {showChapterIndex && (
        <View style={styles.modalOverlay}>
          <Pressable style={StyleSheet.absoluteFill} onPress={() => setShowChapterIndex(false)} />
          <View style={[styles.modalContent, nightMode && styles.modalContentNight]}>
            <View style={styles.modalHeader}>
              <View style={{ flex: 1, marginRight: 10 }}>
                <Text style={[styles.modalTitle, nightMode && styles.modalTitleNight]}>
                  {isHindi ? 'अध्याय सूची (अनुक्रमणिका)' : `${meta.title} · Index`}
                </Text>
                <Text style={[styles.modalSubtitle, nightMode && styles.modalSubtitleNight]}>
                  {isHindi
                    ? `${meta.titleHi} के ${convertToHindiNumerals(totalChapters)} अध्याय`
                    : `${totalChapters} ${chapterLabel}s · ${meta.subtitle}`}
                </Text>
              </View>
              <TouchableOpacity onPress={() => setShowChapterIndex(false)} style={styles.closeModalBtn}>
                <Ionicons name="close" size={22} color={nightMode ? '#E8D5C4' : '#743B27'} />
              </TouchableOpacity>
            </View>

            <ScrollView style={styles.modalScroll} showsVerticalScrollIndicator={false}>
              {chapterTabs.map((item) => {
                const isCurrent = item.chapter === currentChapter;
                return (
                  <TouchableOpacity
                    key={item.chapter}
                    style={[
                      styles.chapterIndexItem,
                      isCurrent && styles.chapterIndexItemActive,
                      nightMode && styles.chapterIndexItemNight,
                      isCurrent && nightMode && styles.chapterIndexItemActiveNight,
                    ]}
                    onPress={() => {
                      setShowChapterIndex(false);
                      handleChapterChange(item.chapter);
                    }}
                  >
                    <View style={[styles.chapterNumberCircle, isCurrent && styles.chapterNumberCircleActive]}>
                      <Text
                        style={[
                          styles.chapterNumberCircleText,
                          isCurrent && styles.chapterNumberCircleTextActive,
                        ]}
                      >
                        {isHindi ? convertToHindiNumerals(item.chapter) : item.chapter}
                      </Text>
                    </View>
                    <View style={styles.chapterIndexMeta}>
                      <Text style={[styles.chapterIndexNameHi, nightMode && styles.chapterIndexNameHiNight]}>
                        {item.title}
                      </Text>
                      <Text style={[styles.chapterIndexNameEn, nightMode && styles.chapterIndexNameEnNight]}>
                        {chapterLabel} {item.chapter}
                        {item.section_count > 0 ? ` • ${item.section_count} sections` : ''}
                      </Text>
                    </View>
                    <Ionicons
                      name="chevron-forward"
                      size={18}
                      color={isCurrent ? '#C6A16B' : nightMode ? '#665749' : '#C2B4A3'}
                    />
                  </TouchableOpacity>
                );
              })}
            </ScrollView>
          </View>
        </View>
      )}

      {/* ── Saved Bookmarks In-Tree Sheet ── */}
      {showBookmarksMenu && (
        <View style={styles.modalOverlay}>
          <Pressable style={StyleSheet.absoluteFill} onPress={() => setShowBookmarksMenu(false)} />
          <View style={[styles.modalContent, nightMode && styles.modalContentNight]}>
            <View style={styles.modalHeader}>
              <View>
                <Text style={[styles.modalTitle, nightMode && styles.modalTitleNight]}>
                  {isHindi ? 'सहेजे गए संदर्भ' : 'Saved Bookmarks'}
                </Text>
                <Text style={[styles.modalSubtitle, nightMode && styles.modalSubtitleNight]}>
                  {isHindi
                    ? 'स्वाध्याय के लिए सुरक्षित किए गए अध्याय'
                    : 'Saved chapters and sections'}
                </Text>
              </View>
              <TouchableOpacity onPress={() => setShowBookmarksMenu(false)} style={styles.closeModalBtn}>
                <Ionicons name="close" size={22} color={nightMode ? '#E8D5C4' : '#743B27'} />
              </TouchableOpacity>
            </View>

            <ScrollView style={styles.modalScroll} showsVerticalScrollIndicator={false}>
              {bookmarks.length === 0 ? (
                <View style={styles.emptyBookmarksWrapper}>
                  <Ionicons name="bookmark-outline" size={44} color="#C6A16B" style={{ opacity: 0.6 }} />
                  <Text style={[styles.emptyBookmarks, nightMode && styles.emptyBookmarksNight]}>
                    {isHindi ? 'अभी तक कोई संदर्भ सहेजा नहीं गया है।' : 'No bookmarks saved yet.'}
                  </Text>
                  <Text style={[styles.emptyBookmarksSub, nightMode && styles.emptyBookmarksSubNight]}>
                    {isHindi
                      ? 'किसी भी अनुभाग के पास दिए गए चिह्न पर स्पर्श करके सहेजें।'
                      : 'Tap the bookmark icon on any section or chapter to save it here.'}
                  </Text>
                </View>
              ) : (
                bookmarks.map((bm, idx) => (
                  <TouchableOpacity
                    key={`${bm.chapter}-${bm.scrollY}-${idx}`}
                    style={[styles.bookmarkItem, nightMode && styles.bookmarkItemNight]}
                    onPress={() => {
                      setShowBookmarksMenu(false);
                      handleChapterChange(bm.chapter);
                    }}
                  >
                    <View style={styles.bookmarkItemLeft}>
                      <Ionicons name="bookmark" size={20} color="#C6A16B" />
                      <View style={{ marginLeft: 12, flex: 1 }}>
                        <Text
                          style={[styles.bookmarkItemTitle, nightMode && styles.bookmarkItemTitleNight]}
                          numberOfLines={1}
                        >
                          {bm.title || `${chapterLabel} ${bm.chapter}`}
                        </Text>
                        <Text style={[styles.bookmarkItemSub, nightMode && styles.bookmarkItemSubNight]}>
                          {`${chapterLabel} ${bm.chapter}`}
                        </Text>
                      </View>
                    </View>
                    <Ionicons name="chevron-forward" size={18} color="#C6A16B" />
                  </TouchableOpacity>
                ))
              )}
            </ScrollView>
          </View>
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  root: {
    flex: 1,
    backgroundColor: '#F6EBDD',
  },
  rootNight: {
    backgroundColor: '#140E0C',
  },
  centerFallback: {
    alignItems: 'center',
    justifyContent: 'center',
    padding: 28,
    gap: 14,
  },
  fallbackTitle: {
    fontSize: 18,
    fontWeight: '700',
    color: '#743B27',
  },
  fallbackBtn: {
    backgroundColor: '#743B27',
    paddingHorizontal: 20,
    paddingVertical: 11,
    borderRadius: 16,
  },
  fallbackBtnText: {
    color: '#FFF8F0',
    fontWeight: '700',
  },

  /* 3D Cover Screen */
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 20,
    zIndex: 10,
  },
  backBtnCover: {
    width: 40,
    height: 40,
    borderRadius: 20,
    backgroundColor: 'rgba(255, 255, 255, 0.28)',
    justifyContent: 'center',
    alignItems: 'center',
  },
  contentContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    paddingBottom: 60,
  },
  instructionBadge: {
    position: 'absolute',
    bottom: 50,
    alignSelf: 'center',
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: 'rgba(38, 20, 10, 0.85)',
    paddingHorizontal: 18,
    paddingVertical: 9,
    borderRadius: 24,
    borderWidth: 1,
    borderColor: 'rgba(198, 161, 107, 0.4)',
  },
  instructionText: {
    color: '#EBD7B6',
    fontSize: 13.5,
    fontWeight: '600',
    letterSpacing: 0.3,
  },

  /* Navigation Header */
  navHeaderContainer: {
    backgroundColor: '#F6EBDD',
    borderBottomWidth: 1,
    borderBottomColor: '#E3D4BC',
    zIndex: 20,
  },
  navHeaderContainerNight: {
    backgroundColor: '#1A1210',
    borderBottomColor: 'rgba(227, 212, 188, 0.15)',
  },
  headerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 16,
    paddingBottom: 8,
  },
  compactBackBtn: {
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: 'rgba(116, 59, 39, 0.08)',
    justifyContent: 'center',
    alignItems: 'center',
  },
  compactBackBtnNight: {
    backgroundColor: 'rgba(255, 255, 255, 0.08)',
  },
  titleColumn: {
    alignItems: 'center',
    flex: 1,
    minWidth: 0,
    marginHorizontal: 6,
  },
  mainScriptureTitle: {
    fontSize: 17,
    fontWeight: '700',
    color: '#743B27',
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
    letterSpacing: 0.2,
  },
  mainScriptureTitleNight: {
    color: '#F4ECE0',
  },
  subChapterSubtitle: {
    fontSize: 12,
    fontWeight: '500',
    color: '#796858',
    marginTop: 2,
  },
  subChapterSubtitleNight: {
    color: '#C6A16B',
  },
  headerRightActions: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  headerIconBtn: {
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: 'rgba(116, 59, 39, 0.08)',
    justifyContent: 'center',
    alignItems: 'center',
    marginLeft: 8,
  },
  headerIconBtnNight: {
    backgroundColor: 'rgba(255, 255, 255, 0.08)',
  },
  headerIconBtnActive: {
    backgroundColor: 'rgba(232, 154, 60, 0.2)',
  },
  headerIconBtnActiveNight: {
    backgroundColor: 'rgba(255, 165, 52, 0.25)',
  },

  /* Horizontal Chapter Selector */
  chapterSelectorRow: {
    paddingHorizontal: 14,
    paddingVertical: 8,
    alignItems: 'center',
  },
  chapterPill: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 12,
    paddingVertical: 6,
    marginRight: 8,
    borderRadius: 20,
    backgroundColor: '#FFFCF6',
    borderWidth: 1,
    borderColor: '#E3D4BC',
    maxWidth: 210,
  },
  chapterPillActive: {
    backgroundColor: 'rgba(198, 161, 107, 0.22)',
    borderColor: '#743B27',
  },
  chapterPillNight: {
    backgroundColor: '#261D19',
    borderColor: 'rgba(227, 212, 188, 0.15)',
  },
  chapterPillActiveNight: {
    backgroundColor: 'rgba(198, 161, 107, 0.3)',
    borderColor: '#C6A16B',
  },
  chapterPillNumber: {
    fontSize: 11,
    fontWeight: '700',
    color: '#796858',
    marginRight: 5,
  },
  chapterPillNumberActive: {
    color: '#743B27',
  },
  chapterPillNumberNight: {
    color: '#A8927F',
  },
  chapterPillNumberActiveNight: {
    color: '#F4ECE0',
  },
  chapterPillText: {
    fontSize: 13,
    fontWeight: '600',
    color: '#796858',
    flexShrink: 1,
  },
  chapterPillTextActive: {
    color: '#743B27',
    fontWeight: '700',
  },
  chapterPillTextNight: {
    color: '#A8927F',
  },
  chapterPillTextActiveNight: {
    color: '#F4ECE0',
    fontWeight: '700',
  },

  /* Scrollable Reading Content */
  storyCanvas: {
    flex: 1,
    backgroundColor: 'transparent',
  },
  scrollContent: {
    paddingHorizontal: 18,
    paddingTop: 16,
  },
  chapterIntroBanner: {
    alignItems: 'center',
    paddingVertical: 18,
    marginBottom: 10,
  },
  introOrnamentRow: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 8,
  },
  introLine: {
    width: 36,
    height: 1,
    backgroundColor: '#C6A16B',
    opacity: 0.6,
  },
  introLineNight: {
    backgroundColor: 'rgba(198, 161, 107, 0.3)',
  },
  introOmText: {
    fontSize: 22,
    fontWeight: '700',
    color: '#743B27',
    marginHorizontal: 12,
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
  },
  introOmTextNight: {
    color: '#C6A16B',
  },
  introChapterNumber: {
    fontSize: 14,
    fontWeight: '700',
    color: '#C6A16B',
    letterSpacing: 0.6,
    marginBottom: 4,
  },
  introChapterNumberNight: {
    color: '#C6A16B',
  },
  introChapterTitle: {
    fontSize: 19,
    fontWeight: '700',
    color: '#743B27',
    textAlign: 'center',
    marginBottom: 6,
    paddingHorizontal: 8,
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
  },
  introChapterTitleNight: {
    color: '#F4ECE0',
  },
  introSubtitle: {
    fontSize: 12.5,
    fontWeight: '500',
    color: '#796858',
    textAlign: 'center',
  },
  introSubtitleNight: {
    color: '#A8927F',
  },

  /* Section Card (matches VerseCard) */
  cardContainer: {
    marginBottom: 20,
    backgroundColor: '#FFFCF6',
    borderRadius: 20,
    padding: 20,
    borderWidth: 1,
    borderColor: '#E3D4BC',
    shadowColor: '#5A4136',
    shadowOpacity: 0.05,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 3 },
    elevation: 2,
  },
  cardContainerNight: {
    backgroundColor: '#1C1512',
    borderColor: 'rgba(198, 161, 107, 0.2)',
    shadowColor: '#000',
    shadowOpacity: 0.3,
  },
  cardContainerPlaying: {
    borderColor: '#E89A3C',
    borderWidth: 1.5,
    backgroundColor: '#FFFBF2',
    shadowColor: '#E89A3C',
    shadowOpacity: 0.25,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 3 },
    elevation: 4,
  },
  cardContainerPlayingNight: {
    borderColor: '#FFA534',
    borderWidth: 1.5,
    backgroundColor: '#261B14',
    shadowColor: '#FFA534',
    shadowOpacity: 0.35,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 3 },
    elevation: 4,
  },
  cardHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 14,
  },
  refBadge: {
    backgroundColor: 'rgba(198, 161, 107, 0.15)',
    paddingHorizontal: 10,
    paddingVertical: 3,
    borderRadius: 8,
    borderWidth: 0.5,
    borderColor: 'rgba(198, 161, 107, 0.35)',
  },
  refText: {
    fontSize: 12,
    fontWeight: '700',
    color: '#743B27',
    letterSpacing: 0.4,
  },
  refTextNight: {
    color: '#E6D3B8',
  },
  cardHeaderRight: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
  },
  listenPillBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 16,
    backgroundColor: 'rgba(116, 59, 39, 0.08)',
    borderWidth: 1,
    borderColor: 'rgba(116, 59, 39, 0.18)',
  },
  listenPillBtnNight: {
    backgroundColor: 'rgba(232, 213, 196, 0.1)',
    borderColor: 'rgba(232, 213, 196, 0.22)',
  },
  listenPillBtnActive: {
    backgroundColor: 'rgba(232, 154, 60, 0.16)',
    borderColor: 'rgba(255, 153, 51, 0.45)',
  },
  listenPillBtnActiveNight: {
    backgroundColor: 'rgba(255, 165, 52, 0.22)',
    borderColor: 'rgba(255, 153, 51, 0.5)',
  },
  listenPillText: {
    fontSize: 12,
    fontWeight: '600',
    color: '#743B27',
  },
  listenPillTextNight: {
    color: '#E8D5C4',
  },
  listenPillTextActive: {
    color: '#FF9933',
  },
  cardBookmarkBtn: {
    padding: 6,
    borderRadius: 8,
  },
  speakerBadgeWrapper: {
    alignSelf: 'flex-start',
    marginBottom: 10,
    paddingHorizontal: 10,
    paddingVertical: 3,
    backgroundColor: 'rgba(116, 59, 39, 0.06)',
    borderRadius: 6,
  },
  speakerText: {
    fontSize: 13,
    fontWeight: '700',
    color: '#743B27',
    letterSpacing: 0.4,
  },
  speakerTextNight: {
    color: '#C6A16B',
  },
  sanskritVerse: {
    color: '#3B2316',
    fontWeight: '600',
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
    textAlign: 'center',
    letterSpacing: 0.3,
    marginBottom: 4,
  },
  sanskritVerseNight: {
    color: '#F5EAD8',
  },
  translationCard: {
    marginTop: 14,
    backgroundColor: '#F9F4EB',
    borderRadius: 12,
    borderWidth: 1,
    borderColor: '#E8DEC9',
    overflow: 'hidden',
  },
  translationCardNight: {
    backgroundColor: '#261D19',
    borderColor: '#3A2C25',
  },
  tabBar: {
    flexDirection: 'row',
    alignItems: 'center',
    borderBottomWidth: 1,
    borderBottomColor: '#E8DEC9',
    paddingHorizontal: 10,
    paddingVertical: 6,
    gap: 8,
  },
  tabBarNight: {
    borderBottomColor: '#3A2C25',
  },
  tabButton: {
    paddingHorizontal: 12,
    paddingVertical: 5,
    borderRadius: 8,
  },
  tabButtonActive: {
    backgroundColor: '#743B27',
  },
  tabButtonActiveNight: {
    backgroundColor: '#C6A16B',
  },
  tabText: {
    fontSize: 12,
    fontWeight: '700',
    color: '#7A614E',
  },
  tabTextNight: {
    color: '#BBA896',
  },
  tabTextActive: {
    color: '#FFFDF8',
  },
  tabTextActiveNight: {
    color: '#1A1310',
  },
  collapseBtn: {
    marginLeft: 'auto',
    padding: 4,
  },
  translationBody: {
    padding: 14,
  },
  translationPendingText: {
    fontSize: 12.5,
    fontStyle: 'italic',
    color: '#8C6E58',
  },
  translationPendingTextNight: {
    color: '#B8A390',
  },
  passageText: {
    color: '#3B2316',
    fontWeight: '400',
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
  },
  passageTextNight: {
    color: '#EFE4D4',
  },
  verseNumberRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 14,
  },
  decorativeDash: {
    width: 24,
    height: 1,
    backgroundColor: '#C6A16B',
    opacity: 0.6,
  },
  decorativeDashNight: {
    backgroundColor: 'rgba(198, 161, 107, 0.3)',
  },
  verseEndingBadge: {
    fontSize: 12,
    fontWeight: '700',
    color: '#C6A16B',
    marginHorizontal: 10,
  },
  verseEndingBadgeNight: {
    color: '#D8B885',
  },
  dividerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 20,
    paddingHorizontal: 28,
  },
  dividerHairline: {
    flex: 1,
    height: 1,
    backgroundColor: '#E3D4BC',
  },
  dividerHairlineNight: {
    backgroundColor: 'rgba(227, 212, 188, 0.14)',
  },
  mandalaDot: {
    width: 6,
    height: 6,
    borderRadius: 3,
    backgroundColor: '#C6A16B',
    marginHorizontal: 10,
    opacity: 0.7,
  },
  mandalaDotNight: {
    backgroundColor: '#C6A16B',
    opacity: 0.45,
  },

  /* Loading & Error */
  loadingContainer: {
    paddingVertical: 120,
    paddingHorizontal: 24,
    alignItems: 'center',
    justifyContent: 'center',
  },
  loadingText: {
    fontSize: 15,
    fontWeight: '600',
    color: '#743B27',
    textAlign: 'center',
  },
  loadingTextNight: {
    color: '#C6A16B',
  },
  retryBtn: {
    marginTop: 14,
    backgroundColor: '#743B27',
    paddingHorizontal: 20,
    paddingVertical: 10,
    borderRadius: 18,
  },
  retryBtnText: {
    color: '#FFF8F0',
    fontWeight: '700',
    fontSize: 13.5,
  },

  /* Chapter Footer Navigation */
  chapterFooterNav: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: 10,
    marginBottom: 20,
  },
  footerNavButton: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 10,
    paddingHorizontal: 16,
    borderRadius: 20,
    backgroundColor: '#FFFCF6',
    borderWidth: 1,
    borderColor: '#E3D4BC',
  },
  footerNavButtonNight: {
    backgroundColor: '#261D19',
    borderColor: 'rgba(227, 212, 188, 0.15)',
  },
  footerNavText: {
    fontSize: 13,
    fontWeight: '700',
    color: '#743B27',
    marginHorizontal: 6,
  },
  footerNavTextNight: {
    color: '#C6A16B',
  },

  /* Slim Bottom Reading Toolbar */
  bottomToolbar: {
    position: 'absolute',
    bottom: 0,
    left: 0,
    right: 0,
    backgroundColor: 'rgba(246, 235, 221, 0.96)',
    borderTopWidth: 1,
    borderTopColor: '#E3D4BC',
    zIndex: 30,
  },
  bottomToolbarNight: {
    backgroundColor: 'rgba(20, 14, 12, 0.96)',
    borderTopColor: 'rgba(227, 212, 188, 0.12)',
  },
  progressLineTrack: {
    height: 3,
    backgroundColor: 'rgba(116, 59, 39, 0.1)',
    width: '100%',
  },
  progressLineFill: {
    height: '100%',
    backgroundColor: '#C6A16B',
  },
  progressLineFillNight: {
    backgroundColor: '#C6A16B',
  },
  toolbarContent: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 18,
    paddingTop: 8,
  },
  toolbarBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: 'rgba(116, 59, 39, 0.06)',
  },
  toolbarBtnNight: {
    backgroundColor: 'rgba(255, 255, 255, 0.08)',
  },
  toolbarBtnActive: {
    backgroundColor: 'rgba(232, 154, 60, 0.2)',
  },
  toolbarBtnActiveNight: {
    backgroundColor: 'rgba(255, 165, 52, 0.25)',
  },
  toolbarBtnDisabled: {
    opacity: 0.35,
  },
  progressCenterBadge: {
    alignItems: 'center',
    paddingHorizontal: 10,
  },
  progressNumberText: {
    fontSize: 12.5,
    fontWeight: '700',
    color: '#743B27',
  },
  progressNumberTextNight: {
    color: '#F4ECE0',
  },
  progressPercentSub: {
    fontSize: 10.5,
    fontWeight: '500',
    color: '#796858',
    marginTop: 1,
  },
  progressPercentSubNight: {
    color: '#C6A16B',
  },
  toolbarDivider: {
    width: 1,
    height: 20,
    backgroundColor: '#E3D4BC',
    marginHorizontal: 4,
  },
  fontSizeLabel: {
    fontSize: 10,
    fontWeight: '800',
    color: '#743B27',
    marginLeft: 2,
  },
  fontSizeLabelNight: {
    color: '#C6A16B',
  },

  /* In-Tree Sheets */
  modalOverlay: {
    ...StyleSheet.absoluteFillObject,
    zIndex: 900,
    elevation: 900,
    backgroundColor: 'rgba(0, 0, 0, 0.55)',
    justifyContent: 'flex-end',
  },
  modalContent: {
    backgroundColor: '#F6EBDD',
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    height: '75%',
    padding: 20,
  },
  modalContentNight: {
    backgroundColor: '#1E1613',
  },
  modalHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingBottom: 16,
    borderBottomWidth: 1,
    borderBottomColor: '#E3D4BC',
    marginBottom: 14,
  },
  closeModalBtn: {
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: 'rgba(116, 59, 39, 0.08)',
    justifyContent: 'center',
    alignItems: 'center',
  },
  modalTitle: {
    fontSize: 18,
    fontWeight: '700',
    color: '#743B27',
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
  },
  modalTitleNight: {
    color: '#F4ECE0',
  },
  modalSubtitle: {
    fontSize: 12,
    color: '#796858',
    marginTop: 2,
  },
  modalSubtitleNight: {
    color: '#C6A16B',
  },
  modalScroll: {
    flex: 1,
  },
  chapterIndexItem: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 14,
    paddingHorizontal: 12,
    backgroundColor: '#FFFCF6',
    borderRadius: 14,
    marginBottom: 10,
    borderWidth: 1,
    borderColor: '#E3D4BC',
  },
  chapterIndexItemActive: {
    backgroundColor: 'rgba(198, 161, 107, 0.18)',
    borderColor: '#743B27',
  },
  chapterIndexItemNight: {
    backgroundColor: '#261D19',
    borderColor: 'rgba(227, 212, 188, 0.12)',
  },
  chapterIndexItemActiveNight: {
    backgroundColor: 'rgba(198, 161, 107, 0.25)',
    borderColor: '#C6A16B',
  },
  chapterNumberCircle: {
    width: 32,
    height: 32,
    borderRadius: 16,
    backgroundColor: 'rgba(116, 59, 39, 0.08)',
    justifyContent: 'center',
    alignItems: 'center',
    marginRight: 12,
  },
  chapterNumberCircleActive: {
    backgroundColor: '#743B27',
  },
  chapterNumberCircleText: {
    fontSize: 13,
    fontWeight: '700',
    color: '#743B27',
  },
  chapterNumberCircleTextActive: {
    color: '#FFFFFF',
  },
  chapterIndexMeta: {
    flex: 1,
  },
  chapterIndexNameHi: {
    fontSize: 15,
    fontWeight: '700',
    color: '#743B27',
    marginBottom: 2,
  },
  chapterIndexNameHiNight: {
    color: '#F4ECE0',
  },
  chapterIndexNameEn: {
    fontSize: 12,
    color: '#796858',
  },
  chapterIndexNameEnNight: {
    color: '#A8927F',
  },
  emptyBookmarksWrapper: {
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 60,
  },
  emptyBookmarks: {
    fontSize: 16,
    fontWeight: '700',
    color: '#743B27',
    marginTop: 14,
  },
  emptyBookmarksNight: {
    color: '#F4ECE0',
  },
  emptyBookmarksSub: {
    fontSize: 13,
    color: '#796858',
    textAlign: 'center',
    marginTop: 6,
    paddingHorizontal: 24,
  },
  emptyBookmarksSubNight: {
    color: '#A8927F',
  },
  bookmarkItem: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingVertical: 14,
    paddingHorizontal: 14,
    backgroundColor: '#FFFCF6',
    borderRadius: 14,
    marginBottom: 10,
    borderWidth: 1,
    borderColor: '#E3D4BC',
  },
  bookmarkItemNight: {
    backgroundColor: '#261D19',
    borderColor: 'rgba(227, 212, 188, 0.12)',
  },
  bookmarkItemLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    flex: 1,
  },
  bookmarkItemTitle: {
    fontSize: 15,
    fontWeight: '700',
    color: '#743B27',
  },
  bookmarkItemTitleNight: {
    color: '#F4ECE0',
  },
  bookmarkItemSub: {
    fontSize: 12,
    color: '#796858',
    marginTop: 2,
  },
  bookmarkItemSubNight: {
    color: '#C6A16B',
  },

  /* Floating Audio Bar */
  floatingAudioBar: {
    position: 'absolute',
    left: 14,
    right: 14,
    backgroundColor: 'rgba(255, 252, 246, 0.96)',
    borderRadius: 18,
    paddingVertical: 10,
    paddingHorizontal: 14,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    borderWidth: 1.5,
    borderColor: '#E89A3C',
    shadowColor: '#743B27',
    shadowOpacity: 0.18,
    shadowRadius: 16,
    shadowOffset: { width: 0, height: 6 },
    elevation: 8,
    zIndex: 99,
  },
  floatingAudioBarNight: {
    backgroundColor: 'rgba(32, 24, 20, 0.96)',
    borderColor: '#FFA534',
    shadowColor: '#000',
    shadowOpacity: 0.4,
  },
  audioBarLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    flex: 1,
    marginRight: 6,
  },
  audioPulseDot: {
    width: 28,
    height: 28,
    borderRadius: 14,
    backgroundColor: '#8A7568',
    justifyContent: 'center',
    alignItems: 'center',
    marginRight: 8,
  },
  audioPulseDotActive: {
    backgroundColor: '#E89A3C',
  },
  audioBarTextCol: {
    flex: 1,
  },
  audioBarTitle: {
    fontSize: 13,
    fontWeight: '700',
    color: '#743B27',
  },
  audioBarTitleNight: {
    color: '#FFDBB5',
  },
  audioBarModeLabel: {
    fontSize: 11,
    color: '#8A7568',
    marginTop: 1,
  },
  audioBarModeLabelNight: {
    color: '#A8927F',
  },
  audioBarControls: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    marginRight: 8,
  },
  audioControlBtn: {
    padding: 6,
    minWidth: 32,
    minHeight: 32,
    alignItems: 'center',
    justifyContent: 'center',
  },
  audioPlayPauseBtn: {
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: '#E89A3C',
    justifyContent: 'center',
    alignItems: 'center',
    shadowColor: '#E89A3C',
    shadowOpacity: 0.3,
    shadowRadius: 6,
    shadowOffset: { width: 0, height: 2 },
    elevation: 3,
  },
  audioPlayPauseBtnNight: {
    backgroundColor: '#FFA534',
  },
  audioBarRightActions: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
  },
  audioPillBtn: {
    paddingHorizontal: 7,
    paddingVertical: 4,
    borderRadius: 8,
    backgroundColor: '#F3E8D7',
    borderWidth: 0.5,
    borderColor: '#E2D2BD',
  },
  audioPillBtnNight: {
    backgroundColor: '#352720',
    borderColor: 'rgba(198, 161, 107, 0.3)',
  },
  audioPillBtnActive: {
    borderColor: '#E89A3C',
    backgroundColor: 'rgba(232, 154, 60, 0.2)',
  },
  audioPillText: {
    fontSize: 11,
    fontWeight: '700',
    color: '#743B27',
  },
  audioPillTextNight: {
    color: '#FFD9B3',
  },
  audioCloseBtn: {
    padding: 5,
    marginLeft: 2,
  },
});
