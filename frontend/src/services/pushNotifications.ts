import * as Device from 'expo-device';
import { Platform } from 'react-native';
import Constants from 'expo-constants';
import AsyncStorage from '@react-native-async-storage/async-storage';
import api from './api';
import { DailyThoughtItem, getThoughtOfTheDay } from '../constants/dailyThoughts';
import { useLanguageStore } from '../utils/i18n';

// Dynamic import for web compatibility
async function getNotificationsModule() {
  try {
    const Notifications = await import('expo-notifications');
    return Notifications;
  } catch (e) {
    console.warn('[Push] expo-notifications import failed:', e);
    return null;
  }
}

// Configure how notifications appear when app is in foreground
(async () => {
  const Notifications = await getNotificationsModule();
  if (Notifications) {
    if (Notifications.setNotificationHandler) {
      Notifications.setNotificationHandler({
        handleNotification: async () => ({
          shouldShowBanner: true,
          shouldShowList: true,
          shouldPlaySound: true,
          shouldSetBadge: true,
        }),
      });
    }

    if (Notifications.setNotificationCategoryAsync) {
      try {
        await Notifications.setNotificationCategoryAsync('SOS_ALERT', [
          {
            identifier: 'accept_sos',
            buttonTitle: 'Accept',
          },
          {
            identifier: 'deny_sos',
            buttonTitle: 'Deny',
            options: { isDestructive: true },
          },
        ]);
      } catch (e) {
        console.warn('[Push] Failed to create SOS notification category:', e);
      }
    }
  }
})();

/**
 * Register for push notifications and get the FCM/Expo token
 */
export async function registerForPushNotifications(): Promise<string | null> {
  let token: string | null = null;
  const Notifications = await getNotificationsModule();
  
  if (!Notifications) {
    console.warn('[Push] Notifications module unavailable; skipping registration.');
    return null;
  }

  if (!Device.isDevice) {
    console.log('[Push] Must use physical device for Push Notifications');
    return null;
  }

  // Check/request permissions
  const { status: existingStatus } = await Notifications.getPermissionsAsync();
  let finalStatus = existingStatus;

  if (existingStatus !== 'granted') {
    const { status } = await Notifications.requestPermissionsAsync({
      ios: {
        allowAlert: true,
        allowBadge: true,
        allowSound: true,
        allowProvisional: false,
      },
    });
    finalStatus = status;
  }

  if (finalStatus !== 'granted') {
    console.log('[Push] Permission not granted for push notifications');
    return null;
  }

  try {
    if (Platform.OS === 'web') return null;

    if (Platform.OS === 'ios') {
      const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
      if (!projectId) {
        console.warn('[Push] iOS: No EAS projectId found — cannot get Expo push token.');
      } else {
        const pushToken = await Notifications.getExpoPushTokenAsync({ projectId });
        token = pushToken.data;
        console.log('[Push] iOS: Expo push token acquired:', token?.slice(0, 30) + '...');
      }
    } else {
      // Android: Try native FCM token first, fallback to Expo push token
      const deviceToken = await Notifications.getDevicePushTokenAsync();
      if (deviceToken?.data) {
        token = deviceToken.data;
        console.log('[Push] Android: FCM device token acquired.');
      } else {
        const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
        if (projectId) {
          const pushToken = await Notifications.getExpoPushTokenAsync({ projectId });
          token = pushToken.data;
          console.warn('[Push] Android: Fell back to Expo push token.');
        } else {
          console.warn('[Push] Android: No FCM token and no Expo projectId fallback.');
        }
      }
    }
  } catch (error: any) {
    if (Platform.OS === 'web' && error.message?.includes('vapidPublicKey')) {
      console.log('[Push] Web push notifications disabled: Missing VAPID key in app.json');
    } else {
      console.error('[Push] Error getting push token:', error);
    }
  }

  // ✅ Configure Android notification channels safely.
  // Removed aggressive deletion. setNotificationChannelAsync is idempotent for creation 
  // and safely updates non-locked properties without overriding user OS preferences 
  // for locked properties (e.g., if a user manually disabled sound/vibration).
  if (Platform.OS === 'android') {
    try {
      await Notifications.setNotificationChannelAsync('default_v4', {
        name: 'General Notifications',
        description: 'App alerts, updates and general notifications',
        importance: Notifications.AndroidImportance?.HIGH ?? 4,
        vibrationPattern: [0, 250, 250, 250],
        enableVibrate: true,
        lightColor: '#FF6B35',
        sound: 'bell',
      });

      await Notifications.setNotificationChannelAsync('messages_v4', {
        name: 'Messages',
        description: 'Private and community message notifications',
        importance: Notifications.AndroidImportance?.HIGH ?? 4,
        vibrationPattern: [0, 250, 250, 250],
        enableVibrate: true,
        lightColor: '#FF6B35',
        sound: 'bell',
      });

      await Notifications.setNotificationChannelAsync('community_v1', {
        name: 'Community Alerts',
        description: 'Lost & Found, Event RSVPs and community activity',
        importance: Notifications.AndroidImportance?.HIGH ?? 4,
        vibrationPattern: [0, 300, 200, 300],
        enableVibrate: true,
        lightColor: '#FF6B35',
        sound: 'bell',
      });

      await Notifications.setNotificationChannelAsync('sos_alerts_v3', {
        name: 'Emergency SOS Alerts',
        description: 'CRITICAL — high-priority SOS emergency alerts from people nearby',
        importance: Notifications.AndroidImportance?.MAX ?? 5,
        vibrationPattern: [0, 1000, 300, 1000, 300, 1000, 300, 1000],
        lightColor: '#FF0000',
        bypassDnd: true,
        showBadge: true,
        enableVibrate: true,
        enableLights: true,
        lockscreenVisibility: 1, // VISIBILITY_PUBLIC
        sound: 'soundreality_mayday_166011',
      });

      console.log('[Push] Android channels configured successfully');
    } catch (e) {
      console.warn('[Push] Failed to configure Android channels', e);
    }
  }

  return token;
}

