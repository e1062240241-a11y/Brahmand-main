import React, { useEffect, useState, useMemo, useCallback, useRef } from 'react';
import {
  View,
  Text,
  TouchableOpacity,
  StyleSheet,
  Alert,
  InteractionManager,
  Platform,
  BackHandler,
  Modal,
  ScrollView,
  Pressable,
  ActivityIndicator,
  RefreshControl,
  FlatList,
} from 'react-native';
import { Image } from 'expo-image';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import Head from 'expo-router/head';
import { Ionicons } from '@expo/vector-icons';
import { LinearGradient } from 'expo-linear-gradient';
import * as Haptics from 'expo-haptics';
import Animated, {
  useSharedValue,
  useAnimatedStyle,
  withDelay,
  withTiming,
  withRepeat,
  withSequence,
  Easing,
  useReducedMotion,
} from 'react-native-reanimated';
import { FlashList } from '@shopify/flash-list';
import {
  getFestivalList,
  getCachedFestivalListSync,
  getPersistedFestivalList,
} from '../src/services/api';
import { useAuthStore } from '../src/store/authStore';
import { CustomLoader } from '../src/components/CustomLoader';
import { getFestivalImage } from '../src/constants/festivalImages';
import { getUpcomingEkadashis, EkadashiEntry } from '../src/data/ekadashiCalendar';
import {
  syncFestivalReminders,
  toggleAllFestivals,
  getAllFestivalReminders,
  getEkadashiReminderState,
  toggleEkadashiReminders,
  syncEkadashiReminders,
} from '../src/utils/festivalReminders';

// ============================================================================
// TYPES & INTERFACES
// ============================================================================

export interface FestivalItemData {
  id?: string;
  name?: string;
  festival_name?: string;
  title?: string;
  date: string;
  description?: string;
  image?: string | number;
  image_url?: string | number;
  photo?: string;
  imageUrl?: string;
  [key: string]: unknown;
}

interface HeroHeaderProps {
  userName: string;
  nextFestivalName: string;
  isHindi?: boolean;
  onTypingComplete?: () => void;
}

interface FestivalItemProps {
  festival: FestivalItemData;
  index: number;
  isHindi?: boolean;
  onPress: (index: number) => void;
}

// FlashList v2 compatibility helper; use standard FlatList on Web where FlashList can collapse
const SafeFlashList = FlashList as any;
const ListComponent: any = Platform.OS === 'web' ? FlatList : SafeFlashList;

// ============================================================================
// CONSTANTS & HELPERS
// ============================================================================

const EASING_CUBIC = Easing.out(Easing.cubic);

const CARD_COLORS: readonly string[] = [
  '#FFE082', // Yellow
  '#B2EBF2', // Light Blue
  '#F48FB1', // Pink
  '#A7F3D0', // Mint Green
  '#A5D6A7', // Green
  '#FFCC80', // Orange
  '#CFD8DC', // Blue Grey
];

const MONTH_NAMES = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December'
] as const;

/**
 * Pure helper function to format a YYYY-MM-DD date string into "DD Month YYYY"
 */
const formatFestivalDate = (dateStr?: string): string => {
  if (!dateStr) return '';
  const parts = dateStr.split('-');
  if (parts.length === 3) {
    const year = parts[0];
    const monthIndex = parseInt(parts[1], 10) - 1;
    const day = parseInt(parts[2], 10);
    const monthName = MONTH_NAMES[monthIndex] || parts[1];
    return `${day} ${monthName} ${year}`;
  }
  return dateStr;
};

const getDaysUntilLabel = (dateStr?: string, isHindi: boolean = false): string => {
  if (!dateStr) return '';
  const target = new Date(`${dateStr}T00:00:00`);
  if (isNaN(target.getTime())) return '';
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const diffDays = Math.round((target.getTime() - today.getTime()) / (24 * 60 * 60 * 1000));
  if (diffDays <= 0) return isHindi ? 'आज' : 'Today';
  if (diffDays === 1) return isHindi ? 'कल' : 'Tomorrow';
  return isHindi ? `${diffDays} दिन में` : `In ${diffDays} days`;
};

/**
 * Filter upcoming festivals and sort chronologically (nearest first).
 */
const normalizeAndSortFestivals = (raw: any): FestivalItemData[] => {
  const items: FestivalItemData[] = Array.isArray(raw?.data)
    ? raw.data
    : Array.isArray(raw)
    ? raw
    : [];
  if (items.length === 0) return [];

  const today = new Date();
  today.setHours(0, 0, 0, 0);

  const upcoming = items.filter((f: FestivalItemData) => {
    if (!f.date) return true;
    return new Date(f.date) >= today;
  });

  const sorted = [...upcoming].sort(
    (a: FestivalItemData, b: FestivalItemData) =>
      new Date(a.date).getTime() - new Date(b.date).getTime()
  );

  return sorted.length > 0 ? sorted : items;
};

/**
 * Extract display name from festival data object
 */
const getFestivalDisplayName = (festival?: FestivalItemData | null, isHindi: boolean = false): string => {
  const fallback = isHindi ? 'आगामी पर्व' : 'Upcoming Festival';
  if (!festival) return fallback;
  return festival.name || festival.festival_name || festival.title || fallback;
};

// ============================================================================
// COMPONENTS
// ============================================================================

