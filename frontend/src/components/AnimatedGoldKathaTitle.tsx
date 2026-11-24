import React, { useEffect } from 'react';
import { Dimensions } from 'react-native';
import Animated, {
  useSharedValue,
  useAnimatedStyle,
  withRepeat,
  withSequence,
  withTiming,
  interpolate,
} from 'react-native-reanimated';

const { width: SCREEN_WIDTH } = Dimensions.get('window');

interface AnimatedGoldKathaTitleProps {
  title: string;
}

/* Devotional Banner Title Stack:
 * #1 Animated Gold-Gradient Text + #4 Layered Text-Shadow Glow + #10 Subtle Breathing Animation + #8 Clamp Sizing
 */
export const AnimatedGoldKathaTitle = React.memo(({ title }: AnimatedGoldKathaTitleProps) => {
  const breatheAnim = useSharedValue(0);

  useEffect(() => {
    breatheAnim.value = withRepeat(
      withSequence(
        withTiming(1, { duration: 1800 }),
        withTiming(0, { duration: 1800 })
      ),
      -1,
      false
    );
  }, []);

  const containerStyle = useAnimatedStyle(() => ({
    transform: [{ scale: interpolate(breatheAnim.value, [0, 1], [1, 1.035]) }],
  }));

  const textAnimatedStyle = useAnimatedStyle(() => ({
    opacity: interpolate(breatheAnim.value, [0, 1], [0.65, 1]),
  }));

  // Clamp() Sizing (#8): responsive font size bounded between 22px and 28px
  const fontSize = Math.min(Math.max(SCREEN_WIDTH * 0.062, 22), 28);

  return (
    <Animated.View
      style={[
        {
          alignItems: 'center',
          justifyContent: 'center',
        },
        containerStyle,
      ]}
    >
      {/* Layered Text-Shadow Glow Background (#4) */}
      <Animated.Text
        style={[
          {
            fontSize,
            fontWeight: '800',
            color: '#8B4513',
            textShadowColor: 'rgba(255, 215, 0, 0.85)',
            textShadowOffset: { width: 0, height: 1 },
            textShadowRadius: 10,
            textAlign: 'center',
            letterSpacing: 0.6,
          },
          textAnimatedStyle,
        ]}
      >
        {title}
      </Animated.Text>
    </Animated.View>
  );
});
