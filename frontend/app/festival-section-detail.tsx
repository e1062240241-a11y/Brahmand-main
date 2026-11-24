// accessibility: placeholder
import React, { useEffect, useState, useRef, useCallback } from 'react';
import { View, ActivityIndicator, Text, StyleSheet, TouchableOpacity, Share, StatusBar, Platform, Image as RNImage } from 'react-native';
import Animated, {
  useSharedValue,
  useAnimatedStyle,
  withTiming,
  interpolate,
  Extrapolation,
  Easing,
} from 'react-native-reanimated';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { LinearGradient } from 'expo-linear-gradient';
import { COLORS, SPACING } from '../src/constants/theme';
import { getFestivalList } from '../src/services/api';
import FestivalSectionDetailCard from '../src/components/FestivalSectionDetailCard';
import { FestivalMasterCatalogCard } from '../src/components/FestivalMasterCatalogCard';
import { ShamiLeafWishCard } from '../src/components/ShamiLeafWishCard';
import { DiwaliShareCard } from '../src/components/DiwaliShareCard';
import { useAuthStore } from '../src/store/authStore';
import { Asset } from 'expo-asset';
import * as FileSystem from 'expo-file-system/legacy';
import { CustomLoader } from '../src/components/CustomLoader';
import { OmSpinner } from '../src/components/CustomRefreshControl';
import { shareFestivalCard } from '../src/utils/shareFestivalCard';
import { shareFestivalStoryPdf, generateFestivalStoryPdf, getTrackedBrahmandUrl } from '../src/utils/generateFestivalStoryPdf';
import { getFestivalImage } from '../src/constants/festivalImages';
import * as Haptics from 'expo-haptics';

const safeCaptureRef = async (ref: any, options: any): Promise<{ uri: string | null; error?: string }> => {
  console.log('[FestivalSectionDetail Debug] safeCaptureRef called');
  try {
    let ViewShot;
    try {
      ViewShot = require('react-native-view-shot');
    } catch (e: any) {
      console.log('[FestivalSectionDetail Debug] Failed to require react-native-view-shot:', e);
      return { uri: null, error: `require('react-native-view-shot') failed: ${e?.message || e}` };
    }

    const capture = ViewShot?.captureRef || ViewShot?.default?.captureRef || ViewShot;
    console.log('[FestivalSectionDetail Debug] ViewShot capture function type:', typeof capture);

    if (typeof capture === 'function') {
      const uri = await capture(ref, options);
      console.log('[FestivalSectionDetail Debug] captureRef returned URI:', uri);
      return { uri };
    } else {
      return { uri: null, error: `captureRef is not a function (got ${typeof capture})` };
    }
  } catch (e: any) {
    console.log('[FestivalSectionSectionDetail Debug] safeCaptureRef exception:', e);
    return { uri: null, error: `captureRef exception: ${e?.message || e}` };
  }
};

const safeShareFile = async (uri: string, options: any): Promise<{ shared: boolean; error?: string }> => {
  console.log('[FestivalSectionDetail Debug] safeShareFile called with URI:', uri);
  try {
    let Sharing;
    try {
      Sharing = require('expo-sharing');
    } catch (e: any) {
      console.log('[FestivalSectionDetail Debug] Failed to require expo-sharing:', e);
      return { shared: false, error: `require('expo-sharing') failed: ${e?.message || e}` };
    }

    if (Sharing && typeof Sharing.isAvailableAsync === 'function') {
      const isAvailable = await Sharing.isAvailableAsync();
      console.log('[FestivalSectionDetail Debug] Sharing.isAvailableAsync():', isAvailable);
      if (isAvailable) {
        await Sharing.shareAsync(uri, options);
        console.log('[FestivalSectionDetail Debug] Sharing.shareAsync completed successfully');
        return { shared: true };
      } else {
        return { shared: false, error: 'Sharing.isAvailableAsync() returned false' };
      }
    } else {
      return { shared: false, error: 'expo-sharing isAvailableAsync is not a function' };
    }
  } catch (e: any) {
    console.log('[FestivalSectionDetail Debug] safeShareFile exception:', e);
    return { shared: false, error: `shareAsync exception: ${e?.message || e}` };
  }
};

