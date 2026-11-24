import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  Image,
  ImageBackground,
  Modal,
  Dimensions,
  RefreshControl,
  Platform,
  Alert,
  TextInput,
  Keyboard,
  Pressable,
  ScrollView,
  DeviceEventEmitter, KeyboardAvoidingView, Share, ActionSheetIOS, BackHandler, Easing
} from 'react-native';
import Animated, {
  useSharedValue,
  useAnimatedStyle,
  withSpring,
  withTiming,
  interpolate,
  Easing as ReanimatedEasing,
  runOnJS,
  useAnimatedScrollHandler,
} from 'react-native-reanimated';
import { OmSpinner, OmRefreshControl } from '../../src/components/CustomRefreshControl';
import { TopStatusScrim } from '../../src/components/TopStatusScrim';
import { useTabBar } from '../../src/contexts/TabBarContext';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { LinearGradient } from 'expo-linear-gradient';
import { useRouter, useNavigation, useLocalSearchParams, useFocusEffect, useIsFocused } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import * as NavigationBar from 'expo-navigation-bar';
import AsyncStorage from '@react-native-async-storage/async-storage';
import Svg, { Path } from 'react-native-svg';
import { FlashList } from '@shopify/flash-list';
import { useTranslation } from '../../src/utils/i18n';
import { isVideoUrl } from '../../src/utils/mediaQuality';
import { useScrollToHideTabBar } from '../../src/utils/scroll';
import { getSafeImagePicker } from '../../src/utils/safeImagePicker';
import { useAuthStore } from '../../src/store/authStore';
import { useUploadStore } from '../../src/store/uploadStore';
import {
  getUserProfile,
  viewPost,
  deletePost,
  updatePost,
  togglePostLike,
  getPostComments,
  deletePostComment,
  addPostComment,
  repostPost,
  updateProfile,
  uploadChatMedia,
  setupDualLocation,
} from '../../src/services/api';
import SharePostModal from '../../src/components/SharePostModal';
import UploadPostModal from '../../src/components/UploadPostModal';
import { Avatar, hasCustomPhoto } from '../../src/components/Avatar';
import PostFeedCard from '../../src/components/PostFeedCard';
import { MentionInput } from '../../src/components/MentionInput';
import { MentionText } from '../../src/components/MentionText';
import { DeleteConfirmationModal } from '../../src/components/DeleteConfirmationModal';
import { COLORS, SPACING } from '../../src/constants/theme';
const SafeFlashList = FlashList as any;

const { width } = Dimensions.get('window');
const GRID_GAP = 2;
const COLUMN_WIDTH = (width - GRID_GAP * 4) / 3;
const AVATAR_SIZE = 100;
const NAV_BAR_HEIGHT = 48;
const DEFAULT_COVER =
  'https://images.unsplash.com/photo-1604537466158-719b1972fb17?ixlib=rb-4.0.3&auto=format&fit=crop&w=1200&q=80';

let FileSystemModule: any = null;
try {
  FileSystemModule = require('expo-file-system');
} catch (error) {
  console.warn('expo-file-system unavailable for media sharing:', error);
}

type SettingItem = {
  id: string;
  icon: string;
  label: string;
  route?: string;
  disabled?: boolean;
  subLabel?: string;
  value?: string;
  action?: 'logout';
  color?: string;
};

