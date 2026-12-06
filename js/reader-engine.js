// ================= 三故事書單設定（對應 books/<bookId>/ 資料夾） =================
const BOOK_CATALOG = [
  {
    id: 'alice',
    badge: '故事一・生活英語',
    title: '愛麗絲夢遊仙境',
    enTitle: 'Alice in Wonderland: Little Life Adventurer',
    summary: '跟著愛麗絲一起探索奇幻世界，練習國小基礎生活英文單字與對話。',
    coverVideo: 'books/alice/images/cover.mp4',
    cover: 'books/alice/images/cover.png',
    fallbackEmoji: '🐰'
  },
  {
    id: 'momotaro',
    badge: '故事二・勇氣冒險',
    title: '桃太郎：勇闖鬼島',
    enTitle: 'Momotaro: Adventure to Oni Island',
    summary: '桃太郎與小狗、猴子、雉雞乘風破浪出發，用簡單英文一起為團隊加油！',
    coverVideo: 'books/momotaro/images/cover.mp4',
    cover: 'books/momotaro/images/cover.webp',
    fallbackEmoji: '🍑'
  },
  {
    id: 'little-mermaid',
    badge: '故事三・海洋環保',
    title: '小美人魚守護海洋',
    enTitle: 'The Little Mermaid: Patience & Ocean Care',
    summary: '跟著小美人魚莉莉撿起海洋垃圾、耐心種下珊瑚，一起守護美麗的藍色大海！',
    coverVideo: 'books/little-mermaid/images/cover.mp4',
    cover: 'books/little-mermaid/images/cover.webp',
    fallbackEmoji: '🧜‍♀️'
  }
];

// ================= 動態讀取網址參數 ?book=xxx =================
let bookId = '';
let BOOK_BASE_PATH = '';
let bookConfig = null;
let pages = [];
let idx = 0;
let showCn = true;
let showEn = true;
let bgmEnabled = true;
let currentBgmFile = '';
let activeDataScript = null;

// 音量設定
const BGM_NORMAL_GAIN = 0.22;
const BGM_DUCK_GAIN = 0.04;

const homeScreenEl = document.getElementById('homeScreen');
const storyGridEl = document.getElementById('storyGrid');
const stageEl = document.getElementById('stage');
const cnBox = document.getElementById('cnBox');
const enBox = document.getElementById('enBox');
const coverOverlay = document.getElementById('coverOverlay');
const voicePlayer = document.getElementById('voicePlayer');
const bgmPlayer = document.getElementById('bgmPlayer');
const bgmBtn = document.getElementById('bgmToggleBtn');

function isHomeVisible() {
  return homeScreenEl && !homeScreenEl.classList.contains('hidden');
}

function handleHomeVideoError(videoEl, fallbackImgSrc) {
  videoEl.style.display = 'none';
  const imgEl = videoEl.parentElement.querySelector('img');
  if (imgEl && fallbackImgSrc) {
    imgEl.src = fallbackImgSrc;
    imgEl.style.display = 'block';
  }
}

function setHomeVideosPlaying(shouldPlay) {
  if (!storyGridEl) return;
  storyGridEl.querySelectorAll('video.home-cover-video').forEach((v) => {
    if (v.style.display === 'none') return;
    if (shouldPlay) {
      v.play().catch(() => {});
    } else {
      v.pause();
    }
  });
}

function renderHomeCatalog() {
  if (!storyGridEl) return;
  storyGridEl.innerHTML = BOOK_CATALOG.map((book) => `
    <button type="button" class="story-card" onclick="loadBook('${book.id}')">
      <div class="story-thumb">
        <div class="story-thumb-fallback">${book.fallbackEmoji}</div>
        <video class="home-cover-video" src="${book.coverVideo}" poster="${book.cover}" autoplay loop muted playsinline preload="auto" onerror="handleHomeVideoError(this, '${book.cover}')"></video>
        <img src="" alt="${book.title}" style="display:none;" onerror="this.style.display='none'">
        <span class="story-level">${book.badge}</span>
      </div>
      <div class="story-body">
        <h2 class="story-name">${book.title}</h2>
        <div class="story-en">${book.enTitle}</div>
        <p class="story-summary">${book.summary}</p>
        <span class="story-cta">📖 開啟故事 ▶</span>
      </div>
    </button>
  `).join('');
}

