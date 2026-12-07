import { Platform } from 'react-native';
import { API_URL } from './api';

export type SpeechLanguage = 'sanskrit' | 'hindi' | 'english';

export interface ReciteOptions {
  text: string;
  secondaryText?: string; // Optional: translation to recite right after Sanskrit shloka completes
  chapter?: number;
  verse?: number;
  type?: SpeechLanguage;
  rate?: number;
  pitch?: number;
  voiceGender?: 'female' | 'male';
  offlineOnly?: boolean;
  onStart?: () => void;
  onDone?: () => void;
  onStopped?: () => void;
  onError?: (error: any) => void;
  onSegmentChange?: (segmentText: string, index: number, total: number) => void;
}

let ExpoSpeech: any = null;
try {
  ExpoSpeech = require('expo-speech');
} catch {
  ExpoSpeech = null;
}

let ExpoAudio: any = null;
try {
  ExpoAudio = require('expo-audio');
} catch {
  ExpoAudio = null;
}

const HAS_SPOKEN_RE = /[\u0900-\u097FA-Za-z0-9]/;

const getCappedTtsText = (raw: string, maxChars: number = 900): string => {
  const cleaned = (raw || '').trim();
  if (cleaned.length <= maxChars) return cleaned;
  const slice = cleaned.slice(0, maxChars);
  const lastBreak = Math.max(
    slice.lastIndexOf('॥'),
    slice.lastIndexOf('।'),
    slice.lastIndexOf('.'),
    slice.lastIndexOf('\n'),
    slice.lastIndexOf(' ')
  );
  return (lastBreak > 120 ? slice.slice(0, lastBreak + 1) : slice).trim();
};

export const getVerseRecitationUrls = (
  chapter?: number,
  verse?: number,
  mode: 'sanskrit' | 'hindi' | 'english' | 'both' = 'sanskrit',
  voiceGender: 'female' | 'male' = 'female',
  fallbackText: string = '',
  speed: number = 1.0
): string[] => {
  const chosenVoice =
    mode === 'english'
      ? 'neerja'
      : voiceGender === 'male'
      ? 'madhur'
      : 'swara';
  const ttsLang = mode === 'english' ? 'en' : 'hi';
  const urls: string[] = [];

  if (API_URL) {
    if (typeof chapter === 'number' && typeof verse === 'number') {
      const ch = Math.max(1, Math.min(18, chapter));
      const v = Math.max(1, verse);
      urls.push(`${API_URL}/api/library/bhagavad-gita/audio/${ch}/${v}?mode=${mode}&voice=${chosenVoice}`);
    }
    const cappedText = getCappedTtsText(fallbackText, 900);
    if (cappedText) {
      urls.push(
        `${API_URL}/api/library/bhagavad-gita/tts?text=${encodeURIComponent(cappedText)}&lang=${ttsLang}&voice=${chosenVoice}&speed=${speed.toFixed(2)}`
      );
    }
  }

  return urls;
};

/**
 * Refine Sanskrit Devanagari text for authentic pronunciation in speech engines:
 * 1. Clean Vedic cantillations, brackets, and Devanagari/ASCII verse numbering (e.g. ।।1.1।।, ॥१॥).
 * 2. Normalize ASCII colon visargas (e.g. विश्वत: -> विश्वतः) and smooth Avagraha ('ऽ').
 * 3. Restore Visarga ('ः') phonetics (which Hindi voices ignore/drop).
 * 4. Convert word/pada-final Anusvara ('ं') before space/danda to 'म्'.
 */
export const prepareSanskritForTTS = (text: string): string => {
  if (!text || typeof text !== 'string') return '';

  let t = text.trim();
  // Clean Vedic swaras/cantillations (Udatta, Anudatta, Svarita, Vedic extensions)
  t = t.replace(/[\u1CD0-\u1CFF\u0951-\u0954\uA8E0-\uA8FF\u0970\u0971]/g, '');
  // Replace inline/trailing Devanagari & ASCII verse numbers like ।।1.1।। or ॥१॥ with pause marker ॥
  t = t.replace(/(?:।।|॥|\/\/|\|\|)\s*[\d०-९]+(?:[.\-][\d०-९]+)*\s*(?:।।|॥|\/\/|\|\|)/g, '॥ ');
  t = t.replace(/^\s*[\d०-९]+(?:\.[\d०-९]+)*\.?\s*/, '');
  t = t.replace(/\s*[\d०-९]+(?:\.[\d०-९]+)*\.?\s*$/, '');
  t = t.replace(/\([^)]*\)/g, '');
  t = t.replace(/\[[^\]]*\]/g, '');

  // Normalize ASCII colon used as visarga after Devanagari letters
  t = t.replace(/([\u0900-\u097F]):/g, '$1ः');

  // Smooth Avagraha (ऽ) so Sandhi flows seamlessly
  t = t.replace(/ऽ/g, '');

  // Visarga phonetics
  t = t.replace(/ाः/g, 'ाह');
  t = t.replace(/िः/g, 'िहि');
  t = t.replace(/ीः/g, 'ीहि');
  t = t.replace(/ुः/g, 'ुहु');
  t = t.replace(/ूः/g, 'ूहु');
  t = t.replace(/ेः/g, 'ेहे');
  t = t.replace(/ैः/g, 'ैहे');
  t = t.replace(/ोः/g, 'ोहो');
  t = t.replace(/([क-ह]़?)ः/g, '$1ह');
  t = t.replace(/ः/g, 'ह');

  // Pada-ending Anusvara before punctuation/space/line-break -> 'म्'
  t = t.replace(/([क-ह]़?[ा-ौ]?)ं(?=[\s।॥,.\n]|$)/g, '$1म्');

  return t;
};