export async function saveFCMToken(token: string): Promise<boolean> {
  try {
    await api.post('/user/fcm-token', { fcm_token: token });
    console.log('[Push] Notification token saved to backend successfully.');
    return true;
  } catch (error) {
    console.error('[Push] Error saving notification token:', error);
    return false;
  }
}

export async function initializePushNotifications(): Promise<string | null> {
  const token = await registerForPushNotifications();
  if (!token) return null;

  // Schedule recurring notifications (now safe to call on every init due to identifier deduplication)
  await scheduleDailyScriptureNotifications().catch((err) => {
    console.warn('[Push] Failed to schedule daily scripture notifications during init:', err);
  });

  const saved = await saveFCMToken(token);
  return saved ? token : null;
}

export async function addNotificationReceivedListener(callback: (notification: any) => void) {
  const Notifications = await getNotificationsModule();
  if (!Notifications) {
    console.warn('[Push] addNotificationReceivedListener: notifications unavailable');
    return { remove: () => {} };
  }
  return Notifications.addNotificationReceivedListener(callback);
}

export async function addNotificationResponseReceivedListener(callback: (response: any) => void) {
  const Notifications = await getNotificationsModule();
  if (!Notifications) {
    console.warn('[Push] addNotificationResponseReceivedListener: notifications unavailable');
    return { remove: () => {} };
  }
  return Notifications.addNotificationResponseReceivedListener(callback);
}

export async function getLastNotificationResponse() {
  if (Platform.OS === 'web') return null;
  const Notifications = await getNotificationsModule();
  if (!Notifications) return null;
  try {
    return await Notifications.getLastNotificationResponseAsync();
  } catch (error) {
    return null;
  }
}

export async function scheduleEventReminderNotification(
  eventTitle: string,
  startTimeIso: string,
  communityId?: string
): Promise<string | null> {
  if (Platform.OS === 'web') return null;
  const Notifications = await getNotificationsModule();
  if (!Notifications) return null;

  const eventMs = new Date(startTimeIso).getTime();
  if (isNaN(eventMs)) {
    console.warn('[Push] scheduleEventReminderNotification: invalid startTimeIso', startTimeIso);
    return null;
  }

  const reminderMs = eventMs - 5 * 60 * 1000; // 5 minutes before
  const secondsUntilReminder = Math.floor((reminderMs - Date.now()) / 1000);

  if (secondsUntilReminder < 60) {
    console.log('[Push] Event reminder skipped — event is too close or in the past');
    return null;
  }

  try {
    const notifId = await Notifications.scheduleNotificationAsync({
      content: {
        title: '🔔 Event starting soon!',
        body: `"${eventTitle}" starts in 5 minutes. Get ready!`,
        data: { type: 'event_reminder', communityId: communityId || '' },
        sound: __DEV__ ? true : (Platform.OS === 'ios' ? 'bell_ios.caf' : 'bell'),
      },
      trigger: {
        seconds: secondsUntilReminder,
        channelId: 'community_v1',
        type: 'timeInterval',
      } as any,
    });
    console.log(`[Push] Event reminder scheduled in ${secondsUntilReminder}s (notifId: ${notifId})`);
    return notifId;
  } catch (e) {
    console.warn('[Push] Failed to schedule event reminder:', e);
    return null;
  }
}

