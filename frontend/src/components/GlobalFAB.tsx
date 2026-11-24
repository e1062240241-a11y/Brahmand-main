// accessibility: placeholder
import React, { useState, useRef, useCallback, useEffect } from 'react';
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  Image,
  ImageBackground,
  Dimensions,
  DeviceEventEmitter,
  Alert,
  ActivityIndicator,
  Linking,
  AppState,
  Keyboard,
  Platform,
  useWindowDimensions,
  Modal,
} from 'react-native';
import Reanimated, {
  useSharedValue,
  useAnimatedStyle,
  withSpring,
  withTiming,
  withDelay,
  runOnJS,
  type SharedValue,
} from 'react-native-reanimated';
import { Gesture, GestureDetector } from 'react-native-gesture-handler';
import { Image as ExpoImage } from 'expo-image';
import { MaterialCommunityIcons , Ionicons } from '@expo/vector-icons';
import { useRouter, usePathname } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { getMySOSAlert, resolveSOSAlert, getActiveSOSAlerts, respondToSOS, reportSOSMisuse } from '../services/api';
import { useTranslation } from '../utils/i18n';
import LocationService from '../services/location';
import { useAuthStore } from '../store/authStore';
import { socketService } from '../services/socket';

interface FabMenuItemProps {
  item: any;
  animVal: SharedValue<number>;
  x: number;
  y: number;
  itemSize: number;
  itemRadius: number;
  isDisabled: boolean;
  label: string;
  onPress: () => void;
}

const FabMenuItem: React.FC<FabMenuItemProps> = React.memo(({
  item,
  animVal,
  x,
  y,
  itemSize,
  itemRadius,
  isDisabled,
  label,
  onPress,
}) => {
  const animatedStyle = useAnimatedStyle(() => ({
    transform: [{ scale: animVal.value }],
    opacity: isDisabled ? 0.35 : animVal.value,
  }));

  return (
    <Reanimated.View
      style={[
        fabStyles.menuItem,
        {
          left: x - 15,
          top: y,
        },
        animatedStyle,
      ]}
    >
      <TouchableOpacity
        style={fabStyles.menuItemButton}
        activeOpacity={0.8}
        accessibilityRole="button"
        accessibilityLabel={label}
        disabled={isDisabled}
        onPress={onPress}
      >
        <ImageBackground 
          source={require('../../assets/images/tab-bar/back.webp')} 
          style={{ width: itemSize, height: itemSize, justifyContent: 'center', alignItems: 'center', borderRadius: itemRadius, overflow: 'hidden' }} 
          imageStyle={{ borderRadius: itemRadius, resizeMode: 'cover' }}
        >
          {item.key === 'myKrishna' ? (
            <ExpoImage source={require('../../assets/images/tab-bar/my_krishna.webp')} style={{ width: 48, height: 48 }} contentFit="contain" />
          ) : item.key === 'festival' ? (
            <Image source={{ uri: 'https://brahmandfeed23.b-cdn.net/assets/custom_festival_icon_2.webp' }} style={{ width: 36, height: 36 }} resizeMode="contain" />
          ) : item.key === 'kundli' ? (
            <Image source={require('../../assets/images/tab-bar/hand_eye_phosphor.webp')} style={{ width: 36, height: 36 }} resizeMode="contain" />
          ) : item.key === 'brahmandPassport' ? (
            <Image source={{ uri: 'https://brahmandfeed23.b-cdn.net/assets/custom_passport_icon.webp' }} style={{ width: 48, height: 48 }} resizeMode="contain" />
          ) : item.key === 'panchang' ? (
            <Image source={{ uri: 'https://brahmandfeed23.b-cdn.net/assets/panchang_icon_3.webp' }} style={{ width: 34, height: 34 }} resizeMode="contain" />
          ) : item.key === 'brahmandLibrary' ? (
            <Image source={{ uri: 'https://brahmandfeed23.b-cdn.net/assets/library_icon_3.webp' }} style={{ width: 34, height: 34 }} resizeMode="contain" />
          ) : (
            <Ionicons name={item.icon as any} size={28} color="#FFF" />
          )}
        </ImageBackground>
      </TouchableOpacity>
      <Text style={[fabStyles.menuItemLabel, isDisabled && { color: '#FFF' }]}>
        {label}
      </Text>
    </Reanimated.View>
  );
});

const FabCenterButton: React.FC<{ animVal: SharedValue<number>; onPress: () => void }> = React.memo(({ animVal, onPress }) => {
  const animatedStyle = useAnimatedStyle(() => ({
    transform: [{ scale: animVal.value }],
    opacity: animVal.value,
  }));

  return (
    <Reanimated.View
      style={[
        fabStyles.centerButton,
        animatedStyle,
      ]}
    >
      <TouchableOpacity
        style={fabStyles.centerButtonOuterRing}
        activeOpacity={0.85}
        onPress={onPress}
      >
        <View style={fabStyles.sosRedButton}>
          <Text style={fabStyles.sosRedText}>SOS</Text>
        </View>
      </TouchableOpacity>
      <Text style={fabStyles.centerLabel}>SOS</Text>
    </Reanimated.View>
  );
});