// ================= Web Audio API 混音器 =================
let audioCtx = null;
let bgmGainNode = null;
let bgmSourceConnected = false;

function initWebAudioDucking() {
  if (window.location.protocol === 'file:') return;
  try {
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextClass) return;
    if (!audioCtx) audioCtx = new AudioContextClass();
    if (audioCtx.state === 'suspended') audioCtx.resume();
    if (!bgmSourceConnected) {
      const source = audioCtx.createMediaElementSource(bgmPlayer);
      bgmGainNode = audioCtx.createGain();
      bgmGainNode.gain.value = voicePlayer.paused ? BGM_NORMAL_GAIN : BGM_DUCK_GAIN;
      source.connect(bgmGainNode);
      bgmGainNode.connect(audioCtx.destination);
      bgmSourceConnected = true;
    }
  } catch (e) {
    console.warn('Web Audio API 初始化略過，改用標準音量控制:', e);
  }
}

function setBgmVolumeSmooth(targetGain) {
  bgmPlayer.volume = targetGain;
  if (audioCtx && bgmGainNode) {
    if (audioCtx.state === 'suspended') audioCtx.resume();
    const now = audioCtx.currentTime;
    bgmGainNode.gain.cancelScheduledValues(now);
    bgmGainNode.gain.setValueAtTime(Math.max(bgmGainNode.gain.value, 0.001), now);
    bgmGainNode.gain.exponentialRampToValueAtTime(Math.max(targetGain, 0.001), now + 0.25);
  }
}

voicePlayer.addEventListener('play', () => {
  if (bgmEnabled && !bgmPlayer.paused) setBgmVolumeSmooth(BGM_DUCK_GAIN);
});
voicePlayer.addEventListener('ended', () => {
  if (bgmEnabled) setBgmVolumeSmooth(BGM_NORMAL_GAIN);
});
voicePlayer.addEventListener('pause', () => {
  if (bgmEnabled && voicePlayer.ended) setBgmVolumeSmooth(BGM_NORMAL_GAIN);
});

let bgmNeedsUnlock = false;

function syncBgmForPage(page) {
  if (!bgmEnabled || !bookConfig || !page || isHomeVisible()) return;
  const audioDir = BOOK_BASE_PATH + (bookConfig.audioDir || 'audio/');
  const lessonNo = page.Lesson_No;

  let targetFile = '';
  if (page.Audio_BGM_Filename && page.Audio_BGM_Filename.trim() !== '') {
    targetFile = page.Audio_BGM_Filename.trim();
  } else if (lessonNo > 0) {
    for (let i = idx - 1; i >= 0; i--) {
      if (pages[i].Lesson_No !== lessonNo) break;
      if (pages[i].Audio_BGM_Filename && pages[i].Audio_BGM_Filename.trim() !== '') {
        targetFile = pages[i].Audio_BGM_Filename.trim();
        break;
      }
    }
  }

  if (!targetFile) {
    targetFile = lessonNo === 0 ? 'bgm_cover.mp3' : `bgm_L${lessonNo}.mp3`;
  }

  if (currentBgmFile !== targetFile) {
    currentBgmFile = targetFile;
    bgmPlayer.src = `${audioDir}${targetFile}`;
    bgmPlayer.onerror = () => {
      if (lessonNo === 0 && targetFile === 'bgm_cover.mp3') {
        currentBgmFile = 'bgm_L1.mp3';
        bgmPlayer.src = `${audioDir}bgm_L1.mp3`;
      }
    };
    const targetVol = voicePlayer.paused ? BGM_NORMAL_GAIN : BGM_DUCK_GAIN;
    setBgmVolumeSmooth(targetVol);
    bgmPlayer.play().then(() => { bgmNeedsUnlock = false; }).catch(() => { bgmNeedsUnlock = true; });
  } else if (bgmPlayer.paused) {
    const targetVol = voicePlayer.paused ? BGM_NORMAL_GAIN : BGM_DUCK_GAIN;
    setBgmVolumeSmooth(targetVol);
    bgmPlayer.play().then(() => { bgmNeedsUnlock = false; }).catch(() => { bgmNeedsUnlock = true; });
  }
}

