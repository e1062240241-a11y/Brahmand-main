import AsyncStorage from '@react-native-async-storage/async-storage';
import { getAtharvavedChapter, translateAtharvavedBatch } from '../../src/services/api';
import { LIBRARY_CDN_BASE, fetchCdnJson } from './library-cdn';
import { loadCachedBookContent, removeCachedBookContent } from './book-cache';
import { resolveVerseTranslations } from './bhagavad-geeta-service';

const BOOK_NAME = 'atharvaved';
const TOTAL_CHAPTERS = 20;
const PREFETCH_AHEAD = 1;
const TRANSLATION_CACHE_PREFIX = 'atharvaved:trans:v2';
const TRANSLATION_BATCH_SIZE = 15;

export interface AtharvavedVerseTranslation {
  hindi: string;
  english: string;
}

const memoryBookCache = new Map<number, any[]>();
const memoryTranslationCache = new Map<number, Record<number, AtharvavedVerseTranslation>>();

const sanitizeDevanagariGlyphs = (text: string): string =>
  text.replace(/\uE003/g, 'ः').replace(/\uE28D/g, 'घ्').replace(/[\uE000-\uF8FF]/g, '');

const normalizeAtharvavedVerse = (verse: any): any => {
  const rawTranslations = verse?.translations;
  const { hindi, english } = resolveVerseTranslations(rawTranslations);
  const cleanText = typeof verse?.text === 'string' ? sanitizeDevanagariGlyphs(verse.text) : verse?.text;
  const cleanHindi = hindi ? sanitizeDevanagariGlyphs(hindi) : '';
  const cleanEnglish = english ? english.replace(/[\uE000-\uF8FF]/g, '') : '';
  return {
    ...verse,
    text: cleanText,
    translations: {
      ...(typeof rawTranslations === 'object' && !Array.isArray(rawTranslations) && rawTranslations ? rawTranslations : {}),
      ...(cleanHindi ? { hindi: cleanHindi } : {}),
      ...(cleanEnglish ? { english: cleanEnglish } : {}),
    },
  };
};

const chapterCacheKey = (num: number) => `${BOOK_NAME}:v2:chapter:${num}`;
const translationStorageKey = (kaandaNumber: number) => `${TRANSLATION_CACHE_PREFIX}:${kaandaNumber}`;

const readCachedTranslations = async (
  kaandaNumber: number,
): Promise<Record<number, AtharvavedVerseTranslation>> => {
  const inMem = memoryTranslationCache.get(kaandaNumber);
  if (inMem) return inMem;

  try {
    const raw = await AsyncStorage.getItem(translationStorageKey(kaandaNumber));
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') {
        const normalized: Record<number, AtharvavedVerseTranslation> = {};
        for (const [k, v] of Object.entries(parsed)) {
          const idx = Number(k);
          const entry = v as any;
          if (!Number.isNaN(idx) && entry && (entry.hindi || entry.english)) {
            normalized[idx] = {
              hindi: String(entry.hindi || ''),
              english: String(entry.english || ''),
            };
          }
        }
        memoryTranslationCache.set(kaandaNumber, normalized);
        return normalized;
      }
    }
  } catch (error) {
    console.warn('[Atharvaved] Failed to read cached translations:', error);
  }

  const empty: Record<number, AtharvavedVerseTranslation> = {};
  memoryTranslationCache.set(kaandaNumber, empty);
  return empty;
};

const writeCachedTranslations = async (
  kaandaNumber: number,
  updates: Record<number, AtharvavedVerseTranslation>,
) => {
  const current = await readCachedTranslations(kaandaNumber);
  const merged = { ...current, ...updates };
  memoryTranslationCache.set(kaandaNumber, merged);
  try {
    await AsyncStorage.setItem(translationStorageKey(kaandaNumber), JSON.stringify(merged));
  } catch (error) {
    console.warn('[Atharvaved] Failed to persist translations:', error);
  }
};

export const applyTranslationMapToVerses = (
  verses: any[],
  transMap: Record<number, AtharvavedVerseTranslation>,
): { verses: any[]; updatedCount: number } => {
  let updatedCount = 0;
  const nextVerses = verses.map((verse, idx) => {
    const entry = transMap[idx];
    if (!entry || (!entry.hindi && !entry.english)) return verse;
    const existing = resolveVerseTranslations(verse?.translations);
    if (existing.hindi === entry.hindi && existing.english === entry.english) {
      return verse;
    }
    updatedCount += 1;
    return {
      ...verse,
      translations: {
        ...(typeof verse?.translations === 'object' && verse?.translations ? verse.translations : {}),
        hindi: entry.hindi || existing.hindi,
        english: entry.english || existing.english,
      },
    };
  });
  return { verses: updatedCount > 0 ? nextVerses : verses, updatedCount };
};

