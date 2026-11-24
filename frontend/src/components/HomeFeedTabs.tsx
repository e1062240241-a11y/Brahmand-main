import React, { useCallback, useEffect } from 'react';
import { StyleSheet, Text, Pressable, View, Platform, LayoutChangeEvent } from 'react-native';
import Reanimated, {
  useSharedValue,
  useAnimatedStyle,
  withSpring,
  interpolate,
} from 'react-native-reanimated';
import { useTranslation } from '../utils/i18n';

export const HOME_FEED_TABS_HEIGHT = 52;

type HomeFeedTabsProps = {
  activeTab: string;
  onTabChange: (tab: string) => void;
};

const ANDROID_RIPPLE_CONFIG = { color: 'rgba(255, 107, 0, 0.15)', borderless: false };

/**
 * HomeFeedTabs
 *
 * Runs tab indicator sliding completely on the UI thread via Reanimated!
 */
const HomeFeedTabs = React.memo(function HomeFeedTabs({ activeTab, onTabChange }: HomeFeedTabsProps) {
  const { t } = useTranslation();
  const isHindi = t('language') === 'hi';

  const tabIndex = activeTab === 'following' ? 1 : activeTab === 'trending' ? 2 : 0;
  const activeTabAnim = useSharedValue(tabIndex);
  const containerWidth = useSharedValue(0);

  useEffect(() => {
    activeTabAnim.value = withSpring(tabIndex, {
      damping: 18,
      stiffness: 140,
    });
  }, [tabIndex, activeTabAnim]);

  const onLayout = useCallback((e: LayoutChangeEvent) => {
    containerWidth.value = e.nativeEvent.layout.width;
  }, [containerWidth]);

  const indicatorStyle = useAnimatedStyle(() => {
    const tabW = containerWidth.value / 3;
    const translateX = activeTabAnim.value * tabW;
    return {
      width: tabW > 0 ? tabW : '33.333%',
      transform: [{ translateX }],
    };
  });

  const handleForYou = useCallback(() => {
    onTabChange('for_you');
  }, [onTabChange]);

  const handleFollowing = useCallback(() => {
    onTabChange('following');
  }, [onTabChange]);

  const handleTrending = useCallback(() => {
    onTabChange('trending');
  }, [onTabChange]);

  return (
    <View style={styles.feedTabs} accessibilityRole="tablist" onLayout={onLayout}>
      <Pressable
        accessibilityRole="tab"
        accessibilityState={{ selected: activeTab === 'for_you' }}
        style={({ pressed }) => [
          styles.tabBtn,
          pressed && Platform.OS === 'ios' && styles.iosPressed,
        ]}
        android_ripple={ANDROID_RIPPLE_CONFIG}
        onPress={handleForYou}
      >
        <Text style={[styles.tabText, activeTab === 'for_you' && styles.activeTabText]}>
          {isHindi ? 'आपके लिए' : 'For You'}
        </Text>
      </Pressable>
      
      <Pressable
        accessibilityRole="tab"
        accessibilityState={{ selected: activeTab === 'following' }}
        style={({ pressed }) => [
          styles.tabBtn,
          pressed && Platform.OS === 'ios' && styles.iosPressed,
        ]}
        android_ripple={ANDROID_RIPPLE_CONFIG}
        onPress={handleFollowing}
      >
        <Text style={[styles.tabText, activeTab === 'following' && styles.activeTabText]}>
          {isHindi ? 'फ़ॉलो कर रहे हैं' : 'Following'}
        </Text>
      </Pressable>

      <Pressable
        accessibilityRole="tab"
        accessibilityState={{ selected: activeTab === 'trending' }}
        style={({ pressed }) => [
          styles.tabBtn,
          pressed && Platform.OS === 'ios' && styles.iosPressed,
        ]}
        android_ripple={ANDROID_RIPPLE_CONFIG}
        onPress={handleTrending}
      >
        <Text style={[styles.tabText, activeTab === 'trending' && styles.activeTabText]}>
          {isHindi ? 'ट्रेंडिंग' : 'Trending'}
        </Text>
      </Pressable>

      {/* Reanimated Indicator bar on UI thread */}
      <Reanimated.View style={[styles.indicator, indicatorStyle]} pointerEvents="none" />
    </View>
  );
});

const styles = StyleSheet.create({
  feedTabs: {
    height: HOME_FEED_TABS_HEIGHT,
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#FFFFFF',
    borderBottomWidth: 1,
    borderBottomColor: '#F0F0F0',
    position: 'relative',
  },
  tabBtn: {
    flex: 1,
    height: HOME_FEED_TABS_HEIGHT,
    justifyContent: 'center',
    alignItems: 'center',
  },
  indicator: {
    position: 'absolute',
    bottom: 0,
    left: 0,
    height: 3,
    backgroundColor: '#FF6B00',
    borderRadius: 1.5,
  },
  iosPressed: {
    opacity: 0.7,
  },
  tabText: {
    color: '#666',
    fontSize: 15,
    fontWeight: '700',
  },
  activeTabText: {
    color: '#FF6B00',
    fontWeight: '900',
  },
});

export default HomeFeedTabs;