function unlockBgmOnFirstInteraction() {
  if (isHomeVisible()) return;
  initWebAudioDucking();
  if (!pages.length) return;
  const coverVideoEl = document.getElementById('coverVideo');
  if (pages[idx].Lesson_No === 0 && coverVideoEl && coverVideoEl.style.display !== 'none' && coverVideoEl.paused) {
    coverVideoEl.play().catch(() => {});
  }
  if (bgmEnabled && (bgmNeedsUnlock || bgmPlayer.paused)) {
    const targetVol = voicePlayer.paused ? BGM_NORMAL_GAIN : BGM_DUCK_GAIN;
    setBgmVolumeSmooth(targetVol);
    bgmPlayer.play().then(() => { bgmNeedsUnlock = false; }).catch(() => {});
  }
}
document.addEventListener('pointerdown', unlockBgmOnFirstInteraction, { passive: true });
document.addEventListener('touchstart', unlockBgmOnFirstInteraction, { passive: true });
document.addEventListener('keydown', unlockBgmOnFirstInteraction, { passive: true });

function toggleBgm() {
  initWebAudioDucking();
  bgmEnabled = !bgmEnabled;
  if (bgmEnabled) {
    bgmBtn.innerText = '🎵 音樂：開';
    bgmBtn.classList.remove('off');
    bgmBtn.classList.add('bgm-on');
    currentBgmFile = '';
    if (pages.length) syncBgmForPage(pages[idx]);
  } else {
    bgmBtn.innerText = '🎵 音樂：關';
    bgmBtn.classList.remove('bgm-on');
    bgmBtn.classList.add('off');
    bgmPlayer.pause();
  }
}

function applyCnPosition(pos) {
  cnBox.style.top = '';
  cnBox.style.left = '';
  cnBox.style.right = '';
  cnBox.style.bottom = '';
  cnBox.style.transform = '';
  cnBox.classList.remove('cn-pos-top-left', 'cn-pos-top-right', 'cn-pos-center-top');
  cnBox.classList.add('cn-pos-' + (pos || 'top-left'));
}

function applyEnPosition(pos) {
  enBox.style.top = '';
  enBox.style.left = '';
  enBox.style.right = '';
  enBox.style.bottom = '';
  enBox.style.transform = '';
  enBox.classList.remove('en-pos-bottom-right', 'en-pos-bottom-left', 'en-pos-center-bottom');
  enBox.classList.add('en-pos-' + (pos || 'bottom-right'));
}

