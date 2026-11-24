import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useAudioPlayer, useAudioPlayerStatus } from 'expo-audio';
import { useRouter } from 'expo-router';
import {
  Easing,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
  StatusBar,
} from 'react-native';
import Reanimated, {
  useSharedValue,
  useAnimatedStyle,
  withRepeat,
  withSequence,
  withTiming,
  withDelay,
  interpolate,
  Extrapolation,
  Easing as ReanimatedEasing,
  SharedValue,
} from 'react-native-reanimated';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { LinearGradient } from 'expo-linear-gradient';

const WORDS = [
  'ॐ भूर्भुवः स्वः',
  'तत्सवितुर्वरेण्यं',
  'भर्गो देवस्य धीमहि',
  'धियो यो नः प्रचोदयात्'
];

const WORD_TIMING_MS = [
  0,
  5400,
  10200,
  16200,
];

const TOTAL_MANTRA_DURATION = 29276;

const BG_MUSIC = 'https://brahmandfeed23.b-cdn.net/audio/gayatri_mantra.m4a';

const MantraWordItem = React.memo(({
  word,
  index,
  activeIndexAnim,
  isCurrent,
}: {
  word: string;
  index: number;
  activeIndexAnim: SharedValue<number>;
  isCurrent: boolean;
}) => {
  const animatedWordStyle = useAnimatedStyle(() => {
    'worklet';
    const scale = interpolate(
      activeIndexAnim.value,
      [index - 0.8, index, index + 0.8],
      [0.95, 1.18, 0.95],
      Extrapolation.CLAMP
    );
    const opacity = interpolate(
      activeIndexAnim.value,
      [index - 0.8, index, index + 0.8],
      [0.22, 1, 0.22],
      Extrapolation.CLAMP
    );
    return {
      transform: [{ scale }],
      opacity,
    };
  });

  return (
    <Reanimated.Text
      style={[
        styles.mantraWord,
        animatedWordStyle,
        {
          textShadowColor: isCurrent ? '#ffd770' : 'transparent',
          textShadowRadius: isCurrent ? 24 : 0,
        },
      ]}
    >
      {word}
    </Reanimated.Text>
  );
});

