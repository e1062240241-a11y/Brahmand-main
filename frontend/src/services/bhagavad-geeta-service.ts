import { getBhagavadGitaChapter } from '../../src/services/api';
import { LIBRARY_CDN_BASE, fetchCdnJson } from './library-cdn';
import { loadCachedBookContent, removeCachedBookContent } from './book-cache';

let cachedGitaData: Record<string, any> | null = null;
function getGitaData(): Record<string, any> {
  if (!cachedGitaData) {
    cachedGitaData = require('../../assets/data/gita_data.json');
  }
  return cachedGitaData!;
}

const BOOK_NAME = 'bhagavad-gita';
const TOTAL_CHAPTERS = 18;
const PREFETCH_AHEAD = 1;

const HINDI_KEYS = [
  'swami tejomayananda', 'Swami Tejomayananda',
  'hindi', 'Hindi',
  'swami ramsukhdas', 'Swami Ramsukhdas',
  'sri harikrishnadas goenka', 'Sri Harikrishnadas Goenka',
] as const;

const ENGLISH_KEYS = [
  'english', 'English',
  'swami sivananda', 'Swami Sivananda',
  'shri purohit swami', 'Shri Purohit Swami',
  'dr. s. sankaranarayan', 'Dr. S. Sankaranarayan',
  'swami adidevananda', 'Swami Adidevananda',
  'swami gambirananda', 'Swami Gambirananda',
] as const;

type TranslationRecord = Record<string, unknown> | Record<string, unknown>[] | undefined | null;

/**
 * Clean raw Hindi/English translation strings for display while skipping placeholder commentaries.
 */
export const cleanTranslationString = (raw: unknown): string | null => {
  if (typeof raw !== 'string') return null;
  let text = raw.trim();
  if (!text || text.toLowerCase().includes('did not comment')) return null;
  // Strip leading verse markers e.g. "।।1.1।।", "1.1.", "1.1 - 1.19"
  text = text.replace(/^(?:।।|॥|\/\/|\|\|)?\s*\d+(?:\.\d+)?(?:\s*[-–—]{1,2}\s*\d+(?:\.\d+)?)?\s*(?:।।|॥|\/\/|\|\|)?\.?\s*/, '');
  text = text.replace(/(?:।।|॥|\/\/|\|\|)\s*\d+(?:\.\d+)?\s*(?:।।|॥|\/\/|\|\|)/g, '');
  // Clean footnote annotations e.g. (टिप्पणी प0 1.2)
  text = text.replace(/\s*\([^)]*टिप्पणी[^)]*\)\s*/g, ' ');
  text = text.replace(/\s*\[[^\]]*टिप्पणी[^\]]*\]\s*/g, ' ');
  text = text.replace(/\s*\([^)]*प0[^)]*\)\s*/g, ' ');
  // Clean colons inside brackets e.g. (युयुत्सव:) -> (युयुत्सव)
  text = text.replace(/\s*\(\s*([^)]*?):?\s*\)\s*/g, ' ($1) ');
  // Fix corrupt duplicate matras (e.g. मेरेे -> मेरे)
  text = text.replace(/([\u093E-\u094C])[\u093E-\u094C]+/g, '$1');
  text = text.replace(/\s+/g, ' ').trim();
  return text || null;
};

/**
 * Resolve canonical Hindi and English translations consistently for both UI rendering and speech playback.
 */
export const resolveVerseTranslations = (
  translations: TranslationRecord
): { hindi: string; english: string } => {
  if (!translations || typeof translations !== 'object') {
    return { hindi: '', english: '' };
  }

  if (Array.isArray(translations)) {
    const hindiAuthors = ['Swami Tejomayananda', 'Swami Ramsukhdas', 'Sri Harikrishnadas Goenka'];
    const englishAuthors = [
      'Swami Sivananda',
      'Shri Purohit Swami',
      'Dr. S. Sankaranarayan',
      'Swami Adidevananda',
      'Swami Gambirananda',
    ];

    let hindi = '';
    for (const author of hindiAuthors) {
      const match = translations.find((t) => t?.author_name === author);
      const cleaned = cleanTranslationString(match?.description);
      if (cleaned) {
        hindi = cleaned;
        break;
      }
    }
    if (!hindi) {
      const fallbackHi = translations.find((t) => t?.language === 'hindi');
      hindi = cleanTranslationString(fallbackHi?.description) || '';
    }

    let english = '';
    for (const author of englishAuthors) {
      const match = translations.find((t) => t?.author_name === author);
      const cleaned = cleanTranslationString(match?.description);
      if (cleaned) {
        english = cleaned;
        break;
      }
    }
    if (!english) {
      const fallbackEn = translations.find((t) => t?.language === 'english');
      english = cleanTranslationString(fallbackEn?.description) || '';
    }

    return { hindi, english };
  }

  const dict = translations as Record<string, unknown>;
  let hindi = '';
  for (const key of HINDI_KEYS) {
    const cleaned = cleanTranslationString(dict[key]);
    if (cleaned) {
      hindi = cleaned;
      break;
    }
  }
  if (!hindi && typeof dict.description === 'string' && (!dict.language || dict.language === 'hindi')) {
    hindi = cleanTranslationString(dict.description) || '';
  }

  let english = '';
  for (const key of ENGLISH_KEYS) {
    const cleaned = cleanTranslationString(dict[key]);
    if (cleaned) {
      english = cleaned;
      break;
    }
  }
  if (!english && typeof dict.description === 'string' && dict.language === 'english') {
    english = cleanTranslationString(dict.description) || '';
  }

  return { hindi, english };
};

