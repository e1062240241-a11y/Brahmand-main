import React, { useRef, useCallback } from 'react';
import {
  Platform,
  Pressable,
  StyleSheet,
  View,
  ViewStyle,
  StyleProp,
} from 'react-native';
import Animated, {
  useSharedValue,
  useAnimatedStyle,
  withTiming,
  Easing,
} from 'react-native-reanimated';

interface SubtleJoinButtonProps {
  onPress?: () => void;
  style?: StyleProp<ViewStyle>;
  children: React.ReactNode;
}

const ANDROID_RIPPLE_CONFIG = {
  color: 'rgba(255, 107, 0, 0.22)',
  borderless: false,
  foreground: true,
};

export const SubtleJoinButton = React.memo(({ onPress, style, children }: SubtleJoinButtonProps) => {
  const scale = useSharedValue(1);
  const isPressingRef = useRef(false);

  const handlePressIn = useCallback(() => {
    scale.value = withTiming(0.95, { duration: 70, easing: Easing.out(Easing.quad) });
  }, [scale]);

  const handlePressOut = useCallback(() => {
    scale.value = withTiming(1, { duration: 100, easing: Easing.out(Easing.quad) });
  }, [scale]);

  const handlePress = useCallback(() => {
    if (isPressingRef.current) return;
    isPressingRef.current = true;
    try {
      onPress?.();
    } finally {
      setTimeout(() => {
        isPressingRef.current = false;
      }, 800);
    }
  }, [onPress]);

  const animatedStyle = useAnimatedStyle(() => ({
    transform: [{ scale: scale.value }],
  }));

  const getStyle = useCallback(
    ({ pressed }: { pressed: boolean }) => [
      styles.exactJoinBtn,
      Platform.OS === 'ios' && pressed && styles.iosPressed,
    ],
    []
  );

  return (
    <Animated.View style={[animatedStyle, style]}>
      <Pressable
        onPressIn={handlePressIn}
        onPressOut={handlePressOut}
        onPress={handlePress}
        android_ripple={ANDROID_RIPPLE_CONFIG}
        style={getStyle}
      >
        <View
          pointerEvents="none"
          style={styles.contentContainer}
        >
          {children}
        </View>
      </Pressable>
    </Animated.View>
  );
});

SubtleJoinButton.displayName = 'SubtleJoinButton';

const styles = StyleSheet.create({
  exactJoinBtn: {
    backgroundColor: '#FFF',
    height: 32,
    borderRadius: 16,
    flexDirection: 'row',
    alignItems: 'center',
    elevation: 2,
    justifyContent: 'center',
    overflow: 'hidden',
  },
  iosPressed: {
    backgroundColor: 'rgba(255, 243, 230, 0.95)',
  },
  contentContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
  },
});

export default SubtleJoinButton;