export async function scheduleLocalNotification(
  title: string,
  body: string,
  data?: Record<string, any>
) {
  if (Platform.OS === 'web') return null;
  const Notifications = await getNotificationsModule();
  if (!Notifications) return null;

  const notificationType = data?.type;
  const isSos = !!notificationType?.startsWith('sos') && notificationType !== 'sos_resolved';
  const isCommunity = ['community_interest', 'event_rsvp', 'community_request'].includes(notificationType);
  const isMsg = ['message', 'dm'].includes(notificationType);

  const iosSoundFile = isSos ? 'soundreality_mayday_166011_ios.caf' : 'bell_ios.caf';
  const androidSoundFile = isSos ? 'soundreality_mayday_166011' : 'bell';

  const channelId = isSos ? 'sos_alerts_v3' : isCommunity ? 'community_v1' : isMsg ? 'messages_v4' : 'default_v4';

  await Notifications.scheduleNotificationAsync({
    content: {
      title,
      body,
      data: data || {},
      sound: __DEV__ ? true : (Platform.OS === 'ios' ? iosSoundFile : androidSoundFile),
    },
    trigger: {
      seconds: 1,
      channelId,
      type: 'timeInterval',
    } as any,
  });
}

export async function clearAllNotifications() {
  const Notifications = await getNotificationsModule();
  if (!Notifications) return;
  await Notifications.dismissAllNotificationsAsync();
}

export async function getBadgeCount(): Promise<number> {
  const Notifications = await getNotificationsModule();
  if (!Notifications) return 0;
  return await Notifications.getBadgeCountAsync();
}

export async function setBadgeCount(count: number) {
  const Notifications = await getNotificationsModule();
  if (!Notifications) return;
  await Notifications.setBadgeCountAsync(count);
}

export async function scheduleLibraryReadingNotification(
  unfinishedBookName?: string,
  triggerSeconds?: number,
  force: boolean = false
) {
  if (Platform.OS === 'web') return null;
  const Notifications = await getNotificationsModule();
  if (!Notifications) return null;

  const FOUR_DAYS_MS = 4 * 24 * 60 * 60 * 1000;
  if (!force) {
    try {
      const lastSentStr = await AsyncStorage.getItem('LAST_LIBRARY_REMINDER_TIMESTAMP');
      if (lastSentStr) {
        const lastSentTime = parseInt(lastSentStr, 10);
        if (Date.now() - lastSentTime < FOUR_DAYS_MS) {
          console.log('[Push] Library reading notification skipped: max 1 per 4 days allowed');
          return null;
        }
      }
    } catch (e) {
      console.warn('[Push] Error checking last library reminder timestamp:', e);
    }
  }

  const storedLang = await AsyncStorage.getItem('app_language').catch(() => null);
  const activeLang = useLanguageStore.getState().language || (storedLang === 'hi' ? 'hi' : 'en');
  const isHindi = activeLang === 'hi';
  const thought = getThoughtOfTheDay();

  const cleanBookName = unfinishedBookName?.trim();
  const title = cleanBookName
    ? (isHindi ? `🔖 ${cleanBookName} का पठन जारी रखें` : '🔖 Pick up your reading session')
    : (isHindi ? `✨ आज का पावन विचार · ${thought.bookTitleHi}` : `✨ Thought of the Day · ${thought.bookTitleEn}`);
  const body = cleanBookName
    ? (isHindi
        ? `"${cleanBookName}" पुस्तकालय में आपकी प्रतीक्षा में है। आज का विचार: "${thought.hindi}"`
        : `"${cleanBookName}" is waiting in your library. Thought of the Day: "${thought.english}"`)
    : (isHindi
        ? `“${thought.original.replace(/\n/g, ' ')}” — ${thought.hindi}`
        : `“${thought.english}” — ${thought.refEn}`);

  const delay = triggerSeconds && triggerSeconds > 0 ? triggerSeconds : 1;

  try {
    const notifId = await Notifications.scheduleNotificationAsync({
      content: {
        title,
        body,
        data: {
          type: 'library_reminder',
          bookName: unfinishedBookName || '',
          route: cleanBookName ? '/library' : thought.route,
        },
        sound: __DEV__ ? true : (Platform.OS === 'ios' ? 'bell_ios.caf' : 'bell'),
      },
      trigger: {
        seconds: delay,
        channelId: 'default_v4',
        type: 'timeInterval',
      } as any,
    });

    await AsyncStorage.setItem('LAST_LIBRARY_REMINDER_TIMESTAMP', Date.now().toString()).catch(() => {});
    console.log(`[Push] Library reading notification scheduled in ${delay}s (id: ${notifId})`);
    return notifId;
  } catch (e) {
    console.warn('[Push] Failed to schedule library reading notification:', e);
    return null;
  }
}