// --- 1. Clean Top-Left Hero Header: Streamlined Greeting + Dynamic Subtitle ---
const HeroHeader: React.FC<HeroHeaderProps> = React.memo(({
  userName,
  nextFestivalName,
  isHindi = false,
  onTypingComplete,
}) => {
  const reducedMotion = useReducedMotion();
  const defaultUser = isHindi ? 'मित्र' : 'Friend';
  const targetGreeting = isHindi ? `नमस्ते ${userName || defaultUser} 👋` : `Hello ${userName || defaultUser} 👋`;
  const [streamedText, setStreamedText] = useState<string>(reducedMotion ? targetGreeting : '');
  const [isTyping, setIsTyping] = useState<boolean>(!reducedMotion);

  // Subtitle animation values (driven by Reanimated on UI thread)
  const subtitleOpacity = useSharedValue(reducedMotion ? 1 : 0);
  const subtitleTranslateY = useSharedValue(reducedMotion ? 0 : 8);

  // Cursor opacity animation (Reanimated UI thread - replaces useState/setInterval)
  const cursorOpacity = useSharedValue(1);

  const defaultFestival = isHindi ? 'आगामी पर्व' : 'Upcoming Festival';
  const displayFestival = nextFestivalName && nextFestivalName.trim().length > 0
    ? nextFestivalName.trim()
    : defaultFestival;

  // Typewriter streaming effect
  useEffect(() => {
    if (reducedMotion) {
      subtitleOpacity.value = 1;
      subtitleTranslateY.value = 0;
      onTypingComplete?.();
      return;
    }

    let idx = 0;
    const timer = setInterval(() => {
      idx += 1;
      setStreamedText(targetGreeting.slice(0, idx));
      if (idx >= targetGreeting.length) {
        clearInterval(timer);
        setIsTyping(false);
        onTypingComplete?.();

        // 200ms delay after typing finishes, followed by 400ms cubic transition
        subtitleOpacity.value = withDelay(
          200,
          withTiming(1, { duration: 400, easing: EASING_CUBIC })
        );
        subtitleTranslateY.value = withDelay(
          200,
          withTiming(0, { duration: 400, easing: EASING_CUBIC })
        );
      }
    }, 40);

    return () => clearInterval(timer);
  }, [targetGreeting, reducedMotion, onTypingComplete, subtitleOpacity, subtitleTranslateY]);

  // Reanimated cursor blinking animation (eliminates JS thread re-renders)
  useEffect(() => {
    if (reducedMotion || !isTyping) {
      cursorOpacity.value = 0;
      return;
    }

    cursorOpacity.value = withRepeat(
      withSequence(
        withTiming(0, { duration: 450 }),
        withTiming(1, { duration: 450 })
      ),
      -1,
      true
    );

    return () => {
      cursorOpacity.value = 0;
    };
  }, [isTyping, reducedMotion, cursorOpacity]);

  const animatedSubtitleStyle = useAnimatedStyle(() => ({
    opacity: subtitleOpacity.value,
    transform: [{ translateY: subtitleTranslateY.value }],
  }));

  const animatedCursorStyle = useAnimatedStyle(() => ({
    opacity: cursorOpacity.value,
  }));

  return (
    <View style={styles.heroContainer} accessibilityRole="header">
      {/* Left-Aligned Streaming Typewriter Greeting */}
      <Text style={styles.greetingTitle} aria-hidden={true}>
        {streamedText}
        {isTyping && (
          <Animated.Text style={[styles.cursor, animatedCursorStyle]}>|</Animated.Text>
        )}
      </Text>

      {/* Dynamic Context-Aware Subtitle */}
      <Animated.View style={animatedSubtitleStyle}>
        <Text style={styles.festivalSubMessage}>
          {isHindi ? (
            <>
              आपका अगला पर्व आ गया है — <Text style={styles.festivalHighlight}>{displayFestival}</Text>। आइए इसकी परंपराओं को साथ समझें। ✨
            </>
          ) : (
            <>
              Your next celebration is here — <Text style={styles.festivalHighlight}>{displayFestival}</Text>. Let's walk through its traditions together. ✨
            </>
          )}
        </Text>
      </Animated.View>
    </View>
  );
});

HeroHeader.displayName = 'HeroHeader';

// --- 2. Festival List Card (renders immediately; never blocks on HeroHeader typing) ---
const FestivalItem: React.FC<FestivalItemProps> = React.memo(({ festival, index, isHindi = false, onPress }: FestivalItemProps) => {
  const color = CARD_COLORS[index % CARD_COLORS.length];
  const festivalName = getFestivalDisplayName(festival, isHindi);
  const festivalImg = useMemo(() => getFestivalImage(festival), [festival]);
  const formattedDate = useMemo(() => formatFestivalDate(festival.date), [festival.date]);

  const handlePress = useCallback(() => {
    onPress(index);
  }, [onPress, index]);

  return (
    <View>
      <TouchableOpacity
        activeOpacity={0.9}
        style={styles.cardTouchable}
        onPress={handlePress}
        accessible={true}
        accessibilityRole="button"
        accessibilityLabel={`${festivalName}, on ${formattedDate}`}
      >
        <View style={[styles.festivalCardContainer, { backgroundColor: color }]}>
          <View style={styles.cardInnerPadding}>
            <View style={styles.cardContent}>
              <View style={styles.cardTextContainer}>
                <Text style={styles.cardLabel}>{isHindi ? 'त्योहार' : 'Festival'}</Text>
                <Text style={styles.cardName}>{festivalName}</Text>
                <Text style={styles.cardDate}>{formattedDate}</Text>
              </View>

              <View style={styles.cardRightSection}>
                <View style={styles.artworkBox}>
                  <Image
                    source={festivalImg}
                    style={styles.artworkImage}
                    contentFit="cover"
                    cachePolicy="memory-disk"
                  />
                </View>
                <View style={styles.chevronWrapper}>
                  <Ionicons name="chevron-forward" size={16} color="#000000" />
                </View>
              </View>
            </View>
          </View>
        </View>
      </TouchableOpacity>
    </View>
  );
});

