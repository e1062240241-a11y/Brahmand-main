import React, { useEffect, useState, useRef, useCallback } from 'react';
import {
  View,
  StyleSheet,
  Text,
  TouchableOpacity,
  StatusBar,
  Pressable,
  ScrollView,
  Image,
  AppState,
  Platform,
  BackHandler,
  useWindowDimensions,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useRouter, useNavigation, useFocusEffect } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { LinearGradient } from 'expo-linear-gradient';
import Animated, {
  useSharedValue,
  useAnimatedStyle,
  withTiming,
  withRepeat,
  withSequence,
  Easing,
  interpolate,
  cancelAnimation,
} from 'react-native-reanimated';
import VerseCard from '../../src/components/VerseCard';
import { useLibraryStore } from '../../src/store/libraryStore';
import {
  loadMahabharataBook,
  prefetchMahabharataChapters,
  cleanupMahabharataChapters,
  fetchMahabharataTranslations,
  applyTranslationMapToVerses,
} from '../../src/services/mahabharata-service';
import { resolveVerseTranslations } from '../../src/services/bhagavad-geeta-service';
import { useLanguageStore } from '../../src/utils/i18n';
import { gitaSpeechService, SpeechLanguage } from '../../src/services/gita-speech-service';

// 3D Mahabharata book cover asset
const mahabharata3DImage = { uri: 'https://brahmandfeed23.b-cdn.net/assets/tab-bar/books/Mahabharat.webp' };

const BOOK_ID = 'mahabharata';
const TOTAL_CHAPTERS = 18;

const getVerseTextForSpeech = (
  verse: any,
  mode: 'sanskrit' | 'hindi' | 'english' | 'both'
): { text: string; secondaryText?: string; langType: SpeechLanguage } => {
  const rawText = verse?.text || '';
  const speakerMatch = rawText.match(/^([^\n]+उवाच[^\n]*)\n+/);
  const speakerHeading = speakerMatch ? speakerMatch[1].trim() : '';
  const rawShloka = speakerMatch ? rawText.replace(speakerMatch[0], '').trim() : rawText;
  const cleanSanskrit = rawShloka.replace(/\s*।।\s*\d+(?:\.\d+)?\s*।।\s*$/, '').trim();

  const { hindi, english } = resolveVerseTranslations(verse?.translations);

  if (mode === 'sanskrit') {
    return {
      text: (speakerHeading ? `${speakerHeading}। ` : '') + cleanSanskrit,
      langType: 'sanskrit',
    };
  } else if (mode === 'hindi') {
    return {
      text: hindi || cleanSanskrit,
      langType: hindi ? 'hindi' : 'sanskrit',
    };
  } else if (mode === 'english') {
    return {
      text: english || cleanSanskrit,
      langType: english ? 'english' : 'sanskrit',
    };
  } else {
    return {
      text: (speakerHeading ? `${speakerHeading}। ` : '') + cleanSanskrit,
      secondaryText: hindi ? `भावार्थ: ${hindi}` : (english ? `Meaning: ${english}` : undefined),
      langType: 'sanskrit',
    };
  }
};

const MAHABHARATA_PARVAS_META = [
  { num: 1, nameHi: 'आदि पर्व', nameEn: 'Adi Parva', subtitle: 'The Book of the Beginning' },
  { num: 2, nameHi: 'सभा पर्व', nameEn: 'Sabha Parva', subtitle: 'The Book of the Assembly Hall' },
  { num: 3, nameHi: 'वन पर्व', nameEn: 'Vana Parva', subtitle: 'The Book of the Forest' },
  { num: 4, nameHi: 'विराट पर्व', nameEn: 'Virata Parva', subtitle: 'The Book of Virata' },
  { num: 5, nameHi: 'उद्योग पर्व', nameEn: 'Udyoga Parva', subtitle: 'The Book of the Effort' },
  { num: 6, nameHi: 'भीष्म पर्व', nameEn: 'Bhishma Parva', subtitle: 'The Book of Bhishma' },
  { num: 7, nameHi: 'द्रोण पर्व', nameEn: 'Drona Parva', subtitle: 'The Book of Drona' },
  { num: 8, nameHi: 'कर्ण पर्व', nameEn: 'Karna Parva', subtitle: 'The Book of Karna' },
  { num: 9, nameHi: 'शल्य पर्व', nameEn: 'Shalya Parva', subtitle: 'The Book of Shalya' },
  { num: 10, nameHi: 'सौप्तिक पर्व', nameEn: 'Sauptika Parva', subtitle: 'The Book of the Sleeping Warriors' },
  { num: 11, nameHi: 'स्त्री पर्व', nameEn: 'Stri Parva', subtitle: 'The Book of the Women' },
  { num: 12, nameHi: 'शांति पर्व', nameEn: 'Shanti Parva', subtitle: 'The Book of Peace' },
  { num: 13, nameHi: 'अनुशासन पर्व', nameEn: 'Anushasana Parva', subtitle: 'The Book of Instructions' },
  { num: 14, nameHi: 'आश्वमेधिक पर्व', nameEn: 'Ashvamedhika Parva', subtitle: 'The Book of the Horse Sacrifice' },
  { num: 15, nameHi: 'आश्रमवासिक पर्व', nameEn: 'Ashramavasika Parva', subtitle: 'The Book of the Hermitage' },
  { num: 16, nameHi: 'मौसल पर्व', nameEn: 'Mausala Parva', subtitle: 'The Book of the Clubs' },
  { num: 17, nameHi: 'महाप्रस्थानिक पर्व', nameEn: 'Mahaprasthanika Parva', subtitle: 'The Book of the Great Journey' },
  { num: 18, nameHi: 'स्वर्गारोहण पर्व', nameEn: 'Svargarohana Parva', subtitle: 'The Book of the Ascent to Heaven' },
];

const PARVA_NAMES = MAHABHARATA_PARVAS_META.map(m => m.nameHi);