export function GlobalFAB() {
  const { width: windowWidth } = useWindowDimensions();
  const scaleFactor = Platform.OS === 'android' ? Math.min(1, (windowWidth * 0.95) / 360) : 1;

  const router = useRouter();
  const pathname = usePathname();
  const insets = useSafeAreaInsets();
  const [fabExpanded, setFabExpanded] = useState(false);

  // UI Thread Reanimated values
  const fabScale = useSharedValue(0);
  const fabRotation = useSharedValue(0);
  const fabItem1 = useSharedValue(0);
  const fabItem2 = useSharedValue(0);
  const fabItem3 = useSharedValue(0);
  const fabItem4 = useSharedValue(0);
  const fabItem5 = useSharedValue(0);
  const fabItem6 = useSharedValue(0);
  const fabItem7 = useSharedValue(0);
  const fabItemValues = [fabItem1, fabItem2, fabItem3, fabItem4, fabItem5, fabItem6, fabItem7];

  const translateX = useSharedValue(0);
  const translateY = useSharedValue(0);
  const startX = useSharedValue(0);
  const startY = useSharedValue(0);

  const menuAnimatedStyle = useAnimatedStyle(() => {
    const scaleVal = Platform.OS === 'android' ? fabScale.value * scaleFactor : fabScale.value;
    return {
      transform: [{ scale: scaleVal }],
      opacity: fabScale.value,
    };
  });

  const fabButtonAnimatedStyle = useAnimatedStyle(() => {
    return {
      transform: [
        { translateX: translateX.value },
        { translateY: translateY.value },
      ],
    };
  });

  const { t } = useTranslation();
  const { user } = useAuthStore();
  const [activeSOS, setActiveSOS] = useState<any>(null);
  const [nearbySOSAlerts, setNearbySOSAlerts] = useState<any[]>([]);
  const [isResponding, setIsResponding] = useState(false);
  const keyboardVisibleRef = useRef(false);
  const activeSOSRef = useRef<any>(null);
  const nearbySOSAlertsRef = useRef<any[]>([]);
  const lastLocationFetchRef = useRef(0);
  const lastKnownLocationRef = useRef<{ lat?: number; lng?: number }>({});

  const setActiveSOSIfChanged = useCallback((nextActiveSOS: any) => {
    const current = activeSOSRef.current;
    const currentKey = current ? `${current.id || ''}:${current.status || ''}:${current.responders?.length || 0}` : 'none';
    const nextKey = nextActiveSOS ? `${nextActiveSOS.id || ''}:${nextActiveSOS.status || ''}:${nextActiveSOS.responders?.length || 0}` : 'none';
    if (currentKey !== nextKey) {
      activeSOSRef.current = nextActiveSOS;
      setActiveSOS(nextActiveSOS);
    }
  }, []);

  const setNearbySOSAlertsIfChanged = useCallback((nextAlerts: any[]) => {
    const currentKey = nearbySOSAlertsRef.current.map((item) => `${item.id || ''}:${item.status || ''}`).join('|');
    const nextKey = nextAlerts.map((item) => `${item.id || ''}:${item.status || ''}`).join('|');
    if (currentKey !== nextKey) {
      nearbySOSAlertsRef.current = nextAlerts;
      setNearbySOSAlerts(nextAlerts);
    }
  }, []);

  const fabExpandedRef = useRef(fabExpanded);
  useEffect(() => {
    fabExpandedRef.current = fabExpanded;
    if (Platform.OS === 'android' && fabExpanded) {
      try {
        const NavigationBar = require('expo-navigation-bar');
        if (typeof NavigationBar.setBackgroundColorAsync === 'function') {
          NavigationBar.setBackgroundColorAsync('#00000000').catch(() => {});
        }
        if (typeof NavigationBar.setBorderColorAsync === 'function') {
          NavigationBar.setBorderColorAsync('#00000000').catch(() => {});
        }
        if (typeof NavigationBar.setStyle === 'function') {
          NavigationBar.setStyle('light');
        } else if (typeof NavigationBar.setButtonStyleAsync === 'function') {
          NavigationBar.setButtonStyleAsync('light').catch(() => {});
        }
      } catch (err) {}
    }
  }, [fabExpanded]);

  const isCheckingSOSRef = useRef(false);

  const checkSOSStatus = useCallback(async (options?: { forceLocation?: boolean }) => {
    if (AppState.currentState !== 'active') return;
    if (isCheckingSOSRef.current) return;
    isCheckingSOSRef.current = true;
    try {
      const res = await getMySOSAlert();

      let { lat, lng } = lastKnownLocationRef.current;
      const now = Date.now();
      // Throttle GPS querying to at most once per 30 seconds when expanded (or 2 minutes when collapsed) to prevent heating & lag
      const shouldRefreshLocation = Boolean(
        options?.forceLocation || 
        !lat || 
        !lng || 
        (fabExpandedRef.current && now - lastLocationFetchRef.current > 30000) || 
        now - lastLocationFetchRef.current > 120000
      );
      if (shouldRefreshLocation && !keyboardVisibleRef.current) {
        try {
          const ok = await LocationService.ensureForegroundPermission();
          if (ok) {
            const location = await LocationService.getCurrentPosition({});
            lat = location.coords.latitude;
            lng = location.coords.longitude;
            lastKnownLocationRef.current = { lat, lng };
            lastLocationFetchRef.current = now;
          }
        } catch (locErr) {
          // Silent fallback when device location is unavailable or GPS toggled off
        }
      }

      // Always fetch nearby alerts, even without location
      const params: any = { radius: 10000 };
      if (lat && lng) {
        params.lat = lat;
        params.lng = lng;
      }
      
      const nearbyRes = await getActiveSOSAlerts(params);
      const otherSOS = (nearbyRes.data || []).filter((s: any) => s.id !== res.data?.id);
      setActiveSOSIfChanged(res.data);
      setNearbySOSAlertsIfChanged(otherSOS);

    } catch (e: any) {
      if (e?.message === 'Network Error') {
        console.warn('Failed to check SOS status: Backend server is offline or unreachable');
      } else {
        console.warn('Failed to check SOS status:', e?.message || e);
      }
    } finally {
      isCheckingSOSRef.current = false;
    }
  }, [setActiveSOSIfChanged, setNearbySOSAlertsIfChanged]);

  const handleRespondToSOS = async (sosId: string) => {
    if (isResponding) return;
    setIsResponding(true);
    try {
      await respondToSOS(sosId, 'coming');
      const sos = nearbySOSAlerts.find(s => s.id === sosId);
      if (sos?.latitude && sos?.longitude) {
        await Linking.openURL(`https://maps.google.com/?q=${sos.latitude},${sos.longitude}`);
      }
      Alert.alert('Dhanyawad!', 'The creator has been notified that you are on the way.');
    } catch (error: any) {
      Alert.alert('Error', error.response?.data?.detail || 'Failed to respond to SOS');
    } finally {
      setIsResponding(false);
    }
  };

  const handleReportMisuse = (sosId: string) => {
    Alert.alert(
      t('language') === 'hi' ? 'दुरुपयोग की रिपोर्ट करें' : 'Report Misuse',
      t('language') === 'hi'
        ? 'कृपया इस SOS अनुरोध की रिपोर्ट करने का कारण चुनें:'
        : 'Please select a reason for reporting this SOS request:',
      [
        { text: t('language') === 'hi' ? 'रद्द करें' : 'Cancel', style: 'cancel' },
        {
          text: t('language') === 'hi' ? 'झूठी आपात स्थिति' : 'False Emergency',
          onPress: () => submitReport(sosId, 'False Emergency')
        },
        {
          text: t('language') === 'hi' ? 'शरारत अनुरोध' : 'Prank Request',
          onPress: () => submitReport(sosId, 'Prank Request')
        },
        {
          text: t('language') === 'hi' ? 'सहायता की आवश्यकता नहीं है' : 'No Assistance Needed',
          onPress: () => submitReport(sosId, 'No Assistance Needed')
        },
        {
          text: t('language') === 'hi' ? 'गलत जानकारी' : 'Wrong Information',
          onPress: () => submitReport(sosId, 'Wrong Information')
        },
        {
          text: t('language') === 'hi' ? 'अन्य' : 'Other',
          onPress: () => submitReport(sosId, 'Other')
        }
      ],
      { cancelable: true }
    );
  };

  const submitReport = async (sosId: string, reason: string) => {
    try {
      await reportSOSMisuse(sosId, reason);
      Alert.alert(
        t('language') === 'hi' ? 'सफलता' : 'Success',
        t('language') === 'hi'
          ? 'इस SOS को सफलतापूर्वक रिपोर्ट कर दिया गया है।'
          : 'This SOS alert has been reported successfully.'
      );
    } catch (error: any) {
      Alert.alert('Error', error.response?.data?.detail || 'Failed to report misuse');
    }
  };

  useEffect(() => {
    if (Platform.OS !== 'android') return;
    const showSubscription = Keyboard.addListener('keyboardDidShow', () => {
      keyboardVisibleRef.current = true;
    });
    const hideSubscription = Keyboard.addListener('keyboardDidHide', () => {
      keyboardVisibleRef.current = false;
    });
    return () => {
      showSubscription.remove();
      hideSubscription.remove();
    };
  }, []);

  // Seed an optimistic SOS card instantly from a background notification payload
  // so the user sees the SOS interface without waiting for GPS + network calls.
  // Declared as a plain function (not useCallback) so it is hoisted and safe to
  // reference from the effects below regardless of declaration order.
  function handlePendingSOS() {
    const pendingSOS = (window as any).__PENDING_SOS;
    if (!pendingSOS) return;

    (window as any).__PENDING_SOS = null;

    const optimisticSOS: any = {
      id: pendingSOS.sos_id,
      sos_id: pendingSOS.sos_id,
      creator_name: pendingSOS.creator_name || 'Unknown',
      user_name: pendingSOS.creator_name || 'Unknown',
      emergency_type: pendingSOS.sos_type || 'emergency',
      micro_location: pendingSOS.micro_location || 'Nearby location',
      latitude: parseFloat(pendingSOS.latitude),
      longitude: parseFloat(pendingSOS.longitude),
      phone: pendingSOS.phone || '',
      creator_phone: pendingSOS.phone || '',
      phone_number: pendingSOS.phone || '',
      responders: [],
      distance: 0,
      _optimistic: true,
    };
    setNearbySOSAlertsIfChanged([optimisticSOS]);

    expandFab(true);
    checkSOSStatus();
  }

  // Listen for Realtime SOS events (Sockets + Foreground transitions)
  useEffect(() => {
    if (!user?.id) return;

    checkSOSStatus({ forceLocation: true });

    const handleSOSAlert = () => {
      checkSOSStatus();
    };
    const handleSOSResponse = () => {
      checkSOSStatus();
    };
    const handleSOSResolved = () => {
      checkSOSStatus();
    };

    socketService.onEvent('sos_alert', handleSOSAlert);
    socketService.onEvent('sos_response', handleSOSResponse);
    socketService.onEvent('sos_resolved', handleSOSResolved);

    const appStateSub = AppState.addEventListener('change', (nextState) => {
      if (nextState === 'active') {
        if (!keyboardVisibleRef.current) {
          // App resumed from background — handle a pending SOS notification
          // first (seeds optimistic card instantly), then refresh full status.
          handlePendingSOS();
          checkSOSStatus({ forceLocation: true });
        }
      }
    });

    return () => {
      appStateSub.remove();
      socketService.offEvent('sos_alert', handleSOSAlert);
      socketService.offEvent('sos_response', handleSOSResponse);
      socketService.offEvent('sos_resolved', handleSOSResolved);
    };
  }, [checkSOSStatus, user?.id]);

  useEffect(() => {
    const sub = DeviceEventEmitter.addListener('open_sos_modal', () => {
      expandFab(true);
      checkSOSStatus();
    });

    // Check for pending SOS from background notification.
    // This effect runs on mount (cold start) — the AppState 'active' listener
    // above also calls this when the app was already running in the background.
    handlePendingSOS();

    return () => sub.remove();
  }, []);

  const handleResolveActiveSOS = async (status: 'resolved' | 'cancelled') => {
    if (!activeSOS?.id) return;
    if (status === 'cancelled') {
      try {
        await resolveSOSAlert(activeSOS.id, status);
        setActiveSOS(null);
      } catch (error: any) {
        Alert.alert('Error', error.response?.data?.detail || 'Failed to cancel SOS');
      }
      return;
    }
    Alert.alert(
      'Help Received',
      'Confirm this action?',
      [
        { text: 'No', style: 'cancel' },
        { text: 'Yes', onPress: async () => {
            try {
              await resolveSOSAlert(activeSOS.id, status);
              setActiveSOS(null);
            } catch (error) {}
          }
        }
      ]
    );
  };

  const panGesture = Gesture.Pan()
    .onStart(() => {
      startX.value = translateX.value;
      startY.value = translateY.value;
    })
    .onUpdate((event) => {
      translateX.value = startX.value + event.translationX;
      translateY.value = startY.value + event.translationY;
    });

  const expandFab = useCallback((toOpen: boolean) => {
    setFabExpanded(toOpen);
    if (toOpen) {
      fabScale.value = withSpring(1, { damping: 12, stiffness: 120 });
      fabRotation.value = withTiming(1, { duration: 300 });
      fabItemValues.forEach((val, i) => {
        val.value = withDelay(i * 40, withSpring(1, { damping: 10, stiffness: 110 }));
      });
    } else {
      fabScale.value = withTiming(0, { duration: 200 });
      fabRotation.value = withTiming(0, { duration: 200 });
      fabItemValues.forEach((val) => {
        val.value = withTiming(0, { duration: 150 });
      });
    }
  }, [fabScale, fabRotation, fabItemValues]);

  const toggleFab = useCallback(() => {
    expandFab(!fabExpanded);
  }, [fabExpanded, expandFab]);



  // Do not show FAB on authentication screens, library, festivals, or legal/terms/privacy screens
  if (
    !pathname ||
    pathname === '/' ||
    pathname === '/index' ||
    pathname.startsWith('/auth') ||
    pathname === '/privacy-policy' ||
    pathname === '/shravan-paath' ||
    pathname.includes('shravan-paath') ||
    pathname.includes('katha') ||
    pathname.includes('library') ||
    pathname.startsWith('/library') ||
    pathname.includes('privacy') ||
    pathname.includes('terms') ||
    pathname.includes('guidelines') ||
    pathname.includes('festival-section-detail') ||
    pathname.includes('festival-detail')
  ) {
    return null;
  }

  return (
    <>
      {/* ─── Floating Action Button (FAB) Modal Overlay ─── */}
      <Modal
        visible={fabExpanded}
        transparent
        animationType="fade"
        statusBarTranslucent
        navigationBarTranslucent
        onRequestClose={toggleFab}
      >
        <TouchableOpacity
          style={fabStyles.overlay}
          activeOpacity={1}
          onPress={toggleFab}
          accessibilityRole="button"
          accessibilityLabel="Close FAB menu overlay"
        >
          <Reanimated.View
            style={[
              fabStyles.menuContainer,
              menuAnimatedStyle,
            ]}
          >
            {/* Single continuous circular background surface */}
            <View 
              style={[fabStyles.menuCircle, (activeSOS || nearbySOSAlerts.length > 0) && { backgroundColor: '#D32F2F', borderColor: '#FFCDD2' }]}
            >

                {/* Menu items arranged in a circle */}
                {[
                  { label: 'Festival', key: 'festival', icon: 'calendar-outline' as const, route: '/festivals' },
                  { label: 'Kundli', key: 'kundli', icon: 'planet-outline' as const, route: '/astrology' },
                  { label: 'Brahmand\nPassport', key: 'brahmandPassport', icon: 'compass-outline' as const, route: '/passport' },
                  { label: 'My Krishn', key: 'myKrishna', icon: 'heart-outline' as const, route: '/my-krishna' },
                  { label: 'Panchang', key: 'panchang', icon: 'today-outline' as const, route: '/panchang' },
                  { label: 'Brahmand\nLibrary', key: 'brahmandLibrary', icon: 'library-outline' as const, route: '/library' },
                ].map((item, index) => {
                  // Position items in a circle (6 items, starting from top)
                  const totalItems = 6;
                  const angleStep = (2 * Math.PI) / totalItems;
                  const startAngle = -Math.PI / 2; // Start from top
                  const angle = startAngle + index * angleStep;
                  const radius = 112;
                  const itemSize = 70;
                  const itemRadius = 35;
                  const centerX = 180 - itemSize / 2;
                  const centerY = 180 - itemSize / 2 - 10;
                  const x = centerX + radius * Math.cos(angle);
                  const y = centerY + radius * Math.sin(angle);

                  const animVal = fabItemValues[index];

                  return (
                    <FabMenuItem
                      key={item.key}
                      item={item}
                      animVal={animVal}
                      x={x}
                      y={y}
                      itemSize={itemSize}
                      itemRadius={itemRadius}
                      isDisabled={!!(activeSOS || nearbySOSAlerts.length > 0)}
                      label={t(item.key)}
                      onPress={() => {
                        toggleFab();
                        router.push(item.route as any);
                      }}
                    />
                  );
                })}

                {/* Center Content */}
                {activeSOS ? (
                  <View style={[StyleSheet.absoluteFill, fabStyles.sosActiveView]}>
                    <View style={fabStyles.sosHeader}>
                      <View style={fabStyles.sosCircleIcon}>
                        <Text style={fabStyles.sosHeaderText}>SOS</Text>
                      </View>
                      <Text style={fabStyles.sosActiveTitle}>{t('yourSosIsActive') || 'YOUR SOS IS ACTIVE'}</Text>
                      <Text style={fabStyles.sosActiveSub}>{t('sosActiveSub') || 'We are notifying nearby users and keeping you safe.'}</Text>
                    </View>
                    <View style={fabStyles.centerGuruContainerSOS}>
                      <View style={fabStyles.guruImageWrapperSOS}>
                        <ExpoImage source={require('../../assets/images/tab-bar/my_krishna.webp')} style={fabStyles.guruImage} contentFit="cover" />
                      </View>
                    </View>
                    <View style={fabStyles.sosStatusCard}>
                      <View style={fabStyles.sosStatusHeader}>
                        <View style={fabStyles.peopleIconBox}>
                           <Ionicons name="people" size={24} color="#FFF" />
                        </View>
                        <View style={fabStyles.sosStatusTextCol}>
                          <Text style={fabStyles.sosStatusTitle}>{(activeSOS.responders?.length || 0)} {(activeSOS.responders?.length === 1) ? (t('personIs') || 'PERSON IS') : (t('peopleAre') || 'PEOPLE ARE')}</Text>
                          <Text style={fabStyles.sosStatusTitle}>{t('comingToHelpYou') || 'COMING TO HELP YOU'}</Text>
                          <View style={fabStyles.sosVerifiedRow}>
                            <Ionicons name="checkmark-circle" size={12} color="#FFD54F" />
                            <Text style={fabStyles.sosVerifiedText}>{(activeSOS.responders?.length || 0)} {t('respondersConfirmed') || 'responders confirmed nearby'}</Text>
                          </View>
                        </View>
                      </View>
                      <TouchableOpacity
                        style={fabStyles.receivedHelpBtn}
                        onPress={() => handleResolveActiveSOS('resolved')}
                      >
                        <View style={fabStyles.receivedHelpCheck}>
                          <Ionicons name="checkmark" size={18} color="#D32F2F" />
                        </View>
                        <Text style={fabStyles.receivedHelpText}>{t('receivedHelp') || 'I HAVE RECEIVED HELP'}</Text>
                      </TouchableOpacity>
                    </View>
                    <TouchableOpacity style={fabStyles.cancelSOSLink} onPress={() => handleResolveActiveSOS('cancelled')}>
                      <Text style={fabStyles.cancelSOSText}>{t('cancelSOS') || 'Cancel SOS'}</Text>
                    </TouchableOpacity>
                  </View>
                ) : nearbySOSAlerts.length > 0 ? (
                  <View style={[StyleSheet.absoluteFill, fabStyles.sosActiveView]}>
                    <View style={fabStyles.sosHeader}>
                      <View style={fabStyles.alertIconCircle}>
                        <MaterialCommunityIcons name="alarm-light" size={24} color="#D32F2F" />
                      </View>
                      <Text style={fabStyles.sosActiveTitle}>{t('sosAlert') || 'SOS ALERT'}</Text>
                      <Text style={fabStyles.sosActiveSub}>{t('someoneNeedsHelp') || 'Someone nearby needs help'}</Text>
                      <Text style={fabStyles.sosAlertHighlight}>{t('nearestToRespond') || 'You are the nearest to respond'}</Text>
                    </View>

                    <View style={fabStyles.victimCard}>
                      <View style={fabStyles.victimRow}>
                        <View style={fabStyles.victimAvatarBox}>
                          {nearbySOSAlerts[0].creator_image || nearbySOSAlerts[0].user_photo ? (
                            <Image source={{ uri: nearbySOSAlerts[0].creator_image || nearbySOSAlerts[0].user_photo }} style={{ width: 44, height: 44, borderRadius: 22 }} />
                          ) : (
                            <Ionicons name="person" size={30} color="#DDD" />
                          )}
                        </View>
                        <View style={{ flex: 1 }}>
                          <Text style={fabStyles.victimName}>{nearbySOSAlerts[0].creator_name || nearbySOSAlerts[0].user_name || 'Unknown'}</Text>
                          <View style={fabStyles.victimTypeRow}>
                            <MaterialCommunityIcons name="medical-bag" size={14} color="#D32F2F" />
                            <Text style={fabStyles.victimTypeText}>{nearbySOSAlerts[0].emergency_type?.toUpperCase() || 'EMERGENCY'}</Text>
                          </View>
                          <View style={fabStyles.victimLocRow}>
                            <Ionicons name="location-outline" size={12} color="#999" />
                            <Text style={fabStyles.victimLocText} numberOfLines={1}>{nearbySOSAlerts[0].micro_location || 'Nearby location'}</Text>
                          </View>
                          <View style={fabStyles.victimLocRow}>
                            <MaterialCommunityIcons name="target" size={12} color="#999" />
                            <Text style={fabStyles.victimLocText}>{nearbySOSAlerts[0].distance?.toFixed(2) || '?'} km away</Text>
                          </View>
                        </View>
                      </View>
                    </View>

                    <View style={fabStyles.responderActionRow}>
                      {nearbySOSAlerts[0].responders?.some((r: any) => r.user_id === user?.id) ? (
                        <TouchableOpacity
                          style={[fabStyles.responderBtn, { backgroundColor: '#388E3C' }]}
                          disabled={true}
                        >
                          <Ionicons name="checkmark-circle" size={22} color="#FFF" />
                          <Text style={fabStyles.responderBtnText}>{"ON THE WAY"}</Text>
                        </TouchableOpacity>
                      ) : (
                        <TouchableOpacity
                          style={[fabStyles.responderBtn, { backgroundColor: '#4CAF50' }, isResponding && { opacity: 0.7 }]}
                          onPress={() => handleRespondToSOS(nearbySOSAlerts[0].id)}
                          disabled={isResponding}
                        >
                          {isResponding ? (
                            <ActivityIndicator color="#FFF" size="small" />
                          ) : (
                            <>
                              <MaterialCommunityIcons name="walk" size={22} color="#FFF" />
                              <Text style={fabStyles.responderBtnText}>{"I'M ON\nMY WAY"}</Text>
                            </>
                          )}
                        </TouchableOpacity>
                      )}
                      <TouchableOpacity
                        style={[fabStyles.responderBtn, { backgroundColor: '#FF9800' }]}
                        onPress={() => {
                          const phone = nearbySOSAlerts[0].creator_phone || nearbySOSAlerts[0].phone || nearbySOSAlerts[0].phone_number || '';
                          if (!phone) { Alert.alert('Not Available', 'Phone number not provided.'); return; }
                          Linking.openURL(`tel:${phone}`);
                        }}
                      >
                        <Ionicons name="call" size={22} color="#FFF" />
                        <Text style={fabStyles.responderBtnText}>CALL</Text>
                      </TouchableOpacity>
                      {nearbySOSAlerts[0].responders?.some((r: any) => r.user_id === user?.id) ? (
                        <TouchableOpacity
                          style={[fabStyles.responderBtn, { backgroundColor: '#D32F2F' }]}
                          onPress={() => handleReportMisuse(nearbySOSAlerts[0].id)}
                        >
                          <MaterialCommunityIcons name="alert-octagon" size={22} color="#FFF" />
                          <Text style={fabStyles.responderBtnText}>{t('language') === 'hi' ? 'दुरुपयोग की रिपोर्ट' : 'REPORT MISUSE'}</Text>
                        </TouchableOpacity>
                      ) : (
                        <TouchableOpacity
                          style={[fabStyles.responderBtn, { backgroundColor: '#2196F3' }]}
                          onPress={() => {
                            const s = nearbySOSAlerts[0];
                            if (s?.latitude && s?.longitude) {
                              Linking.openURL(`https://maps.google.com/?q=${s.latitude},${s.longitude}`);
                            } else {
                              Alert.alert('Location Not Available', 'This SOS has no coordinate details.');
                            }
                          }}
                          accessibilityRole="button"
                          accessibilityLabel="Open map for SOS location"
                        >
                          <MaterialCommunityIcons name="navigation" size={22} color="#FFF" />
                          <Text style={fabStyles.responderBtnText}>MAP</Text>
                        </TouchableOpacity>
                      )}
                    </View>

                    <TouchableOpacity style={fabStyles.cancelSOSLink} onPress={toggleFab}>
                      <Text style={fabStyles.cancelSOSText}>Close Alert</Text>
                    </TouchableOpacity>
                  </View>
                ) : (
                  <FabCenterButton
                    animVal={fabItemValues[6]}
                    onPress={() => {
                      toggleFab();
                      router.push('/sos');
                    }}
                  />
                )}
              </View>
          </Reanimated.View>
        </TouchableOpacity>
      </Modal>

      {/* FAB trigger button */}
      <GestureDetector gesture={panGesture}>
        <Reanimated.View
          style={[
            fabStyles.fab,
            { bottom: 90 + insets.bottom },
            fabButtonAnimatedStyle,
            fabExpanded && { opacity: 0 },
            (activeSOS || nearbySOSAlerts.length > 0) && { backgroundColor: '#D32F2F', borderColor: '#FFCDD2' }
          ]}
        >
          <TouchableOpacity
            style={{ width: '100%', height: '100%', justifyContent: 'center', alignItems: 'center' }}
            activeOpacity={0.85}
            onPress={toggleFab}
            accessibilityRole="button"
            accessibilityLabel="Toggle FAB menu"
            accessibilityState={{ expanded: fabExpanded }}
          >
            {activeSOS || nearbySOSAlerts.length > 0 ? (
              <MaterialCommunityIcons name="alarm-light" size={24} color="#FFF" />
            ) : (
              <ExpoImage
                source={require('../../assets/images/tab-bar/my_krishna.webp')}
                style={fabStyles.fabIcon}
                contentFit="cover"
              />
            )}
          </TouchableOpacity>
        </Reanimated.View>
      </GestureDetector>
    </>
  );
}

