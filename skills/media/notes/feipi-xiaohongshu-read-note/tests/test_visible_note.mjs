import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';

const source = readFileSync(new URL('../scripts/xiaohongshu_visible_note.js', import.meta.url), 'utf8');
const noteId = '6adc39ca000000002a0381a5';
const stream = 'https://sns-video-v6.xhscdn.com/stream/78/observed.mp4';

function capture({ slides, total, player, resources = [], playerCount = 1, hostname = 'www.xiaohongshu.com' } = {}) {
  const container = {
    getClientRects: () => [{}],
    querySelector: selector => ({
      '.swiper-pagination-total': { innerText: total },
      '#detail-title': { innerText: '笔记标题' },
      '#detail-desc': { innerText: '可见文案' },
      video: player,
    })[selector],
    querySelectorAll: selector => selector.includes('pagination') ? [] : slides || (player ? [] : [{ currentSrc: 'https://sns-webpic-qc.xhscdn.com/note.webp' }]),
  };
  const environment = {
    location: { hostname, origin: 'https://' + hostname, pathname: '/explore/' + noteId },
    document: { querySelector: () => container, querySelectorAll: () => Array(playerCount).fill(player) },
    performance: { getEntriesByType: () => resources.map(name => ({ name })) },
  };
  return JSON.parse(JSON.stringify(runInNewContext('(' + source + ')()', environment)));
}

test('captures the visible post on the expected site', () => {
  const evidence = capture();
  assert.equal(evidence.note.noteId, noteId);
  assert.equal(evidence.note.desc, '可见文案');
  assert.equal(evidence.note.imageList.length, 1);
  assert.equal(capture({ hostname: 'example.com' }).error, 'note_detail_not_visible');
});

test('uses the visible player stream or an unambiguous observed resource', () => {
  assert.deepEqual(capture({ player: { currentSrc: stream, duration: 45 } }).video, { url: stream, duration: 45 });
  const blob = { currentSrc: 'blob:https://www.xiaohongshu.com/a', duration: 45 };
  assert.deepEqual(capture({ player: blob, resources: [stream, stream] }).video, { url: stream, duration: 45 });
  assert.equal(capture({ player: blob, resources: [stream, stream.replace('observed', 'other')] }).video, undefined);
  assert.equal(capture({ player: blob, resources: [stream], playerCount: 2 }).video, undefined);
  assert.equal(capture({ player: blob, resources: ['https://example.com/stream/other.mp4'] }).video, undefined);
});

test('captures split video and independent audio without choosing ambiguous streams', () => {
  const player = { currentSrc: 'blob:https://www.xiaohongshu.com/a', duration: 45 };
  const url = stream.replace('.mp4', '.m4s') + '?sign=sample';
  const audio_url = stream.replace('.mp4', '.m4a') + '?sign=sample';
  assert.deepEqual(capture({ player, resources: [url, audio_url, audio_url] }).video, { url, audio_url, duration: 45 });
  assert.deepEqual(capture({ player, resources: [url, audio_url, audio_url.replace('observed', 'other')] }).video,
    { url, duration: 45 });
});


test('轮播克隆之外的图片按原图序归位，缺项不补位', () => {
  const slide = i => ({ getAttribute: () => String(i), querySelector: () => ({ src: String(i) }) });
  const data = capture({ slides: [slide(2), slide(0)], total: '4' });
  assert.deepEqual(data.note.imageList, [{ url: '0' }, null, { url: '2' }, null]);
  assert.equal(capture({ slides: [slide(0), slide(0)] }).error, 'image_order_unconfirmed');
  assert.equal(capture({ slides: [slide(1)] }).note.imageOrderUnconfirmed, true);
});