/**
 * Clean Hindi translation text for natural, accurate speech recitation.
 */
export const cleanHindiForTTS = (text: string): string => {
  if (!text || typeof text !== 'string') return '';
  let t = text.trim();
  t = t.replace(/^(?:।।|॥|\/\/|\|\|)?\s*[\d०-९]+(?:\.[\d०-९]+)?(?:\s*--\s*[\d०-९]+(?:\.[\d०-९]+)?)?\s*(?:।।|॥|\/\/|\|\|)?\.?\s*/gm, '');
  t = t.replace(/(?:।।|॥|\/\/|\|\|)\s*[\d०-९]+(?:\.[\d०-९]+)?\s*(?:।।|॥|\/\/|\|\|)/g, '। ');
  t = t.replace(/\s*\([^)]*टिप्पणी[^)]*\)\s*/g, ' ');
  t = t.replace(/\s*\[[^\]]*टिप्पणी[^\]]*\]\s*/g, ' ');
  t = t.replace(/\s*\([^)]*प0[^)]*\)\s*/g, ' ');
  t = t.replace(/\s*\(\s*([^)]*?):?\s*\)\s*/g, ' ');
  t = t.replace(/\s*\[\s*([^\]]*?):?\s*\]\s*/g, ' ');
  t = t.replace(/([\u093E-\u094C])[\u093E-\u094C]+/g, '$1');
  t = t.replace(/\s*--\s*/g, ', ');
  t = t.replace(/\s*-\s*/g, ' ');
  t = t.replace(/\s+/g, ' ').trim();
  return t;
};

/**
 * Clean English translation text for natural speech while preserving parenthesized clarifications.
 */
export const cleanEnglishForTTS = (text: string): string => {
  if (!text || typeof text !== 'string') return '';
  let t = text.trim();
  if (!t || t.toLowerCase().includes('did not comment')) return '';
  t = t.replace(/^(?:।।|॥|\/\/|\|\|)?\s*\d+(?:\.\d+)?(?:\s*[-–—]{1,2}\s*\d+(?:\.\d+)?)?\s*(?:।।|॥|\/\/|\|\|)?\.?\s*/gm, '');
  t = t.replace(/(?:।।|॥|\/\/|\|\|)\s*\d+(?:\.\d+)?\s*(?:।।|॥|\/\/|\|\|)/g, '. ');
  t = t.replace(/\(\s*([^)]*?)\s*\)/g, ', $1, ');
  t = t.replace(/\[\s*([^\]]*?)\s*\]/g, ' $1 ');
  t = t.replace(/\s*--\s*/g, ', ');
  t = t.replace(/,\s*,+/g, ',');
  t = t.replace(/\s+([,.;:!?])/g, '$1');
  t = t.replace(/\s+/g, ' ').trim();
  return t;
};

export interface SpeechSegment {
  text: string;
  pauseMs: number;
  isSanskrit?: boolean;
  lang?: SpeechLanguage;
}

const splitLongPhrase = (phrase: string, maxLen: number = 220): string[] => {
  const clean = (phrase || '').trim();
  if (clean.length <= maxLen) return clean ? [clean] : [];
  const out: string[] = [];
  let rest = clean;
  while (rest.length > maxLen) {
    const win = rest.slice(0, maxLen);
    const cut = Math.max(win.lastIndexOf(','), win.lastIndexOf(';'), win.lastIndexOf(' '));
    const splitAt = cut > Math.floor(maxLen / 3) ? cut : maxLen;
    const part = rest.slice(0, splitAt).trim();
    if (part && HAS_SPOKEN_RE.test(part)) out.push(part);
    rest = rest.slice(splitAt).replace(/^[\s,;]+/, '');
  }
  if (rest && HAS_SPOKEN_RE.test(rest)) out.push(rest);
  return out;
};

