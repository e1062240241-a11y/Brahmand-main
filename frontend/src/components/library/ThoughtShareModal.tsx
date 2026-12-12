import React, { useRef, useState, useCallback, useEffect } from 'react';
import {
  View,
  Text,
  StyleSheet,
  Modal,
  TouchableOpacity,
  ActivityIndicator,
  Platform,
  Share,
  NativeModules,
  Linking,
  Alert,
  ScrollView,
  Image,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { LinearGradient } from 'expo-linear-gradient';
import Svg, { Circle, Path } from 'react-native-svg';
import * as Sharing from 'expo-sharing';
import * as FileSystem from 'expo-file-system/legacy';
import * as Clipboard from 'expo-clipboard';
import * as Haptics from 'expo-haptics';
import { DailyThoughtItem } from '../../constants/dailyThoughts';

const ORANGE = '#FF6B00';
const DARK = '#1B1C1C';
const BRAHMAND_LIBRARY_URL = 'https://brahmand.app/library';
const PLAY_STORE_URL = 'https://play.google.com/store/apps/details?id=com.brahmand.app';
const APP_STORE_URL = 'https://apps.apple.com/in/app/brahmand-app/id6765467224';
const BRAHMAND_LOGO = require('../../../assets/images/brahmand_logo_transparent.png');
const CANCELLATION_REGEX = /cancelled|dismissed|user did not share|abort/i;

interface ThoughtShareModalProps {
  visible: boolean;
  onClose: () => void;
  thought: DailyThoughtItem;
  isHindi: boolean;
}

const getErrorMessage = (err: unknown): string => {
  if (err instanceof Error) return err.message;
  if (typeof err === 'string') return err;
  if (typeof err === 'object' && err !== null && 'message' in err) {
    return String((err as { message: unknown }).message);
  }
  return String(err);
};

const isUserCancellation = (err: unknown): boolean =>
  CANCELLATION_REGEX.test(getErrorMessage(err));

const ensureFileProtocol = (path: string): string =>
  path && !path.startsWith('file://') ? `file://${path}` : path;

const getRNShare = (): any | null => {
  try {
    if (!NativeModules.RNShare) return null;
    const mod = require('react-native-share');
    const share = mod?.default || mod;
    return share && typeof share.open === 'function' ? share : null;
  } catch {
    return null;
  }
};

const getIntentLauncher = (): any | null => {
  try {
    const launcher = require('expo-intent-launcher');
    return launcher && typeof launcher.startActivityAsync === 'function' ? launcher : null;
  } catch {
    return null;
  }
};

export function buildThoughtShareMessage(thought: DailyThoughtItem, isHindi: boolean): string {
  const bookName = isHindi ? thought.bookTitleHi : thought.bookTitleEn;
  const reference = isHindi ? thought.refHi : thought.refEn;
  const meaning = isHindi ? thought.hindi : thought.english;

  if (isHindi) {
    return [
      '✨ *आज का पावन विचार* ✨',
      '',
      thought.original,
      '',
      `*भावार्थ:* ${meaning}`,
      '',
      `📖 *${bookName}* (${reference})`,
      '',
      '📲 *ब्रह्मांड (Brahmand) ऐप — Play Store और App Store पर उपलब्ध:*',
      `▶ Play Store: ${PLAY_STORE_URL}`,
      `🍎 App Store: ${APP_STORE_URL}`,
    ].join('\n');
  }

  return [
    '✨ *Thought of the Day* ✨',
    '',
    thought.original,
    '',
    `*Meaning:* ${meaning}`,
    '',
    `📖 *${bookName}* (${reference})`,
    '',
    '📲 *Available on Play Store & App Store (Brahmand App):*',
    `▶ Play Store: ${PLAY_STORE_URL}`,
    `🍎 App Store: ${APP_STORE_URL}`,
  ].join('\n');
}

export const ThoughtShareModal: React.FC<ThoughtShareModalProps> = ({
  visible,
  onClose,
  thought,
  isHindi,
}) => {
  const shareCardRef = useRef<View | null>(null);
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [sharingTarget, setSharingTarget] = useState<'whatsapp' | 'more' | null>(null);
  const [copied, setCopied] = useState(false);

  const handleClose = useCallback(() => {
    if (copyTimerRef.current) {
      clearTimeout(copyTimerRef.current);
      copyTimerRef.current = null;
    }
    setCopied(false);
    setSharingTarget(null);
    onClose();
  }, [onClose]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) {
        clearTimeout(copyTimerRef.current);
        copyTimerRef.current = null;
      }
    };
  }, []);

  const shareMessage = buildThoughtShareMessage(thought, isHindi);
  const shareTitle = isHindi
    ? `आज का पावन विचार · ${thought.bookTitleHi}`
    : `Thought of the Day · ${thought.bookTitleEn}`;

  const captureCardImageUri = useCallback(async (): Promise<string | null> => {
    if (Platform.OS === 'web' || !shareCardRef.current) return null;

    try {
      const ViewShot = require('react-native-view-shot');
      const captureRef = ViewShot?.captureRef || ViewShot?.default?.captureRef || ViewShot;
      if (typeof captureRef !== 'function') return null;

      const rawUri: string = await captureRef(shareCardRef, {
        format: 'png',
        quality: 0.95,
        result: 'tmpfile',
      });
      if (!rawUri) return null;

      const baseDir =
        (Platform.OS === 'android'
          ? FileSystem.cacheDirectory
          : FileSystem.documentDirectory || FileSystem.cacheDirectory) ||
        FileSystem.cacheDirectory;
      if (!baseDir) return ensureFileProtocol(rawUri);

      const targetUri = `${baseDir}Brahmand_Thought_of_the_Day.png`;
      if (rawUri !== targetUri) {
        try {
          const existing = await FileSystem.getInfoAsync(targetUri);
          if (existing.exists) {
            await FileSystem.deleteAsync(targetUri, { idempotent: true });
          }
          await FileSystem.copyAsync({ from: rawUri, to: targetUri });
          return ensureFileProtocol(targetUri);
        } catch {
          return ensureFileProtocol(rawUri);
        }
      }

      return ensureFileProtocol(rawUri);
    } catch {
      return null;
    }
  }, []);

  const openSystemShareSheet = useCallback(
    async (fileUri: string | null): Promise<boolean> => {
      if (Platform.OS === 'web') {
        if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
          try {
            await navigator.share({
              title: shareTitle,
              text: shareMessage,
              url: BRAHMAND_LIBRARY_URL,
            });
            return true;
          } catch (err) {
            if (isUserCancellation(err)) return false;
          }
        }
        await Clipboard.setStringAsync(shareMessage);
        setCopied(true);
        Alert.alert(
          isHindi ? 'विचार कॉपी किया गया' : 'Thought Copied',
          isHindi
            ? 'विचार क्लिपबोर्ड पर कॉपी हो गया है। अब आप इसे कहीं भी पेस्ट करके साझा कर सकते हैं।'
            : 'The thought has been copied to your clipboard. You can paste it anywhere to share.'
        );
        return true;
      }

      const RNShare = getRNShare();
      if (RNShare) {
        try {
          const shareOptions: Record<string, any> = {
            title: shareTitle,
            subject: shareTitle,
            message: shareMessage,
            failOnCancel: false,
          };

          if (fileUri) {
            shareOptions.url = fileUri;
            shareOptions.type = 'image/png';
            shareOptions.filename = 'Brahmand_Thought_of_the_Day';

            if (Platform.OS === 'ios') {
              shareOptions.activityItemSources = [
                {
                  placeholderItem: { type: 'url', content: fileUri },
                  item: { default: { type: 'url', content: fileUri } },
                  linkMetadata: { title: shareTitle },
                },
                {
                  placeholderItem: { type: 'text', content: shareMessage },
                  item: { default: { type: 'text', content: shareMessage } },
                },
              ];
            }
          } else {
            shareOptions.url = BRAHMAND_LIBRARY_URL;
          }

          await RNShare.open(shareOptions);
          return true;
        } catch (err) {
          if (isUserCancellation(err)) return false;
        }
      }

      if (fileUri) {
        try {
          if (await Sharing.isAvailableAsync()) {
            await Sharing.shareAsync(fileUri, {
              mimeType: 'image/png',
              dialogTitle: shareTitle,
              UTI: 'public.png',
            });
            return true;
          }
        } catch (err) {
          if (isUserCancellation(err)) return false;
        }
      }

      try {
        await Share.share(
          { title: shareTitle, message: shareMessage },
          { dialogTitle: shareTitle }
        );
        return true;
      } catch (err) {
        if (isUserCancellation(err)) return false;
        return false;
      }
    },
    [shareTitle, shareMessage, isHindi]
  );

  const handleShareWhatsApp = useCallback(async () => {
    if (sharingTarget) return;
    setSharingTarget('whatsapp');
    try {
      try {
        await Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
      } catch {}

      if (Platform.OS === 'web') {
        const waWebUrl = `https://wa.me/?text=${encodeURIComponent(shareMessage)}`;
        await Linking.openURL(waWebUrl);
        handleClose();
        return;
      }

      const fileUri = await captureCardImageUri();
      const RNShare = getRNShare();

      if (RNShare && typeof RNShare.shareSingle === 'function') {
        try {
          let socialTarget = 'whatsapp';
          if (Platform.OS === 'android' && typeof RNShare.isPackageInstalled === 'function') {
            try {
              const isWa = await RNShare.isPackageInstalled('com.whatsapp');
              if (isWa && isWa.isInstalled === false) {
                const isW4b = await RNShare.isPackageInstalled('com.whatsapp.w4b');
                if (isW4b && isW4b.isInstalled) {
                  socialTarget = 'whatsappbusiness';
                }
              }
            } catch {}
          }

          const singleOptions: Record<string, any> = {
            social: socialTarget,
            message: shareMessage,
          };
          if (fileUri) {
            singleOptions.url = fileUri;
            singleOptions.type = 'image/png';
            singleOptions.filename = 'Brahmand_Thought_of_the_Day';
          }

          await RNShare.shareSingle(singleOptions);
          handleClose();
          return;
        } catch (err) {
          if (isUserCancellation(err)) return;
        }
      }

      if (Platform.OS === 'android' && fileUri) {
        const IntentLauncher = getIntentLauncher();
        if (IntentLauncher) {
          try {
            const contentUri = await FileSystem.getContentUriAsync(fileUri);
            for (const pkg of ['com.whatsapp', 'com.whatsapp.w4b']) {
              try {
                await IntentLauncher.startActivityAsync('android.intent.action.SEND', {
                  type: 'image/png',
                  packageName: pkg,
                  extra: {
                    'android.intent.extra.STREAM': contentUri,
                    'android.intent.extra.TEXT': shareMessage,
                  },
                  flags: 1,
                });
                handleClose();
                return;
              } catch {}
            }
          } catch {}
        }
      }

      try {
        const waUrl = `whatsapp://send?text=${encodeURIComponent(shareMessage)}`;
        if (await Linking.canOpenURL(waUrl)) {
          await Linking.openURL(waUrl);
          handleClose();
          return;
        }
      } catch {}

      const didShare = await openSystemShareSheet(fileUri);
      if (didShare) handleClose();
    } finally {
      setSharingTarget(null);
    }
  }, [sharingTarget, shareMessage, captureCardImageUri, openSystemShareSheet, handleClose]);

  const handleShareMore = useCallback(async () => {
    if (sharingTarget) return;
    setSharingTarget('more');
    try {
      try {
        await Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
      } catch {}

      const fileUri = await captureCardImageUri();
      const didShare = await openSystemShareSheet(fileUri);
      if (didShare) handleClose();
    } finally {
      setSharingTarget(null);
    }
  }, [sharingTarget, captureCardImageUri, openSystemShareSheet, handleClose]);

  const handleCopyThought = useCallback(async () => {
    try {
      try {
        await Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      } catch {}
      await Clipboard.setStringAsync(shareMessage);
      setCopied(true);
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      copyTimerRef.current = setTimeout(() => setCopied(false), 2200);
    } catch {}
  }, [shareMessage]);

  return (
    <Modal
      visible={visible}
      transparent
      animationType={Platform.OS === 'android' ? 'fade' : 'slide'}
      hardwareAccelerated={Platform.OS === 'android'}
      statusBarTranslucent={Platform.OS === 'android'}
      onRequestClose={handleClose}
    >
      <TouchableOpacity style={styles.overlay} activeOpacity={1} onPress={handleClose}>
        <View style={styles.sheet} onStartShouldSetResponder={() => true}>
          <View style={styles.handleBar} />

          <View style={styles.headerRow}>
            <View style={{ width: 32 }} />
            <Text style={styles.headerTitle}>
              {isHindi ? 'पावन विचार साझा करें' : 'Share Sacred Thought'}
            </Text>
            <TouchableOpacity
              onPress={handleClose}
              style={styles.closeBtn}
              hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
              accessibilityRole="button"
              accessibilityLabel={isHindi ? 'बंद करें' : 'Close'}
            >
              <Ionicons name="close" size={20} color={DARK} />
            </TouchableOpacity>
          </View>

          <ScrollView
            showsVerticalScrollIndicator={false}
            bounces={false}
            contentContainerStyle={styles.scrollContent}
          >
            {/* Shareable Card Preview (captured via ViewShot) */}
            <View ref={shareCardRef} collapsable={false} style={styles.cardCaptureWrap}>
              <LinearGradient
                colors={['#FFFDF8', '#FFF4E4', '#FFEAD2']}
                start={{ x: 0, y: 0 }}
                end={{ x: 1, y: 1 }}
                style={styles.cardSurface}
              >
                <View style={styles.brandHeaderRow}>
                  <Image
                    source={BRAHMAND_LOGO}
                    style={styles.brandLogo}
                    resizeMode="contain"
                  />
                  <Text style={styles.brandHeaderTitle}>BRAHMAND</Text>
                </View>

                <View style={styles.cardTopRow}>
                  <View style={styles.cardRule} />
                  <View style={styles.cardBadge}>
                    <Text style={styles.cardBadgeText}>
                      {isHindi ? 'आज का पावन विचार' : 'THOUGHT OF THE DAY'}
                    </Text>
                  </View>
                  <View style={styles.cardRule} />
                </View>

                <View style={styles.verseBox}>
                  <Text style={styles.verseText}>{thought.original}</Text>
                </View>

                <View style={styles.dividerRow}>
                  <View style={styles.dividerLine} />
                  <View style={styles.dividerDiamond} />
                  <View style={styles.dividerLine} />
                </View>

                <Text style={styles.meaningText}>
                  {isHindi ? thought.hindi : thought.english}
                </Text>

                <View style={styles.cardFooter}>
                  <View style={styles.cardBookRow}>
                    <View style={styles.emblemCircle}>
                      <Svg width={18} height={18} viewBox="0 0 24 24">
                        <Path
                          d="M12 3C13.8 6 15 8.1 15 10.2C15 12 13.7 13.4 12 13.4C10.3 13.4 9 12 9 10.2C9 8.1 10.2 6 12 3Z"
                          fill="#FF6B00"
                        />
                        <Path
                          d="M5 14.5C5 14.5 7.5 19.5 12 19.5C16.5 19.5 19 14.5 19 14.5C16.8 15.7 14.4 16.2 12 16.2C9.6 16.2 7.2 15.7 5 14.5Z"
                          fill="#9A3412"
                        />
                        <Circle cx={12} cy={9.8} r={1.3} fill="#FFF7D6" />
                      </Svg>
                    </View>
                    <View style={{ flex: 1 }}>
                      <Text style={styles.cardBookName} numberOfLines={1}>
                        {isHindi ? thought.bookTitleHi : thought.bookTitleEn}
                      </Text>
                      <Text style={styles.cardBookRef} numberOfLines={1}>
                        {isHindi ? thought.refHi : thought.refEn}
                      </Text>
                    </View>
                  </View>

                  <View style={styles.brandPill}>
                    <Text style={styles.brandText}>brahmand.app</Text>
                  </View>
                </View>

                <View style={styles.storeFooter}>
                  <Text style={styles.storeAvailableLabel}>
                    {isHindi
                      ? 'Play Store और App Store पर उपलब्ध'
                      : 'Available on Play Store & App Store'}
                  </Text>
                  <View style={styles.storeBadgesRow}>
                    <View style={styles.storeBadgePill}>
                      <Ionicons name="logo-google-playstore" size={12} color="#15803D" />
                      <Text style={styles.storeBadgeText}>Play Store</Text>
                    </View>
                    <Text style={styles.storeDivider}>•</Text>
                    <View style={styles.storeBadgePill}>
                      <Ionicons name="logo-apple" size={13} color="#0F172A" />
                      <Text style={styles.storeBadgeText}>App Store</Text>
                    </View>
                  </View>
                </View>
              </LinearGradient>
            </View>

            {/* Share Platform Actions */}
            <View style={styles.actionsRow}>
              <TouchableOpacity
                style={styles.actionItem}
                onPress={handleShareWhatsApp}
                disabled={Boolean(sharingTarget)}
                activeOpacity={0.82}
                accessibilityRole="button"
                accessibilityLabel={isHindi ? 'व्हाट्सएप पर साझा करें' : 'Share on WhatsApp'}
              >
                <View style={[styles.actionCircle, { backgroundColor: '#25D366' }]}>
                  {sharingTarget === 'whatsapp' ? (
                    <ActivityIndicator size="small" color="#FFFFFF" />
                  ) : (
                    <Ionicons name="logo-whatsapp" size={26} color="#FFFFFF" />
                  )}
                </View>
                <Text style={styles.actionLabel}>
                  {isHindi ? 'व्हाट्सएप' : 'WhatsApp'}
                </Text>
              </TouchableOpacity>

              <TouchableOpacity
                style={styles.actionItem}
                onPress={handleShareMore}
                disabled={Boolean(sharingTarget)}
                activeOpacity={0.82}
                accessibilityRole="button"
                accessibilityLabel={isHindi ? 'अन्य ऐप्स पर साझा करें' : 'Share to other apps'}
              >
                <View style={[styles.actionCircle, { backgroundColor: ORANGE }]}>
                  {sharingTarget === 'more' ? (
                    <ActivityIndicator size="small" color="#FFFFFF" />
                  ) : (
                    <Ionicons name="share-social-outline" size={24} color="#FFFFFF" />
                  )}
                </View>
                <Text style={styles.actionLabel}>
                  {isHindi ? 'अन्य ऐप्स' : 'More Apps'}
                </Text>
              </TouchableOpacity>

              <TouchableOpacity
                style={styles.actionItem}
                onPress={handleCopyThought}
                disabled={Boolean(sharingTarget)}
                activeOpacity={0.82}
                accessibilityRole="button"
                accessibilityLabel={isHindi ? 'विचार कॉपी करें' : 'Copy thought'}
              >
                <View
                  style={[
                    styles.actionCircle,
                    styles.copyCircle,
                    copied && styles.copyCircleActive,
                  ]}
                >
                  <Ionicons
                    name={copied ? 'checkmark' : 'copy-outline'}
                    size={22}
                    color={copied ? '#FFFFFF' : ORANGE}
                  />
                </View>
                <Text style={styles.actionLabel}>
                  {copied
                    ? isHindi
                      ? 'कॉपी हुआ!'
                      : 'Copied!'
                    : isHindi
                    ? 'कॉपी करें'
                    : 'Copy Text'}
                </Text>
              </TouchableOpacity>
            </View>
          </ScrollView>
        </View>
      </TouchableOpacity>
    </Modal>
  );
};

