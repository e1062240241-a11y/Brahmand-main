import React, { Component, ReactNode, useEffect, useRef, useState } from 'react';
import { View, StyleSheet, Platform, Image, AppState } from 'react-native';
import { Asset } from 'expo-asset';
import { isVideoUrl } from '../utils/mediaQuality';

let ExpoVideoModule: any = null;
try {
  ExpoVideoModule = require('expo-video');
} catch (e) {}

/**
 * Checks if a VideoPlayer object is valid and has not been released natively.
 */
export const isPlayerValid = (player: any): boolean => {
  if (!player) return false;
  try {
    if (player.released === true || player.isReleased === true) return false;
    // Accessing a getter on a released SharedObject in expo-modules-core will throw a CodedException.
    const _ = player.status;
    const _live = player.isLive;
    return true;
  } catch (e) {
    return false;
  }
};

/**
 * Custom hook that wraps expo-video's player creation with safe deferred cleanup,
 * preventing native "Cannot use shared object that was already released" errors
 * during component unmounts and prop reconciliation.
 */
const DEFERRED_RELEASE_MS = 500;

const silenceAndPausePlayer = (p: any) => {
  if (!p) return;
  try {
    if (isPlayerValid(p)) {
      try { p.audioMixingMode = 'mixWithOthers'; } catch (_e) {}
      try { p.muted = true; } catch (_e) {}
      try { p.volume = 0; } catch (_e) {}
      try { p.pause(); } catch (_e) {}
    }
  } catch (_e) {}
};

const actuallyReleasePlayer = (p: any) => {
  if (!p) return;
  silenceAndPausePlayer(p);
  try {
    if (typeof p.release === 'function') p.release();
    else if (typeof p.destroy === 'function') p.destroy();
  } catch (_e) {}
};

const safeReleasePlayer = (p: any, delayMs = 0) => {
  silenceAndPausePlayer(p);
  const doRelease = () => actuallyReleasePlayer(p);
  if (delayMs > 0) {
    setTimeout(doRelease, delayMs);
  } else {
    doRelease();
  }
};

export const useSafeVideoPlayer = (
  source: string | any | null,
  setup?: (player: any) => void
) => {
  const [player, setPlayer] = useState<any>(null);
  const playerRef = useRef<any>(null);
  const releaseTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const seekTimeRef = useRef(0);
  const [appActive, setAppActive] = useState(() => AppState.currentState !== 'background');
  const isMountedRef = useRef(true);
  const sourceKey = typeof source === 'string' ? source : JSON.stringify(source);
  const prevSourceKeyRef = useRef(sourceKey);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (Platform.OS === 'web') return;
    const subscription = AppState.addEventListener('change', (nextAppState) => {
      if (nextAppState === 'background') {
        const p = playerRef.current;
        if (p) {
          try {
            if (isPlayerValid(p) && typeof p.currentTime === 'number') {
              seekTimeRef.current = p.currentTime;
            }
          } catch (_e) {}
        }
        setAppActive(false);
      } else if (nextAppState === 'active') {
        setAppActive(true);
      }
    });
    return () => subscription.remove();
  }, []);

  useEffect(() => {
    if (!ExpoVideoModule) return;

    if (prevSourceKeyRef.current !== sourceKey) {
      seekTimeRef.current = 0;
      prevSourceKeyRef.current = sourceKey;
    }

    if (!source || !appActive) {
      return;
    }

    let newPlayer: any = null;
    try {
      if (ExpoVideoModule.createVideoPlayer) {
        newPlayer = ExpoVideoModule.createVideoPlayer(source);
      } else if (ExpoVideoModule.VideoPlayer) {
        newPlayer = new ExpoVideoModule.VideoPlayer(source);
      }
    } catch (e) {
      console.warn('[useSafeVideoPlayer] Error creating player:', e);
    }

    if (!newPlayer) return;

    try {
      newPlayer.staysActiveInBackground = false;
    } catch (_e) {}

    if (setup) {
      try { setup(newPlayer); } catch (e) {
        console.warn('[useSafeVideoPlayer] Error running setup:', e);
      }
    }

    try {
      newPlayer.staysActiveInBackground = false;
    } catch (_e) {}

    if (seekTimeRef.current > 0.25) {
      try {
        newPlayer.currentTime = seekTimeRef.current;
      } catch (_e) {
        try {
          if (typeof newPlayer.seekTo === 'function') newPlayer.seekTo(seekTimeRef.current);
        } catch (_e2) {}
      }
    }

    const stalePlayer = playerRef.current;
    playerRef.current = newPlayer;
    setPlayer(newPlayer);

    if (stalePlayer && stalePlayer !== newPlayer) {
      safeReleasePlayer(stalePlayer, DEFERRED_RELEASE_MS);
    }

    return () => {
      if (releaseTimerRef.current) {
        clearTimeout(releaseTimerRef.current);
        releaseTimerRef.current = null;
      }
      if (newPlayer) {
        try {
          if (isPlayerValid(newPlayer) && typeof newPlayer.currentTime === 'number') {
            seekTimeRef.current = newPlayer.currentTime;
          }
        } catch (_e) {}
        playerRef.current = null;
        if (isMountedRef.current) {
          setPlayer(null);
        }
        safeReleasePlayer(newPlayer, DEFERRED_RELEASE_MS);
      }
    };
  }, [sourceKey, appActive]);

  return player;
};