function buildThoughtNotificationContent(
  thought: DailyThoughtItem,
  timeOfDay: 'morning' | 'evening',
  isHindi: boolean
) {
  const emoji = timeOfDay === 'morning' ? '🌅' : '🌙';
  const title = isHindi
    ? `${emoji} ${timeOfDay === 'morning' ? 'आज का पावन विचार' : 'संध्या पावन विचार'} · ${thought.bookTitleHi}`
    : `${emoji} ${timeOfDay === 'morning' ? 'Thought of the Day' : 'Evening Thought'} · ${thought.bookTitleEn}`;
  const body = isHindi
    ? `“${thought.original.replace(/\n/g, ' ')}” — ${thought.hindi}`
    : `“${thought.english}” — ${thought.refEn}`;
  return { title, body };
}

const DAILY_SCRIPTURE_STATE_KEY = 'DAILY_SCRIPTURE_NOTIF_STATE_v1';
let dailyScriptureInFlight: Promise<{ morningNotifId: string | null; nightNotifId: string | null }> | null = null;
let lastDailyScriptureKey: string | null = null;

/**
 * ✅ Schedules the next 7 days of Morning (8 AM) & Evening (8 PM) Thought of the Day
 * notifications with unique curated thoughts and deduplicated identifiers.
 * Skips redundant cancel+reschedule cycles if already scheduled today for the same language.
 */