function render() {
  if (!pages.length || !bookConfig) return;
  const p = pages[idx];
  const isCover = (p.Lesson_No === 0);
  const imgDir = BOOK_BASE_PATH + (bookConfig.imageDir || 'images/');

  voicePlayer.pause();
  voicePlayer.currentTime = 0;
  if (bgmEnabled) setBgmVolumeSmooth(BGM_NORMAL_GAIN);

  stageEl.classList.toggle('is-cover-stage', isCover);
  stageEl.scrollTop = 0;

  const pageImgEl = document.getElementById('pageImg');
  const coverVideoEl = document.getElementById('coverVideo');
  if (isCover) {
    pageImgEl.style.display = 'none';
    coverVideoEl.style.display = 'block';
    coverVideoEl.poster = imgDir + p.Image_Filename;
    const targetVideoSrc = imgDir + (bookConfig.coverVideo || 'cover.mp4');
    if (coverVideoEl.getAttribute('src') !== targetVideoSrc) {
      coverVideoEl.src = targetVideoSrc;
    }
    coverVideoEl.onerror = () => {
      coverVideoEl.style.display = 'none';
      pageImgEl.style.display = 'block';
      pageImgEl.src = imgDir + p.Image_Filename;
    };
    coverVideoEl.play().catch(() => {});
  } else {
    coverVideoEl.pause();
    coverVideoEl.style.display = 'none';
    pageImgEl.style.display = 'block';
    pageImgEl.src = imgDir + p.Image_Filename;
  }

  coverOverlay.classList.toggle('show', isCover);
  document.getElementById('toggleCnBtn').style.display = isCover ? 'none' : 'inline-block';
  document.getElementById('toggleEnBtn').style.display = isCover ? 'none' : 'inline-block';
  document.getElementById('prevBtn').style.display = isCover ? 'none' : 'flex';
  document.getElementById('cnBtn').style.display = isCover ? 'none' : 'flex';
  document.getElementById('enBtn').style.display = isCover ? 'none' : 'flex';
  document.getElementById('openBookBtn').style.display = isCover ? 'flex' : 'none';

  if (isCover) {
    cnBox.classList.add('hidden');
    enBox.classList.add('hidden');
    document.getElementById('pageIndicator').innerText = '封面';
  } else {
    cnBox.classList.toggle('hidden', !showCn);
    enBox.classList.toggle('hidden', !showEn);
    document.getElementById('pageTag').innerText = `第 ${p.Lesson_No} 課 ｜ ${p.Page_Title}`;
    document.getElementById('storyCn').innerText = p.Story_CN;
    document.getElementById('roleBadge').innerText = p.Role;
    document.getElementById('dialogueEn').innerText = p.Dialogue_EN_Pure;
    document.getElementById('pageIndicator').innerText = `${idx} / ${pages.length - 1}`;
    applyCnPosition(p.CN_Position);
    applyEnPosition(p.EN_Position);
  }

  bookConfig.tabs.forEach((tab) => {
    const btn = document.getElementById('tab' + tab.lessonNo);
    if (btn) btn.classList.toggle('active', p.Lesson_No === tab.lessonNo);
  });
  syncBgmForPage(p);
}

function playAudio(lang) {
  if (!pages.length || !bookConfig) return;
  initWebAudioDucking();
  const p = pages[idx];
  const filename = lang === 'cn' ? p.Audio_CN_Filename : p.Audio_EN_Filename;
  if (!filename) return;
  const audioDir = BOOK_BASE_PATH + (bookConfig.audioDir || 'audio/');
  if (bgmEnabled && !bgmPlayer.paused) {
    setBgmVolumeSmooth(BGM_DUCK_GAIN);
  }
  voicePlayer.src = audioDir + filename;
  voicePlayer.play().catch(() => {});
}

function prevPage() { if (idx > 0) { idx--; render(); } }
function nextPage() { if (idx < pages.length - 1) { idx++; render(); } }
function jumpTo(targetIdx) { idx = targetIdx; render(); }

function toggleCnBox() {
  showCn = !showCn;
  cnBox.classList.toggle('hidden', !showCn);
  const btn = document.getElementById('toggleCnBtn');
  btn.innerText = showCn ? '📖 中文：開' : '📖 中文：關';
  btn.classList.toggle('on', showCn);
  btn.classList.toggle('off', !showCn);
}

