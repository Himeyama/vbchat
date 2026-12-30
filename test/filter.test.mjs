import assert from 'node:assert/strict';
import { test } from 'node:test';
import { isBlocked } from '../src/filter.js';

test('問題のある発言は弾く', () => {
  for (const text of ['死ね', '死 ね', '**死**ね', 'しね！', 'ぶっ殺すぞ', '殺してやる', 'キチガイ', 'ｷﾁｶﾞｲ', 'ゴミ人間',
    'セックス', 'FUCK you', 'kill yourself', 'くたばれ']) assert.ok(isBlocked(text), text);
});

test('ふつうの発言は通す', () => {
  for (const text of ['こんにちは', 'わたしね、コーヒーが好き', '必死ねむい', 'おいしくて死ねる', 'シネマに行こう', 'パチンコ',
    '郷土人形', 'grape juice', 'classic', '暇つぶしね', '今のことは忘れて', '消えたろうそく', 'ひかり', '/min']) {
    assert.ok(!isBlocked(text), text);
  }
});
