() => {
  const container = document.querySelector('.note-container');
  const match = location.pathname.match(/\/(?:explore|discovery\/item)\/([a-f0-9]{24})/i);
  if (!['www.xiaohongshu.com', 'xiaohongshu.com'].includes(location.hostname)
      || !container || !match || !container.getClientRects().length) {
    return { error: 'note_detail_not_visible' };
  }
  const text = selector => container.querySelector(selector)?.innerText;
  const desc = text('#detail-desc');
  const author = text('.author .username') || text('.author-container .username') || text('.author-wrapper .username');
  const date = text('.date');
  const images = Array.from(container.querySelectorAll(
    '.swiper-slide:not(.swiper-slide-duplicate) .note-slider-img img'
  )).map(img => ({ url: img.currentSrc || img.src }));
  const player = container.querySelector('video');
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
      ...(author ? { user: { nickname: author } } : {}),
      ...(date ? { timeDisplay: date } : {}),
      imageList: images
    },
    ...(video ? { video } : {})
  };
}
