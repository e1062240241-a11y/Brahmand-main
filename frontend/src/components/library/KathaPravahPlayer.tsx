/**
 * File: frontend/src/components/library/KathaPravahPlayer.tsx
 *
 * Full-screen immersive "कथा प्रवाह" (Katha Pravah) narrator player for the
 * Brahmand Library — Bhagavad Gita.
 *
 * Experience:
 * - Pure full-screen Kurukshetra video background (Arjuna & Sri Krishna) — no
 *   cluttered text overlays, no Kaal Chakra, no starfield cards.
 * - Sutradhar (Voice of Time) narration flows prologue → scenes automatically,
 *   hands-free, with automatic offline Hindi speech fallback if streaming fails.
 * - Minimal edge-only translucent HUD: back button, chapter/segment indicator,
 *   and compact bottom transport controls.
 * - Responsive across mobile portrait, narrow screens, tablets, and web.
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  View,
  Text,
  Image,
  StyleSheet,
  TouchableOpacity,
  Pressable,
  Platform,
  ActivityIndicator,
  BackHandler,
  useWindowDimensions,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Ionicons } from '@expo/vector-icons';
import { LinearGradient } from 'expo-linear-gradient';
import * as Haptics from 'expo-haptics';
import { createAudioPlayer, setAudioModeAsync } from 'expo-audio';
import type { AudioPlayer, AudioStatus } from 'expo-audio';
import {
  GitaStoryChapter,
  StoryScene,
  DialogueItem,
} from '../../types/gitaStory';
import { GITA_COSMIC_MEDIA } from '../../constants/gitaCosmicMedia';
import { SafeVideoView, useSafeVideoPlayer, isPlayerValid } from '../SafeVideoView';
import { useStoryStore } from '../../store/useStoryStore';
import { api } from '../../services/api';
import { gitaSpeechService } from '../../services/gita-speech-service';

interface KathaPravahPlayerProps {
  visible: boolean;
  chapter: number;
  chapterData: GitaStoryChapter | null;
  initialSceneId?: string | null;
  onClose: () => void;
  onNextChapter?: () => void;
  onSwitchToClassical?: () => void;
}

interface KathaSegment {
  id: string;
  kind: 'opening' | 'scene';
  seqLabel: string;
  titleHi: string;
  range: string;
  narrative: string;
  dialogues: DialogueItem[];
  durationEst: number;
}

function formatTime(seconds: number): string {
  if (!isFinite(seconds) || seconds < 0) return '00:00';
  const mins = Math.floor(seconds / 60);
  const secs = Math.floor(seconds % 60);
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
}

function estimateSeconds(text: string): number {
  const words = (text || '').trim().split(/\s+/).filter(Boolean).length;
  return Math.max(6, Math.min(240, words * 0.42 + 3));
}

function buildSegments(data: GitaStoryChapter): KathaSegment[] {
  const openingNarrative =
    `श्रीमद्भगवद्गीता। अध्याय ${data.chapter}—${data.title_hindi}। ${data.time_opening_monologue}`;

  const opening: KathaSegment = {
    id: 'opening',
    kind: 'opening',
    seqLabel: 'प्रस्तावना',
    titleHi: `अध्याय ${data.chapter}: ${data.title_hindi}`,
    range: `श्लोक 1-${data.total_verses}`,
    narrative: openingNarrative,
    dialogues: [],
    durationEst: estimateSeconds(openingNarrative),
  };

  const scenes: KathaSegment[] = (data.scenes || []).map((s: StoryScene) => {
    const dialogueText = (s.dialogues || [])
      .map((d) => d.dialogue_hindi)
      .join(' ');
    const est =
      s.duration_seconds_est && s.duration_seconds_est > 0
        ? s.duration_seconds_est
        : estimateSeconds(`${s.narrative_hindi} ${dialogueText}`);

    return {
      id: s.scene_id,
      kind: 'scene' as const,
      seqLabel: `प्रसंग ${s.seq}`,
      titleHi: s.title_hi,
      range: `श्लोक ${s.display_range}`,
      narrative: s.narrative_hindi,
      dialogues: s.dialogues || [],
      durationEst: est,
    };
  });

  return [opening, ...scenes];
}

function buildSegmentSpeechText(segment: KathaSegment): string {
  const parts: string[] = [];
  if (segment.narrative) parts.push(segment.narrative.trim());
  for (const d of segment.dialogues) {
    const speaker = d.speaker_display || d.speaker;
    if (d.dialogue_hindi) {
      parts.push(speaker ? `${speaker}: ${d.dialogue_hindi.trim()}` : d.dialogue_hindi.trim());
    }
  }
  return parts.join('। ');
}

function useSafeKathaAudioPlayer(sourceUrl: string | null) {
  const [player, setPlayer] = useState<AudioPlayer | null>(null);
  const [status, setStatus] = useState<AudioStatus | null>(null);
  const playerRef = useRef<AudioPlayer | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!sourceUrl) {
      if (mountedRef.current) {
        setPlayer(null);
        setStatus(null);
      }
      return;
    }

    let created: AudioPlayer | null = null;
    let sub: { remove?: () => void } | null = null;
    try {
      created = createAudioPlayer(sourceUrl, {
        updateInterval: 250,
        keepAudioSessionActive: false,
      });
      playerRef.current = created;
      if (mountedRef.current) {
        setPlayer(created);
        setStatus(created.currentStatus || null);
      }
      sub = created.addListener('playbackStatusUpdate', (nextStatus: AudioStatus) => {
        if (mountedRef.current && playerRef.current === created) {
          setStatus(nextStatus);
        }
      });
    } catch (e) {
      console.warn('[KathaPravah] Failed creating audio player:', e);
    }

    return () => {
      if (sub?.remove) {
        try { sub.remove(); } catch {}
      }
      if (playerRef.current === created) {
        playerRef.current = null;
      }
      if (mountedRef.current) {
        setPlayer(null);
        setStatus(null);
      }
      if (created) {
        const toDispose = created as any;
        try { toDispose.volume = 0; } catch {}
        try { toDispose.pause(); } catch {}
        // Defer native AudioPlayer release off the synchronous cancel/unmount tick to prevent UI freezes.
        setTimeout(() => {
          try {
            if (typeof toDispose.remove === 'function') toDispose.remove();
            else if (typeof toDispose.release === 'function') toDispose.release();
          } catch {}
        }, 350);
      }
    };
  }, [sourceUrl]);

  return { audioPlayer: player, playerStatus: status };
}

export const KathaPravahPlayer: React.FC<KathaPravahPlayerProps> = ({
  visible,
  chapter,
  chapterData,
  initialSceneId = null,
  onClose,
  onNextChapter,
  onSwitchToClassical,
}) => {
  const insets = useSafeAreaInsets();
  const { width, height } = useWindowDimensions();
  const { setIsPlaying: setIsPlayingStore, setCurrentPlayingSceneId } = useStoryStore();

  const isCompact = width < 360;

  // Frame the 4:5 (720x900) video with at most ~6% gentle expansion (~2.8% trim per side)
  // so Arjuna, Sri Krishna, and the sun remain unclipped while blending into the ambient full-screen canvas.
  const videoBoxStyle = useMemo(() => {
    const targetRatio = 4 / 5;
    const maxGentleExpand = 1.06;
    const screenRatio = width / Math.max(1, height);
    if (screenRatio > targetRatio) {
      const boxHeight = height;
      const boxWidth = Math.min(width, Math.round(boxHeight * targetRatio * maxGentleExpand));
      return { width: boxWidth, height: boxHeight };
    }
    const boxWidth = width;
    const boxHeight = Math.min(height, Math.round((boxWidth / targetRatio) * maxGentleExpand));
    return { width: boxWidth, height: boxHeight };
  }, [width, height]);

  const segments = useMemo(
    () => (chapterData ? buildSegments(chapterData) : []),
    [chapterData]
  );

  // Fresh mount per open → state initializes straight from the requested scene.
  const [segIndex, setSegIndex] = useState(() => {
    if (!initialSceneId) return 0;
    const idx = segments.findIndex((s) => s.id === initialSceneId);
    return idx >= 0 ? idx : 0;
  });
  const [wantPlaying, setWantPlaying] = useState(true);
  const [isComplete, setIsComplete] = useState(false);
  const [speechFallbackMode, setSpeechFallbackMode] = useState(false);
  const [networkSlowFallback, setNetworkSlowFallback] = useState(false);
  const [speechSpeaking, setSpeechSpeaking] = useState(false);
  const [silentMode, setSilentMode] = useState(false);
  const [silentElapsed, setSilentElapsed] = useState(0);
  const [audioModeReady, setAudioModeReady] = useState(false);
  const [videoFirstFrame, setVideoFirstFrame] = useState(false);
  const [isClosing, setIsClosing] = useState(false);

  const finishedRef = useRef<string | null>(null);
  const silentClockRef = useRef(0);
  const segChangedAtRef = useRef(0);
  const segIndexRef = useRef(segIndex);
  useEffect(() => {
    segIndexRef.current = segIndex;
  }, [segIndex]);
  const closingRef = useRef(false);
  const closeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const videoResumeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastVideoResumeAtRef = useRef(0);
  const lastAudioPlayKeyRef = useRef<string | null>(null);

  useEffect(() => {
    if (visible) {
      closingRef.current = false;
      setIsClosing(false);
      lastAudioPlayKeyRef.current = null;
      if (closeTimerRef.current) {
        clearTimeout(closeTimerRef.current);
        closeTimerRef.current = null;
      }
    }
  }, [visible]);

  useEffect(() => {
    return () => {
      if (closeTimerRef.current) {
        clearTimeout(closeTimerRef.current);
        closeTimerRef.current = null;
      }
    };
  }, []);

  const currentSegment: KathaSegment | null = segments[segIndex] || null;

  // ── Looping background video player (muted, dedicated Katha Pravah visual) ──
  const bgVideoPlayer = useSafeVideoPlayer(
    visible && !isClosing ? GITA_COSMIC_MEDIA.kathaPravahVideoLocal : null,
    (player) => {
      player.loop = true;
      player.muted = true;
      try {
        player.volume = 0;
      } catch {}
      try {
        player.audioMixingMode = 'mixWithOthers';
      } catch {}
      try {
        player.play();
      } catch {}
    }
  );

  // Ensure the background video plays cleanly once readyToPlay without
  // spinning in a tight loop when iOS audio playback updates AVAudioSession.
  useEffect(() => {
    if (!visible || closingRef.current || !isPlayerValid(bgVideoPlayer)) return;
    try {
      bgVideoPlayer.play();
    } catch {}

    const clearResumeTimer = () => {
      if (videoResumeTimerRef.current) {
        clearTimeout(videoResumeTimerRef.current);
        videoResumeTimerRef.current = null;
      }
    };

    const subs: { remove?: () => void }[] = [];
    if (typeof bgVideoPlayer.addListener === 'function') {
      try {
        subs.push(
          bgVideoPlayer.addListener('statusChange', (payload: any) => {
            if (!closingRef.current && payload?.status === 'readyToPlay' && isPlayerValid(bgVideoPlayer)) {
              try {
                bgVideoPlayer.play();
              } catch {}
            }
          })
        );
        subs.push(
          bgVideoPlayer.addListener('playingChange', (payload: any) => {
            if (closingRef.current || !payload || payload.isPlaying !== false) return;
            // Only recover when transitioning from playing -> paused, with cooldown to avoid iOS feedback loops
            if (payload.oldIsPlaying === false) return;
            const now = Date.now();
            if (now - lastVideoResumeAtRef.current < 1500) return;

            clearResumeTimer();
            videoResumeTimerRef.current = setTimeout(() => {
              videoResumeTimerRef.current = null;
              if (closingRef.current || !isPlayerValid(bgVideoPlayer)) return;
              if (bgVideoPlayer.status !== 'readyToPlay') return;
              lastVideoResumeAtRef.current = Date.now();
              try {
                bgVideoPlayer.play();
              } catch {}
            }, 350);
          })
        );
      } catch {}
    }

    return () => {
      clearResumeTimer();
      subs.forEach((s) => {
        try {
          s?.remove?.();
        } catch {}
      });
    };
  }, [visible, bgVideoPlayer]);

  // ── Audio source (Sutradhar voice endpoint) ──
  const backendBase = api?.defaults?.baseURL || '';
  const audioUrl =
    visible && !isClosing && !speechFallbackMode && !silentMode && !isComplete && currentSegment
      ? `${backendBase}/library/bhagavad-gita/story-audio/${chapter}/${currentSegment.id}`
      : null;

  const { audioPlayer, playerStatus } = useSafeKathaAudioPlayer(audioUrl);

  const isPlayingNow = speechFallbackMode
    ? wantPlaying && !isComplete && speechSpeaking
    : silentMode
    ? wantPlaying && !isComplete
    : Boolean(playerStatus?.playing) ||
      (wantPlaying && !isComplete && Boolean(playerStatus?.isLoaded));

  const showPauseIcon = wantPlaying && !isComplete;

  const isPreparing =
    !speechFallbackMode &&
    !silentMode &&
    !isComplete &&
    wantPlaying &&
    Boolean(audioUrl) &&
    !playerStatus?.isLoaded &&
    !playerStatus?.playing &&
    (playerStatus?.currentTime ?? 0) <= 0 &&
    !playerStatus?.error;

  // Configure audio mode once (mixWithOthers keeps muted Kurukshetra video & narration harmonious on iOS)
  useEffect(() => {
    let mounted = true;
    setAudioModeAsync({
      playsInSilentMode: true,
      shouldPlayInBackground: false,
      interruptionMode: 'mixWithOthers',
    })
      .catch(() => {})
      .finally(() => {
        if (mounted) setAudioModeReady(true);
      });
    return () => {
      mounted = false;
    };
  }, []);

  // ── Prefetch next segment after a short delay so active segment audio is uncontended ──
  useEffect(() => {
    if (!visible || !backendBase || segments.length === 0) return;
    const nextSeg = segments[segIndex + 1];
    if (!nextSeg) return;

    const controller = new AbortController();
    const delayTimer = setTimeout(() => {
      const url = `${backendBase}/library/bhagavad-gita/story-audio/${chapter}/${nextSeg.id}`;
      fetch(url, {
        method: 'GET',
        headers: { Range: 'bytes=0-0' },
        signal: controller.signal,
      }).catch(() => {});
    }, 1500);

    return () => {
      clearTimeout(delayTimer);
      controller.abort();
    };
  }, [visible, backendBase, chapter, segIndex, segments]);

  // ── Backend stream failed → fall back to device/browser Hindi voice ──
  useEffect(() => {
    if (!audioUrl || !playerStatus?.error || speechFallbackMode || silentMode) return;
    const t = setTimeout(() => setSpeechFallbackMode(true), 600);
    return () => clearTimeout(t);
  }, [audioUrl, playerStatus?.error, speechFallbackMode, silentMode]);

  // ── Backend stream stalled/unresponsive → fall back cleanly instead of hanging in preparing ──
  useEffect(() => {
    if (
      !visible ||
      closingRef.current ||
      !audioModeReady ||
      speechFallbackMode ||
      silentMode ||
      isComplete ||
      !wantPlaying ||
      !audioUrl ||
      playerStatus?.isLoaded ||
      playerStatus?.playing ||
      playerStatus?.error
    ) {
      return;
    }
    const timeout = setTimeout(() => {
      if (!closingRef.current) {
        console.warn('[KathaPravah] Backend audio timed out, falling back to neural/offline TTS.');
        setNetworkSlowFallback(true);
        setSpeechFallbackMode(true);
      }
    }, 6500);
    return () => clearTimeout(timeout);
  }, [
    visible,
    audioModeReady,
    speechFallbackMode,
    silentMode,
    isComplete,
    wantPlaying,
    audioUrl,
    playerStatus?.isLoaded,
    playerStatus?.playing,
    playerStatus?.error,
  ]);

  // ── Drive primary streaming voice playback ──
  useEffect(() => {
    if (!audioPlayer) return;
    if (!visible || closingRef.current || speechFallbackMode || !wantPlaying || silentMode || isComplete || !audioUrl) {
      lastAudioPlayKeyRef.current = null;
      try {
        audioPlayer.pause();
      } catch {}
      return;
    }
    if (!audioModeReady) return;
    if (playerStatus?.playing) return;

    const triggerKey = `${audioUrl}:${playerStatus?.isLoaded ? 'loaded' : 'init'}`;
    if (lastAudioPlayKeyRef.current === triggerKey) return;
    lastAudioPlayKeyRef.current = triggerKey;
    try {
      audioPlayer.play();
    } catch {}
  }, [
    audioPlayer,
    audioModeReady,
    visible,
    speechFallbackMode,
    wantPlaying,
    silentMode,
    isComplete,
    audioUrl,
    playerStatus?.playing,
    playerStatus?.isLoaded,
  ]);

  // Pause primary audio player when swapped or unmounted (useSafeKathaAudioPlayer defers native release)
  useEffect(() => {
    return () => {
      try {
        audioPlayer?.pause();
      } catch {}
    };
  }, [audioPlayer]);

  // Ensure any fallback speech is stopped on unmount
  useEffect(() => {
    return () => {
      gitaSpeechService.stop().catch(() => {});
    };
  }, []);

  const advanceSegment = useCallback(() => {
    silentClockRef.current = 0;
    setSilentElapsed(0);
    segChangedAtRef.current = Date.now();
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});

    if (segIndexRef.current >= segments.length - 1) {
      setIsComplete(true);
      setWantPlaying(false);
      return;
    }
    const nextIdx = segIndexRef.current + 1;
    segIndexRef.current = nextIdx;
    setSegIndex(nextIdx);
    setWantPlaying(true);
  }, [segments.length]);

  // ── Auto-advance when primary streaming audio finishes ──
  useEffect(() => {
    if (!visible || speechFallbackMode || silentMode || !playerStatus?.didJustFinish) return;
    const id = currentSegment?.id;
    if (!id || finishedRef.current === id) return;
    if (Date.now() - segChangedAtRef.current < 900) return;
    finishedRef.current = id;
    advanceSegment();
  }, [
    visible,
    speechFallbackMode,
    silentMode,
    playerStatus?.didJustFinish,
    currentSegment?.id,
    advanceSegment,
  ]);

  // ── Fallback voice playback via gitaSpeechService when backend audio is unavailable ──
  useEffect(() => {
    if (!visible || !speechFallbackMode || isComplete || !currentSegment) {
      return;
    }
    if (!wantPlaying) {
      gitaSpeechService.stop().catch(() => {});
      return;
    }

    let cancelled = false;
    const textToSpeak = buildSegmentSpeechText(currentSegment);
    if (!textToSpeak) {
      const t = setTimeout(() => {
        if (!cancelled) setSilentMode(true);
      }, 0);
      return () => {
        cancelled = true;
        clearTimeout(t);
      };
    }

    const startTimer = setTimeout(() => {
      if (cancelled || closingRef.current) return;
      gitaSpeechService
        .speak({
          text: textToSpeak,
          type: 'hindi',
          voiceGender: 'male',
          rate: 0.9,
          offlineOnly: false,
          onStart: () => {
            if (!cancelled) setSpeechSpeaking(true);
          },
          onDone: () => {
            if (cancelled) return;
            setSpeechSpeaking(false);
            const id = currentSegment.id;
            if (finishedRef.current !== id) {
              finishedRef.current = id;
              advanceSegment();
            }
          },
          onStopped: () => {
            if (!cancelled) setSpeechSpeaking(false);
          },
          onError: () => {
            if (cancelled) return;
            setSpeechSpeaking(false);
            setSilentMode(true);
          },
        })
        .catch(() => {
          if (!cancelled) {
            setSpeechSpeaking(false);
            setSilentMode(true);
          }
        });
    }, 0);

    return () => {
      cancelled = true;
      clearTimeout(startTimer);
      gitaSpeechService.stop().catch(() => {});
    };
  }, [visible, speechFallbackMode, wantPlaying, isComplete, currentSegment, advanceSegment]);

  // ── Progress clock for fallback speech / silent timer ──
  useEffect(() => {
    if (!visible || (!speechFallbackMode && !silentMode) || !wantPlaying || isComplete || !currentSegment) {
      return;
    }
    const iv = setInterval(() => {
      silentClockRef.current += 0.5;
      setSilentElapsed(silentClockRef.current);
      if (silentMode && silentClockRef.current >= currentSegment.durationEst) {
        advanceSegment();
      }
    }, 500);
    return () => clearInterval(iv);
  }, [visible, speechFallbackMode, silentMode, wantPlaying, isComplete, currentSegment, advanceSegment]);

  // ── Keep the global story store in sync ──
  useEffect(() => {
    if (!visible) return;
    const sceneId = wantPlaying && !isComplete && currentSegment ? currentSegment.id : null;
    setIsPlayingStore(Boolean(sceneId));
    setCurrentPlayingSceneId(sceneId);
    return () => {
      setIsPlayingStore(false);
      setCurrentPlayingSceneId(null);
    };
  }, [visible, wantPlaying, isComplete, currentSegment, setIsPlayingStore, setCurrentPlayingSceneId]);

  // ── Transport handlers ──
  const togglePlay = useCallback(() => {
    Haptics.selectionAsync().catch(() => {});
    if (isComplete) {
      finishedRef.current = null;
      silentClockRef.current = 0;
      segIndexRef.current = 0;
      setSilentElapsed(0);
      setSegIndex(0);
      setIsComplete(false);
      setWantPlaying(true);
      return;
    }
    setWantPlaying((w) => !w);
  }, [isComplete]);

  const handleNextChapter = useCallback(() => {
    if (!onNextChapter || chapter >= 18) return;
    Haptics.selectionAsync().catch(() => {});
    closingRef.current = false;
    gitaSpeechService.stop().catch(() => {});
    try {
      audioPlayer?.pause();
    } catch {}
    finishedRef.current = null;
    silentClockRef.current = 0;
    segChangedAtRef.current = Date.now();
    lastAudioPlayKeyRef.current = null;
    segIndexRef.current = 0;
    setSilentElapsed(0);
    setSpeechSpeaking(false);
    setSilentMode(false);
    setSpeechFallbackMode(false);
    setNetworkSlowFallback(false);
    setIsComplete(false);
    setSegIndex(0);
    setWantPlaying(true);
    onNextChapter();
  }, [onNextChapter, chapter, audioPlayer]);

  const goToSegment = useCallback(
    (delta: number) => {
      if (segments.length === 0) return;
      const currentIdx = segIndexRef.current;
      const next = currentIdx + delta;

      if (next >= segments.length) {
        if (onNextChapter && chapter < 18) {
          handleNextChapter();
          return;
        }
        Haptics.selectionAsync().catch(() => {});
        gitaSpeechService.stop().catch(() => {});
        finishedRef.current = null;
        silentClockRef.current = 0;
        segChangedAtRef.current = Date.now();
        setSilentElapsed(0);
        setIsComplete(true);
        setWantPlaying(false);
        return;
      }

      Haptics.selectionAsync().catch(() => {});
      gitaSpeechService.stop().catch(() => {});
      finishedRef.current = null;
      silentClockRef.current = 0;
      segChangedAtRef.current = Date.now();
      setSilentElapsed(0);
      setSilentMode(false);
      setIsComplete(false);

      if (next < 0) {
        segIndexRef.current = 0;
        setSegIndex(0);
        setWantPlaying(true);
        return;
      }
      segIndexRef.current = next;
      setSegIndex(next);
      setWantPlaying(true);
    },
    [segments.length, onNextChapter, chapter, handleNextChapter]
  );

  const handleClose = useCallback(() => {
    if (closingRef.current) return;
    closingRef.current = true;
    setIsClosing(true);
    if (videoResumeTimerRef.current) {
      clearTimeout(videoResumeTimerRef.current);
      videoResumeTimerRef.current = null;
    }
    try {
      if (audioPlayer) {
        (audioPlayer as any).volume = 0;
        audioPlayer.pause();
      }
    } catch {}
    try {
      if (isPlayerValid(bgVideoPlayer)) {
        bgVideoPlayer.muted = true;
        bgVideoPlayer.volume = 0;
        bgVideoPlayer.pause();
      }
    } catch {}
    gitaSpeechService.stop().catch(() => {});
    setIsPlayingStore(false);
    setCurrentPlayingSceneId(null);
    if (closeTimerRef.current) {
      clearTimeout(closeTimerRef.current);
    }
    closeTimerRef.current = setTimeout(() => {
      closeTimerRef.current = null;
      onClose();
    }, 120);
  }, [audioPlayer, bgVideoPlayer, onClose, setIsPlayingStore, setCurrentPlayingSceneId]);

  const edgeTouchStartRef = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => {
    if (!visible) return;
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      handleClose();
      return true;
    });
    return () => sub.remove();
  }, [visible, handleClose]);

  const totalSec =
    speechFallbackMode || silentMode
      ? currentSegment?.durationEst || 30
      : playerStatus?.duration && playerStatus.duration > 0
      ? playerStatus.duration
      : currentSegment?.durationEst || 60;
  const elapsedSec =
    speechFallbackMode || silentMode ? silentElapsed : playerStatus?.currentTime || 0;
  const progressPct = Math.min(100, Math.max(0, (elapsedSec / Math.max(1, totalSec)) * 100));

  if (!visible) return null;

  const bottomEdgeInset = Math.max(insets.bottom, 16) + 12;
  const stageBottomBias = height > 740 ? Math.round((bottomEdgeInset + 56) * 0.5) : 0;

  return (
    <View
      pointerEvents={isClosing ? 'none' : 'auto'}
      style={[styles.root, { width, height }, isClosing && { opacity: 0 }]}
      onTouchStart={(e) => {
        if (Platform.OS === 'ios') {
          edgeTouchStartRef.current = {
            x: e.nativeEvent.pageX,
            y: e.nativeEvent.pageY,
          };
        }
      }}
      onTouchEnd={(e) => {
        if (Platform.OS !== 'ios' || !edgeTouchStartRef.current) return;
        const start = edgeTouchStartRef.current;
        edgeTouchStartRef.current = null;
        const dx = e.nativeEvent.pageX - start.x;
        const dy = e.nativeEvent.pageY - start.y;
        if (start.x < 40 && dx > 48 && Math.abs(dx) > Math.abs(dy) * 1.5) {
          handleClose();
        }
      }}
    >
      {/* ── Pure Full-Screen Background Video (Arjuna & Sri Krishna) ── */}
      <View
        style={[styles.videoStageBackdrop, { width, height, paddingBottom: stageBottomBias }]}
        pointerEvents="none"
      >
        <LinearGradient
          colors={['#140803', '#0A0402', '#080402']}
          locations={[0, 0.5, 1]}
          style={StyleSheet.absoluteFillObject}
        />

        <View style={[styles.videoFrame, videoBoxStyle]}>
          {!videoFirstFrame && (
            <Image
              source={GITA_COSMIC_MEDIA.kathaPravahPosterLocal}
              style={StyleSheet.absoluteFillObject}
              resizeMode="cover"
            />
          )}
          <SafeVideoView
            key="katha-pravah-fullscreen-video-v7"
            player={bgVideoPlayer}
            source={GITA_COSMIC_MEDIA.kathaPravahVideoLocal}
            posterSource={GITA_COSMIC_MEDIA.kathaPravahPosterLocal}
            style={{
              width: videoBoxStyle.width,
              height: videoBoxStyle.height,
              alignSelf: 'center',
            }}
            contentFit="cover"
            surfaceType="textureView"
            useExoShutter={false}
            nativeControls={false}
            allowsPictureInPicture={false}
            playsInline
            onFirstFrameRender={() => setVideoFirstFrame(true)}
          />
          {videoBoxStyle.height < height && (
            <>
              <LinearGradient
                colors={['rgba(18, 8, 3, 0.72)', 'transparent']}
                style={styles.frameFeatherTop}
              />
              <LinearGradient
                colors={['transparent', 'rgba(8, 4, 2, 0.78)']}
                style={styles.frameFeatherBottom}
              />
            </>
          )}
        </View>

        {/* Subtle edge-only gradients for icon readability; center stays 100% pure */}
        <LinearGradient
          colors={['rgba(6, 3, 2, 0.55)', 'transparent']}
          style={styles.topEdgeGradient}
        />
        <LinearGradient
          colors={['transparent', 'rgba(6, 3, 2, 0.72)']}
          style={styles.bottomEdgeGradient}
        />
      </View>

      {/* Tap center canvas (clear of top HUD and bottom controls) to toggle play/pause */}
      <Pressable
        style={[
          styles.centerTapArea,
          {
            top: insets.top + 64,
            bottom: bottomEdgeInset + 132,
          },
        ]}
        disabled={isComplete}
        onPress={togglePlay}
        accessibilityLabel={isPlayingNow ? 'कथा विराम' : 'कथा चलाएँ'}
      />

        {/* ── Minimal Top Edge Controls ── */}
        <View
          style={[
            styles.topHud,
            {
              paddingTop: insets.top + (isCompact ? 6 : 10),
              paddingHorizontal: isCompact ? 12 : 16,
            },
          ]}
          pointerEvents="box-none"
        >
          <TouchableOpacity
            style={styles.hudIconBtn}
            onPress={handleClose}
            hitSlop={{ top: 14, bottom: 14, left: 14, right: 14 }}
            accessibilityLabel="कथा प्रवाह बंद करें"
          >
            <Ionicons name="chevron-back" size={22} color="#FDE68A" />
          </TouchableOpacity>

          <View style={styles.hudRightPill}>
            {isPreparing ? (
              <ActivityIndicator size="small" color="#FDE68A" style={{ marginRight: 6 }} />
            ) : (
              <Ionicons
                name={isPlayingNow ? 'volume-high' : 'volume-medium-outline'}
                size={14}
                color="#FDE68A"
                style={{ marginRight: 5 }}
              />
            )}
            <Text style={styles.hudPillText} numberOfLines={1}>
              अध्याय {chapter}
              {segments.length > 0
                ? ` • ${Math.min(segIndex + 1, segments.length)}/${segments.length}`
                : ''}
            </Text>
          </View>
        </View>

        {/* ── Minimal Bottom Voice Controls ── */}
        <View
          style={[
            styles.bottomContainer,
            {
              paddingBottom: bottomEdgeInset,
              paddingHorizontal: isCompact ? 14 : 20,
            },
          ]}
          pointerEvents="box-none"
        >
          {!chapterData ? (
            <View style={styles.loadingPill}>
              <ActivityIndicator size="small" color="#FDE68A" />
              <Text style={styles.loadingPillText}>कथा वाणी प्रस्तुत हो रही है...</Text>
            </View>
          ) : isComplete ? (
            <View style={styles.completePill}>
              <Text style={styles.completeTitle}>॥ अध्याय {chapter} कथा सम्पूर्ण ॥</Text>
              <View style={styles.completeBtnRow}>
                {onNextChapter && chapter < 18 ? (
                  <>
                    <TouchableOpacity
                      style={styles.completePrimaryBtn}
                      onPress={handleNextChapter}
                      activeOpacity={0.85}
                    >
                      <Text style={styles.completePrimaryText}>अध्याय {chapter + 1} सुनें</Text>
                      <Ionicons name="arrow-forward" size={16} color="#140E0C" />
                    </TouchableOpacity>
                    <TouchableOpacity
                      style={styles.completeGhostBtn}
                      onPress={togglePlay}
                      activeOpacity={0.85}
                    >
                      <Ionicons name="refresh" size={15} color="#FDE68A" />
                      <Text style={styles.completeGhostText}>पुनः सुनें</Text>
                    </TouchableOpacity>
                  </>
                ) : (
                  <TouchableOpacity
                    style={styles.completePrimaryBtn}
                    onPress={togglePlay}
                    activeOpacity={0.85}
                  >
                    <Ionicons name="refresh" size={16} color="#140E0C" />
                    <Text style={styles.completePrimaryText}>पुनः सुनें</Text>
                  </TouchableOpacity>
                )}
                {onSwitchToClassical && (
                  <TouchableOpacity
                    style={styles.completeGhostBtn}
                    onPress={() => {
                      handleClose();
                      onSwitchToClassical();
                    }}
                    activeOpacity={0.85}
                  >
                    <Text style={styles.completeGhostText}>श्लोक पाठ देखें</Text>
                  </TouchableOpacity>
                )}
              </View>
            </View>
          ) : (
            <View style={styles.controlsWrapper}>
              {/* Thin golden progress track */}
              <View style={styles.progressTrack}>
                <LinearGradient
                  colors={['#F59E0B', '#FDE68A']}
                  start={{ x: 0, y: 0 }}
                  end={{ x: 1, y: 0 }}
                  style={[styles.progressFill, { width: `${progressPct}%` }]}
                />
              </View>

              <View style={styles.timeRow}>
                <Text style={styles.timeText}>{formatTime(elapsedSec)}</Text>
                <Text style={styles.segmentTinyLabel} numberOfLines={1}>
                  {isPreparing
                    ? 'वाणी तैयार हो रही है...'
                    : networkSlowFallback
                    ? 'नेटवर्क धीमा है — स्थानीय वाणी चालू'
                    : currentSegment?.seqLabel || 'कथा प्रवाह'}
                </Text>
                <Text style={styles.timeText}>{formatTime(totalSec)}</Text>
              </View>

              {/* Transport buttons */}
              <View style={styles.controlsRow}>
                <TouchableOpacity
                  style={[styles.ctrlBtn, isCompact && styles.ctrlBtnCompact]}
                  onPress={() => goToSegment(-1)}
                  activeOpacity={0.8}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                  accessibilityLabel="पिछला प्रसंग"
                >
                  <Ionicons name="play-skip-back" size={isCompact ? 18 : 20} color="#FDE68A" />
                </TouchableOpacity>

                <TouchableOpacity
                  style={[styles.playPauseBtn, isCompact && styles.playPauseBtnCompact]}
                  onPress={togglePlay}
                  activeOpacity={0.75}
                  hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
                  accessibilityLabel={showPauseIcon ? 'विराम' : 'चलाएँ'}
                >
                  <LinearGradient
                    colors={['#FDE68A', '#F59E0B']}
                    style={StyleSheet.absoluteFill}
                    pointerEvents="none"
                  />
                  <Ionicons
                    name={showPauseIcon ? 'pause' : 'play'}
                    size={isCompact ? 24 : 28}
                    color="#140E0C"
                    style={showPauseIcon ? undefined : { marginLeft: 3 }}
                  />
                </TouchableOpacity>

                <TouchableOpacity
                  style={[styles.ctrlBtn, isCompact && styles.ctrlBtnCompact]}
                  onPress={() => goToSegment(1)}
                  activeOpacity={0.8}
                  hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
                  accessibilityLabel="अगला प्रसंग"
                >
                  <Ionicons name="play-skip-forward" size={isCompact ? 18 : 20} color="#FDE68A" />
                </TouchableOpacity>
              </View>
            </View>
          )}
        </View>
      </View>
  );
};