const hasCompleteTranslations = (verses: any[]): boolean =>
  Array.isArray(verses) &&
  verses.length > 0 &&
  verses.every((v) => {
    const { hindi, english } = resolveVerseTranslations(v?.translations);
    return Boolean(hindi && english);
  });

const fetchAtharvavedChapter = async (num: number) => {
  try {
    const apiRes = await getAtharvavedChapter(num);
    const verses = apiRes?.data?.verses;
    if (Array.isArray(verses) && verses.length > 0) {
      return apiRes.data;
    }
  } catch {
    // Fall back to CDN below if API is unreachable
  }
  const cdnData = await fetchCdnJson(`${LIBRARY_CDN_BASE}/${BOOK_NAME}/chapter-${num}.json`, 4000);
  if (cdnData && Array.isArray(cdnData.verses) && cdnData.verses.length > 0) {
    return cdnData;
  }
  throw new Error(`Unable to load ${BOOK_NAME} chapter ${num}`);
};

export const loadAtharvavedChapter = async (chapterNumber: number) => {
  const cachedMem = memoryBookCache.get(chapterNumber);
  let verses: any[];
  if (cachedMem && cachedMem.length > 0) {
    verses = cachedMem;
  } else {
    verses = await loadCachedBookContent({
      cacheKey: chapterCacheKey(chapterNumber),
      fetcher: () => fetchAtharvavedChapter(chapterNumber),
      extractVerses: (data: any) => data?.verses ?? [],
      normalizeVerse: normalizeAtharvavedVerse,
      timeoutMessage: `Timed out loading ${BOOK_NAME} chapter ${chapterNumber}`,
    });
    if (verses.length > 0 && hasCompleteTranslations(verses)) {
      memoryBookCache.set(chapterNumber, verses);
    }
  }

  const cachedMap = await readCachedTranslations(chapterNumber);
  if (Object.keys(cachedMap).length > 0) {
    const merged = applyTranslationMapToVerses(verses, cachedMap).verses;
    memoryBookCache.set(chapterNumber, merged);
    return merged;
  }
  return verses;
};

export const fetchAtharvavedTranslations = async (
  kaandaNumber: number,
  items: { index: number; text: string }[],
): Promise<Record<number, AtharvavedVerseTranslation>> => {
  if (!items.length) return {};

  const cachedMap = await readCachedTranslations(kaandaNumber);
  const collected: Record<number, AtharvavedVerseTranslation> = {};
  const missing: { index: number; text: string }[] = [];

  for (const item of items) {
    const cached = cachedMap[item.index];
    if (cached && (cached.hindi || cached.english)) {
      collected[item.index] = cached;
    } else if (item.text?.trim()) {
      missing.push(item);
    }
  }

  for (let start = 0; start < missing.length; start += TRANSLATION_BATCH_SIZE) {
    const chunk = missing.slice(start, start + TRANSLATION_BATCH_SIZE);
    try {
      const res = await translateAtharvavedBatch(kaandaNumber, chunk);
      const rawMap = res?.data?.translations;
      if (rawMap && typeof rawMap === 'object') {
        const batchUpdates: Record<number, AtharvavedVerseTranslation> = {};
        for (const [k, v] of Object.entries(rawMap)) {
          const idx = Number(k);
          const entry = v as any;
          if (!Number.isNaN(idx) && entry && (entry.hindi || entry.english)) {
            const cleanEntry = {
              hindi: String(entry.hindi || ''),
              english: String(entry.english || ''),
            };
            collected[idx] = cleanEntry;
            batchUpdates[idx] = cleanEntry;
          }
        }
        if (Object.keys(batchUpdates).length > 0) {
          await writeCachedTranslations(kaandaNumber, batchUpdates);
        }
      }
    } catch (error) {
      console.warn(`[Atharvaved] Batch translation failed for kaanda ${kaandaNumber}:`, error);
    }
  }

  return collected;
};

export const prefetchAtharvavedChapters = (from: number, count: number = PREFETCH_AHEAD) => {
  for (let i = from; i <= Math.min(from + count - 1, TOTAL_CHAPTERS); i++) {
    loadAtharvavedChapter(i).catch(() => {});
  }
};

export const cleanupAtharvavedChapters = (currentChapter: number) => {
  for (let i = Math.max(1, currentChapter - 2); i < currentChapter; i++) {
    removeCachedBookContent(chapterCacheKey(i));
  }
};
