() => {
  const container = document.querySelector('.note-container');
  const match = location.pathname.match(/\/(?:explore|discovery\/item)\/([a-f0-9]{24})/i);
  if (!['www.xiaohongshu.com', 'xiaohongshu.com'].includes(location.hostname)
      || !container || !match || !container.getClientRects().length) {
    return { error: 'note_detail_not_visible' };
  }
  const text = selector => container.querySelector(selector)?.innerText;
  const desc = text('#detail-desc');
  const author = text('.author .username') || text('.author-container .username');
  const date = text('.date');
  const images = Array.from(container.querySelectorAll(
    '.swiper-slide:not(.swiper-slide-duplicate) .note-slider-img img'
  )).map(img => ({ url: img.currentSrc || img.src }));
  const player = container.querySelector('video');
  const isVideoStream = url => /^https:\/\/sns-video(?:-[a-z0-9]+)?\.xhscdn\.com\/stream\/[^?#]+\.mp4(?:[?#]|$)/i.test(url);
  let videoUrl = player?.currentSrc;
  if (videoUrl?.startsWith('blob:') && document.querySelectorAll('video').length === 1) {
    const urls = new Set(performance.getEntriesByType('resource').map(entry => entry.name).filter(isVideoStream));
    if (urls.size === 1) [videoUrl] = urls;
  }
  const video = isVideoStream(videoUrl) && Number.isFinite(player.duration) && player.duration > 0
    ? { url: videoUrl, duration: player.duration }
    : undefined;
  return {
    schema: 'feipi-xiaohongshu-rendered-note-v1',
    source_url: location.origin + location.pathname,
    note: {
      noteId: match[1],
      type: player ? 'video' : 'normal',
      title: text('#detail-title') || document.title.replace(/\s*-\s*小红书$/, ''),
      ...(desc === undefined ? {} : { desc }),
      ...(author ? { user: { nickname: author } } : {}),
      ...(date ? { timeDisplay: date } : {}),
      imageList: images
    },
    ...(video ? { video } : {})
  };
}
