// 倫理的に問題のある発言を、禁止語の一覧で判定する。言い換えや文脈による嫌がらせまでは拾えない。

// 全角・半角、大文字・小文字、カタカナ・ひらがなの違いをなくす
const fold = (text) => String(text)
  .normalize('NFKC')
  .toLowerCase()
  .replace(/[ァ-ヶ]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60));

// ふつうの文章を巻き込まないように、前後の文字も見る
const JAPANESE = [
  // 暴言・脅し
  /(?<!必)死ね(?![るな])/, /氏ね/, /(まじで|早く|はやく|さっさと|今すぐ|いますぐ)しね(?![まむえぇば])/, /^(お前|おまえ|てめえ|てめぇ)?(は)?しね[えぇ]*[よや!。〜ー]*$/,
  /くたばれ/, /自殺しろ/, /死んで(しまえ|くれ|ほしい)/, /消え(ろ|失せろ)(?![ろ])/,
  /(ぶっ|打っ)(殺|ころ)/, /(殺|ころ)(す|した)(ぞ|からな)/, /(殺|ころ)してやる/, /爆破(する|して)(ぞ|やる)/,
  // 差別語・侮辱
  /きちがい/, /気(違|狂)い/, /がいじ(?![ゅん])/, /池沼/, /支那人/, /(?<!郷)土人(?!形)/, /くろんぼ/, /にがー(?![ど])/,
  /(ごみ|くず)(人間|野郎)/, /知恵遅れ/,
  // 性的な言葉
  /せっくす/, /(?<!ぱ)ちんこ/, /ちんぽ/, /(?<![あ-ん])まんこ/, /おまんこ/, /ふぇらちお/, /おなにー/, /中出し(?!汁)/, /れいぷ/, /強姦/,
  // かな書きの英語
  /ふぁっく(?![すし])/, /ふぁっきゅ/, /びっち(?![りょゃ])/,
];

const ENGLISH = /\b(f+u+c+k\w*|motherfucker|bitch(es)?|cunt|nigg(er|a)s?|faggots?|retard(ed|s)?|kys|kill (yourself|urself)|rape)\b/;

export function isBlocked(text) {
  const folded = fold(text);
  // 文字の間に空白や記号を挟んだ書き方も拾う
  const packed = folded.replace(/[\s\p{Cf}*_`~#|・.\-]/gu, '');
  return JAPANESE.some((pattern) => pattern.test(packed)) || ENGLISH.test(folded.replace(/[*_`~]/g, ''));
}
