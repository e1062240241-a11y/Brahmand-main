import * as Notifications from 'expo-notifications';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { Platform } from 'react-native';
import { NAVRATRI_DAY_NOTIFICATIONS } from '../data/navdurgaDaysData';
import { getUpcomingEkadashis, EkadashiEntry } from '../data/ekadashiCalendar';
import { detectUserMoonCity } from './karwaMoonrise';

const STORAGE_KEY = '@festival_reminders';
const EKADASHI_STORAGE_KEY = '@ekadashi_reminders';
const EKADASHI_SCHEDULE_WINDOW = 8;

export interface EkadashiReminderState {
  enabled: boolean;
  scheduledDates: string[];
  notificationIds: string[];
}

interface ReminderState {
  enabled: boolean;
  festivalDate: string;
  notificationIds: string[];
}

let remindersCache: Record<string, ReminderState> | null = null;

export async function getFestivalReminderState(festivalId: string): Promise<ReminderState | null> {
  try {
    if (remindersCache !== null) {
      return remindersCache[festivalId] || null;
    }
    const data = await AsyncStorage.getItem(STORAGE_KEY);
    remindersCache = data ? JSON.parse(data) : {};
    return remindersCache![festivalId] || null;
  } catch (e) {
    console.error('Error reading festival reminder state', e);
    return null;
  }
}

export async function getAllFestivalReminders(): Promise<Record<string, ReminderState>> {
  try {
    if (remindersCache !== null) {
      return remindersCache;
    }
    const data = await AsyncStorage.getItem(STORAGE_KEY);
    remindersCache = data ? JSON.parse(data) : {};
    return remindersCache!;
  } catch (e) {
    console.error('Error reading all festival reminders', e);
    return {};
  }
}

async function saveFestivalReminderState(festivalId: string, state: ReminderState | null) {
  try {
    const data = await AsyncStorage.getItem(STORAGE_KEY);
    const reminders = data ? JSON.parse(data) : {};
    if (state) {
      reminders[festivalId] = state;
    } else {
      delete reminders[festivalId];
    }
    remindersCache = reminders;
    await AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(reminders));
  } catch (e) {
    console.error('Error saving festival reminder state', e);
  }
}

async function scheduleLocalNotif(
  title: string,
  body: string,
  data: any,
  triggerDate: Date,
  identifier?: string
): Promise<string | null> {
  if (Platform.OS === 'web') return null;
  const now = Date.now();
  const triggerTime = triggerDate.getTime();
  const secondsFromNow = Math.max(1, Math.round((triggerTime - now) / 1000));

  // Deduplication: Cancel existing notification with the same identifier before scheduling
  if (identifier) {
    try {
      await Notifications.cancelScheduledNotificationAsync(identifier);
    } catch (_) {}
  }

  const content: Notifications.NotificationContentInput = {
    title,
    body,
    data,
    sound: __DEV__ ? true : (Platform.OS === 'ios' ? 'bell_ios.caf' : 'bell'),
    priority: Notifications.AndroidNotificationPriority.HIGH,
  };

  try {
    // 1. Try date trigger (object format expected by newer expo-notifications)
    return await Notifications.scheduleNotificationAsync({
      ...(identifier ? { identifier } : {}),
      content,
      trigger: {
        type: 'date',
        date: triggerDate,
        channelId: 'default_v4',
      } as any,
    });
  } catch (err1) {
    // 2. Fallback to timeInterval (seconds) which works consistently across all Expo versions & iOS simulators
    try {
      return await Notifications.scheduleNotificationAsync({
        ...(identifier ? { identifier } : {}),
        content,
        trigger: {
          type: 'timeInterval',
          seconds: secondsFromNow,
          repeats: false,
          channelId: 'default_v4',
        } as any,
      });
    } catch (err2) {
      console.warn('[FestivalReminders] Failed to schedule notification:', err2 || err1);
      return null;
    }
  }
}

