import AsyncStorage from '@react-native-async-storage/async-storage';
import { getMahabharataBook, translateMahabharataBatch } from '../../src/services/api';
import { LIBRARY_CDN_BASE, fetchCdnJson } from './library-cdn';
import { loadCachedBookContent, removeCachedBookContent } from './book-cache';
import { resolveVerseTranslations } from './bhagavad-geeta-service';

const BOOK_NAME = 'mahabharata';
const TOTAL_CHAPTERS = 18;
const PREFETCH_AHEAD = 1;
const TRANSLATION_CACHE_PREFIX = 'mahabharata:trans:v3';
const TRANSLATION_BATCH_SIZE = 15;

export interface MahabharataVerseTranslation {
  hindi: string;
  english: string;
}

const memoryBookCache = new Map<number, any[]>();
const memoryTranslationCache = new Map<number, Record<number, MahabharataVerseTranslation>>();

const normalizeMahabharataVerse = (verse: any): any => {
  const rawTranslations = verse?.translations;
  const { hindi, english } = resolveVerseTranslations(rawTranslations);
  return {
    ...verse,
    translations: {
      ...(typeof rawTranslations === 'object' && !Array.isArray(rawTranslations) && rawTranslations ? rawTranslations : {}),
      ...(hindi ? { hindi } : {}),
      ...(english ? { english } : {}),
    },
  };
};

const chapterCacheKey = (num: number) => `${BOOK_NAME}:v3:chapter:${num}`;
const translationStorageKey = (bookNumber: number) => `${TRANSLATION_CACHE_PREFIX}:${bookNumber}`;

const readCachedTranslations = async (
  bookNumber: number,
): Promise<Record<number, MahabharataVerseTranslation>> => {
  const inMem = memoryTranslationCache.get(bookNumber);
  if (inMem) return inMem;

  try {
    const raw = await AsyncStorage.getItem(translationStorageKey(bookNumber));
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') {
        const normalized: Record<number, MahabharataVerseTranslation> = {};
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
        memoryTranslationCache.set(bookNumber, normalized);
        return normalized;
      }
    }
  } catch (error) {
    console.warn('[Mahabharata] Failed to read cached translations:', error);
  }

  const empty: Record<number, MahabharataVerseTranslation> = {};
  memoryTranslationCache.set(bookNumber, empty);
  return empty;
};

const writeCachedTranslations = async (
  bookNumber: number,
  updates: Record<number, MahabharataVerseTranslation>,
) => {
  const current = await readCachedTranslations(bookNumber);
  const merged = { ...current, ...updates };
  memoryTranslationCache.set(bookNumber, merged);
  try {
    await AsyncStorage.setItem(translationStorageKey(bookNumber), JSON.stringify(merged));
  } catch (error) {
    console.warn('[Mahabharata] Failed to persist translations:', error);
  }
};

export const applyTranslationMapToVerses = (
  verses: any[],
  transMap: Record<number, MahabharataVerseTranslation>,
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

const fetchMahabharataBook = async (num: number) => {
  const cdnData = await fetchCdnJson(`${LIBRARY_CDN_BASE}/${BOOK_NAME}/chapter-${num}.json`, 3500);
  if (cdnData && Array.isArray(cdnData.verses) && cdnData.verses.length > 0) {
    return cdnData;
  }
  try {
    const apiRes = await getMahabharataBook(num);
    const verses = apiRes?.data?.verses;
    if (Array.isArray(verses) && verses.length > 0) {
      return apiRes.data;
    }
  } catch {
    // Re-throw below if nothing resolved
  }
  throw new Error(`Unable to load ${BOOK_NAME} book ${num}`);
};

export const loadMahabharataBook = async (bookNumber: number) => {
  const cachedMem = memoryBookCache.get(bookNumber);
  let verses: any[];
  if (cachedMem && cachedMem.length > 0) {
    verses = cachedMem;
  } else {
    verses = await loadCachedBookContent({
      cacheKey: chapterCacheKey(bookNumber),
      fetcher: () => fetchMahabharataBook(bookNumber),
      extractVerses: (data: any) => data?.verses ?? [],
      normalizeVerse: normalizeMahabharataVerse,
      timeoutMessage: `Timed out loading ${BOOK_NAME} chapter ${bookNumber}`,
    });
    if (verses.length > 0) {
      memoryBookCache.set(bookNumber, verses);
    }
  }

  const cachedMap = await readCachedTranslations(bookNumber);
  if (Object.keys(cachedMap).length > 0) {
    const merged = applyTranslationMapToVerses(verses, cachedMap).verses;
    memoryBookCache.set(bookNumber, merged);
    return merged;
  }
  return verses;
};

export const fetchMahabharataTranslations = async (
  bookNumber: number,
  items: { index: number; text: string }[],
): Promise<Record<number, MahabharataVerseTranslation>> => {
  if (!items.length) return {};

  const cachedMap = await readCachedTranslations(bookNumber);
  const collected: Record<number, MahabharataVerseTranslation> = {};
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
      const res = await translateMahabharataBatch(bookNumber, chunk);
      const rawMap = res?.data?.translations;
      if (rawMap && typeof rawMap === 'object') {
        const batchUpdates: Record<number, MahabharataVerseTranslation> = {};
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
          await writeCachedTranslations(bookNumber, batchUpdates);
        }
      }
    } catch (error) {
      console.warn(`[Mahabharata] Batch translation failed for book ${bookNumber}:`, error);
    }
  }

  return collected;
};

export const prefetchMahabharataChapters = (from: number, count: number = PREFETCH_AHEAD) => {
  for (let i = from; i <= Math.min(from + count - 1, TOTAL_CHAPTERS); i++) {
    loadMahabharataBook(i).catch(() => {});
  }
};

export const cleanupMahabharataChapters = (currentChapter: number) => {
  for (let i = Math.max(1, currentChapter - 2); i < currentChapter; i++) {
    removeCachedBookContent(chapterCacheKey(i));
  }
};
