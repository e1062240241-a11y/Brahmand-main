/**
 * File: frontend/src/components/GitaStoryView.tsx
 *
 * Katha Pravah View for Brahmand Library — Bhagavad Gita.
 *
 * Displays only the looping Kurukshetra video background (Arjuna & Sri Krishna)
 * with a clean centered Play trigger to launch the immersive Katha Pravah voice
 * experience, with zero text blocks below it.
 */

import React, { useMemo, useEffect } from 'react';
import {
  View,
  StyleSheet,
  TouchableOpacity,
  useWindowDimensions,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import Animated, {
  useSharedValue,
  useAnimatedStyle,
  withRepeat,
  withSequence,
  withTiming,
  Easing,
} from 'react-native-reanimated';
import { LinearGradient } from 'expo-linear-gradient';
import {
  GitaStoryChapter,
  StoryScene,
} from '../types/gitaStory';
import { useStoryStore } from '../store/useStoryStore';
import { SafeVideoView, useSafeVideoPlayer, isPlayerValid } from './SafeVideoView';
import { GITA_COSMIC_MEDIA } from '../constants/gitaCosmicMedia';

interface GitaStoryViewProps {
  chapterData: GitaStoryChapter;
  nightMode?: boolean;
  isPaused?: boolean;
  activeCueMark?: string | null;
  activeCueSceneId?: string | null;
  onPlayScene?: (scene: StoryScene) => void;
  onNavigateToStudy?: (studyRef: string) => void;
}

export const GitaStoryView: React.FC<GitaStoryViewProps> = ({
  chapterData,
  isPaused = false,
  onPlayScene,
}) => {
  const { currentPlayingSceneId, isPlaying } = useStoryStore();
  const { width, height } = useWindowDimensions();
  const isCompact = width < 360;
  const isLandscape = width > height;

  const { stageWidth, stageHeight } = useMemo(() => {
    const maxCardWidth = Math.max(200, width - (isCompact ? 20 : 28));
    const maxHeight = isLandscape
      ? Math.round(Math.min(Math.max(height * 0.66, 300), 620))
      : Math.round(Math.min(Math.max(height * 0.64, 360), 640));
    const computedWidth = Math.min(maxCardWidth, Math.round(maxHeight * (4 / 5)));
    const computedHeight = Math.round(computedWidth / (4 / 5));
    return { stageWidth: computedWidth, stageHeight: computedHeight };
  }, [width, height, isCompact, isLandscape]);

  const videoPlayer = useSafeVideoPlayer(
    isPaused ? null : GITA_COSMIC_MEDIA.kathaPravahVideoLocal,
    (player) => {
      player.loop = true;
      player.muted = true;
      try {
        player.play();
      } catch {}
    }
  );

  useEffect(() => {
    if (!isPlayerValid(videoPlayer)) return;
    try {
      if (isPaused) {
        videoPlayer.pause();
      } else {
        videoPlayer.play();
      }
    } catch {}
    if (isPaused || typeof videoPlayer.addListener !== 'function') return;
    const sub = videoPlayer.addListener('statusChange', (payload: any) => {
      if (payload?.status === 'readyToPlay' && isPlayerValid(videoPlayer)) {
        try {
          videoPlayer.play();
        } catch {}
      }
    });
    return () => {
      try {
        sub?.remove?.();
      } catch {}
    };
  }, [videoPlayer, isPaused]);

  const fullStoryScene: StoryScene = useMemo(() => ({
    scene_id: 'full',
    seq: 0,
    title_hi: `अध्याय ${chapterData.chapter}: सम्पूर्ण काल-कथा प्रवाह`,
    title_en: `Chapter ${chapterData.chapter}: Complete Cosmic Narrative`,
    start_verse: 1,
    end_verse: chapterData.total_verses,
    display_range: `अध्याय ${chapterData.chapter}`,
    narrative_hindi: `श्रीमद्भगवद्गीता। अध्याय ${chapterData.chapter}—${chapterData.title_hindi}। ${chapterData.time_opening_monologue}`,
    dialogues: [],
    chintan_bindu: {
      sutra_title: 'काल-चेतना और मानवीय द्वंद्व',
      vedantic_concept: 'सनातन काल-प्रवाह (Cosmic Perspective)',
      inner_reflection: 'समय की अनंत धारा में हर द्वंद्व, हर संघर्ष और हर मोह अपनी नश्वरता को पहचानता है।',
    },
    deeper_study_ref: `/library/bhagavad-gita-3d?chapter=${chapterData.chapter}`,
    transcript: `मैं समय हूँ। अध्याय ${chapterData.chapter}: ${chapterData.title_hindi}। सम्पूर्ण कथा प्रवाह।`,
    duration_seconds_est: 517,
  }), [chapterData]);

  const isFullPlaying = currentPlayingSceneId === 'full' && isPlaying;
  const isOpeningPlaying = currentPlayingSceneId === 'opening' && isPlaying;
  const isAnyPlaying = isFullPlaying || isOpeningPlaying || isPlaying;

  const playPulse = useSharedValue(1);
  useEffect(() => {
    playPulse.value = withRepeat(
      withSequence(
        withTiming(1.16, { duration: 1100, easing: Easing.inOut(Easing.ease) }),
        withTiming(1, { duration: 1100, easing: Easing.inOut(Easing.ease) })
      ),
      -1,
      true
    );
  }, [playPulse]);

  const haloAnimatedStyle = useAnimatedStyle(() => ({
    transform: [{ scale: playPulse.value }],
    opacity: 0.35 + (playPulse.value - 1) * 2.2,
  }));

  return (
    <View style={[styles.container, { paddingHorizontal: isCompact ? 10 : 14 }]}>
      <TouchableOpacity
        activeOpacity={0.92}
        onPress={() => {
          if (onPlayScene) {
            onPlayScene(fullStoryScene);
          }
        }}
        accessibilityRole="button"
        accessibilityLabel={isAnyPlaying ? 'कथा रोकें' : 'कथा शुरू करें'}
        style={[
          styles.heroKathaCard,
          {
            width: stageWidth,
            height: stageHeight,
          },
        ]}
      >
        <View style={StyleSheet.absoluteFillObject} pointerEvents="none">
          <SafeVideoView
            key="katha-pravah-hero-texture-video-v4"
            player={videoPlayer}
            source={GITA_COSMIC_MEDIA.kathaPravahVideoLocal}
            posterSource={GITA_COSMIC_MEDIA.kathaPravahPosterLocal}
            style={{ width: stageWidth, height: stageHeight, borderRadius: 22 }}
            contentFit="contain"
            surfaceType="textureView"
            useExoShutter={true}
            nativeControls={false}
            allowsPictureInPicture={false}
            playsInline
          />
        </View>

        <LinearGradient
          colors={[
            'rgba(8, 4, 2, 0.14)',
            'rgba(8, 4, 2, 0.06)',
            'rgba(8, 4, 2, 0.28)',
          ]}
          locations={[0, 0.5, 1]}
          style={StyleSheet.absoluteFillObject}
          pointerEvents="none"
        />

        <View style={styles.heroKathaCenter}>
          <View style={styles.heroPlayBtnWrapper}>
            <Animated.View style={[styles.heroPlayBtnHalo, haloAnimatedStyle]} />
            <LinearGradient
              colors={['#FDE68A', '#F59E0B', '#D97706']}
              start={{ x: 0, y: 0 }}
              end={{ x: 1, y: 1 }}
              style={styles.heroPlayBtn}
            >
              <Ionicons
                name={isAnyPlaying ? 'pause' : 'play'}
                size={32}
                color="#140E0C"
                style={isAnyPlaying ? undefined : { marginLeft: 4 }}
              />
            </LinearGradient>
          </View>
        </View>
      </TouchableOpacity>
    </View>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingTop: 10,
    paddingBottom: 16,
    backgroundColor: 'transparent',
    width: '100%',
  },
  heroKathaCard: {
    borderRadius: 22,
    overflow: 'hidden',
    position: 'relative',
    borderWidth: 1.5,
    borderColor: 'rgba(245, 158, 11, 0.45)',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#0E0704',
    shadowColor: '#F59E0B',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.25,
    shadowRadius: 12,
    elevation: 8,
  },
  videoFill: {
    ...StyleSheet.absoluteFillObject,
    borderRadius: 22,
  },
  heroKathaCenter: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    bottom: 0,
    alignItems: 'center',
    justifyContent: 'center',
    zIndex: 20,
    elevation: 20,
  },
  heroPlayBtnWrapper: {
    position: 'relative',
    alignItems: 'center',
    justifyContent: 'center',
    width: 84,
    height: 84,
  },
  heroPlayBtnHalo: {
    position: 'absolute',
    width: 84,
    height: 84,
    borderRadius: 42,
    backgroundColor: 'rgba(245, 158, 11, 0.35)',
    borderWidth: 1.5,
    borderColor: 'rgba(253, 230, 138, 0.6)',
  },
  heroPlayBtn: {
    width: 64,
    height: 64,
    borderRadius: 32,
    alignItems: 'center',
    justifyContent: 'center',
    shadowColor: '#F59E0B',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.5,
    shadowRadius: 8,
    elevation: 6,
  },
});
