import AsyncStorage from '@react-native-async-storage/async-storage';
import { getRamcharitmanasKand, translateRamcharitmanasBatch } from '../../src/services/api';
import { LIBRARY_CDN_BASE, fetchCdnJson } from './library-cdn';
import { loadCachedBookContent, removeCachedBookContent } from './book-cache';
import { resolveVerseTranslations } from './bhagavad-geeta-service';

const BOOK_NAME = 'ramcharitmanas';
const TOTAL_CHAPTERS = 7;
const PREFETCH_AHEAD = 1;
const TRANSLATION_CACHE_PREFIX = 'ramcharitmanas:trans:v2';
const TRANSLATION_BATCH_SIZE = 15;

export interface RamcharitmanasVerseTranslation {
  hindi: string;
  english: string;
}

const memoryBookCache = new Map<number, any[]>();
const memoryTranslationCache = new Map<number, Record<number, RamcharitmanasVerseTranslation>>();

const normalizeChaupai = (verse: any): any => {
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

const chapterCacheKey = (num: number) => `${BOOK_NAME}:v2:chapter:${num}`;
const translationStorageKey = (kandNumber: number) => `${TRANSLATION_CACHE_PREFIX}:${kandNumber}`;

const readCachedTranslations = async (
  kandNumber: number,
): Promise<Record<number, RamcharitmanasVerseTranslation>> => {
  const inMem = memoryTranslationCache.get(kandNumber);
  if (inMem) return inMem;

  try {
    const raw = await AsyncStorage.getItem(translationStorageKey(kandNumber));
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') {
        const normalized: Record<number, RamcharitmanasVerseTranslation> = {};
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
        memoryTranslationCache.set(kandNumber, normalized);
        return normalized;
      }
    }
  } catch (error) {
    console.warn('[Ramcharitmanas] Failed to read cached translations:', error);
  }

  const empty: Record<number, RamcharitmanasVerseTranslation> = {};
  memoryTranslationCache.set(kandNumber, empty);
  return empty;
};

const writeCachedTranslations = async (
  kandNumber: number,
  updates: Record<number, RamcharitmanasVerseTranslation>,
) => {
  const current = await readCachedTranslations(kandNumber);
  const merged = { ...current, ...updates };
  memoryTranslationCache.set(kandNumber, merged);
  try {
    await AsyncStorage.setItem(translationStorageKey(kandNumber), JSON.stringify(merged));
  } catch (error) {
    console.warn('[Ramcharitmanas] Failed to persist translations:', error);
  }
};

export const applyTranslationMapToVerses = (
  verses: any[],
  transMap: Record<number, RamcharitmanasVerseTranslation>,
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

const fetchRamcharitmanasKand = async (num: number) => {
  const cdnData = await fetchCdnJson(`${LIBRARY_CDN_BASE}/${BOOK_NAME}/chapter-${num}.json`, 4000);
  if (cdnData && Array.isArray(cdnData.verses) && cdnData.verses.length > 0) {
    return cdnData;
  }
  const apiRes = await getRamcharitmanasKand(num);
  return apiRes.data;
};

export const loadRamcharitmanasKand = async (kandNumber: number) => {
  const cachedMem = memoryBookCache.get(kandNumber);
  let verses: any[];
  if (cachedMem && cachedMem.length > 0) {
    verses = cachedMem;
  } else {
    verses = await loadCachedBookContent({
      cacheKey: chapterCacheKey(kandNumber),
      fetcher: () => fetchRamcharitmanasKand(kandNumber),
      extractVerses: (data: any) => data?.verses ?? [],
      normalizeVerse: normalizeChaupai,
      timeoutMessage: `Timed out loading ${BOOK_NAME} chapter ${kandNumber}`,
    });
    if (verses.length > 0) {
      memoryBookCache.set(kandNumber, verses);
    }
  }

  const cachedMap = await readCachedTranslations(kandNumber);
  if (Object.keys(cachedMap).length > 0) {
    const merged = applyTranslationMapToVerses(verses, cachedMap).verses;
    memoryBookCache.set(kandNumber, merged);
    return merged;
  }
  return verses;
};

export const fetchRamcharitmanasTranslations = async (
  kandNumber: number,
  items: { index: number; text: string }[],
): Promise<Record<number, RamcharitmanasVerseTranslation>> => {
  if (!items.length) return {};

  const cachedMap = await readCachedTranslations(kandNumber);
  const collected: Record<number, RamcharitmanasVerseTranslation> = {};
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
      const res = await translateRamcharitmanasBatch(kandNumber, chunk);
      const rawMap = res?.data?.translations;
      if (rawMap && typeof rawMap === 'object') {
        const batchUpdates: Record<number, RamcharitmanasVerseTranslation> = {};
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
          await writeCachedTranslations(kandNumber, batchUpdates);
        }
      }
    } catch (error) {
      console.warn(`[Ramcharitmanas] Batch translation failed for kand ${kandNumber}:`, error);
    }
  }

  return collected;
};

export const prefetchRamcharitmanasChapters = (from: number, count: number = PREFETCH_AHEAD) => {
  for (let i = from; i <= Math.min(from + count - 1, TOTAL_CHAPTERS); i++) {
    loadRamcharitmanasKand(i).catch(() => {});
  }
};

export const cleanupRamcharitmanasChapters = (currentChapter: number) => {
  for (let i = Math.max(1, currentChapter - 2); i < currentChapter; i++) {
    removeCachedBookContent(chapterCacheKey(i));
  }
};