export const LiveMantraRoom = () => {
  const router = useRouter();
  const [currentIndex, setCurrentIndex] = useState(0);
  const [isHolding, setIsHolding] = useState(false);
  const [isMuted, setIsMuted] = useState(false);
  const [isMicEnabled, setIsMicEnabled] = useState(false);

  const bgPlayer = useAudioPlayer(BG_MUSIC);
  const playerStatus = useAudioPlayerStatus(bgPlayer);
  const syncStartTimeRef = useRef<number>(0);

  useEffect(() => {
    if (bgPlayer) {
      bgPlayer.loop = true;
      bgPlayer.volume = isMuted ? 0 : 0.8;
      try {
        if (!bgPlayer.playing) {
          bgPlayer.play();
          syncStartTimeRef.current = Date.now();
        }
      } catch (e) {
        console.warn('Background player failed to auto-play on web:', e);
      }
    }
  }, [bgPlayer, isMuted]);

  useEffect(() => {
    if (bgPlayer) {
      bgPlayer.volume = isMuted ? 0 : 0.8;
    }
  }, [isMuted]);

  useEffect(() => {
    if (bgPlayer && playerStatus?.playing && playerStatus.duration && playerStatus.duration > 0) {
      const positionMs = playerStatus.currentTime * 1000;
      const positionInLoop = positionMs % TOTAL_MANTRA_DURATION;

      let newIndex = 0;
      for (let i = WORD_TIMING_MS.length - 1; i >= 0; i--) {
        if (positionInLoop >= WORD_TIMING_MS[i]) {
          newIndex = i;
          break;
        }
      }

      if (newIndex !== currentIndex && !isHolding) {
        setCurrentIndex(newIndex);
      }
    }
  }, [playerStatus?.currentTime, playerStatus?.duration, currentIndex, isHolding]);

  const activeIndexAnim = useSharedValue(0);
  const glowOpacity = useSharedValue(0.3);
  const upcomingFade = useSharedValue(0);

  useEffect(() => {
    glowOpacity.value = withRepeat(
      withSequence(
        withTiming(0.9, { duration: 4000, easing: ReanimatedEasing.inOut(ReanimatedEasing.ease) }),
        withTiming(0.3, { duration: 4000, easing: ReanimatedEasing.inOut(ReanimatedEasing.ease) })
      ),
      -1,
      true
    );
  }, [glowOpacity]);

  useEffect(() => {
    upcomingFade.value = withRepeat(
      withSequence(
        withTiming(1, { duration: 2200, easing: ReanimatedEasing.inOut(ReanimatedEasing.ease) }),
        withTiming(0, { duration: 2200, easing: ReanimatedEasing.inOut(ReanimatedEasing.ease) }),
        withDelay(1600, withTiming(0, { duration: 10 }))
      ),
      -1,
      false
    );
  }, [upcomingFade]);

  useEffect(() => {
    activeIndexAnim.value = withTiming(currentIndex, {
      duration: 500,
      easing: ReanimatedEasing.inOut(ReanimatedEasing.ease),
    });
  }, [activeIndexAnim, currentIndex]);

  const glowPulseStyle = useAnimatedStyle(() => ({
    opacity: glowOpacity.value,
  }));

  const upcomingFadeStyle = useAnimatedStyle(() => ({
    opacity: upcomingFade.value,
  }));

  const handleClose = useCallback(() => {
    if (router.canGoBack?.()) {
      router.back();
    } else {
      router.replace('/live-mantra');
    }
  }, [router]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    if (isHolding) {
      timer = setTimeout(() => {
        setIsHolding(false);
        setCurrentIndex(0);
        syncStartTimeRef.current = Date.now();
      }, 4000);
      return () => clearTimeout(timer);
    }

    if (playerStatus?.playing && playerStatus.duration) {
      return;
    }

    const currentWord = WORDS[currentIndex] || '';
    const wordDuration = currentWord.length > 7 ? 3000 : 1800;

    timer = setTimeout(() => {
      if (currentIndex < WORDS.length - 1) {
        setCurrentIndex(currentIndex + 1);
      } else {
        setIsHolding(true);
      }
    }, wordDuration);
    return () => clearTimeout(timer);
  }, [currentIndex, isHolding, playerStatus?.playing, playerStatus?.duration]);

  return (
    <SafeAreaView style={styles.safeArea}>
      <StatusBar barStyle="light-content" />
      <View style={styles.background}>
        <LinearGradient
          colors={['#050505', '#120800', '#2f1200']}
          style={StyleSheet.absoluteFill}
          pointerEvents="none"
        />
        <View style={styles.silhouetteOverlay} pointerEvents="none" />
        <View style={styles.header}>
          <View style={styles.statusBlock}>
            <Text style={styles.subTitle}>Live Mantra Room (Web)</Text>
            <Text style={styles.statusText}>Audio limited on web</Text>
          </View>
          <TouchableOpacity
            onPress={() => setIsMuted((prev) => !prev)}
            style={styles.muteButton}
            accessibilityRole="button"
            accessibilityLabel={isMuted ? 'Unmute audio' : 'Mute audio'}
          >
            <Ionicons name={isMuted ? 'volume-mute' : 'volume-high'} size={22} color="#FFF" />
          </TouchableOpacity>
        </View>

        <View style={styles.centerContainer}>
          <View style={styles.glowRing}>
            <Reanimated.View style={[styles.glowPulse, glowPulseStyle]} />
          </View>

          <View style={styles.mantraRow}>
            {WORDS.map((word, index) => (
              <MantraWordItem
                key={`${word}-${index}`}
                word={word}
                index={index}
                activeIndexAnim={activeIndexAnim}
                isCurrent={index === currentIndex}
              />
            ))}
          </View>

          <Reanimated.View style={[styles.upcomingContainer, upcomingFadeStyle]}>
            <Text style={styles.upcomingLabel}>Upcoming Mantra</Text>
            <Text style={styles.upcomingText}>ॐ भूर्भुवः स्वः</Text>
          </Reanimated.View>

          <View style={styles.controlPanel}>
            <TouchableOpacity
              style={[styles.controlButton, isMicEnabled && styles.controlButtonActive]}
              onPress={() => setIsMicEnabled(!isMicEnabled)}
              accessibilityRole="button"
              accessibilityLabel={isMicEnabled ? 'Disable microphone' : 'Enable microphone'}
            >
              <Ionicons name={isMicEnabled ? 'mic' : 'mic-off'} size={22} color="#FFF" />
              <Text style={styles.controlLabel}>{isMicEnabled ? 'Mic On' : 'Mic Off'}</Text>
            </TouchableOpacity>
          </View>
        </View>

      </View>
      <TouchableOpacity
        style={styles.closeButton}
        onPress={handleClose}
        activeOpacity={0.8}
        accessibilityRole="button"
        accessibilityLabel="Close room"
      >
        <Ionicons name="close" size={26} color="#FFF" />
      </TouchableOpacity>
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  safeArea: { flex: 1, backgroundColor: '#050505' },
  background: { flex: 1, paddingHorizontal: 24, paddingTop: 40, paddingBottom: 96, overflow: 'hidden' },
  silhouetteOverlay: { ...StyleSheet.absoluteFillObject, backgroundColor: 'rgba(255, 160, 35, 0.08)', opacity: 0.4 },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20, zIndex: 2 },
  statusBlock: { flex: 1 },
  subTitle: { color: '#FFF', fontSize: 16, fontWeight: '600', letterSpacing: 1.1 },
  statusText: { color: 'rgba(255,255,255,0.68)', fontSize: 12, marginTop: 4 },
  muteButton: { width: 42, height: 42, borderRadius: 21, backgroundColor: 'rgba(255,255,255,0.12)', justifyContent: 'center', alignItems: 'center' },
  centerContainer: { flex: 1, justifyContent: 'center', alignItems: 'center', zIndex: 1 },
  glowRing: { position: 'absolute', width: 320, height: 320, borderRadius: 160, borderWidth: 1, borderColor: 'rgba(255,215,120,0.16)', alignItems: 'center', justifyContent: 'center' },
  glowPulse: { position: 'absolute', width: 260, height: 260, borderRadius: 130, backgroundColor: 'rgba(255, 205, 74, 0.14)' },
  mantraRow: { flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 16, paddingHorizontal: 16, zIndex: 2, width: '100%' },
  mantraWord: { color: '#FFF', fontSize: 26, fontWeight: '700', textAlign: 'center', lineHeight: 36 },
  upcomingContainer: { position: 'absolute', bottom: 48, alignItems: 'center', paddingHorizontal: 12, paddingVertical: 8, borderRadius: 999, backgroundColor: 'rgba(255,255,255,0.08)' },
  upcomingLabel: { color: 'rgba(255,255,255,0.55)', fontSize: 12, letterSpacing: 1.4, marginBottom: 4 },
  upcomingText: { color: '#FFEBB5', fontSize: 14, fontWeight: '600' },
  controlPanel: { flexDirection: 'row', justifyContent: 'center', gap: 16, marginTop: 26 },
  controlButton: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 16, paddingVertical: 12, borderRadius: 999, borderWidth: 1, borderColor: 'rgba(255,255,255,0.18)', backgroundColor: 'rgba(255,255,255,0.08)' },
  controlButtonActive: { backgroundColor: 'rgba(255,215,121,0.18)', borderColor: 'rgba(255,215,121,0.35)' },
  controlButtonMuted: { backgroundColor: 'rgba(255,255,255,0.08)', borderColor: 'rgba(255,255,255,0.18)' },
  controlLabel: { color: '#FFF', fontSize: 13, fontWeight: '600' },
  closeButton: { position: 'absolute', top: 30, left: 20, width: 42, height: 42, borderRadius: 21, backgroundColor: 'rgba(255,255,255,0.12)', justifyContent: 'center', alignItems: 'center', zIndex: 3 },
});

export default LiveMantraRoom;