const styles = StyleSheet.create({
  overlay: {
    flex: 1,
    backgroundColor: 'rgba(18, 10, 4, 0.56)',
    justifyContent: 'flex-end',
  },
  sheet: {
    backgroundColor: '#FFFBF5',
    borderTopLeftRadius: 26,
    borderTopRightRadius: 26,
    paddingTop: 10,
    paddingBottom: Platform.OS === 'ios' ? 34 : 24,
    maxHeight: '88%',
    borderTopWidth: 1,
    borderColor: 'rgba(227, 198, 158, 0.6)',
  },
  handleBar: {
    width: 40,
    height: 4,
    borderRadius: 2,
    backgroundColor: '#DEC9B0',
    alignSelf: 'center',
    marginBottom: 10,
  },
  headerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 18,
    paddingBottom: 12,
  },
  headerTitle: {
    fontSize: 16.5,
    fontWeight: '700',
    color: DARK,
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
  },
  closeBtn: {
    width: 32,
    height: 32,
    borderRadius: 16,
    backgroundColor: '#F5E9DA',
    justifyContent: 'center',
    alignItems: 'center',
  },
  scrollContent: {
    paddingHorizontal: 18,
    paddingBottom: 6,
  },
  cardCaptureWrap: {
    borderRadius: 20,
    overflow: 'hidden',
    borderWidth: 1,
    borderColor: '#E8CFA9',
    shadowColor: '#8B4513',
    shadowOpacity: 0.12,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 4 },
    elevation: 4,
  },
  cardSurface: {
    paddingHorizontal: 18,
    paddingTop: 16,
    paddingBottom: 14,
  },
  brandHeaderRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 7,
    marginBottom: 8,
  },
  brandLogo: {
    width: 24,
    height: 24,
  },
  brandHeaderTitle: {
    fontSize: 13,
    fontWeight: '800',
    color: '#8C3C0F',
    letterSpacing: 1.6,
  },
  cardTopRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 10,
    marginBottom: 12,
  },
  cardRule: {
    flex: 1,
    height: 1,
    backgroundColor: 'rgba(198, 161, 107, 0.45)',
  },
  cardBadge: {
    backgroundColor: '#FFF0DF',
    paddingHorizontal: 11,
    paddingVertical: 4,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: 'rgba(255, 107, 0, 0.22)',
  },
  cardBadgeText: {
    fontSize: 10,
    fontWeight: '800',
    color: '#A04100',
    letterSpacing: 1,
  },
  verseBox: {
    backgroundColor: 'rgba(247, 234, 214, 0.5)',
    borderRadius: 14,
    paddingVertical: 11,
    paddingHorizontal: 12,
    borderWidth: 1,
    borderColor: 'rgba(214, 181, 134, 0.3)',
  },
  verseText: {
    fontSize: 15,
    fontWeight: '700',
    color: '#6A2E14',
    textAlign: 'center',
    lineHeight: 23,
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
  },
  dividerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    marginVertical: 10,
    gap: 8,
  },
  dividerLine: {
    width: 30,
    height: 1,
    backgroundColor: 'rgba(198, 161, 107, 0.55)',
  },
  dividerDiamond: {
    width: 6,
    height: 6,
    backgroundColor: '#C69249',
    transform: [{ rotate: '45deg' }],
    borderRadius: 1,
  },
  meaningText: {
    fontSize: 13,
    color: '#4B3B32',
    lineHeight: 20,
    textAlign: 'center',
    marginBottom: 14,
  },
  cardFooter: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingTop: 10,
    borderTopWidth: 1,
    borderTopColor: 'rgba(227, 212, 188, 0.7)',
  },
  cardBookRow: {
    flexDirection: 'row',
    alignItems: 'center',
    flex: 1,
    marginRight: 8,
    gap: 8,
  },
  emblemCircle: {
    width: 32,
    height: 32,
    borderRadius: 16,
    backgroundColor: '#FFF3E0',
    borderWidth: 1,
    borderColor: '#FFD6A5',
    justifyContent: 'center',
    alignItems: 'center',
  },
  cardBookName: {
    fontSize: 12.5,
    fontWeight: '700',
    color: DARK,
  },
  cardBookRef: {
    fontSize: 10.5,
    color: '#8A705C',
    marginTop: 1,
  },
  brandPill: {
    backgroundColor: '#FFF0DF',
    borderWidth: 1,
    borderColor: 'rgba(255, 107, 0, 0.25)',
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 12,
  },
  brandText: {
    fontSize: 10.5,
    fontWeight: '800',
    color: '#B54700',
    letterSpacing: 0.3,
  },
  storeFooter: {
    marginTop: 10,
    paddingTop: 8,
    borderTopWidth: 1,
    borderTopColor: 'rgba(227, 212, 188, 0.55)',
    alignItems: 'center',
  },
  storeAvailableLabel: {
    fontSize: 10,
    fontWeight: '700',
    color: '#8C3C0F',
    letterSpacing: 0.25,
    marginBottom: 4,
    textAlign: 'center',
  },
  storeBadgesRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
  },
  storeBadgePill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    backgroundColor: 'rgba(255, 255, 255, 0.72)',
    borderWidth: 1,
    borderColor: 'rgba(214, 181, 134, 0.45)',
    paddingHorizontal: 9,
    paddingVertical: 3.5,
    borderRadius: 10,
  },
  storeBadgeText: {
    fontSize: 10.5,
    fontWeight: '700',
    color: DARK,
  },
  storeDivider: {
    fontSize: 10,
    fontWeight: '800',
    color: '#B45309',
  },
  actionsRow: {
    flexDirection: 'row',
    justifyContent: 'space-around',
    alignItems: 'flex-start',
    paddingTop: 20,
    paddingBottom: 4,
  },
  actionItem: {
    alignItems: 'center',
    width: 92,
  },
  actionCircle: {
    width: 54,
    height: 54,
    borderRadius: 27,
    justifyContent: 'center',
    alignItems: 'center',
    marginBottom: 7,
    shadowColor: '#5A4136',
    shadowOpacity: 0.15,
    shadowRadius: 6,
    shadowOffset: { width: 0, height: 3 },
    elevation: 3,
  },
  copyCircle: {
    backgroundColor: '#FFF1E3',
    borderWidth: 1,
    borderColor: 'rgba(255, 107, 0, 0.28)',
  },
  copyCircleActive: {
    backgroundColor: '#16A34A',
    borderColor: '#16A34A',
  },
  actionLabel: {
    fontSize: 12,
    fontWeight: '600',
    color: '#4B3B32',
    textAlign: 'center',
  },
});

export default ThoughtShareModal;