let enZoomed = true;
function toggleEnZoom() {
  enZoomed = !enZoomed;
  const textEl = document.getElementById('dialogueEn');
  const zBtn = document.getElementById('enZoomBtn');
  const isStacked = window.matchMedia('(max-width: 767px), (min-width: 768px) and (max-width: 1024px) and (orientation: portrait)').matches;
  if (enZoomed) {
    textEl.style.fontSize = '';
    zBtn.innerText = '🔍 1.5x';
  } else {
    textEl.style.fontSize = isStacked ? '16px' : 'clamp(17px, 1.7vw, 23px)';
    zBtn.innerText = '🔍 1.0x';
  }
}

function toggleEnBox() {
  showEn = !showEn;
  enBox.classList.toggle('hidden', !showEn);
  const btn = document.getElementById('toggleEnBtn');
  btn.innerText = showEn ? '💬 英文：開' : '💬 英文：關';
  btn.classList.toggle('en-on', showEn);
  btn.classList.toggle('off', !showEn);
}

// 拖曳功能
let isCardDragging = false;
function makeDraggable(el) {
  let isDragging = false, startX, startY, origLeft, origTop;
  el.addEventListener('pointerdown', (e) => {
    if (e.target.tagName === 'BUTTON') return;
    if (window.matchMedia('(max-width: 767px), (min-width: 768px) and (max-width: 1024px) and (orientation: portrait)').matches) return;
    isDragging = true;
    isCardDragging = true;
    const rect = el.getBoundingClientRect();
    const parentRect = el.parentElement.getBoundingClientRect();
    el.style.transition = 'none';
    el.style.transform = 'none';
    el.style.right = 'auto';
    el.style.bottom = 'auto';
    origLeft = rect.left - parentRect.left;
    origTop = rect.top - parentRect.top;
    el.style.left = origLeft + 'px';
    el.style.top = origTop + 'px';
    startX = e.clientX;
    startY = e.clientY;
    el.setPointerCapture(e.pointerId);
  });
  el.addEventListener('pointermove', (e) => {
    if (!isDragging) return;
    el.style.left = (origLeft + e.clientX - startX) + 'px';
    el.style.top = (origTop + e.clientY - startY) + 'px';
  });
  el.addEventListener('pointerup', () => {
    isDragging = false;
    setTimeout(() => { isCardDragging = false; }, 50);
    el.style.transition = '';
  });
}
makeDraggable(cnBox);
makeDraggable(enBox);

// 觸控左右滑動翻頁
let touchStartX = 0, touchStartY = 0;
stageEl.addEventListener('touchstart', (e) => {
  if (isHomeVisible() || isCardDragging || e.touches.length !== 1) return;
  touchStartX = e.touches[0].clientX;
  touchStartY = e.touches[0].clientY;
}, { passive: true });

stageEl.addEventListener('touchend', (e) => {
  if (isHomeVisible() || isCardDragging || e.changedTouches.length !== 1) return;
  const dx = e.changedTouches[0].clientX - touchStartX;
  const dy = e.changedTouches[0].clientY - touchStartY;
  if (Math.abs(dx) > 55 && Math.abs(dx) > Math.abs(dy) * 1.4) {
    if (dx < 0) nextPage();
    else prevPage();
  }
}, { passive: true });

document.addEventListener('keydown', (e) => {
  if (isHomeVisible()) return;
  if (e.key === 'ArrowRight') nextPage();
  if (e.key === 'ArrowLeft') prevPage();
});

