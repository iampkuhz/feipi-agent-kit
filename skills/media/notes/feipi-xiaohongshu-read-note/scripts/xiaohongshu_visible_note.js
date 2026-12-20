() => {
  const container = document.querySelector('#noteContainer, .note-container');
  const match = location.pathname.match(/^\/(?:explore|discovery\/item|search_result)\/([a-f0-9]{24})\/?$/i);
  if (!['www.xiaohongshu.com', 'xiaohongshu.com'].includes(location.hostname)
      || !container || !match || !container.getClientRects().length) {
    const wall = document.body?.innerText || '';
    if (/访问频繁|请求过于频繁/.test(wall)) return { error: 'rate_limited' };
    if (/安全限制|验证码|安全验证|请完成验证/.test(wall)) return { error: 'verification_required' };
    if (/笔记不存在|页面不见了|笔记已删除/.test(wall)) return { error: 'note_unavailable' };
    if (/无权访问|没有权限/.test(wall)) return { error: 'access_denied' };
    if (/登录后查看|请登录|扫码登录/.test(wall)) return { error: 'login_required' };
    return { error: 'note_detail_not_visible' };
  }
  const text = selector => container.querySelector(selector)?.innerText;
  const desc = text('#detail-desc');
  // Only the post byline can identify its author. Links in comments and recommendations are unrelated.
  const byline = ['.author .username', '.author-container .username', '.author-wrapper .username']
    .map(selector => container.querySelector(selector)).find(el => el?.innerText?.trim());
  const profile = byline?.closest?.('a[href*="/user/profile/"]')
    || byline?.querySelector?.('a[href*="/user/profile/"]')
    || container.querySelector('.author a[href*="/user/profile/"], .author-container a[href*="/user/profile/"], .author-wrapper a[href*="/user/profile/"]');
  const userId = profile?.href?.match(/^https:\/\/(?:www\.)?xiaohongshu\.com\/user\/profile\/([a-f0-9]{24})\/?(?:[?#]|$)/i)?.[1];
  const user = { ...(byline ? {nickname: byline.innerText.trim()} : {}), ...(userId ? {userId} : {}) };
  const stamp = container.querySelector('.date');
  const date = stamp?.innerText?.trim();
  const exact = stamp?.getAttribute?.('datetime') || stamp?.querySelector?.('time[datetime]')?.getAttribute('datetime');
  const dates = {};
  if (exact) dates[/编辑于|更新于|修改于/.test(date || '') ? 'lastUpdateTime' : 'time'] = exact;
  // Head metadata may still describe the feed. Use it only when the article ID also matches.
  const page = document.querySelector('meta[property="og:url"]')?.content;
  if (page?.match(/^https:\/\/(?:www\.)?xiaohongshu\.com\/(?:explore|search_result|discovery\/item)\/([a-f0-9]{24})\/?(?:[?#]|$)/i)?.[1] === match[1]) {
    const published = document.querySelector('meta[property="article:published_time"]')?.content;
    const modified = document.querySelector('meta[property="article:modified_time"]')?.content;
    if (published) dates.time = published;
    if (modified) dates.lastUpdateTime = modified;
  }
  // 轮播可能只渲染部分图片。按原槽位保留空缺，避免把第三张登记为第二张。
  const slides = Array.from(container.querySelectorAll('.swiper-slide:not(.swiper-slide-duplicate)'));
  const total = Number(text('.swiper-pagination-total') || text('.fraction')?.split('/')[1]
    || container.querySelectorAll('.swiper-pagination-bullet').length);
  const indexed = slides.map(slide => slide.getAttribute?.('data-swiper-slide-index'));
  const explicit = indexed.some(i => i != null);
  const images = [];
  for (const [i, slide] of slides.entries()) {
    const index = explicit ? Number(indexed[i]) : i;
    if ((explicit && !/^\d+$/.test(indexed[i])) || index >= 100 || images[index]) {
      return { error: 'image_order_unconfirmed' };
    }
    const img = slide.querySelector?.('.note-slider-img img, img') || slide;
    images[index] = { url: img.currentSrc || img.src };
  }
  const counted = Number.isInteger(total) && total > 0 && total <= 100;
  const uncertain = !counted || images.length > total || (!explicit && slides.length !== total);
  if (counted && images.length < total) images.length = total;
  // 图文轮播中的实况照片也会创建 video，仍按图片槽位取证。
  const player = Array.from(container.querySelectorAll('video')).find(v => !v.closest('.live-photo-contain'));
  const streamUrl = /^https:\/\/sns-video(?:-[a-z0-9]+)?\.xhscdn\.com\/stream\/[^?#]+\.(mp4|m4s|m4a)(?:[?#]|$)/i;
  const isVideoStream = url => ['mp4', 'm4s'].includes(streamUrl.exec(url)?.[1].toLowerCase());
  let videoUrl = player?.currentSrc;
  let audioUrl;
  if (videoUrl?.startsWith('blob:') && document.querySelectorAll('video').length === 1) {
    const urls = [...new Set(performance.getEntriesByType('resource').map(entry => entry.name))];
    const pictures = urls.filter(isVideoStream);
    const sounds = urls.filter(url => streamUrl.exec(url)?.[1].toLowerCase() === 'm4a');
    if (pictures.length === 1) [videoUrl] = pictures;
    if (sounds.length === 1) [audioUrl] = sounds;
  }
  const video = (isVideoStream(videoUrl) || audioUrl) && Number.isFinite(player.duration) && player.duration > 0
    ? { duration: player.duration, ...(isVideoStream(videoUrl) ? { url: videoUrl } : {}),
        ...(audioUrl ? { audio_url: audioUrl } : {}) }
    : undefined;
  return {
    schema: 'feipi-xiaohongshu-rendered-note-v1',
    source_url: location.origin + location.pathname,
    note: {
      noteId: match[1],
      type: player ? 'video' : 'normal',
      title: text('#detail-title') || document.title.replace(/\s*-\s*小红书$/, ''),
      ...(desc === undefined ? {} : { desc }),
      ...(Object.keys(user).length ? { user } : {}),
      ...dates,
      ...(date ? { timeDisplay: date } : {}),
      ...(uncertain && !player ? { imageOrderUnconfirmed: true } : {}),
      imageList: images
    },
    ...(video ? { video } : {})
  };
}