interface SafeVideoViewProps {
  player: any;
  ExpoVideoModule?: any;
  source?: any;
  posterSource?: any;
  style?: any;
  contentFit?: any;
  surfaceType?: 'textureView' | 'surfaceView';
  nativeControls?: boolean;
  allowsPictureInPicture?: boolean;
  allowsVideoFrameAnalysis?: boolean;
  playsInline?: boolean;
  useExoShutter?: boolean;
  onFirstFrameRender?: () => void;
  onError?: (error: any) => void;
  fallback?: ReactNode;
}

interface SafeVideoViewState {
  hasError: boolean;
}

export class SafeVideoView extends Component<SafeVideoViewProps, SafeVideoViewState> {
  state: SafeVideoViewState = { hasError: false };

  static getDerivedStateFromError(_: any): SafeVideoViewState {
    return { hasError: true };
  }

  componentDidCatch(error: any, errorInfo: any) {
    console.warn('[SafeVideoView] Caught error in VideoView render:', error, errorInfo);
  }

  componentDidUpdate(prevProps: SafeVideoViewProps) {
    if (prevProps.player !== this.props.player && this.state.hasError) {
      this.setState({ hasError: false });
    }
  }

  render() {
    const { player, ExpoVideoModule: propModule, source, posterSource, fallback, ...restProps } = this.props;
    const effectiveExpoModule = propModule || ExpoVideoModule;

    if (Platform.OS === 'web' && source) {
      const fitMode = this.props.contentFit || 'fill';
      const cssObjectFit = fitMode === 'contain' ? 'contain' : (fitMode === 'cover' ? 'cover' : 'fill');
      let resolvedSrc: string | undefined;
      if (typeof source === 'string') {
        resolvedSrc = source;
      } else if (source && typeof source === 'object') {
        resolvedSrc = source.uri || source.default;
      } else if (typeof source === 'number') {
        try {
          resolvedSrc = Asset.fromModule(source)?.uri;
        } catch (_e) {}
      }
      if (!resolvedSrc) {
        resolvedSrc = (Image as any).resolveAssetSource?.(source)?.uri || (typeof source === 'string' ? source : undefined);
      }

      const flatStyle = (StyleSheet.flatten(this.props.style) as any) || {};
      const resolvedBorderRadius =
        typeof flatStyle.borderRadius === 'number'
          ? flatStyle.borderRadius
          : flatStyle.position === 'absolute'
          ? 0
          : 12;

      return (
        <video
          src={resolvedSrc}
          controls={false}
          autoPlay
          loop
          muted
          playsInline
          onCanPlay={(e) => {
            try {
              const el = e.currentTarget;
              if (el.paused) {
                el.play().catch(() => {});
              }
            } catch {}
          }}
          style={{
            width: '100%',
            height: '100%',
            objectFit: cssObjectFit,
            borderRadius: resolvedBorderRadius,
            backgroundColor: 'transparent',
            display: 'block',
          }}
        />
      );
    }

    const posterResizeMode = this.props.contentFit === 'contain' ? 'contain' : 'cover';

    if (this.state.hasError || !effectiveExpoModule?.VideoView || !isPlayerValid(player)) {
      if (fallback) return fallback;
      if (posterSource) {
        const posterUri = typeof posterSource === 'string' ? posterSource : posterSource?.uri;
        if (!posterUri || !isVideoUrl(posterUri)) {
          return <Image source={typeof posterSource === 'string' ? { uri: posterSource } : posterSource} style={[styles.defaultFallback, this.props.style]} resizeMode={posterResizeMode} />;
        }
      }
      return <View style={[styles.defaultFallback, this.props.style]} />;
    }

    const VideoViewComponent = effectiveExpoModule.VideoView;
    const {
      playsInline: _playsInline,
      useExoShutter: propUseExoShutter,
      onError: _onError,
      style: _style,
      surfaceType: propSurfaceType,
      ...nativeVideoProps
    } = restProps;
    const androidOnlyProps =
      Platform.OS === 'android'
        ? {
            surfaceType: propSurfaceType ?? 'textureView',
            useExoShutter: propUseExoShutter ?? true,
          }
        : {};

    const containerBaseStyle = posterSource ? styles.transparentWrapper : styles.defaultFallback;

    return (
      <View style={[containerBaseStyle, styles.containerOverflow, this.props.style]}>
        <VideoViewComponent
          player={player}
          allowsVideoFrameAnalysis={this.props.allowsVideoFrameAnalysis ?? false}
          style={styles.videoFill}
          {...androidOnlyProps}
          {...nativeVideoProps}
        />
      </View>
    );
  }
}

const styles = StyleSheet.create({
  defaultFallback: {
    backgroundColor: '#000',
  },
  transparentWrapper: {
    backgroundColor: 'transparent',
  },
  containerOverflow: {
    overflow: 'hidden',
  },
  videoFill: {
    flex: 1,
    width: '100%',
    height: '100%',
  },
});