// ================= 初始化：套用繪本設定與生成頁籤 =================
function initBook(config) {
  bookConfig = config;
  pages = config.pages || [];
  idx = 0;

  document.title = `${config.cover.title}：${config.cover.subtitle}`;
  document.getElementById('coverBadge').innerText = config.cover.badge || '';
  document.getElementById('coverTitle').innerText = config.cover.title || '';
  document.getElementById('coverSubtitle').innerText = config.cover.subtitle || '';
  document.getElementById('coverEn').innerText = config.cover.enTitle || '';
  document.getElementById('coverStartBtn').innerText = config.cover.startBtnText || '✨ 翻開繪本・開始冒險 ▶';
  document.getElementById('openBookBtn').innerText = config.cover.openBookBtnText || '📖 進入第一課冒險';

  if (config.theme) {
    const root = document.documentElement.style;
    if (config.theme.primary) root.setProperty('--theme-primary', config.theme.primary);
    if (config.theme.secondary) root.setProperty('--theme-secondary', config.theme.secondary);
    if (config.theme.badgeBg) root.setProperty('--theme-badge-bg', config.theme.badgeBg);
    if (config.theme.badgeText) root.setProperty('--theme-badge-text', config.theme.badgeText);
    if (config.theme.title) root.setProperty('--theme-title', config.theme.title);
    if (config.theme.subtitle) root.setProperty('--theme-subtitle', config.theme.subtitle);
    if (config.theme.tabActive) root.setProperty('--theme-tab-active', config.theme.tabActive);
  }

  const tabsContainer = document.getElementById('lessonTabs');
  tabsContainer.innerHTML = '';
  config.tabs.forEach((tab) => {
    const btn = document.createElement('button');
    btn.className = 'tab-btn' + (tab.lessonNo === 0 ? ' cover-tab' : '');
    btn.id = 'tab' + tab.lessonNo;
    btn.innerText = tab.label;
    btn.onclick = () => jumpTo(tab.startIndex);
    tabsContainer.appendChild(btn);
  });

  render();
}

function stopAllMedia() {
  voicePlayer.pause();
  voicePlayer.currentTime = 0;
  bgmPlayer.pause();
  bgmPlayer.currentTime = 0;
  currentBgmFile = '';
  bgmNeedsUnlock = false;
  const coverVideoEl = document.getElementById('coverVideo');
  if (coverVideoEl) {
    coverVideoEl.pause();
    coverVideoEl.removeAttribute('src');
    coverVideoEl.load();
  }
}

function loadBook(targetBookId) {
  const safeId = (targetBookId || '').replace(/[^a-zA-Z0-9_-]/g, '');
  if (!safeId) return;

  stopAllMedia();
  setHomeVideosPlaying(false);
  bookId = safeId;
  BOOK_BASE_PATH = `books/${bookId}/`;
  bookConfig = null;
  pages = [];
  idx = 0;
  window.BOOK_CONFIG = null;

  if (activeDataScript && activeDataScript.parentNode) {
    activeDataScript.parentNode.removeChild(activeDataScript);
  }

  try {
    const url = new URL(window.location.href);
    url.searchParams.set('book', bookId);
    window.history.replaceState({}, '', url.toString());
  } catch (e) {}

  const dataScript = document.createElement('script');
  dataScript.src = `${BOOK_BASE_PATH}book-data.js`;
  dataScript.onload = () => {
    if (window.BOOK_CONFIG) {
      if (homeScreenEl) homeScreenEl.classList.add('hidden');
      initBook(window.BOOK_CONFIG);
    } else {
      alert(`繪本資料格式錯誤：找不到 window.BOOK_CONFIG (${bookId})`);
    }
  };
  dataScript.onerror = () => {
    alert(`找不到繪本「${bookId}」，請確認 books/${bookId}/book-data.js 是否存在。`);
  };
  activeDataScript = dataScript;
  document.body.appendChild(dataScript);
}

function goHome() {
  stopAllMedia();
  document.title = '雙語互動繪本館';
  try {
    const url = new URL(window.location.href);
    if (url.searchParams.has('book')) {
      url.searchParams.delete('book');
      window.history.replaceState({}, '', url.toString());
    }
  } catch (e) {}
  if (homeScreenEl) homeScreenEl.classList.remove('hidden');
  setHomeVideosPlaying(true);
}

// ================= 啟動流程 =================
renderHomeCatalog();
const initialBookId = new URLSearchParams(window.location.search).get('book');
if (initialBookId) {
  loadBook(initialBookId);
}