const styles = StyleSheet.create({
  root: {
    ...StyleSheet.absoluteFillObject,
    width: '100%',
    height: '100%',
    zIndex: 999,
    elevation: 999,
    backgroundColor: '#080402',
  },
  videoStageBackdrop: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: '#080402',
    justifyContent: 'center',
    alignItems: 'center',
    overflow: 'hidden',
  },
  videoFrame: {
    overflow: 'hidden',
    backgroundColor: 'transparent',
  },
  frameFeatherTop: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    height: 36,
  },
  frameFeatherBottom: {
    position: 'absolute',
    bottom: 0,
    left: 0,
    right: 0,
    height: 36,
  },
  topEdgeGradient: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    height: '18%',
  },
  bottomEdgeGradient: {
    position: 'absolute',
    bottom: 0,
    left: 0,
    right: 0,
    height: '28%',
  },
  centerTapArea: {
    position: 'absolute',
    left: 0,
    right: 0,
    zIndex: 5,
  },

  /* Top HUD */
  topHud: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    zIndex: 30,
    elevation: 30,
  },
  hudIconBtn: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: 'rgba(12, 7, 4, 0.55)',
    borderWidth: 1,
    borderColor: 'rgba(253, 230, 138, 0.35)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  hudRightPill: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 16,
    backgroundColor: 'rgba(12, 7, 4, 0.55)',
    borderWidth: 1,
    borderColor: 'rgba(253, 230, 138, 0.28)',
    maxWidth: '72%',
  },
  hudPillText: {
    fontSize: 12,
    fontWeight: '600',
    color: '#FEF3C7',
    fontVariant: ['tabular-nums'],
  },

  /* Bottom Minimal Controls */
  bottomContainer: {
    position: 'absolute',
    bottom: 0,
    left: 0,
    right: 0,
    zIndex: 30,
    elevation: 30,
  },
  controlsWrapper: {
    width: '100%',
    maxWidth: 520,
    alignSelf: 'center',
    paddingHorizontal: 14,
    paddingTop: 10,
    paddingBottom: 8,
    borderRadius: 20,
    backgroundColor: 'rgba(12, 7, 4, 0.48)',
    borderWidth: 1,
    borderColor: 'rgba(245, 158, 11, 0.22)',
  },
  progressTrack: {
    height: 4,
    borderRadius: 2,
    backgroundColor: 'rgba(255, 255, 255, 0.2)',
    overflow: 'hidden',
  },
  progressFill: {
    height: '100%',
    borderRadius: 2,
  },
  timeRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginTop: 6,
    gap: 8,
  },
  timeText: {
    fontSize: 11,
    color: '#E7E5E4',
    fontVariant: ['tabular-nums'],
  },
  segmentTinyLabel: {
    flex: 1,
    textAlign: 'center',
    fontSize: 11,
    fontWeight: '600',
    color: '#FDE68A',
  },
  controlsRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 24,
    marginTop: 8,
  },
  ctrlBtn: {
    width: 42,
    height: 42,
    borderRadius: 21,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: 'rgba(255, 255, 255, 0.1)',
    borderWidth: 1,
    borderColor: 'rgba(253, 230, 138, 0.35)',
  },
  ctrlBtnCompact: {
    width: 38,
    height: 38,
    borderRadius: 19,
  },
  playPauseBtn: {
    width: 58,
    height: 58,
    borderRadius: 29,
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
    shadowColor: '#F59E0B',
    shadowOffset: { width: 0, height: 3 },
    shadowOpacity: 0.45,
    shadowRadius: 10,
    elevation: 6,
  },
  playPauseBtnCompact: {
    width: 52,
    height: 52,
    borderRadius: 26,
  },

  /* Loading & Completion compact pills */
  loadingPill: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'center',
    gap: 10,
    paddingHorizontal: 16,
    paddingVertical: 10,
    borderRadius: 20,
    backgroundColor: 'rgba(12, 7, 4, 0.65)',
    borderWidth: 1,
    borderColor: 'rgba(245, 158, 11, 0.3)',
  },
  loadingPillText: {
    fontSize: 13,
    color: '#FEF3C7',
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
  },
  completePill: {
    width: '100%',
    maxWidth: 460,
    alignSelf: 'center',
    alignItems: 'center',
    paddingVertical: 16,
    paddingHorizontal: 16,
    borderRadius: 20,
    backgroundColor: 'rgba(12, 7, 4, 0.72)',
    borderWidth: 1,
    borderColor: 'rgba(245, 158, 11, 0.4)',
  },
  completeTitle: {
    fontSize: 16,
    fontWeight: 'bold',
    color: '#FEF3C7',
    fontFamily: Platform.OS === 'ios' ? 'Georgia' : 'serif',
    textAlign: 'center',
  },
  completeBtnRow: {
    flexDirection: 'row',
    gap: 10,
    marginTop: 12,
    flexWrap: 'wrap',
    justifyContent: 'center',
  },
  completePrimaryBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    paddingHorizontal: 18,
    paddingVertical: 10,
    borderRadius: 14,
    backgroundColor: '#F59E0B',
  },
  completePrimaryText: {
    fontSize: 13,
    fontWeight: 'bold',
    color: '#140E0C',
  },
  completeGhostBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    paddingHorizontal: 16,
    paddingVertical: 10,
    borderRadius: 14,
    borderWidth: 1.2,
    borderColor: 'rgba(253, 230, 138, 0.55)',
    backgroundColor: 'rgba(245, 158, 11, 0.14)',
  },
  completeGhostText: {
    fontSize: 13,
    fontWeight: '700',
    color: '#FDE68A',
  },
});