const FestivalSectionDetailPage = () => {
  const params = useLocalSearchParams();
  const router = useRouter();

  const section = (params.section as string) || 'Story';
  const rawIndex = params.festivalIndex || params.index;
  const festivalIndex = rawIndex !== undefined && rawIndex !== '' ? parseInt(rawIndex as string, 10) : -1;
  const targetId = params.id ? decodeURIComponent(params.id as string).trim() : '';
  const targetName = params.name ? decodeURIComponent(params.name as string).trim() : '';

  const decodedSection = decodeURIComponent(section);
  const isNavDurgaSection = decodedSection === 'Nav Durga' || decodedSection === 'Navdurga';
  const isStorySection = decodedSection === 'Story' || isNavDurgaSection;

  const [festival, setFestival] = useState<any>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [isSharing, setIsSharing] = useState<boolean>(false);

  const catalogRef = useRef<any>(null);
  const leafWishRef = useRef<any>(null);
  const diwaliWishRef = useRef<any>(null);
  const currentUser = useAuthStore((state) => state.user);
  const loadingProgress = useSharedValue(0);

  useEffect(() => {
    loadingProgress.value = withTiming(isSharing ? 1 : 0, {
      duration: 250,
      easing: Easing.bezier(0.25, 0.1, 0.25, 1),
    });
  }, [isSharing]);

  const animatedShareButtonStyle = useAnimatedStyle(() => ({
    width: interpolate(loadingProgress.value, [0, 1], [92, 38]),
    paddingHorizontal: interpolate(loadingProgress.value, [0, 1], [12, 0]),
  }));

  const animatedShareContentStyle = useAnimatedStyle(() => ({
    opacity: interpolate(loadingProgress.value, [0, 0.35], [1, 0], Extrapolation.CLAMP),
  }));

  const animatedShareLoaderStyle = useAnimatedStyle(() => ({
    opacity: interpolate(loadingProgress.value, [0.5, 1], [0, 1], Extrapolation.CLAMP),
  }));

  useEffect(() => {
    const loadFestival = async () => {
      try {
        setLoading(true);
        const response = await getFestivalList();
        const items = response?.data || response || [];

        let selected: any = undefined;

        // 1. Primary lookup: Exact ID match
        if (targetId) {
          selected = items.find((f: any) => f.id && String(f.id).trim().toLowerCase() === targetId.toLowerCase());
        }

        // 2. Secondary lookup: Cleaned Name match
        if (!selected && targetName) {
          const cleanTarget = targetName.toLowerCase().replace(/[^a-z0-9]/g, '');
          selected = items.find((f: any) => {
            const fName = (f.festival_name || f.name || f.title || '').toLowerCase().replace(/[^a-z0-9]/g, '');
            return fName && (fName === cleanTarget || fName.includes(cleanTarget) || cleanTarget.includes(fName));
          });
        }

        // 3. Fallback: If no match yet and index is valid, match against date-sorted upcoming list (matching festivals.tsx order)
        if (!selected && !Number.isNaN(festivalIndex) && festivalIndex >= 0) {
          const today = new Date();
          today.setHours(0, 0, 0, 0);

          const upcoming = items.filter((f: any) => {
            if (!f.date) return true;
            return new Date(f.date) >= today;
          });

          const sorted = upcoming.sort(
            (a: any, b: any) => new Date(a.date || 0).getTime() - new Date(b.date || 0).getTime()
          );

          const sortedList = sorted.length > 0 ? sorted : items;
          selected = sortedList[festivalIndex] || items[festivalIndex];
        }

        if (!selected && items.length > 0) {
          selected = items[0];
        }

        setFestival(selected);
      } catch (err) {
        console.warn('Failed to load festival section detail', err);
        setError('Unable to load festival details.');
      } finally {
        setLoading(false);
      }
    };

    loadFestival();
  }, [festivalIndex, targetId, targetName]);

  // Pre-generate PDF into cache in the background early so user sharing is instantaneous
  useEffect(() => {
    if (festival && isStorySection) {
      const timer = setTimeout(() => {
        generateFestivalStoryPdf(festival, decodedSection).catch(() => {});
      }, 80);
      return () => clearTimeout(timer);
    }
  }, [festival, decodedSection, isStorySection]);

  const handleSharePdf = async () => {
    if (!festival || isSharing) return;
    try {
      Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
      setIsSharing(true);
      await shareFestivalStoryPdf(festival, decodedSection);
    } catch (err) {
      console.warn('Failed to share festival PDF', err);
    } finally {
      setIsSharing(false);
    }
  };

  const handleSharePress = () => {
    if (!festival || isSharing) return;
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});

    const festivalName = (festival?.festival_name || festival?.name || '').toLowerCase();
    if (
      festivalName.includes('dussehra') ||
      festivalName.includes('vijaya')
    ) {
      handleShareImage('whatsapp');
    } else {
      handleSharePdf();
    }
  };

  const handleShareImage = async (targetApp: 'whatsapp' | 'generic' = 'whatsapp') => {
    if (!festival || isSharing) return;

    try {
      setIsSharing(true);
      const rawFestName = festival.festival_name || festival.name || festival.title || 'Sacred Festival';
      const festivalName = rawFestName.toUpperCase();
      const festNameLower = rawFestName.toLowerCase();
      const isDiwali = festNameLower.includes('diwali') || festNameLower.includes('deepavali');

      let imageUri: string | null = null;

      if (isDiwali) {
        // 1. Primary: Capture pure Diwali Wish Card with full personalized wishes
        if (diwaliWishRef && diwaliWishRef.current) {
          try {
            await new Promise((res) => setTimeout(res, 350));
            const captureResult = await safeCaptureRef(diwaliWishRef, {
              format: 'png',
              quality: 0.98,
              result: 'tmpfile',
            });
            if (captureResult?.uri) {
              imageUri = captureResult.uri;
            }
          } catch (_capErr) {
            console.warn('[FestivalSectionDetail] Diwali wish card capture error:', _capErr);
          }
        }

        // 2. Fallback: High-resolution card with full inscribed wishes
        if (!imageUri) {
          try {
            const diwaliAsset = Asset.fromModule(require('../assets/images/festivals/diwali_card_with_wishes.jpg'));
            await diwaliAsset.downloadAsync();
            const assetUri = diwaliAsset.localUri || diwaliAsset.uri;
            if (assetUri) {
              const friendlyFileName = `Shubh_Diwali_Greeting.jpg`;
              const baseDir =
                (Platform.OS === 'android'
                  ? FileSystem.cacheDirectory
                  : FileSystem.documentDirectory || FileSystem.cacheDirectory) || FileSystem.cacheDirectory;
              const targetPath = `${baseDir}${friendlyFileName}`;
              try {
                const info = await FileSystem.getInfoAsync(targetPath);
                if (info.exists) {
                  await FileSystem.deleteAsync(targetPath, { idempotent: true });
                }
                await FileSystem.copyAsync({
                  from: assetUri,
                  to: targetPath,
                });
                imageUri = targetPath;
              } catch {
                imageUri = assetUri;
              }
            }
          } catch (_diwaliErr) {
            console.warn('[FestivalSectionDetail] Diwali image resolve error:', _diwaliErr);
          }
        }
      }

      if (!imageUri) {
        // Capture the pure Wish Card (Diwali Share Card or Shami Leaf Wish Card)
        const targetRef = isDiwali
          ? (diwaliWishRef.current ? diwaliWishRef : catalogRef)
          : (leafWishRef.current ? leafWishRef : catalogRef);

        if (targetRef && targetRef.current) {
          // Allow brief delay for view mounting & rendering
          await new Promise((res) => setTimeout(res, 350));
          const captureResult = await safeCaptureRef(targetRef, {
            format: 'png',
            quality: 0.98,
            result: 'tmpfile',
          });
          imageUri = captureResult.uri;
        }
      }

      // Robust fallback if view capture was null or failed
      if (!imageUri) {
        const generatedImageUri = getFestivalImage(festival);
        if (generatedImageUri) {
          imageUri = generatedImageUri;
        }
      }

      if (!imageUri) {
        console.warn('[FestivalSectionDetail] Both ViewShot capture and fallback image failed');
        return;
      }

      const webUrl = getTrackedBrahmandUrl(festivalName, targetApp === 'whatsapp' ? 'whatsapp_status' : 'whatsapp_share');
      const senderText = currentUser?.name ? `${currentUser.name} जी एवं परिवार` : 'सपरिवार';
      const message = isDiwali
        ? `🪔 *शुभ दीपावली की हार्दिक शुभकामनाएं!* ✨\n👉 https://play.google.com/store/apps/details?id=com.brahmand.app`
        : `🌿 *विजयादशमी की हार्दिक शुभकामनाएं* 🌿\n\n✨ "सोनं घ्या, सोन्यासारखे राहा!" ✨\n\n🍃 *Share virtual Shami leaves with your loved ones & spread divine blessings!* 🍃\n\nDiscover the profound divine story, rituals & sacred significance on Brahmand:\n${webUrl}`;

      const shareResult = await safeShareFile(imageUri, {
        mimeType: 'image/png',
        dialogTitle: `Share ${festivalName}`,
        UTI: 'public.png',
        message: message,
      });

      if (!shareResult.shared && shareResult.error) {
        console.log('[FestivalSectionDetail Debug] Falling back to standard Share API due to:', shareResult.error);
        await Share.share({
          message: `${message}\n${imageUri}`,
          title: `Share ${festivalName}`,
        });
      }
    } catch (err) {
      console.warn('Failed to share festival section image:', err);
    } finally {
      setIsSharing(false);
    }
  };

  const handleSafeBack = useCallback(() => {
    if (router.canGoBack()) {
      router.back();
    } else {
      const festId = festival?.id ? String(festival.id) : targetId;
      const festName = festival?.festival_name || festival?.name || festival?.title || targetName;
      router.replace(`/festival-detail?index=${festivalIndex}&id=${encodeURIComponent(festId)}&name=${encodeURIComponent(festName)}`);
    }
  }, [router, festival, targetId, targetName, festivalIndex]);

  if (loading) {
    return (
      <View style={styles.centered}>
        <CustomLoader />
      </View>
    );
  }

  if (error || !festival) {
    return (
      <View style={styles.centered}>
        <Text style={styles.errorText}>{error || 'Festival not found.'}</Text>
        <TouchableOpacity
          style={{ marginTop: 16, paddingVertical: 10, paddingHorizontal: 20, backgroundColor: COLORS.primary || '#FF6F00', borderRadius: 8 }}
          onPress={() => {
            if (router.canGoBack()) {
              router.back();
            } else {
              router.replace('/festivals');
            }
          }}
          activeOpacity={0.8}
        >
          <Text style={{ color: '#FFFFFF', fontWeight: '600', fontSize: 14 }}>Go Back</Text>
        </TouchableOpacity>
      </View>
    );
  }

  const renderContent = () => (
    <SafeAreaView edges={isStorySection ? [] : ['top']} style={{ flex: 1 }}>
      {/* Hidden Leaf Wish Card & Catalog Card for Screenshot/Capture */}
      <View
        style={{
          position: 'absolute',
          left: -9999,
          top: -9999,
          opacity: 1,
          zIndex: -1,
        }}
        pointerEvents="none"
      >
        {/* Pure Shami Leaf Wish Card (captured for sharing) */}
        <View collapsable={false} style={{ width: 527, height: 544, backgroundColor: 'transparent' }}>
          <ShamiLeafWishCard
            ref={leafWishRef}
            festival={festival}
          />
        </View>

        {/* Pure Diwali Wish Card (captured for sharing) */}
        <View collapsable={false} style={{ width: 735, height: 490, backgroundColor: '#FBF8F2' }}>
          <DiwaliShareCard
            ref={diwaliWishRef}
            userName={currentUser?.name}
          />
        </View>


        {/* Master Catalog Card fallback */}
        <View
          collapsable={false}
          style={{ width: 480, height: 853, backgroundColor: '#0F0818' }}
        >
          <FestivalMasterCatalogCard
            ref={catalogRef}
            festival={festival}
          />
        </View>
      </View>
        {/* Header (rendered for other sections, Nav Durga renders its own integrated header) */}
        {!isNavDurgaSection && (
        <View
          style={[
            styles.header,
            isStorySection && styles.headerStoryFloating
          ]}
        >
          <TouchableOpacity
            style={[
              styles.backButton,
              isStorySection && styles.storyHeaderButtonCircle
            ]}
            onPress={handleSafeBack}
            hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
            accessible={true}
            accessibilityRole="button"
            accessibilityLabel="Go back"
          >
            <Ionicons
              name="chevron-back"
              size={24}
              color={isStorySection ? '#FFFFFF' : '#111827'}
            />
          </TouchableOpacity>

          {!isStorySection && (
            <>
              <Text style={styles.headerTitle}>
                {decodeURIComponent(section)}
              </Text>
              <View style={{ width: 40 }} />
            </>
          )}

          {/* Share Button - Only visible in Story section */}
          {isStorySection && (
            <TouchableOpacity 
              onPress={handleSharePress}
              activeOpacity={0.8}
              disabled={isSharing}
              hitSlop={{ top: 8, bottom: 8, left: 6, right: 6 }}
              accessible={true}
              accessibilityRole="button"
              accessibilityLabel="Share Festival Katha"
            >
              <Animated.View
                style={[
                  styles.sharePdfButton, 
                  styles.storySharePdfButton,
                  animatedShareButtonStyle,
                  {
                    overflow: 'hidden',
                  }
                ]}
              >
                <Animated.View
                  style={[
                    styles.sharePdfContent,
                    animatedShareContentStyle,
                  ]}
                  pointerEvents={isSharing ? 'none' : 'auto'}
                >
                  <Ionicons
                    name="share-social-outline"
                    size={17}
                    color="#111827"
                  />
                  <Text numberOfLines={1} style={[styles.sharePdfText, styles.storySharePdfText]}>
                    Share
                  </Text>
                </Animated.View>

                <Animated.View
                  style={[
                    {
                      position: 'absolute',
                      alignItems: 'center',
                      justifyContent: 'center',
                    },
                    animatedShareLoaderStyle,
                  ]}
                  pointerEvents="none"
                >
                  <OmSpinner
                    size={20}
                    color="#111827"
                    refreshing={true}
                  />
                </Animated.View>
              </Animated.View>
            </TouchableOpacity>
          )}
        </View>
        )}

        {isStorySection ? (
          <FestivalSectionDetailCard
            key={`story-${decodeURIComponent(section)}`}
            festival={festival}
            section={decodeURIComponent(section)}
            onBack={handleSafeBack}
            onSharePdf={handleSharePdf}
            onShareImage={handleSharePress}
          />
        ) : (
          <Animated.ScrollView
            contentContainerStyle={styles.container}
            showsVerticalScrollIndicator={false}
            bounces={false}
            scrollEventThrottle={16}
          >
            <FestivalSectionDetailCard
              key={`detail-${decodeURIComponent(section)}`}
              festival={festival}
              section={decodeURIComponent(section)}
              onBack={handleSafeBack}
              onSharePdf={handleSharePdf}
              onShareImage={handleSharePress}
            />
          </Animated.ScrollView>
        )}
      </SafeAreaView>
    );

  if (isStorySection) {
    return (
      <View style={{ flex: 1, backgroundColor: '#030712' }}>
        <StatusBar
          translucent={true}
          barStyle="light-content"
          backgroundColor="transparent"
        />
        {renderContent()}
      </View>
    );
  }

  return (
    <LinearGradient
      colors={['#FF8D57', '#EA9B76', '#FFEEE5']}
      locations={[0, 0.1058, 0.2212]}
      style={{ flex: 1 }}
    >
      <StatusBar
        translucent={false}
        barStyle="dark-content"
        backgroundColor="#FF8D57"
      />
      {renderContent()}
    </LinearGradient>
  );
};

