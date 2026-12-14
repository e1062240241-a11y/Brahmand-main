import AsyncStorage from '@react-native-async-storage/async-storage';
import { api, translateClassicBookBatch } from './api';

export type ClassicBookId =
  | 'garuda-purana'
  | 'devi-bhagavatam'
  | 'advaita-bodha-deepika'
  | 'science-of-breath'
  | 'devi-mahatmyam'
  | 'shrimad-bhagavat-mahapuran'
  | 'shiva-purana';

export interface ClassicSection {
  number: string;
  heading?: string;
  text: string;
  sanskrit?: string;
  hindi?: string;
  translations?: {
    hindi?: string;
    english?: string;
  };
}

export interface ClassicSectionTranslation {
  hindi: string;
  sanskrit?: string;
}

export interface ClassicChapterIndexItem {
  chapter: number;
  title: string;
  subtitle?: string;
  section_count: number;
}

export interface ClassicBookChaptersResponse {
  id: ClassicBookId;
  title: string;
  title_hi: string;
  subtitle: string;
  author: string;
  chapter_label: string;
  total_chapters: number;
  chapters: ClassicChapterIndexItem[];
}

export interface ClassicBookChapter {
  book_id: ClassicBookId;
  book_title: string;
  book_title_hi: string;
  author: string;
  chapter_label: string;
  total_chapters: number;
  chapter: number;
  title: string;
  subtitle?: string;
  sections: ClassicSection[];
}

export interface ClassicBookMeta {
  id: ClassicBookId;
  title: string;
  titleHi: string;
  subtitle: string;
  author: string;
  chapterLabel: string;
  totalChapters: number;
  accentColor: string;
  keywords: string;
}

export const CLASSIC_BOOKS_META: Record<ClassicBookId, ClassicBookMeta> = {
  'garuda-purana': {
    id: 'garuda-purana',
    title: 'Garuda Purana',
    titleHi: 'गरुड़ पुराण (सारोद्धार)',
    subtitle: 'SĀRODDHĀRA · VISHNU & GARUDA',
    author: 'Ernest Wood & S.V. Subrahmanyam',
    chapterLabel: 'Chapter',
    totalChapters: 16,
    accentColor: '#3B429F',
    keywords: 'garuda purana garud saroddhara vishnu dharma liberation गरुड़ पुराण',
  },
  'devi-bhagavatam': {
    id: 'devi-bhagavatam',
    title: 'Sri Devi Bhagavatam',
    titleHi: 'श्रीमद् देवी भागवत महापुराण',
    subtitle: '12 SKANDHAS · DIVINE MOTHER ŚAKTI',
    author: 'Swami Vijnanananda',
    chapterLabel: 'Skandha',
    totalChapters: 12,
    accentColor: '#A82E3A',
    keywords: 'devi bhagavatam bhagavata purana shakti durga gayatri देवी भागवत',
  },
  'advaita-bodha-deepika': {
    id: 'advaita-bodha-deepika',
    title: 'Advaita Bodha Deepika',
    titleHi: 'अद्वैत बोध दीपिका',
    subtitle: 'LAMP OF NON-DUAL KNOWLEDGE',
    author: 'Śrī Karapātra Swāmi',
    chapterLabel: 'Chapter',
    totalChapters: 9,
    accentColor: '#C46D1B',
    keywords: 'advaita bodha deepika vedanta non dual self atman brahman अद्वैत बोध दीपिका',
  },
  'science-of-breath': {
    id: 'science-of-breath',
    title: 'Science of Breath',
    titleHi: 'प्राण और श्वास विज्ञान',
    subtitle: 'YOGIC PRĀṆĀYĀMA PHILOSOPHY',
    author: 'Yogi Ramacharaka',
    chapterLabel: 'Chapter',
    totalChapters: 16,
    accentColor: '#1B6B63',
    keywords: 'science of breath pranayama prana yoga breathing yogi प्राण श्वास',
  },
  'devi-mahatmyam': {
    id: 'devi-mahatmyam',
    title: 'Devi Mahatmyam',
    titleHi: 'श्री दुर्गा सप्तशती',
    subtitle: '13 CHAPTERS · DURGA SAPTASHATI',
    author: 'Sage Mārkandeya',
    chapterLabel: 'Chapter',
    totalChapters: 13,
    accentColor: '#9E1B32',
    keywords: 'devi mahatmyam durga saptashati chandi path markandeya shakti दुर्गा सप्तशती देवी माहात्म्यम्',
  },
  'shrimad-bhagavat-mahapuran': {
    id: 'shrimad-bhagavat-mahapuran',
    title: 'Shrimad Bhagavat Mahapuran',
    titleHi: 'श्रीमद्भागवत महापुराण',
    subtitle: '12 SKANDHAS · SHRI KRISHNA LEELA',
    author: 'Maharishi Vedavyasa',
    chapterLabel: 'Skandha',
    totalChapters: 12,
    accentColor: '#4338CA',
    keywords: 'shrimad bhagavat mahapuran bhagwat krishna shukadeva skandha श्रीमद्भागवत महापुराण भागवत',
  },
  'shiva-purana': {
    id: 'shiva-purana',
    title: 'Shiva Purana',
    titleHi: 'शिव पुराण',
    subtitle: '7 SAMHITAS · GLORY OF LORD SHIVA',
    author: 'Maharishi Vedavyasa',
    chapterLabel: 'Samhita',
    totalChapters: 7,
    accentColor: '#475569',
    keywords: 'shiva purana shiv mahadev jyotirlinga rudra om namah shivaya शिव पुराण महादेव',
  },
};