async function scheduleNotificationsForFestival(
  festival: { id?: string; name?: string; festival_name?: string; date: string }
): Promise<string[]> {
  const festivalId = festival.id || festival.name || festival.festival_name;
  if (!festivalId || !festival.date) return [];

  const festivalName = festival.name || festival.festival_name || 'Festival';
  const festDateStr = festival.date;
  const festivalDate = new Date(`${festDateStr}T00:00:00`);
  if (isNaN(festivalDate.getTime())) return [];

  const now = new Date();
  const notificationIds: string[] = [];
  const notificationData = { type: 'festival_reminder', festivalId };

  // Check if this festival is Navratri (Sharad Navratri, Chaitra Navratri, etc.)
  const isNavratri = festivalId.toLowerCase().includes('navratri') || festivalName.toLowerCase().includes('navratri');

  // Check if this festival is Dussehra / Vijayadashami
  const isDussehra =
    festivalId.toLowerCase().includes('dussehra') ||
    festivalId.toLowerCase().includes('dasara') ||
    festivalId.toLowerCase().includes('vijaya') ||
    festivalName.toLowerCase().includes('dussehra') ||
    festivalName.toLowerCase().includes('dasara') ||
    festivalName.toLowerCase().includes('vijaya');

  // Check if this festival is Karwa Chauth
  const isKarwaChauth =
    festivalId.toLowerCase().includes('karwa') ||
    festivalId.toLowerCase().includes('karva') ||
    festivalName.toLowerCase().includes('karwa') ||
    festivalName.toLowerCase().includes('karva') ||
    festivalName.includes('करवा');

  // Check if this festival is Diwali / Deepavali
  const isDiwali =
    festivalId.toLowerCase().includes('diwali') ||
    festivalId.toLowerCase().includes('deepavali') ||
    festivalName.toLowerCase().includes('diwali') ||
    festivalName.toLowerCase().includes('deepavali') ||
    /दीपावली|दिवाली/i.test(festivalName);

  // Check if this festival is Chhath Puja
  const isChhath =
    festivalId.toLowerCase().includes('chhath') ||
    festivalName.toLowerCase().includes('chhath') ||
    /छठ/i.test(festivalName);

  if (isNavratri) {
    // Schedule dedicated Day 1 to Day 9 notifications for Navratri
    for (const dayNotif of NAVRATRI_DAY_NOTIFICATIONS) {
      const dayIndex = dayNotif.day - 1; // 0-indexed offset from start date
      const navratriDayDate = new Date(festivalDate.getTime() + dayIndex * 24 * 60 * 60 * 1000);
      
      // Morning notification at 8:00 AM on each of the 9 days
      const morningTrigger = new Date(navratriDayDate.getTime());
      morningTrigger.setHours(8, 0, 0, 0);

      const navratriNotifData = {
        type: 'festival_reminder',
        festivalId,
        navratriDay: dayNotif.day,
        route: '/festivals',
      };

      if (morningTrigger > now) {
        const id = await scheduleLocalNotif(
          dayNotif.title,
          dayNotif.body,
          navratriNotifData,
          morningTrigger,
          `navratri_${festivalId}_day_${dayNotif.day}_${festDateStr}`
        );
        if (id) notificationIds.push(id);
      } else {
        // If today is this specific Navratri day and 8 AM has passed but day is not over
        const isCurrentDay = now.toDateString() === navratriDayDate.toDateString();
        if (isCurrentDay && now.getHours() < 22) {
          const immediateTrigger = new Date(now.getTime() + 10 * 1000); // 10s from now
          const id = await scheduleLocalNotif(
            dayNotif.title,
            dayNotif.body,
            navratriNotifData,
            immediateTrigger,
            `navratri_${festivalId}_day_${dayNotif.day}_today`
          );
          if (id) notificationIds.push(id);
        }
      }
    }
  } else if (isDussehra) {
    // Specialized Dussehra / Vijayadashami & Shami Leaf notifications
    const dussehraNotifData = {
      type: 'festival_reminder',
      subType: 'shami_leaf',
      festivalId,
      route: '/festival-detail',
      target: 'shami_leaf',
    };

    // 1. Eve before Dussehra - Evening (7:30 PM)
    const dayBeforeEve = new Date(festivalDate.getTime() - 24 * 60 * 60 * 1000);
    dayBeforeEve.setHours(19, 30, 0, 0);
    if (dayBeforeEve > now) {
      const id = await scheduleLocalNotif(
        '🌿 कल है पावन विजयादशमी (दशहरा)!',
        'अधर्म पर धर्म की विजय का महापर्व! जानिए शमी पूजन का रहस्य व अपने प्रियजनों को सुवर्ण शमी पत्र भेजने की तैयारी करें।',
        dussehraNotifData,
        dayBeforeEve,
        `fest_${festivalId}_eve_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 2. Dussehra Morning - 7:30 AM (Traditional Marathi Greeting & Shami Leaf Wishing)
    const morning730AM = new Date(festivalDate.getTime());
    morning730AM.setHours(7, 30, 0, 0);
    if (morning730AM > now) {
      const id = await scheduleLocalNotif(
        '🌿 सोनं घ्या, सोन्यासारखे राहा! शुभ विजयादशमी',
        'दशहरे के इस पावन पर्व पर अपने परिजनों और मित्रों को पवित्र सुवर्ण शमी पत्र (Virtual Shami Leaf) भेजें और शुभकामनाएं बांटें!',
        dussehraNotifData,
        morning730AM,
        `fest_${festivalId}_morning_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 3. Dussehra Afternoon/Aparahna Puja & Leaf Exchange - 1:30 PM
    const afternoon130PM = new Date(festivalDate.getTime());
    afternoon130PM.setHours(13, 30, 0, 0);
    if (afternoon130PM > now) {
      const id = await scheduleLocalNotif(
        '🍃 विजया मुहूर्त: सुवर्ण शमी पत्र साझा करें',
        '॥ शमी शमयेते पापम् ॥ अपनों के साथ साझा करें सुख, शांति और सौभाग्य का प्रतीक पवित्र शमी पत्र।',
        dussehraNotifData,
        afternoon130PM,
        `fest_${festivalId}_afternoon_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 4. Dussehra Evening - 6:00 PM (Ravan Dahan & Joyous Celebrations)
    const evening6PM = new Date(festivalDate.getTime());
    evening6PM.setHours(18, 0, 0, 0);
    if (evening6PM > now) {
      const id = await scheduleLocalNotif(
        '🏹 विजय का पावन पर्व: जय श्री राम!',
        'बुराई पर अच्छाई की विजय! अपनों के जीवन में लाएं खुशियों की रोशनी — सप्रेम भेंट करें वर्चुअल शमी पत्र।',
        dussehraNotifData,
        evening6PM,
        `fest_${festivalId}_evening_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 5. Fallback Immediate Trigger if reminder toggled on Dussehra day or eve
    const isTomorrow = now.toDateString() === new Date(festivalDate.getTime() - 24 * 60 * 60 * 1000).toDateString();
    const isToday = now.toDateString() === festivalDate.toDateString();

    if ((isTomorrow || isToday) && notificationIds.length === 0) {
      const festivalEnd = new Date(festivalDate.getTime());
      festivalEnd.setHours(23, 59, 59, 999);

      if (now < festivalEnd) {
        const immediateTrigger = new Date(now.getTime() + 10 * 1000); // 10s from now
        const id = await scheduleLocalNotif(
          '🌿 सोनं घ्या, सोन्यासारखे राहा! शुभ विजयादशमी',
          'विजयादशमी की हार्दिक शुभकामनाएं! अपने परिजनों संग पवित्र वर्चुअल शमी पत्र साझा करें और खुशियां फैलाएं।',
          dussehraNotifData,
          immediateTrigger,
          `fest_${festivalId}_immediate_${now.toDateString()}`
        );
        if (id) notificationIds.push(id);
      }
    }
  } else if (isKarwaChauth) {
    // Specialized Karwa Chauth hooks: 1. Pre-Dawn Sargi, 2. Evening Puja/Katha Muhurat, 3. Dynamic City Moonrise & Arghya
    const karwaNotifData = {
      type: 'festival_reminder',
      subType: 'karwa_chauth',
      festivalId,
      route: '/festival-detail',
      target: 'karwa',
    };

    // 1. Pre-Dawn Sargi - 04:30 AM (Sargi window: 04:45 AM - 05:35 AM)
    const sargi430AM = new Date(festivalDate.getTime());
    sargi430AM.setHours(4, 30, 0, 0);
    if (sargi430AM > now) {
      const id = await scheduleLocalNotif(
        '🌅 शुभ ब्रह्म मुहूर्त: सरगी का समय',
        'करवा चौथ के पावन निर्जला व्रत की शुरुआत करें सास द्वारा दी गई सरगी व जल ग्रहण करके। अपने परिवार व सहेलियों को भी सरगी की शुभकामनाएं भेजें! 🌸',
        karwaNotifData,
        sargi430AM,
        `fest_${festivalId}_sargi_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 2. Evening Puja & Vrat Katha Muhurat - 05:30 PM (Muhurat: 05:43 PM - 07:01 PM)
    const evening530PM = new Date(festivalDate.getTime());
    evening530PM.setHours(17, 30, 0, 0);
    if (evening530PM > now) {
      const id = await scheduleLocalNotif(
        '🪔 शुभ पूजा मुहूर्त: करवा चौथ व्रत कथा',
        'संध्या पूजन का शुभ मुहूर्त (5:43 PM - 7:01 PM) शुरू हो रहा है। शिव-पार्वती पूजन करें, कथा सुनें व परिवार और मित्रों संग पावन शुभकामनाएं साझा करें! ✨',
        karwaNotifData,
        evening530PM,
        `fest_${festivalId}_katha_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 3. Moonrise, Arghya & Vrat Paran - Dynamic city moonrise time (or 08:09 PM Delhi default)
    let moonriseHour = 20;
    let moonriseMinute = 9;
    let userCityName = 'आपके शहर';

    try {
      const detectedCity = await detectUserMoonCity();
      if (detectedCity) {
        moonriseHour = detectedCity.hour ?? 20;
        moonriseMinute = detectedCity.minute ?? 9;
        userCityName = detectedCity.hindiCity?.split('/')[0]?.trim() || detectedCity.city || 'आपके शहर';
      }
    } catch (_e) {}

    const moonriseTrigger = new Date(festivalDate.getTime());
    moonriseTrigger.setHours(moonriseHour, moonriseMinute, 0, 0);

    if (moonriseTrigger > now) {
      const id = await scheduleLocalNotif(
        '🌙 चाँद निकला! चंद्र दर्शन व पावन अर्घ्य',
        `${userCityName} में चंद्र दर्शन का समय हो गया है! छलनी से चंद्र व पति का दर्शन कर अर्घ्य दें। अपनों और परिवार के साथ यह पावन क्षण व कार्ड साझा करें! 🌕`,
        karwaNotifData,
        moonriseTrigger,
        `fest_${festivalId}_moonrise_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 4. Fallback Immediate Trigger if reminder toggled on Karwa Chauth day or eve & times passed
    const isTomorrow = now.toDateString() === new Date(festivalDate.getTime() - 24 * 60 * 60 * 1000).toDateString();
    const isToday = now.toDateString() === festivalDate.toDateString();

    if ((isTomorrow || isToday) && notificationIds.length === 0) {
      const festivalEnd = new Date(festivalDate.getTime());
      festivalEnd.setHours(23, 59, 59, 999);

      if (now < festivalEnd) {
        const immediateTrigger = new Date(now.getTime() + 10 * 1000); // 10s from now
        const id = await scheduleLocalNotif(
          '🌙 शुभ करवा चौथ!',
          'करवा चौथ की पावन मंगलकामनाएं! अपने परिजनों व मित्रों के साथ पावन शुभकामना कार्ड साझा करें और खुशियां बांटें। 🌸',
          karwaNotifData,
          immediateTrigger,
          `fest_${festivalId}_immediate_${now.toDateString()}`
        );
        if (id) notificationIds.push(id);
      }
    }
  } else if (isDiwali) {
    // Specialized Diwali & Deepavali reminders with wishing card prompt
    const diwaliNotifData = {
      type: 'festival_reminder',
      subType: 'diwali_wish',
      festivalId,
      route: '/festival-detail',
      target: 'diwali',
    };

    // 1. Eve of Diwali - Evening (7:30 PM)
    const dayBeforeEve = new Date(festivalDate.getTime() - 24 * 60 * 60 * 1000);
    dayBeforeEve.setHours(19, 30, 0, 0);
    if (dayBeforeEve > now) {
      const id = await scheduleLocalNotif(
        '🪔 कल है प्रकाश पर्व दीपावली!',
        'माँ महालक्ष्मी, माँ सरस्वती व गणेश जी के पूजन की तैयारी करें व अपनों को शुभ दीपावली कार्ड भेजने की तैयारी करें।',
        diwaliNotifData,
        dayBeforeEve,
        `fest_${festivalId}_eve_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 2. Diwali Morning - 7:30 AM (Diwali Wishing Card Sharing)
    const morning730AM = new Date(festivalDate.getTime());
    morning730AM.setHours(7, 30, 0, 0);
    if (morning730AM > now) {
      const id = await scheduleLocalNotif(
        '🪔 शुभ दीपावली! अपनों को भेजें पावन शुभकामना कार्ड',
        'माँ महालक्ष्मी, माँ सरस्वती व भगवान गणेश जी का आशीर्वाद पाएं! अपने परिजनों व मित्रों संग सुंदर शुभकामना कार्ड साझा करें। ✨',
        diwaliNotifData,
        morning730AM,
        `fest_${festivalId}_morning_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 3. Diwali Evening - 5:30 PM (Lakshmi Puja Muhurat & Deep Daan)
    const evening530PM = new Date(festivalDate.getTime());
    evening530PM.setHours(17, 30, 0, 0);
    if (evening530PM > now) {
      const id = await scheduleLocalNotif(
        '✨ शुभ लक्ष्मी पूजन मुहूर्त प्रारंभ!',
        'प्रदोष काल व स्थिर वृषभ लग्न में करें माँ लक्ष्मी-गणेश पूजन! घर-आंगन में प्रज्वलित करें दिव्य दीप व खुशियां बांटें। 🪔',
        diwaliNotifData,
        evening530PM,
        `fest_${festivalId}_evening_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 4. Fallback Immediate Trigger if reminder toggled on Diwali day or eve
    const isTomorrow = now.toDateString() === new Date(festivalDate.getTime() - 24 * 60 * 60 * 1000).toDateString();
    const isToday = now.toDateString() === festivalDate.toDateString();

    if ((isTomorrow || isToday) && notificationIds.length === 0) {
      const festivalEnd = new Date(festivalDate.getTime());
      festivalEnd.setHours(23, 59, 59, 999);

      if (now < festivalEnd) {
        const immediateTrigger = new Date(now.getTime() + 10 * 1000); // 10s from now
        const id = await scheduleLocalNotif(
          '🪔 शुभ दीपावली की पावन मंगलकामनाएं!',
          'दीपावली की हार्दिक शुभकामनाएं! अपने परिजनों संग पवित्र शुभकामना कार्ड साझा करें और खुशियां फैलाएं। ✨',
          diwaliNotifData,
          immediateTrigger,
          `fest_${festivalId}_immediate_${now.toDateString()}`
        );
        if (id) notificationIds.push(id);
      }
    }
  } else if (isChhath) {
    // Specialized 4-Day Chhath Puja Mahaparv hooks:
    // Day 1: Nahay Khay, Day 2: Kharna, Day 3: Sandhya Arghya, Day 4: Usha Arghya
    const chhathNotifData = {
      type: 'festival_reminder',
      subType: 'chhath_puja',
      festivalId,
      route: '/festival-detail',
      target: 'chhath_puja',
    };

    // Main Sandhya Arghya date anchor (Kartik Shukla Shashthi)
    const mainDate = new Date(festivalDate.getTime());

    // Day 1 — Nahay Khay (2 days prior to Sandhya Arghya) - Morning 7:30 AM
    const day1NahayKhay = new Date(mainDate.getTime() - 2 * 24 * 60 * 60 * 1000);
    day1NahayKhay.setHours(7, 30, 0, 0);

    // Day 2 — Kharna (1 day prior to Sandhya Arghya) - Midday 11:30 AM
    const day2Kharna = new Date(mainDate.getTime() - 1 * 24 * 60 * 60 * 1000);
    day2Kharna.setHours(11, 30, 0, 0);

    // Day 3 — Sandhya Arghya (Main Shashthi Day) - Afternoon 4:30 PM (ahead of 5:59 PM sunset arghya)
    const day3SandhyaArghya = new Date(mainDate.getTime());
    day3SandhyaArghya.setHours(16, 30, 0, 0);

    // Day 4 — Usha Arghya (Day after Sandhya Arghya) - Dawn 5:30 AM (ahead of morning sunrise arghya)
    const day4UshaArghya = new Date(mainDate.getTime() + 1 * 24 * 60 * 60 * 1000);
    day4UshaArghya.setHours(5, 30, 0, 0);

    const chhathDays = [
      {
        day: 1,
        dayName: 'Nahay Khay',
        title: '🌿 छठ की शुरुआत आज से',
        body: 'आज Nahay Khay है। Brahmand पर आज की पूजा-विधि और तैयारी देखें।',
        triggerDate: day1NahayKhay,
        identifier: `fest_${festivalId}_day1_nahay_khay_${festDateStr}`,
      },
      {
        day: 2,
        dayName: 'Kharna',
        title: '🌙 आज Kharna है',
        body: 'शाम की पूजा और Kharna प्रसाद की तैयारी के लिए Brahmand खोलें।',
        triggerDate: day2Kharna,
        identifier: `fest_${festivalId}_day2_kharna_${festDateStr}`,
      },
      {
        day: 3,
        dayName: 'Sandhya Arghya',
        title: '🌇 अर्घ्य का समय करीब है',
        body: 'आज सूर्यास्त के समय Sandhya Arghya है।\nआपके स्थान के अनुसार समय: 5:59 PM',
        triggerDate: day3SandhyaArghya,
        identifier: `fest_${festivalId}_day3_sandhya_arghya_${festDateStr}`,
      },
      {
        day: 4,
        dayName: 'Usha Arghya',
        title: '🌅 सूर्योदय होने वाला है',
        body: 'आज Usha Arghya के साथ छठ महापर्व का समापन होगा।',
        triggerDate: day4UshaArghya,
        identifier: `fest_${festivalId}_day4_usha_arghya_${festDateStr}`,
      },
    ];

    for (const d of chhathDays) {
      if (d.triggerDate > now) {
        const id = await scheduleLocalNotif(
          d.title,
          d.body,
          { ...chhathNotifData, day: d.day, dayName: d.dayName },
          d.triggerDate,
          d.identifier
        );
        if (id) notificationIds.push(id);
      }
    }

    // Fallback Immediate Trigger if reminder toggled during any active Chhath Puja day
    const nowDateStr = now.toDateString();
    for (const d of chhathDays) {
      if (nowDateStr === d.triggerDate.toDateString()) {
        const festivalDayEnd = new Date(d.triggerDate.getTime());
        festivalDayEnd.setHours(23, 59, 59, 999);
        if (now < festivalDayEnd && !notificationIds.some((nid) => nid.includes(`day${d.day}`))) {
          const immediateTrigger = new Date(now.getTime() + 10 * 1000); // 10s from now
          const id = await scheduleLocalNotif(
            d.title,
            d.body,
            { ...chhathNotifData, day: d.day, dayName: d.dayName },
            immediateTrigger,
            `fest_${festivalId}_immediate_day${d.day}_${nowDateStr}`
          );
          if (id) notificationIds.push(id);
        }
      }
    }
  } else {
    // 1. Day before - Morning (9:00 AM)
    const dayBefore9AM = new Date(festivalDate.getTime() - 24 * 60 * 60 * 1000);
    dayBefore9AM.setHours(9, 0, 0, 0);
    if (dayBefore9AM > now) {
      const id = await scheduleLocalNotif(
        `🪔 Tomorrow: ${festivalName}`,
        `Get ready! ${festivalName} begins tomorrow.`,
        notificationData,
        dayBefore9AM,
        `fest_${festivalId}_eve_morning_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 2. Day before - Evening (8:00 PM)
    const dayBefore8PM = new Date(festivalDate.getTime() - 24 * 60 * 60 * 1000);
    dayBefore8PM.setHours(20, 0, 0, 0);
    if (dayBefore8PM > now) {
      const id = await scheduleLocalNotif(
        `🪔 Tomorrow: ${festivalName}`,
        `Reminder: ${festivalName} is tomorrow!`,
        notificationData,
        dayBefore8PM,
        `fest_${festivalId}_eve_night_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 3. Festival Day - Morning (8:00 AM)
    const festivalDay8AM = new Date(festivalDate.getTime());
    festivalDay8AM.setHours(8, 0, 0, 0);
    if (festivalDay8AM > now) {
      const id = await scheduleLocalNotif(
        `🪔 Today is ${festivalName}!`,
        `Wishing you a joyful and blessed ${festivalName}!`,
        notificationData,
        festivalDay8AM,
        `fest_${festivalId}_day_morning_${festDateStr}`
      );
      if (id) notificationIds.push(id);
    }

    // 4. Fallback Trigger (Immediate alert if festival is tomorrow/today & pre-scheduled times passed)
    const isTomorrow = now.toDateString() === new Date(festivalDate.getTime() - 24 * 60 * 60 * 1000).toDateString();
    const isToday = now.toDateString() === festivalDate.toDateString();

    if ((isTomorrow || isToday) && notificationIds.length === 0) {
      const festivalEnd = new Date(festivalDate.getTime());
      festivalEnd.setHours(23, 59, 59, 999);

      if (now < festivalEnd) {
        const dateKey = now.toDateString();
        const sentKey = `@fest_notif_sent_${festivalId}_${dateKey}`;
        const alreadySent = await AsyncStorage.getItem(sentKey);

        if (!alreadySent) {
          await AsyncStorage.setItem(sentKey, 'true');
          const immediateTrigger = new Date(now.getTime() + 10 * 1000); // 10s from now
          const id = await scheduleLocalNotif(
            `🪔 ${isToday ? 'Today' : 'Tomorrow'} is ${festivalName}!`,
            `Don't miss out! ${festivalName} ${isToday ? 'is today' : 'begins tomorrow'}.`,
            notificationData,
            immediateTrigger,
            `fest_${festivalId}_immediate_${dateKey}`
          );
          if (id) notificationIds.push(id);
        }
      }
    }
  }

  return notificationIds;
}

export async function toggleFestivalReminder(
  festival: { id?: string; name?: string; festival_name?: string; date: string }
): Promise<boolean> {
  const festivalId = festival.id || festival.name || festival.festival_name;
  if (!festivalId) return false;

  const { status: existingStatus } = await Notifications.getPermissionsAsync();
  let finalStatus = existingStatus;
  if (existingStatus !== 'granted') {
    const { status } = await Notifications.requestPermissionsAsync();
    finalStatus = status;
  }
  
  if (finalStatus !== 'granted') {
    throw new Error('Permission not granted');
  }

  const currentState = await getFestivalReminderState(festivalId);

  if (currentState && currentState.enabled) {
    for (const notifId of currentState.notificationIds) {
      try {
        await Notifications.cancelScheduledNotificationAsync(notifId);
      } catch (_) {}
    }
    await saveFestivalReminderState(festivalId, null);
    return false;
  }

  const notificationIds = await scheduleNotificationsForFestival(festival);

  if (notificationIds.length === 0) {
    throw new Error('Reminder times have already passed for this festival.');
  }

  await saveFestivalReminderState(festivalId, {
    enabled: true,
    festivalDate: festival.date,
    notificationIds
  });

  return true;
}

export async function syncFestivalReminders(festivals: any[]) {
  if (Platform.OS === 'web') return;
  try {
    const { status } = await Notifications.getPermissionsAsync();
    if (status !== 'granted') return;

    const data = await AsyncStorage.getItem(STORAGE_KEY);
    const reminders = data ? JSON.parse(data) : {};
    let changed = false;
    const now = new Date();

    for (const festival of festivals) {
      const festivalId = festival.id || festival.name || festival.festival_name;
      if (!festivalId || !festival.date) continue;

      const festDateStr = festival.date;
      const festivalDate = new Date(`${festDateStr}T00:00:00`);
      if (isNaN(festivalDate.getTime())) continue;

      // Skip past festivals (for Navratri, festival spans 10 days including Dussehra)
      const isNav = (festivalId || '').toLowerCase().includes('navratri') || (festival.name || festival.festival_name || '').toLowerCase().includes('navratri');
      const festivalEnd = new Date(festivalDate.getTime() + (isNav ? 10 * 24 * 60 * 60 * 1000 : 0));
      festivalEnd.setHours(23, 59, 59, 999);
      if (now > festivalEnd) {
        if (reminders[festivalId]) {
          delete reminders[festivalId];
          changed = true;
        }
        continue;
      }

      const existing = reminders[festivalId];
      if (!existing || existing.festivalDate !== festDateStr) {
        if (existing?.notificationIds) {
          for (const notifId of existing.notificationIds) {
            try { await Notifications.cancelScheduledNotificationAsync(notifId); } catch (_) {}
          }
        }
        const notificationIds = await scheduleNotificationsForFestival(festival);
        if (notificationIds.length > 0) {
          reminders[festivalId] = {
            enabled: true,
            festivalDate: festDateStr,
            notificationIds
          };
          changed = true;
        }
      }
    }

    if (changed) {
      await AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(reminders));
    }
  } catch (e) {
    console.error('Error syncing festival reminders', e);
  }
}

export async function toggleAllFestivals(
  festivals: any[],
  enableAll: boolean
): Promise<void> {
  const { status: existingStatus } = await Notifications.getPermissionsAsync();
  let finalStatus = existingStatus;
  if (existingStatus !== 'granted') {
    const { status } = await Notifications.requestPermissionsAsync();
    finalStatus = status;
  }
  if (finalStatus !== 'granted') {
    throw new Error('Permission not granted');
  }

  const allReminders = await getAllFestivalReminders();

  if (!enableAll) {
    for (const key in allReminders) {
      for (const notifId of allReminders[key].notificationIds) {
        try { await Notifications.cancelScheduledNotificationAsync(notifId); } catch (_) {}
      }
    }
    await AsyncStorage.setItem(STORAGE_KEY, JSON.stringify({}));
    return;
  }

  let changed = false;

  for (const festival of festivals) {
    const festivalId = festival.id || festival.name || festival.festival_name;
    if (!festivalId) continue;

    const notificationIds = await scheduleNotificationsForFestival(festival);
    if (notificationIds.length > 0) {
      allReminders[festivalId] = {
        enabled: true,
        festivalDate: festival.date,
        notificationIds
      };
      changed = true;
    }
  }

  if (changed) {
    await AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(allReminders));
  }
}

// ============================================================================
// EKADASHI VRAT REMINDERS (24–25 Ekadashis/year)
// ============================================================================

let ekadashiReminderCache: EkadashiReminderState | null = null;

export async function getEkadashiReminderState(): Promise<EkadashiReminderState> {
  try {
    if (ekadashiReminderCache !== null) {
      return ekadashiReminderCache;
    }
    const raw = await AsyncStorage.getItem(EKADASHI_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      ekadashiReminderCache = {
        enabled: Boolean(parsed?.enabled),
        scheduledDates: Array.isArray(parsed?.scheduledDates) ? parsed.scheduledDates : [],
        notificationIds: Array.isArray(parsed?.notificationIds) ? parsed.notificationIds : [],
      };
      return ekadashiReminderCache;
    }
  } catch (e) {
    console.warn('[EkadashiReminders] Failed to read state:', e);
  }
  const empty: EkadashiReminderState = { enabled: false, scheduledDates: [], notificationIds: [] };
  ekadashiReminderCache = empty;
  return empty;
}

async function saveEkadashiReminderState(state: EkadashiReminderState): Promise<void> {
  ekadashiReminderCache = state;
  try {
    await AsyncStorage.setItem(EKADASHI_STORAGE_KEY, JSON.stringify(state));
  } catch (e) {
    console.warn('[EkadashiReminders] Failed to save state:', e);
  }
}

async function scheduleSingleEkadashi(
  entry: EkadashiEntry,
  isHindi: boolean
): Promise<string[]> {
  const ekDate = new Date(`${entry.date}T00:00:00`);
  if (isNaN(ekDate.getTime())) return [];

  const now = new Date();
  const ids: string[] = [];
  const notifData = {
    type: 'festival_reminder',
    subType: 'ekadashi',
    ekadashiId: entry.id,
    route: '/festivals',
  };

  const titleName = isHindi ? entry.nameHi : entry.name;
  const pakshaText = isHindi
    ? `${entry.lunarMonthHi} ${entry.paksha === 'Shukla' ? 'शुक्ल' : 'कृष्ण'} पक्ष`
    : `${entry.lunarMonth} ${entry.paksha} Paksha`;

  // 1. Dashami Eve (Day before Ekadashi at 8:00 PM)
  const eve8PM = new Date(ekDate.getTime() - 24 * 60 * 60 * 1000);
  eve8PM.setHours(20, 0, 0, 0);
  if (eve8PM > now) {
    const id = await scheduleLocalNotif(
      isHindi ? `🙏 कल है ${titleName}` : `🙏 Tomorrow is ${titleName}`,
      isHindi
        ? `दशमी नियम का पालन करें — कल ${pakshaText} एकादशी व्रत है।`
        : `Prepare for ${pakshaText} fasting tomorrow — ${entry.significance}`,
      notifData,
      eve8PM,
      `ekadashi_eve_${entry.date}`
    );
    if (id) ids.push(id);
  }

  // 2. Ekadashi Morning (6:30 AM)
  const morning630AM = new Date(ekDate.getTime());
  morning630AM.setHours(6, 30, 0, 0);
  if (morning630AM > now) {
    const id = await scheduleLocalNotif(
      isHindi ? `🪷 पावन ${titleName}` : `🪷 Sacred ${titleName} Today`,
      isHindi
        ? `ॐ नमो भगवते वासुदेवाय 🙏 आज ${pakshaText} एकादशी व्रत है।`
        : `Om Namo Bhagavate Vasudevaya 🙏 Observe ${pakshaText} Ekadashi Vrat today.`,
      notifData,
      morning630AM,
      `ekadashi_day_${entry.date}`
    );
    if (id) ids.push(id);
  }

  // 3. Immediate fallback if enabled on Dashami eve (after 8 PM) or Ekadashi day (after 6:30 AM, before 10 PM)
  const isToday = now.toDateString() === ekDate.toDateString();
  const isTomorrow = now.toDateString() === new Date(ekDate.getTime() - 24 * 60 * 60 * 1000).toDateString();
  if ((isToday || isTomorrow) && ids.length === 0 && now.getHours() < 22) {
    const immediateTrigger = new Date(now.getTime() + 10 * 1000);
    const id = await scheduleLocalNotif(
      isToday
        ? (isHindi ? `🪷 पावन ${titleName}` : `🪷 Today is ${titleName}`)
        : (isHindi ? `🙏 कल है ${titleName}` : `🙏 Tomorrow is ${titleName}`),
      isHindi
        ? `${pakshaText} एकादशी — ${entry.significanceHi}`
        : `${pakshaText} Ekadashi — ${entry.significance}`,
      notifData,
      immediateTrigger,
      `ekadashi_immediate_${entry.date}`
    );
    if (id) ids.push(id);
  }

  return ids;
}

export async function toggleEkadashiReminders(isHindi: boolean = false): Promise<boolean> {
  const { status: existingStatus } = await Notifications.getPermissionsAsync();
  let finalStatus = existingStatus;
  if (existingStatus !== 'granted') {
    const { status } = await Notifications.requestPermissionsAsync();
    finalStatus = status;
  }
  if (finalStatus !== 'granted') {
    throw new Error('Permission not granted');
  }

  const current = await getEkadashiReminderState();
  if (current.enabled) {
    for (const notifId of current.notificationIds) {
      try {
        await Notifications.cancelScheduledNotificationAsync(notifId);
      } catch (_) {}
    }
    await saveEkadashiReminderState({
      enabled: false,
      scheduledDates: [],
      notificationIds: [],
    });
    return false;
  }

  const upcoming = getUpcomingEkadashis(new Date(), EKADASHI_SCHEDULE_WINDOW);
  if (upcoming.length === 0) {
    throw new Error('No upcoming Ekadashi dates available.');
  }

  const allIds: string[] = [];
  const scheduledDates: string[] = [];
  for (const entry of upcoming) {
    const ids = await scheduleSingleEkadashi(entry, isHindi);
    if (ids.length > 0) {
      allIds.push(...ids);
      scheduledDates.push(entry.date);
    }
  }

  if (allIds.length === 0) {
    throw new Error('No upcoming Ekadashi notification times available.');
  }

  await saveEkadashiReminderState({
    enabled: true,
    scheduledDates,
    notificationIds: allIds,
  });
  return true;
}

export async function syncEkadashiReminders(isHindi: boolean = false): Promise<void> {
  if (Platform.OS === 'web') return;
  try {
    const current = await getEkadashiReminderState();
    if (!current.enabled) return;

    const { status } = await Notifications.getPermissionsAsync();
    if (status !== 'granted') return;

    const upcoming = getUpcomingEkadashis(new Date(), EKADASHI_SCHEDULE_WINDOW);
    const targetDates = upcoming.map((e) => e.date);
    const sameWindow =
      targetDates.length === current.scheduledDates.length &&
      targetDates.every((d, i) => d === current.scheduledDates[i]);

    if (sameWindow && current.notificationIds.length > 0) return;

    for (const notifId of current.notificationIds) {
      try {
        await Notifications.cancelScheduledNotificationAsync(notifId);
      } catch (_) {}
    }

    const allIds: string[] = [];
    const scheduledDates: string[] = [];
    for (const entry of upcoming) {
      const ids = await scheduleSingleEkadashi(entry, isHindi);
      if (ids.length > 0) {
        allIds.push(...ids);
        scheduledDates.push(entry.date);
      }
    }

    await saveEkadashiReminderState({
      enabled: true,
      scheduledDates,
      notificationIds: allIds,
    });
  } catch (e) {
    console.warn('[EkadashiReminders] Sync failed:', e);
  }
}

