import AsyncStorage from '@react-native-async-storage/async-storage';
import { getRigvedaChapter, translateRigvedaBatch } from '../../src/services/api';
import { LIBRARY_CDN_BASE, fetchCdnJson } from './library-cdn';
import { loadCachedBookContent, removeCachedBookContent } from './book-cache';
import { resolveVerseTranslations } from './bhagavad-geeta-service';

const BOOK_NAME = 'rigveda';
const TOTAL_CHAPTERS = 10;
const PREFETCH_AHEAD = 1;
const TRANSLATION_CACHE_PREFIX = 'rigveda:trans:v2';
const TRANSLATION_BATCH_SIZE = 15;

export interface RigvedaVerseTranslation {
  hindi: string;
  english: string;
}

const memoryBookCache = new Map<number, any[]>();
const memoryTranslationCache = new Map<number, Record<number, RigvedaVerseTranslation>>();

const normalizeRigvedaVerse = (verse: any): any => {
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
const translationStorageKey = (mandalaNumber: number) => `${TRANSLATION_CACHE_PREFIX}:${mandalaNumber}`;

const readCachedTranslations = async (
  mandalaNumber: number,
): Promise<Record<number, RigvedaVerseTranslation>> => {
  const inMem = memoryTranslationCache.get(mandalaNumber);
  if (inMem) return inMem;

  try {
    const raw = await AsyncStorage.getItem(translationStorageKey(mandalaNumber));
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') {
        const normalized: Record<number, RigvedaVerseTranslation> = {};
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
        memoryTranslationCache.set(mandalaNumber, normalized);
        return normalized;
      }
    }
  } catch (error) {
    console.warn('[Rigveda] Failed to read cached translations:', error);
  }

  const empty: Record<number, RigvedaVerseTranslation> = {};
  memoryTranslationCache.set(mandalaNumber, empty);
  return empty;
};

const writeCachedTranslations = async (
  mandalaNumber: number,
  updates: Record<number, RigvedaVerseTranslation>,
) => {
  const current = await readCachedTranslations(mandalaNumber);
  const merged = { ...current, ...updates };
  memoryTranslationCache.set(mandalaNumber, merged);
  try {
    await AsyncStorage.setItem(translationStorageKey(mandalaNumber), JSON.stringify(merged));
  } catch (error) {
    console.warn('[Rigveda] Failed to persist translations:', error);
  }
};

export const applyTranslationMapToVerses = (
  verses: any[],
  transMap: Record<number, RigvedaVerseTranslation>,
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

const fetchRigvedaChapter = async (num: number) => {
  try {
    const apiRes = await getRigvedaChapter(num);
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

export const loadRigvedaChapter = async (chapterNumber: number) => {
  const cachedMem = memoryBookCache.get(chapterNumber);
  let verses: any[];
  if (cachedMem && cachedMem.length > 0) {
    verses = cachedMem;
  } else {
    verses = await loadCachedBookContent({
      cacheKey: chapterCacheKey(chapterNumber),
      fetcher: () => fetchRigvedaChapter(chapterNumber),
      extractVerses: (data: any) => data?.verses ?? [],
      normalizeVerse: normalizeRigvedaVerse,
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

export const fetchRigvedaTranslations = async (
  mandalaNumber: number,
  items: { index: number; text: string }[],
): Promise<Record<number, RigvedaVerseTranslation>> => {
  if (!items.length) return {};

  const cachedMap = await readCachedTranslations(mandalaNumber);
  const collected: Record<number, RigvedaVerseTranslation> = {};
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
      const res = await translateRigvedaBatch(mandalaNumber, chunk);
      const rawMap = res?.data?.translations;
      if (rawMap && typeof rawMap === 'object') {
        const batchUpdates: Record<number, RigvedaVerseTranslation> = {};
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
          await writeCachedTranslations(mandalaNumber, batchUpdates);
        }
      }
    } catch (error) {
      console.warn(`[Rigveda] Batch translation failed for mandala ${mandalaNumber}:`, error);
    }
  }

  return collected;
};

export const prefetchRigvedaChapters = (from: number, count: number = PREFETCH_AHEAD) => {
  for (let i = from; i <= Math.min(from + count - 1, TOTAL_CHAPTERS); i++) {
    loadRigvedaChapter(i).catch(() => {});
  }
};

export const cleanupRigvedaChapters = (currentChapter: number) => {
  for (let i = Math.max(1, currentChapter - 2); i < currentChapter; i++) {
    removeCachedBookContent(chapterCacheKey(i));
  }
};