FestivalItem.displayName = 'FestivalItem';

// --- 3. Main Festival Page ---
const FestivalPage: React.FC = () => {
  const router = useRouter();
  const { user } = useAuthStore();
  const initialCachedFestivals = useMemo(
    () => normalizeAndSortFestivals(getCachedFestivalListSync()),
    []
  );
  const [festivals, setFestivals] = useState<FestivalItemData[]>(initialCachedFestivals);
  const [loading, setLoading] = useState<boolean>(initialCachedFestivals.length === 0);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [isBackgroundRefreshing, setIsBackgroundRefreshing] = useState<boolean>(false);
  const [allRemindersEnabled, setAllRemindersEnabled] = useState<boolean>(false);
  const [isTogglingAll, setIsTogglingAll] = useState<boolean>(false);
  const [ekadashiEnabled, setEkadashiEnabled] = useState<boolean>(false);
  const [isTogglingEkadashi, setIsTogglingEkadashi] = useState<boolean>(false);
  const [showEkadashiModal, setShowEkadashiModal] = useState<boolean>(false);

  // Use useRef for mount check to safely guard async calls and avoid state updates after unmount
  const isMountedRef = useRef<boolean>(true);
  const festivalsRef = useRef<FestivalItemData[]>(initialCachedFestivals);
  const isHindi = user?.language === 'hi';

  const upcomingEkadashis = useMemo<EkadashiEntry[]>(() => getUpcomingEkadashis(new Date(), 12), []);
  const nextEkadashi = upcomingEkadashis[0] || null;

  const checkGlobalReminderState = useCallback(async () => {
    try {
      const [allReminders, ekState] = await Promise.all([
        getAllFestivalReminders(),
        getEkadashiReminderState(),
      ]);
      if (isMountedRef.current) {
        setAllRemindersEnabled(Object.keys(allReminders).length > 0);
        setEkadashiEnabled(ekState.enabled);
      }
    } catch (e) {
      console.warn(e);
    }
  }, []);

  /**
   * Stale-while-revalidate festival loader:
   * 1. Show cached data immediately (no full-screen loader when cache exists).
   * 2. Fetch fresh data in the background.
   * 3. Replace list only on success; keep existing data on failure.
   */
  const refreshFestivalsFromApi = useCallback(async (isPullToRefresh = false) => {
    if (isPullToRefresh) {
      setRefreshing(true);
    } else if (festivalsRef.current.length > 0) {
      setIsBackgroundRefreshing(true);
    }

    try {
      const response = await getFestivalList(true);
      const freshList = normalizeAndSortFestivals(response);
      if (isMountedRef.current && freshList.length > 0) {
        festivalsRef.current = freshList;
        setFestivals(freshList);
        InteractionManager.runAfterInteractions(() => {
          if (isMountedRef.current) {
            syncFestivalReminders(freshList).catch(console.warn);
          }
        });
      }
    } catch (err) {
      // Keep existing cached/displayed festival data on network failure
      console.warn('Failed to refresh festivals in background:', err);
    } finally {
      if (isMountedRef.current) {
        setLoading(false);
        setRefreshing(false);
        setIsBackgroundRefreshing(false);
      }
    }
  }, []);

  // Load cached festivals immediately on mount, then refresh quietly in the background
  useEffect(() => {
    isMountedRef.current = true;

    const loadFestivals = async () => {
      // 1. Hydrate from persistent cache immediately if memory cache was empty
      if (festivalsRef.current.length === 0) {
        const persisted = await getPersistedFestivalList();
        const cachedList = normalizeAndSortFestivals(persisted);
        if (isMountedRef.current && cachedList.length > 0) {
          festivalsRef.current = cachedList;
          setFestivals(cachedList);
          setLoading(false);
        }
      }

      // 2. Sync reminder states without blocking initial render
      InteractionManager.runAfterInteractions(() => {
        if (isMountedRef.current) {
          checkGlobalReminderState();
          syncEkadashiReminders(isHindi).catch(console.warn);
          if (festivalsRef.current.length > 0) {
            syncFestivalReminders(festivalsRef.current).catch(console.warn);
          }
        }
      });

      // 3. Quietly fetch fresh data in the background
      await refreshFestivalsFromApi(false);
    };

    loadFestivals();

    return () => {
      isMountedRef.current = false;
    };
  }, [checkGlobalReminderState, isHindi, refreshFestivalsFromApi]);

  const handleRefresh = useCallback(() => {
    refreshFestivalsFromApi(true);
  }, [refreshFestivalsFromApi]);

  const showNotificationError = useCallback(
    (err: any) => {
      const isPermissionErr =
        err?.message?.toLowerCase().includes('permission') ||
        err?.message?.toLowerCase().includes('denied');

      Alert.alert(
        isHindi ? 'सूचना' : 'Notice',
        isPermissionErr
          ? (isHindi
              ? 'कृपया सेटिंग्स में जाकर Brahmand ऐप के लिए नोटिफिकेशन की अनुमति दें।'
              : 'Please enable notifications for Brahmand in your device Settings to receive festival reminders.')
          : (isHindi
              ? 'रिमाइंडर प्राथमिकताओं को अपडेट करने में असमर्थ। कृपया पुनः प्रयास करें।'
              : 'Unable to update reminder preferences. Please try again.')
      );
    },
    [isHindi]
  );

  const handleToggleEkadashi = useCallback(async () => {
    if (isTogglingEkadashi) return;
    Haptics.selectionAsync().catch(() => {});
    setIsTogglingEkadashi(true);
    try {
      const enabled = await toggleEkadashiReminders(isHindi);
      if (isMountedRef.current) {
        setEkadashiEnabled(enabled);
      }

      const nextTitle = nextEkadashi
        ? (isHindi ? nextEkadashi.nameHi : nextEkadashi.name)
        : (isHindi ? 'एकादशी' : 'Ekadashi');
      const nextDateText = nextEkadashi ? formatFestivalDate(nextEkadashi.date) : '';

      Alert.alert(
        enabled
          ? (isHindi ? '🪷 एकादशी रिमाइंडर चालू हो गया' : '🪷 Ekadashi Reminders Enabled')
          : (isHindi ? 'एकादशी रिमाइंडर बंद' : 'Ekadashi Reminders Disabled'),
        enabled
          ? (isHindi
              ? `आपको हर आगामी एकादशी (अगली: ${nextTitle}, ${nextDateText}) से एक शाम पहले 8:00 PM और व्रत के दिन सुबह 6:30 AM सूचना मिलेगी।`
              : `You will be reminded at 8:00 PM on Dashami eve and 6:30 AM on Ekadashi morning (Next: ${nextTitle}, ${nextDateText}).`)
          : (isHindi
              ? 'आगामी सभी एकादशी व्रत रिमाइंडर रद्द कर दिए गए हैं।'
              : 'Scheduled Ekadashi vrat notifications have been cancelled.')
      );
    } catch (err: any) {
      console.warn('[Festivals] Failed to toggle Ekadashi reminders:', err);
      showNotificationError(err);
    } finally {
      if (isMountedRef.current) {
        setIsTogglingEkadashi(false);
      }
    }
  }, [isTogglingEkadashi, isHindi, nextEkadashi, showNotificationError]);

  const handleToggleAll = useCallback(async () => {
    if (isTogglingAll) return;
    setIsTogglingAll(true);
    try {
      const newValue = !allRemindersEnabled;
      await toggleAllFestivals(festivals, newValue);
      if (isMountedRef.current) {
        setAllRemindersEnabled(newValue);
      }

      Alert.alert(
        newValue
          ? (isHindi ? 'सभी रिमाइंडर सेट हो गए 🔔' : 'All Reminders Set 🔔')
          : (isHindi ? 'रिमाइंडर रद्द कर दिए गए' : 'Reminders Cancelled'),
        newValue
          ? (isHindi ? 'आपको हर आगामी त्योहार और नवरात्रि के दिनों से पहले सूचित किया जाएगा।' : 'You will be notified before every upcoming festival and Navratri day.')
          : (isHindi ? 'सभी निर्धारित त्योहार सूचनाएं हटा दी गई हैं।' : 'All scheduled festival notifications have been removed.')
      );
    } catch (err: any) {
      console.warn('[Festivals] Failed to toggle reminders:', err);
      showNotificationError(err);
    } finally {
      if (isMountedRef.current) {
        setIsTogglingAll(false);
      }
    }
  }, [allRemindersEnabled, festivals, isHindi, isTogglingAll, showNotificationError]);

  const handleItemPress = useCallback(
    (index: number) => {
      const selectedItem = festivals[index];
      const targetId = selectedItem?.id ? String(selectedItem.id) : '';
      const targetName = encodeURIComponent(selectedItem?.festival_name || selectedItem?.name || selectedItem?.title || '');
      router.push(`/festival-detail?index=${index}&id=${encodeURIComponent(targetId)}&name=${targetName}`);
    },
    [router, festivals]
  );

  const handleBackPress = useCallback(() => {
    if (router.canGoBack()) {
      router.back();
    } else {
      router.replace('/(tabs)/home');
    }
  }, [router]);

  useEffect(() => {
    const onBackPress = () => {
      handleBackPress();
      return true;
    };
    const sub = BackHandler.addEventListener('hardwareBackPress', onBackPress);
    return () => sub.remove();
  }, [handleBackPress]);

  const userName = useMemo(() => user?.name?.split(' ')[0] || (isHindi ? 'मित्र' : 'Friend'), [user?.name, isHindi]);
  const nextFestivalName = useMemo(() => getFestivalDisplayName(festivals[0], isHindi), [festivals, isHindi]);

  const renderItem = useCallback(
    ({ item, index }: { item: FestivalItemData; index: number }) => (
      <FestivalItem
        festival={item}
        index={index}
        isHindi={isHindi}
        onPress={handleItemPress}
      />
    ),
    [handleItemPress, isHindi]
  );

  const keyExtractor = useCallback(
    (item: FestivalItemData, idx: number) => item?.id || `${item?.name || 'fest'}-${item?.date || idx}-${idx}`,
    []
  );

  const listHeader = useMemo(
    () => (
      <View>
        <HeroHeader
          userName={userName}
          nextFestivalName={nextFestivalName}
          isHindi={isHindi}
        />

        {/* Ekadashi Vrat Reminder Banner Card */}
        {nextEkadashi && (
          <TouchableOpacity
            activeOpacity={0.92}
            style={styles.ekadashiCardWrapper}
            onPress={() => setShowEkadashiModal(true)}
            accessible={true}
            accessibilityRole="button"
            accessibilityLabel={isHindi ? 'एकादशी व्रत रिमाइंडर और आगामी तिथियां देखें' : 'View Ekadashi vrat reminder and upcoming dates'}
          >
            <LinearGradient
              colors={['#FFFDF8', '#FFF2DF']}
              start={{ x: 0, y: 0 }}
              end={{ x: 1, y: 1 }}
              style={styles.ekadashiCard}
            >
              <View style={styles.ekadashiTopRow}>
                <View style={styles.ekadashiBadge}>
                  <Text style={styles.ekadashiBadgeText}>
                    {isHindi ? '🪷 एकादशी व्रत रिमाइंडर' : '🪷 EKADASHI VRAT REMINDER'}
                  </Text>
                </View>
                <View style={styles.ekadashiCountdownPill}>
                  <Text style={styles.ekadashiCountdownText}>
                    {getDaysUntilLabel(nextEkadashi.date, isHindi)}
                  </Text>
                </View>
              </View>

              <View style={styles.ekadashiMainRow}>
                <View style={styles.ekadashiInfoCol}>
                  <Text style={styles.ekadashiTitle} numberOfLines={1}>
                    {isHindi ? nextEkadashi.nameHi : nextEkadashi.name}
                  </Text>
                  <Text style={styles.ekadashiMeta} numberOfLines={1}>
                    {formatFestivalDate(nextEkadashi.date)} ·{' '}
                    {isHindi
                      ? `${nextEkadashi.lunarMonthHi} ${nextEkadashi.paksha === 'Shukla' ? 'शुक्ल' : 'कृष्ण'} पक्ष`
                      : `${nextEkadashi.lunarMonth} ${nextEkadashi.paksha} Paksha`}
                  </Text>
                  <Text style={styles.ekadashiHint} numberOfLines={1}>
                    {isHindi ? 'आगामी एकादशी तिथियां देखने के लिए टैप करें ›' : 'Tap to view upcoming Ekadashi dates ›'}
                  </Text>
                </View>

                <TouchableOpacity
                  style={[
                    styles.ekadashiToggleBtn,
                    ekadashiEnabled && styles.ekadashiToggleBtnActive,
                  ]}
                  onPress={handleToggleEkadashi}
                  disabled={isTogglingEkadashi}
                  activeOpacity={0.85}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                  accessibilityRole="switch"
                  accessibilityState={{ checked: ekadashiEnabled }}
                  accessibilityLabel={isHindi ? 'एकादशी रिमाइंडर चालू या बंद करें' : 'Toggle Ekadashi reminder'}
                >
                  {isTogglingEkadashi ? (
                    <ActivityIndicator size="small" color={ekadashiEnabled ? '#FFFFFF' : '#B84A00'} />
                  ) : (
                    <>
                      <Ionicons
                        name={ekadashiEnabled ? 'notifications' : 'notifications-outline'}
                        size={16}
                        color={ekadashiEnabled ? '#FFFFFF' : '#B84A00'}
                      />
                      <Text
                        style={[
                          styles.ekadashiToggleText,
                          ekadashiEnabled && styles.ekadashiToggleTextActive,
                        ]}
                      >
                        {ekadashiEnabled
                          ? (isHindi ? 'चालू' : 'On')
                          : (isHindi ? 'रिमाइंडर' : 'Remind')}
                      </Text>
                    </>
                  )}
                </TouchableOpacity>
              </View>
            </LinearGradient>
          </TouchableOpacity>
        )}

        {/* Section Heading for Festival List */}
        <View style={styles.festivalsListHeader}>
          <Text style={styles.festivalsListTitle}>
            {isHindi ? 'आगामी पर्व एवं व्रत' : 'Upcoming Festivals & Vrats'}
          </Text>
          <Text style={styles.festivalsListCount}>
            {festivals.length > 0 ? `(${festivals.length})` : ''}
          </Text>
          {isBackgroundRefreshing && (
            <ActivityIndicator size="small" color="#B84A00" style={{ marginLeft: 8 }} />
          )}
        </View>
      </View>
    ),
    [
      userName,
      nextFestivalName,
      isHindi,
      festivals.length,
      isBackgroundRefreshing,
      nextEkadashi,
      ekadashiEnabled,
      isTogglingEkadashi,
      handleToggleEkadashi,
    ]
  );

  return (
    <LinearGradient
      colors={['#FF8D57', '#EA9B76', '#FFEEE5']}
      locations={[0, 0.0913, 0.25]}
      style={styles.gradientContainer}
    >
      <Head>
        <title>Hindu Festivals, Ekadashi &amp; Puja Vidhi | Brahmand</title>
        <meta
          name="description"
          content="Explore upcoming Hindu festivals, Ekadashi dates, Puja Vidhi, Vrat Katha, and festival reminders on Brahmand."
        />
        <link rel="canonical" href="https://brahmand.app/festivals/" />
      </Head>
      <SafeAreaView style={styles.page} edges={['top']}>
        {/* Top Header Bar with Transparent Back Button & Corner Notification Bell */}
        <View style={styles.headerBar}>
          <TouchableOpacity
            style={styles.backButton}
            onPress={handleBackPress}
            accessible={true}
            accessibilityRole="button"
            accessibilityLabel={isHindi ? 'पीछे जाएं' : 'Go back'}
          >
            <Ionicons name="arrow-back" size={26} color="#000000" />
          </TouchableOpacity>

          {/* Notification Button in Top-Right Corner */}
          <TouchableOpacity
            style={styles.cornerNotificationButton}
            onPress={handleToggleAll}
            accessible={true}
            accessibilityRole="button"
            accessibilityLabel={
              allRemindersEnabled
                ? (isHindi ? 'सभी त्योहार रिमाइंडर बंद करें' : 'Disable all festival reminders')
                : (isHindi ? 'सभी त्योहार रिमाइंडर चालू करें' : 'Enable all festival reminders')
            }
          >
            <Ionicons
              name={allRemindersEnabled ? 'notifications' : 'notifications-outline'}
              size={22}
              color={allRemindersEnabled ? '#E65100' : '#000000'}
            />
          </TouchableOpacity>
        </View>

        <ListComponent
          data={festivals}
          renderItem={renderItem}
          {...(Platform.OS !== 'web' ? { estimatedItemSize: 132 } : {})}
          keyExtractor={keyExtractor}
          style={{ flex: 1 }}
          contentContainerStyle={styles.listContent}
          showsVerticalScrollIndicator={false}
          ListHeaderComponent={listHeader}
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={handleRefresh}
              tintColor="#B84A00"
              colors={['#B84A00']}
            />
          }
          ListEmptyComponent={
            loading ? (
              <View style={{ paddingVertical: 40, alignItems: 'center' }}>
                <CustomLoader size={60} message={isHindi ? 'त्योहार लोड हो रहे हैं...' : 'Loading Festivals...'} />
              </View>
            ) : (
              <View style={{ paddingVertical: 28, paddingHorizontal: 20, alignItems: 'center' }}>
                <Text style={{ fontSize: 15, fontWeight: '700', color: '#8F1C14', marginBottom: 6, textAlign: 'center' }}>
                  {isHindi ? 'त्योहार लोड नहीं हो सके' : 'Unable to load upcoming festivals'}
                </Text>
                <Text style={{ fontSize: 13, color: '#5A3E2B', marginBottom: 14, textAlign: 'center' }}>
                  {isHindi ? 'कृपया इंटरनेट या सर्वर कनेक्शन जांचें और पुनः प्रयास करें।' : 'Please check your connection or backend server and try again.'}
                </Text>
                <TouchableOpacity
                  onPress={handleRefresh}
                  style={{ backgroundColor: '#8F1C14', paddingHorizontal: 20, paddingVertical: 10, borderRadius: 12 }}
                >
                  <Text style={{ color: '#FFFFFF', fontWeight: '700', fontSize: 14 }}>
                    {isHindi ? 'पुनः प्रयास करें' : 'Retry'}
                  </Text>
                </TouchableOpacity>
              </View>
            )
          }
        />

        {/* Upcoming Ekadashi Schedule & Reminder Modal */}
        <Modal
          visible={showEkadashiModal}
          animationType="slide"
          transparent={true}
          onRequestClose={() => setShowEkadashiModal(false)}
        >
          <View style={styles.modalBackdrop}>
            <Pressable style={StyleSheet.absoluteFill} onPress={() => setShowEkadashiModal(false)} />
            <View style={styles.modalSheet}>
              <View style={styles.modalHandle} />
              <View style={styles.modalHeaderRow}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.modalTitle}>
                    {isHindi ? '🪷 आगामी एकादशी तिथियां' : '🪷 Upcoming Ekadashi Vrats'}
                  </Text>
                  <Text style={styles.modalSubtitle}>
                    {isHindi
                      ? 'प्रत्येक एकादशी से 1 दिन पहले 8:00 PM व व्रत सुबह 6:30 AM रिमाइंडर'
                      : 'Notifies at 8:00 PM on Dashami eve & 6:30 AM on Ekadashi'}
                  </Text>
                </View>
                <TouchableOpacity
                  style={styles.modalCloseBtn}
                  onPress={() => setShowEkadashiModal(false)}
                  accessibilityLabel={isHindi ? 'बंद करें' : 'Close'}
                >
                  <Ionicons name="close" size={20} color="#4B5563" />
                </TouchableOpacity>
              </View>

              <TouchableOpacity
                style={[
                  styles.modalToggleBanner,
                  ekadashiEnabled && styles.modalToggleBannerActive,
                ]}
                onPress={handleToggleEkadashi}
                disabled={isTogglingEkadashi}
                activeOpacity={0.85}
              >
                <View style={styles.modalToggleLeft}>
                  <Ionicons
                    name={ekadashiEnabled ? 'notifications' : 'notifications-outline'}
                    size={20}
                    color={ekadashiEnabled ? '#FFFFFF' : '#B84A00'}
                  />
                  <Text
                    style={[
                      styles.modalToggleBannerText,
                      ekadashiEnabled && styles.modalToggleBannerTextActive,
                    ]}
                  >
                    {ekadashiEnabled
                      ? (isHindi ? 'एकादशी रिमाइंडर चालू है' : 'Ekadashi Reminders Active')
                      : (isHindi ? 'सभी एकादशी के लिए रिमाइंडर चालू करें' : 'Enable Ekadashi Reminders')}
                  </Text>
                </View>
                {isTogglingEkadashi ? (
                  <ActivityIndicator size="small" color={ekadashiEnabled ? '#FFFFFF' : '#B84A00'} />
                ) : (
                  <Text
                    style={[
                      styles.modalToggleActionText,
                      ekadashiEnabled && styles.modalToggleActionTextActive,
                    ]}
                  >
                    {ekadashiEnabled ? (isHindi ? 'बंद करें' : 'Turn Off') : (isHindi ? 'चालू करें' : 'Turn On')}
                  </Text>
                )}
              </TouchableOpacity>

              <ScrollView
                showsVerticalScrollIndicator={false}
                contentContainerStyle={styles.modalListContent}
              >
                {upcomingEkadashis.map((ek, idx) => (
                  <View
                    key={ek.id}
                    style={[styles.ekadashiRowCard, idx === 0 && styles.ekadashiRowCardNext]}
                  >
                    <View style={styles.ekadashiRowTop}>
                      <Text style={styles.ekadashiRowTitle}>
                        {isHindi ? ek.nameHi : ek.name}
                      </Text>
                      <View style={styles.ekadashiRowBadge}>
                        <Text style={styles.ekadashiRowBadgeText}>
                          {getDaysUntilLabel(ek.date, isHindi)}
                        </Text>
                      </View>
                    </View>
                    <Text style={styles.ekadashiRowDate}>
                      {formatFestivalDate(ek.date)} ·{' '}
                      {isHindi
                        ? `${ek.lunarMonthHi} ${ek.paksha === 'Shukla' ? 'शुक्ल' : 'कृष्ण'} पक्ष`
                        : `${ek.lunarMonth} ${ek.paksha} Paksha`}
                    </Text>
                    <Text style={styles.ekadashiRowDesc}>
                      {isHindi ? ek.significanceHi : ek.significance}
                    </Text>
                  </View>
                ))}
              </ScrollView>
            </View>
          </View>
        </Modal>
      </SafeAreaView>
    </LinearGradient>
  );
};

