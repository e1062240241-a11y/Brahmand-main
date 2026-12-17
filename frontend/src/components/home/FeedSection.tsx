import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { View, Text, StyleSheet, Platform, InteractionManager, Dimensions } from 'react-native';
import Reanimated, {
  useSharedValue,
  useAnimatedStyle,
  withSpring,
  withTiming,
  interpolate,
} from 'react-native-reanimated';
import { FlashList } from '@shopify/flash-list';
import { useIsFocused } from 'expo-router';
import { OmSpinner, OmRefreshControl } from '../CustomRefreshControl';
import PostFeedCard from '../PostFeedCard';
import HomeFeedTabs, { HOME_FEED_TABS_HEIGHT } from '../HomeFeedTabs';
import { useFeedStore } from '../../store/feedStore';
import { useFeedOptimizationStore } from '../../store/feedOptimizationStore';
import { getHomeFeed } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { useTranslation } from '../../utils/i18n';
const SafeFlashList = FlashList as any;

const { width: SCREEN_WIDTH } = Dimensions.get('window');
const FEED_PAGE_SIZE = 10;

type FeedSectionProps = {
  user: any;
  onLikePost: (post: any) => void;
  onOpenComment: (post: any) => void;
  onOpenProfile: (post: any) => void;
  onPostMenu: (post: any) => void;
  onRepost: (post: any) => void;
  onShare: (post: any) => void;
  scrollRef: React.RefObject<any>;
  onScroll?: (event: any) => void;
  homeHeader: React.ReactElement | null;
  onRefresh: () => Promise<void>;
  isRefreshing: boolean;
  blockedUserSet: Set<string>;
  blockedByMeUserSet: Set<string>;
};