export const isClassicBookId = (value: string): value is ClassicBookId =>
  Object.prototype.hasOwnProperty.call(CLASSIC_BOOKS_META, value);

const memoryIndexCache = new Map<string, ClassicBookChaptersResponse>();
const memoryChapterCache = new Map<string, ClassicBookChapter>();
const memoryTranslationCache = new Map<string, Record<number, ClassicSectionTranslation>>();

const IDX_PREFIX = 'classic_book_idx_v1_';
const CH_PREFIX = 'classic_book_ch_v2_';
const TRANS_PREFIX = 'classic_book_trans_v1_';
const TRANSLATION_BATCH_SIZE = 15;

const isValidHindiText = (text?: string): boolean => {
  const s = (text || '').trim();
  if (!s) return false;
  const devMatches = s.match(/[\u0900-\u097F]/g);
  if (!devMatches || devMatches.length === 0) return false;
  const latinMatches = s.match(/[A-Za-z]/g);
  return devMatches.length >= (latinMatches ? latinMatches.length : 0);
};

const cleanEnglishForTranslation = (text: string): string => {
  return (text || '')
    .trim()
    .replace(/\bs\s+o\b/g, 'so')
    .replace(/\binto\s+xicated\b/g, 'intoxicated')
    .replace(/\baccr\s+ues\b/g, 'accrues')
    .replace(/\s+([,;:.!?])/g, '$1')
    .replace(/,\./g, ',')
    .replace(/[āâ]/g, 'a')
    .replace(/[ĀÂ]/g, 'A')
    .replace(/[īî]/g, 'i')
    .replace(/[ĪÎ]/g, 'I')
    .replace(/[ūû]/g, 'u')
    .replace(/[ŪÛ]/g, 'U')
    .replace(/ṛ/g, 'ri')
    .replace(/Ṛ/g, 'Ri')
    .replace(/[ēê]/g, 'e')
    .replace(/[ōô]/g, 'o')
    .replace(/[śṣ]/g, 'sh')
    .replace(/[ŚṢ]/g, 'Sh')
    .replace(/[ṇṅñ]/g, 'n')
    .replace(/Ṇ/g, 'N')
    .replace(/ṭ/g, 't')
    .replace(/Ṭ/g, 'T')
    .replace(/ḍ/g, 'd')
    .replace(/Ḍ/g, 'D')
    .replace(/ḥ/g, 'h')
    .replace(/[ṁṃ]/g, 'm')
    .replace(/\bSuta said:/g, 'Suta Ji said:')
    .replace(/[ \t]+/g, ' ')
    .trim();
};

const splitForTranslation = (text: string, maxChars = 1200): string[] => {
  const clean = text.trim();
  if (!clean) return [];
  if (clean.length <= maxChars) return [clean];
  const parts = clean.split(/\n+|(?<=[.!?])\s+/).map((p) => p.trim()).filter(Boolean);
  const out: string[] = [];
  let cur: string[] = [];
  let curLen = 0;
  for (const part of parts) {
    if (part.length > maxChars) {
      if (cur.length) {
        out.push(cur.join(' '));
        cur = [];
        curLen = 0;
      }
      for (let i = 0; i < part.length; i += maxChars) {
        out.push(part.slice(i, i + maxChars));
      }
    } else if (cur.length && curLen + part.length + 1 > maxChars) {
      out.push(cur.join(' '));
      cur = [part];
      curLen = part.length;
    } else {
      cur.push(part);
      curLen += part.length + 1;
    }
  }
  if (cur.length) out.push(cur.join(' '));
  return out;
};