export async function scheduleDailyScriptureNotifications(
  preferredLang?: 'hi' | 'en',
  force: boolean = false
): Promise<{ morningNotifId: string | null; nightNotifId: string | null }> {
  if (Platform.OS === 'web') return { morningNotifId: null, nightNotifId: null };

  const storedLang = await AsyncStorage.getItem('app_language').catch(() => null);
  const activeLang = preferredLang || useLanguageStore.getState().language || (storedLang === 'hi' ? 'hi' : 'en');
  const now = new Date();
  const todayKey = `${now.getFullYear()}-${now.getMonth() + 1}-${now.getDate()}:${activeLang}`;

  if (!force) {
    if (lastDailyScriptureKey === todayKey) {
      return { morningNotifId: null, nightNotifId: null };
    }
    try {
      const persisted = await AsyncStorage.getItem(DAILY_SCRIPTURE_STATE_KEY);
      if (persisted === todayKey) {
        lastDailyScriptureKey = todayKey;
        return { morningNotifId: null, nightNotifId: null };
      }
    } catch (_) {}
  }

  if (dailyScriptureInFlight) {
    return dailyScriptureInFlight;
  }

  dailyScriptureInFlight = (async () => {
    const Notifications = await getNotificationsModule();
    if (!Notifications) return { morningNotifId: null, nightNotifId: null };

    const isHindi = activeLang === 'hi';
    const channelId = 'default_v4';
    const soundFile = __DEV__ ? true : (Platform.OS === 'ios' ? 'bell_ios.caf' : 'bell');

    // Cancel legacy daily identifiers and previously scheduled thought slots before rescheduling
    try {
      await Promise.all([
        Notifications.cancelScheduledNotificationAsync('daily_scripture_morning').catch(() => {}),
        Notifications.cancelScheduledNotificationAsync('daily_scripture_evening').catch(() => {}),
      ]);
      const pending = await Notifications.getAllScheduledNotificationsAsync?.();
      if (Array.isArray(pending)) {
        await Promise.all(
          pending
            .filter((item: any) => typeof item?.identifier === 'string' && item.identifier.startsWith('daily_thought_'))
            .map((item: any) => Notifications.cancelScheduledNotificationAsync(item.identifier).catch(() => {}))
        );
      }
    } catch (_) {}

    const DAYS_AHEAD = 7;
    const slots: Array<{ timeOfDay: 'morning' | 'evening'; hour: number; thoughtOffset: number }> = [
      { timeOfDay: 'morning', hour: 8, thoughtOffset: 0 },
      { timeOfDay: 'evening', hour: 20, thoughtOffset: 1 },
    ];

    const tasks: Array<{
      timeOfDay: 'morning' | 'evening';
      promise: Promise<string | null>;
    }> = [];

    for (let dayOffset = 0; dayOffset < DAYS_AHEAD; dayOffset++) {
      for (const slot of slots) {
        const triggerDate = new Date(now);
        triggerDate.setDate(now.getDate() + dayOffset);
        triggerDate.setHours(slot.hour, 0, 0, 0);

        // Skip slots that have already passed today
        if (triggerDate.getTime() <= now.getTime() + 30_000) {
          continue;
        }

        const thought = getThoughtOfTheDay(slot.thoughtOffset, triggerDate);
        const { title, body } = buildThoughtNotificationContent(thought, slot.timeOfDay, isHindi);
        const identifier = `daily_thought_${dayOffset}_${slot.timeOfDay}`;

        tasks.push({
          timeOfDay: slot.timeOfDay,
          promise: Notifications.scheduleNotificationAsync({
            identifier,
            content: {
              title,
              body,
              data: {
                type: 'thought_of_the_day',
                timeOfDay: slot.timeOfDay,
                route: thought.route || '/library',
                bookTitle: isHindi ? thought.bookTitleHi : thought.bookTitleEn,
              },
              sound: soundFile,
            },
            trigger: {
              type: 'date',
              date: triggerDate,
              channelId,
            } as any,
          }).catch((e: any) => {
            console.warn(`[Push] Failed to schedule ${identifier}:`, e);
            return null;
          }),
        });
      }
    }

    const results = await Promise.all(tasks.map((t) => t.promise));
    let morningNotifId: string | null = null;
    let nightNotifId: string | null = null;
    tasks.forEach((t, idx) => {
      const id = results[idx];
      if (!id) return;
      if (t.timeOfDay === 'morning' && !morningNotifId) morningNotifId = id;
      if (t.timeOfDay === 'evening' && !nightNotifId) nightNotifId = id;
    });

    lastDailyScriptureKey = todayKey;
    AsyncStorage.setItem(DAILY_SCRIPTURE_STATE_KEY, todayKey).catch(() => {});
    return { morningNotifId, nightNotifId };
  })();

  try {
    return await dailyScriptureInFlight;
  } finally {
    dailyScriptureInFlight = null;
  }
}

/**
 * ✅ FIXED: Uses absolute 'date' trigger instead of manual seconds calculation 
 * to prevent timezone drift and background execution quirks.
 * NOTE: Hardcoded campaign dates should ideally be fetched from your backend API 
 * to avoid technical debt as campaigns evolve.
 */
export async function scheduleShravanKatha15MinReminder() {
  if (Platform.OS === 'web') return null;
  const Notifications = await getNotificationsModule();
  if (!Notifications) return null;

  // Helper to get current time in IST
  const getISTDate = () => {
    const now = new Date();
    const utc = now.getTime() + (now.getTimezoneOffset() * 60000);
    return new Date(utc + (3600000 * 5.5));
  };
  
  const ist = getISTDate();
  const currentMins = ist.getHours() * 60 + ist.getMinutes();

  // Target pre-stream times in minutes from midnight (15 mins before 8:00 AM & 8:00 PM IST)
  const targets = [7 * 60 + 45, 19 * 60 + 45]; // 7:45 AM, 7:45 PM

  // Fallback logic ensures it always finds the *next* valid slot, even if the hardcoded start date is in the past
  let nextTargetMins = targets.find(t => t > currentMins);
  let targetDate: Date;

  if (nextTargetMins !== undefined) {
    targetDate = new Date(ist);
    targetDate.setHours(Math.floor(nextTargetMins / 60), nextTargetMins % 60, 0, 0);
  } else {
    // Wrap around to tomorrow morning
    targetDate = new Date(ist);
    targetDate.setDate(targetDate.getDate() + 1);
    targetDate.setHours(7, 45, 0, 0);
  }

  try {
    const notifId = await Notifications.scheduleNotificationAsync({
      content: {
        title: '🕉️ Shravan Live Katha',
        body: 'Shravan Live Katha is about to start. Please Join',
        data: { type: 'shravan_katha_live', route: '/(tabs)/home' },
        sound: __DEV__ ? true : (Platform.OS === 'ios' ? 'bell_ios.caf' : 'bell'),
      },
      trigger: {
        type: 'date', // ✅ Absolute date trigger
        date: targetDate,
        channelId: 'default_v4',
      } as any,
    });

    console.log(`[Push] Shravan Katha 15-min live reminder scheduled for ${targetDate.toISOString()} (id: ${notifId})`);
    return notifId;
  } catch (e) {
    console.warn('[Push] Failed to schedule Shravan Katha 15-min reminder:', e);
    return null;
  }
}

