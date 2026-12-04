import AsyncStorage from '@react-native-async-storage/async-storage';
import { getUpanishadsChapter, translateUpanishadsBatch } from '../../src/services/api';
import { LIBRARY_CDN_BASE, fetchCdnJson } from './library-cdn';
import { loadCachedBookContent, removeCachedBookContent } from './book-cache';
import { resolveVerseTranslations } from './bhagavad-geeta-service';
import upanishadsData from '../../assets/data/upanishads_data.json';

const BOOK_NAME = 'upanishads';
const TOTAL_CHAPTERS = 20;
const PREFETCH_AHEAD = 1;
const TRANSLATION_CACHE_PREFIX = 'upanishads:trans:v2';
const TRANSLATION_BATCH_SIZE = 15;

export interface UpanishadVerseTranslation {
  hindi: string;
  english: string;
}

const memoryBookCache = new Map<number, any[]>();
const memoryTranslationCache = new Map<number, Record<number, UpanishadVerseTranslation>>();

const localUpanishadMap = new Map<string, any>();
(upanishadsData as any[]).forEach((v) => {
  if (v?.chapter && v?.verse) {
    localUpanishadMap.set(`${v.chapter}:${v.verse}`, v);
  }
});

const normalizeUpanishadVerse = (verse: any): any => {
  const localMatch = localUpanishadMap.get(`${verse?.chapter}:${verse?.verse}`);
  const rawTranslations = verse?.translations;
  const baseResolved = resolveVerseTranslations(rawTranslations);
  const localResolved = resolveVerseTranslations(localMatch?.translations);
  const hindi = localResolved.hindi || baseResolved.hindi;
  const english = localResolved.english || baseResolved.english;

  return {
    ...verse,
    translations: {
      ...(typeof rawTranslations === 'object' && !Array.isArray(rawTranslations) && rawTranslations ? rawTranslations : {}),
      ...(typeof localMatch?.translations === 'object' && localMatch?.translations ? localMatch.translations : {}),
      ...(hindi ? { hindi } : {}),
      ...(english ? { english } : {}),
    },
  };
};

const chapterCacheKey = (num: number) => `${BOOK_NAME}:v2:chapter:${num}`;
const translationStorageKey = (chapterNumber: number) => `${TRANSLATION_CACHE_PREFIX}:${chapterNumber}`;

const readCachedTranslations = async (
  chapterNumber: number,
): Promise<Record<number, UpanishadVerseTranslation>> => {
  const inMem = memoryTranslationCache.get(chapterNumber);
  if (inMem) return inMem;

  try {
    const raw = await AsyncStorage.getItem(translationStorageKey(chapterNumber));
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') {
        const normalized: Record<number, UpanishadVerseTranslation> = {};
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
        memoryTranslationCache.set(chapterNumber, normalized);
        return normalized;
      }
    }
  } catch (error) {
    console.warn('[Upanishads] Failed to read cached translations:', error);
  }

  const empty: Record<number, UpanishadVerseTranslation> = {};
  memoryTranslationCache.set(chapterNumber, empty);
  return empty;
};

const writeCachedTranslations = async (
  chapterNumber: number,
  updates: Record<number, UpanishadVerseTranslation>,
) => {
  const current = await readCachedTranslations(chapterNumber);
  const merged = { ...current, ...updates };
  memoryTranslationCache.set(chapterNumber, merged);
  try {
    await AsyncStorage.setItem(translationStorageKey(chapterNumber), JSON.stringify(merged));
  } catch (error) {
    console.warn('[Upanishads] Failed to persist translations:', error);
  }
};

export const applyTranslationMapToVerses = (
  verses: any[],
  transMap: Record<number, UpanishadVerseTranslation>,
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

const getLocalUpanishadChapter = (num: number) => {
  const localVerses = (upanishadsData as any[]).filter((v) => v?.chapter === num);
  if (localVerses.length) {
    return { book: BOOK_NAME, chapter: num, total_verses: localVerses.length, verses: localVerses };
  }
  return null;
};

const fetchUpanishadsChapter = async (num: number) => {
  const local = getLocalUpanishadChapter(num);
  if (local) return local;
  const cdnData = await fetchCdnJson(`${LIBRARY_CDN_BASE}/${BOOK_NAME}/chapter-${num}.json`, 3500);
  if (cdnData && Array.isArray(cdnData.verses) && cdnData.verses.length > 0) {
    return cdnData;
  }
  try {
    const apiRes = await getUpanishadsChapter(num);
    const verses = apiRes?.data?.verses;
    if (Array.isArray(verses) && verses.length > 0) {
      return apiRes.data;
    }
  } catch {
    // Re-throw below if nothing resolved
  }
  throw new Error(`Unable to load ${BOOK_NAME} chapter ${num}`);
};

export const loadUpanishadChapter = async (chapterNumber: number) => {
  const cachedMem = memoryBookCache.get(chapterNumber);
  let verses: any[];
  if (cachedMem && cachedMem.length > 0) {
    verses = cachedMem;
  } else {
    verses = await loadCachedBookContent({
      cacheKey: chapterCacheKey(chapterNumber),
      fetcher: () => fetchUpanishadsChapter(chapterNumber),
      extractVerses: (data: any) => data?.verses ?? [],
      normalizeVerse: normalizeUpanishadVerse,
      timeoutMessage: `Timed out loading ${BOOK_NAME} chapter ${chapterNumber}`,
      fallback: () => getLocalUpanishadChapter(chapterNumber),
    });
    if (verses.length > 0) {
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

export const fetchUpanishadsTranslations = async (
  chapterNumber: number,
  items: { index: number; text: string }[],
): Promise<Record<number, UpanishadVerseTranslation>> => {
  if (!items.length) return {};

  const cachedMap = await readCachedTranslations(chapterNumber);
  const collected: Record<number, UpanishadVerseTranslation> = {};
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
      const res = await translateUpanishadsBatch(chapterNumber, chunk);
      const rawMap = res?.data?.translations;
      if (rawMap && typeof rawMap === 'object') {
        const batchUpdates: Record<number, UpanishadVerseTranslation> = {};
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
          await writeCachedTranslations(chapterNumber, batchUpdates);
        }
      }
    } catch (error) {
      console.warn(`[Upanishads] Batch translation failed for chapter ${chapterNumber}:`, error);
    }
  }

  return collected;
};

export const prefetchUpanishadsChapters = (from: number, count: number = PREFETCH_AHEAD) => {
  for (let i = from; i <= Math.min(from + count - 1, TOTAL_CHAPTERS); i++) {
    loadUpanishadChapter(i).catch(() => {});
  }
};

export const cleanupUpanishadsChapters = (currentChapter: number) => {
  for (let i = Math.max(1, currentChapter - 2); i < currentChapter; i++) {
    removeCachedBookContent(chapterCacheKey(i));
  }
};
