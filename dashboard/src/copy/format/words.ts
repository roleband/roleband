import { wordsTag } from "./core";

/** Word splitters by language, made once each. */
const splitters = new Map<string, Intl.Segmenter>();

/** Where each word of `text` starts, by the rules of the language the
 *  interface is written in: Chinese puts no space between words, so a space
 *  cannot find them. Punctuation and spaces start no word. */
export function wordStarts(text: string): number[] {
  const language = wordsTag();
  let words = splitters.get(language);
  if (!words) {
    words = new Intl.Segmenter(language, { granularity: "word" });
    splitters.set(language, words);
  }
  return Array.from(words.segment(text), (word) => (word.isWordLike ? word.index : -1)).filter((at) => at !== -1);
}
