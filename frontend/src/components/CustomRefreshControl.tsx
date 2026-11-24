import React, { useEffect } from 'react';
import { View, StyleSheet, RefreshControl, Platform, Text, StyleProp, ViewStyle } from 'react-native';
import Animated, {
  useSharedValue,
  useAnimatedStyle,
  withRepeat,
  withTiming,
  withSequence,
  Easing,
  interpolate,
} from 'react-native-reanimated';
import Svg, { Circle } from 'react-native-svg';

// ---------------------------------------------------------------------------
// OmSpinner: Universal, lightweight, background-free spiritual loading spinner
// Compatible drop-in replacement for React Native's ActivityIndicator
// ---------------------------------------------------------------------------
export interface OmSpinnerProps {
  refreshing?: boolean;
  size?: number | 'small' | 'large';
  color?: string;
  ringColor?: string;
  pullProgress?: number; // 0 to 1 pull down progress (Snapchat style)
  style?: StyleProp<ViewStyle>;
}

export const OmSpinner: React.FC<OmSpinnerProps> = React.memo(({
  refreshing = true,
  size = 36,
  color = '#FF6B00',
  ringColor,
  pullProgress,
  style,
}) => {
  const numericSize =
    typeof size === 'number'
      ? size
      : size === 'small'
      ? 22
      : size === 'large'
      ? 44
      : 36;
  const activeRingColor = ringColor || color || '#FF7A00';

  const rotateAnim = useSharedValue(0);
  const pulseAnim = useSharedValue(1);

  // If pullProgress is provided and not actively refreshing
  const isPulling = !refreshing && typeof pullProgress === 'number' && pullProgress > 0;
  const isVisible = refreshing || isPulling;

  useEffect(() => {
    if (refreshing) {
      rotateAnim.value = withRepeat(
        withTiming(1, { duration: 850, easing: Easing.linear }),
        -1,
        false
      );

      pulseAnim.value = withRepeat(
        withSequence(
          withTiming(1.08, { duration: 550, easing: Easing.inOut(Easing.ease) }),
          withTiming(0.94, { duration: 550, easing: Easing.inOut(Easing.ease) })
        ),
        -1,
        true
      );
    } else {
      rotateAnim.value = 0;
      pulseAnim.value = 1;
    }
  }, [refreshing]);

  const strokeWidth = numericSize <= 24 ? 1.8 : 2.5;
  const radius = Math.max(2, (numericSize - (strokeWidth * 2 + 2)) / 2);

  const containerAnimatedStyle = useAnimatedStyle(() => {
    const opacity = isPulling ? Math.min(1, Math.max(0, pullProgress! * 1.2)) : 1;
    const scale = isPulling ? Math.min(1, Math.max(0.1, pullProgress!)) : 1;
    return {
      opacity,
      transform: [{ scale }],
    };
  });

  const ringStyle = useAnimatedStyle(() => {
    const rot = isPulling
      ? `${(pullProgress! * 360).toFixed(0)}deg`
      : `${interpolate(rotateAnim.value, [0, 1], [0, 360])}deg`;
    return {
      transform: [{ rotate: rot }],
    };
  });

  const centerOmStyle = useAnimatedStyle(() => {
    const sc = isPulling ? 1 : pulseAnim.value;
    return {
      transform: [{ scale: sc }],
    };
  });

  if (!isVisible) return null;

  return (
    <Animated.View
      style={[
        styles.omSpinnerContainer,
        {
          width: numericSize,
          height: numericSize,
        },
        containerAnimatedStyle,
        style,
      ]}
    >
      {/* Outer Halo Arc */}
      <Animated.View
        style={[
          styles.ringWrapper,
          {
            width: numericSize,
            height: numericSize,
          },
          ringStyle,
        ]}
      >
        <Svg width={numericSize} height={numericSize} viewBox={`0 0 ${numericSize} ${numericSize}`}>
          {/* Subtle translucent ambient ring */}
          <Circle
            cx={numericSize / 2}
            cy={numericSize / 2}
            r={radius}
            stroke={color}
            strokeWidth={Math.max(1, strokeWidth - 0.8)}
            fill="none"
            opacity={0.25}
          />
          {/* Radiant spinning arc */}
          <Circle
            cx={numericSize / 2}
            cy={numericSize / 2}
            r={radius}
            stroke={activeRingColor}
            strokeWidth={strokeWidth}
            strokeDasharray={`${radius * 2.2} ${radius * 1.5}`}
            strokeLinecap="round"
            fill="none"
          />
        </Svg>
      </Animated.View>

      {/* Center ॐ */}
      <Animated.View style={centerOmStyle}>
        <Text
          style={[
            styles.omText,
            {
              color,
              fontSize: Math.round(numericSize * 0.48),
            },
          ]}
        >
          ॐ
        </Text>
      </Animated.View>
    </Animated.View>
  );
});

// ---------------------------------------------------------------------------
// OmRefreshControl: Suppresses native OS spinners on both iOS and Android
// ---------------------------------------------------------------------------
export const OmRefreshControl: React.FC<
  React.ComponentProps<typeof RefreshControl>
> = ({ style, colors, progressBackgroundColor, tintColor, ...props }) => {
  return (
    <RefreshControl
      tintColor={tintColor || 'transparent'}
      colors={colors || ['transparent']}
      progressBackgroundColor={progressBackgroundColor || 'transparent'}
      progressViewOffset={Platform.OS === 'android' ? -9999 : undefined}
      style={[{ backgroundColor: 'transparent' }, style]}
      {...props}
    />
  );
};

// ---------------------------------------------------------------------------
// Universal Aliases (replaces legacy Instagram spinner & refresh control)
// ---------------------------------------------------------------------------
export const OmPullRefreshIndicator = OmSpinner;
export const InstagramSpinner = OmSpinner;
export const InstagramRefreshControl = OmRefreshControl;

const styles = StyleSheet.create({
  omSpinnerContainer: {
    alignItems: 'center',
    justifyContent: 'center',
    position: 'relative',
  },
  ringWrapper: {
    position: 'absolute',
    top: 0,
    left: 0,
    alignItems: 'center',
    justifyContent: 'center',
  },
  omText: {
    fontWeight: '700',
    textAlign: 'center',
    includeFontPadding: false,
    textShadowColor: 'rgba(0, 0, 0, 0.15)',
    textShadowOffset: { width: 0, height: 1 },
    textShadowRadius: 2,
  },
});