/**
 * Split text into rhythmic chanting segments with natural breath pauses.
 */
export const splitIntoMeditativeSegments = (
  rawText: string,
  modeOrIsSanskrit: SpeechLanguage | boolean = 'sanskrit'
): SpeechSegment[] => {
  if (!rawText || typeof rawText !== 'string') return [];

  const mode: SpeechLanguage =
    typeof modeOrIsSanskrit === 'boolean'
      ? (modeOrIsSanskrit ? 'sanskrit' : 'hindi')
      : modeOrIsSanskrit;

  if (mode === 'sanskrit') {
    const t = prepareSanskritForTTS(rawText);
    if (!t || !HAS_SPOKEN_RE.test(t)) return [];

    const segments: SpeechSegment[] = [];

    const speakerMatch = t.match(/^([^\n]+उवाच[^\n]*)(?:\n+|।+|\s+)/);
    let rest = t;
    if (speakerMatch) {
      const heading = speakerMatch[1].trim();
      if (HAS_SPOKEN_RE.test(heading)) {
        segments.push({ text: heading, pauseMs: 300, isSanskrit: true, lang: 'sanskrit' });
      }
      rest = t.slice(speakerMatch[0].length).trim();
    }

    const rawLines = rest.split(/\n+/).map((l) => l.trim()).filter((l) => l && HAS_SPOKEN_RE.test(l));
    for (const line of rawLines) {
      const subLines = line
        .split(/(?<=[।॥])/)
        .map((s) => s.trim())
        .filter((s) => s && HAS_SPOKEN_RE.test(s));
      if (!subLines.length) continue;
      for (let i = 0; i < subLines.length; i++) {
        const isLast = i === subLines.length - 1;
        const pause = isLast ? 350 : 250;
        const parts = splitLongPhrase(subLines[i], 220);
        parts.forEach((part, pIdx) => {
          segments.push({
            text: part,
            pauseMs: pIdx === parts.length - 1 ? pause : 120,
            isSanskrit: true,
            lang: 'sanskrit',
          });
        });
      }
    }
    return segments;
  } else {
    const cleaned = mode === 'english' ? cleanEnglishForTTS(rawText) : cleanHindiForTTS(rawText);
    if (!cleaned || !HAS_SPOKEN_RE.test(cleaned)) return [];
    const sentences = cleaned
      .split(/(?<=[.?!।;])\s+/)
      .map((s) => s.trim())
      .filter((s) => s && HAS_SPOKEN_RE.test(s));
    const finalSentences = sentences.length ? sentences : [cleaned];
    const segments: SpeechSegment[] = [];
    finalSentences.forEach((s, idx) => {
      const isLast = idx === finalSentences.length - 1;
      const pause = isLast ? 350 : 250;
      const parts = splitLongPhrase(s, 220);
      parts.forEach((part, pIdx) => {
        segments.push({
          text: part,
          pauseMs: pIdx === parts.length - 1 ? pause : 120,
          isSanskrit: false,
          lang: mode,
        });
      });
    });
    return segments;
  }
};

/**
 * Clean text specifically for speech recitation
 */
export const sanitizeForSpeech = (rawText: string, type: SpeechLanguage = 'sanskrit'): string => {
  if (!rawText || typeof rawText !== 'string') return '';

  if (type === 'sanskrit') {
    return prepareSanskritForTTS(rawText);
  }
  if (type === 'hindi') {
    return cleanHindiForTTS(rawText);
  }
  return cleanEnglishForTTS(rawText);
};

interface SpeechChunk {
  text: string;
  lang: SpeechLanguage;
  segments: SpeechSegment[];
  urls: string[];
}

const buildTtsChunks = (
  segments: SpeechSegment[],
  lang: SpeechLanguage,
  voiceGender: 'female' | 'male',
  rate: number,
  maxChunkChars: number = 680
): SpeechChunk[] => {
  if (!segments.length) return [];

  const chosenVoice =
    lang === 'english'
      ? 'neerja'
      : voiceGender === 'male'
      ? 'madhur'
      : 'swara';
  const ttsLang = lang === 'english' ? 'en' : 'hi';

  const chunks: SpeechChunk[] = [];
  let currentSegs: SpeechSegment[] = [];
  let currentText = '';

  const flush = () => {
    const clean = currentText.trim();
    if (!clean || !HAS_SPOKEN_RE.test(clean)) {
      currentSegs = [];
      currentText = '';
      return;
    }
    const urls: string[] = [];
    if (API_URL) {
      urls.push(
        `${API_URL}/api/library/bhagavad-gita/tts?text=${encodeURIComponent(clean)}&lang=${ttsLang}&voice=${chosenVoice}&speed=${rate.toFixed(2)}`
      );
    }
    chunks.push({ text: clean, lang, segments: currentSegs, urls });
    currentSegs = [];
    currentText = '';
  };

  for (const seg of segments) {
    const segText = seg.text.trim();
    if (!segText || !HAS_SPOKEN_RE.test(segText)) continue;
    const candidate = currentText ? `${currentText} ${segText}` : segText;
    if (currentText && candidate.length > maxChunkChars) {
      flush();
    }
    currentSegs.push(seg);
    currentText = currentText ? `${currentText} ${segText}` : segText;
  }
  flush();

  return chunks;
};