/**
 * Schedule or immediately trigger Dussehra Virtual Shami Leaf push notification
 * ("सोनं घ्या, सोन्यासारखे राहा!")
 */
export async function scheduleDussehraShamiLeafNotification(options?: { immediate?: boolean; delaySeconds?: number }) {
  if (Platform.OS === 'web') return null;
  const Notifications = await getNotificationsModule();
  if (!Notifications) return null;

  try {
    const { status: existingStatus } = await Notifications.getPermissionsAsync();
    let finalStatus = existingStatus;
    if (existingStatus !== 'granted') {
      const { status } = await Notifications.requestPermissionsAsync();
      finalStatus = status;
    }
    if (finalStatus !== 'granted') return null;

    const soundFile = __DEV__ ? true : (Platform.OS === 'ios' ? 'bell_ios.caf' : 'bell');
    const delay = options?.immediate ? 1 : (options?.delaySeconds ?? 5);
    const identifier = 'shami_leaf_festival_annual';

    // Deduplication: cancel any existing scheduled shami notification first
    try {
      await Notifications.cancelScheduledNotificationAsync(identifier);
    } catch (_) {}

    const notifId = await Notifications.scheduleNotificationAsync({
      identifier,
      content: {
        title: '🌿 सोनं घ्या, सोन्यासारखे राहा! शुभ विजयादशमी',
        body: 'विजयादशमी की हार्दिक शुभकामनाएं! अपने परिजनों संग पवित्र सुवर्ण शमी पत्र (Virtual Shami Leaf) साझा करें।',
        data: {
          type: 'festival_reminder',
          subType: 'shami_leaf',
          festivalId: 'dussehra',
          route: '/festival-detail',
          target: 'shami_leaf',
        },
        sound: soundFile,
        priority: Notifications.AndroidNotificationPriority?.HIGH,
      },
      trigger: {
        type: 'timeInterval',
        seconds: Math.max(1, delay),
        channelId: 'default_v4',
      } as any,
    });

    console.log(`[Push] Dussehra Shami Leaf notification scheduled (id: ${notifId})`);
    return notifId;
  } catch (e) {
    console.warn('[Push] Failed to schedule Dussehra Shami Leaf notification:', e);
    return null;
  }
}

/**
 * Schedule or immediately trigger Diwali Wishing & Lakshmi Puja push notification
 */
