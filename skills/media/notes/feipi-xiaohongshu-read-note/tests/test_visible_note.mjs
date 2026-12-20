import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';

const source = readFileSync(new URL('../scripts/xiaohongshu_visible_note.js', import.meta.url), 'utf8');
const noteId = '6adc39ca000000002a0381a5';
const stream = 'https://sns-video-v6.xhscdn.com/stream/78/observed.mp4';

function capture({ profile, date, slides, total, player, resources = [], playerCount = 1, hostname = 'www.xiaohongshu.com',
                   route = 'explore', livePhoto = false } = {}) {
  const container = {
    getClientRects: () => [{}],
    querySelector: selector => ({
      '.swiper-pagination-total': { innerText: total },
      '.author .username': { innerText:'博主', closest:()=>({ href:profile }) },
      '.date': date,
      '#detail-title': { innerText: '笔记标题' },
      '#detail-desc': { innerText: '可见文案' },
    })[selector],
    querySelectorAll: selector => {
      if (selector === 'video') return player ? [{ ...player, closest: s => livePhoto && s === '.live-photo-contain' }] : [];
      if (selector.includes('pagination')) return [];
      return slides || (player ? [] : [{ currentSrc: 'https://sns-webpic-qc.xhscdn.com/note.webp' }]);
    },
  };
  const environment = {
    location: { hostname, origin: 'https://' + hostname, pathname: '/' + route + '/' + noteId },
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

test('搜索结果中的实况照片保留图序，不作为视频笔记取流', () => {
  const slides = [1, 0].map(i => ({ getAttribute: () => String(i), currentSrc: String(i) }));
  const data = capture({ route: 'search_result', slides, total: '2', livePhoto: true,
    player: { currentSrc: stream, duration: 3 } });
  assert.equal(data.note.noteId, noteId);
  assert.equal(data.note.type, 'normal');
  assert.deepEqual(data.note.imageList, [{ url: '0' }, { url: '1' }]);
  assert.equal(data.video, undefined);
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

test('author profile comes only from this note and carries no query', () => {
  const id = 'e'.repeat(24);
  const profile = 'https://www.xiaohongshu.com/user/profile/' + id;
  const date = {innerText:'编辑于 12-07 福建',getAttribute:k=>k==='datetime'?'2026-12-07':null};
  const note = capture({profile:profile+'?from=share',date}).note;
  assert.deepEqual(note.user,{nickname:'博主',userId:id});
  assert.equal(note.lastUpdateTime,'2026-12-07');
  assert.equal(note.time,undefined);
  assert.deepEqual(capture({profile:profile.replace('www.', 'unrelated.')}).note.user,{nickname:'博主'});
});