const normalizeVerse = (verse: any): any => {
  const rawTranslations = verse?.translations;
  const { hindi, english } = resolveVerseTranslations(rawTranslations);

  return {
    ...verse,
    translations: {
      ...(typeof rawTranslations === 'object' && !Array.isArray(rawTranslations) && rawTranslations ? rawTranslations : {}),
      hindi: hindi || (typeof rawTranslations?.hindi === 'string' ? rawTranslations.hindi : ''),
      english: english || (typeof rawTranslations?.english === 'string' ? rawTranslations.english : ''),
      'swami tejomayananda': hindi,
      'swami sivananda': english,
    },
  };
};

const chapterCacheKey = (num: number) => `${BOOK_NAME}:chapter:${num}`;

const getLocalGitaChapter = (num: number) => {
  const chapter = getGitaData()?.[String(num)];
  const verses = Array.isArray(chapter?.verses) ? chapter.verses : [];
  if (!verses.length) return null;
  return {
    book: BOOK_NAME,
    chapter: num,
    total_verses: verses.length,
    verses: verses.map((v: any) => ({
      chapter: num,
      verse: v?.id,
      text: v?.sanskrit || '',
      translations: v?.hindi ? { hindi: v.hindi } : {},
    })),
  };
};

export const getLocalBhagavadGitaChapter = (chapterNumber: number): any[] | null => {
  const local = getLocalGitaChapter(chapterNumber);
  if (!local?.verses?.length) return null;
  return local.verses.map(normalizeVerse);
};

const fetchBhagavadGitaChapter = async (num: number) => {
  const cdnData = await fetchCdnJson(`${LIBRARY_CDN_BASE}/${BOOK_NAME}/chapter-${num}.json`, 3500);
  if (cdnData) return cdnData;
  const local = getLocalGitaChapter(num);
  if (local) return local;
  const apiRes = await getBhagavadGitaChapter(num);
  return apiRes.data;
};

export const loadBhagavadGitaChapter = (chapterNumber: number) =>
  loadCachedBookContent({
    cacheKey: chapterCacheKey(chapterNumber),
    fetcher: () => fetchBhagavadGitaChapter(chapterNumber),
    extractVerses: (data: any) => data?.verses ?? [],
    normalizeVerse,
    timeoutMessage: `Timed out loading ${BOOK_NAME} chapter ${chapterNumber}`,
    fallback: () => getLocalGitaChapter(chapterNumber),
  });

export const prefetchBhagavadGitaChapters = (from: number, count: number = PREFETCH_AHEAD) => {
  for (let i = from; i <= Math.min(from + count - 1, TOTAL_CHAPTERS); i++) {
    loadBhagavadGitaChapter(i).catch(() => {});
  }
};

export const cleanupBhagavadGitaChapters = (currentChapter: number) => {
  for (let i = Math.max(1, currentChapter - 2); i < currentChapter; i++) {
    removeCachedBookContent(chapterCacheKey(i));
  }
};

export const getPreferredTranslation = (translations: Record<string, string>) => {
  if (!translations || typeof translations !== 'object') return '';
  for (const key of HINDI_KEYS) {
    const value = translations[key];
    if (typeof value === 'string' && value.trim().length > 0) return value;
  }
  for (const key of ENGLISH_KEYS) {
    const value = translations[key];
    if (typeof value === 'string' && value.trim().length > 0) return value;
  }
  return '';
};

const storyChapterCache = new Map<number, any>();

export const getLocalBhagavadGitaStoryChapter = (chapterNumber: number): any | null => {
  const cached = storyChapterCache.get(chapterNumber);
  if (cached) return cached;

  let data: any = null;
  switch (chapterNumber) {
    case 1: data = require('../../assets/data/gita_stories/chapter_1.json'); break;
    case 2: data = require('../../assets/data/gita_stories/chapter_2.json'); break;
    case 3: data = require('../../assets/data/gita_stories/chapter_3.json'); break;
    case 4: data = require('../../assets/data/gita_stories/chapter_4.json'); break;
    case 5: data = require('../../assets/data/gita_stories/chapter_5.json'); break;
    case 6: data = require('../../assets/data/gita_stories/chapter_6.json'); break;
    case 7: data = require('../../assets/data/gita_stories/chapter_7.json'); break;
    case 8: data = require('../../assets/data/gita_stories/chapter_8.json'); break;
    case 9: data = require('../../assets/data/gita_stories/chapter_9.json'); break;
    case 10: data = require('../../assets/data/gita_stories/chapter_10.json'); break;
    case 11: data = require('../../assets/data/gita_stories/chapter_11.json'); break;
    case 12: data = require('../../assets/data/gita_stories/chapter_12.json'); break;
    case 13: data = require('../../assets/data/gita_stories/chapter_13.json'); break;
    case 14: data = require('../../assets/data/gita_stories/chapter_14.json'); break;
    case 15: data = require('../../assets/data/gita_stories/chapter_15.json'); break;
    case 16: data = require('../../assets/data/gita_stories/chapter_16.json'); break;
    case 17: data = require('../../assets/data/gita_stories/chapter_17.json'); break;
    case 18: data = require('../../assets/data/gita_stories/chapter_18.json'); break;
    default: return null;
  }
  if (data) storyChapterCache.set(chapterNumber, data);
  return data;
};

export const loadBhagavadGitaStoryChapter = async (
  chapterNumber: number
): Promise<any | null> => {
  try {
    const { api } = require('./api');
    const res = await api.get(`/library/bhagavad-gita/story/${chapterNumber}`, {
      timeout: 3500,
    });
    if (res?.data && res.data.scenes) {
      return res.data;
    }
  } catch (err) {
    // Graceful fallback to bundled JSON
  }

  return getLocalBhagavadGitaStoryChapter(chapterNumber);
};