async function translateSingleToHindiFallback(text: string): Promise<string> {
  const cleaned = cleanEnglishForTranslation(text);
  if (!cleaned) return '';
  const parts = splitForTranslation(cleaned, 1200);
  const translatedParts: string[] = [];

  for (const part of parts) {
    const res = await fetch(
      'https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=hi&dt=t',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8' },
        body: `q=${encodeURIComponent(part)}`,
      }
    );
    if (!res.ok) {
      throw new Error(`Fallback translate HTTP ${res.status}`);
    }
    const payload = await res.json();
    const segs = Array.isArray(payload) && Array.isArray(payload[0]) ? payload[0] : [];
    const joined = segs
      .map((seg: any) => (Array.isArray(seg) && typeof seg[0] === 'string' ? seg[0] : ''))
      .join('')
      .trim();
    if (joined) translatedParts.push(joined);
  }

  const hindi = translatedParts.join('\n\n').replace(/सुता ने कहा\s*:/g, 'सूत जी ने कहा:').trim();
  return isValidHindiText(hindi) ? hindi : '';
}

async function readCachedTranslations(
  bookId: ClassicBookId,
  chapterNumber: number
): Promise<Record<number, ClassicSectionTranslation>> {
  const key = `${bookId}:${chapterNumber}`;
  const inMem = memoryTranslationCache.get(key);
  if (inMem) return inMem;

  try {
    const raw = await AsyncStorage.getItem(`${TRANS_PREFIX}${bookId}_${chapterNumber}`);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') {
        const normalized: Record<number, ClassicSectionTranslation> = {};
        for (const [k, v] of Object.entries(parsed)) {
          const idx = Number(k);
          const entry = v as any;
          const hi = String(entry?.hindi || '');
          const validHi = isValidHindiText(hi) ? hi : '';
          if (!Number.isNaN(idx) && entry && (validHi || entry.sanskrit)) {
            normalized[idx] = {
              hindi: validHi,
              sanskrit: entry.sanskrit ? String(entry.sanskrit) : undefined,
            };
          }
        }
        memoryTranslationCache.set(key, normalized);
        return normalized;
      }
    }
  } catch {
    // ignore storage read error
  }

  const empty: Record<number, ClassicSectionTranslation> = {};
  memoryTranslationCache.set(key, empty);
  return empty;
}

async function writeCachedTranslations(
  bookId: ClassicBookId,
  chapterNumber: number,
  updates: Record<number, ClassicSectionTranslation>
): Promise<void> {
  const key = `${bookId}:${chapterNumber}`;
  const current = await readCachedTranslations(bookId, chapterNumber);
  const merged = { ...current, ...updates };
  memoryTranslationCache.set(key, merged);
  try {
    await AsyncStorage.setItem(`${TRANS_PREFIX}${bookId}_${chapterNumber}`, JSON.stringify(merged));
  } catch {
    // ignore quota error
  }
}

export function applyTranslationMapToSections(
  sections: ClassicSection[],
  transMap: Record<number, ClassicSectionTranslation>
): { sections: ClassicSection[]; updatedCount: number } {
  let updatedCount = 0;
  const nextSections = sections.map((sec, idx) => {
    const entry = transMap[idx];
    if (!entry || (!entry.hindi && !entry.sanskrit)) return sec;
    const prevHindi = sec.hindi || sec.translations?.hindi || '';
    const prevSanskrit = sec.sanskrit || '';
    const nextHindi = entry.hindi || prevHindi;
    const nextSanskrit = entry.sanskrit || prevSanskrit;
    if (nextHindi === prevHindi && nextSanskrit === prevSanskrit) return sec;
    updatedCount += 1;
    return {
      ...sec,
      ...(nextHindi ? { hindi: nextHindi } : {}),
      ...(nextSanskrit ? { sanskrit: nextSanskrit } : {}),
      translations: {
        ...(sec.translations || {}),
        hindi: nextHindi,
        english: sec.translations?.english || sec.text,
      },
    };
  });
  return { sections: updatedCount > 0 ? nextSections : sections, updatedCount };
}

