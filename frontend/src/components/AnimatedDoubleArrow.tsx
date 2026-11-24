import React, { useEffect } from 'react';
import { StyleSheet } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import Animated, {
  useSharedValue,
  useAnimatedStyle,
  withRepeat,
  withSequence,
  withTiming,
  withDelay,
  Easing,
} from 'react-native-reanimated';

interface AnimatedDoubleArrowProps {
  color?: string;
  size?: number;
}

export const AnimatedDoubleArrow = React.memo(({
  color = '#FF7B00',
  size = 11,
}: AnimatedDoubleArrowProps) => {
  const transX1 = useSharedValue(0);
  const opacity1 = useSharedValue(0.65);
  const transX2 = useSharedValue(0);
  const opacity2 = useSharedValue(0.65);

  useEffect(() => {
    // Chevron 1: subtle nudge forward + opacity glow, return, rest (UI thread)
    transX1.value = withRepeat(
      withSequence(
        withTiming(4, { duration: 320, easing: Easing.out(Easing.cubic) }),
        withTiming(0, { duration: 320, easing: Easing.inOut(Easing.quad) }),
        withDelay(1200, withTiming(0, { duration: 0 }))
      ),
      -1,
      false
    );

    opacity1.value = withRepeat(
      withSequence(
        withTiming(1, { duration: 250 }),
        withTiming(0.65, { duration: 320, easing: Easing.inOut(Easing.quad) }),
        withDelay(1200, withTiming(0.65, { duration: 0 }))
      ),
      -1,
      false
    );

    // Chevron 2: 70ms trailing delay to create a polished subtle >> wave (UI thread)
    transX2.value = withDelay(
      70,
      withRepeat(
        withSequence(
          withTiming(4.5, { duration: 320, easing: Easing.out(Easing.cubic) }),
          withTiming(0, { duration: 320, easing: Easing.inOut(Easing.quad) }),
          withDelay(1130, withTiming(0, { duration: 0 }))
        ),
        -1,
        false
      )
    );

    opacity2.value = withDelay(
      70,
      withRepeat(
        withSequence(
          withTiming(1, { duration: 250 }),
          withTiming(0.65, { duration: 320, easing: Easing.inOut(Easing.quad) }),
          withDelay(1130, withTiming(0.65, { duration: 0 }))
        ),
        -1,
        false
      )
    );
  }, [transX1, transX2, opacity1, opacity2]);

  const style1 = useAnimatedStyle(() => ({
    transform: [{ translateX: transX1.value }],
    opacity: opacity1.value,
  }));

  const style2 = useAnimatedStyle(() => ({
    transform: [{ translateX: transX2.value }],
    opacity: opacity2.value,
  }));

  return (
    <Animated.View style={styles.container} pointerEvents="none">
      <Animated.View style={style1}>
        <Ionicons
          name="chevron-forward"
          size={size}
          color={color}
          style={{ marginRight: -size * 0.4 }}
        />
      </Animated.View>
      <Animated.View style={style2}>
        <Ionicons
          name="chevron-forward"
          size={size}
          color={color}
        />
      </Animated.View>
    </Animated.View>
  );
});

const styles = StyleSheet.create({
  container: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    marginLeft: 2,
  },
});

export default AnimatedDoubleArrow;