const styles = StyleSheet.create({
  container: {
    paddingBottom: 24,
  },
  centered: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: COLORS.background,
    padding: SPACING.md,
  },
  errorText: {
    color: COLORS.error,
    fontSize: 14,
    textAlign: 'center',
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: SPACING.md,
    paddingVertical: SPACING.sm,
    backgroundColor: 'transparent',
  },
  headerStoryFloating: {
    position: 'absolute',
    top: Platform.OS === 'ios' ? 56 : 38,
    left: 0,
    right: 0,
    zIndex: 50,
    paddingHorizontal: 16,
  },
  storyHeaderButtonCircle: {
    width: 38,
    height: 38,
    borderRadius: 19,
    backgroundColor: 'rgba(0, 0, 0, 0.45)',
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.25)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  backButton: {
    width: 40,
    height: 40,
    justifyContent: 'center',
    alignItems: 'flex-start',
  },
  headerTitle: {
    color: '#111827',
    fontSize: 20,
    fontWeight: '700',
    textAlign: 'center',
    flex: 1,
  },
  shareButton: {
    width: 40,
    height: 40,
    justifyContent: 'center',
    alignItems: 'flex-end',
  },
  headerActionButton: {
    width: 38,
    height: 38,
    borderRadius: 19,
    justifyContent: 'center',
    alignItems: 'center',
  },
  sharePdfButton: {
    height: 38,
    paddingHorizontal: 12,
    borderRadius: 19,
    backgroundColor: '#F3F4F6',
    borderWidth: 1,
    borderColor: '#E5E7EB',
    justifyContent: 'center',
    alignItems: 'center',
  },
  storySharePdfButton: {
    backgroundColor: '#FFFFFF',
    borderWidth: 1,
    borderColor: '#FFFFFF',
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.15,
    shadowRadius: 4,
    elevation: 3,
  },
  sharePdfContent: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
  },
  sharePdfText: {
    fontSize: 12.5,
    fontWeight: '600',
    color: '#111827',
  },
  storySharePdfText: {
    color: '#111827',
  },
});

export default FestivalSectionDetailPage;