const FeedSection: React.FC<FeedSectionProps> = ({
  user,
  onLikePost,
  onOpenComment,
  onOpenProfile,
  onPostMenu,
  onRepost,
  onShare,
  scrollRef,
  onScroll,
  homeHeader,
  onRefresh,
  isRefreshing,
  blockedUserSet,
  blockedByMeUserSet,
}) => {
  const isFocused = useIsFocused();
  const { t } = useTranslation();
  const activeTab = useFeedStore(state => state.activeTab);
  const setActiveTab = useFeedStore(state => state.setActiveTab);
  const tabFeeds = useFeedStore(state => state.tabFeeds);
  const setTabFeed = useFeedStore(state => state.setTabFeed);
  const { ensureQuality } = useFeedOptimizationStore();

  const [feedPosts, setFeedPosts] = useState<any[]>([]);
  const [loadingFeed, setLoadingFeed] = useState(false);
  const [loadingMoreFeed, setLoadingMoreFeed] = useState(false);
  const [activePostId, setActivePostId] = useState<string | null>(null);
  const [focusTrigger, setFocusTrigger] = useState(0);

  const currentFeed = tabFeeds[activeTab] || { posts: [], offset: 0, hasMore: true, lastFetched: 0 };
  const rawFeedPosts = currentFeed.posts;
  const feedOffset = currentFeed.offset;
  const hasMoreFeed = currentFeed.hasMore;

  const activePostIndexRef = useRef(0);
  const postOffsetsRef = useRef<Record<string, number>>({});
  const postHeightsRef = useRef<Record<string, number>>({});

  const onViewableItemsChangedRef = useRef(({ viewableItems }: any) => {
    if (viewableItems && viewableItems.length > 0) {
      const index = viewableItems[0]?.index;
      if (typeof index === 'number') {
        activePostIndexRef.current = index;
      }

      const valid = viewableItems.filter((v: any) => v.isViewable && v.item?.id && v.item.type !== 'empty');
      if (valid.length > 0) {
        const newId = String(valid[0].item.id);
        setActivePostId(prev => prev === newId ? prev : newId);
      } else {
        setActivePostId(null);
      }
    } else {
      setActivePostId(null);
    }
  });

  // Process feed posts with blocking filtering and deterministic shuffle
  useEffect(() => {
    let isActive = true;

    const task = InteractionManager.runAfterInteractions(() => {
      if (!isActive) return;

      let videos: any[] = [];
      let images: any[] = [];
      // Find top official Brahmand post if present at position 0 of raw feed
      let topOfficialPost: any = null;
      let nonTopOfficialPostsCount = 0;

      // Single pass for filtering and splitting (O(N))
      for (let i = 0; i < rawFeedPosts.length; i++) {
        const post = rawFeedPosts[i];
        if (post?.type === 'community_discover_card') {
          continue;
        }

        const uid = post?.user_id || post?.creator_id || post?.creator?.id || post?.sender_id;

        if (uid) {
          const uidStr = String(uid);
          if (blockedUserSet.has(uidStr) || blockedByMeUserSet.has(uidStr)) {
            continue;
          }
        }

        const isOfficialOrBrahmand = Boolean(
          post?.is_official === true ||
          String(post?.username || '').toLowerCase() === 'brahmand'
        );

        // If this is the very first official post and it's near/at the top, reserve it for position 0
        if (isOfficialOrBrahmand) {
          if (!topOfficialPost && i === 0) {
            topOfficialPost = post;
            continue;
          } else {
            // "sirf first post hi brahmand show hona chahiy next nhi dusre user ka hona chahiye"
            // Drop any additional Brahmand posts so subsequent posts are only from other users
            continue;
          }
        }

        const mediaUrl = post?.media_url || post?.mediaUrl || post?.image_url || post?.imageUrl || post?.image || '';
        const mediaType = String(post?.media_type || post?.mediaType || post?.type || '').toLowerCase();
        const isVideo = mediaType.startsWith('video') || /\.(mp4|mov|m4v|webm)(\?|$)/i.test(mediaUrl);

        if (isVideo) {
          videos.push(post);
        } else {
          images.push(post);
        }
      }

      // Deterministically shuffle/rotate videos and images when the tab is refocused
      if (focusTrigger > 0) {
        const shuffle = (array: any[], seed: number) => {
          const arr = [...array];
          let m = arr.length;
          while (m) {
            const i = Math.floor(Math.abs(Math.sin(seed + m)) * m);
            m--;
            const t = arr[m];
            arr[m] = arr[i];
            arr[i] = t;
          }
          return arr;
        };
        videos = shuffle(videos, focusTrigger);
        images = shuffle(images, focusTrigger + 13);
      }

      const arranged: any[] = [];
      if (topOfficialPost) {
        arranged.push(topOfficialPost);
      }

      let videoIndex = 0;
      let imageIndex = 0;
      let alternate = 0;

      while (videoIndex < videos.length || imageIndex < images.length) {
        if (videoIndex < videos.length) {
          arranged.push(videos[videoIndex++]);
        }

        // Alternate between 2 and 3 images below the video
        const imgCount = alternate % 2 === 0 ? 3 : 2;
        alternate++;

        for (let i = 0; i < imgCount; i++) {
          if (imageIndex < images.length) {
            arranged.push(images[imageIndex++]);
          }
        }
      }

      if (isActive) {
        setFeedPosts(arranged);
      }
    });

    return () => {
      isActive = false;
      task.cancel();
    };
  }, [rawFeedPosts, blockedUserSet, blockedByMeUserSet, focusTrigger]);

  const loadFeedPosts = useCallback(async (offset: number = 0, append: boolean = false, tabOverride?: string) => {
    const tabToLoad = tabOverride || useFeedStore.getState().activeTab;

    if (tabToLoad === 'jyotish') {
      return;
    }

    if (!useAuthStore.getState().token) {
      setLoadingFeed(false);
      setLoadingMoreFeed(false);
      return;
    }

    const cached = useFeedStore.getState().tabFeeds[tabToLoad];
    const hasCache = cached && cached.posts && cached.posts.length > 0;

    if (append) {
      setLoadingMoreFeed(true);
    } else {
      if (!hasCache) {
        setLoadingFeed(true);
      }
    }

    try {
      console.log(`[FeedSection] Fetching from API: /feed/home?tab=${tabToLoad}&offset=${offset}`);
      const response = await getHomeFeed(FEED_PAGE_SIZE, offset ? String(offset) : '', tabToLoad);
      console.log(`[FeedSection] API response received for ${tabToLoad}`);
      const payload = response.data;
      let incomingItems = Array.isArray(payload)
        ? payload
        : (Array.isArray(payload?.items) ? payload.items : []);

      console.log(`[FeedSection] Loaded ${incomingItems.length} items for ${tabToLoad}`);

      setTabFeed(tabToLoad, {
        posts: append ? [...(cached?.posts || []), ...incomingItems] : incomingItems,
        offset: offset + incomingItems.length,
        hasMore: payload?.has_more ?? (incomingItems.length === FEED_PAGE_SIZE),
        lastFetched: Date.now(),
      });
    } catch (error) {
      console.warn('[FeedSection] Failed to load feed:', error);
      if (!append) {
        setTabFeed(tabToLoad, {
          posts: [],
          offset: 0,
          hasMore: false,
          lastFetched: Date.now(),
        });
      }
    } finally {
      setLoadingFeed(false);
      setLoadingMoreFeed(false);
    }
  }, [setTabFeed]);

  // Load feed when tab changes
  const authToken = useAuthStore((state) => state.token);
  useEffect(() => {
    if (!authToken) return;
    const cached = tabFeeds[activeTab];
    const nowTime = Date.now();
    const isStale = !cached || cached.lastFetched === 0 || (nowTime - cached.lastFetched > 900000); // 15 minutes stale
    if (isStale) {
      loadFeedPosts(0, false, activeTab);
    }
  }, [activeTab, authToken, loadFeedPosts, tabFeeds]);

  // Seed the feed from WatermelonDB cache so the feed shows instantly on app
  // reopen instead of flashing an empty state and blocking on the network (for_you only).
  const loadCachedFeedFromDatabase = useCallback(async (tab: string) => {
    if (Platform.OS === 'web' || tab !== 'for_you') return;
    try {
      const { database } = require('../../database');
      const { Q } = require('@nozbe/watermelondb');
      const feedCollection = database.get('feeds');
      const records = await feedCollection.query(Q.sortBy('created_at', Q.desc)).fetch();
      if (!records || records.length === 0) return;

      const cachedPosts = records.map((r: any) => ({
        id: r.id,
        user_id: r.userId,
        username: r.username,
        user_photo: r.userPhoto,
        media_url: r.mediaUrl,
        media_type: r.mediaType,
        caption: r.caption,
        likes_count: r.likesCount,
        comments_count: r.commentsCount,
        liked_by_me: r.likedByMe,
        created_at: r.createdAt,
      }));

      const cached = useFeedStore.getState().tabFeeds[tab];
      const hasCache = cached && cached.posts && cached.posts.length > 0;
      if (!hasCache) {
        setTabFeed(tab, {
          posts: cachedPosts,
          offset: cachedPosts.length,
          hasMore: true,
          lastFetched: Date.now(),
        });
      }
    } catch (err) {
      console.warn('[FeedSection] Failed to read cached feed from DB:', err);
    }
  }, [setTabFeed]);

  useEffect(() => {
    if (Platform.OS === 'web' || activeTab !== 'for_you') return;
    const cached = useFeedStore.getState().tabFeeds[activeTab];
    const hasCache = cached && cached.posts && cached.posts.length > 0;
    if (!hasCache) {
      loadCachedFeedFromDatabase(activeTab);
    }
  }, [activeTab, loadCachedFeedFromDatabase]);

  // Ensure quality map is initialized for any newly appended posts
  useEffect(() => {
    feedPosts.forEach((post, index) => {
      const postId = String(post?.id || post?.media_url || index);
      ensureQuality(postId, index);
    });
  }, [feedPosts, ensureQuality]);

  const renderFeedPost = useCallback(({ item, index }: { item: any; index: number }) => {
    if (item.type === 'empty') {
      return (
        <View style={styles.emptyFeed}>
          {loadingFeed ? (
            <OmSpinner size="large" color="#FF7A00" />
          ) : (
            <Text style={styles.emptyFeedText}>
              {/* 🧡 Engagement: Reframed bland empty feed text to warm, devotional Hindi primary copy with English fallback */}
              {/* Lever: Reframing (Emotional Copy) + Community Belonging (Satsang) */}
              {/* Why: Reframing "Not following anyone" to inviting users to connect with saints and devotees deepens spiritual belonging */}
              {/* UI: Text-only change, zero structural or visual components added */}
              {activeTab === 'following'
                ? (t('language') === 'hi'
                  ? 'अभी तक किसी का अनुसरण नहीं किया है — संतों व भक्तों से जुड़ें'
                  : 'Not following anyone yet — connect with sacred devotees')
                : (t('language') === 'hi'
                  ? 'कोई पोस्ट नहीं — पहला विचार साझा करें'
                  : 'No posts yet — share your first thought')}
            </Text>
          )}
        </View>
      );
    }

    const distanceFromActive = Math.abs(index - activePostIndexRef.current);
    const isActive = String(item.id) === activePostId;
    const currentUserId = user?.id;
    return (
      <View style={{ marginBottom: 0 }}>
        <PostFeedCard
          post={item}
          distanceFromActive={distanceFromActive}
          onLike={onLikePost}
          onComment={onOpenComment}
          onShare={onShare}
          onRepost={onRepost}
          onUserPress={onOpenProfile}
          onPostMenuPress={onPostMenu}
          postMenuType={item?.user_id === currentUserId ? 'delete' : 'report'}
          isActive={isActive}
          isFocused={isFocused}
          theme="dark"
          isBlackBackground={true}
          isFirstReel={index === 0}
        />
      </View>
    );
  }, [activePostId, user, onLikePost, onOpenComment, onOpenProfile, onPostMenu, onRepost, onShare, loadingFeed, isFocused]);

  const overrideItemLayout = useCallback((layout: { span?: number; size?: number }, item: any) => {
    if (!item || item.type === 'empty') {
      layout.size = 200;
      return;
    }
    const availableWidth = SCREEN_WIDTH - 32;
    if (item.media_width && item.media_height && item.media_width > 0) {
      const aspectRatio = item.media_height / item.media_width;
      const mediaHeight = Math.min(availableWidth * aspectRatio, 550);
      layout.size = Math.round(mediaHeight + 160);
    } else if (item.media_url || item.image_url || item.video_url || item.media_urls?.length) {
      layout.size = 480;
    } else {
      layout.size = 220;
    }
  }, []);

  const androidRefreshAnim = useSharedValue(0);

  useEffect(() => {
    if (Platform.OS === 'android') {
      if (isRefreshing) {
        androidRefreshAnim.value = withSpring(1, { damping: 16, stiffness: 120 });
      } else {
        androidRefreshAnim.value = withTiming(0, { duration: 250 });
      }
    }
  }, [isRefreshing, androidRefreshAnim]);

  const androidRefreshAnimatedStyle = useAnimatedStyle(() => ({
    height: interpolate(androidRefreshAnim.value, [0, 1], [0, 52]),
    opacity: interpolate(androidRefreshAnim.value, [0, 0.4, 1], [0, 0.5, 1]),
  }));

  const [pullProgress, setPullProgress] = useState(0);

  const handleScroll = useCallback((event: any) => {
    // Call parent onScroll (which handles tab bar hiding)
    if (onScroll) {
      onScroll(event);
    }

    const yOffset = event?.nativeEvent?.contentOffset?.y || 0;
    if (yOffset < 0) {
      // User is pulling down (overscrolling)
      const pullDist = -yOffset;
      const progress = Math.min(1, Math.max(0, pullDist / 65));
      setPullProgress(progress);
    } else {
      if (pullProgress !== 0) {
        setPullProgress(0);
      }
    }
  }, [onScroll, pullProgress]);

  // Reset pullProgress when refresh state changes
  useEffect(() => {
    if (isRefreshing) {
      setPullProgress(0);
    }
  }, [isRefreshing]);

  const listHeader = useMemo(() => {
    if (Platform.OS === 'android') {
      return (
        <View style={styles.headerWrapper}>
          <Reanimated.View
            style={[
              styles.androidRefreshContainer,
              androidRefreshAnimatedStyle,
            ]}
          >
            <OmSpinner refreshing={isRefreshing} size={36} />
          </Reanimated.View>
          {homeHeader}
        </View>
      );
    }

    // iOS: Native rubber-band overscroll gap
    // OmSpinner scales and rotates as user pulls down, then continuously spins when isRefreshing is true
    return (
      <View style={styles.headerWrapper}>
        <View style={styles.omHeaderContainer}>
          <OmSpinner
            refreshing={isRefreshing}
            pullProgress={pullProgress}
            size={36}
          />
        </View>
        {homeHeader}
      </View>
    );
  }, [homeHeader, isRefreshing, androidRefreshAnim, pullProgress]);

  return (
    <View style={{ flex: 1 }}>
      <SafeFlashList
        ref={scrollRef}
        data={feedPosts.length > 0 ? feedPosts : [{ type: 'empty' }]}
        renderItem={renderFeedPost}
        getItemType={(item: any) => {
          if (item?.type === 'empty') return 'empty';
          return 'post';
        }}
        keyExtractor={(item: any, index: number) => item.type === 'empty' ? 'empty' : String(item.id || index)}
        extraData={activePostId}
        overrideItemLayout={overrideItemLayout}
        viewabilityConfig={{ itemVisiblePercentThreshold: 60, minimumViewTime: 250 }}
        onViewableItemsChanged={onViewableItemsChangedRef.current}
        onScroll={handleScroll}
        scrollEventThrottle={16}
        drawDistance={1000}
        removeClippedSubviews={Platform.OS === 'android'}
        ListHeaderComponent={listHeader}
        onEndReached={() => {
          if (!hasMoreFeed || loadingMoreFeed) return;
          loadFeedPosts(feedOffset, true, activeTab);
        }}
        refreshControl={
          <OmRefreshControl
            refreshing={isRefreshing}
            onRefresh={onRefresh}
          />
        }
      />
    </View>
  );
};

const styles = StyleSheet.create({
  headerWrapper: {
    overflow: 'visible',
  },
  omHeaderContainer: {
    height: 48,
    marginTop: -48,
    alignItems: 'center',
    justifyContent: 'center',
  },
  androidRefreshContainer: {
    overflow: 'hidden',
    alignItems: 'center',
    justifyContent: 'center',
    width: '100%',
  },
  emptyFeed: {
    padding: 40,
    alignItems: 'center',
    justifyContent: 'center',
  },
  emptyFeedText: {
    color: '#666',
    fontSize: 16,
  },
});

export default FeedSection;