export async function scheduleDiwaliWishingNotification(options?: { immediate?: boolean; delaySeconds?: number }) {
  if (Platform.OS === 'web') return null;
  const Notifications = await getNotificationsModule();
  if (!Notifications) return null;

  try {
    const { status: existingStatus } = await Notifications.getPermissionsAsync();
    let finalStatus = existingStatus;
    if (existingStatus !== 'granted') {
      const { status } = await Notifications.requestPermissionsAsync();
      finalStatus = status;
    }
    if (finalStatus !== 'granted') return null;

    const soundFile = __DEV__ ? true : (Platform.OS === 'ios' ? 'bell_ios.caf' : 'bell');
    const delay = options?.immediate ? 1 : (options?.delaySeconds ?? 5);
    const identifier = 'diwali_wishing_festival_annual';

    // Deduplication: cancel any existing scheduled diwali wishing notification first
    try {
      await Notifications.cancelScheduledNotificationAsync(identifier);
    } catch (_) {}

    const notifId = await Notifications.scheduleNotificationAsync({
      identifier,
      content: {
        title: '🪔 शुभ दीपावली की पावन मंगलकामनाएं!',
        body: 'माँ महालक्ष्मी, माँ सरस्वती व भगवान गणेश जी का दिव्य आशीर्वाद पाएं! अपने परिजनों संग सुंदर शुभकामना कार्ड साझा करें। ✨',
        data: {
          type: 'festival_reminder',
          subType: 'diwali_wish',
          festivalId: 'diwali',
          route: '/festival-detail',
          target: 'diwali',
        },
        sound: soundFile,
        priority: Notifications.AndroidNotificationPriority?.HIGH,
      },
      trigger: {
        type: 'timeInterval',
        seconds: Math.max(1, delay),
        channelId: 'default_v4',
      } as any,
    });

    console.log(`[Push] Diwali wishing notification scheduled (id: ${notifId})`);
    return notifId;
  } catch (e) {
    console.warn('[Push] Failed to schedule Diwali wishing notification:', e);
    return null;
  }
}

/**
 * 4-Day Chhath Puja Mahaparv Notification Definitions
 */
export const CHHATH_PUJA_NOTIFICATIONS = [
  {
    day: 1,
    dayName: 'Nahay Khay',
    title: '🌿 छठ की शुरुआत आज से',
    body: 'आज Nahay Khay है। Brahmand पर आज की पूजा-विधि और तैयारी देखें।',
  },
  {
    day: 2,
    dayName: 'Kharna',
    title: '🌙 आज Kharna है',
    body: 'शाम की पूजा और Kharna प्रसाद की तैयारी के लिए Brahmand खोलें।',
  },
  {
    day: 3,
    dayName: 'Sandhya Arghya',
    title: '🌇 अर्घ्य का समय करीब है',
    body: 'आज सूर्यास्त के समय Sandhya Arghya है।\nआपके स्थान के अनुसार समय: 5:59 PM',
  },
  {
    day: 4,
    dayName: 'Usha Arghya',
    title: '🌅 सूर्योदय होने वाला है',
    body: 'आज Usha Arghya के साथ छठ महापर्व का समापन होगा।',
  },
] as const;

/**
 * Schedule or immediately trigger a Chhath Puja daily push notification (Day 1 to Day 4)
 */
export async function scheduleChhathPujaNotification(
  day: 1 | 2 | 3 | 4,
  options?: { immediate?: boolean; delaySeconds?: number }
) {
  if (Platform.OS === 'web') return null;
  const Notifications = await getNotificationsModule();
  if (!Notifications) return null;

  try {
    const { status: existingStatus } = await Notifications.getPermissionsAsync();
    let finalStatus = existingStatus;
    if (existingStatus !== 'granted') {
      const { status } = await Notifications.requestPermissionsAsync();
      finalStatus = status;
    }
    if (finalStatus !== 'granted') return null;

    const notifDef = CHHATH_PUJA_NOTIFICATIONS.find((n) => n.day === day) || CHHATH_PUJA_NOTIFICATIONS[0];
    const soundFile = __DEV__ ? true : (Platform.OS === 'ios' ? 'bell_ios.caf' : 'bell');
    const delay = options?.immediate ? 1 : (options?.delaySeconds ?? 5);
    const identifier = `chhath_puja_day_${day}_notification`;

    try {
      await Notifications.cancelScheduledNotificationAsync(identifier);
    } catch (_) {}

    const notifId = await Notifications.scheduleNotificationAsync({
      identifier,
      content: {
        title: notifDef.title,
        body: notifDef.body,
        data: {
          type: 'festival_reminder',
          subType: 'chhath_puja',
          day,
          dayName: notifDef.dayName,
          festivalId: 'chhath_puja',
          route: '/festival-detail',
          target: 'chhath_puja',
        },
        sound: soundFile,
        priority: Notifications.AndroidNotificationPriority?.HIGH,
      },
      trigger: {
        type: 'timeInterval',
        seconds: Math.max(1, delay),
        channelId: 'default_v4',
      } as any,
    });

    console.log(`[Push] Chhath Puja Day ${day} notification scheduled (id: ${notifId})`);
    return notifId;
  } catch (e) {
    console.warn(`[Push] Failed to schedule Chhath Puja Day ${day} notification:`, e);
    return null;
  }
}