class GitaSpeechService {
  private isCurrentlySpeaking: boolean = false;
  private currentStopCallback: (() => void) | null = null;
  private activeCancelCallback: (() => void) | null = null;
  private currentAudioPlayer: any = null;
  private currentAudioSubscription: any = null;
  private currentWebAudio: any = null;
  private isCancelled: boolean = false;
  private speechSessionId: number = 0;
  private latestSpeakRequestId: number = 0;
  private segmentTimer: any = null;
  private backendTimeoutId: ReturnType<typeof setTimeout> | null = null;
  private usedNativeSpeech: boolean = false;
  private audioModeReadyPromise: Promise<void> | null = null;

  private ensureAudioModeConfigured(): Promise<void> {
    if (Platform.OS === 'web' || !ExpoAudio || typeof ExpoAudio.setAudioModeAsync !== 'function') {
      return Promise.resolve();
    }
    if (!this.audioModeReadyPromise) {
      this.audioModeReadyPromise = Promise.race([
        Promise.resolve(
          ExpoAudio.setAudioModeAsync({
            playsInSilentMode: true,
            shouldPlayInBackground: false,
            interruptionMode: 'mixWithOthers',
          })
        ).catch(() => {
          this.audioModeReadyPromise = null;
        }),
        new Promise<void>((resolve) => setTimeout(resolve, 350)),
      ]).then(() => undefined);
    }
    return this.audioModeReadyPromise;
  }

  private stopActiveAudioPlayers(): void {
    if (Platform.OS === 'web' && this.currentWebAudio) {
      try {
        this.currentWebAudio.pause();
        this.currentWebAudio.currentTime = 0;
        this.currentWebAudio.src = '';
      } catch {}
      this.currentWebAudio = null;
    }
    if (this.currentAudioSubscription?.remove) {
      try {
        this.currentAudioSubscription.remove();
      } catch {}
      this.currentAudioSubscription = null;
    }
    if (this.currentAudioPlayer) {
      const player = this.currentAudioPlayer;
      this.currentAudioPlayer = null;
      try { player.volume = 0; } catch {}
      try { player.pause(); } catch {}
      // Defer native player release off the UI cancel tick so AVPlayer/ExoPlayer never deadlock the main thread.
      setTimeout(() => {
        try {
          if (typeof player.remove === 'function') player.remove();
          else if (typeof player.release === 'function') player.release();
        } catch {}
      }, 250);
    }
  }

  public isSpeechAvailable(): boolean {
    if (Platform.OS === 'web') {
      return typeof window !== 'undefined';
    }
    const hasExpoSpeech = ExpoSpeech !== null && typeof ExpoSpeech.speak === 'function';
    const hasExpoAudio = ExpoAudio !== null && typeof ExpoAudio.createAudioPlayer === 'function';
    return hasExpoSpeech || hasExpoAudio;
  }