const fabStyles = StyleSheet.create({
  overlay: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    bottom: 0,
    backgroundColor: 'rgba(0, 0, 0, 0.45)',
    zIndex: 999999,
    justifyContent: 'center',
    alignItems: 'center',
    elevation: 999,
  },
  menuContainer: {
    width: 360,
    height: 360,
    justifyContent: 'center',
    alignItems: 'center',
  },
  menuCircle: {
    width: 360,
    height: 360,
    borderRadius: 180,
    backgroundColor: '#FFEFE8',
    borderWidth: 7,
    borderColor: '#FFD5B8',
    position: 'relative',
    justifyContent: 'center',
    alignItems: 'center',
    ...Platform.select({
      ios: {
        shadowColor: '#FF7B00',
        shadowOffset: { width: 0, height: 6 },
        shadowOpacity: 0.2,
        shadowRadius: 20,
        overflow: 'hidden',
      },
      android: {
        elevation: 4,
      },
    }),
  },
  menuItem: {
    position: 'absolute',
    width: 80,
    alignItems: 'center',
  },
  menuItemButton: {
    width: 70,
    height: 70,
    borderRadius: 35,
    justifyContent: 'center',
    alignItems: 'center',
  },
  menuItemSos: {
    backgroundColor: '#FF0000',
  },
  sosButtonText: {
    color: '#FFFFFF',
    fontSize: 18,
    fontWeight: '900',
    letterSpacing: 1,
  },
  menuItemLabel: {
    fontSize: 10,
    fontWeight: '700',
    color: '#000000',
    textAlign: 'center',
    marginTop: 3,
    lineHeight: 12,
    width: 80,
  },
  centerButton: {
    position: 'absolute',
    left: 126,
    top: 126,
    alignItems: 'center',
    width: 88,
  },
  centerButtonOuterRing: {
    width: 88,
    height: 88,
    borderRadius: 44,
    backgroundColor: '#FFE3E3',
    justifyContent: 'center',
    alignItems: 'center',
    borderWidth: 2,
    borderColor: '#FFCDD2',
    shadowColor: '#FF1744',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.25,
    shadowRadius: 8,
    elevation: 4,
  },
  sosRedButton: {
    width: 68,
    height: 68,
    borderRadius: 34,
    backgroundColor: '#FF2A2A',
    justifyContent: 'center',
    alignItems: 'center',
    shadowColor: '#D32F2F',
    shadowOffset: { width: 0, height: 3 },
    shadowOpacity: 0.3,
    shadowRadius: 5,
    elevation: 4,
  },
  sosRedText: {
    color: '#FFFFFF',
    fontSize: 22,
    fontWeight: '900',
    letterSpacing: 1,
  },
  centerLabel: {
    fontSize: 10,
    fontWeight: '700',
    color: '#000000',
    textAlign: 'center',
    marginTop: 3,
  },
  fab: {
    position: 'absolute',
    right: 18,
    width: 56,
    height: 56,
    borderRadius: 28,
    backgroundColor: '#FF7B00',
    justifyContent: 'center',
    alignItems: 'center',
    shadowColor: '#FF5100',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.3,
    shadowRadius: 8,
    elevation: 6,
    zIndex: 99999,
    borderWidth: 2.5,
    borderColor: '#FFD5B8',
  },
  fabIcon: {
    width: 38,
    height: 38,
    borderRadius: 19,
  },
  sosActiveView: { alignItems: 'center', padding: 12, justifyContent: 'center' },
  sosHeader: { alignItems: 'center', marginTop: -10 },
  sosCircleIcon: { width: 44, height: 44, borderRadius: 22, backgroundColor: '#FFF', justifyContent: 'center', alignItems: 'center', marginBottom: 8, shadowColor: '#000', shadowOffset: { width: 0, height: 4 }, shadowOpacity: 0.3, shadowRadius: 6, elevation: 8 },
  sosHeaderText: { color: '#D32F2F', fontWeight: '900', fontSize: 16 },
  sosActiveTitle: { color: '#FFF', fontSize: 16, fontWeight: '900', letterSpacing: 1 },
  sosActiveSub: { color: '#FFCDD2', fontSize: 10, textAlign: 'center', marginTop: 4, lineHeight: 14 },
  centerGuruContainerSOS: { marginTop: 12, alignItems: 'center' },
  guruImageWrapperSOS: { width: 66, height: 66, borderRadius: 33, borderWidth: 3, borderColor: '#FFF', overflow: 'hidden' },
  guruImage: { width: '100%', height: '100%' },
  sosStatusCard: { backgroundColor: 'rgba(255,255,255,0.1)', borderRadius: 12, padding: 12, marginTop: 16, width: '85%', borderWidth: 1, borderColor: 'rgba(255,255,255,0.2)' },
  sosStatusHeader: { flexDirection: 'row', alignItems: 'center', marginBottom: 12 },
  peopleIconBox: { width: 40, height: 40, borderRadius: 20, backgroundColor: 'rgba(255,255,255,0.2)', justifyContent: 'center', alignItems: 'center', marginRight: 12 },
  sosStatusTextCol: { flex: 1 },
  sosStatusTitle: { color: '#FFF', fontSize: 12, fontWeight: '800' },
  sosVerifiedRow: { flexDirection: 'row', alignItems: 'center', marginTop: 4 },
  sosVerifiedText: { color: '#FFD54F', fontSize: 10, marginLeft: 4, fontWeight: '600' },
  receivedHelpBtn: { backgroundColor: '#FFF', borderRadius: 8, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', paddingVertical: 8 },
  receivedHelpCheck: { width: 24, height: 24, borderRadius: 12, backgroundColor: '#FFEBEE', justifyContent: 'center', alignItems: 'center', marginRight: 8 },
  receivedHelpText: { color: '#D32F2F', fontSize: 12, fontWeight: '800' },
  cancelSOSLink: { marginTop: 12, padding: 8 },
  cancelSOSText: { color: '#FFCDD2', fontSize: 12, textDecorationLine: 'underline', fontWeight: '600' },
  alertIconCircle: { width: 44, height: 44, borderRadius: 22, backgroundColor: '#FFEBEE', justifyContent: 'center', alignItems: 'center', marginBottom: 8 },
  sosAlertHighlight: { color: '#FFD54F', fontSize: 11, fontWeight: '700', marginTop: 4 },
  victimCard: { backgroundColor: 'rgba(255,255,255,0.12)', borderRadius: 12, padding: 10, marginTop: 10, width: '85%', borderWidth: 1, borderColor: 'rgba(255,255,255,0.2)' },
  victimRow: { flexDirection: 'row', alignItems: 'center' },
  victimAvatarBox: { width: 48, height: 48, borderRadius: 24, backgroundColor: 'rgba(255,255,255,0.15)', justifyContent: 'center', alignItems: 'center', marginRight: 10, overflow: 'hidden' },
  victimName: { color: '#FFF', fontSize: 13, fontWeight: '800' },
  victimTypeRow: { flexDirection: 'row', alignItems: 'center', marginTop: 2 },
  victimTypeText: { color: '#FFCDD2', fontSize: 10, fontWeight: '700', marginLeft: 4 },
  victimLocRow: { flexDirection: 'row', alignItems: 'center', marginTop: 2 },
  victimLocText: { color: '#FFCDD2', fontSize: 10, marginLeft: 4 },
  responderActionRow: { flexDirection: 'row', justifyContent: 'center', gap: 8, marginTop: 10, width: '85%' },
  responderBtn: { flex: 1, borderRadius: 10, paddingVertical: 8, alignItems: 'center', justifyContent: 'center' },
  responderBtnText: { color: '#FFF', fontSize: 9, fontWeight: '800', textAlign: 'center', marginTop: 2 },
});