export default function ProfileScreen() {
  const { t, language, setLanguage } = useTranslation();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const navigation = useNavigation<any>();
  const isFocused = useIsFocused();
  const { user, logout, updateUser } = useAuthStore();
  const { section } = useLocalSearchParams<{ section?: string }>();
  const userId = user?.id;
  const activeUserIdRef = useRef<string | undefined>(userId);
  const userRef = useRef(user);
  userRef.current = user;
  const lastLoadedUserIdRef = useRef<string | null>(null);
  const requestSequenceRef = useRef(0); // ponytail: track request sequence to avoid race conditions
  const isFetchingRef = useRef(false); // ponytail: track fetch state to prevent overlapping calls
  const scrollY = useSharedValue(0);
  const onProfileScrollTabBar = useScrollToHideTabBar();

  const isNavigatingRef = useRef(false);
  const safeNavigate = useCallback((action: () => void | Promise<void>, cooldown = 800) => {
    if (isNavigatingRef.current) return;
    isNavigatingRef.current = true;
    try {
      action();
    } finally {
      setTimeout(() => {
        isNavigatingRef.current = false;
      }, cooldown);
    }
  }, []);

  useEffect(() => {
    if (isFocused) {
      isNavigatingRef.current = false;
    }
  }, [isFocused]);

  useEffect(() => {
    if (section === 'personality_verification') {
      safeNavigate(() => {
        router.push('/profile/personality-verification');
      });
    }
  }, [section, safeNavigate]);

  const SETTINGS_SECTIONS = useMemo<{ id: string; title: string; items: SettingItem[] }[]>(() => {
    if (Platform.OS === 'android') {
      return [
        {
          id: 'account',
          title: t('account'),
          items: [
            { id: 'edit', icon: 'person-circle-outline', label: t('manageProfile'), route: '/profile/edit' },
            { id: 'kyc', icon: 'globe-outline', label: t('kycVerification'), route: '/kyc' },
            { id: 'notifications', icon: 'notifications-outline', label: t('notifications'), route: '/settings/notifications' },
            { id: 'privacy', icon: 'lock-closed-outline', label: t('privacy'), route: '/settings/privacy', disabled: false },
          ],
        },
        {
          id: 'preferences',
          title: t('preferences'),
          items: [
            { id: 'about_us', icon: 'information-circle-outline', label: t('aboutUs'), route: '/settings/about' },
            { id: 'location', icon: 'location-outline', label: t('location'), route: '/settings/location', disabled: false },
            { id: 'language', icon: 'language-outline', label: t('languageLabel'), value: language === 'en' ? t('english') : t('hindi') },
          ],
        },
        {
          id: 'support',
          title: t('support'),
          items: [
            { id: 'guidelines', icon: 'document-text-outline', label: t('communityGuidelines'), route: '/settings/guidelines' },
            { id: 'logout', icon: 'log-out-outline', label: t('logout'), action: 'logout' },
          ],
        },
      ];
    }

    return [
      {
        id: 'account',
        title: t('account'),
        items: [
          { id: 'edit', icon: 'person-circle', label: t('manageProfile'), route: '/profile/edit', color: '#F97316' },
          { id: 'kyc', icon: 'shield-checkmark', label: t('kycVerification'), route: '/kyc', color: '#FB923C' },
          { id: 'personality_verification', icon: 'ribbon', label: t('personalityVerification'), route: '/profile/personality-verification', color: '#D4AF37' },
          { id: 'notifications', icon: 'notifications', label: t('notifications'), route: '/settings/notifications', color: '#F59E0B' },
          { id: 'privacy', icon: 'lock-closed', label: t('privacy'), route: '/settings/privacy', disabled: false, color: '#D97706' },
        ],
      },
      {
        id: 'preferences',
        title: t('preferences'),
        items: [
          { id: 'location', icon: 'location', label: t('location'), route: '/settings/location', disabled: false, color: '#EA580C' },
          { id: 'language', icon: 'language', label: t('languageLabel'), value: language === 'en' ? t('english') : t('hindi'), disabled: false, color: '#B45309' },
        ],
      },
      {
        id: 'support',
        title: t('support'),
        items: [
          { id: 'guidelines', icon: 'document-text', label: t('communityGuidelines'), route: '/settings/guidelines', color: '#92400E' },
          { id: 'logout', icon: 'log-out', label: t('logout'), action: 'logout', color: '#B91C1C' },
        ],
      },
    ];
  }, [language]);

  const [profile, setProfile] = useState<any>(user || null);
  const [loading, setLoading] = useState(!user);

  useEffect(() => {
    if (user) {
      setProfile((prev: any) => prev ? { ...prev, ...user } : user);
    }
  }, [user]);
  const [posts, setPosts] = useState<any[]>([]);
  const [postsLoading, setPostsLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const androidRefreshAnim = useSharedValue(0);

  useEffect(() => {
    if (Platform.OS === 'android') {
      if (refreshing) {
        androidRefreshAnim.value = withSpring(1, { damping: 12, stiffness: 80 });
      } else {
        androidRefreshAnim.value = withTiming(0, {
          duration: 250,
          easing: ReanimatedEasing.out(ReanimatedEasing.ease),
        });
      }
    }
  }, [refreshing, androidRefreshAnim]);

  const androidRefreshStyle = useAnimatedStyle(() => ({
    height: interpolate(androidRefreshAnim.value, [0, 1], [0, 52]),
    opacity: interpolate(androidRefreshAnim.value, [0, 0.4, 1], [0, 0.5, 1]),
  }));

  const [hasMore, setHasMore] = useState(true);
  const [offset, setOffset] = useState(0);
  const offsetRef = useRef(0);
  const hasMoreRef = useRef(true);
  const [postsCount, setPostsCount] = useState(0);
  const LIMIT = 15;

  const [showSettingsModal, setShowSettingsModal] = useState(false);
  const settingsSheetAnim = useSharedValue(600);
  const settingsScrollY = useSharedValue(0);

  const onSettingsScroll = useAnimatedScrollHandler({
    onScroll: (event) => {
      settingsScrollY.value = event.contentOffset.y;
    },
  });

  const openSettingsModal = useCallback(() => {
    setShowSettingsModal(true);
    settingsSheetAnim.value = 600;
    settingsSheetAnim.value = withSpring(0, {
      damping: 24,
      mass: 0.8,
      stiffness: 220,
    });
  }, [settingsSheetAnim]);

  const closeSettingsModal = useCallback((onFinished?: () => void) => {
    settingsSheetAnim.value = withTiming(600, { duration: 180 }, (finished) => {
      if (finished) {
        runOnJS(setShowSettingsModal)(false);
        if (onFinished) {
          runOnJS(onFinished)();
        }
      }
    });
  }, [settingsSheetAnim]);

  const settingsSheetStyle = useAnimatedStyle(() => ({
    transform: [{ translateY: settingsSheetAnim.value }],
  }));

  const settingsBackdropStyle = useAnimatedStyle(() => ({
    opacity: interpolate(settingsSheetAnim.value, [0, 600], [1, 0]),
  }));

  useEffect(() => {
    if (Platform.OS === 'android') {
      try {
        if (typeof (NavigationBar as any).setBackgroundColorAsync === 'function') {
          (NavigationBar as any).setBackgroundColorAsync('#000000').catch(() => {});
        }
        if (typeof NavigationBar.setStyle === 'function') {
          NavigationBar.setStyle('light' as any);
        } else if (typeof (NavigationBar as any).setButtonStyleAsync === 'function') {
          (NavigationBar as any).setButtonStyleAsync('light').catch(() => {});
        }
      } catch (err) {}
    }
  }, [showSettingsModal]);

  useEffect(() => {
    if (showSettingsModal) {
      try {
        const { startScreenTime } = require('../../src/services/firebase/analytics');
        startScreenTime('SettingsMenu');
      } catch (e) {}
    } else {
      try {
        const { endScreenTime } = require('../../src/services/firebase/analytics');
        endScreenTime('SettingsMenu');
      } catch (e) {}
    }
  }, [showSettingsModal]);
  const [avatarModalVisible, setAvatarModalVisible] = useState(false);
  const [selectedPost, setSelectedPost] = useState<any>(null);
  const [postModalVisible, setPostModalVisible] = useState(false);
  const [editingPostId, setEditingPostId] = useState<string | null>(null);
  const [editedCaption, setEditedCaption] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);
  const [activePostKey, setActivePostKey] = useState<string | null>(null);
  const postOffsetsRef = useRef<Record<string, number>>({});
  const postHeightsRef = useRef<Record<string, number>>({});
  const postListRef = useRef<any>(null);
  const hasScrolledToPost = useRef(false);
  const [activeTab, setActiveTab] = useState('grid');

  const [showLanguageModal, setShowLanguageModal] = useState(false);
  const [commentModalVisible, setCommentModalVisible] = useState(false);
  const [keyboardVisible, setKeyboardVisible] = useState(false);
  const [keyboardHeight, setKeyboardHeight] = useState(0);

  useEffect(() => {
    if (!isFocused) return;
    const showSubscription = Keyboard.addListener('keyboardDidShow', (e) => {
      setKeyboardHeight(e.endCoordinates.height);
      setKeyboardVisible(true);
    });
    const hideSubscription = Keyboard.addListener('keyboardDidHide', () => {
      setKeyboardHeight(0);
      setKeyboardVisible(false);
    });
    return () => {
      showSubscription.remove();
      hideSubscription.remove();
    };
  }, [isFocused]);

  // Tab bar visibility control
  let showTabBar: (() => void) | undefined;
  let hideTabBar: (() => void) | undefined;
  try {
    const tabBar = useTabBar();
    showTabBar = tabBar.showTabBar;
    hideTabBar = tabBar.hideTabBar;
  } catch (e) { }

  useEffect(() => {
    if (Platform.OS !== 'android' || !isFocused) return;

    const backAction = () => {
      if (commentModalVisible) {
        setCommentModalVisible(false);
        return true;
      }
      if (showLanguageModal) {
        setShowLanguageModal(false);
        return true;
      }
      if (showSettingsModal) {
        closeSettingsModal();
        return true;
      }
      if (postModalVisible) {
        setPostModalVisible(false);
        showTabBar?.();
        return true;
      }
      return false;
    };

    const backHandler = BackHandler.addEventListener('hardwareBackPress', backAction);
    return () => backHandler.remove();
  }, [isFocused, postModalVisible, commentModalVisible, showLanguageModal, showSettingsModal]);
  const [postComments, setPostComments] = useState<any[]>([]);
  const [commentsLoading, setCommentsLoading] = useState(false);
  const [commentText, setCommentText] = useState('');
  const [replyingToComment, setReplyingToComment] = useState<any | null>(null);
  const [commentSubmitting, setCommentSubmitting] = useState(false);
  const [shareModalVisible, setShareModalVisible] = useState(false);

  const [selectedSharePost, setSelectedSharePost] = useState<any | null>(null);
  const [selectedCommentPost, setSelectedCommentPost] = useState<any | null>(null);
  const [activeCommentMenuId, setActiveCommentMenuId] = useState<string | null>(null);

  // Toast states
  const [toastVisible, setToastVisible] = useState(false);
  const [toastMessage, setToastMessage] = useState('');
  const [showUploadModal, setShowUploadModal] = useState(false);
  const [showBioModal, setShowBioModal] = useState(false);
  const [showLocationModal, setShowLocationModal] = useState(false);
  const [bioDraft, setBioDraft] = useState('');
  const [locationDraft, setLocationDraft] = useState('');
  const [savingProfileField, setSavingProfileField] = useState(false);
  const [savedCount, setSavedCount] = useState(0);
  const [deleteConfirmVisible, setDeleteConfirmVisible] = useState(false);
  const [postToDelete, setPostToDelete] = useState<any | null>(null);
  const handleUploadStart = async (
    media: any,
    caption: string,
    filterName?: string,
    communityLevel: string = 'city',
    category: string = 'feed',
    mediaWidth?: number,
    mediaHeight?: number,
    cropOffsetX?: number,
    cropOffsetY?: number,
    originalWidth?: number,
    originalHeight?: number
  ) => {
    useUploadStore.getState().startBackgroundUpload({
      uri: media.uri,
      type: media.mimeType,
      name: media.name,
      mediaType: media.mediaType,
      caption,
      selectedFilter: filterName || 'Normal',
      communityLevel,
      uploadCategory: category,
      mediaWidth,
      mediaHeight,
      offsetXPercent: cropOffsetX,
      offsetYPercent: cropOffsetY,
      originalWidth,
      originalHeight
    });
  };

  const showToast = useCallback((message: string) => {
    setToastMessage(message);
    setToastVisible(true);
    setTimeout(() => {
      setToastVisible(false);
    }, 3000);
  }, []);

  const fetchProfile = useCallback(async (showLoading = true) => {
    console.log('[Profile] fetchProfile called, userId:', userId);
    if (!userId || userId.toLowerCase().trim() === 'undefined' || userId.toLowerCase().trim() === 'null' || userId.toLowerCase().trim() === 'none') {
      console.log('[Profile] no userId in fetchProfile');
      setLoading(false);
      return;
    }
    if (showLoading) setLoading(true);
    const requestedUserId = userId;
    try {
      const res = await getUserProfile();
      if (requestedUserId !== activeUserIdRef.current) return;
      const nextProfile = res.data || {};
      setProfile(nextProfile);
      updateUser(nextProfile);
    } catch (error: any) {
      if (requestedUserId !== activeUserIdRef.current) return;
      console.error('Error fetching profile:', error);
      if (error && error.response) {
        console.error('Error status:', error.response.status);
        console.error('Error data:', error.response.data);
      }
      console.error('Error message:', error?.message);
      setProfile(userRef.current || null);
    } finally {
      if (requestedUserId === activeUserIdRef.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [logout, router, updateUser, userId]);

  useEffect(() => {
    const loadSavedCount = async () => {
      try {
        const raw = await AsyncStorage.getItem(`saved_posts_${userId}`);
        const parsed = raw ? JSON.parse(raw) : [];
        setSavedCount(Array.isArray(parsed) ? parsed.length : 0);
      } catch {
        setSavedCount(0);
      }
    };
    if (userId) loadSavedCount();
  }, [userId]);

  const uploadProfileImage = async (
    asset: any,
    field: 'photo' | 'cover_photo'
  ) => {
    showToast(field === 'photo' ? 'Uploading profile photo...' : 'Uploading cover photo...');
    const file = {
      uri: asset.uri,
      name: asset.fileName || (field === 'photo' ? 'avatar.webp' : 'cover.webp'),
      type: asset.mimeType || 'image/jpeg',
    };
    const uploadRes = await uploadChatMedia(file);
    const url = uploadRes.data.url || uploadRes.data.mediaUrl;
    if (!url) throw new Error('Upload failed');
    await updateProfile({ [field]: url } as any);
    await fetchProfile(false);

    // Invalidate image cache so updates show immediately
    if (Platform.OS !== 'web') {
      try {
        const { Image: ExpoImage } = require('expo-image');
        await ExpoImage.clearMemoryCache();
      } catch (err) {
        console.warn('Failed to clear Expo Image memory cache:', err);
      }
    }

    showToast(field === 'photo'
      ? (t('language') === 'hi' ? 'प्रोफ़ाइल फ़ोटो अपडेट हो गई!' : 'Profile photo updated!')
      : (t('language') === 'hi' ? 'कवर फ़ोटो अपडेट हो गई!' : 'Cover photo updated!')
    );
  };

  const pickProfileImage = async (field: 'photo' | 'cover_photo', source: 'library' | 'camera') => {
    try {
      const ImagePicker = getSafeImagePicker();
      if (!ImagePicker) {
        showToast('Image picker native module is not available. Rebuild app with npx expo run:android.');
        return;
      }
      if (source === 'camera') {
        const permission = await ImagePicker.requestCameraPermissionsAsync();
        if (!permission.granted) {
          if (Platform.OS === 'ios') {
            ActionSheetIOS.showActionSheetWithOptions(
              {
                title: t('language') === 'hi' ? 'अनुमति की आवश्यकता है' : 'Permission needed',
                message: t('language') === 'hi' ? 'फ़ोटो लेने के लिए कैमरा एक्सेस की अनुमति दें।' : 'Allow camera access to take a photo.',
                options: ['OK'],
                cancelButtonIndex: 0,
              },
              () => { }
            );
          } else {
            Alert.alert(
              t('language') === 'hi' ? 'अनुमति की आवश्यकता है' : 'Permission needed',
              t('language') === 'hi' ? 'फ़ोटो लेने के लिए कैमरा एक्सेस की अनुमति दें।' : 'Allow camera access to take a photo.'
            );
          }
          return;
        }
      }
      const launcher =
        source === 'camera'
          ? ImagePicker.launchCameraAsync
          : ImagePicker.launchImageLibraryAsync;
      const result = await launcher({
        mediaTypes: ['images'] as any,
        allowsEditing: true,
        aspect: field === 'photo' ? [1, 1] : undefined,
        quality: 0.85,
      });
      if (!result.canceled && result.assets?.length) {
        await uploadProfileImage(result.assets[0], field);
      }
    } catch (error) {
      console.error(error);
      showToast(t('language') === 'hi' ? 'छवि अपलोड करने में विफल' : 'Failed to upload image');
    }
  };

  const showImageSourcePicker = (field: 'photo' | 'cover_photo') => {
    const title = field === 'photo'
      ? (t('language') === 'hi' ? 'प्रोफ़ाइल फ़ोटो' : 'Profile photo')
      : (t('language') === 'hi' ? 'कवर फ़ोटो' : 'Cover photo');
    if (Platform.OS === 'web') {
      pickProfileImage(field, 'library');
      return;
    }

    const optionsList = [
      { text: t('language') === 'hi' ? 'गैलरी' : 'Gallery', onPress: () => pickProfileImage(field, 'library') },
      { text: t('language') === 'hi' ? 'कैमरा' : 'Camera', onPress: () => pickProfileImage(field, 'camera') },
      { text: t('cancel'), onPress: () => { }, style: 'cancel' },
    ];

    if (Platform.OS === 'ios') {
      ActionSheetIOS.showActionSheetWithOptions(
        {
          options: optionsList.map(o => o.text),
          cancelButtonIndex: 2,
          title,
          message: t('language') === 'hi' ? 'स्रोत चुनें' : 'Choose a source',
        },
        (buttonIndex) => {
          optionsList[buttonIndex]?.onPress();
        }
      );
    } else {
      Alert.alert(
        title,
        t('language') === 'hi' ? 'स्रोत चुनें' : 'Choose a source',
        optionsList.map(o => ({
          text: o.text,
          onPress: o.onPress,
          style: o.style as any,
        })),
        { cancelable: true }
      );
    }
  };


  const removeProfilePhoto = async () => {
    showToast(t('language') === 'hi' ? 'प्रोफ़ाइल फ़ोटो हटाई जा रही है...' : 'Removing profile photo...');
    try {
      await updateProfile({ photo: '' });
      await fetchProfile(false);

      // Invalidate image cache so updates show immediately
      if (Platform.OS !== 'web') {
        try {
          const { Image: ExpoImage } = require('expo-image');
          await ExpoImage.clearMemoryCache();
        } catch (err) {
          console.warn('Failed to clear Expo Image memory cache:', err);
        }
      }

      showToast(t('language') === 'hi' ? 'प्रोफ़ाइल फ़ोटो हटा दी गई!' : 'Profile photo removed!');
    } catch (error) {
      console.error(error);
      showToast(t('language') === 'hi' ? 'प्रोफ़ाइल फ़ोटो हटाने में विफल' : 'Failed to remove profile photo');
    }
  };

  const confirmRemoveProfilePhoto = () => {
    if (Platform.OS === 'ios') {
      ActionSheetIOS.showActionSheetWithOptions(
        {
          title: t('language') === 'hi' ? 'प्रोफ़ाइल फ़ोटो हटाएँ' : 'Remove Profile Photo',
          message: t('language') === 'hi' ? 'क्या आप वाकई अपनी प्रोफ़ाइल फ़ोटो हटाना चाहते हैं?' : 'Are you sure you want to remove your profile photo?',
          options: [
            t('cancel'),
            t('language') === 'hi' ? 'हटाएँ' : 'Remove',
          ],
          destructiveButtonIndex: 1,
          cancelButtonIndex: 0,
        },
        (buttonIndex) => {
          if (buttonIndex === 1) {
            removeProfilePhoto();
          }
        }
      );
    } else {
      Alert.alert(
        t('language') === 'hi' ? 'प्रोफ़ाइल फ़ोटो हटाएँ' : 'Remove Profile Photo',
        t('language') === 'hi' ? 'क्या आप वाकई अपनी प्रोफ़ाइल फ़ोटो हटाना चाहते हैं?' : 'Are you sure you want to remove your profile photo?',
        [
          { text: t('cancel'), style: 'cancel' },
          { text: t('language') === 'hi' ? 'हटाएँ' : 'Remove', style: 'destructive', onPress: removeProfilePhoto },
        ],
        { cancelable: true }
      );
    }
  };

  const showAvatarOptions = () => {
    const photoUrl = profile?.photo || user?.photo;
    const hasPhoto = hasCustomPhoto(photoUrl);

    if (!hasPhoto) {
      showImageSourcePicker('photo');
    } else {
      const title = t('language') === 'hi' ? 'प्रोफ़ाइल फ़ोटो' : 'Profile photo';
      const optionsList = [
        { text: t('language') === 'hi' ? 'फ़ोटो देखें' : 'View Profile Photo', onPress: () => setAvatarModalVisible(true) },
        { text: t('language') === 'hi' ? 'फ़ोटो बदलें' : 'Change Profile Photo', onPress: () => showImageSourcePicker('photo') },
        { text: t('language') === 'hi' ? 'फ़ोटो हटाएँ' : 'Remove Profile Photo', onPress: confirmRemoveProfilePhoto, style: 'destructive' },
        { text: t('cancel'), onPress: () => { }, style: 'cancel' },
      ];

      if (Platform.OS === 'ios') {
        ActionSheetIOS.showActionSheetWithOptions(
          {
            options: optionsList.map(o => o.text),
            cancelButtonIndex: 3,
            destructiveButtonIndex: 2,
            title,
          },
          (buttonIndex) => {
            optionsList[buttonIndex]?.onPress();
          }
        );
      } else {
        Alert.alert(
          title,
          t('language') === 'hi' ? 'विकल्प चुनें' : 'Choose an option',
          optionsList.map(o => ({
            text: o.text,
            onPress: o.onPress,
            style: o.style as any,
          })),
          { cancelable: true }
        );
      }
    }
  };

  const handleShareProfile = async () => {
    const username = profile?.sl_id || user?.sl_id || 'profile';
    const displayName = profile?.name || user?.name || 'User';
    const photoUrl = profile?.photo || user?.photo;
    const profileUrl = `https://brahmand.app/profile/${userId}`;
    const message = t('language') === 'hi'
      ? `ब्रह्मांड पर ${displayName} (@${username}) को देखें!\n\n${profileUrl}`
      : `Check out ${displayName} (@${username}) on Brahmand!\n\n${profileUrl}`;
    try {
      if (Platform.OS === 'ios' && photoUrl && FileSystemModule?.downloadAsync && FileSystemModule?.cacheDirectory) {
        const localPath = `${FileSystemModule.cacheDirectory}profile-${Date.now()}.jpg`;
        const downloadRes = await FileSystemModule.downloadAsync(photoUrl, localPath);
        if (downloadRes?.uri) {
          await Share.share({
            message,
            url: downloadRes.uri,
            title: t('language') === 'hi' ? `ब्रह्मांड पर ${displayName}` : `${displayName} on Brahmand`,
          });
          return;
        }
      }
      await Share.share({
        message,
        url: profileUrl,
        title: t('language') === 'hi' ? `ब्रह्मांड पर ${displayName}` : `${displayName} on Brahmand`,
      });
    } catch (error: any) {
      const msg = String(error?.message || '').toLowerCase();
      if (!msg.includes('cancel') && !msg.includes('dismiss')) {
        showToast(t('language') === 'hi' ? 'प्रोफ़ाइल साझा नहीं की जा सकी' : 'Could not share profile');
      }
    }
  };

  const openBioEditor = () => {
    setBioDraft(profile?.bio || user?.bio || '');
    setShowBioModal(true);
  };

  const openLocationEditor = () => {
    const loc = profile?.home_location || user?.home_location;
    setLocationDraft(loc ? `${loc.city || ''}, ${loc.state || ''}`.replace(/^,\s*|,\s*$/g, '') : '');
    setShowLocationModal(true);
  };

  const saveBio = async () => {
    setSavingProfileField(true);
    try {
      await updateProfile({ bio: bioDraft.trim() });
      await fetchProfile(false);
      setShowBioModal(false);
      showToast(t('language') === 'hi' ? 'बायो अपडेट हो गया' : 'Bio updated');
    } catch {
      showToast(t('language') === 'hi' ? 'बायो अपडेट करने में विफल' : 'Failed to update bio');
    } finally {
      setSavingProfileField(false);
    }
  };

  const saveLocation = async () => {
    const parts = locationDraft.split(',').map((p) => p.trim()).filter(Boolean);
    if (parts.length < 2) {
      if (Platform.OS === 'ios') {
        ActionSheetIOS.showActionSheetWithOptions(
          {
            title: t('language') === 'hi' ? 'स्थान' : 'Location',
            message: t('language') === 'hi' ? 'स्थान को शहर, राज्य के रूप में दर्ज करें' : 'Enter location as City, State',
            options: ['OK'],
            cancelButtonIndex: 0,
          },
          () => { }
        );
      } else {
        Alert.alert(
          t('language') === 'hi' ? 'स्थान' : 'Location',
          t('language') === 'hi' ? 'स्थान को शहर, राज्य के रूप में दर्ज करें' : 'Enter location as City, State'
        );
      }
      return;
    }
    setSavingProfileField(true);
    try {
      await setupDualLocation({
        home_location: {
          country: 'India',
          city: parts[0],
          state: parts[1],
          area: parts[0],
        },
      });
      await fetchProfile(false);
      setShowLocationModal(false);
      showToast(t('language') === 'hi' ? 'स्थान अपडेट हो गया' : 'Location updated');
    } catch {
      showToast(t('language') === 'hi' ? 'स्थान अपडेट करने में विफल' : 'Failed to update location');
    } finally {
      setSavingProfileField(false);
    }
  };

  const loadPosts = useCallback(async (reset = false, silent = false) => {
    if (!userId) return;

    if (isFetchingRef.current || (!reset && !hasMoreRef.current)) return;
    isFetchingRef.current = true;

    const currentOffset = reset ? 0 : offsetRef.current;

    if (!silent) {
      setPostsLoading(true);
    }

    try {
      const { getMyPosts } = require('../../src/services/api');
      const response = await getMyPosts(6, currentOffset);
      const payload = response.data;
      const incomingPosts = payload?.posts || [];

      // Strict validation: every post must belong to the logged-in user
      const validated: any[] = [];
      const seenIds = new Set<string>();
      for (const p of incomingPosts) {
        if (!p || p.id === undefined || p.id === null || String(p.id).trim() === '') {
          continue;
        }
        if (p.user_id !== userId) {
          console.error(`SECURITY VIOLATION: Post ${p.id} belongs to user ${p.user_id} but was returned for user ${userId}!`);
          continue;
        }
        const idStr = String(p.id);
        if (!seenIds.has(idStr)) {
          seenIds.add(idStr);
          validated.push(p);
        }
      }

      const nextOffset = currentOffset + validated.length;
      const nextHasMore = !payload?.has_reached_end;

      setPosts(prev => {
        if (reset) return validated;
        const existingIds = new Set();
        for (const x of prev) existingIds.add(String(x.id));
        const deduplicated = validated.filter(x => !existingIds.has(String(x.id)));
        return [...prev, ...deduplicated];
      });
      setPostsCount(payload?.total || 0);

      offsetRef.current = nextOffset;
      hasMoreRef.current = nextHasMore;
      setOffset(nextOffset);
      setHasMore(nextHasMore);
    } catch (err) {
      console.warn('Failed to load posts on profile:', err);
    } finally {
      isFetchingRef.current = false;
      setPostsLoading(false);
      setRefreshing(false);
    }
  }, [userId]);

  const handleUploadPostSuccess = () => {
    setShowUploadModal(false);
  };

  useFocusEffect(
    useCallback(() => {
      const isPlaceholder = !userId ||
        userId.toLowerCase().trim() === 'undefined' ||
        userId.toLowerCase().trim() === 'null' ||
        userId.toLowerCase().trim() === 'none' ||
        userId === '';

      if (isPlaceholder) {
        setPostsLoading(false);
        setLoading(false);
        return;
      }

      const currentUser = userRef.current;
      if (currentUser) {
        setProfile((prev: any) => prev ? { ...prev, ...currentUser } : currentUser);
      }

      const isDifferentUser = lastLoadedUserIdRef.current !== userId;

      if (isDifferentUser) {
        lastLoadedUserIdRef.current = userId;
        activeUserIdRef.current = userId;

        setPosts([]);
        setPostsCount(0);
        offsetRef.current = 0;
        hasMoreRef.current = true;
        setOffset(0);
        setHasMore(true);
        setProfile(currentUser || null);

        fetchProfile(!currentUser);
        loadPosts(true);
      } else {
        // Tab focus return: light refresh without wiping posts or triggering infinite re-render loop
        fetchProfile(false);
      }
    }, [userId, loadPosts, fetchProfile])
  );

  // Listen for background video/post uploads and instantly prepend to profile feed & increment posts count
  useEffect(() => {
    const sub = DeviceEventEmitter.addListener('post_uploaded', (newPost: any) => {
      console.log('[Profile] post_uploaded event received:', newPost?.id);
      if (newPost && (!newPost.user_id || newPost.user_id === userId)) {
        setPosts((prev) => {
          if (prev.some((p) => String(p.id) === String(newPost.id))) return prev;
          return [newPost, ...prev];
        });
        setPostsCount((prev) => prev + 1);
      }
    });
    return () => sub.remove();
  }, [userId]);

  const onRefresh = useCallback(() => {
    setRefreshing(true);
    fetchProfile(false);
    loadPosts(true);
  }, [fetchProfile, loadPosts]);

  const handleMenuPress = (item: SettingItem) => {
    if (item.id === 'culture') {
      closeSettingsModal();
      return;
    }

    if (item.id === 'language') {
      closeSettingsModal(() => {
        setShowLanguageModal(true);
      });
      return;
    }

    if (item.action === 'logout') {
      handleLogout();
      return;
    }

    if (item.disabled) {
      closeSettingsModal();
      return;
    }

    if (item.id === 'personality_verification') {
      closeSettingsModal(() => {
        safeNavigate(() => {
          const status = user?.personality_verification_status;
          if (status === 'pending' || status === 'approved') {
            router.push('/profile/personality-verification-success');
          } else {
            router.push('/profile/personality-verification');
          }
        });
      });
      return;
    }

    if (item.route) {
      closeSettingsModal(() => {
        safeNavigate(() => {
          router.push(item.route as any);
        });
      });
    } else {
      closeSettingsModal();
    }
  };


  const performLogout = async () => {
    // Dismiss the settings modal now that the user has confirmed logout
    closeSettingsModal();
    try {
      await logout();
      if (Platform.OS === 'web') {
        // Hard reset for web to clear any cached state
        window.location.href = '/';
      } else {
        router.replace('/');
      }
    } catch (error) {
      console.error('Logout error:', error);
      // Fallback redirect
      router.replace('/');
    }
  };

  const handleLogout = () => {
    if (Platform.OS === 'web') {
      performLogout();
      return;
    }

    if (Platform.OS === 'ios') {
      ActionSheetIOS.showActionSheetWithOptions(
        {
          title: t('logoutConfirm'),
          message: t('language') === 'hi' ? 'क्या आप सचमुच लॉगआउट करना चाहते हैं?' : 'Are you sure you want to logout?',
          options: [
            t('cancel'),
            t('language') === 'hi' ? 'लॉगआउट' : 'Logout',
          ],
          destructiveButtonIndex: 1,
          cancelButtonIndex: 0,
        },
        (buttonIndex) => {
          if (buttonIndex === 1) {
            performLogout();
          } else {
            // Dismiss the settings modal overlay if the user cancels
            setShowSettingsModal(false);
          }
        }
      );
    } else {
      // On Android, Alert renders behind an open Modal due to native z-order.
      // Dismiss the modal first, then show Alert after modal fully closes.
      setShowSettingsModal(false);
      setTimeout(() => {
        Alert.alert(
          t('language') === 'hi' ? 'लॉगआउट' : 'Logout',
          t('language') === 'hi' ? 'क्या आप सचमुच लॉगआउट करना चाहते हैं?' : 'Are you sure you want to logout?',
          [
            { text: t('cancel'), style: 'cancel' },
            { text: t('language') === 'hi' ? 'लॉगआउट' : 'Logout', style: 'destructive', onPress: performLogout },
          ],
          { cancelable: true }
        );
      }, 300);
    }
  };

  const handleDeletePost = async (post: any) => {
    const postId = post?.id;
    if (!postId) return;

    const removedPost = post;
    setPosts((prev) => prev.filter((item) => item.id !== postId));
    setPostsCount((prev) => Math.max(0, prev - 1));
    if (selectedPost?.id === postId) {
      setSelectedPost(null);
      setPostModalVisible(false);
    }

    try {
      await deletePost(postId);
      showToast(t('language') === 'hi' ? 'पोस्ट सफलतापूर्वक हटा दी गई' : 'Post deleted successfully');
    } catch (error) {
      console.warn('Failed to delete post:', error);
      setPosts((prev) => (prev.some((item) => item.id === postId) ? prev : [removedPost, ...prev]));
      setPostsCount((prev) => prev + 1);
      Alert.alert(
        t('language') === 'hi' ? 'पोस्ट हटाने में असमर्थ' : 'Unable to delete post',
        t('language') === 'hi' ? 'कृपया बाद में पुनः प्रयास करें।' : 'Please try again later.'
      );
    }
  };

  const confirmDeletePost = (post: any) => {
    if (!post?.id) return;
    setPostToDelete(post);
    setDeleteConfirmVisible(true);
  };

  const openPostModal = (post: any) => {
    if (!post?.id) return;
    setSelectedPost(post);
    setPostModalVisible(true);
    hideTabBar?.();
    setEditedCaption(post?.caption || '');
    hasScrolledToPost.current = false;
    setActivePostKey(`profile-detail-${post.id}`);
    postOffsetsRef.current = {};
    postHeightsRef.current = {};
    try {
      viewPost(post.id);
    } catch (e) { }
  };

  const handleEditPost = (post: any) => {
    setSelectedPost(post);
    setEditedCaption(post?.caption || '');
    setEditingPostId(post?.id);
  };

  const cancelEdit = () => {
    setEditingPostId(null);
    setEditedCaption('');
    setSavingEdit(false);
  };

  const savePostEdit = async () => {
    if (!selectedPost?.id || savingEdit) return;
    const postId = selectedPost.id;
    setSavingEdit(true);

    try {
      const response = await updatePost(postId, { caption: editedCaption });
      const updatedPost = response.data?.post ? response.data.post : { ...selectedPost, caption: editedCaption };
      setSelectedPost(updatedPost);
      setPosts((prev) => prev.map((item) => item.id === postId ? updatedPost : item));
      showToast(t('language') === 'hi' ? 'पोस्ट सफलतापूर्वक अपडेट हो गई!' : 'Post updated successfully');
      setEditingPostId(null);
    } catch (error) {
      console.warn('Failed to update post:', error);
      Alert.alert(
        t('language') === 'hi' ? 'बदलाव सहेजने में असमर्थ' : 'Unable to save changes',
        t('language') === 'hi' ? 'कृपया बाद में पुनः प्रयास करें।' : 'Please try again later.'
      );
    } finally {
      setSavingEdit(false);
    }
  };

  const handleLikePost = useCallback(async (post: any) => {
    const postId = post?.id;
    if (!postId) return;
    const liked = !!post?.liked_by_me;
    const currentLikes = Number(post?.likes_count || 0);
    const optimisticPost = {
      ...post,
      liked_by_me: !liked,
      likes_count: liked ? Math.max(0, currentLikes - 1) : currentLikes + 1,
    };

    if (selectedPost?.id === postId) setSelectedPost(optimisticPost);
    setPosts((prev) => prev.map((item) => (item.id === postId ? optimisticPost : item)));

    try {
      const response = await togglePostLike(postId);
      const updatedPost = response.data?.post;
      if (updatedPost) {
        if (selectedPost?.id === postId) setSelectedPost((prev: any) => ({ ...prev, ...updatedPost }));
        setPosts((prev) => prev.map((item) => (item.id === postId ? { ...item, ...updatedPost } : item)));
      }
    } catch (error) {
      console.warn('Failed to like post:', error);
      if (selectedPost?.id === postId) setSelectedPost(post);
      setPosts((prev) => prev.map((item) => (item.id === postId ? post : item)));
    }
  }, [selectedPost]);

  const loadComments = async (postId: string) => {
    setCommentsLoading(true);
    try {
      const response = await getPostComments(postId, 300);
      setPostComments(Array.isArray(response.data) ? response.data : []);
    } catch (error) {
      console.warn('Failed to load comments:', error);
      setPostComments([]);
    } finally {
      setCommentsLoading(false);
    }
  };

  const handleOpenComment = useCallback(async (post: any) => {
    const postId = post?.id;
    if (!postId) return;

    setSelectedCommentPost(post);
    setCommentText('');
    setReplyingToComment(null);
    setCommentModalVisible(true);
    loadComments(postId);
  }, []);

  const handleSubmitComment = async () => {
    if (!selectedCommentPost?.id || !commentText.trim() || commentSubmitting) return;

    setCommentSubmitting(true);
    try {
      const parentId = replyingToComment?.id || undefined;
      const response = await addPostComment(selectedCommentPost.id, commentText.trim(), parentId);
      const updatedPost = response.data?.post || response.data;
      const serverComment = response.data?.comment;

      if (updatedPost) {
        if (selectedPost?.id === selectedCommentPost.id) setSelectedPost((prev: any) => ({ ...prev, ...updatedPost }));
        setPosts((prev) =>
          prev.map((item) => (item.id === selectedCommentPost.id ? { ...item, ...updatedPost } : item))
        );
        setSelectedCommentPost((prev: any) => (prev?.id === selectedCommentPost.id ? { ...prev, ...updatedPost } : prev));
      }

      await loadComments(selectedCommentPost.id);
      setCommentText('');
      setReplyingToComment(null);
      Keyboard.dismiss();
    } catch (error) {
      console.warn('Failed to add comment:', error);
      Alert.alert('Error', 'Could not post comment.');
    } finally {
      setCommentSubmitting(false);
    }
  };

  const handleDeleteComment = async (comment: any) => {
    const commentId = comment?.id;
    if (!commentId || !selectedCommentPost?.id) return;

    const originalComments = [...postComments];
    const originalPost = { ...selectedCommentPost };

    setPostComments(prev => prev.filter(c => c.id !== commentId));

    const targetPostId = selectedCommentPost.id;
    setPosts(prev => prev.map(p => {
      if (p.id === targetPostId) {
        return {
          ...p,
          comments_count: Math.max(0, (Number(p.comments_count) || 0) - 1),
        };
      }
      return p;
    }));

    if (selectedPost?.id === targetPostId) {
      setSelectedPost((prev: any) => {
        if (prev) {
          return {
            ...prev,
            comments_count: Math.max(0, (Number(prev.comments_count) || 0) - 1),
          };
        }
        return prev;
      });
    }

    setSelectedCommentPost((prev: any) => {
      if (prev?.id === targetPostId) {
        return {
          ...prev,
          comments_count: Math.max(0, (Number(prev.comments_count) || 0) - 1),
        };
      }
      return prev;
    });

    try {
      const response = await deletePostComment(String(targetPostId), commentId);
      const updatedPostFromServer = response.data?.post;

      if (updatedPostFromServer) {
        setPosts(prev => prev.map(p => {
          if (p.id === targetPostId) {
            return {
              ...p,
              ...updatedPostFromServer,
            };
          }
          return p;
        }));

        if (selectedPost?.id === targetPostId) {
          setSelectedPost((prev: any) => prev ? { ...prev, ...updatedPostFromServer } : prev);
        }

        setSelectedCommentPost((prev: any) => {
          if (prev?.id === targetPostId) {
            return {
              ...prev,
              ...updatedPostFromServer,
            };
          }
          return prev;
        });
      }
    } catch (error: any) {
      console.warn('Failed to delete comment:', error);
      setPostComments(originalComments);
      setSelectedCommentPost(originalPost);
      setPosts(prev => prev.map(p => p.id === targetPostId ? originalPost : p));
      if (selectedPost?.id === targetPostId) setSelectedPost(originalPost);
      const detail = error.response?.data?.detail || error.message;
      Alert.alert('Error', detail || 'Could not delete comment. Please try again.');
    }
  };

  const handleSharePost = useCallback((post: any) => {
    setSelectedSharePost(post);
    setShareModalVisible(true);
  }, []);

  const handleRepost = useCallback(async (post: any) => {
    const postId = post?.id;
    if (!postId) return;

    try {
      const response = await repostPost(postId);
      showToast('Reposted to your feed');
      loadPosts(true); // Refresh grid
    } catch (error) {
      console.warn('Failed to repost:', error);
      Alert.alert('Error', 'Could not repost.');
    }
  }, [loadPosts, showToast]);

  const handleShareExternal = async (post: any) => {
    const appLink = post?.id ? `https://brahmand.app/post/${post.id}` : 'https://brahmand.app/';
    const mediaUrl = post?.media_url || '';
    const caption = post?.caption ? `\nCaption: ${post.caption}` : '';
    const message = `Check this post on Brahmand!${caption}\n\n${appLink}`;

    try {
      if (FileSystemModule?.cacheDirectory && FileSystemModule?.downloadAsync && mediaUrl) {
        const inferredExt = post?.media_type === 'video' ? 'mp4' : 'jpg';
        const localPath = `${FileSystemModule.cacheDirectory}share-${Date.now()}.${inferredExt}`;
        const downloadRes = await FileSystemModule.downloadAsync(mediaUrl, localPath);
        if (downloadRes?.uri) {
          await Share.share({ message, url: downloadRes.uri, title: 'Share via Brahmand' });
          return;
        }
      }
      await Share.share({ message: `${message}\n${mediaUrl}`, url: appLink, title: 'Share via Brahmand' });
    } catch (error: any) {
      const msg = String(error?.message || error || '').toLowerCase();
      if (msg.includes('cancel') || msg.includes('dismiss') || msg.includes('aborted')) return;
      console.warn('Failed to open share sheet:', error);
    }
  };

  const renderPost = ({ item }: { item: any }) => {
    const rawUrl = item.media_url || item.mediaUrl || item.image_url || item.image || '';
    const isVideo =
      isVideoUrl(rawUrl) ||
      !!rawUrl.match(/\.(mp4|mov|m4v|webm|m3u8|avi|mkv|flv|wmv)(\?|$)/i) ||
      item.media_type === 'video' ||
      item.is_video ||
      item.isVideo;
    const thumbCandidate = item.thumbnail_url || item.thumbnailUrl || item.image_url || item.image || '';
    const displayUrl = (thumbCandidate && !isVideoUrl(thumbCandidate))
      ? thumbCandidate
      : (isVideo ? '' : (isVideoUrl(rawUrl) ? '' : rawUrl));
    const isGallery = !isVideo && (item.media_count > 1 || item.is_carousel || item.carousel);

    return (
      <Pressable
        style={({ pressed }) => [styles.gridItem, pressed && styles.gridItemPressed]}
        onPress={() => openPostModal(item)}
      >
        {displayUrl && !isVideoUrl(displayUrl) ? (
          <Image
            source={{ uri: displayUrl }}
            style={styles.gridImage}
          />
        ) : (
          <View style={styles.gridPlaceholder}>
            <Ionicons name={isVideo ? 'videocam' : 'image-outline'} size={24} color={COLORS.textLight} />
          </View>
        )}

        <View style={styles.mediaTypeBadge}>
          <Ionicons
            name={isVideo ? 'videocam' : isGallery ? 'images' : 'image'}
            size={14}
            color="#FFF"
          />
        </View>

        {/* View and Like Count Overlay */}
        <View style={{
          position: 'absolute',
          top: 0,
          left: 0,
          right: 0,
          bottom: 0,
          backgroundColor: 'rgba(0,0,0,0.1)',
          justifyContent: 'flex-end',
          padding: 6,
        }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}>
            <View style={{
              flexDirection: 'row',
              alignItems: 'center',
              backgroundColor: 'rgba(0,0,0,0.5)',
              paddingHorizontal: 6,
              paddingVertical: 2,
              borderRadius: 4,
              alignSelf: 'flex-start',
              gap: 4,
            }}>
              <Ionicons name="play" size={10} color="#FFF" />
              <Text style={{ color: '#FFF', fontSize: 10, fontWeight: 'bold' }}>
                {item.views_count || 0}
              </Text>
            </View>
            <View style={{
              flexDirection: 'row',
              alignItems: 'center',
              backgroundColor: 'rgba(0,0,0,0.5)',
              paddingHorizontal: 6,
              paddingVertical: 2,
              borderRadius: 4,
              alignSelf: 'flex-start',
              gap: 4,
            }}>
              <Ionicons name="heart" size={10} color="#FFF" />
              <Text style={{ color: '#FFF', fontSize: 10, fontWeight: 'bold' }}>
                {(() => {
                  const likes = item.likes_count ?? item.likesCount ?? 0;
                  return likes >= 1000 ? `${(likes / 1000).toFixed(1)}K` : likes;
                })()}
              </Text>
            </View>
          </View>
        </View>
      </Pressable>
    );
  };

  const formatStat = (value: number) => {
    if (value >= 1000000) return `${(value / 1000000).toFixed(1).replace(/\.0$/, '')}M`;
    if (value >= 1000) return `${(value / 1000).toFixed(1).replace(/\.0$/, '')}K`;
    return String(value);
  };

  const followersCount =
    profile?.followers_count ?? (Array.isArray(profile?.followers) ? profile.followers.length : 0);
  const followingCount =
    profile?.following_count ?? (Array.isArray(profile?.following) ? profile.following.length : 0);
  const locationLabel = (() => {
    const loc = profile?.home_location || user?.home_location;
    if (!loc) return null;
    const city = loc.city || '';
    const state = loc.state || '';
    return [city, state].filter(Boolean).join(', ');
  })();

  const renderStatCell = (
    icon: string,
    value: number,
    label: string,
    onPress?: () => void
  ) => {
    const content = (
      <>
        <Ionicons name={icon as any} size={22} color="rgba(255,255,255,0.85)" />
        <Text style={styles.glassStatValue}>{formatStat(value)}</Text>
        <Text style={styles.glassStatLabel}>{label}</Text>
      </>
    );
    if (onPress) {
      return (
        <TouchableOpacity style={styles.glassStatCell} activeOpacity={0.8} onPress={onPress}>
          {content}
        </TouchableOpacity>
      );
    }
    return <View style={styles.glassStatCell}>{content}</View>;
  };

  const renderHeader = () => {
    const coverUri = profile?.cover_photo || user?.cover_photo || DEFAULT_COVER;
    const navSpacerHeight = insets.top + NAV_BAR_HEIGHT;

    const displayName = profile?.name || user?.name || (user?.phone ? `Yatri ${user.phone.slice(-4)}` : 'Sanatan Yatri');
    const bioText = profile?.bio || user?.bio || 'Har Har Mahadev 🕉️';
    const locationVal = locationLabel || 'Mumbai, Maharashtra';

    const followersVal = Platform.OS === 'android' ? followersCount : (followersCount || 0);
    const followingVal = Platform.OS === 'android' ? followingCount : (followingCount || 0);
    const postsVal = Platform.OS === 'android' ? postsCount : (postsCount || 0);

    return (
      <View style={styles.headerContent}>
        <ImageBackground
          source={{ uri: coverUri }}
          style={styles.heroBackdrop}
          imageStyle={styles.heroBackdropImage}
        >
          <LinearGradient
            colors={[
              'rgba(0,0,0,0.3)',
              'rgba(0,0,0,0.1)',
              'rgba(0,0,0,0.5)',
              '#000000',
            ]}
            locations={[0, 0.25, 0.7, 1]}
            style={styles.heroBackdropGradient}
          />

          <Pressable
            style={styles.heroBackdropTap}
            onPress={() => showImageSourcePicker('cover_photo')}
          />

          <View style={{ height: navSpacerHeight + 20 }} />

          <View style={styles.heroProfileBlock}>
            <Pressable style={styles.avatarWrap} onPress={showAvatarOptions}>
              <View style={styles.avatarRing}>
                <Avatar
                  name={displayName}
                  photo={profile?.photo || user?.photo}
                  size={AVATAR_SIZE}
                />
              </View>
              <View style={styles.onlineDot} />
            </Pressable>

            <View style={styles.heroNameRow}>
              <Text style={styles.heroDisplayName}>{displayName}</Text>
              <Ionicons name="checkmark-circle" size={18} color="#FFF" style={{ marginLeft: 6 }} />
            </View>

            <TouchableOpacity activeOpacity={0.85} onPress={openBioEditor}>
              <Text style={styles.heroBioText}>{bioText}</Text>
            </TouchableOpacity>

            <TouchableOpacity style={styles.heroLocationRow} activeOpacity={0.85} onPress={openLocationEditor}>
              <Ionicons name="location-sharp" size={14} color="rgba(255,255,255,0.7)" style={{ marginRight: 4 }} />
              <Text style={styles.heroLocationText}>{locationVal}</Text>
            </TouchableOpacity>
          </View>
        </ImageBackground>

        {/* Stats card and buttons on solid black background */}
        <View style={styles.heroActionsBelow}>
          <View style={styles.glassStatsCard}>
            <View style={styles.glassStatsOverlay}>
              {renderStatCell('trending-up', followersVal, t('followers'), () =>
                router.push({ pathname: '/follow-connections', params: { tab: 'followers' } })
              )}
              <View style={styles.glassStatDivider} />
              {renderStatCell('people', followingVal, t('following'), () =>
                router.push({ pathname: '/follow-connections', params: { tab: 'following' } })
              )}
              <View style={styles.glassStatDivider} />
              {renderStatCell('share-outline', postsVal, t('postCount'))}
            </View>
          </View>

          <View style={styles.actionButtonsRow}>
            <Pressable
              style={({ pressed }) => [
                styles.addPostButton,
                Platform.OS === 'ios' && pressed && styles.actionPressed
              ]}
              android_ripple={{
                color: 'rgba(255, 255, 255, 0.25)',
                borderless: false,
                foreground: true,
              }}
              pressRetentionOffset={{ top: 10, left: 10, right: 10, bottom: 10 }}
              onPress={() => setShowUploadModal(true)}
            >
              <Ionicons name="add" size={20} color="#FFF" />
              <Text style={styles.addPostButtonText} numberOfLines={1}>{t('addPost')}</Text>
            </Pressable>

            <Pressable
              style={({ pressed }) => [
                styles.jaapJourneyCard,
                Platform.OS === 'ios' && pressed && styles.actionPressed
              ]}
              android_ripple={{ color: 'rgba(255, 255, 255, 0.25)' }}
              onPress={() => {
                try {
                  navigation.navigate('jaap', { tab: 'jaap', section: 'jaap' });
                } catch {
                  router.navigate({ pathname: '/(tabs)/jaap', params: { tab: 'jaap', section: 'jaap' } } as any);
                }
              }}
              accessibilityRole="button"
              accessibilityLabel={language === 'hi' ? 'आपकी जाप यात्रा' : 'Your Jaap Journey'}
            >
              <Image
                source={require('../../assets/images/tab-bar/temple.webp')}
                style={styles.jaapJourneyIcon}
                resizeMode="contain"
              />
              <Text style={styles.jaapJourneyText} numberOfLines={1}>
                {language === 'hi' ? 'जाप यात्रा' : 'Jaap Journey'}
              </Text>
            </Pressable>

            <Pressable
              style={({ pressed }) => [
                styles.shareProfileButton,
                Platform.OS === 'ios' && pressed && styles.actionPressed
              ]}
              android_ripple={{
                color: 'rgba(255, 255, 255, 0.25)',
                borderless: false,
                foreground: true,
              }}
              pressRetentionOffset={{ top: 10, left: 10, right: 10, bottom: 10 }}
              onPress={handleShareProfile}
            >
              <Ionicons name="arrow-redo-outline" size={20} color="#FFF" />
            </Pressable>
          </View>
        </View>
      </View>
    );
  };

  return (
    <View style={{ flex: 1, backgroundColor: '#000000' }}>
      <View style={styles.container}>
        <TopStatusScrim colors={['rgba(255, 255, 255, 0.85)', 'rgba(255, 255, 255, 0)']} barStyle="dark-content" />





        {/* Settings Menu Modal */}
        <Modal
          visible={showSettingsModal}
          animationType="fade"
          transparent
          statusBarTranslucent={true}
          onRequestClose={() => closeSettingsModal()}
        >
          <View style={styles.settingsModalContainer}>
            <Animated.View style={[styles.settingsBackdrop, settingsBackdropStyle]}>
              <Pressable
                style={StyleSheet.absoluteFill}
                onPress={() => closeSettingsModal()}
              />
            </Animated.View>
            <Animated.View
              style={[
                styles.settingsSheet,
                settingsSheetStyle,
              ]}
            >
              <View style={styles.settingsHeader}>
                <Text style={styles.settingsTitle}>{t('settingsTitle')}</Text>
                <Pressable
                  style={({ pressed }) => [
                    styles.settingsClose,
                    Platform.OS === 'ios' && pressed && { backgroundColor: 'rgba(0, 0, 0, 0.08)' }
                  ]}
                  android_ripple={{
                    color: 'rgba(0, 0, 0, 0.15)',
                    borderless: true,
                    foreground: true,
                    radius: 20,
                  }}
                  hitSlop={{ top: 16, bottom: 16, left: 16, right: 16 }}
                  onPress={() => closeSettingsModal()}
                >
                  <Ionicons name="close" size={24} color="#000000" />
                </Pressable>
              </View>
              <Animated.ScrollView
                style={{ flex: 1 }}
                showsVerticalScrollIndicator={false}
                bounces={true}
                overScrollMode="always"
                scrollEventThrottle={16}
                onScroll={onSettingsScroll}
                contentContainerStyle={{ paddingBottom: Math.max(insets.bottom, 28) + 40 }}
              >
                {SETTINGS_SECTIONS.map((section: any) => (
                  <View key={section.id} style={styles.settingsSection}>
                    <Text style={styles.sectionLabel}>{section.title.toUpperCase()}</Text>
                    {section.items.map((item: SettingItem, index: number) => {
                      const isLogout = item.action === 'logout';
                      const iconColor = item.disabled ? '#A0A0A0' : (isLogout ? COLORS.error : '#000000');
                      const textColor = item.disabled ? '#A0A0A0' : (isLogout ? COLORS.error : '#000000');
                      const showChevron = item.id !== 'language' && !isLogout && !item.disabled;
                      const chevronColor = item.disabled ? '#A0A0A0' : '#000000';

                      return (
                        <View key={item.id}>
                          <Pressable
                            style={({ pressed }) => [
                              styles.settingsRow,
                              isLogout && {
                                justifyContent: 'center',
                                alignItems: 'center',
                                minHeight: 52,
                                marginVertical: 4,
                              },
                              Platform.OS === 'ios' && pressed && { backgroundColor: isLogout ? 'rgba(255, 0, 0, 0.06)' : 'rgba(0, 0, 0, 0.04)' },
                              item.disabled && item.id !== 'location' && styles.settingsRowDisabled,
                            ]}
                            android_ripple={{
                              color: isLogout ? 'rgba(255, 0, 0, 0.12)' : 'rgba(0, 0, 0, 0.08)',
                              borderless: false,
                              foreground: true,
                            }}
                            onPress={() => handleMenuPress(item)}
                            disabled={item.disabled && item.id !== 'location'}
                          >
                            <View
                              pointerEvents="none"
                              style={[
                                styles.settingsIconCircle,
                                isLogout
                                  ? { backgroundColor: 'transparent', width: 'auto', height: 'auto', marginRight: 8 }
                                  : { backgroundColor: 'rgba(0, 0, 0, 0.04)' }
                              ]}
                            >
                              <Ionicons
                                name={item.icon as any}
                                size={isLogout ? 22 : 18}
                                color={iconColor}
                              />
                            </View>
                            <View pointerEvents="none" style={isLogout ? { flex: 0 } : styles.settingsLabelWrap}>
                              <Text style={[styles.settingsLabel, { color: textColor }, isLogout && { fontWeight: '700', fontSize: 16 }]}>
                                {item.label}
                              </Text>
                              {item.subLabel ? <Text style={styles.settingsSubLabel}>{item.subLabel}</Text> : null}
                            </View>
                            {!isLogout && (
                              <View pointerEvents="none" style={styles.settingsRowRight}>
                                {item.value ? <Text style={styles.settingsValue}>{item.value}</Text> : null}
                                {showChevron && (
                                  <Ionicons
                                    name="chevron-forward"
                                    size={18}
                                    color={chevronColor}
                                  />
                                )}
                              </View>
                            )}
                          </Pressable>
                          {index < section.items.length - 1 && (
                            <View
                              style={[
                                styles.settingsSeparator,
                                { marginLeft: 56, backgroundColor: '#EAEAEA' }
                              ]}
                            />
                          )}
                        </View>
                      );
                    })}
                  </View>
                ))}
              </Animated.ScrollView>
            </Animated.View>
          </View>
        </Modal>

        <View
          style={[styles.stickyNav, { paddingTop: insets.top + 8, height: insets.top + NAV_BAR_HEIGHT + 8 }]}
        >
          <Pressable
            style={({ pressed }) => [
              styles.navLeftGroup,
              pressed && { backgroundColor: 'rgba(255, 255, 255, 0.18)' }
            ]}
            android_ripple={{
              color: 'rgba(255, 255, 255, 0.25)',
              borderless: false,
            }}
            hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
            onPress={() => router.back()}
          >
            <Ionicons name="chevron-back" size={24} color="#FFF" />
            <Text style={styles.navUsername}>
              {(profile?.sl_id || user?.sl_id || profile?.name || user?.phone || 'yatri').toLowerCase()}
            </Text>
          </Pressable>
          <View style={styles.navRightGroup}>
            <TouchableOpacity
              activeOpacity={0.7}
              hitSlop={{ top: 14, bottom: 14, left: 14, right: 14 }}
              style={styles.navRightBtn}
              onPress={() => showImageSourcePicker('cover_photo')}
            >
              <Svg width={18} height={18} viewBox="0 0 16 17" fill="none">
                <Path d="M15.5625 4.12027L12.0589 0.617491C11.5691 0.127503 10.7747 0.127503 10.2848 0.617491L0.617688 10.2846C0.381388 10.5191 0.248944 10.8384 0.250006 11.1713V14.6749C0.250006 15.3676 0.811619 15.9292 1.50436 15.9292H14.675C15.1579 15.9287 15.4591 15.4058 15.2173 14.9879C15.1053 14.7944 14.8987 14.6751 14.675 14.6749H6.78204L15.5625 5.89439C16.0525 5.40452 16.0525 4.61015 15.5625 4.12027ZM5.00792 14.6749H1.50436V11.1713L8.40329 4.27236L11.9069 7.77592L5.00792 14.6749ZM12.7935 6.88925L9.29075 3.38569L11.1723 1.50416L14.6751 5.00772L12.7935 6.88925Z" fill="#FFF" stroke="#FFF" strokeWidth="0.5" />
              </Svg>
            </TouchableOpacity>
            <TouchableOpacity
              activeOpacity={0.7}
              hitSlop={{ top: 14, bottom: 14, left: 14, right: 14 }}
              style={styles.navRightBtn}
              onPress={openSettingsModal}
            >
              <View style={{ width: 22, height: 18, justifyContent: 'space-between', alignItems: 'center' }}>
                <View style={{ width: 20, height: 2.5, backgroundColor: '#FFF', borderRadius: 1.25 }} />
                <View style={{ width: 20, height: 2.5, backgroundColor: '#FFF', borderRadius: 1.25 }} />
                <View style={{ width: 20, height: 2.5, backgroundColor: '#FFF', borderRadius: 1.25 }} />
              </View>
            </TouchableOpacity>
          </View>
        </View>

        <Animated.FlatList
          style={{ flex: 1 }}
          contentContainerStyle={{ paddingBottom: 150 }}
          nestedScrollEnabled={true}
          alwaysBounceVertical={true}
          data={posts}
          renderItem={renderPost}
          keyExtractor={(item: any, index: number) => {
            if (!item || !item.id) {
              return `post-idx-${index}`;
            }
            return `post-${item.id}`;
          }}
          numColumns={3}
          onScroll={(event: any) => {
            scrollY.value = event.nativeEvent.contentOffset.y;
            onProfileScrollTabBar(event);
          }}
          scrollEventThrottle={16}
          ListHeaderComponent={
            <View style={{ width: '100%', overflow: 'visible', alignItems: 'center' }}>
              {Platform.OS === 'android' ? (
                <Animated.View
                  style={[
                    {
                      overflow: 'hidden',
                      alignItems: 'center',
                      justifyContent: 'center',
                      width: '100%',
                    },
                    androidRefreshStyle,
                  ]}
                >
                  <OmSpinner refreshing={refreshing} size={36} />
                </Animated.View>
              ) : (
                <View style={{ width: '100%', height: 48, marginTop: -48, alignItems: 'center', justifyContent: 'center' }}>
                  <OmSpinner refreshing={refreshing} size={36} />
                </View>
              )}
              <View style={{ width: '100%' }}>
                {renderHeader()}
              </View>
            </View>
          }
          ListFooterComponent={
            postsLoading ? (
              <View style={styles.footerLoader}>
                <OmSpinner size="small" color={COLORS.textLight} />
              </View>
            ) : !hasMore && posts.length > 0 ? (
              <View style={styles.endOfFeed}>
                <Text style={styles.endOfFeedText}>
                  {t('language') === 'hi' ? 'आप अंत तक पहुँच चुके हैं' : "you have reached end"}
                </Text>
              </View>
            ) : null
          }
          ListEmptyComponent={
            !loading && !postsLoading ? (
              <View style={styles.emptyContainer}>
                <View style={styles.emptyIconCircle}>
                  <Ionicons name="camera-outline" size={40} color="#FFFFFF" />
                </View>
                <Text style={[styles.emptyTitle, { color: '#FFFFFF' }]}>
                  {t('language') === 'hi' ? 'कोई पोस्ट नहीं मिली' : 'No posts found'}
                </Text>
                <Text style={[styles.emptySubTitle, { color: 'rgba(255,255,255,0.7)', marginTop: 8 }]}>
                  {t('language') === 'hi' ? 'अपनी सामग्री देखने के लिए कृपया अपलोड करें।' : 'Please upload to see your content.'}
                </Text>
              </View>
            ) : null
          }
          onEndReached={() => {
            if (hasMore && !postsLoading) {
              loadPosts();
            }
          }}
          onEndReachedThreshold={0.8}
          refreshControl={
            <OmRefreshControl refreshing={refreshing} onRefresh={onRefresh} />
          }
          showsVerticalScrollIndicator={false}
        />



        {/* Avatar Modal */}
        <Modal visible={avatarModalVisible} transparent animationType="fade">
          <TouchableOpacity
            style={styles.modalOverlay}
            activeOpacity={1}
            onPress={() => setAvatarModalVisible(false)}
          >
            <Image
              source={{
                uri:
                  profile?.photo &&
                    profile.photo !== 'nan' &&
                    profile.photo !== 'NaN' &&
                    profile.photo !== 'None' &&
                    profile.photo !== ''
                    ? profile.photo
                    : user?.photo &&
                      user.photo !== 'nan' &&
                      user.photo !== 'NaN' &&
                      user.photo !== 'None' &&
                      user.photo !== ''
                      ? user.photo
                      : '',
              }}
              style={styles.fullImage}
              resizeMode="contain"
            />
          </TouchableOpacity>
        </Modal>

        {/* Post Detail Modal */}
        <Modal
          visible={postModalVisible}
          animationType="slide"
          presentationStyle="fullScreen"
          onRequestClose={() => {
            setPostModalVisible(false);
            showTabBar?.();
          }}
        >
          <View style={styles.postDetailContainer}>
            <View style={[styles.postDetailHeader, { paddingTop: insets.top, height: 50 + insets.top }]}>
              <TouchableOpacity onPress={() => { setPostModalVisible(false); showTabBar?.(); }} style={styles.backButton}>
                <Ionicons name="arrow-back" size={24} color="#FFFFFF" />
              </TouchableOpacity>
              <Text style={styles.postDetailTitle}>
                {t('language') === 'hi' ? 'पोस्ट' : 'Posts'}
              </Text>
            </View>
            {posts.length > 0 ? (
              <SafeFlashList
                ref={postListRef}
                data={posts}
                initialScrollIndex={Math.max(0, posts.findIndex((p: any) => p && p.id === selectedPost?.id))}
                contentContainerStyle={{
                  paddingBottom: Platform.OS === 'android' ? Math.max(insets.bottom, 24) + 120 : Math.max(insets.bottom, 40) + 60
                }}
                renderItem={({ item, index }: { item: any, index: number }) => {
                  const postKey = item && item.id ? `profile-detail-${item.id}` : `profile-detail-idx-${index}`;
                  return (
                    <View
                      onLayout={(event) => {
                        const y = event.nativeEvent.layout.y;
                        const h = event.nativeEvent.layout.height;
                        postOffsetsRef.current[postKey] = y;
                        postHeightsRef.current[postKey] = h;
                      }}
                    >
                      <PostFeedCard
                        post={item}
                        onLike={handleLikePost}
                        onComment={handleOpenComment}
                        onShare={handleSharePost}
                        onRepost={handleRepost}
                        isActive={activePostKey === postKey}
                        onUserPress={() => setPostModalVisible(false)}
                        postMenuType="delete"
                        onEdit={handleEditPost}
                        onPostMenuPress={confirmDeletePost}
                        theme="dark"
                        isBlackBackground={true}
                        isEditing={editingPostId === item.id}
                        editedCaption={editedCaption}
                        onChangeEditedCaption={setEditedCaption}
                        onCancelEdit={cancelEdit}
                        onSaveEdit={savePostEdit}
                        isSavingEdit={savingEdit}
                      />
                    </View>
                  );
                }}
                keyExtractor={(item: any, index: number) => {
                  if (!item || !item.id) {
                    return `profile-detail-idx-${index}`;
                  }
                  return `profile-detail-${item.id}`;
                }}
                onScroll={(event: any) => {
                  const y = event.nativeEvent.contentOffset.y;
                  let closestKey: string | null = null;
                  let maxVisible = 0;
                  const screenH = Dimensions.get('window').height;
                  for (const key of Object.keys(postOffsetsRef.current)) {
                    const offset = postOffsetsRef.current[key];
                    const height = postHeightsRef.current[key];
                    if (typeof offset === 'number' && typeof height === 'number') {
                      const visibleTop = Math.max(0, offset - y);
                      const visibleBottom = Math.min(screenH, offset + height - y);
                      const visibleAmount = Math.max(0, visibleBottom - visibleTop);
                      if (visibleAmount > maxVisible) {
                        maxVisible = visibleAmount;
                        closestKey = key;
                      }
                    }
                  }
                  setActivePostKey(prev => closestKey ?? prev);
                }}
                scrollEventThrottle={16}
                onLayout={() => {
                  if (selectedPost && posts.length > 0 && !hasScrolledToPost.current) {
                    const idx = posts.findIndex(p => p.id === selectedPost.id);
                    if (idx >= 0) {
                      setTimeout(() => {
                        postListRef.current?.scrollToIndex({ index: idx, animated: false, viewPosition: 0 });
                        hasScrolledToPost.current = true;
                        setActivePostKey(String(selectedPost.id || selectedPost.media_url || 0));
                      }, 200);
                    }
                  }
                }}
              />
            ) : (
              <View style={{ flex: 1, justifyContent: 'center', alignItems: 'center' }}>
                <OmSpinner size="large" color={COLORS.primary} />
              </View>
            )}

            {/* Comment Modal nested inside Post Detail Modal */}
            <Modal
              visible={commentModalVisible}
              transparent
              animationType="slide"
              onRequestClose={() => {
                setCommentModalVisible(false);
                setReplyingToComment(null);
              }}
            >
              <KeyboardAvoidingView
                behavior={Platform.OS === 'ios' ? 'padding' : undefined}
                style={styles.sheetOverlay}
                keyboardVerticalOffset={Platform.OS === 'ios' ? 0 : 0}
              >
                <TouchableOpacity
                  style={styles.sheetDismiss}
                  activeOpacity={1}
                  onPress={() => {
                    setCommentModalVisible(false);
                    setReplyingToComment(null);
                  }}
                />
                <View style={[styles.sheetContent, { paddingBottom: insets.bottom }]}>
                  <View style={styles.sheetHandle} />
                  <View style={styles.sheetHeader}>
                    <Text style={styles.sheetTitle}>
                      {t('language') === 'hi' ? 'टिप्पणियाँ' : 'Comments'} ({selectedCommentPost?.comments_count ?? postComments.length ?? 0})
                    </Text>
                    <TouchableOpacity onPress={() => { setCommentModalVisible(false); setReplyingToComment(null); }}>
                      <Ionicons name="close" size={24} color="#333" />
                    </TouchableOpacity>
                  </View>

                  {commentsLoading ? (
                    <OmSpinner size={36} color={COLORS.primary} style={{ marginTop: 40, alignSelf: 'center' }} />
                  ) : postComments.length === 0 ? (
                    <View style={styles.emptyComments}>
                      <Ionicons name="chatbubble-outline" size={48} color={COLORS.textLight} />
                      <Text style={styles.emptyCommentsText}>
                        {t('language') === 'hi' ? 'अभी तक कोई टिप्पणी नहीं। पहले बनें!' : 'No comments yet. Be the first!'}
                      </Text>
                    </View>
                  ) : (() => {
                    const parentComments = postComments.filter(c => !c.parent_id);
                    const repliesMap = postComments.reduce((acc, c) => {
                      if (c.parent_id) {
                        if (!acc[c.parent_id]) acc[c.parent_id] = [];
                        acc[c.parent_id].push(c);
                      }
                      return acc;
                    }, {} as Record<string, any[]>);

                    return (
                      <SafeFlashList
                        data={parentComments}
                        keyExtractor={(item: any, index: number) => item && item.id ? String(item.id) : `comment-idx-${index}`}
                        renderItem={({ item }: { item: any }) => {
                          const canDelete = item.user_id === user?.id || selectedCommentPost?.user_id === user?.id;
                          const replies = repliesMap[item.id] || [];
                          return (
                            <View style={{ marginBottom: 12, paddingHorizontal: 16 }}>
                              <View style={styles.commentItem}>
                                <Avatar name={item.username || 'User'} photo={item.user_photo} size={36} />
                                <View style={styles.commentContent}>
                                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                                    <Text style={styles.commentUser}>{item.username || 'User'}</Text>
                                    {canDelete && (
                                      <TouchableOpacity
                                        style={{ padding: 4, marginRight: -4 }}
                                        onPress={() => handleDeleteComment(item)}
                                      >
                                        <Ionicons name="trash-outline" size={16} color="#FF3B30" />
                                      </TouchableOpacity>
                                    )}
                                  </View>
                                  <MentionText style={styles.commentText} text={item.text || ''} />
                                  <View style={{ flexDirection: 'row', alignItems: 'center', marginTop: 4 }}>
                                    <TouchableOpacity
                                      onPress={() => {
                                        setReplyingToComment(item);
                                        setCommentText(`@${item.username || 'User'} `);
                                      }}
                                    >
                                      <Text style={{ fontSize: 12, color: COLORS.primary, fontWeight: '600' }}>
                                        {t('language') === 'hi' ? 'उत्तर दें' : 'Reply'}
                                      </Text>
                                    </TouchableOpacity>
                                  </View>
                                </View>
                              </View>

                              {/* Render replies */}
                              {replies.length > 0 && (
                                <View style={{
                                  marginLeft: 44,
                                  paddingLeft: 16,
                                  borderLeftWidth: 1.5,
                                  borderLeftColor: '#E6E1E8',
                                  marginTop: 8,
                                }}>
                                  {replies.map((reply: any) => {
                                    const canDeleteReply = reply.user_id === user?.id || selectedCommentPost?.user_id === user?.id;
                                    return (
                                      <View key={reply.id} style={[styles.commentItem, { position: 'relative', paddingLeft: 4, marginBottom: 10 }]}>
                                        {/* Horizontal connection branch */}
                                        <View style={{
                                          position: 'absolute',
                                          left: -16,
                                          top: 18,
                                          width: 12,
                                          height: 1.5,
                                          backgroundColor: '#E6E1E8',
                                        }} />

                                        <Avatar name={reply.username || 'User'} photo={reply.user_photo} size={28} />
                                        <View style={styles.commentContent}>
                                          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                                            <Text style={[styles.commentUser, { fontSize: 13 }]}>{reply.username || 'User'}</Text>
                                            {canDeleteReply && (
                                              <TouchableOpacity
                                                style={{ padding: 4, marginRight: -4 }}
                                                onPress={() => handleDeleteComment(reply)}
                                              >
                                                <Ionicons name="trash-outline" size={14} color="#FF3B30" />
                                              </TouchableOpacity>
                                            )}
                                          </View>
                                          <MentionText style={[styles.commentText, { fontSize: 13 }]} text={reply.text || ''} />
                                          <View style={{ flexDirection: 'row', alignItems: 'center', marginTop: 4 }}>
                                            <TouchableOpacity
                                              onPress={() => {
                                                setReplyingToComment(item);
                                                setCommentText(`@${reply.username} `);
                                              }}
                                            >
                                              <Text style={{ fontSize: 11, color: COLORS.primary, fontWeight: '600' }}>
                                                {t('language') === 'hi' ? 'उत्तर दें' : 'Reply'}
                                              </Text>
                                            </TouchableOpacity>
                                          </View>
                                        </View>
                                      </View>
                                    );
                                  })}
                                </View>
                              )}
                            </View>
                          );
                        }}
                        contentContainerStyle={{ paddingBottom: Math.max(insets.bottom, 40) }}
                      />
                    );
                  })()}

                  {replyingToComment && (
                    <View style={{
                      flexDirection: 'row',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      backgroundColor: COLORS.background,
                      paddingVertical: 8,
                      paddingHorizontal: 16,
                      borderTopWidth: 0.5,
                      borderTopColor: COLORS.divider,
                      width: '100%',
                    }}>
                      <Text style={{ fontSize: 13, color: COLORS.textSecondary }}>
                        {t('language') === 'hi' ? 'को उत्तर दे रहे हैं' : 'Replying to'} <Text style={{ fontWeight: 'bold', color: COLORS.primary }}>@{replyingToComment.username}</Text>
                      </Text>
                      <TouchableOpacity onPress={() => setReplyingToComment(null)}>
                        <Ionicons name="close-circle" size={18} color={COLORS.textLight} />
                      </TouchableOpacity>
                    </View>
                  )}

                  <View style={[styles.commentInputContainer, { paddingBottom: Platform.OS === 'android' ? (keyboardVisible ? 8 : Math.max(insets.bottom, 12)) : Math.max(insets.bottom, 12) }]}>
                    <Avatar name={user?.name || 'User'} photo={user?.photo} size={32} />
                    <MentionInput
                      value={commentText}
                      onChangeText={setCommentText}
                      placeholder={replyingToComment ? (t('language') === 'hi' ? `@${replyingToComment.username} को उत्तर दें...` : `Reply to @${replyingToComment.username}...`) : (t('language') === 'hi' ? 'एक टिप्पणी जोड़ें...' : 'Add a comment...')}
                      multiline
                      inputStyle={styles.commentInput}
                    />
                    <TouchableOpacity
                      onPress={handleSubmitComment}
                      disabled={!commentText.trim() || commentSubmitting}
                    >
                      <Text style={[
                        styles.commentPostButton,
                        (!commentText.trim() || commentSubmitting) && { opacity: 0.5 }
                      ]}>
                        {t('language') === 'hi' ? 'POST करें' : 'Post'}
                      </Text>
                    </TouchableOpacity>
                  </View>
                  {Platform.OS === 'android' && <View style={{ height: keyboardVisible ? keyboardHeight + insets.bottom + 8 : 0 }} />}
                </View>
              </KeyboardAvoidingView>
            </Modal>

            <DeleteConfirmationModal
              visible={deleteConfirmVisible}
              onClose={() => {
                setDeleteConfirmVisible(false);
                setPostToDelete(null);
              }}
              onConfirm={async () => {
                if (postToDelete) {
                  await handleDeletePost(postToDelete);
                  setPostToDelete(null);
                }
              }}
            />
          </View>
        </Modal>

        {/* Language Selection Modal */}
        <Modal visible={showLanguageModal} animationType="slide" transparent>
          <View style={styles.modalOverlay}>
            <TouchableOpacity
              style={{ flex: 1 }}
              activeOpacity={1}
              onPress={() => setShowLanguageModal(false)}
            />
            <View style={styles.langModalPillContent}>
              <View style={styles.langModalHeader}>
                <Text style={styles.langModalTitle}>{t('selectLanguage')}</Text>
                <TouchableOpacity onPress={() => setShowLanguageModal(false)} hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}>
                  <Ionicons name="close-circle" size={26} color="rgba(0,0,0,0.4)" />
                </TouchableOpacity>
              </View>

              <TouchableOpacity
                style={[styles.langItem, language === 'en' && styles.langItemSelected]}
                activeOpacity={0.7}
                onPress={async () => {
                  await setLanguage('en');
                  setShowLanguageModal(false);
                }}
              >
                <View style={styles.langItemLeft}>
                  <Ionicons name="language-outline" size={20} color={language === 'en' ? '#FF6F00' : 'rgba(0,0,0,0.5)'} />
                  <Text style={[styles.langItemText, language === 'en' && styles.langItemTextSelected]}>
                    {t('english')}
                  </Text>
                </View>
                {language === 'en' && (
                  <Ionicons name="checkmark-circle" size={22} color="#FF6F00" />
                )}
              </TouchableOpacity>

              <View style={styles.langItemDivider} />

              <TouchableOpacity
                style={[styles.langItem, language === 'hi' && styles.langItemSelected]}
                activeOpacity={0.7}
                onPress={async () => {
                  await setLanguage('hi');
                  setShowLanguageModal(false);
                }}
              >
                <View style={styles.langItemLeft}>
                  <Ionicons name="language-outline" size={20} color={language === 'hi' ? '#FF6F00' : 'rgba(0,0,0,0.5)'} />
                  <Text style={[styles.langItemText, language === 'hi' && styles.langItemTextSelected]}>
                    {t('hindi')}
                  </Text>
                </View>
                {language === 'hi' && (
                  <Ionicons name="checkmark-circle" size={22} color="#FF6F00" />
                )}
              </TouchableOpacity>
            </View>
          </View>
        </Modal>

        {/* Toast Notice */}
        {toastVisible && (
          <View style={styles.toastContainer}>
            <View style={styles.toastContent}>
              <Ionicons name="information-circle" size={20} color="#FFF" />
              <Text style={styles.toastText}>{toastMessage}</Text>
            </View>
          </View>
        )}



        <SharePostModal
          visible={shareModalVisible}
          onClose={() => setShareModalVisible(false)}
          post={selectedSharePost}
          onShareExternal={handleShareExternal}
        />

        <UploadPostModal
          visible={showUploadModal}
          onClose={() => setShowUploadModal(false)}
          onUploadStart={handleUploadStart}
          onUploadSuccess={() => {
            setOffset(0);
            loadPosts(true);
          }}
        />

        <Modal visible={showBioModal} transparent animationType="fade">
          <View style={styles.editFieldOverlay}>
            <View style={styles.editFieldCard}>
              <Text style={styles.editFieldTitle}>
                {t('language') === 'hi' ? 'बायो संपादित करें' : 'Edit bio'}
              </Text>
              <TextInput
                value={bioDraft}
                onChangeText={setBioDraft}
                style={styles.editFieldInput}
                placeholder={t('language') === 'hi' ? 'अपने बारे में कुछ लिखें...' : 'Write something about you...'}
                placeholderTextColor="#888"
                multiline
                maxLength={500}
              />
              <View style={styles.editFieldActions}>
                <TouchableOpacity onPress={() => setShowBioModal(false)}>
                  <Text style={styles.editFieldCancel}>{t('cancel')}</Text>
                </TouchableOpacity>
                <TouchableOpacity onPress={saveBio} disabled={savingProfileField}>
                  <Text style={styles.editFieldSave}>
                    {savingProfileField
                      ? (t('language') === 'hi' ? 'सहेज रहे हैं...' : 'Saving...')
                      : (t('language') === 'hi' ? 'सहेजें' : 'Save')}
                  </Text>
                </TouchableOpacity>
              </View>
            </View>
          </View>
        </Modal>

        <Modal visible={showLocationModal} transparent animationType="fade">
          <View style={styles.editFieldOverlay}>
            <View style={styles.editFieldCard}>
              <Text style={styles.editFieldTitle}>
                {t('language') === 'hi' ? 'स्थान संपादित करें' : 'Edit location'}
              </Text>
              <TextInput
                value={locationDraft}
                onChangeText={setLocationDraft}
                style={styles.editFieldInputSingle}
                placeholder="Mumbai, Maharashtra"
                placeholderTextColor="#888"
              />
              <View style={styles.editFieldActions}>
                <TouchableOpacity onPress={() => setShowLocationModal(false)}>
                  <Text style={styles.editFieldCancel}>{t('cancel')}</Text>
                </TouchableOpacity>
                <TouchableOpacity onPress={saveLocation} disabled={savingProfileField}>
                  <Text style={styles.editFieldSave}>
                    {savingProfileField
                      ? (t('language') === 'hi' ? 'सहेज रहे हैं...' : 'Saving...')
                      : (t('language') === 'hi' ? 'सहेजें' : 'Save')}
                  </Text>
                </TouchableOpacity>
              </View>
            </View>
          </View>
        </Modal>

      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#000000',
  },
  sheetOverlay: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.6)',
    justifyContent: 'flex-end',
  },
  sheetDismiss: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    bottom: 0,
  },
  sheetContent: {
    height: '70%',
    backgroundColor: '#FFF',
    borderTopLeftRadius: 30,
    borderTopRightRadius: 30,
    paddingTop: 12,
  },
  sheetHandle: {
    width: 40,
    height: 5,
    backgroundColor: '#DDD',
    borderRadius: 3,
    alignSelf: 'center',
    marginBottom: 10,
  },
  sheetHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: 20,
    paddingBottom: 15,
    borderBottomWidth: 1,
    borderBottomColor: '#EEE',
  },
  sheetTitle: {
    fontSize: 16,
    fontWeight: '800',
    color: '#000',
  },
  stickyNav: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    zIndex: 20,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 16,
    backgroundColor: 'transparent',
  },
  navLeftGroup: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 20,
    overflow: 'hidden',
  },
  navUsername: {
    fontSize: 18,
    color: '#FFF',
    fontWeight: '700',
    letterSpacing: -0.2,
  },
  navRightGroup: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 16,
    marginLeft: 'auto',
  },
  navRightBtn: {
    width: 40,
    height: 40,
    borderRadius: 20,
    justifyContent: 'center',
    alignItems: 'center',
    overflow: 'hidden',
  },
  headerContent: {
    overflow: 'hidden',
  },
  heroBackdrop: {
    width: '100%',
    overflow: 'hidden',
  },
  heroBackdropImage: {
    resizeMode: 'cover',
  },
  heroBackdropGradient: {
    ...StyleSheet.absoluteFill,
  },
  heroBackdropTap: {
    ...StyleSheet.absoluteFill,
    zIndex: 0,
  },
  heroBottomFade: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    height: 72,
  },
  heroActionsBelow: {
    paddingHorizontal: 16,
    paddingTop: 12,
    paddingBottom: 8,
    backgroundColor: '#000000',
  },
  coverEditBadge: {
    position: 'absolute',
    right: 14,
    zIndex: 3,
    width: 32,
    height: 32,
    borderRadius: 16,
    backgroundColor: 'rgba(0,0,0,0.45)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  heroProfileBlock: {
    paddingHorizontal: 16,
    alignItems: 'center',
    zIndex: 2,
  },
  avatarWrap: {
    position: 'relative',
    marginBottom: 10,
  },
  avatarRing: {
    borderWidth: 3,
    borderColor: '#FFFFFF',
    borderRadius: AVATAR_SIZE / 2 + 4,
    overflow: 'hidden',
    backgroundColor: 'rgba(0,0,0,0.25)',
  },
  onlineDot: {
    position: 'absolute',
    bottom: 4,
    right: 4,
    width: 16,
    height: 16,
    borderRadius: 8,
    backgroundColor: '#22C55E',
    borderWidth: 2.5,
    borderColor: '#000000',
  },
  heroNameRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 6,
  },
  heroDisplayName: {
    fontSize: 22,
    fontWeight: '800',
    color: '#FFFFFF',
    letterSpacing: -0.3,
  },
  heroBioText: {
    fontSize: 14,
    color: 'rgba(255,255,255,0.92)',
    textAlign: 'center',
    lineHeight: 20,
    marginBottom: 6,
  },
  heroLocationRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    marginBottom: 14,
  },
  heroLocationText: {
    fontSize: 13,
    color: 'rgba(255,255,255,0.88)',
    fontWeight: '500',
  },
  glassStatsCard: {
    width: '100%',
    borderRadius: 14,
    overflow: 'hidden',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.12)',
    backgroundColor: 'rgba(255,255,255,0.03)',
    marginBottom: 14,
  },
  glassStatsOverlay: {
    flexDirection: 'row',
    alignItems: 'stretch',
    paddingVertical: 14,
  },
  glassStatCell: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 4,
    paddingHorizontal: 4,
  },
  glassStatValue: {
    fontSize: 18,
    fontWeight: '800',
    color: '#FFFFFF',
    marginTop: 4,
  },
  glassStatLabel: {
    fontSize: 11,
    color: 'rgba(255,255,255,0.5)',
    fontWeight: '500',
  },
  glassStatDivider: {
    width: 1,
    backgroundColor: 'rgba(255,255,255,0.12)',
    marginVertical: 12,
  },
  jaapJourneyCard: {
    flex: 1,
    flexDirection: 'row',
    height: 48,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    paddingHorizontal: 8,
    borderRadius: 14,
    backgroundColor: 'rgba(255, 255, 255, 0.03)',
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.12)',
    overflow: 'hidden',
  },
  jaapJourneyIcon: {
    width: 20,
    height: 20,
    tintColor: '#FFFFFF',
  },
  jaapJourneyText: {
    fontSize: 14,
    fontWeight: '700',
    color: '#FFFFFF',
  },
  actionButtonsRow: {
    flexDirection: 'row',
    width: '100%',
    gap: 10,
    marginBottom: 8,
  },
  addPostButton: {
    flex: 1,
    flexDirection: 'row',
    height: 48,
    backgroundColor: 'rgba(255,255,255,0.03)',
    borderRadius: 14,
    justifyContent: 'center',
    alignItems: 'center',
    gap: 6,
    paddingHorizontal: 8,
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.12)',
    overflow: 'hidden',
  },
  addPostButtonText: {
    color: '#FFFFFF',
    fontWeight: '700',
    fontSize: 14,
  },
  shareProfileButton: {
    width: 48,
    height: 48,
    backgroundColor: 'rgba(255,255,255,0.03)',
    borderRadius: 14,
    justifyContent: 'center',
    alignItems: 'center',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.12)',
    overflow: 'hidden',
  },
  actionPressed: {
    opacity: 0.82,
    transform: [{ scale: 0.98 }],
  },
  gridItem: {
    width: COLUMN_WIDTH,
    height: COLUMN_WIDTH,
    margin: GRID_GAP / 2,
    borderRadius: 6,
    overflow: 'hidden',
    backgroundColor: '#141414',
  },
  gridItemPressed: {
    opacity: 0.88,
  },
  gridImage: {
    width: '100%',
    height: '100%',
    backgroundColor: '#1A1A1A',
  },
  gridImageLoader: {
    ...StyleSheet.absoluteFill,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#141414',
    zIndex: 1,
  },
  gridPlaceholder: {
    width: '100%',
    height: '100%',
    backgroundColor: '#1A1A1A',
    justifyContent: 'center',
    alignItems: 'center',
  },
  mediaTypeBadge: {
    position: 'absolute',
    top: 8,
    right: 8,
    backgroundColor: 'rgba(0,0,0,0.45)',
    borderRadius: 6,
    padding: 4,
  },
  editFieldOverlay: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.65)',
    justifyContent: 'center',
    padding: 24,
  },
  editFieldCard: {
    backgroundColor: 'rgba(255, 255, 255, 0.92)',
    borderRadius: 20,
    padding: 20,
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.6)',
    ...Platform.select({
      ios: {
        shadowColor: '#000',
        shadowOffset: { width: 0, height: 10 },
        shadowOpacity: 0.15,
        shadowRadius: 20,
      },
      android: {
        elevation: 8,
      },
    }),
  },
  editFieldTitle: {
    color: '#1A1A1A',
    fontSize: 17,
    fontWeight: '700',
    marginBottom: 12,
  },
  editFieldInput: {
    minHeight: 100,
    color: '#111827',
    fontSize: 15,
    backgroundColor: 'rgba(243, 244, 246, 0.85)',
    borderWidth: 1.5,
    borderColor: '#2563EB',
    borderRadius: 12,
    padding: 12,
    textAlignVertical: 'top',
  },
  editFieldInputSingle: {
    height: 46,
    color: '#111827',
    fontSize: 15,
    backgroundColor: 'rgba(243, 244, 246, 0.85)',
    borderWidth: 1.5,
    borderColor: '#2563EB',
    borderRadius: 12,
    paddingHorizontal: 12,
  },
  editFieldActions: {
    flexDirection: 'row',
    justifyContent: 'flex-end',
    gap: 20,
    marginTop: 16,
  },
  editFieldCancel: {
    color: '#6B7280',
    fontSize: 15,
    fontWeight: '600',
  },
  editFieldSave: {
    color: '#EA580C',
    fontSize: 15,
    fontWeight: '700',
  },
  footerLoader: {
    paddingVertical: 20,
    alignItems: 'center',
    justifyContent: 'center',
    width: '100%',
  },
  endOfFeed: {
    paddingVertical: 30,
    alignItems: 'center',
  },
  endOfFeedText: {
    color: COLORS.textLight,
    fontSize: 13,
  },
  emptyContainer: {
    paddingTop: 60,
    alignItems: 'center',
  },
  emptyIconCircle: {
    width: 80,
    height: 80,
    borderRadius: 40,
    borderWidth: 2,
    borderColor: '#FFFFFF',
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 16,
  },
  emptyTitle: {
    fontSize: 22,
    fontWeight: '800',
    color: '#FFF',
  },
  emptySubTitle: {
    fontSize: 14,
    color: 'rgba(255,255,255,0.7)',
    textAlign: 'center',
  },
  settingsModalContainer: {
    flex: 1,
    justifyContent: 'flex-end',
    backgroundColor: 'transparent',
  },
  settingsBackdrop: {
    ...StyleSheet.absoluteFill,
    backgroundColor: 'rgba(0,0,0,0.4)',
  },
  modalOverlay: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.5)',
    justifyContent: 'flex-end',
  },
  settingsSheet: {
    backgroundColor: '#FFFFFF',
    borderTopLeftRadius: 32,
    borderTopRightRadius: 32,
    height: '52%',
    paddingTop: 8,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: -12 },
    shadowOpacity: 0.25,
    shadowRadius: 34,
    elevation: 20,
  },
  settingsHeader: {
    alignItems: 'center',
    paddingBottom: 8,
    paddingTop: 12,
  },
  settingsTitle: {
    fontSize: 17,
    fontWeight: '700',
    color: '#000000',
  },
  settingsClose: {
    position: 'absolute',
    right: 16,
    top: 6,
    width: 36,
    height: 36,
    borderRadius: 18,
    alignItems: 'center',
    justifyContent: 'center',
  },
  settingsSection: {
    paddingTop: 10,
  },
  sectionLabel: {
    fontSize: 13,
    fontWeight: '900',
    color: '#555555',
    paddingHorizontal: 20,
    marginBottom: 10,
    letterSpacing: 0.9,
    textTransform: 'uppercase',
  },
  settingsRow: {
    flexDirection: 'row',
    alignItems: 'center',
    minHeight: 60,
    paddingHorizontal: 20,
  },
  settingsRowDisabled: {
    opacity: 0.5,
  },
  settingsSeparator: {
    height: 1,
    backgroundColor: 'rgba(0,0,0,0.05)',
  },
  settingsGroupCard: {
    backgroundColor: '#FFFFFF',
    borderRadius: 0,
    paddingVertical: 0,
    overflow: 'hidden',
    marginHorizontal: 0,
    marginBottom: 0,
  },
  settingsIconCircle: {
    width: 38,
    height: 38,
    borderRadius: 12,
    justifyContent: 'center',
    alignItems: 'center',
    marginRight: 14,
  },
  settingsLabelWrap: {
    flex: 1,
  },
  settingsLabel: {
    fontSize: 15,
    color: '#2C2C2E',
    fontWeight: '500',
    letterSpacing: -0.1,
  },
  settingsSubLabel: {
    fontSize: 12,
    color: '#999999',
    marginTop: 2,
  },
  settingsRowRight: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  settingsValue: {
    fontSize: 14,
    color: '#999999',
    maxWidth: 100,
    textAlign: 'right',
  },
  bottomSpacer: {
    height: 40,
  },
  fullImage: {
    width: '100%',
    height: '100%',
  },
  postDetailContainer: {
    flex: 1,
    backgroundColor: '#000',
  },
  postDetailHeader: {
    height: 50,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 16,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: '#333',
  },
  postDetailTitle: {
    fontSize: 16,
    fontWeight: 'bold',
    marginLeft: 20,
    color: '#FFFFFF',
  },
  backButton: {
    padding: 4,
  },
  editPostInline: {
    padding: SPACING.md,
    backgroundColor: '#1a1a1a',
    borderTopWidth: 1,
    borderTopColor: 'rgba(255,255,255,0.1)',
  },
  editCaptionInput: {
    minHeight: 100,
    maxHeight: 180,
    borderColor: 'rgba(255,255,255,0.2)',
    borderWidth: 1,
    borderRadius: 12,
    padding: SPACING.md,
    color: '#FFFFFF',
    textAlignVertical: 'top',
    fontSize: 14,
  },
  editPostActions: {
    flexDirection: 'row',
    justifyContent: 'flex-end',
    gap: 12,
    marginTop: SPACING.md,
  },
  cancelEditBtn: {
    paddingHorizontal: 20,
    paddingVertical: 10,
    borderRadius: 8,
    backgroundColor: 'rgba(255,255,255,0.1)',
  },
  cancelEditText: {
    color: '#FFFFFF',
    fontWeight: '600',
    fontSize: 14,
  },
  saveEditBtn: {
    paddingHorizontal: 20,
    paddingVertical: 10,
    borderRadius: 8,
    backgroundColor: COLORS.primary,
  },
  saveEditBtnText: {
    color: '#FFF',
    fontWeight: '700',
    fontSize: 14,
  },
  // Language Modal Pill Styles
  langModalPillContent: {
    backgroundColor: 'rgba(255, 255, 255, 0.95)',
    borderRadius: 24,
    padding: SPACING.lg,
    marginHorizontal: SPACING.md,
    marginBottom: SPACING.xl * 2,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.15,
    shadowRadius: 16,
    elevation: 8,
  },
  langModalHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: SPACING.md,
  },
  langModalTitle: {
    fontSize: 18,
    fontWeight: '700',
    color: '#1F2937',
  },
  langItem: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingVertical: SPACING.md,
    paddingHorizontal: SPACING.sm,
    borderRadius: 14,
  },
  langItemSelected: {
    backgroundColor: 'rgba(255, 141, 87, 0.12)',
  },
  langItemLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  langItemText: {
    fontSize: 16,
    color: '#374151',
    fontWeight: '500',
  },
  langItemTextSelected: {
    color: '#FF6F00',
    fontWeight: '700',
  },
  langItemDivider: {
    height: 1,
    backgroundColor: 'rgba(0, 0, 0, 0.05)',
    marginVertical: 4,
  },
  // CG Modal Styles
  cgModalContent: {
    backgroundColor: COLORS.background,
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    height: '80%',
    padding: SPACING.lg,
  },
  cgModalHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: SPACING.lg,
  },
  cgModalTitle: {
    fontSize: 20,
    fontWeight: '800',
    color: COLORS.text,
  },
  cgSearchContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#F3F4F6',
    borderRadius: 12,
    paddingHorizontal: SPACING.md,
    marginBottom: SPACING.md,
  },
  cgSearchInput: {
    flex: 1,
    height: 44,
    marginLeft: SPACING.sm,
    color: COLORS.text,
    fontSize: 16,
  },
  cgList: {
    flex: 1,
  },
  cgItem: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingVertical: SPACING.md,
    borderBottomWidth: 1,
    borderBottomColor: '#F3F4F6',
  },
  cgItemSelected: {
    backgroundColor: `${COLORS.primary}05`,
  },
  cgItemText: {
    fontSize: 16,
    color: COLORS.text,
  },
  cgItemTextSelected: {
    color: COLORS.primary,
    fontWeight: '700',
  },
  emptyText: {
    fontSize: 14,
  },
  limitReachedContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#FEF2F2',
    padding: 12,
    borderRadius: 12,
    marginBottom: 16,
    gap: 10,
    borderWidth: 1,
    borderColor: '#FEE2E2',
  },
  limitReachedText: {
    flex: 1,
    color: '#991B1B',
    fontSize: 13,
    fontWeight: '600',
  },
  toastContainer: {
    position: 'absolute',
    bottom: 50,
    left: 20,
    right: 20,
    alignItems: 'center',
    zIndex: 9999,
  },
  toastContent: {
    backgroundColor: 'rgba(0,0,0,0.8)',
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 20,
    paddingVertical: 10,
    borderRadius: 25,
    gap: 10,
  },
  toastText: {
    color: '#FFF',
    fontSize: 14,
    fontWeight: '600',
    marginLeft: 10,
  },
  commentModalContainer: {
    flex: 1,
    backgroundColor: COLORS.background,
  },
  commentHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 16,
    paddingVertical: 12,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: COLORS.border,
    backgroundColor: COLORS.background,
  },
  commentTitle: {
    fontSize: 18,
    fontWeight: 'bold',
    color: COLORS.text,
  },
  commentItem: {
    flexDirection: 'row',
    paddingVertical: 12,
    paddingHorizontal: 16,
  },
  commentContent: {
    flex: 1,
    marginLeft: 12,
  },
  commentUser: {
    fontSize: 14,
    fontWeight: 'bold',
    color: COLORS.text,
    marginBottom: 2,
  },
  commentText: {
    fontSize: 14,
    color: COLORS.text,
    lineHeight: 20,
  },
  commentInputContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    padding: 12,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: COLORS.border,
    backgroundColor: COLORS.background,
  },
  commentInput: {
    flex: 1,
    marginHorizontal: 12,
    paddingHorizontal: 12,
    paddingVertical: 8,
    backgroundColor: '#F3F4F6',
    borderRadius: 20,
    maxHeight: 100,
    color: COLORS.text,
  },
  commentPostButton: {
    color: COLORS.primary,
    fontWeight: 'bold',
    fontSize: 16,
    paddingHorizontal: 8,
  },
  emptyComments: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 60,
  },
  emptyCommentsText: {
    marginTop: 12,
    color: COLORS.textLight,
    fontSize: 14,
    textAlign: 'center',
    paddingHorizontal: 40,
  },
  uploadingStatusBar: {
    position: 'absolute',
    top: 10,
    left: 16,
    right: 16,
    backgroundColor: 'rgba(30, 30, 30, 0.95)',
    borderRadius: 12,
    padding: 12,
    zIndex: 9999,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 6 },
    shadowOpacity: 0.25,
    shadowRadius: 10,
    elevation: 24,
    borderWidth: 1,
    borderColor: 'rgba(255, 255, 255, 0.1)',
  },
  uploadingStatusContent: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  uploadingThumbnail: {
    width: 40,
    height: 40,
    borderRadius: 6,
    marginRight: 12,
    backgroundColor: '#333',
  },
  uploadingTextContainer: {
    flex: 1,
  },
  uploadingTitle: {
    color: '#FFF',
    fontSize: 13,
    fontWeight: '800',
    marginBottom: 8,
  },
  progressBarBg: {
    height: 3,
    backgroundColor: 'rgba(255,255,255,0.1)',
    borderRadius: 2,
    overflow: 'hidden',
  },
  progressBarFill: {
    height: '100%',
  },
  inlineDeletePopover: {
    position: 'absolute',
    right: 0,
    top: 20,
    backgroundColor: '#FFFFFF',
    borderRadius: 8,
    paddingVertical: 8,
    paddingHorizontal: 12,
    flexDirection: 'row',
    alignItems: 'center',
    borderWidth: 1,
    borderColor: '#E0E0E0',
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.15,
    shadowRadius: 4,
    elevation: 5,
    minWidth: 80,
    zIndex: 999,
  },
  inlineDeleteText: {
    color: '#FF3B30',
    fontSize: 13,
    fontWeight: '600',
    marginLeft: 6,
  },
});