export async function fetchClassicBookTranslations(
  bookId: ClassicBookId,
  chapterNumber: number,
  items: { index: number; text: string }[]
): Promise<Record<number, ClassicSectionTranslation>> {
  if (!items.length) return {};
  const cachedMap = await readCachedTranslations(bookId, chapterNumber);
  const collected: Record<number, ClassicSectionTranslation> = {};
  const missing: { index: number; text: string }[] = [];

  for (const item of items) {
    const cached = cachedMap[item.index];
    if (cached && cached.hindi) {
      collected[item.index] = cached;
    } else if (item.text?.trim()) {
      missing.push(item);
    }
  }

  for (let start = 0; start < missing.length; start += TRANSLATION_BATCH_SIZE) {
    const chunk = missing.slice(start, start + TRANSLATION_BATCH_SIZE);
    const batchUpdates: Record<number, ClassicSectionTranslation> = {};

    try {
      const res = await translateClassicBookBatch(bookId, chapterNumber, chunk);
      const rawMap = res?.data?.translations;
      if (rawMap && typeof rawMap === 'object') {
        for (const [k, v] of Object.entries(rawMap)) {
          const idx = Number(k);
          const entry = v as any;
          const hi = String(entry?.hindi || '').trim();
          const validHi = isValidHindiText(hi) ? hi : '';
          if (!Number.isNaN(idx) && entry && (validHi || entry.sanskrit)) {
            const cleanEntry: ClassicSectionTranslation = {
              hindi: validHi,
              ...(entry.sanskrit ? { sanskrit: String(entry.sanskrit) } : {}),
            };
            collected[idx] = cleanEntry;
            batchUpdates[idx] = cleanEntry;
          }
        }
      }
    } catch {
      // Fall back to direct translation below for items not returned by backend
    }

    const stillMissing = chunk.filter((item) => !collected[item.index]?.hindi);
    if (stillMissing.length > 0) {
      await Promise.all(
        stillMissing.map(async (item) => {
          try {
            const hi = await translateSingleToHindiFallback(item.text);
            if (hi) {
              const entry: ClassicSectionTranslation = { hindi: hi };
              collected[item.index] = entry;
              batchUpdates[item.index] = entry;
            }
          } catch {
            // Ignore per-item fallback failure
          }
        })
      );
    }

    if (Object.keys(batchUpdates).length > 0) {
      await writeCachedTranslations(bookId, chapterNumber, batchUpdates);
    }
  }

  return collected;
}

export async function fetchClassicBookChapters(
  bookId: ClassicBookId
): Promise<ClassicBookChaptersResponse> {
  const mem = memoryIndexCache.get(bookId);
  if (mem) return mem;

  const storageKey = `${IDX_PREFIX}${bookId}`;
  try {
    const res = await api.get<ClassicBookChaptersResponse>(`/library/books/${bookId}/chapters`, {
      timeout: 15000,
    });
    const data = res.data;
    if (data && Array.isArray(data.chapters)) {
      memoryIndexCache.set(bookId, data);
      AsyncStorage.setItem(storageKey, JSON.stringify(data)).catch(() => {});
      return data;
    }
  } catch (err) {
    try {
      const cached = await AsyncStorage.getItem(storageKey);
      if (cached) {
        const parsed = JSON.parse(cached) as ClassicBookChaptersResponse;
        memoryIndexCache.set(bookId, parsed);
        return parsed;
      }
    } catch {
      // ignore fallback cache error
    }
    throw err;
  }

  throw new Error(`Unable to load chapters for ${bookId}`);
}

export async function fetchClassicBookChapter(
  bookId: ClassicBookId,
  chapterNumber: number
): Promise<ClassicBookChapter> {
  const cacheKey = `${bookId}:${chapterNumber}`;
  const mem = memoryChapterCache.get(cacheKey);
  if (mem) {
    const cachedTrans = await readCachedTranslations(bookId, chapterNumber);
    if (Object.keys(cachedTrans).length > 0) {
      const merged = applyTranslationMapToSections(mem.sections, cachedTrans);
      if (merged.updatedCount > 0) {
        const updated = { ...mem, sections: merged.sections };
        memoryChapterCache.set(cacheKey, updated);
        return updated;
      }
    }
    return mem;
  }

  const storageKey = `${CH_PREFIX}${bookId}_${chapterNumber}`;
  try {
    const res = await api.get<ClassicBookChapter>(
      `/library/books/${bookId}/chapter/${chapterNumber}`,
      { timeout: 20000 }
    );
    const data = res.data;
    if (data && Array.isArray(data.sections)) {
      const cachedTrans = await readCachedTranslations(bookId, chapterNumber);
      const merged = Object.keys(cachedTrans).length > 0
        ? applyTranslationMapToSections(data.sections, cachedTrans).sections
        : data.sections;
      const finalData = { ...data, sections: merged };
      memoryChapterCache.set(cacheKey, finalData);
      // Avoid blowing AsyncStorage quota on very large Skandhas unless reasonably sized
      const serialized = JSON.stringify(finalData);
      if (serialized.length < 350_000) {
        AsyncStorage.setItem(storageKey, serialized).catch(() => {});
      }
      return finalData;
    }
  } catch (err) {
    try {
      const cached = await AsyncStorage.getItem(storageKey);
      if (cached) {
        const parsed = JSON.parse(cached) as ClassicBookChapter;
        const cachedTrans = await readCachedTranslations(bookId, chapterNumber);
        const merged = Object.keys(cachedTrans).length > 0
          ? applyTranslationMapToSections(parsed.sections, cachedTrans).sections
          : parsed.sections;
        const finalData = { ...parsed, sections: merged };
        memoryChapterCache.set(cacheKey, finalData);
        return finalData;
      }
    } catch {
      // ignore fallback cache error
    }
    throw err;
  }

  throw new Error(`Unable to load chapter ${chapterNumber} for ${bookId}`);
}