// ============================================================================
// STYLESHEET
// ============================================================================

const styles = StyleSheet.create({
  gradientContainer: {
    flex: 1,
  },
  page: {
    flex: 1,
  },
  headerBar: {
    paddingHorizontal: 20,
    paddingTop: 8,
    paddingBottom: 4,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  backButton: {
    width: 36,
    height: 36,
    justifyContent: 'center',
    alignItems: 'flex-start',
    backgroundColor: 'transparent',
  },
  cornerNotificationButton: {
    width: 38,
    height: 38,
    borderRadius: 19,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: 'transparent',
  },
  listContent: {
    paddingHorizontal: 20,
    paddingBottom: 40,
  },
  heroContainer: {
    alignItems: 'flex-start',
    paddingTop: 8,
    paddingBottom: 20,
  },
  greetingTitle: {
    fontSize: 34,
    fontWeight: '700',
    color: '#000000',
    lineHeight: 42,
    textAlign: 'left',
    fontFamily: Platform.select({
      ios: 'Canela-Bold',
      android: 'serif',
      default: 'serif',
    }),
    letterSpacing: -0.6,
  },
  festivalSubMessage: {
    fontSize: 15,
    color: '#262626',
    fontWeight: '400',
    lineHeight: 22,
    marginTop: 6,
    marginBottom: 16,
    textAlign: 'left',
    fontFamily: Platform.select({
      ios: 'MaisonNeue-Book',
      android: 'Inter_400Regular',
      default: 'System',
    }),
    letterSpacing: 0.1,
  },
  festivalHighlight: {
    fontWeight: '700',
    color: '#000000',
    fontFamily: Platform.select({
      ios: 'Canela-Medium',
      android: 'serif',
      default: 'serif',
    }),
    letterSpacing: -0.2,
  },
  cursor: {
    color: '#E65100',
    fontWeight: '400',
  },
  cardTouchable: {
    marginBottom: 12,
  },
  festivalCardContainer: {
    borderRadius: 28,
    overflow: 'hidden',
    minHeight: 110,
  },
  cardInnerPadding: {
    flex: 1,
    padding: 18,
    justifyContent: 'center',
  },
  cardContent: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  cardTextContainer: {
    flex: 1,
    marginRight: 12,
    alignItems: 'flex-start',
  },
  cardLabel: {
    fontSize: 11,
    fontWeight: '700',
    color: '#000000',
    opacity: 0.5,
    textTransform: 'uppercase',
    marginBottom: 2,
  },
  cardName: {
    fontSize: 18,
    fontWeight: '800',
    color: '#000000',
    textAlign: 'left',
  },
  cardDate: {
    fontSize: 13,
    color: '#000000',
    opacity: 0.7,
    marginTop: 2,
    textAlign: 'left',
  },
  cardRightSection: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  artworkBox: {
    width: 72,
    height: 72,
    borderRadius: 18,
    overflow: 'hidden',
    backgroundColor: '#FFF5F0',
    borderWidth: 2,
    borderColor: 'rgba(255, 255, 255, 0.8)',
    justifyContent: 'center',
    alignItems: 'center',
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.12,
    shadowRadius: 4,
    elevation: 3,
  },
  artworkImage: {
    width: '100%',
    height: '100%',
    borderRadius: 16,
  },
  chevronWrapper: {
    width: 28,
    height: 28,
    borderRadius: 14,
    backgroundColor: 'rgba(255, 255, 255, 0.85)',
    justifyContent: 'center',
    alignItems: 'center',
    marginLeft: 8,
  },
  loadingContainer: {
    flex: 1,
    backgroundColor: '#FFFFFF',
    justifyContent: 'center',
    alignItems: 'center',
  },
  festivalsListHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingBottom: 12,
    paddingHorizontal: 2,
  },
  festivalsListTitle: {
    fontSize: 18,
    fontWeight: '700',
    color: '#1F2937',
    letterSpacing: -0.2,
  },
  festivalsListCount: {
    fontSize: 14,
    color: '#6B7280',
    fontWeight: '600',
  },
  ekadashiCardWrapper: {
    marginBottom: 18,
    borderRadius: 22,
    shadowColor: '#B45309',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.12,
    shadowRadius: 10,
    elevation: 4,
  },
  ekadashiCard: {
    borderRadius: 22,
    padding: 16,
    borderWidth: 1,
    borderColor: '#F3D4A8',
  },
  ekadashiTopRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: 10,
  },
  ekadashiBadge: {
    backgroundColor: '#FFE8CC',
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 999,
  },
  ekadashiBadgeText: {
    fontSize: 11,
    fontWeight: '700',
    color: '#9A3412',
    letterSpacing: 0.4,
  },
  ekadashiCountdownPill: {
    backgroundColor: '#FFF7ED',
    borderWidth: 1,
    borderColor: '#FDBA74',
    paddingHorizontal: 10,
    paddingVertical: 3,
    borderRadius: 999,
  },
  ekadashiCountdownText: {
    fontSize: 11,
    fontWeight: '700',
    color: '#C2410C',
  },
  ekadashiMainRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
  },
  ekadashiInfoCol: {
    flex: 1,
  },
  ekadashiTitle: {
    fontSize: 17,
    fontWeight: '800',
    color: '#1F2937',
  },
  ekadashiMeta: {
    fontSize: 13,
    fontWeight: '500',
    color: '#6B4E3D',
    marginTop: 3,
  },
  ekadashiHint: {
    fontSize: 12,
    fontWeight: '600',
    color: '#C2410C',
    marginTop: 6,
  },
  ekadashiToggleBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    paddingHorizontal: 12,
    paddingVertical: 9,
    borderRadius: 999,
    backgroundColor: '#FFEAD5',
    borderWidth: 1,
    borderColor: '#FDBA74',
  },
  ekadashiToggleBtnActive: {
    backgroundColor: '#E65100',
    borderColor: '#E65100',
  },
  ekadashiToggleText: {
    fontSize: 13,
    fontWeight: '700',
    color: '#B84A00',
  },
  ekadashiToggleTextActive: {
    color: '#FFFFFF',
  },
  modalBackdrop: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.45)',
    justifyContent: 'flex-end',
  },
  modalSheet: {
    backgroundColor: '#FFFBF5',
    borderTopLeftRadius: 28,
    borderTopRightRadius: 28,
    paddingTop: 10,
    paddingHorizontal: 20,
    maxHeight: '82%',
    paddingBottom: 24,
  },
  modalHandle: {
    width: 44,
    height: 4,
    borderRadius: 2,
    backgroundColor: '#D6C7B8',
    alignSelf: 'center',
    marginBottom: 14,
  },
  modalHeaderRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    justifyContent: 'space-between',
    gap: 12,
    marginBottom: 14,
  },
  modalTitle: {
    fontSize: 19,
    fontWeight: '800',
    color: '#1F2937',
  },
  modalSubtitle: {
    fontSize: 12.5,
    color: '#6B7280',
    marginTop: 4,
    lineHeight: 18,
  },
  modalCloseBtn: {
    width: 32,
    height: 32,
    borderRadius: 16,
    backgroundColor: '#F3ECE4',
    alignItems: 'center',
    justifyContent: 'center',
  },
  modalToggleBanner: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    backgroundColor: '#FFF0DD',
    borderWidth: 1,
    borderColor: '#FDBA74',
    borderRadius: 16,
    paddingHorizontal: 14,
    paddingVertical: 12,
    marginBottom: 14,
  },
  modalToggleBannerActive: {
    backgroundColor: '#E65100',
    borderColor: '#E65100',
  },
  modalToggleLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    flex: 1,
  },
  modalToggleBannerText: {
    fontSize: 14,
    fontWeight: '700',
    color: '#9A3412',
  },
  modalToggleBannerTextActive: {
    color: '#FFFFFF',
  },
  modalToggleActionText: {
    fontSize: 13,
    fontWeight: '700',
    color: '#C2410C',
  },
  modalToggleActionTextActive: {
    color: '#FFEAD5',
  },
  modalListContent: {
    paddingBottom: 16,
    gap: 10,
  },
  ekadashiRowCard: {
    backgroundColor: '#FFFFFF',
    borderRadius: 16,
    padding: 14,
    borderWidth: 1,
    borderColor: '#EFE4D8',
  },
  ekadashiRowCardNext: {
    backgroundColor: '#FFF7ED',
    borderColor: '#FDBA74',
  },
  ekadashiRowTop: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 8,
  },
  ekadashiRowTitle: {
    fontSize: 15.5,
    fontWeight: '700',
    color: '#1F2937',
    flex: 1,
  },
  ekadashiRowBadge: {
    backgroundColor: '#FFEAD5',
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 999,
  },
  ekadashiRowBadgeText: {
    fontSize: 11,
    fontWeight: '700',
    color: '#C2410C',
  },
  ekadashiRowDate: {
    fontSize: 12.5,
    fontWeight: '600',
    color: '#7C5A46',
    marginTop: 4,
  },
  ekadashiRowDesc: {
    fontSize: 12.5,
    color: '#57534E',
    marginTop: 5,
    lineHeight: 18,
  },
});

export default FestivalPage;

