import { useRef, useCallback } from 'react';
import { NativeSyntheticEvent, NativeScrollEvent } from 'react-native';
import { useAnimatedScrollHandler, useSharedValue, runOnJS, withSpring } from 'react-native-reanimated';
import { useTabBar } from '../contexts/TabBarContext';

/**
 * A custom hook to hide/show the bottom tab-bar when scrolling.
 * @param threshold The scroll distance in pixels required to trigger a change in tab-bar visibility.
 */
export function useScrollToHideTabBar(threshold = 12) {
  const { tabBarTranslateY, isVisible } = useTabBar();
  const lastOffsetY = useRef(0);
  const accumulatedDelta = useRef(0);
  const scrollDirection = useRef<'up' | 'down' | null>(null);

  const onScroll = useCallback((event: NativeSyntheticEvent<NativeScrollEvent>) => {
    const currentOffsetY = event.nativeEvent.contentOffset.y;

    // Always show the tab-bar when scrolled to the very top (or bouncing)
    if (currentOffsetY <= 10) {
      if (!isVisible.current) {
        tabBarTranslateY.value = withSpring(0, { damping: 18, stiffness: 140 });
        isVisible.current = true;
      }
      lastOffsetY.current = currentOffsetY;
      accumulatedDelta.current = 0;
      scrollDirection.current = null;
      return;
    }

    const delta = currentOffsetY - lastOffsetY.current;
    lastOffsetY.current = currentOffsetY;

    // Ignore tiny subpixel noise
    if (Math.abs(delta) < 0.5) return;

    const currentDir = delta > 0 ? 'down' : 'up';

    if (scrollDirection.current !== currentDir) {
      // Direction flipped, reset accumulated delta to current step
      scrollDirection.current = currentDir;
      accumulatedDelta.current = Math.abs(delta);
    } else {
      // Accumulate movement in the same direction
      accumulatedDelta.current += Math.abs(delta);
    }

    if (accumulatedDelta.current >= threshold) {
      if (currentDir === 'down') {
        if (isVisible.current) {
          tabBarTranslateY.value = withSpring(150, { damping: 18, stiffness: 140 });
          isVisible.current = false;
        }
      } else {
        if (!isVisible.current) {
          tabBarTranslateY.value = withSpring(0, { damping: 18, stiffness: 140 });
          isVisible.current = true;
        }
      }
    }
  }, [tabBarTranslateY, isVisible, threshold]);

  return onScroll;
}

/**
 * Reanimated worklet hook to hide/show the bottom tab-bar on the UI thread during scrolling.
 */
export function useUIThreadScrollToHideTabBar(threshold = 12) {
  const { tabBarTranslateY, showTabBar, hideTabBar } = useTabBar();
  const lastOffsetY = useSharedValue(0);
  const accumulatedDelta = useSharedValue(0);
  const scrollDirection = useSharedValue(0); // 1 = down, -1 = up

  return useAnimatedScrollHandler({
    onScroll: (event) => {
      'worklet';
      const currentOffsetY = event.contentOffset.y;

      // Always show the tab-bar when scrolled to the very top (or bouncing)
      if (currentOffsetY <= 10) {
        tabBarTranslateY.value = withSpring(0, { damping: 18, stiffness: 140 });
        runOnJS(showTabBar)();
        lastOffsetY.value = currentOffsetY;
        accumulatedDelta.value = 0;
        scrollDirection.value = 0;
        return;
      }

      const delta = currentOffsetY - lastOffsetY.value;
      lastOffsetY.value = currentOffsetY;

      // Ignore tiny subpixel noise
      if (Math.abs(delta) < 0.5) return;

      const currentDir = delta > 0 ? 1 : -1;

      if (scrollDirection.value !== currentDir) {
        // Direction flipped, reset accumulated delta to current step
        scrollDirection.value = currentDir;
        accumulatedDelta.value = Math.abs(delta);
      } else {
        // Accumulate movement in the same direction
        accumulatedDelta.value += Math.abs(delta);
      }

      if (accumulatedDelta.value >= threshold) {
        if (currentDir === 1) {
          tabBarTranslateY.value = withSpring(150, { damping: 18, stiffness: 140 });
          runOnJS(hideTabBar)();
        } else {
          tabBarTranslateY.value = withSpring(0, { damping: 18, stiffness: 140 });
          runOnJS(showTabBar)();
        }
      }
    },
  });
}