  public async stop(invalidatePendingRequests: boolean = true): Promise<void> {
    if (invalidatePendingRequests) {
      this.latestSpeakRequestId++;
    }
    this.isCancelled = true;
    this.speechSessionId++;
    this.isCurrentlySpeaking = false;
    if (this.segmentTimer) {
      clearTimeout(this.segmentTimer);
      this.segmentTimer = null;
    }
    if (this.backendTimeoutId) {
      clearTimeout(this.backendTimeoutId);
      this.backendTimeoutId = null;
    }
    if (this.activeCancelCallback) {
      const cancelCb = this.activeCancelCallback;
      this.activeCancelCallback = null;
      try { cancelCb(); } catch {}
    }
    if (this.currentStopCallback) {
      const cb = this.currentStopCallback;
      this.currentStopCallback = null;
      try { cb(); } catch {}
    }
    try {
      this.stopActiveAudioPlayers();
      if (Platform.OS === 'web') {
        if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
          window.speechSynthesis.cancel();
        }
      }
      if (this.usedNativeSpeech && ExpoSpeech && typeof ExpoSpeech.stop === 'function') {
        this.usedNativeSpeech = false;
        // Fire-and-forget so cancelling audio returns instantaneously without blocking JS/UI thread
        Promise.resolve(ExpoSpeech.stop()).catch(() => {});
      }
    } catch (e) {
      console.warn('GitaSpeechService: error stopping speech', e);
    }
  }

  public async isSpeaking(): Promise<boolean> {
    if (this.currentAudioPlayer && this.currentAudioPlayer.playing) {
      return true;
    }
    if (this.currentWebAudio && !this.currentWebAudio.paused) {
      return true;
    }
    try {
      if (Platform.OS === 'web') {
        return typeof window !== 'undefined' && window.speechSynthesis ? window.speechSynthesis.speaking : false;
      }
      if (ExpoSpeech && typeof ExpoSpeech.isSpeakingAsync === 'function') {
        return await ExpoSpeech.isSpeakingAsync();
      }
    } catch {}
    return this.isCurrentlySpeaking;
  }

  /**
   * Pre-warm the next TTS chunk URL on the backend so synthesis finishes before the current chunk ends.
   */
  private prewarmUrl(url?: string): void {
    if (!url || !url.includes('/tts?')) return;
    fetch(url, { method: 'GET' }).catch(() => {});
  }

  /**
   * Stream audio from a URL list with automatic failover to the next mirror.
   * Resolves `true` if audio finished playing cleanly, `false` if playback failed/timed out before finishing.
   */
  private playAudioFromUrlList(
    urls: string[],
    rate: number = 1.0,
    sessionId: number,
    startupTimeoutMs: number = 8500,
    onStart?: () => void
  ): Promise<boolean> {
    return new Promise((resolve) => {
      if (!urls.length) {
        resolve(false);
        return;
      }

      let urlIndex = 0;
      let settled = false;
      let hasStarted = false;

      const clearStartupTimer = () => {
        if (this.backendTimeoutId) {
          clearTimeout(this.backendTimeoutId);
          this.backendTimeoutId = null;
        }
      };

      const finish = (ok: boolean) => {
        if (settled) return;
        settled = true;
        if (this.activeCancelCallback === onCancel) {
          this.activeCancelCallback = null;
        }
        clearStartupTimer();
        if (!ok) {
          this.stopActiveAudioPlayers();
        }
        resolve(ok);
      };

      const onCancel = () => finish(false);
      this.activeCancelCallback = onCancel;

      const resetStartupTimer = () => {
        clearStartupTimer();
        this.backendTimeoutId = setTimeout(() => {
          this.backendTimeoutId = null;
          if (!hasStarted && !settled && !this.isCancelled && sessionId === this.speechSessionId) {
            console.warn('[GitaSpeech] Audio startup timed out, advancing/falling back');
            tryNextUrl();
          }
        }, startupTimeoutMs);
      };

      const tryNextUrl = async () => {
        if (settled || this.isCancelled || sessionId !== this.speechSessionId) {
          this.stopActiveAudioPlayers();
          finish(false);
          return;
        }

        if (urlIndex >= urls.length) {
          finish(false);
          return;
        }

        const currentUrl = urls[urlIndex];
        urlIndex++;
        const isServerScaledTts = currentUrl.includes('/tts?');
        const effectiveRate = isServerScaledTts ? 1.0 : rate;

        resetStartupTimer();

        if (Platform.OS === 'web' && typeof Audio !== 'undefined') {
          try {
            this.stopActiveAudioPlayers();
            const webAudio = new Audio(currentUrl);
            this.currentWebAudio = webAudio;
            webAudio.playbackRate = effectiveRate;

            webAudio.onplay = () => {
              if (settled || this.isCancelled || sessionId !== this.speechSessionId) {
                this.stopActiveAudioPlayers();
                return;
              }
              hasStarted = true;
              clearStartupTimer();
              onStart?.();
            };
            webAudio.onended = () => {
              if (this.currentWebAudio === webAudio) {
                this.currentWebAudio = null;
              }
              finish(!(this.isCancelled || sessionId !== this.speechSessionId));
            };
            webAudio.onerror = () => {
              if (settled || this.isCancelled || sessionId !== this.speechSessionId) {
                finish(false);
                return;
              }
              tryNextUrl();
            };
            webAudio.play().catch(() => tryNextUrl());
          } catch {
            tryNextUrl();
          }
          return;
        }

        if (!ExpoAudio || typeof ExpoAudio.createAudioPlayer !== 'function') {
          tryNextUrl();
          return;
        }

        try {
          this.stopActiveAudioPlayers();
          if (this.isCancelled || sessionId !== this.speechSessionId) {
            finish(false);
            return;
          }

          await this.ensureAudioModeConfigured();

          if (this.isCancelled || sessionId !== this.speechSessionId) {
            finish(false);
            return;
          }

          const player = ExpoAudio.createAudioPlayer(currentUrl, { keepAudioSessionActive: false });
          this.currentAudioPlayer = player;

          let rateApplied = false;
          const applyPlaybackRate = () => {
            if (rateApplied || effectiveRate === 1.0) return;
            rateApplied = true;
            try {
              if (typeof player.setPlaybackRate === 'function') {
                player.setPlaybackRate(effectiveRate);
              } else if ('playbackRate' in player) {
                player.playbackRate = effectiveRate;
              }
            } catch {}
          };

          let hasFinished = false;

          const sub = player.addListener('playbackStatusUpdate', (status: any) => {
            if (settled || this.isCancelled || sessionId !== this.speechSessionId) {
              // Tear down only once if still attached to this session's player
              if (this.currentAudioPlayer === player) {
                this.stopActiveAudioPlayers();
              }
              finish(false);
              return;
            }

            if (status.error) {
              console.warn(`[GitaSpeech] Player error for ${currentUrl}:`, status.error);
              this.stopActiveAudioPlayers();
              tryNextUrl();
              return;
            }

            if (status.isLoaded) {
              applyPlaybackRate();
            }

            if (status.playing && !hasStarted) {
              hasStarted = true;
              clearStartupTimer();
              applyPlaybackRate();
              onStart?.();
            }

            if (status.didJustFinish && !hasFinished) {
              hasFinished = true;
              this.stopActiveAudioPlayers();
              finish(true);
            }
          });
          this.currentAudioSubscription = sub;

          if (!this.isCancelled && sessionId === this.speechSessionId) {
            player.play();
          } else {
            this.stopActiveAudioPlayers();
            finish(false);
          }
        } catch (err) {
          console.warn(`[GitaSpeech] Exception loading ${currentUrl}:`, err);
          this.stopActiveAudioPlayers();
          tryNextUrl();
        }
      };

      tryNextUrl();
    });
  }

  /**
   * Speak verse text using chunked, pre-buffered neural recitation audio with per-chunk offline TTS fallback.
   */
  public async speak(options: ReciteOptions): Promise<void> {
    const {
      text,
      secondaryText,
      chapter,
      verse,
      type = 'sanskrit',
      rate,
      voiceGender = 'female',
      offlineOnly = false,
      onStart,
      onDone,
      onStopped,
      onError,
      onSegmentChange,
    } = options;

    const myRequestId = ++this.latestSpeakRequestId;
    const wasSpeaking = this.isCurrentlySpeaking || Boolean(this.currentAudioPlayer) || Boolean(this.currentWebAudio);
    await this.stop(false);
    if (wasSpeaking && Platform.OS !== 'web') {
      await new Promise((resolve) => setTimeout(resolve, 65));
    }
    if (myRequestId !== this.latestSpeakRequestId) {
      return;
    }

    const sessionId = ++this.speechSessionId;
    this.isCancelled = false;
    this.isCurrentlySpeaking = true;
    this.currentStopCallback = onStopped || null;

    const finalRate = rate ?? 1.0;

    const primarySegments = splitIntoMeditativeSegments(text, type)
      .filter((s) => Boolean(s.text && HAS_SPOKEN_RE.test(s.text)))
      .map((s) => ({ ...s, isSanskrit: type === 'sanskrit', lang: type }));

    const secondaryLang: SpeechLanguage = secondaryText?.startsWith('Meaning:') ? 'english' : 'hindi';
    const secondarySegments = secondaryText
      ? splitIntoMeditativeSegments(secondaryText, secondaryLang)
          .filter((s) => Boolean(s.text && HAS_SPOKEN_RE.test(s.text)))
          .map((s) => ({ ...s, isSanskrit: false, lang: secondaryLang }))
      : [];

    const allSegments = [...primarySegments, ...secondarySegments];

    if (!allSegments.length) {
      this.isCurrentlySpeaking = false;
      this.currentStopCallback = null;
      onDone?.();
      return;
    }

    onSegmentChange?.(allSegments[0].text, 0, allSegments.length);

    let notifiedStart = false;
    const notifyStart = () => {
      if (!notifiedStart && !this.isCancelled && sessionId === this.speechSessionId) {
        notifiedStart = true;
        onStart?.();
      }
    };

    // Fast path for Gita pre-cached audio when chapter & verse are provided
    const usePreCachedGitaAudio =
      !offlineOnly && typeof chapter === 'number' && typeof verse === 'number' && primarySegments.length > 0;

    if (usePreCachedGitaAudio) {
      const fullTextToSpeak = secondaryText
        ? `${text}\n\n${secondaryText}`
        : sanitizeForSpeech(text, type);
      const mode: 'sanskrit' | 'hindi' | 'english' | 'both' = secondaryText ? 'both' : type;
      const gitaUrls = getVerseRecitationUrls(chapter, verse, mode, voiceGender, fullTextToSpeak, finalRate);
      if (gitaUrls.length > 0) {
        const ok = await this.playAudioFromUrlList(gitaUrls, finalRate, sessionId, 4500, notifyStart);
        if (this.isCancelled || sessionId !== this.speechSessionId) return;
        if (ok) {
          this.isCurrentlySpeaking = false;
          this.currentStopCallback = null;
          onDone?.();
          return;
        }
      }
    }

    // Chunked, pre-buffered neural TTS path (works for texts of any length, e.g. 8,000-char Rigveda Suktas)
    if (!offlineOnly && API_URL) {
      const chunks: SpeechChunk[] = [
        ...buildTtsChunks(primarySegments, type, voiceGender, finalRate),
        ...buildTtsChunks(secondarySegments, secondaryLang, voiceGender, finalRate),
      ];

      if (chunks.length > 0) {
        let segOffset = 0;

        for (let i = 0; i < chunks.length; i++) {
          if (this.isCancelled || sessionId !== this.speechSessionId) return;

          const chunk = chunks[i];
          const nextChunk = chunks[i + 1];
          if (nextChunk?.urls?.[0]) {
            this.prewarmUrl(nextChunk.urls[0]);
          }

          const chunkSegStart = segOffset;
          segOffset += chunk.segments.length;

          const startChunkSegments = () => {
            notifyStart();
            if (!onSegmentChange || !chunk.segments.length) return;
            let localIdx = 0;
            onSegmentChange(chunk.segments[0].text, chunkSegStart, allSegments.length);
            const tick = () => {
              if (this.isCancelled || sessionId !== this.speechSessionId) return;
              localIdx++;
              if (localIdx < chunk.segments.length) {
                onSegmentChange(chunk.segments[localIdx].text, chunkSegStart + localIdx, allSegments.length);
                const d = Math.max(1800, chunk.segments[localIdx].text.length * 80);
                this.segmentTimer = setTimeout(tick, d);
              }
            };
            if (chunk.segments.length > 1) {
              const firstD = Math.max(1800, chunk.segments[0].text.length * 80);
              this.segmentTimer = setTimeout(tick, firstD);
            }
          };

          const played = await this.playAudioFromUrlList(
            chunk.urls,
            finalRate,
            sessionId,
            8500,
            startChunkSegments
          );

          if (this.segmentTimer) {
            clearTimeout(this.segmentTimer);
            this.segmentTimer = null;
          }

          if (this.isCancelled || sessionId !== this.speechSessionId) return;

          if (!played) {
            // Seamless per-chunk offline fallback so playback never breaks mid-hymn
            const offlineOk = await this.speakOfflineSegments(
              chunk.segments,
              chunk.lang,
              finalRate,
              sessionId,
              notifyStart,
              (segText, localIdx) => onSegmentChange?.(segText, chunkSegStart + localIdx, allSegments.length)
            );
            if (this.isCancelled || sessionId !== this.speechSessionId) return;
            if (!offlineOk && !notifiedStart && i === 0) {
              this.isCurrentlySpeaking = false;
              this.currentStopCallback = null;
              onError?.(new Error('Audio playback engine is currently unavailable'));
              return;
            }
          }
        }

        if (!this.isCancelled && sessionId === this.speechSessionId) {
          this.isCurrentlySpeaking = false;
          this.currentStopCallback = null;
          onDone?.();
        }
        return;
      }
    }

    // Pure offline fallback
    const ok = await this.speakOfflineSegments(
      allSegments,
      type,
      finalRate,
      sessionId,
      notifyStart,
      (segText, idx) => onSegmentChange?.(segText, idx, allSegments.length)
    );
    if (this.isCancelled || sessionId !== this.speechSessionId) return;
    this.isCurrentlySpeaking = false;
    this.currentStopCallback = null;
    if (ok) {
      onDone?.();
    } else {
      onError?.(new Error('Audio playback engine is currently unavailable'));
    }
  }

  /**
   * Speak segments sequentially via platform TTS (Web speechSynthesis / ExpoSpeech) with stall watchdogs.
   */
  private speakOfflineSegments(
    segments: SpeechSegment[],
    defaultLang: SpeechLanguage,
    rate: number,
    sessionId: number,
    onStart?: () => void,
    onSegmentChange?: (segmentText: string, index: number) => void
  ): Promise<boolean> {
    if (!segments.length) return Promise.resolve(true);

    return new Promise((resolve) => {
      let index = 0;
      let anySucceeded = false;
      let settled = false;

      const finishOffline = (ok: boolean) => {
        if (settled) return;
        settled = true;
        if (this.activeCancelCallback === cancelOffline) {
          this.activeCancelCallback = null;
        }
        resolve(ok);
      };
      const cancelOffline = () => finishOffline(false);
      this.activeCancelCallback = cancelOffline;

      if (Platform.OS === 'web' && typeof window !== 'undefined' && 'speechSynthesis' in window) {
        const playNextWeb = () => {
          if (settled || this.isCancelled || sessionId !== this.speechSessionId) {
            finishOffline(false);
            return;
          }
          if (index >= segments.length) {
            finishOffline(anySucceeded);
            return;
          }

          const seg = segments[index];
          const segIndex = index;
          index++;

          onSegmentChange?.(seg.text, segIndex);
          const segLang = seg.isSanskrit ? 'hi-IN' : ((seg.lang || defaultLang) === 'english' ? 'en-IN' : 'hi-IN');

          let advanced = false;
          const advance = (succeeded: boolean) => {
            if (advanced) return;
            advanced = true;
            if (succeeded) anySucceeded = true;
            if (this.segmentTimer) {
              clearTimeout(this.segmentTimer);
              this.segmentTimer = null;
            }
            if (this.isCancelled || sessionId !== this.speechSessionId) {
              finishOffline(false);
              return;
            }
            this.segmentTimer = setTimeout(playNextWeb, seg.pauseMs);
          };

          try {
            const utterance = new SpeechSynthesisUtterance(seg.text);
            utterance.lang = segLang;
            utterance.rate = Math.max(0.75, rate * 0.85);
            const watchdogMs = Math.max(8000, seg.text.length * 140 + 4000);
            this.segmentTimer = setTimeout(() => advance(true), watchdogMs);

            utterance.onstart = () => {
              if (this.isCancelled || sessionId !== this.speechSessionId) return;
              anySucceeded = true;
              onStart?.();
            };
            utterance.onend = () => advance(true);
            utterance.onerror = () => advance(false);
            window.speechSynthesis.speak(utterance);
          } catch {
            advance(false);
          }
        };

        playNextWeb();
        return;
      }

      if (ExpoSpeech && typeof ExpoSpeech.speak === 'function') {
        let startedOnce = false;
        const triggerStart = () => {
          if (!startedOnce) {
            startedOnce = true;
            onStart?.();
          }
        };

        const playNextNative = () => {
          if (settled || this.isCancelled || sessionId !== this.speechSessionId) {
            finishOffline(false);
            return;
          }
          if (index >= segments.length) {
            finishOffline(anySucceeded);
            return;
          }

          const seg = segments[index];
          const segIndex = index;
          index++;

          onSegmentChange?.(seg.text, segIndex);
          const segLang = seg.isSanskrit ? 'hi-IN' : ((seg.lang || defaultLang) === 'english' ? 'en-IN' : 'hi-IN');

          let advanced = false;
          let segWatchdog: ReturnType<typeof setTimeout> | null = null;
          const advance = (succeeded: boolean) => {
            if (advanced) return;
            advanced = true;
            if (segWatchdog) {
              clearTimeout(segWatchdog);
              segWatchdog = null;
            }
            if (succeeded) anySucceeded = true;
            if (this.isCancelled || sessionId !== this.speechSessionId) {
              finishOffline(false);
              return;
            }
            this.segmentTimer = setTimeout(playNextNative, seg.pauseMs);
          };

          try {
            if (segIndex === 0) {
              triggerStart();
            }
            const watchdogMs = Math.max(8000, seg.text.length * 140 + 4000);
            segWatchdog = setTimeout(() => advance(true), watchdogMs);

            this.usedNativeSpeech = true;
            ExpoSpeech.speak(seg.text, {
              language: segLang,
              rate: Math.max(0.75, rate * 0.85),
              pitch: 1.0,
              onStart: () => {
                if (this.isCancelled || sessionId !== this.speechSessionId) return;
                anySucceeded = true;
                triggerStart();
              },
              onDone: () => advance(true),
              onStopped: () => {
                if (segWatchdog) clearTimeout(segWatchdog);
                if (sessionId !== this.speechSessionId || this.isCancelled) {
                  finishOffline(false);
                }
              },
              onError: () => advance(false),
            });
          } catch {
            advance(false);
          }
        };

        playNextNative();
        return;
      }

      finishOffline(false);
    });
  }
}

export const gitaSpeechService = new GitaSpeechService();
export default gitaSpeechService;