export default function MahabharataPage() {
  const insets = useSafeAreaInsets();
  const { width: screenWidth, height: screenHeight } = useWindowDimensions();
  const isCompact = screenWidth < 360;
  const router = useRouter();
  const navigation = useNavigation();
  const [isOpened, setIsOpened] = useState(false);
  const scrollViewRef = useRef<ScrollView>(null);
  const chapterScrollRef = useRef<ScrollView>(null);

  const language = useLanguageStore((state) => state.language);
  const isHindi = language === 'hi';

  const { updateProgress, getBookProgress, setLastRead, toggleBookmark } = useLibraryStore();

  const progress = getBookProgress(BOOK_ID);
  const { chapterNum: lastReadChapter, lastReadScrollY = 0, bookmarks = [] } = progress;

  const [currentChapter, setCurrentChapter] = useState(lastReadChapter || 1);
  const currentChapterRef = useRef(currentChapter);
  useEffect(() => {
    currentChapterRef.current = currentChapter;
  }, [currentChapter]);

  const [showBookmarksMenu, setShowBookmarksMenu] = useState(false);
  const [showChapterIndex, setShowChapterIndex] = useState(false);
  const [scrollProgress, setScrollProgress] = useState(0);
  const [nightMode, setNightMode] = useState(false);
  const [fontSizeScale, setFontSizeScale] = useState(1.0);

  const [loading, setLoading] = useState(true);
  const [verses, setVerses] = useState<any[]>([]);
  const [totalVerses, setTotalVerses] = useState(0);
  const initialScrollRestoredRef = useRef(false);
  const [visibleLimit, setVisibleLimit] = useState(12);

  const isChapterBookmarked = bookmarks.some(b => b.chapter === currentChapter);

  // Audio Recitation State
  const [activeRecitingIndex, setActiveRecitingIndex] = useState<number | null>(null);
  const [isReciting, setIsReciting] = useState(false);
  const [isAudioPlayerVisible, setIsAudioPlayerVisible] = useState(false);
  const [reciteMode, setReciteMode] = useState<'sanskrit' | 'hindi' | 'english' | 'both'>('sanskrit');
  const [reciteSpeed, setReciteSpeed] = useState<number>(0.85);
  const [continuousPlay] = useState<boolean>(false);

  const versePositionsRef = useRef<Record<number, number>>({});
  const activeRecitingIndexRef = useRef<number | null>(null);
  const isRecitingRef = useRef<boolean>(false);
  const reciteSessionRef = useRef<number>(0);
  const continuousPlayRef = useRef<boolean>(false);
  const reciteModeRef = useRef<'sanskrit' | 'hindi' | 'english' | 'both'>('sanskrit');
  const reciteSpeedRef = useRef<number>(0.85);
  const versesRef = useRef<any[]>([]);
  const fetchSeqRef = useRef(0);
  const pendingReciteChapterVerseRef = useRef<{ chapter: number; index: number } | null>(null);
  const startRecitingRef = useRef<(targetIndex: number, mode?: 'sanskrit' | 'hindi' | 'english' | 'both', speed?: number) => Promise<void>>(async () => {});

  useEffect(() => {
    activeRecitingIndexRef.current = activeRecitingIndex;
  }, [activeRecitingIndex]);

  useEffect(() => {
    isRecitingRef.current = isReciting;
  }, [isReciting]);

  useEffect(() => {
    continuousPlayRef.current = continuousPlay;
  }, [continuousPlay]);

  useEffect(() => {
    reciteModeRef.current = reciteMode;
  }, [reciteMode]);

  useEffect(() => {
    reciteSpeedRef.current = reciteSpeed;
  }, [reciteSpeed]);

  useEffect(() => {
    versesRef.current = verses;
  }, [verses]);

  const stopRecitation = useCallback(() => {
    reciteSessionRef.current += 1;
    isRecitingRef.current = false;
    setIsReciting(false);
    setActiveRecitingIndex(null);
    gitaSpeechService.stop().catch(() => {});
  }, []);

  const startRecitingVerse = useCallback(async (
    targetIndex: number,
    mode = reciteModeRef.current,
    speed = reciteSpeedRef.current
  ) => {
    const verseList = versesRef.current;
    if (!verseList || targetIndex < 0 || targetIndex >= verseList.length) {
      setIsReciting(false);
      setActiveRecitingIndex(null);
      return;
    }

    const verse = verseList[targetIndex];
    const { text, secondaryText, langType } = getVerseTextForSpeech(verse, mode);

    const sessionId = ++reciteSessionRef.current;
    reciteModeRef.current = mode;
    setReciteMode(mode);
    setActiveRecitingIndex(targetIndex);
    setIsReciting(true);
    setIsAudioPlayerVisible(true);
    setVisibleLimit((prev) => (targetIndex >= prev ? targetIndex + 6 : prev));

    // Auto-scroll to center the reciting verse (with post-render fallbacks when newly mounted)
    const scrollToVerse = () => {
      const posY = versePositionsRef.current[targetIndex];
      if (typeof posY === 'number' && scrollViewRef.current) {
        scrollViewRef.current.scrollTo({ y: Math.max(0, posY - 100), animated: true });
      }
    };
    scrollToVerse();
    setTimeout(scrollToVerse, 120);
    setTimeout(scrollToVerse, 350);

    // Omit chapter/verse so gitaSpeechService uses /tts with the Mahabharata shloka text instead of Gita audio cache
    await gitaSpeechService.speak({
      text,
      secondaryText,
      type: langType,
      rate: speed,
      voiceGender: 'female',
      onStart: () => {
        if (reciteSessionRef.current !== sessionId) return;
        setIsReciting(true);
      },
      onDone: () => {
        if (reciteSessionRef.current !== sessionId) return;
        if (!isRecitingRef.current) return;
        if (continuousPlayRef.current && targetIndex + 1 < versesRef.current.length) {
          setTimeout(() => {
            if (isRecitingRef.current && reciteSessionRef.current === sessionId) {
              startRecitingRef.current(targetIndex + 1, mode, speed);
            }
          }, 700);
        } else {
          setIsReciting(false);
        }
      },
      onStopped: () => {
        if (reciteSessionRef.current !== sessionId) return;
        setIsReciting(false);
      },
      onError: (err) => {
        if (reciteSessionRef.current !== sessionId) return;
        console.warn('Mahabharata recitation error:', err);
        setIsReciting(false);
      },
    });
  }, []);

  useEffect(() => {
    startRecitingRef.current = startRecitingVerse;
  }, [startRecitingVerse]);

  const togglePlayPauseAudio = useCallback(() => {
    if (isReciting) {
      reciteSessionRef.current += 1;
      isRecitingRef.current = false;
      setIsReciting(false);
      gitaSpeechService.stop().catch(() => {});
    } else {
      const idx = activeRecitingIndex ?? 0;
      startRecitingVerse(idx);
    }
  }, [isReciting, activeRecitingIndex, startRecitingVerse]);

  const cycleReciteSpeed = useCallback(() => {
    const prev = reciteSpeedRef.current;
    const next = prev === 0.85 ? 1.0 : prev === 1.0 ? 1.15 : 0.85;
    reciteSpeedRef.current = next;
    setReciteSpeed(next);
    if (isReciting && activeRecitingIndex !== null) {
      startRecitingVerse(activeRecitingIndex, reciteModeRef.current, next);
    }
  }, [isReciting, activeRecitingIndex, startRecitingVerse]);

  const cycleReciteMode = useCallback(() => {
    const activeVerse = activeRecitingIndex !== null ? versesRef.current[activeRecitingIndex] : versesRef.current[0];
    const { hindi, english } = resolveVerseTranslations(activeVerse?.translations);
    const modes: ('sanskrit' | 'hindi' | 'english' | 'both')[] = ['sanskrit'];
    if (hindi) modes.push('hindi');
    if (english) modes.push('english');
    if (hindi || english) modes.push('both');
    const nextIdx = (modes.indexOf(reciteModeRef.current) + 1) % modes.length;
    const next = modes[nextIdx] || 'sanskrit';
    reciteModeRef.current = next;
    setReciteMode(next);
    if (isReciting && activeRecitingIndex !== null) {
      startRecitingVerse(activeRecitingIndex, next, reciteSpeedRef.current);
    }
  }, [isReciting, activeRecitingIndex, startRecitingVerse]);

  const handleToggleBookmark = () => {
    const title = MAHABHARATA_PARVAS_META[currentChapter - 1]?.nameHi || `पर्व ${currentChapter}`;
    toggleBookmark(BOOK_ID, currentChapter, 0, title);
  };

  // Holds the latest progress values to commit on scroll end or unmount
  const pendingProgressRef = useRef<any>(null);
  const lastProgressUiRef = useRef<number>(-1);

  const handleScroll = (event: any) => {
    const scrollY = event.nativeEvent.contentOffset.y;
    const contentH = event.nativeEvent.contentSize.height;
    const layoutH = event.nativeEvent.layoutMeasurement.height;
    const scrollableHeight = contentH - layoutH;
    const progressVal = scrollableHeight > 0 ? (scrollY / scrollableHeight) * 100 : 0;
    const clampedProgress = Math.min(Math.max(progressVal, 0), 100);
    const rounded = Math.round(clampedProgress);

    if (
      rounded === 0 ||
      rounded === 100 ||
      Math.abs(rounded - lastProgressUiRef.current) >= 2
    ) {
      lastProgressUiRef.current = rounded;
      setScrollProgress(clampedProgress);
    }

    pendingProgressRef.current = {
      scrollY,
      clampedProgress,
      contentH,
      layoutH,
    };

    if (verses.length > 0 && scrollableHeight - scrollY < 1200) {
      setVisibleLimit(prev => Math.min(prev + 50, verses.length));
    }
  };

  const commitProgress = useCallback(() => {
    if (!pendingProgressRef.current) return;
    const { scrollY, clampedProgress, contentH, layoutH } = pendingProgressRef.current;
    const ch = currentChapterRef.current;

    setLastRead(BOOK_ID, ch, scrollY, clampedProgress);
    updateProgress({
      id: BOOK_ID,
      chapterName: PARVA_NAMES[ch - 1] || `पर्व ${ch}`,
      chapterNum: ch,
      lastReadPage: Math.max(1, Math.min(Math.ceil(contentH / (layoutH || 1)), Math.ceil((clampedProgress / 100) * Math.max(1, Math.ceil(contentH / (layoutH || 1)) - 1)) + 1)),
      totalPages: Math.max(1, Math.ceil(contentH / (layoutH || 1))),
      progressPercent: clampedProgress,
      lastOpenedTime: Date.now(),
    });
    pendingProgressRef.current = null;
  }, [setLastRead, updateProgress]);

  const currentMeta = MAHABHARATA_PARVAS_META[currentChapter - 1] || MAHABHARATA_PARVAS_META[0];

  const requestedTranslationsRef = useRef<{ book: number; indices: Set<number> }>({
    book: lastReadChapter || 1,
    indices: new Set(),
  });

  const handleChapterChange = (chNum: number) => {
    if (chNum === currentChapter) return;
    commitProgress();
    pendingProgressRef.current = null;
    if (isRecitingRef.current || activeRecitingIndexRef.current !== null || isAudioPlayerVisible) {
      stopRecitation();
    }
    if (!pendingReciteChapterVerseRef.current || pendingReciteChapterVerseRef.current.chapter !== chNum) {
      setIsAudioPlayerVisible(false);
    }
    versePositionsRef.current = {};
    requestedTranslationsRef.current = { book: chNum, indices: new Set() };
    initialScrollRestoredRef.current = false;
    setLoading(true);
    setVerses([]);
    setTotalVerses(0);
    setCurrentChapter(chNum);
    setLastRead(BOOK_ID, chNum, 0, 0);
    setVisibleLimit(15);
    setScrollProgress(0);
    scrollViewRef.current?.scrollTo({ y: 0, animated: false });

    // Scroll Parva selector tab into view smoothly
    if (chapterScrollRef.current) {
      const approxTabW = 120;
      chapterScrollRef.current.scrollTo({ x: Math.max(0, (chNum - 1) * approxTabW - 80), animated: true });
    }
  };

  // Cycle font sizes: Normal (1.0) -> Large (1.15) -> Compact (0.9)
  const cycleFontSize = () => {
    setFontSizeScale(prev => {
      if (prev === 1.0) return 1.15;
      if (prev === 1.15) return 0.9;
      return 1.0;
    });
  };

  // Fetch Parva data from CDN / Backend with stale-request guard and deferred prefetching
  useEffect(() => {
    let isCurrent = true;
    const seq = ++fetchSeqRef.current;
    const targetChapter = currentChapter;

    loadMahabharataBook(targetChapter)
      .then((loadedVerses) => {
        if (!isCurrent || fetchSeqRef.current !== seq || currentChapterRef.current !== targetChapter) return;
        if (loadedVerses) {
          setVerses(loadedVerses);
          setTotalVerses(loadedVerses.length);
          const progressNow = useLibraryStore.getState().getBookProgress(BOOK_ID);
          const isResuming = progressNow.chapterNum === targetChapter && (progressNow.lastReadScrollY || 0) > 0;
          const pct = isResuming ? (progressNow.progressPercent || 0) : 0;
          const initialLimit = isResuming
            ? Math.max(15, Math.ceil((pct / 100) * loadedVerses.length) + 12)
            : 15;
          setVisibleLimit(initialLimit);

          setTimeout(() => {
            if (!isCurrent || fetchSeqRef.current !== seq || currentChapterRef.current !== targetChapter) return;
            cleanupMahabharataChapters(targetChapter);
            if (targetChapter < TOTAL_CHAPTERS) {
              prefetchMahabharataChapters(targetChapter + 1);
            }
          }, 600);
        }
      })
      .catch((error) => {
        if (isCurrent && fetchSeqRef.current === seq) {
          console.error('Failed to fetch Mahabharata Parva:', error);
        }
      })
      .finally(() => {
        if (isCurrent && fetchSeqRef.current === seq) {
          setLoading(false);
        }
      });

    return () => {
      isCurrent = false;
    };
  }, [currentChapter]);

  useEffect(() => {
    const pending = pendingReciteChapterVerseRef.current;
    if (!pending || pending.chapter !== currentChapter || verses.length === 0) return;
    pendingReciteChapterVerseRef.current = null;
    const targetIdx = Math.min(Math.max(0, pending.index), verses.length - 1);
    versesRef.current = verses;
    startRecitingVerse(targetIdx);
  }, [currentChapter, verses, startRecitingVerse]);

  // Fetch Hindi & English translations progressively for visible shlokas
  useEffect(() => {
    if (loading || verses.length === 0) return;

    if (requestedTranslationsRef.current.book !== currentChapter) {
      requestedTranslationsRef.current = { book: currentChapter, indices: new Set() };
    }

    const windowEnd = Math.min(visibleLimit, verses.length);
    const missing: { index: number; text: string }[] = [];

    for (let i = 0; i < windowEnd; i++) {
      if (requestedTranslationsRef.current.indices.has(i)) continue;
      const v = verses[i];
      if (!v?.text) continue;
      const { hindi, english } = resolveVerseTranslations(v.translations);
      if (!hindi || !english) {
        missing.push({ index: i, text: v.text });
      }
    }

    if (missing.length === 0) return;

    // Prioritize the active visible region (up to 45 verses per pass)
    const targetBatch = missing.length > 45 ? missing.slice(-45) : missing;
    targetBatch.forEach((item) => requestedTranslationsRef.current.indices.add(item.index));

    let isCurrent = true;
    const chapterForEffect = currentChapter;

    const run = async () => {
      const CHUNK_SIZE = 15;
      for (let start = 0; start < targetBatch.length; start += CHUNK_SIZE) {
        if (!isCurrent || currentChapterRef.current !== chapterForEffect) return;
        const chunk = targetBatch.slice(start, start + CHUNK_SIZE);
        const resultMap = await fetchMahabharataTranslations(chapterForEffect, chunk);
        if (!isCurrent || currentChapterRef.current !== chapterForEffect) return;
        if (Object.keys(resultMap).length > 0) {
          setVerses((prev) => {
            const res = applyTranslationMapToVerses(prev, resultMap);
            return res.updatedCount > 0 ? res.verses : prev;
          });
        }
      }
    };

    run();

    return () => {
      isCurrent = false;
    };
  }, [currentChapter, loading, verses, visibleLimit]);

  // Restore scroll position after loaded
  useEffect(() => {
    if (!loading && verses.length > 0 && !initialScrollRestoredRef.current) {
      initialScrollRestoredRef.current = true;
      if (lastReadScrollY > 0) {
        setTimeout(() => {
          scrollViewRef.current?.scrollTo({ y: lastReadScrollY, animated: true });
        }, 300);
      }
    }
  }, [loading, verses, lastReadScrollY]);

  const openTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Stop active audio/timers and flush pending DB writes on unmount
  useEffect(() => {
    return () => {
      if (openTimerRef.current) {
        clearTimeout(openTimerRef.current);
        openTimerRef.current = null;
      }
      commitProgress();
      reciteSessionRef.current += 1;
      gitaSpeechService.stop().catch(() => {});
    };
  }, [commitProgress]);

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
        stopRecitation();
        if (typeof (navigation as any)?.setOptions === 'function') {
          (navigation as any).setOptions({ gestureEnabled: true });
        }
      };
    }, [navigation, stopRecitation])
  );

  // Prevent iOS edge swipe-back from popping the whole screen while a modal is open
  useEffect(() => {
    if (typeof (navigation as any)?.setOptions === 'function') {
      (navigation as any).setOptions({
        gestureEnabled: !showChapterIndex && !showBookmarksMenu,
      });
    }
  }, [navigation, showChapterIndex, showBookmarksMenu]);

  const [isOpening, setIsOpening] = useState(false);
  const floatingY = useSharedValue(0);
  const openProgress = useSharedValue(0);

  useEffect(() => {
    if (isOpening) {
      floatingY.value = withTiming(0, { duration: 300 });
      openProgress.value = withTiming(1, {
        duration: 1500,
        easing: Easing.bezier(0.25, 1, 0.5, 1),
      });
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
  }, [commitProgress, floatingY, openProgress, isOpening]);

  useEffect(() => {
    StatusBar.setBarStyle(nightMode ? 'light-content' : 'dark-content');
  }, [nightMode]);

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
    stopRecitation();
    if (router.canGoBack()) {
      router.back();
    } else {
      router.replace('/(tabs)/home');
    }
  }, [router, commitProgress, stopRecitation]);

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

  const convertToHindiNumerals = (num: number) => {
    const hindiNumerals = ['०', '१', '२', '३', '४', '५', '६', '७', '८', '९'];
    return num.toString().split('').map(digit => hindiNumerals[parseInt(digit, 10)]).join('');
  };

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
                source={mahabharata3DImage}
                style={{
                  width: Math.min(screenWidth * 0.82, 420),
                  height: Math.min(screenHeight * 0.54, 520),
                }}
                resizeMode="contain"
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
            {/* Top Row: Back, Centered Title, Subtitle, Actions */}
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
                  महाभारत
                </Text>
                <Text
                  style={[styles.subChapterSubtitle, nightMode && styles.subChapterSubtitleNight]}
                  numberOfLines={1}
                  ellipsizeMode="tail"
                >
                  {`पर्व ${currentChapter} · ${currentMeta.nameHi}`}
                </Text>
              </TouchableOpacity>

              <View style={styles.headerRightActions}>
                {/* Audio Recitation Speaker Icon */}
                <TouchableOpacity
                  style={[
                    styles.headerIconBtn,
                    nightMode && styles.headerIconBtnNight,
                    (isReciting || isAudioPlayerVisible) && (nightMode ? styles.headerIconBtnActiveNight : styles.headerIconBtnActive),
                  ]}
                  onPress={() => {
                    if (isReciting) {
                      stopRecitation();
                    } else if (isAudioPlayerVisible) {
                      setIsAudioPlayerVisible(false);
                    } else {
                      setIsAudioPlayerVisible(true);
                      startRecitingVerse(activeRecitingIndex ?? 0);
                    }
                  }}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                  accessibilityLabel="श्लोक पाठ सुनें"
                >
                  <Ionicons
                    name={isReciting ? 'volume-high' : 'volume-medium-outline'}
                    size={20}
                    color={isReciting ? '#FF9933' : (nightMode ? '#E8D5C4' : '#743B27')}
                  />
                </TouchableOpacity>

                {/* Table of Contents Icon */}
                <TouchableOpacity
                  style={[styles.headerIconBtn, nightMode && styles.headerIconBtnNight]}
                  onPress={() => setShowChapterIndex(true)}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                >
                  <Ionicons name="list-outline" size={20} color={nightMode ? '#E8D5C4' : '#743B27'} />
                </TouchableOpacity>

                {/* Bookmark Parva Icon */}
                <TouchableOpacity
                  style={[styles.headerIconBtn, nightMode && styles.headerIconBtnNight]}
                  onPress={handleToggleBookmark}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                >
                  <Ionicons
                    name={isChapterBookmarked ? 'bookmark' : 'bookmark-outline'}
                    size={20}
                    color={isChapterBookmarked ? '#C6A16B' : (nightMode ? '#E8D5C4' : '#743B27')}
                  />
                </TouchableOpacity>
              </View>
            </View>

            {/* Horizontally Scrollable Parva Selector */}
            <ScrollView
              ref={chapterScrollRef}
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={styles.chapterSelectorRow}
            >
              {MAHABHARATA_PARVAS_META.map((meta) => {
                const isActive = currentChapter === meta.num;
                return (
                  <TouchableOpacity
                    key={meta.num}
                    style={[
                      styles.chapterPill,
                      isActive && styles.chapterPillActive,
                      nightMode && styles.chapterPillNight,
                      isActive && nightMode && styles.chapterPillActiveNight,
                    ]}
                    onPress={() => handleChapterChange(meta.num)}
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
                      {convertToHindiNumerals(meta.num)}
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
                      {meta.nameHi}
                    </Text>
                  </TouchableOpacity>
                );
              })}
            </ScrollView>
          </View>

          {/* ── Main Scrollable Reading Area ── */}
          <View style={styles.storyCanvas}>
            <ScrollView
              ref={scrollViewRef}
              showsVerticalScrollIndicator={false}
              keyboardShouldPersistTaps="handled"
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
              onScroll={handleScroll}
              onScrollEndDrag={commitProgress}
              onMomentumScrollEnd={commitProgress}
              scrollEventThrottle={100}
            >
              {/* Parva Intro Banner */}
              <View style={styles.chapterIntroBanner}>
                <View style={styles.introOrnamentRow}>
                  <View style={[styles.introLine, nightMode && styles.introLineNight]} />
                  <Text style={[styles.introOmText, nightMode && styles.introOmTextNight]}>ॐ</Text>
                  <View style={[styles.introLine, nightMode && styles.introLineNight]} />
                </View>
                <Text style={[styles.introChapterNumber, nightMode && styles.introChapterNumberNight]}>
                  अथ {currentMeta.nameHi}
                </Text>
                <Text style={[styles.introSubtitle, nightMode && styles.introSubtitleNight]}>
                  {currentMeta.subtitle} • {convertToHindiNumerals(totalVerses || verses.length)} श्लोक
                </Text>
              </View>

              {/* Verses List */}
              {loading ? (
                <View style={styles.loadingContainer}>
                  <Text style={[styles.loadingText, nightMode && styles.loadingTextNight]}>
                    पवित्र श्लोक प्रस्तुत हो रहे हैं... ✨
                  </Text>
                </View>
              ) : verses.length === 0 ? (
                <View style={styles.loadingContainer}>
                  <Text style={[styles.loadingText, nightMode && styles.loadingTextNight]}>
                    इस पर्व की सामग्री उपलब्ध नहीं है।
                  </Text>
                </View>
              ) : (
                verses.slice(0, visibleLimit).map((verse: any, index: number) => (
                  <VerseCard
                    key={`verse-${currentChapter}-${index}`}
                    verse={verse}
                    nightMode={nightMode}
                    index={index}
                    isLast={index === verses.length - 1}
                    bookId={BOOK_ID}
                    chapterNumber={currentChapter}
                    fontSizeScale={fontSizeScale}
                    isBookmarked={bookmarks.some(b => b.chapter === currentChapter && b.scrollY === Number(verse.verse || 0))}
                    onToggleBookmark={() => {
                      const vNum = Number(verse.verse) || index + 1;
                      const title = `${currentMeta.nameHi} · श्लोक ${vNum}`;
                      toggleBookmark(BOOK_ID, currentChapter, Number(verse.verse) || 0, title);
                    }}
                    isPlayingAudio={activeRecitingIndex === index && isReciting}
                    onToggleAudio={(type) => {
                      if (activeRecitingIndex === index && isReciting && (!type || type === reciteModeRef.current)) {
                        stopRecitation();
                      } else {
                        startRecitingVerse(index, type || reciteModeRef.current);
                      }
                    }}
                    onLayout={(event) => {
                      versePositionsRef.current[index] = event.nativeEvent.layout.y;
                    }}
                  />
                ))
              )}

              {/* Parva Footer Navigation */}
              <View style={styles.chapterFooterNav}>
                {currentChapter > 1 ? (
                  <TouchableOpacity
                    style={[styles.footerNavButton, nightMode && styles.footerNavButtonNight]}
                    onPress={() => handleChapterChange(currentChapter - 1)}
                    activeOpacity={0.85}
                  >
                    <Ionicons name="arrow-back" size={16} color={nightMode ? '#C6A16B' : '#743B27'} />
                    <Text style={[styles.footerNavText, nightMode && styles.footerNavTextNight]}>
                      पिछला पर्व
                    </Text>
                  </TouchableOpacity>
                ) : <View style={{ width: 120 }} />}

                {currentChapter < TOTAL_CHAPTERS ? (
                  <TouchableOpacity
                    style={[styles.footerNavButton, nightMode && styles.footerNavButtonNight]}
                    onPress={() => handleChapterChange(currentChapter + 1)}
                    activeOpacity={0.85}
                  >
                    <Text style={[styles.footerNavText, nightMode && styles.footerNavTextNight]}>
                      अगला पर्व
                    </Text>
                    <Ionicons name="arrow-forward" size={16} color={nightMode ? '#C6A16B' : '#743B27'} />
                  </TouchableOpacity>
                ) : <View style={{ width: 120 }} />}
              </View>
            </ScrollView>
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
              {/* Left info badge */}
              <View style={styles.audioBarLeft}>
                <View style={[styles.audioPulseDot, isReciting && styles.audioPulseDotActive]}>
                  <Ionicons
                    name={isReciting ? 'volume-high' : 'volume-mute'}
                    size={14}
                    color="#FFFFFF"
                  />
                </View>
                <View style={styles.audioBarTextCol}>
                  <Text numberOfLines={1} style={[styles.audioBarTitle, nightMode && styles.audioBarTitleNight]}>
                    {verses.length > 0
                      ? `श्लोक ${convertToHindiNumerals((verses[activeRecitingIndex ?? 0]?.verse) || (activeRecitingIndex ?? 0) + 1)} / ${convertToHindiNumerals(totalVerses || verses.length)}`
                      : 'पाठ तैयार है'}
                  </Text>
                  <Text numberOfLines={1} style={[styles.audioBarModeLabel, nightMode && styles.audioBarModeLabelNight]}>
                    {reciteMode === 'sanskrit'
                      ? 'संस्कृत श्लोक (शास्त्रीय पाठ)'
                      : reciteMode === 'hindi'
                      ? 'हिन्दी अनुवाद (मधुर स्वर)'
                      : reciteMode === 'english'
                      ? 'English (Divine Voice)'
                      : 'सम्पूर्ण पाठ (श्लोक व भावार्थ)'} · {reciteSpeed === 0.85 ? 'धीमी गति' : reciteSpeed === 1.0 ? 'सामान्य' : 'द्रुत गति'}
                  </Text>
                </View>
              </View>

              {/* Center playback controls */}
              <View style={styles.audioBarControls}>
                {/* Prev Verse */}
                <TouchableOpacity
                  style={styles.audioControlBtn}
                  disabled={!activeRecitingIndex || activeRecitingIndex <= 0}
                  onPress={() => activeRecitingIndex !== null && activeRecitingIndex > 0 && startRecitingVerse(activeRecitingIndex - 1)}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                >
                  <Ionicons
                    name="play-skip-back"
                    size={16}
                    color={(!activeRecitingIndex || activeRecitingIndex <= 0) ? '#D0C2AF' : (nightMode ? '#E8D5C4' : '#743B27')}
                  />
                </TouchableOpacity>

                {/* Play / Pause Primary */}
                <TouchableOpacity
                  style={[styles.audioPlayPauseBtn, nightMode && styles.audioPlayPauseBtnNight]}
                  onPress={togglePlayPauseAudio}
                  activeOpacity={0.8}
                >
                  <Ionicons
                    name={isReciting ? 'pause' : 'play'}
                    size={18}
                    color="#FFFFFF"
                  />
                </TouchableOpacity>

                {/* Next Verse */}
                <TouchableOpacity
                  style={styles.audioControlBtn}
                  disabled={
                    verses.length === 0 ||
                    ((activeRecitingIndex ?? 0) >= verses.length - 1 && currentChapter >= TOTAL_CHAPTERS)
                  }
                  onPress={() => {
                    if (verses.length === 0) return;
                    const curIdx = activeRecitingIndex ?? 0;
                    if (curIdx < verses.length - 1) {
                      startRecitingVerse(curIdx + 1);
                    } else if (currentChapter < TOTAL_CHAPTERS) {
                      const nextCh = currentChapter + 1;
                      pendingReciteChapterVerseRef.current = { chapter: nextCh, index: 0 };
                      handleChapterChange(nextCh);
                    }
                  }}
                  hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
                >
                  <Ionicons
                    name="play-skip-forward"
                    size={16}
                    color={
                      verses.length === 0 ||
                      ((activeRecitingIndex ?? 0) >= verses.length - 1 && currentChapter >= TOTAL_CHAPTERS)
                        ? '#D0C2AF'
                        : nightMode
                        ? '#E8D5C4'
                        : '#743B27'
                    }
                  />
                </TouchableOpacity>
              </View>

              {/* Right quick toggles: Mode + Speed + Close */}
              <View style={styles.audioBarRightActions}>
                {/* Recitation Mode Pill */}
                <TouchableOpacity
                  style={[styles.audioPillBtn, nightMode && styles.audioPillBtnNight]}
                  onPress={cycleReciteMode}
                  hitSlop={{ top: 6, bottom: 6, left: 6, right: 6 }}
                >
                  <Text style={[styles.audioPillText, nightMode && styles.audioPillTextNight]}>
                    {reciteMode === 'sanskrit' ? 'श्लोक' : reciteMode === 'hindi' ? 'अर्थ' : reciteMode === 'english' ? 'EN' : 'सर्व'}
                  </Text>
                </TouchableOpacity>

                {/* Speed Pill */}
                <TouchableOpacity
                  style={[styles.audioPillBtn, nightMode && styles.audioPillBtnNight]}
                  onPress={cycleReciteSpeed}
                  hitSlop={{ top: 6, bottom: 6, left: 6, right: 6 }}
                >
                  <Text style={[styles.audioPillText, nightMode && styles.audioPillTextNight]}>
                    {reciteSpeed === 0.85 ? '0.8x' : reciteSpeed === 1.0 ? '1.0x' : '1.2x'}
                  </Text>
                </TouchableOpacity>

                {/* Close floating bar */}
                <TouchableOpacity
                  style={styles.audioCloseBtn}
                  onPress={() => {
                    stopRecitation();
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
            {/* Subtle Progress Line */}
            <View style={styles.progressLineTrack}>
              <View
                style={[
                  styles.progressLineFill,
                  { width: `${scrollProgress}%` },
                  nightMode && styles.progressLineFillNight,
                ]}
              />
            </View>

            {/* Toolbar Content Row */}
            <View style={styles.toolbarContent}>
              {/* Previous Parva */}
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
                  color={currentChapter <= 1 ? '#C4B49A' : (nightMode ? '#E8D5C4' : '#743B27')}
                />
              </TouchableOpacity>

              {/* Reading Progress Indicator */}
              <TouchableOpacity
                style={styles.progressCenterBadge}
                onPress={() => setShowChapterIndex(true)}
              >
                <Text style={[styles.progressNumberText, nightMode && styles.progressNumberTextNight]}>
                  {`पर्व ${convertToHindiNumerals(currentChapter)} / १८`}
                </Text>
                <Text style={[styles.progressPercentSub, nightMode && styles.progressPercentSubNight]}>
                  {`${Math.round(scrollProgress)}% पूर्ण`}
                </Text>
              </TouchableOpacity>

              {/* Next Parva */}
              <TouchableOpacity
                style={[
                  styles.toolbarBtn,
                  currentChapter >= TOTAL_CHAPTERS && styles.toolbarBtnDisabled,
                  nightMode && styles.toolbarBtnNight,
                ]}
                disabled={currentChapter >= TOTAL_CHAPTERS}
                onPress={() => handleChapterChange(currentChapter + 1)}
              >
                <Ionicons
                  name="chevron-forward"
                  size={18}
                  color={currentChapter >= TOTAL_CHAPTERS ? '#C4B49A' : (nightMode ? '#E8D5C4' : '#743B27')}
                />
              </TouchableOpacity>

              <View style={styles.toolbarDivider} />

              {/* Text Size Control */}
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

              {/* Day / Night Theme Toggle */}
              <TouchableOpacity
                style={[styles.toolbarBtn, nightMode && styles.toolbarBtnNight]}
                onPress={() => setNightMode(!nightMode)}
                hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
              >
                <Ionicons
                  name={nightMode ? 'sunny' : 'moon-outline'}
                  size={18}
                  color={nightMode ? '#FFDBB5' : '#743B27'}
                />
              </TouchableOpacity>

              {/* Audio Recitation Toggle */}
              <TouchableOpacity
                style={[
                  styles.toolbarBtn,
                  nightMode && styles.toolbarBtnNight,
                  (isReciting || isAudioPlayerVisible) && (nightMode ? styles.toolbarBtnActiveNight : styles.toolbarBtnActive),
                ]}
                onPress={() => {
                  if (isReciting) {
                    stopRecitation();
                  } else if (isAudioPlayerVisible) {
                    setIsAudioPlayerVisible(false);
                  } else {
                    setIsAudioPlayerVisible(true);
                    startRecitingVerse(activeRecitingIndex ?? 0);
                  }
                }}
                hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                accessibilityLabel="श्लोक पाठ सुनें"
              >
                <Ionicons
                  name={isReciting ? 'volume-high' : 'volume-medium-outline'}
                  size={18}
                  color={isReciting ? '#FF9933' : (nightMode ? '#E8D5C4' : '#743B27')}
                />
              </TouchableOpacity>

              {/* Saved Bookmarks Modal Trigger */}
              <TouchableOpacity
                style={[styles.toolbarBtn, nightMode && styles.toolbarBtnNight]}
                onPress={() => setShowBookmarksMenu(true)}
                hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
              >
                <Ionicons
                  name="bookmarks-outline"
                  size={18}
                  color={nightMode ? '#E8D5C4' : '#743B27'}
                />
              </TouchableOpacity>
            </View>
          </View>
        </View>
      )}

      {/* ── Parva Index / Table of Contents In-Tree Sheet (avoids iOS Modal dismiss freeze on Parva switch) ── */}
      {showChapterIndex && (
        <View style={styles.modalOverlay}>
          <Pressable style={StyleSheet.absoluteFill} onPress={() => setShowChapterIndex(false)} />
          <View style={[styles.modalContent, nightMode && styles.modalContentNight]}>
            <View style={styles.modalHeader}>
              <View>
                <Text style={[styles.modalTitle, nightMode && styles.modalTitleNight]}>
                  पर्व सूची (अनुक्रमणिका)
                </Text>
                <Text style={[styles.modalSubtitle, nightMode && styles.modalSubtitleNight]}>
                  महाभारत के १८ पर्व
                </Text>
              </View>
              <TouchableOpacity onPress={() => setShowChapterIndex(false)} style={styles.closeModalBtn}>
                <Ionicons name="close" size={22} color={nightMode ? '#E8D5C4' : '#743B27'} />
              </TouchableOpacity>
            </View>

            <ScrollView style={styles.modalScroll} showsVerticalScrollIndicator={false}>
              {MAHABHARATA_PARVAS_META.map((meta) => {
                const isCurrent = meta.num === currentChapter;
                return (
                  <TouchableOpacity
                    key={meta.num}
                    style={[
                      styles.chapterIndexItem,
                      isCurrent && styles.chapterIndexItemActive,
                      nightMode && styles.chapterIndexItemNight,
                      isCurrent && nightMode && styles.chapterIndexItemActiveNight,
                    ]}
                    onPress={() => {
                      setShowChapterIndex(false);
                      handleChapterChange(meta.num);
                    }}
                  >
                    <View style={[styles.chapterNumberCircle, isCurrent && styles.chapterNumberCircleActive]}>
                      <Text style={[styles.chapterNumberCircleText, isCurrent && styles.chapterNumberCircleTextActive]}>
                        {convertToHindiNumerals(meta.num)}
                      </Text>
                    </View>
                    <View style={styles.chapterIndexMeta}>
                      <Text style={[styles.chapterIndexNameHi, nightMode && styles.chapterIndexNameHiNight]}>
                        {meta.nameHi}
                      </Text>
                      <Text style={[styles.chapterIndexNameEn, nightMode && styles.chapterIndexNameEnNight]}>
                        {meta.nameEn} • {meta.subtitle}
                      </Text>
                    </View>
                    <Ionicons
                      name="chevron-forward"
                      size={18}
                      color={isCurrent ? '#C6A16B' : (nightMode ? '#665749' : '#C2B4A3')}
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
                  {isHindi ? 'सहेजे गए श्लोक एवं पर्व' : 'Saved Bookmarks'}
                </Text>
                <Text style={[styles.modalSubtitle, nightMode && styles.modalSubtitleNight]}>
                  स्वाध्याय के लिए सुरक्षित किए गए संदर्भ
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
                    {isHindi ? 'अभी तक कोई श्लोक सहेजा नहीं गया है।' : 'No bookmarks saved yet.'}
                  </Text>
                  <Text style={[styles.emptyBookmarksSub, nightMode && styles.emptyBookmarksSubNight]}>
                    किसी भी श्लोक के पास दिए गए चिह्न पर स्पर्श करके सहेजें।
                  </Text>
                </View>
              ) : (
                bookmarks.map((bm, idx) => (
                  <TouchableOpacity
                    key={idx}
                    style={[styles.bookmarkItem, nightMode && styles.bookmarkItemNight]}
                    onPress={() => {
                      setShowBookmarksMenu(false);
                      handleChapterChange(bm.chapter);
                    }}
                  >
                    <View style={styles.bookmarkItemLeft}>
                      <Ionicons name="bookmark" size={20} color="#C6A16B" />
                      <View style={{ marginLeft: 12 }}>
                        <Text style={[styles.bookmarkItemTitle, nightMode && styles.bookmarkItemTitleNight]}>
                          {bm.title || `पर्व ${bm.chapter}`}
                        </Text>
                        <Text style={[styles.bookmarkItemSub, nightMode && styles.bookmarkItemSubNight]}>
                          {`पर्व ${convertToHindiNumerals(bm.chapter)}`}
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
    backgroundColor: '#F6EBDD', // Warm ivory
  },
  rootNight: {
    backgroundColor: '#140E0C',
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
    backgroundColor: 'rgba(255, 255, 255, 0.12)',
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
    color: '#743B27', // Temple brown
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

  /* Horizontal Parva Selector */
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
  scrollContent: {
    paddingHorizontal: 18,
    paddingTop: 16,
  },
  storyCanvas: {
    flex: 1,
    backgroundColor: 'transparent',
  },
  chapterIntroBanner: {
    alignItems: 'center',
    paddingVertical: 20,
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
    fontSize: 20,
    fontWeight: '700',
    color: '#743B27',
    marginBottom: 4,
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
  },
  introChapterNumberNight: {
    color: '#F4ECE0',
  },
  introSubtitle: {
    fontSize: 13,
    fontWeight: '500',
    color: '#796858',
  },
  introSubtitleNight: {
    color: '#A8927F',
  },

  /* Loading State */
  loadingContainer: {
    paddingVertical: 120,
    alignItems: 'center',
    justifyContent: 'center',
  },
  loadingText: {
    fontSize: 15,
    fontWeight: '600',
    color: '#743B27',
  },
  loadingTextNight: {
    color: '#C6A16B',
  },

  /* Chapter Footer Navigation */
  chapterFooterNav: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: 24,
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

  /* Modals */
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

  /* Parva Index Items */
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

  /* Bookmarks Items */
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
