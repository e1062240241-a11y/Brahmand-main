import { formatDateIST, formatTimeIST } from '../../../src/utils/dateUtils';
import React, { useEffect, useState, useRef, useCallback, useMemo } from 'react';
import { View, Text, Image, StyleSheet, FlatList, TextInput, TouchableOpacity, Pressable, KeyboardAvoidingView, Platform, ActivityIndicator, Modal, Alert, Share, Keyboard, AppState, TouchableWithoutFeedback } from 'react-native';
import Reanimated, {
  useSharedValue,
  useAnimatedStyle,
  withTiming,
  withSpring,
  runOnJS,
} from 'react-native-reanimated';
import { LinearGradient } from 'expo-linear-gradient';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import { Ionicons, MaterialCommunityIcons } from '@expo/vector-icons';
import { MentionInput } from '../../../src/components/MentionInput';
import * as ExpoLinking from 'expo-linking';
import * as ImagePicker from 'expo-image-picker';
import type * as ImageManipulatorType from 'expo-image-manipulator';
import type * as ContactsType from 'expo-contacts';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { getCommunityMessages, sendCommunityMessage, getCircleMessages, sendCircleMessage, getVerificationStatus, getCommunity, getCircle, updateCircle, leaveCircle, removeCircleMember, getAllUsers, inviteToCircle, transferCircleAdmin, uploadChatMedia, uploadCompressedVideo } from '../../../src/services/api';
import { socketService } from '../../../src/services/socket';
import { useAuthStore } from '../../../src/store/authStore';
import { useChatStore } from '../../../src/store/chatStore';
import { Message } from '../../../src/types';
import { Avatar } from '../../../src/components/Avatar';
import { COLORS, SPACING, BORDER_RADIUS } from '../../../src/constants/theme';
import withObservables from '@nozbe/with-observables';
import { Q } from '@nozbe/watermelondb';
import { database } from '../../../src/database';
import { SafeVideoView, isPlayerValid, useSafeVideoPlayer } from '../../../src/components/SafeVideoView';
import { useTabBar } from '../../../src/contexts/TabBarContext';

let chatImageManipulator: typeof ImageManipulatorType | null = null;
const getChatImageManipulator = async () => {
  if (!chatImageManipulator) {
    chatImageManipulator = await import('expo-image-manipulator');
  }
  return chatImageManipulator;
};

let ExpoVideoModule: any = null;
try {
  ExpoVideoModule = require('expo-video');
} catch (error) {
  console.warn('expo-video unavailable:', error);
}

const ChatNativeVideoPlayer = React.memo(({
  uri,
  style,
  resizeMode,
  isLooping,
  isPlaying,
}: {
  uri: string;
  style: any;
  resizeMode: any;
  isLooping: boolean;
  isPlaying: boolean;
}) => {
  const player = useSafeVideoPlayer(uri, (p) => {
    if (p) {
      p.loop = isLooping;
    }
  });

  useEffect(() => {
    if (isPlayerValid(player) && isPlaying) {
      try {
        player.play();
      } catch (e) {
        console.warn('[ChatVideo] play failed:', e);
      }
    }
  }, [player, isPlaying]);

  // Clean up player on unmount to prevent audio leaks
  useEffect(() => {
    return () => {
      if (isPlayerValid(player)) {
        try {
          player.pause();
        } catch (e) { }
      }
    };
  }, [player]);

  const fallback = <View style={[style, { backgroundColor: '#1C1C1E' }]} />;

  if (!ExpoVideoModule?.VideoView || !isPlayerValid(player)) {
    return fallback;
  }

  return (
    <SafeVideoView
      key={uri}
      player={player}
      ExpoVideoModule={ExpoVideoModule}
      style={style}
      contentFit={resizeMode}
      allowsPictureInPicture={false}
      nativeControls={true}
      playsInline
      fallback={fallback}
    />
  );
});
ChatNativeVideoPlayer.displayName = 'ChatNativeVideoPlayer';

const ChatVideo = ({ uri, style, useNativeControls = false, resizeMode = 'contain', isLooping = false }: any) => {
  const [isPlaying, setIsPlaying] = useState(false);
  const videoRef = useRef<any>(null);
  const videoStyle = StyleSheet.flatten(style) as any || {};

  useEffect(() => {
    if (Platform.OS === 'web' && videoRef.current) {
      videoRef.current.loop = isLooping;
    }
  }, [isLooping]);

  if (Platform.OS === 'web') {
    return (
      <video
        ref={videoRef as any}
        src={uri}
        controls={useNativeControls}
        style={{ width: '100%', height: '100%', objectFit: resizeMode === 'contain' ? 'contain' : 'cover', ...videoStyle }}
      />
    );
  }

  if (isPlaying) {
    return (
      <ChatNativeVideoPlayer
        uri={uri}
        style={style}
        resizeMode={resizeMode}
        isLooping={isLooping}
        isPlaying={isPlaying}
      />
    );
  }

  return (
    <TouchableOpacity
      style={[style, { backgroundColor: '#1C1C1E', justifyContent: 'center', alignItems: 'center', position: 'relative' }]}
      onPress={() => setIsPlaying(true)}
    >
      <Ionicons name="play-circle" size={48} color="rgba(255,255,255,0.85)" />
    </TouchableOpacity>
  );
};

const getTimeAgo = (dateString?: string) => {
  if (!dateString) return 'Just now';
  try {
    // Ensure UTC interpretation if missing timezone suffix
    let ds = String(dateString);
    if (!ds.includes('Z') && !ds.includes('+')) {
      ds = ds.includes('T') ? `${ds}Z` : `${ds.replace(' ', 'T')}Z`;
    }

    const date = new Date(ds);
    if (isNaN(date.getTime())) return 'Just now';
    const now = new Date();
    const diffInSeconds = Math.floor((now.getTime() - date.getTime()) / 1000);
    if (diffInSeconds < 0) return 'Just now';
    if (diffInSeconds < 60) return 'Just now';
    if (diffInSeconds < 3600) return `${Math.floor(diffInSeconds / 60)}m ago`;
    if (diffInSeconds < 86400) return `${Math.floor(diffInSeconds / 3600)}h ago`;
    return `${Math.floor(diffInSeconds / 86400)}d ago`;
  } catch (e) {
    return 'Just now';
  }
};

type ChatMessageItemProps = {
  item: Message;
  index: number;
  userId?: string;
  renderMessageContent: (message: Message, isPressed?: boolean) => React.ReactNode;
  formatChatDate: (dateString: string) => string;
  formatTime: (dateString: string) => string;
  shouldShowDateSeparator: (index: number, currentDateString: string) => boolean;
};

const ChatMessageItem = React.memo(({
  item,
  index,
  userId,
  renderMessageContent,
  formatChatDate,
  formatTime,
  shouldShowDateSeparator,
}: ChatMessageItemProps) => {
  const isOwnMessage = item.sender_id === userId;

  return (
    <>
      {shouldShowDateSeparator(index, item.created_at) && (
        <View style={styles.dateSeparatorContainer}>
          <View style={styles.dateSeparator}>
            <Text style={styles.dateSeparatorText}>{formatChatDate(item.created_at)}</Text>
          </View>
        </View>
      )}
      <View style={[styles.messageContainer, isOwnMessage && styles.ownMessageContainer]}>
        {!isOwnMessage && (
          <Avatar name={item.sender_name} photo={item.sender_photo} size={36} />
        )}
        <Pressable
          style={({ pressed }) => [
            styles.messageBubble,
            isOwnMessage && styles.ownMessageBubble,
            pressed && styles.messageBubblePressed,
          ]}
        >
          {({ pressed }) => (
            <>
              {!isOwnMessage && (
                <View style={{ flexDirection: 'row', alignItems: 'center', marginBottom: 4, flexWrap: 'wrap' }}>
                  <Text style={styles.senderName}>
                    {item.sender_name}
                  </Text>
                  {(item as any).is_verified && (
                    <MaterialCommunityIcons name="check-decagram" size={14} color="#FF6B00" style={{ marginLeft: 2 }} />
                  )}
                </View>
              )}
              {renderMessageContent(item, pressed)}
              <Text style={[styles.timeText, isOwnMessage && styles.ownTimeText]}>
                {formatTime(item.created_at)}
              </Text>
            </>
          )}
        </Pressable>
      </View>
    </>
  );
}, (prevProps, nextProps) => {
  const prevItem = prevProps.item;
  const nextItem = nextProps.item;
  return (
    prevItem.id === nextItem.id &&
    prevItem.sender_id === nextItem.sender_id &&
    prevItem.created_at === nextItem.created_at &&
    prevItem.content === nextItem.content &&
    prevItem.text === nextItem.text &&
    prevItem.message_type === nextItem.message_type &&
    prevItem.sender_name === nextItem.sender_name &&
    prevItem.sender_photo === nextItem.sender_photo &&
    prevItem.status === nextItem.status &&
    prevProps.userId === nextProps.userId &&
    prevProps.index === nextProps.index
  );
});

let chatContacts: any = null;
const getChatContacts = async () => {
  if (!chatContacts) {
    try {
      const mod = await import('expo-contacts');
      chatContacts = mod?.default && typeof mod.default.requestPermissionsAsync === 'function' ? mod.default : mod;
    } catch (e) {
      try {
        chatContacts = require('expo-contacts');
      } catch (err) {
        console.warn('[Chat] expo-contacts module unavailable:', err);
        chatContacts = null;
      }
    }
  }
  return chatContacts;
};

const ChatScreen = ({
  observedMessages = [],
  type,
  id,
  subgroup,
  name: rawName
}: {
  observedMessages?: any[];
  type: string;
  id: string;
  subgroup?: string;
  name?: string;
}) => {
  const name = rawName ? decodeURIComponent(rawName) : '';
  const router = useRouter();
  const { user } = useAuthStore();
  const flatListRef = useRef<FlatList>(null);
  const insets = useSafeAreaInsets();
  const [keyboardVisible, setKeyboardVisible] = useState(false);

  useEffect(() => {
    const showSubscription = Keyboard.addListener('keyboardDidShow', () => {
      setKeyboardVisible(true);
    });
    const hideSubscription = Keyboard.addListener('keyboardDidHide', () => {
      setKeyboardVisible(false);
    });
    return () => {
      showSubscription.remove();
      hideSubscription.remove();
    };
  }, []);

  const roomKey = type === 'community' ? `community_${id}_${subgroup}` : `circle_${id}`;

  const messages = useMemo(() => {
    return observedMessages.map((msg: any) => ({
      id: msg.id,
      sender_id: msg.senderId || msg.sender_id,
      sender_name: msg.senderName || msg.sender_name,
      content: msg.content,
      text: msg.content,
      message_type: msg.messageType || msg.message_type,
      created_at: msg.createdAt || msg.created_at,
      updated_at: msg.updatedAt || msg.updated_at
    }));
  }, [observedMessages]);
  let hideTabBar: (() => void) | undefined;
  try {
    const tabBar = useTabBar();
    hideTabBar = tabBar.hideTabBar;
  } catch (_e) { }

  useEffect(() => {
    hideTabBar?.();
  }, [hideTabBar]);

  const [newMessage, setNewMessage] = useState('');
  const [loading, setLoading] = useState(() => {
    const cachedData = useChatStore.getState().caches[roomKey];
    return !cachedData;
  });
  const [messageOffset, setMessageOffset] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [hasMore, setHasMore] = useState(true);
  const [sending, setSending] = useState(false);
  const [uploadingMedia, setUploadingMedia] = useState(false);
  const [selectedMedia, setSelectedMedia] = useState<{
    uri: string;
    name: string;
    type: string;
    mediaType: 'image' | 'video';
  } | null>(null);
  const [fullScreenMedia, setFullScreenMedia] = useState<{ uri: string; type: 'image' | 'video' } | null>(null);
  const [isVerified, setIsVerified] = useState(false);
  const [circleInfo, setCircleInfo] = useState<any>(() => {
    const cachedData = useChatStore.getState().caches[roomKey];
    return cachedData?.circleInfo || null;
  });
  const [showCircleOptions, setShowCircleOptions] = useState(false);
  const [showGroupInfo, setShowGroupInfo] = useState(false);
  const [showGroupSettings, setShowGroupSettings] = useState(false);
  const [showMembersPanel, setShowMembersPanel] = useState(false);
  const [showAttachmentOptions, setShowAttachmentOptions] = useState(false);
  const [showContactModal, setShowContactModal] = useState(false);
  const [showContactPicker, setShowContactPicker] = useState(false);
  const [contactShareName, setContactShareName] = useState('');
  const [contactSharePhone, setContactSharePhone] = useState('');
  const [phoneContacts, setPhoneContacts] = useState<ContactsType.Contact[]>([]);
  const [loadingContacts, setLoadingContacts] = useState(false);
  const [sharingContact, setSharingContact] = useState(false);
  const attachmentAnim = useSharedValue(0);

  const attachmentAnimatedStyle = useAnimatedStyle(() => {
    return {
      opacity: attachmentAnim.value,
      transform: [
        {
          translateY: (1 - attachmentAnim.value) * 300,
        },
      ],
    };
  });
  const [communityInfo, setCommunityInfo] = useState<any>(() => {
    const cachedData = useChatStore.getState().caches[roomKey];
    return cachedData?.communityInfo || null;
  });
  const [showAddUsers, setShowAddUsers] = useState(false);
  const [availableUsers, setAvailableUsers] = useState<any[]>([]);
  const [loadingAvailableUsers, setLoadingAvailableUsers] = useState(false);
  const [addingMemberId, setAddingMemberId] = useState<string | null>(null);
  const [promotingMemberId, setPromotingMemberId] = useState<string | null>(null);
  const [editingName, setEditingName] = useState(false);
  const [editingDescription, setEditingDescription] = useState(false);
  const [editedGroupName, setEditedGroupName] = useState('');
  const [editedGroupDescription, setEditedGroupDescription] = useState('');
  const [savingGroupInfo, setSavingGroupInfo] = useState(false);
  const [removingMemberId, setRemovingMemberId] = useState<string | null>(null);
  const [clearedAtMs, setClearedAtMs] = useState<number>(0);
  const [leavingGroup, setLeavingGroup] = useState(false);
  const [updatingGroupPhoto, setUpdatingGroupPhoto] = useState(false);

  const clearChatStorageKey = type === 'circle' && id ? `circle_chat_cleared_at_${id}` : '';
  const circleAdminIds: string[] = Array.isArray(circleInfo?.admin_ids) && circleInfo?.admin_ids.length
    ? circleInfo.admin_ids
    : (circleInfo?.admin_id ? [circleInfo.admin_id] : []);
  const circleMembersLabel = circleInfo?.members?.map((member: any) => member?.name).filter(Boolean).join(', ');
  const isCircleAdmin = !!user?.id && circleAdminIds.includes(user.id);

  const applyClientClearFilter = useCallback((incoming: Message[]) => {
    if (type !== 'circle' || !clearedAtMs) return incoming;
    return incoming.filter((message) => {
      const ts = new Date(message.created_at).getTime();
      return Number.isFinite(ts) && ts > clearedAtMs;
    });
  }, [type, clearedAtMs]);

  const addRealtimeMessage = useCallback(async (message: any) => {
    if (!message) return;
    if (type === 'circle' && message.circle_id !== id) return;
    if (type === 'community' && (message.community_id !== id || message.subgroup_type !== subgroup)) return;

    const msgId = message.id || message._id || String(message._id ?? Date.now());
    const filterId = type === 'community' ? `community_${id}_${subgroup}` : id;

    if (Platform.OS !== 'web') {
      try {
        await database.write(async () => {
          const tableName = type === 'community' ? 'community_messages' : 'chats';
          const collection = database.get(tableName);

          await collection.create((record: any) => {
            record._raw.id = msgId;
            if (type === 'community') {
              record.community_id = filterId;
            } else {
              record.chatId = filterId;
            }
            record.senderId = message.sender_id || '';
            record.senderName = message.sender_name || message.sender || 'Unknown';
            record.content = message.content || message.text || '';
            record.messageType = message.message_type || 'text';
            record.created_at = new Date(message.created_at || message.timestamp || Date.now());
            record.updated_at = new Date();
          });
        });
      } catch (err) {
        console.warn('[Chat] Failed to persist realtime message:', err);
      }
    }
  }, [type, id, subgroup]);
  const fetchMessages = useCallback(async (force = false, offset = 0) => {
    const cachedData = useChatStore.getState().caches[roomKey];
    const isInitialLoad = offset === 0;

    if (isInitialLoad && !force && cachedData && Date.now() - (cachedData.lastFetched || 0) < 30000) {
      console.log('[Chat] Using fresh cache, skipping fetchMessages');
      setLoading(false);
      return;
    }

    try {
      let response;
      const pageSize = 50;
      const fetchLimit = isInitialLoad ? pageSize : offset + pageSize;

      if (type === 'community') {
        response = await getCommunityMessages(id!, subgroup || 'city', fetchLimit);
        setIsVerified(true);
      } else {
        response = await getCircleMessages(id!, fetchLimit);
        setIsVerified(true);
      }

      const fetchedMsgs = response.data || [];

      // Since we fetch total limits, we check if the new data returned is less than what we asked for
      if (fetchedMsgs.length < fetchLimit) {
        setHasMore(false);
      } else {
        setHasMore(true);
      }

      if (Platform.OS !== 'web' && fetchedMsgs.length > 0) {
        await database.write(async () => {
          const tableName = type === 'community' ? 'community_messages' : 'chats';
          const collection = database.get(tableName);
          const filterId = type === 'community' ? `community_${id}_${subgroup}` : id;
          const batchOps: any[] = [];

          for (const msg of fetchedMsgs) {
            const msgId = msg.id || msg._id;
            try {
              const existing = await collection.find(msgId);
              batchOps.push(
                existing.prepareUpdate((record: any) => {
                  record.content = msg.content;
                  record.senderName = msg.sender_name || msg.sender;
                })
              );
            } catch (_e) {
              batchOps.push(
                collection.prepareCreate((record: any) => {
                  record._raw.id = msgId;
                  if (type === 'community') {
                    record.community_id = filterId;
                  } else {
                    record.chatId = filterId;
                  }
                  record.senderId = msg.sender_id || '';
                  record.senderName = msg.sender_name || msg.sender || 'Unknown';
                  record.content = msg.content || msg.text || '';
                  record.messageType = msg.message_type || 'text';
                  record.created_at = new Date(msg.created_at || msg.timestamp || Date.now());
                  record.updated_at = new Date();
                })
              );
            }
          }

          if (batchOps.length > 0) {
            await database.batch(batchOps);
          }
        });
      }

      useChatStore.getState().setChatCache(roomKey, { lastFetched: Date.now() });
      return true;
    } catch (error: any) {
      console.error('Error fetching messages:', error);
      if (error?.response?.status === 404) {
        setLoading(false);
        return false;
      }
      return true;
    } finally {
      setLoading(false);
    }
  }, [type, id, subgroup, applyClientClearFilter, roomKey]);

  const loadMoreMessages = useCallback(() => {
    if (loadingMore || !hasMore) return;
    const nextOffset = messageOffset + 14;
    setMessageOffset(nextOffset);
    fetchMessages(true, nextOffset);
  }, [loadingMore, hasMore, messageOffset, fetchMessages]);

  const fetchCircleInfo = useCallback(async () => {
    if (type !== 'circle' || !id) return;
    try {
      const response = await getCircle(id);
      const details = response.data;
      setCircleInfo(details);
      setEditedGroupName(details?.name || '');
      setEditedGroupDescription(details?.description || '');
      useChatStore.getState().setChatCache(roomKey, { circleInfo: details });
    } catch (error) {
      console.error('Error fetching circle info:', error);
    }
  }, [type, id, roomKey]);

  const fetchCommunityInfo = useCallback(async () => {
    if (type !== 'community' || !id) return;
    try {
      const response = await getCommunity(id);
      setCommunityInfo(response.data);
      useChatStore.getState().setChatCache(roomKey, { communityInfo: response.data });
    } catch (error) {
      console.error('Error fetching community info:', error);
    }
  }, [type, id, roomKey]);

  useEffect(() => {
    let pollingInterval: NodeJS.Timeout | null = null;
    let listenerId = `chat_${id}_${subgroup}_${Date.now()}`;
    const room = type === 'community' ? `community_${id}_${subgroup}` : `circle_${id}`;

    const loadClearedAtAndData = async () => {
      if (type === 'circle' && clearChatStorageKey) {
        const stored = await AsyncStorage.getItem(clearChatStorageKey);
        setClearedAtMs(stored ? Number(stored) || 0 : 0);
      }
      if (Platform.OS !== 'web') {
        try {
          const { SyncManager } = require('../../../src/database/syncManager');
          SyncManager.requestSync();
        } catch (e) {
          console.warn('[Chat] Failed to require SyncManager:', e);
        }
      }
      await fetchMessages(false);
      await fetchCircleInfo();
      await fetchCommunityInfo();
    };

    const startPolling = () => {
      if (pollingInterval) return;
      pollingInterval = setInterval(async () => {
        if (AppState.currentState !== 'active') return;
        const shouldContinue = await fetchMessages(true);
        if (shouldContinue === false && pollingInterval) {
          clearInterval(pollingInterval);
          pollingInterval = null;
        }
      }, 4000);
    };

    const stopPolling = () => {
      if (pollingInterval) {
        clearInterval(pollingInterval);
        pollingInterval = null;
      }
    };

    const handleSocketConnect = () => stopPolling();
    const handleSocketDisconnect = () => startPolling();

    socketService.onEvent('connect', handleSocketConnect);
    socketService.onEvent('disconnect', handleSocketDisconnect);

    const setupSocket = async () => {
      try {
        await socketService.connect();
        socketService.joinRoom(room);
        socketService.onMessage(listenerId, (message) => addRealtimeMessage(message));
      } catch (error) {
        console.error('[Chat] Socket real-time setup failed, falling back to polling:', error);
        startPolling();
      }
    };

    loadClearedAtAndData();

    setupSocket();

    if (!socketService.isConnected() && !pollingInterval) {
      startPolling();
    }

    return () => {
      socketService.leaveRoom(room);
      socketService.offEvent('connect', handleSocketConnect);
      socketService.offEvent('disconnect', handleSocketDisconnect);
      socketService.offMessage(listenerId);
      stopPolling();
    };
  }, [type, id, subgroup, fetchMessages, fetchCircleInfo, clearChatStorageKey, clearedAtMs, addRealtimeMessage]);

  const handleSend = async () => {
    if (!newMessage.trim() && !selectedMedia) return;

    // Check verification for community posts
    if (type === 'community' && !isVerified) {
      router.push('/verification');
      return;
    }

    const selected = selectedMedia;
    if (selected) {
      setUploadingMedia(true);
      setSending(true);
      try {
        let uploadResp;
        if (selected.mediaType === 'video') {
          uploadResp = await uploadCompressedVideo({ uri: selected.uri, name: selected.name, type: selected.type });
        } else {
          const compressedUri = await compressImageForUpload(selected.uri);
          uploadResp = await uploadChatMedia({ uri: compressedUri, name: selected.name, type: selected.type });
        }

        const mediaUrl = uploadResp?.data?.media_url || uploadResp?.data?.mediaUrl || uploadResp?.data?.url;
        if (!mediaUrl) {
          throw new Error('Upload failed');
        }

        if (type === 'circle') {
          await sendCircleMessage(id!, mediaUrl, selected.mediaType);
        }
        if (type === 'community') {
          await sendCommunityMessage(id!, subgroup || 'city', mediaUrl, selected.mediaType);
        }

        setSelectedMedia(null);
        setNewMessage('');
        setTimeout(async () => {
          await fetchMessages(true);
        }, 500);
      } catch (error: any) {
        Alert.alert('Upload failed', error?.response?.data?.detail || error?.message || 'Failed to send media.');
      } finally {
        setUploadingMedia(false);
        setSending(false);
      }
      return;
    }

    const messageText = newMessage.trim();
    if (!messageText) return;

    const tempMessage: Message = {
      id: `local_${Date.now()}`,
      sender_id: user?.id || 'me',
      sender_name: user?.name || 'You',
      sender_photo: user?.photo,
      text: messageText,
      content: messageText,
      created_at: new Date().toISOString(),
      message_type: 'text',
    };

    // Optimistically persist to WatermelonDB
    const filterId = type === 'community' ? `community_${id}_${subgroup}` : id;
    if (Platform.OS !== 'web') {
      try {
        await database.write(async () => {
          const tableName = type === 'community' ? 'community_messages' : 'chats';
          const collection = database.get(tableName);
          await collection.create((record: any) => {
            record._raw.id = tempMessage.id;
            if (type === 'community') {
              record.community_id = filterId;
            } else {
              record.chatId = filterId;
            }
            record.senderId = tempMessage.sender_id;
            record.senderName = tempMessage.sender_name;
            record.content = tempMessage.content;
            record.messageType = tempMessage.message_type;
            record.created_at = new Date();
            record.updated_at = new Date();
          });
        });
      } catch (err) {
        console.warn('[Chat] Optimistic write failed:', err);
      }
    }
    setNewMessage('');

    try {
      if (type === 'community') {
        await sendCommunityMessage(id!, subgroup || 'city', messageText);
      } else {
        await sendCircleMessage(id!, messageText);
      }
    } catch (error: any) {
      // rollback optimistic message
      if (Platform.OS !== 'web') {
        try {
          const tableName = type === 'community' ? 'community_messages' : 'chats';
          const collection = database.get(tableName);
          const record = await collection.find(tempMessage.id);
          await database.write(async () => {
            await record.destroyPermanently();
          });
        } catch (e) { }
      }
      const errMsg = error.response?.data?.detail || error.message || 'Failed to send message';
      if (errMsg.includes('Only verified members can post') || errMsg.includes('verified members')) {
        Alert.alert(
          'Verification Required',
          'Only verified members can post in State and National community groups. Please verify your profile to post.',
          [
            { text: 'Cancel', style: 'cancel' },
            { text: 'Verify Now', onPress: () => router.push('/kyc') }
          ]
        );
      } else {
        Alert.alert('Error', errMsg);
      }
    }
  };

  const handleClearChatClientSide = async () => {
    if (type !== 'circle' || !clearChatStorageKey) return;
    const nowMs = Date.now();
    await AsyncStorage.setItem(clearChatStorageKey, String(nowMs));
    setClearedAtMs(nowMs);

    if (Platform.OS !== 'web') {
      try {
        await database.write(async () => {
          const collection = database.get('chats');
          const records = await collection.query(Q.where('chat_id', id)).fetch();
          const batchOps = records.map((record: any) => record.prepareDestroyPermanently());
          if (batchOps.length > 0) {
            await database.batch(...batchOps);
          }
        });
      } catch (err) { }
    }

    Alert.alert('Chat Cleared', 'This chat is cleared on this device only.');
  };

  const handleGoBack = () => {
    try {
      Keyboard.dismiss();
    } catch (e) { }
    if (router.canGoBack()) {
      router.back();
    } else {
      const route = type === 'community'
        ? '/messages?tab=Community'
        : '/messages?tab=Private%20Chat';
      router.replace(route);
    }
  };

  const handleSaveGroupInfo = async () => {
    if (type !== 'circle' || !id) return;
    const trimmedName = editedGroupName.trim();
    if (!trimmedName) {
      Alert.alert('Validation', 'Group name cannot be empty.');
      return;
    }

    setSavingGroupInfo(true);
    try {
      await updateCircle(id, {
        name: trimmedName,
        description: editedGroupDescription.trim(),
      });
      setEditingName(false);
      setEditingDescription(false);
      await fetchCircleInfo();
      Alert.alert('Saved', 'Group info updated successfully.');
    } catch (error: any) {
      Alert.alert('Error', error.response?.data?.detail || 'Failed to update group info');
    } finally {
      setSavingGroupInfo(false);
    }
  };

  const fetchAvailableUsers = useCallback(async () => {
    if (type !== 'circle' || !id || !isCircleAdmin) return;
    setLoadingAvailableUsers(true);
    try {
      const response = await getAllUsers();
      const memberIds = new Set();
      for (const member of (circleInfo?.members || [])) memberIds.add(member?.user_id);
      const users = (response.data || [])
        .filter((userItem: any) => userItem.id && userItem.id !== user?.id && !memberIds.has(userItem.id));
      setAvailableUsers(users);
    } catch (error: any) {
      console.error('[Chat] fetchAvailableUsers error', error);
      Alert.alert('Error', error.response?.data?.detail || 'Failed to load users');
    } finally {
      setLoadingAvailableUsers(false);
    }
  }, [type, id, circleInfo, isCircleAdmin, user?.id]);

  const handleToggleAddUsers = async () => {
    if (!isCircleAdmin) return;
    const willShow = !showAddUsers;
    setShowAddUsers(willShow);
    if (willShow) {
      await fetchAvailableUsers();
    }
  };

  const handleAddUserToCircle = async (selectedUser: any) => {
    if (type !== 'circle' || !id || !isCircleAdmin) return;

    try {
      setAddingMemberId(selectedUser.id);
      await inviteToCircle(id, selectedUser.sl_id);
      await fetchCircleInfo();
      await fetchAvailableUsers();
      Alert.alert('Invitation sent', `${selectedUser.name} has been invited to the group.`);
    } catch (error: any) {
      console.error('[Chat] handleAddUserToCircle error', error);
      Alert.alert('Error', error.response?.data?.detail || 'Failed to add user');
    } finally {
      setAddingMemberId(null);
    }
  };

  const handleMakeAdmin = async (memberId: string, memberName: string) => {
    if (type !== 'circle' || !id || !isCircleAdmin) return;

    const transferAdmin = async () => {
      try {
        setPromotingMemberId(memberId);
        await transferCircleAdmin(id, memberId);
        await fetchCircleInfo();
        Alert.alert('Success', `${memberName} is now the admin.`);
      } catch (error: any) {
        console.error('[Chat] handleMakeAdmin error', error);
        Alert.alert('Error', error.response?.data?.detail || 'Failed to transfer admin rights');
      } finally {
        setPromotingMemberId(null);
      }
    };

    if (Platform.OS === 'web') {
      const confirmed = typeof window !== 'undefined'
        ? window.confirm(`Make ${memberName} the new group admin?`)
        : true;
      if (!confirmed) return;
      await transferAdmin();
      return;
    }

    Alert.alert(
      'Transfer Admin Rights',
      `Make ${memberName} the new group admin?`,
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Confirm',
          onPress: () => {
            transferAdmin();
          },
        },
      ]
    );
  };

  const handleConfirmRemoveMember = async (memberId: string | undefined, memberName: string | undefined) => {
    if (!memberId) return;

    const confirmed = Platform.OS === 'web'
      ? typeof window !== 'undefined' && window.confirm(`Are you sure you want to remove ${memberName || 'this user'}?`)
      : await new Promise<boolean>((resolve) => {
        Alert.alert(
          'Remove Member',
          `Are you sure you want to remove ${memberName || 'this user'}?`,
          [
            { text: 'Cancel', style: 'cancel', onPress: () => resolve(false) },
            { text: 'Remove', style: 'destructive', onPress: () => resolve(true) },
          ],
        );
      });

    if (!confirmed) return;

    try {
      setRemovingMemberId(memberId);
      await removeCircleMember(id!, memberId);
      await fetchCircleInfo();
      Alert.alert('Removed', `${memberName || 'User'} has been removed from group`);
    } catch (error: any) {
      Alert.alert('Error', error.response?.data?.detail || 'Failed to remove member');
    } finally {
      setRemovingMemberId(null);
    }
  };

  const readWebUriAsBase64 = async (uri: string): Promise<string | null> => {
    if (Platform.OS !== 'web') return null;
    try {
      const response = await fetch(uri);
      const blob = await response.blob();
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onloadend = () => resolve(String(reader.result || ''));
        reader.onerror = () => reject(new Error('Failed to read selected image'));
        reader.readAsDataURL(blob);
      });
      return dataUrl || null;
    } catch (_e) {
      return null;
    }
  };

  const handlePickGroupPhoto = async () => {
    if (type !== 'circle' || !id || !isCircleAdmin) return;

    try {
      setUpdatingGroupPhoto(true);
      const permissionResult = await ImagePicker.requestMediaLibraryPermissionsAsync();
      if (permissionResult.status !== 'granted') {
        Alert.alert('Permission denied', 'Permission to access photos is required to change the group logo.');
        return;
      }

      const result = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ['images'] as any,
        allowsEditing: true,
        aspect: [1, 1],
        quality: 0.7,
        base64: true,
      });

      if (result.canceled || !result.assets?.length) {
        return;
      }

      const asset = result.assets[0];
      const base64Data = asset.base64 ? `data:image/jpeg;base64,${asset.base64}` : await readWebUriAsBase64(asset.uri);
      if (!base64Data) {
        Alert.alert('Error', 'Could not read the selected image. Please try another image.');
        return;
      }

      setCircleInfo((prev: any) => ({ ...(prev || {}), photo: base64Data }));
      await updateCircle(id, { photo: base64Data });
      await fetchCircleInfo();
      Alert.alert('Saved', 'Group logo updated successfully.');
    } catch (error: any) {
      console.error('[Chat] handlePickGroupPhoto error', error);
      Alert.alert('Error', error.response?.data?.detail || 'Failed to update group logo');
    } finally {
      setUpdatingGroupPhoto(false);
    }
  };

  const handleOpenCircleOptions = () => {
    setShowCircleOptions(true);
  };

  const isSoloGroup = (circleInfo?.members?.length || 0) <= 1;
  const leaveGroupLabel = isSoloGroup ? 'Delete Group' : 'Leave Group';
  const leaveGroupDisabled = false;

  const navigateToPrivateChatTab = () => {
    router.replace('/messages?tab=Private%20Chat');
  };

  const handleLeaveGroup = async () => {
    console.log('[Chat] Leave group triggered', { type, id, circleInfo, userId: user?.id });
    if (type !== 'circle' || !id) {
      Alert.alert('Error', 'Invalid circle context.');
      return;
    }

    if (leavingGroup) {
      return;
    }

    setShowCircleOptions(false);
    setShowGroupInfo(false);

    const executeLeaveGroup = async () => {
      try {
        setLeavingGroup(true);
        await leaveCircle(id);
        Alert.alert('Left Group', 'You have left the group.');
        setCircleInfo(null);

        if (Platform.OS !== 'web') {
          try {
            await database.write(async () => {
              const chatsColl = database.get('chats');
              const msgs = await chatsColl.query(Q.where('chat_id', id)).fetch();
              const batchOps = msgs.map((m: any) => m.prepareDestroyPermanently());

              const convsColl = database.get('conversations');
              try {
                const conv = await convsColl.find(id);
                batchOps.push(conv.prepareDestroyPermanently());
              } catch (e) { }

              if (batchOps.length > 0) {
                await database.batch(...batchOps);
              }
            });
          } catch (e) { }
        }

        useChatStore.getState().setChatCache(roomKey, { messages: [], circleInfo: null });
        navigateToPrivateChatTab();
      } catch (error: any) {
        console.error('[Chat] leaveCircle error', error);
        Alert.alert('Error', error.response?.data?.detail || 'Failed to leave group');
      } finally {
        setLeavingGroup(false);
      }
    };

    if (Platform.OS === 'web') {
      const confirmed = typeof window !== 'undefined'
        ? window.confirm('Are you sure you want to leave this group?')
        : true;
      if (!confirmed) return;
      await executeLeaveGroup();
      return;
    }

    Alert.alert('Leave Group', 'Are you sure you want to leave this group?', [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Leave',
        style: 'destructive',
        onPress: () => {
          executeLeaveGroup();
        },
      },
    ]);
  };

  const headerTitle = type === 'circle'
    ? (circleInfo?.name || name || 'Circle Chat')
    : (name || 'Chat');
  const headerSubTitleLabel = type === 'circle'
    ? (circleMembersLabel || 'No members yet')
    : (type === 'community' ? (subgroup || 'Community') : 'Circle');

  const isRestrictedGroup = (
    subgroup?.toLowerCase() === 'state' ||
    subgroup?.toLowerCase() === 'national' ||
    name?.toLowerCase().includes('state') ||
    name?.toLowerCase().includes('national') ||
    headerTitle?.toLowerCase().includes('state') ||
    headerTitle?.toLowerCase().includes('national')
  ) && (type === 'community' || type === 'circle');

  const getPickerMediaTypes = (mediaType: 'image' | 'video') => {
    return [mediaType === 'image' ? 'images' : 'videos'] as any;
  };

  const inferUploadMimeType = (asset: any, mediaType: 'image' | 'video') => {
    if (asset.mimeType && typeof asset.mimeType === 'string') {
      return asset.mimeType;
    }

    if (asset.type && typeof asset.type === 'string' && asset.type.includes('/')) {
      return asset.type;
    }

    const uri = String(asset.uri || '');
    const ext = uri.split('?')[0].split('.').pop()?.toLowerCase();
    if (ext) {
      if (mediaType === 'image') {
        if (ext === 'jpg' || ext === 'jpeg') return 'image/jpeg';
        if (ext === 'png') return 'image/png';
      }
      if (mediaType === 'video') {
        if (ext === 'mp4') return 'video/mp4';
        if (ext === 'mov') return 'video/quicktime';
        if (ext === 'webm') return 'video/webm';
        if (ext === 'mkv') return 'video/x-matroska';
      }
    }

    return mediaType === 'image' ? 'image/jpeg' : 'video/mp4';
  };

  const handleShareCommunityInvite = async () => {
    if (type !== 'community' || !id) return;

    const displayGroup = subgroup || headerTitle || 'Community Group';
    const groupUnique = (subgroup || headerTitle || id)
      .toLowerCase()
      .trim()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '') || id;

    const encodedCommunityId = `communityId=${encodeURIComponent(id)}`;
    const encodedSubgroup = subgroup ? `subgroup=${encodeURIComponent(subgroup)}` : '';
    const encodedName = headerTitle ? `name=${encodeURIComponent(headerTitle)}` : '';
    const query = [encodedCommunityId, encodedSubgroup, encodedName].filter(Boolean).join('&');

    const deepPath = `/chat/community/${id}${query ? `?${query}` : ''}`;
    const deepLink = ExpoLinking.createURL(deepPath);

    const webBaseUrl =
      process.env.EXPO_PUBLIC_APP_SHARE_URL ||
      process.env.EXPO_PUBLIC_SHARE_BASE_URL ||
      'https://brahmand-frontend-472579523745.us-central1.run.app';
    const webPath = `/community/${groupUnique}`;
    const shareLink = `${webBaseUrl.replace(/\/$/, '')}${webPath}${query ? `?${query}` : ''}`;

    try {
      await Share.share({
        title: 'Join my group on Brahmand',
        message: `Join my "${displayGroup}" group on Brahmand.\n${shareLink}\n\nApp link: ${deepLink}`,
        url: shareLink,
      });
    } catch (error) {
      Alert.alert('Error', 'Unable to open share options right now. Please try again.');
    }
  };

  const formatTime = useCallback((dateString: string) => {
    const date = new Date(dateString);
    return formatTimeIST(date);
  }, []);

  const isMediaUrl = (url: string, type: 'image' | 'video') => {
    const normalized = url.split('?')[0].toLowerCase();
    if (type === 'image') {
      return normalized.endsWith('.png') || normalized.endsWith('.jpg') || normalized.endsWith('.jpeg') || normalized.endsWith('.webp');
    }
    return normalized.endsWith('.mp4') || normalized.endsWith('.mov') || normalized.endsWith('.webm') || normalized.endsWith('.mkv');
  };

  const parseContactPayload = (source: string) => {
    if (!source) return { name: 'Contact', phone: '' };
    try {
      const contactData = JSON.parse(source);
      return {
        name: contactData?.name || 'Contact',
        phone: contactData?.phone || source,
      };
    } catch (_e) {
      const newlineParts = source.split('\n').map((part) => part.trim()).filter(Boolean);
      if (newlineParts.length >= 2) {
        return { name: newlineParts[0] || 'Contact', phone: newlineParts[1] };
      }
      const pipeParts = source.split('|').map((part) => part.trim());
      if (pipeParts.length === 2) {
        return { name: pipeParts[0] || 'Contact', phone: pipeParts[1] };
      }
      return { name: 'Contact', phone: source };
    }
  };

  const renderMessageContent = useCallback((message: Message, isPressed?: boolean) => {
    const sourceUrl = message.content || message.text || '';
    if (message.message_type === 'image' && sourceUrl) {
      return (
        <TouchableOpacity onPress={() => setFullScreenMedia({ uri: sourceUrl, type: 'image' })} activeOpacity={0.85}>
          <Image source={{ uri: sourceUrl }} style={styles.messageMedia} resizeMode="cover" />
        </TouchableOpacity>
      );
    }
    if (message.message_type === 'video' && sourceUrl) {
      return (
        <ChatVideo
          uri={sourceUrl}
          style={styles.messageVideo}
          useNativeControls
          resizeMode="contain"
          isLooping={false}
        />
      );
    }
    if (sourceUrl && isMediaUrl(sourceUrl, 'image')) {
      return (
        <TouchableOpacity onPress={() => setFullScreenMedia({ uri: sourceUrl, type: 'image' })} activeOpacity={0.85}>
          <Image source={{ uri: sourceUrl }} style={styles.messageMedia} resizeMode="cover" />
        </TouchableOpacity>
      );
    }
    if (message.message_type === 'contact') {
      const { name: contactName, phone: contactPhone } = parseContactPayload(sourceUrl);
      return (
        <View style={styles.contactCard}>
          <Ionicons name="person-circle-outline" size={24} color={COLORS.primary} />
          <View style={styles.contactCardContent}>
            <Text style={styles.contactName}>{contactName}</Text>
            <Text style={styles.contactPhone}>{contactPhone}</Text>
          </View>
        </View>
      );
    }
    if (sourceUrl && isMediaUrl(sourceUrl, 'video')) {
      return (
        <ChatVideo
          uri={sourceUrl}
          style={styles.messageVideo}
          useNativeControls
          resizeMode="contain"
          isLooping={false}
        />
      );
    }
    return (
      <Text
        style={[
          styles.messageText,
          message.sender_id === user?.id && styles.ownMessageText,
        ]}
      >
        {message.text || message.content}
      </Text>
    );
  }, [user?.id]);

  const handlePickMedia = async (mediaType: 'image' | 'video') => {
    closeAttachmentOptions();
    if (!id || type === 'community' || uploadingMedia || sending) return;
    if (!validateChatUploadAccess()) return;

    const permission = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (permission.status !== 'granted') {
      Alert.alert('Permission Denied', 'Media library access is required.');
      return;
    }

    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: getPickerMediaTypes(mediaType),
      allowsEditing: false,
      quality: 0.7,
    });

    if (result.canceled || !result.assets?.length) return;
    const asset = result.assets[0];
    const fileName = (asset as any).fileName || `chat-${mediaType}-${Date.now()}.${mediaType === 'image' ? 'jpg' : 'mp4'}`;
    const mimeType = inferUploadMimeType(asset, mediaType);

    setSelectedMedia({ uri: asset.uri, name: fileName, type: mimeType, mediaType });
  };

  const handleOpenCamera = async () => {
    closeAttachmentOptions();
    if (!id || type === 'community' || uploadingMedia || sending) return;

    const permission = await ImagePicker.requestCameraPermissionsAsync();
    if (permission.status !== 'granted') {
      Alert.alert('Permission Denied', 'Camera access is required.');
      return;
    }

    try {
      const result = await ImagePicker.launchCameraAsync({
        mediaTypes: ImagePicker.MediaTypeOptions.All,
        allowsEditing: false,
        quality: 0.7,
      });

      if (result.canceled || !result.assets?.length) return;
      const asset = result.assets[0];
      const mediaType = asset.type === 'video' ? 'video' : 'image';
      const fileName = (asset as any).fileName || `chat-${mediaType}-${Date.now()}.${mediaType === 'image' ? 'jpg' : 'mp4'}`;
      const mimeType = inferUploadMimeType(asset, mediaType);

      setSelectedMedia({
        uri: asset.uri,
        name: fileName,
        type: mimeType,
        mediaType,
      });
    } catch (error: any) {
      console.warn('Error launching camera:', error);
    }
  };

  const compressImageForUpload = async (uri: string) => {
    try {
      const ImageManipulator = await getChatImageManipulator();
      const result = await ImageManipulator.manipulateAsync(
        uri,
        [{ resize: { width: 1280 } }],
        { compress: 0.7, format: ImageManipulator.SaveFormat.WEBP }
      );
      return result.uri;
    } catch (error) {
      console.warn('[Chat] Image compression failed', error);
      return uri;
    }
  };

  const validateChatUploadAccess = () => {
    if (type === 'community') return false;
    if (type === 'circle') return true;
    return true;
  };

  const openAttachmentOptions = () => {
    setShowAttachmentOptions(true);
    attachmentAnim.value = withTiming(1, { duration: 180 });
  };

  const closeAttachmentOptions = () => {
    attachmentAnim.value = withTiming(0, { duration: 150 }, (finished) => {
      if (finished) {
        runOnJS(setShowAttachmentOptions)(false);
      }
    });
  };

  const requestContactsPermission = async () => {
    if (Platform.OS === 'web') {
      Alert.alert('Contacts unsupported', 'Phone contacts are only available on native devices.');
      return false;
    }

    try {
      const contactsModule = await getChatContacts();
      const reqFn = contactsModule?.requestPermissionsAsync || contactsModule?.default?.requestPermissionsAsync;
      if (typeof reqFn !== 'function') {
        Alert.alert('Contacts unavailable', 'Contacts module is not available on this build. Please rebuild native app.');
        return false;
      }
      const permission = await reqFn();
      if (permission?.status !== 'granted') {
        Alert.alert('Permission required', 'Please allow contacts access to share phone contacts.');
        return false;
      }
      return true;
    } catch (error: any) {
      console.error('[Chat] Contact permission error', error);
      Alert.alert('Permission failed', 'Unable to request contacts permission.');
      return false;
    }
  };

  const loadPhoneContacts = async () => {
    setLoadingContacts(true);
    try {
      const permissionGranted = await requestContactsPermission();
      if (!permissionGranted) return false;

      const contactsModule = await getChatContacts();
      const getContactsFn = contactsModule?.getContactsAsync || contactsModule?.default?.getContactsAsync;
      if (typeof getContactsFn !== 'function') {
        return false;
      }
      const phoneFields = contactsModule?.Fields?.PhoneNumbers || contactsModule?.default?.Fields?.PhoneNumbers || 'phoneNumbers';
      const sortType = contactsModule?.SortTypes?.FirstName || contactsModule?.default?.SortTypes?.FirstName;
      const contactResult = await getContactsFn({
        fields: [phoneFields],
        pageSize: 2000,
        sort: sortType,
      });

      const contactsWithNumbers = (contactResult?.data || []).filter((contact: any) => contact?.phoneNumbers?.length);
      setPhoneContacts(contactsWithNumbers);
      if (!contactsWithNumbers.length) {
        Alert.alert('No contacts found', 'No contacts with phone numbers were found on this device.');
      }
      return contactsWithNumbers.length > 0;
    } catch (error: any) {
      console.error('[Chat] Failed to load contacts', error);
      Alert.alert('Failed to load contacts', 'Unable to fetch phone contacts.');
      return false;
    } finally {
      setLoadingContacts(false);
    }
  };

  const handleOpenContactShare = async () => {
    closeAttachmentOptions();
    setContactShareName(user?.name || '');
    setContactSharePhone(user?.phone || '');
    const hasContacts = await loadPhoneContacts();
    if (hasContacts) {
      setShowContactPicker(true);
    } else {
      setShowContactModal(true);
    }
  };

  const handleSelectPhoneContact = (contact: ContactsType.Contact) => {
    const phone = contact.phoneNumbers?.[0]?.number?.trim() || '';
    const name = contact.name || [contact.firstName, contact.lastName].filter(Boolean).join(' ') || 'Contact';
    if (!phone) {
      Alert.alert('No phone number', 'Selected contact does not have a phone number.');
      return;
    }
    setContactShareName(name);
    setContactSharePhone(phone);
    setShowContactPicker(false);
    setShowContactModal(true);
  };

  const handleSendContact = async () => {
    const name = contactShareName.trim() || 'Contact';
    const phone = contactSharePhone.trim();
    if (!phone) {
      Alert.alert('Enter Contact', 'Please enter a phone number to share.');
      return;
    }

    if (type === 'community' && !isVerified) {
      router.push('/verification');
      return;
    }

    setSharingContact(true);
    try {
      const payload = `${name}\n${phone}`;
      if (type === 'circle') {
        await sendCircleMessage(id!, payload, 'contact');
      } else if (type === 'community') {
        await sendCommunityMessage(id!, subgroup || 'city', payload, 'contact');
      }
      setShowContactModal(false);
      setContactShareName('');
      setContactSharePhone('');
      fetchMessages(true);
    } catch (error: any) {
      Alert.alert('Share failed', error?.response?.data?.detail || error?.message || 'Failed to share contact.');
    } finally {
      setSharingContact(false);
    }
  };

  const toggleAttachmentOptions = () => {
    if (showAttachmentOptions) {
      closeAttachmentOptions();
      return;
    }
    openAttachmentOptions();
  };

  const isSameDay = (dateA: Date, dateB: Date) =>
    dateA.getFullYear() === dateB.getFullYear() &&
    dateA.getMonth() === dateB.getMonth() &&
    dateA.getDate() === dateB.getDate();

  const formatChatDate = useCallback((dateString: string) => {
    const date = new Date(dateString);
    const now = new Date();
    const yesterday = new Date(now);
    yesterday.setDate(now.getDate() - 1);

    if (isSameDay(date, now)) return 'Today';
    if (isSameDay(date, yesterday)) return 'Yesterday';
    return formatDateIST(date);
  }, []);

  const shouldShowDateSeparator = useCallback((index: number, currentDateString: string) => {
    const currentDate = new Date(currentDateString);
    if (index === 0) return true;
    const previousDate = new Date(messages[index - 1]?.created_at || '');
    return !isSameDay(currentDate, previousDate);
  }, [messages]);

  const renderMessage = useCallback(({ item, index }: { item: Message; index: number }) => {
    return (
      <ChatMessageItem
        item={item}
        index={index}
        userId={user?.id}
        renderMessageContent={renderMessageContent}
        formatChatDate={formatChatDate}
        formatTime={formatTime}
        shouldShowDateSeparator={shouldShowDateSeparator}
      />
    );
  }, [user?.id, renderMessageContent, formatChatDate, formatTime, shouldShowDateSeparator]);

  if (loading) {
    return (
      <View style={styles.loadingContainer}>
        <ActivityIndicator size="large" color={COLORS.primary} />
      </View>
    );
  }

  return (
    <SafeAreaView style={styles.container} edges={['top']}>
      <Modal
        visible={!!fullScreenMedia}
        transparent
        animationType="fade"
        onRequestClose={() => setFullScreenMedia(null)}
      >
        <View style={styles.fullScreenMediaOverlay}>
          <TouchableOpacity style={styles.fullScreenMediaClose} onPress={() => setFullScreenMedia(null)}>
            <Ionicons name="close" size={28} color="#FFFFFF" />
          </TouchableOpacity>
          {fullScreenMedia?.type === 'image' && (
            <Image source={{ uri: fullScreenMedia.uri }} style={styles.fullScreenMediaImage} resizeMode="contain" />
          )}
          {fullScreenMedia?.type === 'video' && (
            <ChatVideo
              uri={fullScreenMedia.uri}
              style={styles.fullScreenMediaVideo}
              useNativeControls
              resizeMode="contain"
              isLooping={false}
            />
          )}
        </View>
      </Modal>
      {/* Dynamic Header with Notch support */}
      <View style={styles.header}>
        <TouchableOpacity
          style={styles.backButton}
          onPress={handleGoBack}
          hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
        >
          <Ionicons name="arrow-back" size={24} color={COLORS.text} />
        </TouchableOpacity>
        <TouchableOpacity
          style={styles.headerInfo}
          onPress={type === 'circle' ? handleOpenCircleOptions : (type === 'community' ? () => setShowMembersPanel(true) : undefined)}
          activeOpacity={0.7}
        >
          <Text style={styles.headerTitle} numberOfLines={1}>{headerTitle}</Text>
          <View style={styles.headerSubtitleRow}>
            <Text style={styles.headerSubtitle} numberOfLines={1}>{headerSubTitleLabel}</Text>
            {type === 'community' && !isRestrictedGroup && (
              <TouchableOpacity
                style={styles.headerShareButton}
                onPress={handleShareCommunityInvite}
                activeOpacity={0.7}
              >
                <Ionicons name="share-social-outline" size={18} color={COLORS.primary} />
              </TouchableOpacity>
            )}
          </View>
          {type === 'community' && (
            <View style={styles.memberCountRow}>
              <Ionicons name="people" size={14} color={COLORS.primary} />
              <Text style={styles.memberCountText} numberOfLines={1}>
                {((communityInfo?.member_count ?? communityInfo?.members?.length ?? 1) || 1) * 11} members
              </Text>
            </View>
          )}
        </TouchableOpacity>
        {type === 'circle' && (
          <TouchableOpacity
            style={styles.menuButton}
            onPress={handleOpenCircleOptions}
            hitSlop={{ top: 18, bottom: 18, left: 18, right: 18 }}
          >
            <Ionicons name="ellipsis-vertical" size={22} color={COLORS.text} />
          </TouchableOpacity>
        )}
      </View>

      {/* Members Panel */}
      {showMembersPanel && (
        <View style={styles.membersPanelOverlay}>
          <TouchableOpacity style={styles.membersPanelBackdrop} onPress={() => setShowMembersPanel(false)} />
          <View style={styles.membersPanel}>
            <View style={styles.membersPanelHeader}>
              <Text style={styles.membersPanelTitle}>Members</Text>
              <TouchableOpacity onPress={() => setShowMembersPanel(false)}>
                <Ionicons name="close" size={22} color={COLORS.text} />
              </TouchableOpacity>
            </View>
            <FlatList
              data={type === 'circle' ? circleInfo?.members || [] : communityInfo?.members || []}
              keyExtractor={(item, index) => `${typeof item === 'string' ? item : item?.user_id || item?.id || index}_${index}`}
              renderItem={({ item }) => {
                const memberName = typeof item === 'string'
                  ? item
                  : item?.name || item?.user_name || item?.sl_id || item?.id || 'Member';
                return (
                  <View style={styles.memberItem}>
                    <Ionicons name="person-circle-outline" size={18} color={COLORS.textSecondary} />
                    <Text style={styles.memberName}>{memberName}</Text>
                  </View>
                );
              }}
              ListEmptyComponent={
                <Text style={styles.emptyMembersText}>No members found</Text>
              }
              style={styles.membersList}
            />
          </View>
        </View>
      )}

      {/* Messages */}
      <KeyboardAvoidingView
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        style={styles.chatContainer}
        keyboardVerticalOffset={Platform.OS === 'ios' ? insets.bottom : 0}
      >
        <FlatList
          ref={flatListRef}
          data={messages}
          renderItem={renderMessage}
          keyExtractor={(item) => item.id}
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={styles.messagesList}
          onScroll={(e) => {
            const offsetY = e.nativeEvent.contentOffset.y;
            if (offsetY < 150 && !loadingMore && hasMore && messages.length >= 14) {
              loadMoreMessages();
            }
          }}
          scrollEventThrottle={16}
          onLayout={() => flatListRef.current?.scrollToEnd({ animated: false })}
          onContentSizeChange={() => {
            if (messageOffset === 0) flatListRef.current?.scrollToEnd({ animated: true });
          }}
          initialNumToRender={20}
          maxToRenderPerBatch={14}
          windowSize={10}
          removeClippedSubviews={Platform.OS === 'android'}
          ListHeaderComponent={
            loadingMore ? (
              <View style={{ paddingVertical: 10 }}>
                <ActivityIndicator size="small" color={COLORS.primary} />
              </View>
            ) : null
          }
          ListEmptyComponent={
            <View style={styles.emptyContainer}>
              <Ionicons name="chatbubble-outline" size={48} color={COLORS.textLight} />
              <Text style={styles.emptyText}>
                {user?.language === 'hi'
                  ? 'अभी कोई संदेश नहीं हैं। बातचीत शुरू करें! 🙏'
                  : 'No messages yet. Start the conversation! 🙏'}
              </Text>
            </View>
          }
        />

        {isRestrictedGroup && (
          <View style={styles.restrictedOverlay}>
            <View style={styles.restrictedMessageCard}>
              <View style={styles.restrictedIconContainer}>
                <Ionicons name="lock-closed" size={40} color={COLORS.primary} />
              </View>
              <Text style={styles.restrictedMessageTitle}>Access Restricted</Text>
              <Text style={styles.restrictedMessageText}>
                You are not eligible to access this level group.
              </Text>
            </View>
          </View>
        )}

        {/* Input */}
        {isRestrictedGroup ? (
          <View style={[styles.restrictedInputContainer, { paddingBottom: Platform.OS === 'android' ? SPACING.md : Math.max(insets.bottom, SPACING.md) }]}>
            <View style={styles.restrictedInputInner}>
              <Ionicons name="alert-circle-outline" size={18} color={COLORS.textSecondary} />
              <Text style={styles.restrictedInputText}>You are not eligible to access this level group</Text>
            </View>
          </View>
        ) : type === 'community' && !isVerified ? (
          <TouchableOpacity
            style={styles.verificationBanner}
            onPress={() => router.push('/verification')}
          >
            <Ionicons name="shield-checkmark" size={20} color={COLORS.warning} />
            <Text style={styles.verificationText}>
              Verify your account to post in community discussions
            </Text>
            <Ionicons name="chevron-forward" size={16} color={COLORS.warning} />
          </TouchableOpacity>
        ) : (
          <View style={[styles.inputWrapperContainer, { paddingBottom: Platform.OS === 'android' ? (keyboardVisible ? 8 : Math.max(insets.bottom, 16)) : Math.max(insets.bottom, 12) }]}>
            {selectedMedia && (
              <View style={styles.mediaPreviewContainer}>
                <View style={styles.mediaPreviewHeader}>
                  <Text style={styles.mediaPreviewLabel}>
                    {selectedMedia.mediaType === 'image' ? 'Image ready' : 'Video ready'}
                  </Text>
                  <TouchableOpacity onPress={() => setSelectedMedia(null)} style={styles.mediaPreviewClose}>
                    <Ionicons name="close" size={18} color={COLORS.textWhite} />
                  </TouchableOpacity>
                </View>
                {selectedMedia.mediaType === 'image' ? (
                  <Image source={{ uri: selectedMedia.uri }} style={styles.mediaPreviewImage} resizeMode="cover" />
                ) : (
                  <ChatVideo
                    uri={selectedMedia.uri}
                    style={styles.mediaPreviewVideo}
                    useNativeControls
                    resizeMode="contain"
                    isLooping={false}
                  />
                )}
              </View>
            )}
            <View style={styles.inputContainer}>
              <View style={styles.inputFieldContainer}>
                <MentionInput
                  value={newMessage}
                  onChangeText={setNewMessage}
                  placeholder="Type a message"
                  placeholderTextColor={COLORS.textSecondary}
                  multiline
                  inputStyle={styles.input}
                  onFocus={() => {
                    if (Platform.OS === 'android') {
                      setKeyboardVisible(true);
                    }
                  }}
                  onBlur={() => {
                    if (Platform.OS === 'android') {
                      setKeyboardVisible(false);
                    }
                  }}
                />
                <TouchableOpacity
                  style={styles.attachButton}
                  onPress={toggleAttachmentOptions}
                  disabled={uploadingMedia || sending}
                >
                  <View style={styles.attachIconBadge}>
                    <Ionicons name="image" size={18} color={COLORS.primary} />
                  </View>
                </TouchableOpacity>
              </View>
              <TouchableOpacity
                style={[
                  styles.sendButton,
                  (!newMessage.trim() && !selectedMedia) && styles.sendButtonDisabled
                ]}
                hitSlop={{ top: 15, bottom: 15, left: 15, right: 15 }}
                onPress={handleSend}
                disabled={(!newMessage.trim() && !selectedMedia) || uploadingMedia}
              >
                {uploadingMedia ? (
                  <ActivityIndicator size="small" color={COLORS.surface} />
                ) : (
                  <Ionicons name="send" size={18} color={(!newMessage.trim() && !selectedMedia) ? COLORS.textLight : COLORS.surface} style={{ marginLeft: 2 }} />
                )}
              </TouchableOpacity>
            </View>
            {showAttachmentOptions && (
              <Modal visible={showAttachmentOptions} transparent animationType="none" onRequestClose={closeAttachmentOptions}>
                <TouchableOpacity
                  style={{ flex: 1, backgroundColor: 'rgba(0, 0, 0, 0.45)', justifyContent: 'flex-end' }}
                  activeOpacity={1}
                  onPress={closeAttachmentOptions}
                >
                  <TouchableWithoutFeedback>
                    <Reanimated.View
                      style={[
                        {
                          backgroundColor: '#FFFFFF',
                          borderTopLeftRadius: 28,
                          borderTopRightRadius: 28,
                          paddingHorizontal: 24,
                          paddingTop: 16,
                          paddingBottom: Platform.OS === 'ios' ? Math.max(insets.bottom, 36) : Math.max(insets.bottom + 20, 28),
                          shadowColor: '#000',
                          shadowOffset: { width: 0, height: -4 },
                          shadowOpacity: 0.15,
                          shadowRadius: 16,
                          elevation: 12,
                        },
                        attachmentAnimatedStyle,
                      ]}
                    >
                      {/* Drag Handle */}
                      <View style={{ width: 36, height: 4, borderRadius: 2, backgroundColor: '#E0E0E0', alignSelf: 'center', marginBottom: 20 }} />

                      <Text style={{ fontSize: 16, fontWeight: '700', color: '#1A1A1A', textAlign: 'center', marginBottom: 22 }}>
                        Share Content
                      </Text>

                      {/* Instagram Style Grid Items */}
                      <View style={{ flexDirection: 'row', justifyContent: 'space-around', alignItems: 'center' }}>
                        {/* Photo / Gallery */}
                        <TouchableOpacity
                          style={{ alignItems: 'center' }}
                          onPress={() => { closeAttachmentOptions(); handlePickMedia('image'); }}
                          disabled={uploadingMedia || sending}
                        >
                          <LinearGradient
                            colors={['#833AB4', '#FD1D1D', '#FCB045']}
                            start={{ x: 0, y: 0 }}
                            end={{ x: 1, y: 1 }}
                            style={{ width: 56, height: 56, borderRadius: 28, justifyContent: 'center', alignItems: 'center', marginBottom: 8 }}
                          >
                            <Ionicons name="image" size={26} color="#FFF" />
                          </LinearGradient>
                          <Text style={{ fontSize: 12, fontWeight: '600', color: '#4A4A4A' }}>
                            Photo
                          </Text>
                        </TouchableOpacity>

                        {/* Camera */}
                        <TouchableOpacity
                          style={{ alignItems: 'center' }}
                          onPress={() => { closeAttachmentOptions(); handleOpenCamera(); }}
                          disabled={uploadingMedia || sending}
                        >
                          <LinearGradient
                            colors={['#FF6B00', '#FF8E53']}
                            start={{ x: 0, y: 0 }}
                            end={{ x: 1, y: 1 }}
                            style={{ width: 56, height: 56, borderRadius: 28, justifyContent: 'center', alignItems: 'center', marginBottom: 8 }}
                          >
                            <Ionicons name="camera" size={26} color="#FFF" />
                          </LinearGradient>
                          <Text style={{ fontSize: 12, fontWeight: '600', color: '#4A4A4A' }}>
                            Camera
                          </Text>
                        </TouchableOpacity>

                        {/* Video */}
                        <TouchableOpacity
                          style={{ alignItems: 'center' }}
                          onPress={() => { closeAttachmentOptions(); handlePickMedia('video'); }}
                          disabled={uploadingMedia || sending}
                        >
                          <LinearGradient
                            colors={['#00C853', '#B9F6CA']}
                            start={{ x: 0, y: 0 }}
                            end={{ x: 1, y: 1 }}
                            style={{ width: 56, height: 56, borderRadius: 28, justifyContent: 'center', alignItems: 'center', marginBottom: 8 }}
                          >
                            <Ionicons name="videocam" size={26} color="#FFF" />
                          </LinearGradient>
                          <Text style={{ fontSize: 12, fontWeight: '600', color: '#4A4A4A' }}>
                            Video
                          </Text>
                        </TouchableOpacity>

                        {/* Contact */}
                        <TouchableOpacity
                          style={{ alignItems: 'center' }}
                          onPress={() => { closeAttachmentOptions(); handleOpenContactShare(); }}
                          disabled={uploadingMedia || sending}
                        >
                          <LinearGradient
                            colors={['#2979FF', '#82B1FF']}
                            start={{ x: 0, y: 0 }}
                            end={{ x: 1, y: 1 }}
                            style={{ width: 56, height: 56, borderRadius: 28, justifyContent: 'center', alignItems: 'center', marginBottom: 8 }}
                          >
                            <Ionicons name="person" size={26} color="#FFF" />
                          </LinearGradient>
                          <Text style={{ fontSize: 12, fontWeight: '600', color: '#4A4A4A' }}>
                            Contact
                          </Text>
                        </TouchableOpacity>
                      </View>
                    </Reanimated.View>
                  </TouchableWithoutFeedback>
                </TouchableOpacity>
              </Modal>
            )}
            <Modal
              visible={showContactModal}
              transparent
              animationType="slide"
              onRequestClose={() => setShowContactModal(false)}
            >
              <TouchableOpacity
                style={{ flex: 1, backgroundColor: 'rgba(0,0,0,0.5)', justifyContent: 'flex-end' }}
                activeOpacity={1}
                onPress={() => setShowContactModal(false)}
              >
                <TouchableWithoutFeedback>
                  <View
                    style={{
                      backgroundColor: '#FFFFFF',
                      borderTopLeftRadius: 28,
                      borderTopRightRadius: 28,
                      paddingHorizontal: 24,
                      paddingTop: 16,
                      paddingBottom: Platform.OS === 'ios' ? Math.max(insets.bottom, 36) : Math.max(insets.bottom + 20, 28),
                      shadowColor: '#000',
                      shadowOffset: { width: 0, height: -4 },
                      shadowOpacity: 0.15,
                      shadowRadius: 16,
                      elevation: 12,
                    }}
                  >
                    <View style={{ width: 36, height: 4, borderRadius: 2, backgroundColor: '#E0E0E0', alignSelf: 'center', marginBottom: 16 }} />

                    <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
                      <View style={{ flexDirection: 'row', alignItems: 'center' }}>
                        <LinearGradient
                          colors={['#2979FF', '#82B1FF']}
                          style={{ width: 40, height: 40, borderRadius: 20, justifyContent: 'center', alignItems: 'center', marginRight: 12 }}
                        >
                          <Ionicons name="person" size={22} color="#FFF" />
                        </LinearGradient>
                        <Text style={{ fontSize: 18, fontWeight: '700', color: '#1A1A1A' }}>
                          Share Contact
                        </Text>
                      </View>
                      <TouchableOpacity onPress={() => setShowContactModal(false)} style={{ padding: 4 }}>
                        <Ionicons name="close" size={24} color="#666" />
                      </TouchableOpacity>
                    </View>

                    {/* Input Fields */}
                    <View style={{ marginBottom: 16 }}>
                      <Text style={{ fontSize: 13, fontWeight: '600', color: '#666', marginBottom: 6, marginLeft: 2 }}>Contact Name</Text>
                      <View style={{ flexDirection: 'row', alignItems: 'center', backgroundColor: '#F5F7FA', borderRadius: 14, paddingHorizontal: 14, height: 48, borderWidth: 1, borderColor: '#E8ECEF' }}>
                        <Ionicons name="person-outline" size={20} color="#888" style={{ marginRight: 10 }} />
                        <TextInput
                          style={{ flex: 1, fontSize: 15, color: '#1A1A1A' }}
                          value={contactShareName}
                          onChangeText={setContactShareName}
                          placeholder="Full Name"
                          placeholderTextColor="#AAA"
                        />
                      </View>
                    </View>

                    <View style={{ marginBottom: 20 }}>
                      <Text style={{ fontSize: 13, fontWeight: '600', color: '#666', marginBottom: 6, marginLeft: 2 }}>Phone Number</Text>
                      <View style={{ flexDirection: 'row', alignItems: 'center', backgroundColor: '#F5F7FA', borderRadius: 14, paddingHorizontal: 14, height: 48, borderWidth: 1, borderColor: '#E8ECEF' }}>
                        <Ionicons name="call-outline" size={20} color="#888" style={{ marginRight: 10 }} />
                        <TextInput
                          style={{ flex: 1, fontSize: 15, color: '#1A1A1A' }}
                          value={contactSharePhone}
                          onChangeText={setContactSharePhone}
                          placeholder="Phone Number"
                          keyboardType="phone-pad"
                          placeholderTextColor="#AAA"
                        />
                      </View>
                    </View>

                    {/* Pick from Phone Contacts Button */}
                    <TouchableOpacity
                      style={{
                        flexDirection: 'row',
                        alignItems: 'center',
                        justifyContent: 'center',
                        backgroundColor: '#EEF4FF',
                        borderRadius: 14,
                        height: 48,
                        marginBottom: 12,
                      }}
                      onPress={async () => {
                        const hasContacts = await loadPhoneContacts();
                        if (hasContacts) setShowContactPicker(true);
                      }}
                      disabled={loadingContacts}
                    >
                      {loadingContacts ? (
                        <ActivityIndicator size="small" color="#2979FF" />
                      ) : (
                        <>
                          <Ionicons name="book-outline" size={20} color="#2979FF" style={{ marginRight: 8 }} />
                          <Text style={{ fontSize: 14, fontWeight: '600', color: '#2979FF' }}>Pick from Phone Contacts</Text>
                        </>
                      )}
                    </TouchableOpacity>

                    {/* Share Button */}
                    <TouchableOpacity
                      style={{
                        borderRadius: 14,
                        height: 50,
                        overflow: 'hidden',
                        opacity: sharingContact ? 0.7 : 1,
                      }}
                      onPress={handleSendContact}
                      disabled={sharingContact}
                    >
                      <LinearGradient
                        colors={['#FF6B00', '#FF8E53']}
                        start={{ x: 0, y: 0 }}
                        end={{ x: 1, y: 0 }}
                        style={{ width: '100%', height: '100%', justifyContent: 'center', alignItems: 'center' }}
                      >
                        {sharingContact ? (
                          <ActivityIndicator size="small" color="#FFF" />
                        ) : (
                          <Text style={{ fontSize: 16, fontWeight: '700', color: '#FFF' }}>Share Contact</Text>
                        )}
                      </LinearGradient>
                    </TouchableOpacity>
                  </View>
                </TouchableWithoutFeedback>
              </TouchableOpacity>
            </Modal>

            <Modal visible={showContactPicker} transparent animationType="slide" onRequestClose={() => setShowContactPicker(false)}>
              <TouchableOpacity
                style={{ flex: 1, backgroundColor: 'rgba(0,0,0,0.5)', justifyContent: 'flex-end' }}
                activeOpacity={1}
                onPress={() => setShowContactPicker(false)}
              >
                <TouchableWithoutFeedback>
                  <View
                    style={{
                      backgroundColor: '#FFFFFF',
                      borderTopLeftRadius: 28,
                      borderTopRightRadius: 28,
                      paddingHorizontal: 20,
                      paddingTop: 16,
                      paddingBottom: Platform.OS === 'ios' ? Math.max(insets.bottom, 36) : Math.max(insets.bottom + 20, 28),
                      maxHeight: '80%',
                    }}
                  >
                    <View style={{ width: 36, height: 4, borderRadius: 2, backgroundColor: '#E0E0E0', alignSelf: 'center', marginBottom: 16 }} />

                    <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
                      <Text style={{ fontSize: 18, fontWeight: '700', color: '#1A1A1A' }}>Select Contact</Text>
                      <TouchableOpacity onPress={() => setShowContactPicker(false)} style={{ padding: 4 }}>
                        <Ionicons name="close" size={24} color="#666" />
                      </TouchableOpacity>
                    </View>

                    {loadingContacts ? (
                      <ActivityIndicator size="large" color="#FF6B00" style={{ paddingVertical: 40 }} />
                    ) : (
                      <FlatList
                        data={phoneContacts}
                        keyExtractor={(item, index) => String((item as any).id || item.name || item.phoneNumbers?.[0]?.id || index)}
                        renderItem={({ item }) => {
                          const phone = item.phoneNumbers?.[0]?.number || 'No number';
                          const name = item.name || [item.firstName, item.lastName].filter(Boolean).join(' ') || 'Unknown';
                          return (
                            <TouchableOpacity
                              style={{
                                flexDirection: 'row',
                                alignItems: 'center',
                                paddingVertical: 12,
                                paddingHorizontal: 8,
                                borderBottomWidth: 1,
                                borderBottomColor: '#F0F2F5',
                              }}
                              onPress={() => handleSelectPhoneContact(item)}
                            >
                              <View style={{ width: 42, height: 42, borderRadius: 21, backgroundColor: '#FFF3E0', justifyContent: 'center', alignItems: 'center', marginRight: 12 }}>
                                <Text style={{ fontSize: 16, fontWeight: '700', color: '#FF6B00' }}>
                                  {name.charAt(0).toUpperCase()}
                                </Text>
                              </View>
                              <View style={{ flex: 1 }}>
                                <Text style={{ fontSize: 15, fontWeight: '600', color: '#1A1A1A' }}>{name}</Text>
                                <Text style={{ fontSize: 13, color: '#666', marginTop: 2 }}>{phone}</Text>
                              </View>
                              <Ionicons name="chevron-forward" size={18} color="#CCC" />
                            </TouchableOpacity>
                          );
                        }}
                      />
                    )}
                  </View>
                </TouchableWithoutFeedback>
              </TouchableOpacity>
            </Modal>
          </View>
        )}
      </KeyboardAvoidingView>

      <Modal
        visible={showCircleOptions}
        transparent
        animationType="fade"
        onRequestClose={() => setShowCircleOptions(false)}
      >
        <TouchableOpacity style={styles.optionsBackdrop} activeOpacity={1} onPress={() => setShowCircleOptions(false)}>
          <View style={styles.optionsMenu}>
            <TouchableOpacity
              style={styles.optionsItem}
              onPress={() => {
                setShowCircleOptions(false);
                handleClearChatClientSide();
              }}
            >
              <Ionicons name="trash-outline" size={18} color={COLORS.text} />
              <Text style={styles.optionsItemText}>Clear Chat</Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={styles.optionsItem}
              onPress={() => {
                setShowCircleOptions(false);
                setShowGroupInfo(true);
              }}
            >
              <Ionicons name="information-circle-outline" size={18} color={COLORS.text} />
              <Text style={styles.optionsItemText}>Group Info</Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={styles.optionsItem}
              onPress={() => {
                setShowCircleOptions(false);
                setShowGroupSettings(true);
              }}
            >
              <Ionicons name="settings-outline" size={18} color={COLORS.text} />
              <Text style={styles.optionsItemText}>Group Settings</Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={styles.optionsItem}
              onPress={() => {
                setShowCircleOptions(false);
                handleLeaveGroup();
              }}
            >
              <Ionicons name="exit-outline" size={18} color={COLORS.error} />
              <Text style={[styles.optionsItemText, styles.leaveText]}>{leaveGroupLabel}</Text>
            </TouchableOpacity>
          </View>
        </TouchableOpacity>
      </Modal>

      <Modal
        visible={showGroupInfo}
        transparent
        animationType="slide"
        onRequestClose={() => setShowGroupInfo(false)}
      >
        <View style={styles.modalBackdrop}>
          <View style={styles.modalCard}>
            <View style={styles.modalHeader}>
              <TouchableOpacity
                style={styles.groupHeaderLeft}
                onPress={handlePickGroupPhoto}
                disabled={!isCircleAdmin || updatingGroupPhoto}
              >
                <Avatar
                  name={circleInfo?.name || headerTitle}
                  photo={circleInfo?.photo}
                  size={44}
                />
                <View style={styles.groupHeaderTitleWrap}>
                  <Text style={styles.groupHeaderTitle}>Group Info</Text>
                  {isCircleAdmin && (
                    <Text style={styles.groupHeaderHint}>
                      {updatingGroupPhoto ? 'Updating...' : 'Tap icon to change'}
                    </Text>
                  )}
                </View>
              </TouchableOpacity>
              <TouchableOpacity onPress={() => setShowGroupInfo(false)}>
                <Ionicons name="close" size={24} color={COLORS.text} />
              </TouchableOpacity>
            </View>

            <View style={styles.groupSummary}>
              <Text style={styles.groupSummaryTitle}>{circleInfo?.name || headerTitle}</Text>
              <Text style={styles.groupSummarySubtitle}>{circleInfo?.code || 'Group Code unavailable'}</Text>
              <Text style={styles.groupSummaryDescription}>{circleInfo?.members?.length ?? 0} members</Text>
            </View>

            <View style={styles.leaveGroupRow}>
              <TouchableOpacity
                style={styles.leaveGroupAction}
                onPress={handleLeaveGroup}
              >
                <Ionicons name="exit-outline" size={16} color={COLORS.error} />
                <Text style={styles.leaveGroupActionText}>{leaveGroupLabel}</Text>
              </TouchableOpacity>
            </View>

            <Text style={styles.membersTitle}>Members</Text>
            <FlatList
              data={circleInfo?.members || []}
              keyExtractor={(member, index) => `${member?.user_id || 'member'}_${index}`}
              renderItem={({ item }) => (
                <View style={styles.memberItem}>
                  <Ionicons name="person-circle-outline" size={20} color={COLORS.textSecondary} />
                  <View style={styles.memberNameRow}>
                    <Text style={styles.memberName}>{item?.name || 'User'}</Text>
                    {circleAdminIds.includes(item?.user_id) && (
                      <View style={styles.adminBadge}>
                        <Text style={styles.adminBadgeText}>Admin</Text>
                      </View>
                    )}
                  </View>
                  {(isCircleAdmin && item?.user_id !== user?.id) && (
                    <View style={styles.memberActionsRow}>
                      {!circleAdminIds.includes(item?.user_id) && isCircleAdmin && item?.user_id !== user?.id && (
                        <TouchableOpacity
                          style={[styles.makeAdminButton, promotingMemberId === item?.user_id && styles.sendButtonDisabled]}
                          activeOpacity={0.7}
                          hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
                          disabled={promotingMemberId === item?.user_id}
                          onPress={() => handleMakeAdmin(item?.user_id, item?.name)}
                        >
                          <Text style={styles.makeAdminText}>
                            {promotingMemberId === item?.user_id ? 'Promoting...' : 'Make Admin'}
                          </Text>
                        </TouchableOpacity>
                      )}
                      {(isCircleAdmin && item?.user_id !== user?.id) && (
                        <TouchableOpacity
                          style={styles.removeMemberButton}
                          disabled={removingMemberId === item?.user_id}
                          onPress={() => handleConfirmRemoveMember(item?.user_id, item?.name)}
                        >
                          <Ionicons
                            name={removingMemberId === item?.user_id ? 'hourglass-outline' : 'trash'}
                            size={18}
                            color={COLORS.error}
                          />
                        </TouchableOpacity>
                      )}
                    </View>
                  )}
                </View>
              )}
              style={styles.memberList}
              ListEmptyComponent={<Text style={styles.emptyMembersText}>No members found</Text>}
            />

            {isCircleAdmin && (
              <>
                <TouchableOpacity
                  style={[styles.addUserButton, loadingAvailableUsers && styles.disabledAction]}
                  onPress={handleToggleAddUsers}
                  disabled={loadingAvailableUsers}
                >
                  <Ionicons name="person-add-outline" size={18} color={COLORS.primary} />
                  <Text style={styles.addUserButtonText}>
                    {showAddUsers ? 'Hide add users' : 'Add other users'}
                  </Text>
                </TouchableOpacity>

                {showAddUsers && (
                  <View style={styles.availableUsersBox}>
                    {loadingAvailableUsers ? (
                      <ActivityIndicator size="small" color={COLORS.primary} />
                    ) : availableUsers.length ? (
                      <FlatList
                        data={availableUsers}
                        keyExtractor={(userItem) => userItem.id}
                        renderItem={({ item }) => (
                          <View style={styles.availableUserItem}>
                            <View style={styles.availableUserInfo}>
                              <Text style={styles.availableUserName}>{item.name}</Text>
                              <Text style={styles.availableUserSlId}>{item.sl_id}</Text>
                            </View>
                            <TouchableOpacity
                              style={[styles.addUserActionButton, addingMemberId === item.id && styles.sendButtonDisabled]}
                              onPress={() => handleAddUserToCircle(item)}
                              disabled={addingMemberId === item.id}
                            >
                              <Text style={styles.addUserActionText}>{addingMemberId === item.id ? 'Adding...' : 'Add'}</Text>
                            </TouchableOpacity>
                          </View>
                        )}
                        style={styles.availableUsersList}
                      />
                    ) : (
                      <Text style={styles.emptyMembersText}>No non-members available to add.</Text>
                    )}
                  </View>
                )}
              </>
            )}
          </View>
        </View>
      </Modal>

      <Modal
        visible={showGroupSettings}
        transparent
        animationType="slide"
        onRequestClose={() => setShowGroupSettings(false)}
      >
        <View style={styles.modalBackdrop}>
          <View style={styles.modalCard}>
            <View style={styles.modalHeader}>
              <Ionicons name="settings-outline" size={44} color={COLORS.primary} />
              <Text style={styles.modalTitle}>Group Settings</Text>
              <TouchableOpacity onPress={() => setShowGroupSettings(false)}>
                <Ionicons name="close" size={24} color={COLORS.text} />
              </TouchableOpacity>
            </View>

            <View style={styles.groupSettingsSection}>
              <Text style={styles.groupSettingsTitle}>Group Settings</Text>
              <View style={styles.infoRow}>
                {isCircleAdmin ? (
                  <>
                    <TextInput
                      style={styles.infoInput}
                      value={editedGroupName}
                      onChangeText={setEditedGroupName}
                      editable={editingName}
                      placeholder="Group name"
                      placeholderTextColor={COLORS.textLight}
                    />
                    <TouchableOpacity onPress={() => setEditingName((prev) => !prev)}>
                      <Ionicons name="pencil" size={18} color={COLORS.primary} />
                    </TouchableOpacity>
                  </>
                ) : (
                  <View style={styles.staticInfoRow}>
                    <Text style={styles.staticInfoLabel}>Group name</Text>
                    <Text style={styles.staticInfoText}>{circleInfo?.name || headerTitle}</Text>
                  </View>
                )}
              </View>

              <View style={[styles.infoRow, styles.groupSettingsDescriptionRow]}>
                {isCircleAdmin ? (
                  <>
                    <TextInput
                      style={[styles.infoInput, styles.infoDescriptionInput]}
                      value={editedGroupDescription}
                      onChangeText={setEditedGroupDescription}
                      editable={editingDescription}
                      placeholder="Group description"
                      placeholderTextColor={COLORS.textLight}
                      multiline
                    />
                    <TouchableOpacity onPress={() => setEditingDescription((prev) => !prev)}>
                      <Ionicons name="pencil" size={18} color={COLORS.primary} />
                    </TouchableOpacity>
                  </>
                ) : (
                  <View style={styles.staticInfoRow}>
                    <Text style={styles.staticInfoLabel}>Description</Text>
                    <Text style={styles.staticInfoText}>{circleInfo?.description || 'No description'}</Text>
                  </View>
                )}
              </View>

              {isCircleAdmin && (
                <TouchableOpacity
                  style={[styles.saveButton, savingGroupInfo && styles.sendButtonDisabled]}
                  onPress={handleSaveGroupInfo}
                  disabled={savingGroupInfo}
                >
                  <Text style={styles.saveButtonText}>{savingGroupInfo ? 'Saving...' : 'Save'}</Text>
                </TouchableOpacity>
              )}
            </View>
          </View>
        </View>
      </Modal>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: COLORS.background,
  },
  mediaPreviewContainer: {
    padding: SPACING.sm,
    backgroundColor: '#000000',
    borderRadius: BORDER_RADIUS.md,
    marginHorizontal: 12,
    marginVertical: 8,
  },
  mediaPreviewHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 6,
  },
  mediaPreviewLabel: {
    fontSize: 12,
    fontWeight: '700',
    color: '#FFFFFF',
  },
  mediaPreviewClose: {
    padding: 2,
  },
  mediaPreviewImage: {
    width: '100%',
    height: 150,
    borderRadius: BORDER_RADIUS.sm,
  },
  mediaPreviewVideo: {
    width: '100%',
    height: 150,
    borderRadius: BORDER_RADIUS.sm,
  },
  restrictedOverlay: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: 'rgba(255, 255, 255, 0.7)',
    justifyContent: 'center',
    alignItems: 'center',
    zIndex: 10,
  },
  restrictedMessageCard: {
    backgroundColor: COLORS.surface,
    padding: SPACING.xl * 1.5,
    borderRadius: BORDER_RADIUS.xl,
    alignItems: 'center',
    shadowColor: '#000',
    shadowOpacity: 0.15,
    shadowOffset: { width: 0, height: 10 },
    shadowRadius: 20,
    elevation: 8,
    marginHorizontal: SPACING.xl,
    borderWidth: 1,
    borderColor: `${COLORS.warning}30`,
  },
  restrictedMessageText: {
    marginTop: SPACING.sm,
    fontSize: 15,
    color: COLORS.textSecondary,
    textAlign: 'center',
    lineHeight: 22,
  },
  restrictedMessageTitle: {
    fontSize: 20,
    fontWeight: '800',
    color: COLORS.text,
    marginTop: SPACING.md,
    textAlign: 'center',
  },
  restrictedIconContainer: {
    width: 80,
    height: 80,
    borderRadius: 40,
    backgroundColor: `${COLORS.primary}10`,
    justifyContent: 'center',
    alignItems: 'center',
    marginBottom: SPACING.sm,
  },
  restrictedInputContainer: {
    paddingVertical: SPACING.lg,
    paddingHorizontal: SPACING.md,
    backgroundColor: '#F0F0F0',
    borderTopWidth: 1,
    borderTopColor: COLORS.divider,
    alignItems: 'center',
  },
  restrictedInputText: {
    color: COLORS.textSecondary,
    fontSize: 14,
    fontWeight: '500',
    marginLeft: SPACING.xs,
  },
  restrictedInputInner: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: COLORS.background,
    paddingVertical: SPACING.sm,
    paddingHorizontal: SPACING.lg,
    borderRadius: BORDER_RADIUS.full,
    borderWidth: 1,
    borderColor: COLORS.divider,
  },
  loadingContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: COLORS.background,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingBottom: SPACING.sm,
    paddingHorizontal: SPACING.md,
    backgroundColor: COLORS.surface,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.divider,
    zIndex: 10,
  },
  backButton: {
    marginRight: SPACING.md,
  },
  menuButton: {
    marginLeft: SPACING.xs,
    padding: 8,
    minWidth: 44,
    minHeight: 44,
    justifyContent: 'center',
    alignItems: 'center',
  },
  headerInfo: {
    flex: 1,
  },
  headerTitle: {
    fontSize: 22,
    fontWeight: '800',
    color: COLORS.text,
  },
  headerSubtitle: {
    fontSize: 13,
    color: COLORS.textSecondary,
    marginTop: 2,
  },
  headerStatusRow: {
    flexDirection: 'row',
    alignItems: 'center',
    marginTop: 4,
  },
  statusDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: '#3DC07D',
    marginRight: 6,
  },
  headerSubtitleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    marginTop: 2,
  },
  headerShareButton: {
    marginLeft: SPACING.xs,
    paddingHorizontal: 4,
    paddingVertical: 2,
  },
  memberCountRow: {
    flexDirection: 'row',
    alignItems: 'center',
    marginTop: SPACING.xs,
  },
  memberCountText: {
    marginLeft: SPACING.xs,
    fontSize: 12,
    color: COLORS.primary,
    fontWeight: '600',
  },
  membersPanelOverlay: {
    position: 'absolute',
    top: 0,
    bottom: 0,
    left: 0,
    right: 0,
    zIndex: 20,
    flexDirection: 'row',
  },
  membersPanelBackdrop: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.3)',
  },
  membersPanel: {
    width: 300,
    backgroundColor: COLORS.surface,
    borderLeftWidth: 1,
    borderLeftColor: COLORS.divider,
    padding: SPACING.md,
    shadowColor: '#000',
    shadowOffset: { width: -2, height: 0 },
    shadowOpacity: 0.1,
    shadowRadius: 4,
    elevation: 10,
  },
  membersPanelHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: SPACING.sm,
  },
  membersPanelTitle: {
    fontSize: 16,
    fontWeight: '700',
    color: COLORS.text,
  },
  membersList: {
    flexGrow: 0,
  },
  chatContainer: {
    flex: 1,
  },
  messagesList: {
    padding: SPACING.sm,
    paddingBottom: SPACING.xl,
  },
  dateSeparatorContainer: {
    alignItems: 'center',
    marginVertical: SPACING.xs,
  },
  dateSeparator: {
    paddingHorizontal: SPACING.md,
    paddingVertical: 4,
    backgroundColor: COLORS.surface,
    borderRadius: BORDER_RADIUS.full,
    borderWidth: 1,
    borderColor: COLORS.divider,
  },
  dateSeparatorText: {
    fontSize: 12,
    color: COLORS.textSecondary,
    fontWeight: '600',
  },
  messageContainer: {
    flexDirection: 'row',
    marginBottom: 4,
    alignItems: 'flex-end',
  },
  ownMessageContainer: {
    justifyContent: 'flex-end',
  },
  messageBubble: {
    maxWidth: '82%',
    backgroundColor: '#FFFFFF',
    borderRadius: 18,
    paddingVertical: 6,
    paddingHorizontal: 12,
    marginLeft: SPACING.xs,
    borderWidth: 0.5,
    borderColor: '#E5E5E5',
    borderBottomLeftRadius: 4,
    shadowColor: '#000',
    shadowOpacity: 0.03,
    shadowOffset: { width: 0, height: 1 },
    shadowRadius: 1,
    elevation: 1,
  },
  ownMessageBubble: {
    backgroundColor: '#DCF8C6',
    borderRadius: 18,
    paddingVertical: 6,
    paddingHorizontal: 12,
    marginLeft: 0,
    marginRight: 0,
    borderWidth: 0.5,
    borderColor: '#C1E6A8',
    borderBottomRightRadius: 4,
    shadowColor: '#000',
    shadowOpacity: 0.03,
    shadowOffset: { width: 0, height: 1 },
    shadowRadius: 1,
    elevation: 1,
  },
  messageBubblePressed: {
    backgroundColor: '#E0E0E0',
    borderColor: '#D0D0D0',
  },
  senderName: {
    fontSize: 11,
    fontWeight: '600',
    fontFamily: 'Inter_600SemiBold',
    color: '#E65100', // A darker, distinct orange for sender names
    marginBottom: 2,
  },
  messageText: {
    fontSize: 15,
    fontFamily: 'Inter_400Regular',
    color: '#000000',
    lineHeight: 20,
  },
  ownMessageText: {
    color: '#000000',
  },
  timeText: {
    fontSize: 10,
    fontFamily: 'Inter_400Regular',
    color: '#8B959A',
    marginTop: 2,
    alignSelf: 'flex-end',
  },
  ownTimeText: {
    color: '#5B7A4C',
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    paddingVertical: SPACING.xl * 4,
  },
  emptyText: {
    marginTop: SPACING.md,
    fontSize: 14,
    color: COLORS.textSecondary,
    textAlign: 'center',
  },
  inputWrapperContainer: {
    backgroundColor: COLORS.surface,
    borderTopWidth: 1,
    borderTopColor: COLORS.divider,
  },
  inputContainer: {
    flexDirection: 'row',
    alignItems: 'flex-end',
    paddingHorizontal: 12,
    paddingTop: 8,
    paddingBottom: 8,
    backgroundColor: COLORS.surface,
  },
  inputFieldContainer: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#F7F8FA',
    borderRadius: 24,
    borderWidth: 1,
    borderColor: '#E8ECF2',
    paddingHorizontal: 16,
    paddingVertical: Platform.OS === 'ios' ? 8 : 4,
  },
  input: {
    flex: 1,
    fontSize: 16,
    fontFamily: 'Inter_400Regular',
    color: COLORS.text,
    paddingTop: 8,
    paddingBottom: 8,
  },
  attachButton: {
    padding: 4,
    marginLeft: 4,
  },
  attachIconBadge: {
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: '#FFF5E6',
    borderWidth: 1.5,
    borderColor: COLORS.primary,
    justifyContent: 'center',
    alignItems: 'center',
  },
  sendButton: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: COLORS.primary,
    justifyContent: 'center',
    alignItems: 'center',
    marginLeft: 8,
    marginBottom: 2,
  },
  sendButtonDisabled: {
    backgroundColor: '#E8ECF2',
  },
  attachmentButtons: {
    flexDirection: 'row',
    alignItems: 'center',
    marginRight: SPACING.sm,
  },
  attachmentButton: {
    width: 36,
    height: 36,
    borderRadius: 18,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: '#E8F5FF',
    borderWidth: 1,
    borderColor: COLORS.primary,
    marginRight: SPACING.xs,
  },
  attachmentOverlay: {
    position: 'absolute',
    bottom: 60,
    right: 16,
    flexDirection: 'row',
    alignItems: 'flex-end',
    gap: 12,
    backgroundColor: 'rgba(28,28,30,0.92)',
    borderRadius: 24,
    paddingHorizontal: 18,
    paddingVertical: 14,
    shadowColor: '#000',
    shadowOpacity: 0.35,
    shadowOffset: { width: 0, height: 6 },
    shadowRadius: 16,
    elevation: 12,
  },
  attachmentIconCircle: {
    width: 50,
    height: 50,
    borderRadius: 25,
    backgroundColor: 'rgba(255,255,255,0.15)',
    justifyContent: 'center',
    alignItems: 'center',
    marginBottom: 6,
  },
  attachmentOption: {
    alignItems: 'center',
  },
  attachmentOptionText: {
    color: '#fff',
    fontSize: 11,
    fontFamily: 'Inter_500Medium',
    marginTop: 2,
  },
  contactCard: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#F4FAFF',
    padding: SPACING.sm,
    borderRadius: BORDER_RADIUS.md,
    borderWidth: 1,
    borderColor: COLORS.primary,
    marginTop: SPACING.xs,
  },
  contactCardContent: {
    marginLeft: SPACING.sm,
  },
  contactName: {
    fontSize: 14,
    fontWeight: '700',
    color: COLORS.text,
  },
  contactPhone: {
    fontSize: 13,
    color: COLORS.textSecondary,
    marginTop: 2,
  },
  contactModalCard: {
    position: 'absolute',
    left: 16,
    right: 16,
    top: '30%',
    zIndex: 20,
    backgroundColor: COLORS.surface,
    borderRadius: BORDER_RADIUS.lg,
    padding: SPACING.md,
    shadowColor: '#000',
    shadowOpacity: 0.2,
    shadowOffset: { width: 0, height: 8 },
    shadowRadius: 16,
    elevation: 12,
  },
  contactModalHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: SPACING.sm,
  },
  contactModalTitle: {
    fontSize: 16,
    fontWeight: '700',
    color: COLORS.text,
  },
  contactModalBody: {
    marginTop: SPACING.sm,
  },
  contactModalLabel: {
    color: COLORS.textSecondary,
    marginBottom: SPACING.xs,
    marginTop: SPACING.sm,
  },
  contactModalInput: {
    backgroundColor: COLORS.background,
    borderRadius: BORDER_RADIUS.md,
    borderWidth: 1,
    borderColor: COLORS.divider,
    paddingHorizontal: SPACING.md,
    paddingVertical: SPACING.sm,
    color: COLORS.text,
    fontSize: 14,
  },
  contactModalButton: {
    marginTop: SPACING.md,
    backgroundColor: COLORS.primary,
    paddingVertical: SPACING.sm,
    borderRadius: BORDER_RADIUS.md,
    alignItems: 'center',
  },
  contactPickerButton: {
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.primary,
  },
  contactModalButtonText: {
    color: COLORS.textWhite,
    fontWeight: '700',
  },
  contactPickerButtonText: {
    color: COLORS.primary,
    fontWeight: '700',
  },
  phoneContactItem: {
    paddingVertical: SPACING.sm,
    borderBottomWidth: 1,
    borderColor: COLORS.divider,
  },
  phoneContactName: {
    fontSize: 15,
    fontWeight: '700',
    color: COLORS.text,
  },
  phoneContactNumber: {
    fontSize: 13,
    color: COLORS.textSecondary,
    marginTop: SPACING.xs,
  },
  contactModalBackdrop: {
    position: 'absolute',
    top: 0,
    bottom: 0,
    left: 0,
    right: 0,
    backgroundColor: 'rgba(0,0,0,0.45)',
  },
  fullScreenMediaOverlay: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.95)',
    justifyContent: 'center',
    alignItems: 'center',
  },
  fullScreenMediaClose: {
    position: 'absolute',
    top: Platform.OS === 'ios' ? 40 : 24,
    right: 20,
    zIndex: 2,
    padding: 10,
    borderRadius: BORDER_RADIUS.full,
    backgroundColor: 'rgba(0,0,0,0.35)',
  },
  fullScreenMediaImage: {
    width: '100%',
    height: '100%',
  },
  fullScreenMediaVideo: {
    width: '100%',
    height: '100%',
  },
  messageMedia: {
    width: 200,
    height: 140,
    borderRadius: BORDER_RADIUS.lg,
    marginBottom: SPACING.xs,
  },
  messageVideo: {
    width: 200,
    height: 140,
    borderRadius: BORDER_RADIUS.lg,
    marginBottom: SPACING.xs,
  },
  verificationBanner: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: `${COLORS.warning}15`,
    padding: SPACING.md,
    borderTopWidth: 1,
    borderTopColor: `${COLORS.warning}30`,
  },
  verificationText: {
    flex: 1,
    fontSize: 13,
    color: COLORS.warning,
    marginHorizontal: SPACING.sm,
  },
  optionsBackdrop: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.15)',
  },
  optionsMenu: {
    position: 'absolute',
    right: SPACING.md,
    top: 78,
    backgroundColor: COLORS.surface,
    borderRadius: BORDER_RADIUS.md,
    borderWidth: 1,
    borderColor: COLORS.divider,
    minWidth: 170,
    paddingVertical: SPACING.xs,
  },
  optionsItem: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: SPACING.md,
    paddingVertical: SPACING.sm,
  },
  optionsItemText: {
    marginLeft: SPACING.sm,
    color: COLORS.text,
    fontSize: 14,
    fontWeight: '500',
  },
  disabledAction: {
    opacity: 0.45,
  },
  leaveText: {
    color: COLORS.error,
  },
  groupSummary: {
    padding: SPACING.sm,
    backgroundColor: `${COLORS.primary}05`,
    borderRadius: BORDER_RADIUS.md,
    marginBottom: SPACING.md,
  },
  groupSummaryTitle: {
    fontSize: 16,
    fontWeight: '700',
    color: COLORS.text,
  },
  groupSummarySubtitle: {
    fontSize: 12,
    color: COLORS.primary,
    marginTop: SPACING.xs,
  },
  groupSummaryDescription: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginTop: SPACING.xs,
  },
  groupSettingsSection: {
    marginTop: SPACING.lg,
    padding: SPACING.md,
    backgroundColor: COLORS.surface,
    borderRadius: BORDER_RADIUS.lg,
    borderWidth: 1,
    borderColor: COLORS.divider,
  },
  groupSettingsTitle: {
    fontSize: 16,
    fontWeight: '700',
    color: COLORS.text,
    marginBottom: SPACING.sm,
  },
  staticInfoRow: {
    flex: 1,
  },
  staticInfoLabel: {
    fontSize: 12,
    color: COLORS.textSecondary,
    marginBottom: SPACING.xs,
  },
  staticInfoText: {
    fontSize: 14,
    color: COLORS.text,
  },
  groupSettingsDescriptionRow: {
    alignItems: 'flex-start',
  },
  modalBackdrop: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.35)',
    justifyContent: 'flex-end',
  },
  modalCard: {
    backgroundColor: COLORS.surface,
    borderTopLeftRadius: BORDER_RADIUS.xl,
    borderTopRightRadius: BORDER_RADIUS.xl,
    padding: SPACING.md,
    maxHeight: '80%',
  },
  modalHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: SPACING.md,
  },
  groupHeaderLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    flex: 1,
    marginRight: SPACING.sm,
  },
  groupHeaderTitleWrap: {
    marginLeft: SPACING.sm,
    flex: 1,
  },
  groupHeaderTitle: {
    fontSize: 18,
    fontWeight: '700',
    fontFamily: 'Inter_600SemiBold',
    color: COLORS.text,
  },
  groupHeaderHint: {
    marginTop: 2,
    fontSize: 12,
    color: COLORS.primary,
  },
  modalTitle: {
    flex: 1,
    marginLeft: SPACING.sm,
    fontSize: 18,
    fontWeight: '700',
    color: COLORS.text,
  },
  infoRow: {
    flexDirection: 'row',
    alignItems: 'center',
    borderWidth: 1,
    borderColor: COLORS.divider,
    borderRadius: BORDER_RADIUS.md,
    paddingHorizontal: SPACING.sm,
    marginBottom: SPACING.sm,
    backgroundColor: COLORS.background,
  },
  infoInput: {
    flex: 1,
    color: COLORS.text,
    fontSize: 14,
    paddingVertical: SPACING.sm,
  },
  infoDescriptionInput: {
    minHeight: 64,
    textAlignVertical: 'top',
  },
  saveButton: {
    backgroundColor: COLORS.primary,
    borderRadius: BORDER_RADIUS.md,
    alignItems: 'center',
    paddingVertical: SPACING.sm,
    marginBottom: SPACING.md,
  },
  saveButtonText: {
    color: COLORS.textWhite,
    fontWeight: '600',
    fontSize: 14,
  },
  leaveGroupRow: {
    flexDirection: 'row',
    justifyContent: 'flex-end',
    marginBottom: SPACING.md,
  },
  leaveGroupAction: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: SPACING.md,
    paddingVertical: SPACING.xs,
    borderRadius: BORDER_RADIUS.md,
    borderWidth: 1,
    borderColor: `${COLORS.error}40`,
    backgroundColor: `${COLORS.error}10`,
  },
  leaveGroupActionText: {
    marginLeft: SPACING.xs,
    color: COLORS.error,
    fontWeight: '700',
    fontSize: 13,
  },
  membersTitle: {
    fontSize: 15,
    fontWeight: '700',
    color: COLORS.text,
    marginBottom: SPACING.sm,
  },
  memberList: {
    maxHeight: 220,
  },
  memberItem: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: SPACING.sm,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.divider,
  },
  memberNameRow: {
    flexDirection: 'row',
    alignItems: 'center',
    flexWrap: 'wrap',
    marginLeft: SPACING.sm,
  },
  removeMemberButton: {
    marginLeft: SPACING.sm,
    padding: SPACING.xs,
  },
  memberActionsRow: {
    flexDirection: 'row',
    alignItems: 'center',
    marginLeft: 'auto',
  },
  makeAdminButton: {
    paddingHorizontal: SPACING.md,
    paddingVertical: SPACING.sm,
    borderRadius: BORDER_RADIUS.sm,
    backgroundColor: `${COLORS.success}15`,
    borderWidth: 1,
    borderColor: COLORS.success,
    minWidth: 100,
    justifyContent: 'center',
    alignItems: 'center',
  },
  makeAdminText: {
    color: COLORS.success,
    fontSize: 12,
    fontWeight: '700',
  },
  memberName: {
    color: COLORS.text,
    fontSize: 14,
  },
  adminBadge: {
    marginLeft: SPACING.xs,
    paddingHorizontal: SPACING.xs,
    paddingVertical: 2,
    backgroundColor: `${COLORS.primary}20`,
    borderRadius: BORDER_RADIUS.xs,
  },
  adminBadgeText: {
    fontSize: 11,
    color: COLORS.primary,
    fontWeight: '700',
  },
  addUserButton: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: SPACING.sm,
    paddingHorizontal: SPACING.md,
    borderRadius: BORDER_RADIUS.md,
    backgroundColor: `${COLORS.primary}10`,
    borderWidth: 1,
    borderColor: COLORS.primary,
    marginTop: SPACING.sm,
  },
  addUserButtonText: {
    color: COLORS.primary,
    fontWeight: '700',
    marginLeft: SPACING.sm,
  },
  availableUsersBox: {
    marginTop: SPACING.sm,
    padding: SPACING.sm,
    borderRadius: BORDER_RADIUS.md,
    backgroundColor: COLORS.background,
    borderWidth: 1,
    borderColor: COLORS.divider,
  },
  availableUsersList: {
    marginTop: SPACING.xs,
    maxHeight: 220,
  },
  availableUserItem: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingVertical: SPACING.sm,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.divider,
  },
  availableUserInfo: {
    flex: 1,
    marginRight: SPACING.sm,
  },
  availableUserName: {
    color: COLORS.text,
    fontSize: 14,
    fontWeight: '600',
  },
  availableUserSlId: {
    color: COLORS.textSecondary,
    fontSize: 12,
    marginTop: SPACING.xs,
  },
  addUserActionButton: {
    paddingHorizontal: SPACING.sm,
    paddingVertical: SPACING.xs,
    backgroundColor: COLORS.primary,
    borderRadius: BORDER_RADIUS.sm,
  },
  addUserActionText: {
    color: COLORS.textWhite,
    fontSize: 12,
    fontWeight: '700',
  },

  emptyMembersText: {
    textAlign: 'center',
    color: COLORS.textSecondary,
    marginVertical: SPACING.md,
  },
});
const ChatScreenWrapper = () => {
  const { type, id, subgroup, name } = useLocalSearchParams<{
    type: string;
    id: string;
    subgroup?: string;
    name?: string
  }>();

  const filterId = type === 'community' ? `community_${id}_${subgroup}` : id;
  const tableName = type === 'community' ? 'community_messages' : 'chats';
  const filterCol = type === 'community' ? 'community_id' : 'chat_id';

  const EnhancedChat = useMemo(() => withObservables(['id', 'subgroup'], ({ id, subgroup }: any) => ({
    observedMessages: database.get(tableName).query(
      Q.where(filterCol, filterId),
      Q.sortBy('created_at', Q.asc)
    ).observe()
  }))(ChatScreen), [type, id, subgroup, tableName, filterCol, filterId]);

  return <EnhancedChat type={type} id={id} subgroup={subgroup} name={name} />;
};

export default ChatScreenWrapper;
