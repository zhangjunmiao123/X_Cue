(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const contentEl = $("#content");
  const dockWrap = $("#dock-wrap");
  const tabFeatured = $("#tab-featured");
  const tabMine = $("#tab-mine");
  const mineCountEl = $("#mine-count");
  const openMikanBtn = $("#open-mikan-btn");
  const mikanCountEl = $("#mikan-count");
  const openSheetBtn = $("#open-sheet-btn");
  const openSheetLabel = $("#open-sheet-label");
  const searchForm = $("#search-form");
  const searchInput = $("#search-input");
  const searchClear = $("#search-clear");
  const drawerBackdrop = $("#drawer-backdrop");
  const drawerContent = $("#drawer-content");
  const dialogEl = $("#dialog");
  const dialogContent = $("#dialog-content");
  const featuredDialog = $("#featured-detail-dialog");
  const featuredDialogBody = $("#featured-detail-body");
  const playlistDialog = $("#playlist-dialog");
  const playlistDialogBody = $("#playlist-dialog-body");
  const mikanPageDialog = $("#mikan-page-dialog");
  const mikanPageFrame = $("#mikan-page-frame");
  const mikanPageTitle = $("#mikan-page-title");
  const mikanPageOpen = $("#mikan-page-open");
  const mikanPageFollow = $("#mikan-page-follow");
  const mikanPageLoading = $("#mikan-page-loading");
  const downloadDialog = $("#download-dialog");
  const downloadDialogBody = $("#download-dialog-body");
  const modePill = $("#mode-pill");
  const modeDot = $("#mode-dot");
  const modeLabel = $("#mode-label");
  const tasksPill = $("#tasks-pill");
  const tasksPillLabel = $("#tasks-pill-label");
  const syncDoubanTopBtn = $("#sync-douban-top");
  const openSettingsBtn = $("#open-settings");
  const topbar = $(".topbar");
  const topbarMainTabs = $("#topbar-main-tabs");
  const brandLink = $("#brand-link");
  const brandWrap = $("#brand-wrap");
  const backgroundDetailDialog = $("#background-detail-dialog");
  const backgroundDetailBody = $("#background-detail-body");
  const toastEl = $("#toast");
  const toastText = $("#toast-text");
  const toastAction = $("#toast-action");
  const toastClose = $("#toast-close");
  const announcer = $("#announcer");
  const ambientCanvas = $("#ambient-canvas");

  /* ---------- 精确三次贝塞尔缓动求解器（打造电影级“慢-快-慢”节奏） ---------- */

  function makeBezier(x1, y1, x2, y2) {
    const cx = 3 * x1;
    const bx = 3 * (x2 - x1) - cx;
    const ax = 1 - cx - bx;
    const cy = 3 * y1;
    const by = 3 * (y2 - y1) - cy;
    const ay = 1 - cy - by;

    const sampleX = (u) => ((ax * u + bx) * u + cx) * u;
    const sampleY = (u) => ((ay * u + by) * u + cy) * u;
    const sampleDerivX = (u) => (3 * ax * u + 2 * bx) * u + cx;

    return (t) => {
      if (t <= 0) return 0;
      if (t >= 1) return 1;
      let u = t;
      for (let i = 0; i < 6; i++) {
        const dx = sampleX(u) - t;
        if (Math.abs(dx) < 1e-6) break;
        const d = sampleDerivX(u);
        if (Math.abs(d) < 1e-6) break;
        u -= dx / d;
      }
      u = Math.max(0, Math.min(1, u));
      return sampleY(u);
    };
  }

  const easeRiseOut = makeBezier(0.22, 1.0, 0.36, 1.0);
  const easeSlowFastSlow = makeBezier(0.68, 0.0, 0.14, 1.0);
  const easeAmbient = makeBezier(0.22, 1.0, 0.36, 1.0);

  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  /* ---------- 精选 4K 院线大片与手工校色光场色盘 ---------- */

  const PALETTES = {
    dune2: {
      base: [162, 96, 20],
      glow1: [226, 148, 42],
      glow2: [142, 18, 11],
      shadow: [88, 42, 10],
    },
    oppenheimer: {
      base: [134, 58, 14],
      glow1: [220, 114, 26],
      glow2: [122, 20, 12],
      shadow: [38, 16, 10],
    },
    bladerunner2049: {
      base: [16, 62, 78],
      glow1: [24, 128, 150],
      glow2: [206, 78, 22],
      shadow: [11, 26, 38],
    },
    spiderverse: {
      base: [92, 18, 44],
      glow1: [192, 36, 68],
      glow2: [212, 126, 28],
      shadow: [28, 14, 48],
    },
    interstellar: {
      base: [22, 46, 74],
      glow1: [58, 102, 148],
      glow2: [188, 124, 48],
      shadow: [12, 22, 38],
    },
    budapest: {
      base: [112, 44, 68],
      glow1: [182, 80, 106],
      glow2: [146, 88, 52],
      shadow: [46, 18, 34],
    },
    inception: {
      base: [20, 52, 70],
      glow1: [48, 112, 140],
      glow2: [152, 32, 28],
      shadow: [12, 24, 36],
    },
    inthemoodforlove: {
      base: [118, 18, 24],
      glow1: [188, 38, 32],
      glow2: [188, 118, 34],
      shadow: [42, 10, 14],
    },
    district9: {
      base: [122, 78, 26],
      glow1: [192, 128, 46],
      glow2: [96, 36, 20],
      shadow: [38, 22, 12],
    },
    parasite: {
      base: [24, 52, 46],
      glow1: [64, 118, 96],
      glow2: [168, 108, 42],
      shadow: [10, 22, 20],
    },
    forrestgump: {
      base: [34, 72, 112],
      glow1: [88, 152, 206],
      glow2: [168, 114, 62],
      shadow: [14, 28, 48],
    },
    matrix: {
      base: [16, 44, 48],
      glow1: [38, 106, 112],
      glow2: [24, 72, 88],
      shadow: [8, 18, 22],
    },
    wanderingearth2: {
      base: [20, 44, 76],
      glow1: [54, 106, 162],
      glow2: [204, 86, 32],
      shadow: [10, 20, 38],
    },
    newpaintedskin: {
      base: [88, 32, 36],
      glow1: [158, 64, 58],
      glow2: [142, 92, 38],
      shadow: [30, 14, 18],
    },
    sintel: {
      base: [26, 52, 78],
      glow1: [64, 114, 158],
      glow2: [176, 86, 36],
      shadow: [12, 20, 34],
    },
  };

  const LOCAL_POSTER_MATCHERS = [
    { re: /沙丘\s*2|dune.*two/i, poster: "/static/posters/dune2.jpg", paletteKey: "dune2" },
    { re: /奥本海默|oppenheimer/i, poster: "/static/posters/oppenheimer.jpg", paletteKey: "oppenheimer" },
    { re: /银翼杀手\s*2049|blade\s*runner\s*2049/i, poster: "/static/posters/bladerunner2049.jpg", paletteKey: "bladerunner2049" },
    { re: /阿甘正传|forrest\s*gump/i, poster: "/static/posters/forrestgump.jpg", paletteKey: "forrestgump" },
    { re: /寄生虫|parasite/i, poster: "/static/posters/parasite.jpg", paletteKey: "parasite" },
    { re: /流浪地球\s*2|wandering\s*earth\s*(?:2|ii)/i, poster: "/static/posters/wanderingearth2.jpg", paletteKey: "wanderingearth2" },
    { re: /黑客帝国|the\s*matrix/i, poster: "/static/posters/matrix.jpg", paletteKey: "matrix" },
    { re: /纵横宇宙|across.*spider/i, poster: "/static/posters/spiderverse.jpg", paletteKey: "spiderverse" },
    { re: /星际穿越|interstellar/i, poster: "/static/posters/interstellar.jpg", paletteKey: "interstellar" },
    { re: /布达佩斯大饭店|grand\s*budapest/i, poster: "/static/posters/budapest.jpg", paletteKey: "budapest" },
    { re: /盗梦空间|inception/i, poster: "/static/posters/inception.jpg", paletteKey: "inception" },
    { re: /花样年华|mood\s*for\s*love/i, poster: "/static/posters/inthemoodforlove.jpg", paletteKey: "inthemoodforlove" },
    { re: /第九区|district\s*9/i, poster: "/static/posters/district9.jpg", paletteKey: "district9" },
    { re: /画皮|painted\s*skin/i, poster: "/static/posters/newpaintedskin.jpg", paletteKey: "newpaintedskin" },
    { re: /sintel/i, poster: "/static/posters/sintel.jpg", paletteKey: "sintel" },
  ];


  const copyFeedbackTimers = new WeakMap();
  const SEARCH_PREF_STORAGE = "x_cue_search_prefs_v1";
  const SEARCH_HISTORY_STORAGE = "x_cue_search_history_v1";
  const SEARCH_FAVORITES_STORAGE = "x_cue_search_favorites_v1";
  const SEARCH_PREF_DEFAULTS = {
    filterRes: "all",
    filterFeature: "all",
    filterSize: "all",
    filterSeeds: "all",
    hideUnknownSeeds: false,
    searchSort: "smart",
  };

  const state = {
    data: null,
    featured: null,
    featuredGroup: "",
    featuredCategory: "",
    featuredLoading: null,
    featuredDetailSeq: 0,
    mikanBrowse: null,
    mikanBrowseLoading: false,
    mikanBrowseError: "",
    mikanBrowseSeq: 0,
    mikanDay: "",
    searchTarget: "",
    downloadConfirm: null,
    view: "home", // "home" | "setup"
    deck: "featured", // "featured" | "mine"
    customListId: "",
    playlistDialogMode: "",
    playlistPickerItem: null,
    playlistPickerItems: [],
    savedPosByDeck: {
      featured: 0, // len >= 8 默认停在第 1 张 (index 0 -> 显示 1 / 8)
      mine: 0,
    },
    mineInitialized: false,
    lastMineLen: -1,
    lastMineKey: "",
    // 120Hz 连续浮点物理与三段编舞状态
    phys: {
      pos: 0,
      target: 0,
      vel: 0,
      rafId: 0,
      lastTs: 0,
      activeCenterIdx: -1,
      activeCenterKey: "",
      activeDeckLen: -1,
      choreoMode: "intro", // "intro" | "switch" | "done"
      choreoStart: 0,
      rise: 0,
      spread: 0,
      depth3d: 0,
      isDragging: false,
      wheelSnapTimer: null,
      mountedByVIdx: new Map(),
    },
    drag: null,
    suppressClickUntil: 0,
    query: "",
    searchFilledFromCard: false,
    ...loadSearchPrefs(),
    searchHistory: loadSearchHistory(),
    searchFavorites: loadSearchFavorites(),
    selectedSearchRids: new Set(),
    searching: false,
    searchResults: null,
    searchSeq: 0,
    searchAbort: null,
    prewarmAbort: null,
    waitingCopyRids: new Set(),
    magnetCache: new Map(),
    magnetInflight: new Map(),
    torrentStats: new Map(),
    torrentStatsPending: new Set(),
    taskByRid: new Map(),
    cachedDiagText: "",
    drawerMode: "",
    drawerClosingTimer: null,
    dialogClosing: false,
    returnToSheet: null,
    overlayDepth: 0,
    ignoringPopCount: 0,
    sheetTab: "watchlist",
    sheetFilter: "",
    pendingSheetRefresh: false,
    setupMode: "xunlei",
    settingsMode: "xunlei",
    loadStateSeq: 0,
    lastFingerprint: "",
    toastTimer: null,
    pollTimer: null,
    xunleiTasks: [],
    xunleiTasksLoading: false,
    xunleiTasksError: "",
    xunleiTasksSeq: 0,
    xunleiDirs: [],
    xunleiDirsConnectionId: "",
    xunleiDirsLoading: false,
    xunleiDirsError: "",
    xunleiDirsSeq: 0,
    xunleiSelected: new Set(),
    backgroundJobs: null,
    backgroundJobsLoading: false,
    backgroundJobsError: "",
    backgroundJobsFetchedAt: 0,
    prowlarrProbe: null,
    paletteCache: new Map(),
    fallbackPosterCache: new Map(),
    prefetchedPosters: new Set(),
  };

  function loadStoredJson(key, fallback) {
    try {
      const raw = window.localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }

  function saveStoredJson(key, value) {
    try {
      window.localStorage.setItem(key, JSON.stringify(value));
    } catch {
      // 本地存储被禁用时仅在本次会话保留
    }
  }

  function loadSearchPrefs() {
    const raw = loadStoredJson(SEARCH_PREF_STORAGE, {});
    const prefs = { ...SEARCH_PREF_DEFAULTS };
    if (raw && typeof raw === "object") {
      if (["all", "2160", "1080"].includes(raw.filterRes)) prefs.filterRes = raw.filterRes;
      if (["all", "hdr", "dolby", "subtitle"].includes(raw.filterFeature)) prefs.filterFeature = raw.filterFeature;
      if (["all", "small", "medium", "large"].includes(raw.filterSize)) prefs.filterSize = raw.filterSize;
      if (["all", "10", "30", "100"].includes(String(raw.filterSeeds))) prefs.filterSeeds = String(raw.filterSeeds);
      if (["smart", "seeders", "size_desc", "size_asc", "newest"].includes(raw.searchSort)) prefs.searchSort = raw.searchSort;
      prefs.hideUnknownSeeds = Boolean(raw.hideUnknownSeeds);
    }
    return prefs;
  }

  function saveSearchPrefs() {
    saveStoredJson(SEARCH_PREF_STORAGE, {
      filterRes: state.filterRes,
      filterFeature: state.filterFeature,
      filterSize: state.filterSize,
      filterSeeds: state.filterSeeds,
      hideUnknownSeeds: Boolean(state.hideUnknownSeeds),
      searchSort: state.searchSort,
    });
  }

  function loadSearchHistory() {
    const raw = loadStoredJson(SEARCH_HISTORY_STORAGE, []);
    return Array.isArray(raw)
      ? raw.filter((item) => typeof item === "string" && item.trim()).map((item) => item.trim().slice(0, 100)).slice(0, 20)
      : [];
  }

  function loadSearchFavorites() {
    const raw = loadStoredJson(SEARCH_FAVORITES_STORAGE, []);
    if (!Array.isArray(raw)) return [];
    return raw
      .filter((item) => item && typeof item === "object" && String(item.query || "").trim())
      .map((item) => ({
        query: String(item.query).trim().slice(0, 100),
        ...loadSearchPrefsFromValue(item),
      }))
      .slice(0, 20);
  }

  function loadSearchPrefsFromValue(raw) {
    const prefs = { ...SEARCH_PREF_DEFAULTS };
    if (["all", "2160", "1080"].includes(raw.filterRes)) prefs.filterRes = raw.filterRes;
    if (["all", "hdr", "dolby", "subtitle"].includes(raw.filterFeature)) prefs.filterFeature = raw.filterFeature;
    if (["all", "small", "medium", "large"].includes(raw.filterSize)) prefs.filterSize = raw.filterSize;
    if (["all", "10", "30", "100"].includes(String(raw.filterSeeds))) prefs.filterSeeds = String(raw.filterSeeds);
    if (["smart", "seeders", "size_desc", "size_asc", "newest"].includes(raw.searchSort)) prefs.searchSort = raw.searchSort;
    prefs.hideUnknownSeeds = Boolean(raw.hideUnknownSeeds);
    return prefs;
  }

  function recordSearchHistory(query) {
    const value = String(query || "").trim();
    if (!value) return;
    state.searchHistory = [value, ...state.searchHistory.filter((item) => item !== value)].slice(0, 20);
    saveStoredJson(SEARCH_HISTORY_STORAGE, state.searchHistory);
  }

  function searchCondition() {
    return {
      filterRes: state.filterRes,
      filterFeature: state.filterFeature,
      filterSize: state.filterSize,
      filterSeeds: String(state.filterSeeds || "all"),
      hideUnknownSeeds: Boolean(state.hideUnknownSeeds),
      searchSort: state.searchSort,
    };
  }

  function sameSearchCondition(a, b) {
    return (
      a.filterRes === b.filterRes &&
      a.filterFeature === b.filterFeature &&
      a.filterSize === b.filterSize &&
      String(a.filterSeeds || "all") === String(b.filterSeeds || "all") &&
      Boolean(a.hideUnknownSeeds) === Boolean(b.hideUnknownSeeds) &&
      a.searchSort === b.searchSort
    );
  }

  function currentSearchFavorite() {
    const condition = searchCondition();
    return {
      query: String(state.query || "").trim(),
      ...condition,
    };
  }

  function searchFavoriteActive() {
    const condition = searchCondition();
    return state.searchFavorites.some(
      (item) => item.query === state.query && sameSearchCondition(item, condition)
    );
  }

  function defaultDeckIndex(len) {
    if (len <= 0) return 0;
    if (len >= 8) return 0;
    return Math.floor((len - 1) / 2);
  }

  /* ---------- 动态流体环境光场 Canvas 引擎（1.1s 绵长呼吸流转） ---------- */

  const AmbientField = (() => {
    const ctx = ambientCanvas.getContext("2d", { alpha: false });
    let width = 0;
    let height = 0;
    let current = clonePalette(PALETTES.dune2);
    let fromPal = clonePalette(PALETTES.dune2);
    let targetPal = clonePalette(PALETTES.dune2);
    let animStart = 0;
    let animDuration = 1100;
    let rafId = 0;
    let resizeRaf = 0;
    let grainPattern = null;

    function clonePalette(p) {
      return {
        base: [...p.base],
        glow1: [...p.glow1],
        glow2: [...p.glow2],
        shadow: [...p.shadow],
      };
    }

    function lerp(a, b, t) {
      return a + (b - a) * t;
    }

    function lerpRgb(c1, c2, t) {
      return [
        Math.round(lerp(c1[0], c2[0], t)),
        Math.round(lerp(c1[1], c2[1], t)),
        Math.round(lerp(c1[2], c2[2], t)),
      ];
    }

    function buildGrain() {
      const g = document.createElement("canvas");
      g.width = 128;
      g.height = 128;
      const gctx = g.getContext("2d");
      const img = gctx.createImageData(128, 128);
      const d = img.data;
      let seed = 20261218;
      for (let i = 0; i < d.length; i += 4) {
        seed = (seed * 1664525 + 1013904223) >>> 0;
        const v = (seed >>> 24) & 255;
        d[i] = v;
        d[i + 1] = v;
        d[i + 2] = v;
        d[i + 3] = 10;
      }
      gctx.putImageData(img, 0, 0);
      grainPattern = ctx.createPattern(g, "repeat");
    }

    function resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      const nextW = Math.max(320, Math.floor(window.innerWidth * dpr));
      const nextH = Math.max(320, Math.floor(window.innerHeight * dpr));
      if (!grainPattern) buildGrain();
      if (nextW !== width || nextH !== height) {
        width = nextW;
        height = nextH;
        ambientCanvas.width = width;
        ambientCanvas.height = height;
      }
      draw(current);
    }

    function scheduleResize() {
      if (resizeRaf) return;
      resizeRaf = requestAnimationFrame(() => {
        resizeRaf = 0;
        resize();
      });
    }

    function rgba(rgb, a) {
      return `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${a})`;
    }

    function drawOrb(cx, cy, radius, rgb, alpha) {
      const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, radius);
      grad.addColorStop(0, rgba(rgb, alpha));
      grad.addColorStop(0.5, rgba(rgb, alpha * 0.56));
      grad.addColorStop(1, rgba(rgb, 0));
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, width, height);
    }

    function draw(pal) {
      if (!width || !height) return;
      const maxDim = Math.max(width, height);

      ctx.globalCompositeOperation = "source-over";
      ctx.fillStyle = `rgb(${pal.base[0]}, ${pal.base[1]}, ${pal.base[2]})`;
      ctx.fillRect(0, 0, width, height);

      drawOrb(width * 0.14, height * 0.84, maxDim * 0.74, pal.shadow, 0.76);
      drawOrb(width * 0.88, height * 0.12, maxDim * 0.58, pal.shadow, 0.52);
      drawOrb(width * 0.44, height * 0.3, maxDim * 0.84, pal.glow1, 0.88);
      drawOrb(width * 0.82, height * 0.88, maxDim * 0.7, pal.glow2, 0.9);
      drawOrb(width * 0.5, height * 0.48, maxDim * 0.44, pal.glow1, 0.32);

      if (grainPattern) {
        ctx.fillStyle = grainPattern;
        ctx.fillRect(0, 0, width, height);
      }
    }

    function tick(now) {
      const rawT = clamp((now - animStart) / animDuration, 0, 1);
      const t = easeAmbient(rawT);
      current = {
        base: lerpRgb(fromPal.base, targetPal.base, t),
        glow1: lerpRgb(fromPal.glow1, targetPal.glow1, t),
        glow2: lerpRgb(fromPal.glow2, targetPal.glow2, t),
        shadow: lerpRgb(fromPal.shadow, targetPal.shadow, t),
      };
      draw(current);
      if (rawT < 1) {
        rafId = requestAnimationFrame(tick);
      } else {
        rafId = 0;
      }
    }

    function transitionTo(nextPal, duration = 1100) {
      if (!nextPal) return;
      const reducedMotion = Boolean(
        window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches
      );
      if (duration <= 0 || document.hidden || reducedMotion) {
        if (rafId) {
          cancelAnimationFrame(rafId);
          rafId = 0;
        }
        fromPal = clonePalette(nextPal);
        targetPal = clonePalette(nextPal);
        current = clonePalette(nextPal);
        draw(current);
        return;
      }
      fromPal = clonePalette(current);
      targetPal = clonePalette(nextPal);
      animStart = performance.now();
      animDuration = duration;
      if (!rafId) {
        rafId = requestAnimationFrame(tick);
      }
    }

    window.addEventListener("resize", scheduleResize, { passive: true });
    resize();

    return { transitionTo, resize };
  })();

  /* ---------- 同源 Canvas 海报色彩提取 ---------- */

  function rgbToHsl(r, g, b) {
    const rn = r / 255;
    const gn = g / 255;
    const bn = b / 255;
    const max = Math.max(rn, gn, bn);
    const min = Math.min(rn, gn, bn);
    let h = 0;
    let s = 0;
    const l = (max + min) / 2;
    if (max !== min) {
      const d = max - min;
      s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
      if (max === rn) h = (gn - bn) / d + (gn < bn ? 6 : 0);
      else if (max === gn) h = (bn - rn) / d + 2;
      else h = (rn - gn) / d + 4;
      h *= 60;
    }
    return [h, s, l];
  }

  function hslToRgb(h, s, l) {
    const hue = ((h % 360) + 360) % 360;
    const c = (1 - Math.abs(2 * l - 1)) * s;
    const x = c * (1 - Math.abs(((hue / 60) % 2) - 1));
    const m = l - c / 2;
    let r1 = 0;
    let g1 = 0;
    let b1 = 0;
    if (hue < 60) [r1, g1, b1] = [c, x, 0];
    else if (hue < 120) [r1, g1, b1] = [x, c, 0];
    else if (hue < 180) [r1, g1, b1] = [0, c, x];
    else if (hue < 240) [r1, g1, b1] = [0, x, c];
    else if (hue < 300) [r1, g1, b1] = [x, 0, c];
    else [r1, g1, b1] = [c, 0, x];
    return [
      Math.round((r1 + m) * 255),
      Math.round((g1 + m) * 255),
      Math.round((b1 + m) * 255),
    ];
  }

  function sanitizeCinemaHue(h) {
    if (h > 46 && h < 175) {
      return h < 92 ? 36 : 202;
    }
    return h;
  }

  function samplePaletteFromImage(imgEl, cacheKey) {
    if (cacheKey && state.paletteCache.has(cacheKey)) {
      return state.paletteCache.get(cacheKey);
    }
    try {
      const w = 32;
      const h = 44;
      const c = document.createElement("canvas");
      c.width = w;
      c.height = h;
      const cctx = c.getContext("2d", { willReadFrequently: true });
      cctx.drawImage(imgEl, 0, 0, w, h);
      const data = cctx.getImageData(0, 0, w, h).data;

      const buckets = Array.from({ length: 12 }, () => ({ weight: 0, hSum: 0, sSum: 0 }));
      for (let i = 0; i < data.length; i += 4) {
        const [hue, sat, lig] = rgbToHsl(data[i], data[i + 1], data[i + 2]);
        if (lig < 0.1 || lig > 0.88 || sat < 0.14) continue;
        const idx = Math.floor(hue / 30) % 12;
        const wgt = sat * (1 - Math.abs(lig - 0.48));
        buckets[idx].weight += wgt;
        buckets[idx].hSum += hue * wgt;
        buckets[idx].sSum += sat * wgt;
      }

      const ranked = buckets
        .filter((b) => b.weight > 0.2)
        .sort((a, b) => b.weight - a.weight);

      if (!ranked.length) return PALETTES.interstellar;

      const p1 = ranked[0];
      const h1 = sanitizeCinemaHue(p1.hSum / p1.weight);
      const s1 = clamp((p1.sSum / p1.weight) * 1.28, 0.46, 0.82);

      const p2 = ranked.find((b) => Math.abs(b.hSum / b.weight - h1) > 35) || ranked[1] || p1;
      const rawH2 = p2 === p1 ? (h1 + 38) % 360 : p2.hSum / p2.weight;
      const h2 = sanitizeCinemaHue(rawH2);
      const s2 = clamp((p2.sSum / p2.weight) * 1.3, 0.48, 0.84);

      const pal = {
        base: hslToRgb(h1, s1 * 0.86, 0.23),
        glow1: hslToRgb(h1, s1, 0.43),
        glow2: hslToRgb(h2, s2, 0.34),
        shadow: hslToRgb(h1, s1 * 0.7, 0.11),
      };
      if (cacheKey) state.paletteCache.set(cacheKey, pal);
      return pal;
    } catch {
      if (cacheKey) state.paletteCache.set(cacheKey, PALETTES.dune2);
      return PALETTES.dune2;
    }
  }

  /* ---------- 35mm 胶片级有字兜底封面（侧翼亦可一眼辨认片名与年份） ---------- */

  function wrapCanvasText(ctx, text, maxWidth, maxLines) {
    const chars = Array.from(String(text || "").trim() || "未命名影片");
    const lines = [];
    let cur = "";
    for (let i = 0; i < chars.length; i++) {
      const ch = chars[i];
      const next = cur + ch;
      if (ctx.measureText(next).width > maxWidth && cur) {
        lines.push(cur);
        if (lines.length >= maxLines) {
          const last = lines[maxLines - 1];
          lines[maxLines - 1] = Array.from(last).slice(0, Math.max(1, Array.from(last).length - 1)).join("") + "…";
          return lines;
        }
        cur = ch;
      } else {
        cur = next;
      }
    }
    if (cur) lines.push(cur);
    return lines;
  }

  function makeFallbackPoster(title, year) {
    const clean = cleanMovieTitle(title);
    const key = `${clean}|${year || ""}`;
    if (state.fallbackPosterCache.has(key)) {
      return state.fallbackPosterCache.get(key);
    }
    const c = document.createElement("canvas");
    c.width = 480;
    c.height = 706;
    const g = c.getContext("2d");

    let hash = 0;
    for (let i = 0; i < clean.length; i++) {
      hash = (hash * 31 + clean.charCodeAt(i)) >>> 0;
    }
    const hues = [28, 204, 346, 222, 16];
    const hue = hues[hash % hues.length];
    const topRgb = hslToRgb(hue, 0.56, 0.24);
    const botRgb = hslToRgb((hue + 24) % 360, 0.6, 0.08);

    const bg = g.createLinearGradient(0, 0, 480, 706);
    bg.addColorStop(0, `rgb(${topRgb[0]}, ${topRgb[1]}, ${topRgb[2]})`);
    bg.addColorStop(1, `rgb(${botRgb[0]}, ${botRgb[1]}, ${botRgb[2]})`);
    g.fillStyle = bg;
    g.fillRect(0, 0, 480, 706);

    const spot = g.createRadialGradient(240, 260, 12, 240, 260, 340);
    const glowRgb = hslToRgb(hue, 0.72, 0.45);
    spot.addColorStop(0, `rgba(${glowRgb[0]}, ${glowRgb[1]}, ${glowRgb[2]}, 0.38)`);
    spot.addColorStop(1, "rgba(0, 0, 0, 0)");
    g.fillStyle = spot;
    g.fillRect(0, 0, 480, 706);

    g.strokeStyle = "rgba(255, 255, 255, 0.15)";
    g.lineWidth = 1.5;
    g.strokeRect(28, 28, 424, 650);

    g.fillStyle = "rgba(255, 255, 255, 0.44)";
    g.font = '500 14px "Source Han Sans SC", "PingFang SC", sans-serif';
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.fillText("CUE CINEMA", 240, 72);

    // 正中央电影级克制片名与年份排版（处于 y=230..390 黄金视觉区，不被底部标题层遮挡）
    const charCount = Array.from(clean).length;
    const fontSize = charCount <= 5 ? 44 : charCount <= 10 ? 36 : 30;
    const lineHeight = Math.round(fontSize * 1.36);
    g.font = `600 ${fontSize}px "Source Han Sans SC", "PingFang SC", sans-serif`;
    const lines = wrapCanvasText(g, clean, 356, 3);
    const totalH = lines.length * lineHeight;
    const startY = 300 - totalH / 2 + lineHeight / 2;

    g.shadowColor = "rgba(0, 0, 0, 0.42)";
    g.shadowBlur = 16;
    g.shadowOffsetY = 3;
    g.fillStyle = "rgba(255, 255, 255, 0.92)";
    for (let i = 0; i < lines.length; i++) {
      g.fillText(lines[i], 240, startY + i * lineHeight);
    }
    g.shadowBlur = 0;
    g.shadowOffsetY = 0;

    // 标题下方极细装饰短线与年份
    const ruleY = startY + (lines.length - 1) * lineHeight + fontSize * 0.86;
    g.strokeStyle = "rgba(255, 255, 255, 0.28)";
    g.lineWidth = 1.2;
    g.beginPath();
    g.moveTo(208, ruleY);
    g.lineTo(272, ruleY);
    g.stroke();

    if (year) {
      g.fillStyle = "rgba(255, 255, 255, 0.62)";
      g.font = '500 17px "Source Han Sans SC", "PingFang SC", sans-serif';
      g.fillText(String(year), 240, ruleY + 26);
    }

    const url = c.toDataURL("image/jpeg", 0.9);
    state.fallbackPosterCache.set(key, url);
    return url;
  }

  /* ---------- 基础工具与片名/磁力清洗智能排序函数 ---------- */

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  const LEADING_TECH_OR_YEAR_RE =
    /^(?:[\[【(（]\s*)?(?:(?:19|20)\d{2}\b|(?:2160p|1080[pi]|720p|480p|4k|8k|uhd|ultrahd|hdr\d*\+?|dovi|dv|dolby|bluray|blu-ray|bdmv|bdiso|iso|remux|web-?dl|webrip|bdrip|hdtv|x26[45]|h\.?26[45]|hevc|avc|aac|ac3|dts|truehd|atmos|10bit|60fps|120fps|国语|国英|国粤|双语|中字|中文字幕|简繁|原盘|蓝光|杜比)(?=$|[^A-Za-z0-9]))/i;

  const LEADING_META_BRACKET_RE =
    /^(?:(?:[\[【]\s*)?(?:[^\]】]*(?:\.(?:com|cn|net|org|cc|tv|me)|www[\s.]|4ksj|cmct|frds|hdchina|chd|mteam|ourbits|pter|audiences|hds|wiki|beast|dreamhd|字幕|音轨|国语|国英|国粤|双语|简繁|中字|蓝光|原盘|bdmv|iso|4k|2160p|1080p|uhd|hdr|杜比|高码|版本|高清|剧集|电影|首发|独家)[^\]】]*)[\]】][\s._-]*)+/i;

  function stripLeadingForumIndex(raw) {
    const s = String(raw || "");
    const m = s.match(/^\s*(\d{3,6})[\s._-]+([A-Za-z\u4e00-\u9fff\[【].*)$/);
    if (!m) return s;
    const rest = m[2];
    if (LEADING_TECH_OR_YEAR_RE.test(rest)) return s;
    return rest;
  }

  function cleanMovieTitle(raw) {
    let s = String(raw || "").trim();
    if (!s) return "未命名影片";
    s = s.replace(/\.torrent$/i, "").trim();
    s = stripLeadingForumIndex(s);
    const withoutMetaPrefix = s.replace(LEADING_META_BRACKET_RE, "").trim();
    if (withoutMetaPrefix) s = withoutMetaPrefix;

    let base = "";
    if (/^[\[【]([^\]】]+)[\]】]/.test(s)) {
      base = s.match(/^[\[【]([^\]】]+)[\]】]/)[1].trim();
    } else if (!/[\[【]/.test(s) && /^[^\]】]+[\]】]/.test(s)) {
      base = s.split(/[\]】]/)[0].trim();
    } else {
      base = s.split("[")[0].split("【")[0].trim();
    }
    base = (base || s)
      .split(/[\s._]+(?:2160p|1080[pi]|720p|480p|uhd|ultrahd|blu-?ray|web-?dl|webrip|bdrip|remux|bdmv|hdtv|hevc|x26[45]|h\.?26[45])\b/i)[0]
      .replace(/[\s._]+(?:19|20)\d{2}$/, "")
      .replace(/\s+公开短片验收$/, "")
      .replace(/([\u4e00-\u9fff])(?:4k|2160p|1080p|uhd)\b/gi, "$1")
      .replace(/[._]+/g, " ")
      .replace(/\s{2,}/g, " ")
      .trim();
    return base || s;
  }

  function formatSearchDisplayTitle(item) {
    let s = String(item?.name || item?.title || "").trim();
    if (!s) return "未命名资源";
    s = s.replace(/\.torrent$/i, "");
    // 剥离无意义前导论坛编号（如 2200. / 2857. / 1017.），但完整保留《1917》《2012》《2046》等数字片名
    s = stripLeadingForumIndex(s);
    // 剥离首尾资源站网址水印与纯流水号后缀（如 [4ksj.com]、-62637）
    s = s.replace(/\[(?:4ksj\.com|www\.[^\]]+)\]/gi, "");
    s = s.replace(/-\d{4,6}$/, "");
    // 拆分年份与分辨率连点（如 2024.2160p -> 2024 2160p），同时保护小数点与声道数（64.36、5.1、7.1）
    s = s.replace(/\b((?:19|20)\d{2})\.(?=\d{3,4}[pi]\b)/gi, "$1 ");
    s = s.replace(/(^|[^\d])[._]+(?=[^\d]|$)/g, "$1 ");
    s = s.replace(/([\u4e00-\u9fffA-Za-z\])】])\.(?=\d)/g, "$1 ");
    s = s.replace(/(\d)\.(?=[\u4e00-\u9fffA-Za-z\[(【])/g, "$1 ");
    s = s.replace(/_+/g, " ");
    s = s.replace(/\s{2,}/g, " ").trim();
    return s || String(item?.title || "未命名资源");
  }

  function formatBytes(bytes) {
    const n = Number(bytes) || 0;
    if (n <= 0) return "";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let i = 0;
    let v = n;
    while (v >= 1024 && i < units.length - 1) {
      v /= 1024;
      i += 1;
    }
    return `${v.toFixed(v >= 100 ? 0 : 1)} ${units[i]}`;
  }

  function formatSpeed(bytesPerSecond) {
    if (bytesPerSecond === null || bytesPerSecond === undefined) return "";
    const n = Number(bytesPerSecond);
    if (!Number.isFinite(n) || n < 0) return "";
    if (n < 1) return "0 B/s";
    return `${formatBytes(n)}/s`;
  }

  function formatEta(seconds) {
    if (seconds === null || seconds === undefined) return "";
    const n = Number(seconds);
    if (!Number.isFinite(n) || n < 0) return "";
    const total = Math.round(n);
    if (total < 5) return "即将完成";
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    if (hours > 0) return `${hours}小时${minutes}分`;
    if (minutes > 0) return `${minutes}分${secs}秒`;
    return `${secs}秒`;
  }

  function extractSizeFromName(name) {
    const s = String(name || "");
    const m = s.match(/(\d+(?:\.\d+)?)\s*(TB|GB|MB|T|G|M)(?![A-Za-z])/i);
    if (!m) return "";
    const num = Number(m[1]);
    if (!Number.isFinite(num) || num <= 0) return "";
    const rawUnit = m[2].toUpperCase();
    const unit = rawUnit.length === 1 ? `${rawUnit}B` : rawUnit;
    return `${num >= 100 ? num.toFixed(1) : m[1]} ${unit}`;
  }

  function parseSizeBytes(item) {
    const direct = typeof item === "string" ? 0 : Number(item?.size) || 0;
    if (direct > 0) return direct;
    const text = typeof item === "string" ? item : String(item?.name || "");
    const m = text.match(/(\d+(?:\.\d+)?)\s*(TB|GB|MB|T|G|M)(?![A-Za-z])/i);
    if (!m) return 0;
    const v = parseFloat(m[1]);
    const u = m[2].toUpperCase();
    if (u.startsWith("T")) return v * 1024 ** 4;
    if (u.startsWith("G")) return v * 1024 ** 3;
    return v * 1024 ** 2;
  }

  function knownCount(value) {
    if (value === null || value === undefined || value === "") return null;
    const n = Number(value);
    return Number.isFinite(n) && n >= 0 ? n : null;
  }

  function magnetTrackerCount(magnet) {
    const value = String(magnet || "");
    if (!value.toLowerCase().startsWith("magnet:?")) return 0;
    return (value.match(/[?&]tr=/gi) || []).length;
  }

  function publishedTimestamp(item) {
    const raw = String(item?.published_at || item?.publishDate || item?.pubDate || "").trim();
    if (!raw) return 0;
    const value = Date.parse(raw);
    return Number.isFinite(value) ? value : 0;
  }

  function isRawDiscName(name) {
    return /(?:\b(?:bdmv|iso|bdiso|dvdiso|disc\s*\d+)\b|蓝光\s*iso|蓝光原盘|原盘\s*(?:bdmv|diy|iso)|\[原盘|【原盘|\.iso\b)/i.test(
      String(name || "")
    );
  }

  function extractFeatureTags(name) {
    const s = String(name || "");
    const tags = [];
    if (isRawDiscName(s)) {
      tags.push({ text: "原盘镜像(需专业播放器)", cls: "warn" });
    } else if (/\bremux\b/i.test(s)) {
      tags.push({ text: "REMUX 无损", cls: "" });
    }
    if (/杜比视界|dolby\s*vision|\bdovi\b|\bdv\b/i.test(s)) {
      tags.push({ text: "杜比视界", cls: "" });
    } else if (/hdr10\+|hdr/i.test(s)) {
      tags.push({ text: "HDR", cls: "" });
    }
    if (/atmos|全景声|truehd/i.test(s)) {
      tags.push({ text: "全景声", cls: "" });
    }
    if (/中文字幕|中字|简繁|双语字幕|特效字幕/i.test(s)) {
      tags.push({ text: "中文字幕", cls: "" });
    }
    if (/120\s*fps|120帧/i.test(s)) {
      tags.push({ text: "120帧", cls: "" });
    } else if (/60\s*fps|60帧/i.test(s)) {
      tags.push({ text: "60帧", cls: "" });
    }
    return tags.slice(0, 4);
  }

  function normalizeForMatch(str) {
    return String(str || "")
      .normalize("NFKC")
      .toLowerCase()
      .replace(/[^\p{L}\p{N}]+/gu, "");
  }

  function extractPrimaryTitlesForSort(item) {
    let s = String(item?.title || item?.name || "").trim();
    s = s.replace(/\.torrent$/i, "");
    s = stripLeadingForumIndex(s);
    const withoutMetaPrefix = s.replace(LEADING_META_BRACKET_RE, "").trim();
    if (withoutMetaPrefix) s = withoutMetaPrefix;
    s = s.replace(/[\[【][^\]】]*(?:字幕|音轨|国语|国英|双语|简繁|帧|高码|版本|杜比|HDR|原盘|BDMV|ISO|DIY|4ksj|cmct)[^\]】]*[\]】]/gi, " ");
    if (/^[\[【][^\]】]+[\]】]/.test(s)) {
      s = s.replace(/^[\[【]([^\]】]+)[\]】]/, "$1 ");
    } else if (!/[\[【]/.test(s) && /^[^\]】]+[\]】]/.test(s)) {
      s = s.replace(/^([^\]】]+)[\]】]/, "$1 ");
    }
    s = s.replace(/[\[【][^\]】]*[\]】]/g, " ");
    s = s.replace(/[\[【][^\]】]*$/g, " ");
    s = s.replace(/([\u4e00-\u9fff])(?:4k|2160p|1080p|720p|uhd)\b/gi, "$1 ");
    s = s.split(/\b(?:2160p|1080p|720p|UHD|ULTRAHD|Blu-?Ray|WEB-?DL|REMUX|HEVC|x264|x265)\b/i)[0];
    s = s.replace(/[\s._]+(?:19|20)\d{2}[\s._]*$/, "");
    s = s.replace(/[._]+/g, " ").replace(/\s+/g, " ").trim();
    const out = [normalizeForMatch(s)];
    if (/[\u4e00-\u9fff]/.test(s)) {
      const m = s.match(/^(.*?[\u4e00-\u9fff\d季部篇）)】])\s+[A-Za-z]{2,}\b/);
      if (m) {
        out.push(normalizeForMatch(m[1]));
      }
    }
    return out.filter(Boolean);
  }

  function computeRelevanceScore(item, query) {
    const qNorm = normalizeForMatch(query);
    if (!qNorm) return 0;
    const qTokens = String(query || "")
      .normalize("NFKC")
      .toLowerCase()
      .split(/\s+/)
      .map((t) => normalizeForMatch(t))
      .filter(Boolean);
    const qNums = (qNorm.match(/\d+/g) || []).join(",");

    const prims = extractPrimaryTitlesForSort(item);
    const fullNorm = normalizeForMatch(`${item?.title || ""} ${item?.name || ""}`);

    // 1) 主标题完全精确命中（例如搜 "沙丘 2"，主片名正是 "沙丘2"）
    for (const p of prims) {
      if (p === qNorm) return 100;
    }

    // 检查续集数字是否匹配（若搜索词带 "2"，不含 "2" / "parttwo" / "ii" 的前作或衍生剧必须降权）
    const hasNumMatch = !qNums || prims.some((p) => (p.match(/\d+/g) || []).join(",") === qNums) || (qNums === "2" && /parttwo\b/i.test(fullNorm));

    for (const p of prims) {
      if (p.startsWith(qNorm) && hasNumMatch) return 88;
    }
    if (qTokens.length > 1 && qTokens.every((tk) => prims.some((p) => p.includes(tk))) && hasNumMatch) {
      return 82;
    }
    if (fullNorm.includes(qNorm) && hasNumMatch) {
      return 72;
    }
    if (qTokens.every((tk) => fullNorm.includes(tk))) {
      return 45;
    }
    for (const p of prims) {
      if (qNorm.startsWith(p) && p.length >= 2) return 25;
    }
    return 10;
  }

  function effectiveResolution(item) {
    const r = Number(item?.resolution) || 0;
    if (r > 0) return r;
    const s = String(item?.name || "");
    if (/\b(?:2160p|4k|uhd)\b/i.test(s)) return 2160;
    if (/\b1080[pi]\b/i.test(s)) return 1080;
    if (/\b720p\b/i.test(s)) return 720;
    return 0;
  }

  function smartSearchOrder(a, b, query) {
    // 1) 与搜索词的相关性最高优先（如搜《沙丘 2》时，《沙丘 2》100% 排在 1984/2021《沙丘》与《沙丘：预言》前面）
    const relDiff = computeRelevanceScore(b, query) - computeRelevanceScore(a, query);
    if (relDiff !== 0) return relDiff;

    // 2) 单文件直播格式（MP4/MKV）优先于 80G~150G BDMV/ISO 分碟原盘镜像
    const aRaw = isRawDiscName(a.name) ? 1 : 0;
    const bRaw = isRawDiscName(b.name) ? 1 : 0;
    if (aRaw !== bRaw) return aRaw - bRaw;

    // 3) 分辨率 4K (2160p) > 1080p > 720p
    const resDiff = effectiveResolution(b) - effectiveResolution(a);
    if (resDiff !== 0) return resDiff;

    // 4) 中文字幕 / 杜比视界加分
    const aSub = /中文字幕|中字|简繁|双语|杜比视界|dovi/i.test(a.name || "") ? 1 : 0;
    const bSub = /中文字幕|中字|简繁|双语|杜比视界|dovi/i.test(b.name || "") ? 1 : 0;
    if (aSub !== bSub) return bSub - aSub;

    // 5) Prowlarr 做种数
    const aSeed = Number(a.seeders) || 0;
    const bSeed = Number(b.seeders) || 0;
    if (aSeed !== bSeed) return bSeed - aSeed;

    // 6) 合理体积排序
    return parseSizeBytes(b) - parseSizeBytes(a);
  }

  function sortSearchItems(items, query, sortMode = "smart") {
    const sorted = [...items].sort((a, b) => smartSearchOrder(a, b, query));
    if (sortMode === "smart") return sorted;
    if (sortMode === "seeders") {
      return sorted.sort((a, b) => {
        const aSeed = knownCount(a.seeders);
        const bSeed = knownCount(b.seeders);
        if ((aSeed !== null) !== (bSeed !== null)) return aSeed !== null ? -1 : 1;
        if (aSeed !== null && bSeed !== null && aSeed !== bSeed) return bSeed - aSeed;
        return smartSearchOrder(a, b, query);
      });
    }
    if (sortMode === "size_desc" || sortMode === "size_asc") {
      const desc = sortMode === "size_desc";
      return sorted.sort((a, b) => {
        const aSize = parseSizeBytes(a);
        const bSize = parseSizeBytes(b);
        if ((aSize > 0) !== (bSize > 0)) return aSize > 0 ? -1 : 1;
        if (aSize > 0 && bSize > 0 && aSize !== bSize) return desc ? bSize - aSize : aSize - bSize;
        return smartSearchOrder(a, b, query);
      });
    }
    if (sortMode === "newest") {
      return sorted.sort((a, b) => {
        const aTime = publishedTimestamp(a);
        const bTime = publishedTimestamp(b);
        if ((aTime > 0) !== (bTime > 0)) return aTime > 0 ? -1 : 1;
        if (aTime > 0 && bTime > 0 && aTime !== bTime) return bTime - aTime;
        return smartSearchOrder(a, b, query);
      });
    }
    return sorted;
  }

  function extractMagnetHash(magnet) {
    const s = String(magnet || "");
    const mHex = s.match(/xt=urn:btih:([a-fA-F0-9]{40})\b/);
    if (mHex) return mHex[1].toLowerCase();
    const mB32 = s.match(/xt=urn:btih:([a-zA-Z2-7]{32})\b/);
    if (mB32) {
      const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
      let bits = "";
      for (const ch of mB32[1].toUpperCase()) {
        const idx = alphabet.indexOf(ch);
        if (idx < 0) return "";
        bits += idx.toString(2).padStart(5, "0");
      }
      let hex = "";
      for (let i = 0; i + 4 <= 160; i += 4) {
        hex += parseInt(bits.slice(i, i + 4), 2).toString(16);
      }
      return hex;
    }
    return "";
  }

  function formatRes(res) {
    const n = Number(res) || 0;
    if (n >= 2160) return "4K";
    if (n >= 1080) return "1080P";
    if (n >= 720) return "720P";
    return "";
  }

  function formatRelativeTime(ts) {
    if (!ts) return "尚未同步";
    const diff = Math.max(0, Math.floor(Date.now() / 1000 - ts));
    if (diff < 60) return "刚刚同步";
    if (diff < 3600) return `${Math.floor(diff / 60)} 分钟前同步`;
    if (diff < 86400) return `${Math.floor(diff / 3600)} 小时前同步`;
    return `${Math.floor(diff / 86400)} 天前同步`;
  }

  function doubanDisplayName(sub) {
    if (!sub) return "";
    const nick = String(sub.nickname || "").trim();
    return nick || `@${sub.user_id}`;
  }

  function sanitizeUserErrorMessage(err, fallback = "操作失败，请稍后重试") {
    const msg = String(err?.message || err || "").trim();
    if (!msg) return fallback;
    // 拦截浏览器剪贴板、WebKit Load failed 或原生 DOM 抛出的纯英文异常
    if (
      /^[A-Za-z0-9_\s:.,'()/-]+$/.test(msg) &&
      /error|failed|focused|clipboard|network|abort|fetch|offline|lost|cancelled|timeout/i.test(msg)
    ) {
      return fallback;
    }
    return msg;
  }

  async function api(path, options = {}) {
    const init = {
      method: options.method || "GET",
      headers: { Accept: "application/json", "X-Cue-Request": "1" },
    };
    if (options.signal) {
      init.signal = options.signal;
    }
    if (options.body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    const res = await fetch(path, init);
    const text = await res.text();
    let payload = null;
    try {
      payload = text ? JSON.parse(text) : null;
    } catch {
      payload = null;
    }
    if (!res.ok) {
      if ((res.status === 401 || res.status === 403) && payload && payload.auth_required) {
        window.location.reload();
      }
      const msg = (payload && payload.detail) || `请求失败（${res.status}）`;
      const err = new Error(msg);
      err.status = res.status;
      err.isHttpError = true;
      throw err;
    }
    return payload;
  }

  function execCopyFallback(str) {
    const host = dialogEl && dialogEl.open && !state.dialogClosing ? dialogEl : document.body;
    const prevActive = document.activeElement;
    const ta = document.createElement("textarea");
    ta.value = str;
    ta.readOnly = true;
    ta.setAttribute("aria-hidden", "true");
    ta.className = "clipboard-helper";
    host.appendChild(ta);
    try {
      ta.focus({ preventScroll: true });
      ta.select();
      ta.setSelectionRange(0, str.length);
      return Boolean(document.execCommand("copy"));
    } catch {
      return false;
    } finally {
      ta.remove();
      if (prevActive && typeof prevActive.focus === "function" && prevActive.isConnected) {
        try {
          prevActive.focus({ preventScroll: true });
        } catch {
          // 忽略焦点恢复异常
        }
      }
    }
  }

  function isMagnetCopyButton(btn) {
    const act = btn?.dataset?.action || "";
    return act === "copy-magnet" || act === "copy-raw-magnet";
  }

  function rememberOrigButtonLabel(btn, fallbackLabel = "") {
    if (!btn) return fallbackLabel;
    if (btn.dataset.origLabel) return btn.dataset.origLabel;
    const cur = (btn.textContent || "").trim();
    const isTransient =
      btn.classList.contains("is-copied") ||
      btn.classList.contains("is-ready-copy") ||
      cur === "点此复制" ||
      cur === "✓ 已复制" ||
      cur.endsWith("…") ||
      cur.endsWith("...");
    const resolved = !isTransient && cur ? cur : fallbackLabel || "复制";
    btn.dataset.origLabel = resolved;
    return resolved;
  }

  function flashCopiedButton(btn, restoreText = "") {
    if (!btn || !btn.isConnected) return;
    const prevTimer = copyFeedbackTimers.get(btn);
    if (prevTimer) clearTimeout(prevTimer);
    const baseLabel =
      restoreText || rememberOrigButtonLabel(btn, isMagnetCopyButton(btn) ? "复制磁力" : "复制");
    btn.dataset.origLabel = baseLabel;
    btn.classList.remove("is-ready-copy");
    btn.classList.add("is-copied");
    btn.textContent = "✓ 已复制";
    const timer = setTimeout(() => {
      if (btn.isConnected) {
        btn.classList.remove("is-copied");
        btn.textContent = btn.dataset.origLabel || baseLabel;
      }
      copyFeedbackTimers.delete(btn);
    }, 2000);
    copyFeedbackTimers.set(btn, timer);
  }

  function markButtonReadyToCopy(btn, payload = "") {
    if (!btn || !btn.isConnected) return;
    rememberOrigButtonLabel(btn, isMagnetCopyButton(btn) ? "复制磁力" : "复制");
    if (isMagnetCopyButton(btn) && payload && String(payload).startsWith("magnet:?")) {
      btn.dataset.magnet = payload;
    }
    btn.disabled = false;
    btn.classList.remove("is-copied");
    btn.classList.add("is-ready-copy");
    btn.textContent = "点此复制";
  }

  function copySyncNow(text, successMessage, triggerBtn = null) {
    const str = String(text || "");
    if (!str) {
      showToast("没有可复制的内容");
      return false;
    }
    if (triggerBtn) rememberOrigButtonLabel(triggerBtn);
    const retryMsg = isMagnetCopyButton(triggerBtn)
      ? "磁力已就绪，再点一下即可复制"
      : "复制受浏览器限制，请再点一下按钮";
    if (execCopyFallback(str)) {
      if (triggerBtn) flashCopiedButton(triggerBtn);
      if (successMessage) showToast(successMessage);
      return true;
    }
    if (window.isSecureContext && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      navigator.clipboard
        .writeText(str)
        .then(() => {
          if (triggerBtn) flashCopiedButton(triggerBtn);
          if (successMessage) showToast(successMessage);
        })
        .catch(() => {
          if (triggerBtn) {
            markButtonReadyToCopy(triggerBtn, str);
            showToast(retryMsg);
          } else {
            showToast("请再点一下完成复制");
          }
        });
      return true;
    }
    if (triggerBtn) {
      markButtonReadyToCopy(triggerBtn, str);
      showToast(retryMsg);
    } else {
      showToast("复制未成功，请重试");
    }
    return false;
  }

  /* ---------- History 栈管理（支持手机左滑返回与 ‹ 返回列表，绝不误退网页） ---------- */

  function pushOverlayHistory(targetDepth = 1) {
    while (state.overlayDepth < targetDepth) {
      state.overlayDepth += 1;
      try {
        history.pushState({ cueOverlayDepth: state.overlayDepth }, "");
      } catch {
        // 忽略受限环境异常
      }
    }
  }

  function popOverlayHistoryTo(targetDepth = 0) {
    const diff = state.overlayDepth - targetDepth;
    if (diff > 0) {
      // WHATWG: a single history.go(-diff) call fires at most ONE popstate event.
      state.ignoringPopCount += 1;
      state.overlayDepth = targetDepth;
      try {
        history.go(-diff);
      } catch {
        state.ignoringPopCount = Math.max(0, state.ignoringPopCount - 1);
      }
    }
  }

  window.addEventListener("popstate", () => {
    if (state.ignoringPopCount > 0) {
      state.ignoringPopCount -= 1;
      return;
    }
    if (dialogEl.open && !state.dialogClosing) {
      state.overlayDepth = Math.max(0, state.overlayDepth - 1);
      closeDialog({ fromPopstate: true });
      return;
    }
    if (state.drawerMode === "search" && state.returnToSheet) {
      state.overlayDepth = Math.max(1, state.overlayDepth - 1);
      restoreSheetFromSearch({ fromPopstate: true });
      return;
    }
    if (state.drawerMode) {
      state.overlayDepth = 0;
      closeDrawer({ fromPopstate: true });
    }
  });

  function syncOverlayBackdropState() {
    const hasDrawer = Boolean(state.drawerMode);
    const hasDialog = Boolean(dialogEl.open && !state.dialogClosing);
    document.body.classList.toggle("has-overlay", hasDrawer || hasDialog);
    document.body.classList.toggle("has-drawer", hasDrawer);
    document.body.classList.toggle("has-dialog", hasDialog);
  }

  const supportsToastPopover =
    typeof HTMLElement !== "undefined" && typeof HTMLElement.prototype.showPopover === "function";

  function promoteToastToTopLayer() {
    if (!toastEl || toastEl.hidden) return;
    if (supportsToastPopover) {
      try {
        toastEl.hidePopover();
      } catch {
        // 忽略未处于打开态
      }
      try {
        toastEl.showPopover();
      } catch {
        // 忽略受限环境异常
      }
    } else {
      const targetHost = dialogEl && dialogEl.open && !state.dialogClosing ? dialogEl : document.body;
      if (toastEl.parentElement !== targetHost) {
        targetHost.appendChild(toastEl);
      }
    }
  }

  function showToast(message, actionLabel = "", actionFn = null, duration = 3400) {
    if (state.toastTimer) clearTimeout(state.toastTimer);
    toastText.textContent = message;
    announcer.textContent = message;
    if (actionLabel && typeof actionFn === "function") {
      toastAction.textContent = actionLabel;
      toastAction.hidden = false;
      toastAction.onclick = () => {
        hideToast();
        actionFn();
      };
    } else {
      toastAction.hidden = true;
      toastAction.onclick = null;
    }
    toastClose.hidden = duration === 0;
    toastEl.hidden = false;
    promoteToastToTopLayer();
    requestAnimationFrame(() => toastEl.classList.add("show"));
    if (duration > 0) {
      state.toastTimer = setTimeout(hideToast, duration);
    }
  }

  function hideToast() {
    if (state.toastTimer) clearTimeout(state.toastTimer);
    toastEl.classList.remove("show");
    state.toastTimer = setTimeout(() => {
      try {
        toastEl.hidePopover?.();
      } catch {
        // 忽略异常
      }
      toastEl.hidden = true;
      if (!supportsToastPopover && toastEl.parentElement !== document.body) {
        document.body.appendChild(toastEl);
      }
    }, 250);
  }

  toastClose.addEventListener("click", hideToast);

  function computeFingerprint(data) {
    if (!data) return "";
    const drive = data.drive
      ? `${data.drive.id}:${data.drive.kind}:${data.drive.config?.root || ""}:${data.drive.name}`
      : "";
    const douban = data.douban
      ? `${data.douban.id}:${data.douban.user_id}:${data.douban.nickname || ""}:${data.douban.enabled}:${data.douban.last_poll || 0}:${data.douban.message || ""}`
      : "";
    const tasks = (data.tasks || [])
      .map((t) => `${t.id}:${t.status}:${Math.round(t.progress || 0)}:${t.message || ""}`)
      .join("|");
    const wl = (data.watchlist || [])
      .map((w) => `${w.id}:${w.status}:${w.task_id || ""}:${w.best_magnet ? 1 : 0}`)
      .join("|");
    const srcs = (data.sources || []).map((s) => `${s.id}:${s.enabled}`).join(",");
    const playlists = (data.playlists || [])
      .map((p) => `${p.id}:${p.name}:${p.updated}:${(p.items || []).map((item) => item.id).join(",")}`)
      .join("|");
    const remoteFlag = `${Boolean(data.remote_password_enabled)}:${Boolean(data.is_external_request)}:${data.lan_url || ""}`;
    return `${data.mode}|${data.has_source}|${data.setup_done}|${remoteFlag}|${drive}|${douban}|${srcs}|${tasks}|${wl}|${playlists}`;
  }

  /* ---------- 数据源构建（精选 & 我的片单） ---------- */

  function matchLocalPoster(title) {
    const s = String(title || "");
    for (const item of LOCAL_POSTER_MATCHERS) {
      if (item.re.test(s)) return item;
    }
    return null;
  }

  function taskStatusRank(status) {
    if (status === "completed") return 4;
    if (["downloading", "downloaded", "submitted", "submitting", "queued"].includes(status)) return 3;
    if (status === "needs_review") return 2;
    if (status === "failed") return 1;
    return 0;
  }

  function taskMaps() {
    const byId = new Map();
    const byHash = new Map();
    const byCleanTitle = new Map();
    for (const t of state.data?.tasks || []) {
      if (t.status === "cancelled") continue;
      byId.set(t.id, t);
      if (t.info_hash) {
        const prevH = byHash.get(t.info_hash);
        if (!prevH || taskStatusRank(t.status) > taskStatusRank(prevH.status)) {
          byHash.set(t.info_hash, t);
        }
      }
      const k = cleanMovieTitle(t.title).toLowerCase();
      if (k) {
        const prevT = byCleanTitle.get(k);
        if (!prevT || taskStatusRank(t.status) > taskStatusRank(prevT.status)) {
          byCleanTitle.set(k, t);
        }
      }
    }
    return { byId, byHash, byCleanTitle };
  }

  const FEATURED_CATEGORY_STORAGE = "x-cue.featured-category";
  const FEATURED_GROUP_STORAGE = "x-cue.featured-group";
  const CUSTOM_LIST_STORAGE = "x-cue.custom-list";
  const FEATURED_GROUPS_FALLBACK = [
    { id: "movie", name: "电影推荐", source: "simkl", default_category: "movie_trending", target: "movie", theme: "movie" },
    { id: "tv", name: "剧集推荐", source: "simkl", default_category: "tv_trending", target: "tv", theme: "tv" },
    { id: "anime", name: "动画推荐", source: "anilist", default_category: "anime_trending", target: "anime", theme: "anime" },
    { id: "douban", name: "豆瓣推荐", source: "douban", default_category: "douban_nowplaying", target: "", theme: "douban", fixed_count: 6 },
    { id: "douban_annual", name: "2026年度豆瓣电影榜单", lines: ["2026年度", "豆瓣电影榜单"], source: "douban", default_category: "douban_annual_chinese", target: "", theme: "douban-annual", fixed_count: 3 },
    { id: "mikan", name: "Mikan追番", source: "mikan", default_category: "", target: "anime", theme: "mikan", kind: "mikan" },
  ];

  function saveFeaturedCategory(id) {
    try {
      window.localStorage.setItem(FEATURED_CATEGORY_STORAGE, id);
    } catch {
      // 本地存储被禁用时仅在本次会话保留分类选择
    }
  }

  function saveFeaturedGroup(id) {
    try {
      window.localStorage.setItem(FEATURED_GROUP_STORAGE, id);
    } catch {
      // 本地存储被禁用时仅在本次会话保留主标签选择
    }
  }

  function saveCustomListId(id) {
    try {
      if (id) window.localStorage.setItem(CUSTOM_LIST_STORAGE, id);
      else window.localStorage.removeItem(CUSTOM_LIST_STORAGE);
    } catch {
      // 本地存储不可用时只保留本次会话的片单选择
    }
  }

  function customPlaylists() {
    return Array.isArray(state.data?.playlists) ? state.data.playlists : [];
  }

  function activeCustomList() {
    if (!state.customListId) return null;
    return customPlaylists().find((playlist) => playlist.id === state.customListId) || null;
  }

  function syncCustomListSelection() {
    if (state.customListId && !activeCustomList()) {
      state.customListId = "";
      saveCustomListId("");
    }
  }

  function safePlaylistPoster(value) {
    const text = String(value || "");
    return /^\/(?:api|static)\//.test(text) && !text.includes("..") ? text : "";
  }

  function featuredGroups() {
    return Array.isArray(state.featured?.groups) && state.featured.groups.length
      ? state.featured.groups
      : FEATURED_GROUPS_FALLBACK;
  }

  const featuredGroupLoads = new Map();
  const featuredDetailCache = new Map();
  const featuredDetailPending = new Map();

  function featuredRequestGroup() {
    return ["movie", "tv", "anime", "douban", "douban_annual"].includes(state.featuredGroup)
      ? state.featuredGroup
      : "movie";
  }

  async function ensureFeaturedGroupLoaded(groupId) {
    if (!["movie", "tv", "anime", "douban", "douban_annual"].includes(groupId)) return state.featured;
    if ((state.featured?.categories || []).some((category) => category.group === groupId)) return state.featured;
    if (featuredGroupLoads.has(groupId)) return featuredGroupLoads.get(groupId);
    const request = api(`/api/cue/featured?group=${encodeURIComponent(groupId)}`)
      .then((payload) => {
        if (payload && Array.isArray(payload.categories)) mergeFeaturedPayload(payload);
        syncFeaturedCategory();
        return state.featured;
      })
      .finally(() => featuredGroupLoads.delete(groupId));
    featuredGroupLoads.set(groupId, request);
    return request;
  }

  function syncFeaturedGroup() {
    const groups = featuredGroups();
    if (!groups.some((group) => group.id === state.featuredGroup)) {
      state.featuredGroup = groups[0]?.id || "movie";
    }
  }

  function activeFeaturedGroup() {
    syncFeaturedGroup();
    return featuredGroups().find((group) => group.id === state.featuredGroup) || featuredGroups()[0] || null;
  }

  function formatFeaturedAirTime(ts) {
    if (!ts) return "";
    const date = new Date(Number(ts) * 1000);
    if (Number.isNaN(date.getTime())) return "";
    const now = new Date();
    const dayStart = (value) => new Date(value.getFullYear(), value.getMonth(), value.getDate()).getTime();
    const dayDiff = Math.round((dayStart(date) - dayStart(now)) / 86400000);
    const time = `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
    if (dayDiff === 0) return `今天 ${time}`;
    if (dayDiff === 1) return `明天 ${time}`;
    return `${String(date.getMonth() + 1).padStart(2, "0")}/${String(date.getDate()).padStart(2, "0")} ${time}`;
  }

  function featuredCategories() {
    return Array.isArray(state.featured?.categories)
      ? state.featured.categories.filter((category) => category?.id && Array.isArray(category.items) && category.items.length)
      : [];
  }

  function syncFeaturedCategory() {
    syncFeaturedGroup();
    const group = activeFeaturedGroup();
    if (group?.kind === "mikan") {
      state.featuredCategory = "";
      return;
    }
    const categories = featuredCategories();
    const groupCategories = group
      ? categories.filter((category) => (category.group || "") === group.id)
      : categories;
    const ids = groupCategories.map((category) => category.id);
    if (!ids.length) {
      state.featuredCategory = "";
      return;
    }
    if (!ids.includes(state.featuredCategory)) {
      const preferred = group?.default_category;
      state.featuredCategory = ids.includes(preferred) ? preferred : ids[0];
    }
  }

  function activeFeaturedCategory() {
    syncFeaturedCategory();
    return featuredCategories().find((category) => category.id === state.featuredCategory) || null;
  }

  function featuredBaseMeta(raw, isSchedule) {
    if (raw.meta_text) return raw.meta_text;
    if (isSchedule) {
      const episode = raw.episode ? `第${raw.episode}话 · ` : "";
      const airing = formatFeaturedAirTime(raw.airing_at);
      const rating = raw.rating ? ` · ★ ${Number(raw.rating).toFixed(1)}` : "";
      return `${episode}${airing}${rating}`.trim();
    }
    const parts = [];
    if (raw.year) parts.push(String(raw.year));
    if (raw.format_label) parts.push(raw.format_label);
    if (raw.rating) parts.push(`★ ${Number(raw.rating).toFixed(1)}`);
    return parts.join(" · ");
  }

  function buildFeaturedDeck() {
    const isXunleiMode = state.data?.mode === "xunlei";
    const { byCleanTitle } = taskMaps();
    const category = activeFeaturedCategory();
    if (!category) return [];
    const isSchedule = category.kind === "schedule";
    return (category.items || []).map((raw, index) => {
      const title = String(raw.title || raw.search_query || "").trim();
      const original = String(raw.original_title || "").trim();
      const baseMeta = featuredBaseMeta(raw, isSchedule);
      let matchedTask = byCleanTitle.get(cleanMovieTitle(title).toLowerCase()) || null;
      if (!matchedTask && original) {
        matchedTask = byCleanTitle.get(cleanMovieTitle(original).toLowerCase()) || null;
      }
      if (!matchedTask && raw.search_query) {
        matchedTask = byCleanTitle.get(cleanMovieTitle(raw.search_query).toLowerCase()) || null;
      }
      let statusTone = "";
      let metaText = baseMeta;
      if (isXunleiMode && matchedTask?.status === "completed") {
        statusTone = "ok";
        metaText = baseMeta ? `${baseMeta} · 已入库迅雷` : "已入库迅雷";
      } else if (
        isXunleiMode &&
        matchedTask &&
        ["queued", "submitted", "downloading", "downloaded"].includes(matchedTask.status)
      ) {
        statusTone = "blue";
        metaText = baseMeta ? `${baseMeta} · 正在nas下载` : "正在nas下载";
      }
      const boardMeta =
        statusTone === "ok"
          ? `${baseMeta ? `${baseMeta} · ` : ""}已入库迅雷`
          : statusTone === "blue"
            ? `${baseMeta ? `${baseMeta} · ` : ""}正在nas下载`
            : baseMeta;
      const entry = {
        key: `featured-${category.id}-${raw.id ?? raw.key ?? index}`,
        title,
        searchQuery: raw.search_query || raw.english_title || raw.original_title || title,
        year: raw.year || null,
        metaText,
        boardMeta,
        statusTone,
        poster: raw.poster || makeFallbackPoster(title, raw.year),
        paletteKey: raw.paletteKey || "",
        rank: Number(raw.rank) || index + 1,
        kindLabel: raw.format_label || (category.group === "anime" ? "动画" : category.group === "tv" ? "剧集" : "电影"),
        rating: raw.rating || null,
        originalTitle: original,
        overview: raw.overview || "",
        overviewLang: raw.overview_lang || "en",
        localized: Boolean(raw.localized),
        localizationSources: Array.isArray(raw.localization_sources) ? raw.localization_sources : [],
        genreLabels: Array.isArray(raw.genre_labels) ? raw.genre_labels.filter(Boolean) : [],
        statusLabel: raw.status_label || "",
        episodesTotal: Number(raw.episodes_total) || 0,
        durationMinutes: Number(raw.duration_minutes) || 0,
        studio: raw.studio || "",
        country: raw.country || "",
        votes: Number(raw.votes) || 0,
        popularity: Number(raw.popularity) || 0,
        favourites: Number(raw.favourites) || 0,
        directors: Array.isArray(raw.directors) ? raw.directors.filter(Boolean) : [],
        actors: Array.isArray(raw.actors) ? raw.actors.filter(Boolean) : [],
        doubanRating: raw.douban_rating || "",
        doubanUrl: raw.douban_url || "",
        tmdbRating: raw.tmdb_rating || null,
        tmdbVotes: Number(raw.tmdb_votes) || 0,
        tmdbUrl: raw.tmdb_url || "",
        sourceSiteUrl: raw.site_url || "",
        sourceMaterialLabel: raw.source_material_label || "",
        source: raw.source || category.source || "",
        group: category.group || "",
        format: raw.format || (category.group === "movie" ? "movie" : category.group === "tv" ? "tv" : ""),
        banner: raw.banner || "",
        isSchedule,
        anticipated: category.id === "movie_anticipated",
        episode: raw.episode || 0,
        airingAt: raw.airing_at || 0,
      };
      const cachedDetail = featuredDetailCache.get(entry.key);
      if (cachedDetail) applyFeaturedDetail(entry, cachedDetail);
      return entry;
    });
  }

  function applyFeaturedDetail(item, payload) {
    if (!item || !payload || typeof payload !== "object") return;
    if (payload.year && !item.year) item.year = payload.year;
    if (payload.tmdb_rating) item.tmdbRating = payload.tmdb_rating;
    if (payload.tmdb_votes) item.tmdbVotes = payload.tmdb_votes;
    if (Array.isArray(payload.directors) && payload.directors.length) item.directors = payload.directors;
    if (Array.isArray(payload.actors) && payload.actors.length) item.actors = payload.actors;
    if (Array.isArray(payload.genres) && payload.genres.length) item.genreLabels = payload.genres;
    if (payload.region && !item.country) item.country = payload.region;
    if (payload.duration_minutes && !item.durationMinutes) item.durationMinutes = payload.duration_minutes;
    if (payload.episodes_total && !item.episodesTotal) item.episodesTotal = payload.episodes_total;
    if (payload.overview && !item.overview) item.overview = payload.overview;
    if (payload.tmdb_url) item.tmdbUrl = payload.tmdb_url;
  }

  function featuredFactsHtml(item) {
    if (!item) return "";
    const primary = [];
    const pushPrimary = (value) => {
      const text = String(value ?? "").trim();
      if (text) primary.push(`<span>${esc(text)}</span>`);
    };
    if (item.year) pushPrimary(item.year);
    if (item.genreLabels?.length) pushPrimary(item.genreLabels.slice(0, 2).join(" / "));
    if (item.tmdbRating) {
      const votes = item.tmdbVotes ? `<small>${Number(item.tmdbVotes).toLocaleString("zh-CN")} 人评分</small>` : "";
      primary.push(
        `<span class="featured-fact-rating"><em>TMDB</em><b>★ ${Number(item.tmdbRating).toFixed(1)}</b>${votes}</span>`
      );
    }
    if (!primary.length) {
      if (item.formatLabel) pushPrimary(item.formatLabel);
      if (item.statusLabel && item.formatLabel !== "电影") pushPrimary(item.statusLabel);
      if (item.studio) pushPrimary(item.studio);
    }
    const isAnime = item.group === "anime" || item.kindLabel === "动画" || item.format === "anime";
    if (!isAnime) {
      if (item.directors?.length) {
        primary.push(`<span><em>导演</em>${esc(item.directors.slice(0, 2).join(" / "))}</span>`);
      }
      if (item.actors?.length) {
        primary.push(
          `<span class="featured-fact-cast"><em>主演</em>${esc(item.actors.slice(0, 2).join(" / "))}</span>`
        );
      }
    }
    return `<span class="featured-facts-line featured-facts-primary">${primary.join("")}</span>`;
  }

  function featuredDetailFacts(item) {
    const rows = [];
    const add = (label, value) => {
      const text = String(value ?? "").trim();
      if (text) rows.push([label, text]);
    };
    add("年份", item.year);
    add("形式", item.formatLabel);
    if (item.statusLabel && item.formatLabel !== "电影") add("状态", item.statusLabel);
    if (item.episodesTotal) add("集数", `${item.episodesTotal} 集`);
    if (item.durationMinutes) add(item.formatLabel === "电影" ? "片长" : "单集时长", `${item.durationMinutes} 分钟`);
    if (item.rating) add("评分", `${Number(item.rating).toFixed(1)} / 10`);
    add("豆瓣评分", item.doubanRating);
    if (item.tmdbRating) add("TMDB 评分", `${Number(item.tmdbRating).toFixed(1)} / 10`);
    if (item.tmdbVotes) add("TMDB 评分数", item.tmdbVotes.toLocaleString("zh-CN"));
    if (item.votes) add("评分人数", item.votes.toLocaleString("zh-CN"));
    if (item.popularity) add("AniList 人气", item.popularity.toLocaleString("zh-CN"));
    if (item.favourites) add("AniList 收藏", item.favourites.toLocaleString("zh-CN"));
    add("制作 / 播出", item.studio);
    add("地区", item.country);
    if (item.genreLabels?.length) add("题材", item.genreLabels.join(" / "));
    add("原作", item.sourceMaterialLabel);
    if (item.directors?.length) add("导演", item.directors.join(" / "));
    if (item.actors?.length) add("主演", item.actors.slice(0, 6).join(" / "));
    return rows;
  }

  function featuredDetailHtml(item) {
    const sourceName =
      item.source === "anilist"
        ? "AniList"
        : item.source === "simkl"
          ? "Simkl"
          : item.source === "douban"
            ? "豆瓣"
            : "榜单";
    const safeUrl = (value) => (/^https:\/\//i.test(String(value || "")) ? String(value) : "");
    const sourceUrl = safeUrl(item.sourceSiteUrl);
    const doubanUrl = safeUrl(item.doubanUrl);
    const tmdbUrl = safeUrl(item.tmdbUrl);
    const overview = String(item.overview || "").trim() || "暂无简介。";
    const original = String(item.originalTitle || "").trim();
    const chips = [];
    if (item.year) chips.push(String(item.year));
    if (item.formatLabel) chips.push(item.formatLabel);
    if (item.rating) chips.push(`★ ${Number(item.rating).toFixed(1)}`);
    if (item.doubanRating) chips.push(`豆瓣 ${item.doubanRating}`);
    if (item.statusTone === "ok") chips.push("已入库迅雷");
    else if (item.statusTone === "blue") chips.push("正在入库迅雷");
    const summaryParts = [];
    const summaryPrimary = [];
    const summaryCredits = [];
    if (item.year) summaryPrimary.push(`<span class="fd-summary-item fd-summary-year">${esc(item.year)}</span>`);
    if (item.genreLabels?.length) summaryPrimary.push(`<span class="fd-summary-item fd-summary-genre">${esc(item.genreLabels.join(" / "))}</span>`);
    if (item.tmdbRating) {
      const votes = item.tmdbVotes ? `<small>${Number(item.tmdbVotes).toLocaleString("zh-CN")} 人评分</small>` : "";
      summaryPrimary.push(`<span class="fd-summary-item fd-summary-rating"><em>TMDB</em><b>★ ${Number(item.tmdbRating).toFixed(1)}</b>${votes}</span>`);
    }
    if (item.durationMinutes) summaryPrimary.push(`<span class="fd-summary-item fd-summary-duration">${esc(item.durationMinutes)} 分钟${item.group === "movie" ? "" : "/集"}</span>`);
    const detailIsAnime = item.group === "anime" || item.kindLabel === "动画" || item.format === "anime";
    if (!detailIsAnime) {
      if (item.directors?.length) summaryCredits.push(`<span class="fd-summary-item"><em>导演</em>${esc(item.directors.slice(0, 3).join(" / "))}</span>`);
      if (item.actors?.length) summaryCredits.push(`<span class="fd-summary-item fd-summary-cast"><em>主演</em>${esc(item.actors.slice(0, 5).join(" / "))}</span>`);
    }
    if (summaryPrimary.length) summaryParts.push(`<div class="fd-summary-row">${summaryPrimary.join("")}</div>`);
    if (summaryCredits.length) summaryParts.push(`<div class="fd-summary-row fd-summary-credits">${summaryCredits.join("")}</div>`);
    const localizerNames = (item.localizationSources || []).map((source) =>
      source === "douban" ? "豆瓣" : source === "mikan" ? "Mikan" : source === "tmdb" ? "TMDB" : source
    );
    let localNote = `榜单排名与海报来自 ${sourceName}。`;
    if (item.overviewLang === "zh") {
      localNote = `中文标题与简介来自 ${[...new Set(localizerNames)].join(" / ") || "公开资料"}；${localNote}`;
    } else if (item.localized) {
      localNote = `中文标题来自 ${[...new Set(localizerNames)].join(" / ") || "公开资料"}；暂无中文简介，${localNote}`;
    } else {
      localNote = `暂无中文资料，当前显示 ${sourceName} 原文；${localNote}`;
    }
    return `
      <div class="featured-detail-hero">
        ${
          item.poster
            ? `<img class="featured-detail-poster" src="${esc(item.poster)}" alt="" loading="lazy" />`
            : ""
        }
        <div class="featured-detail-copy">
          <div class="featured-detail-kicker">${esc(sourceName)} · 第 ${Number(item.rank) || 1} 名</div>
          <h2 class="featured-detail-title" id="featured-detail-title">${esc(item.title)}</h2>
          ${
            original && original.toLowerCase() !== String(item.title || "").toLowerCase()
              ? `<p class="featured-detail-original">原名：${esc(original)}</p>`
              : ""
          }
          <div class="featured-detail-chips">${chips.map((chip) => `<span class="featured-detail-chip">${esc(chip)}</span>`).join("")}</div>
          <div class="featured-detail-actions">
            <button
              type="button"
              class="ghost btn-sm"
              data-action="playlist-pick"
              data-title="${esc(item.title)}"
              data-year="${esc(item.year || "")}"
              data-poster="${esc(safePlaylistPoster(item.poster))}"
              data-query="${esc(item.searchQuery || item.title)}"
              data-anticipated="${item.anticipated ? "1" : "0"}"
            >${item.anticipated ? "＋ 加入片单并自动盯片" : "＋ 加入片单"}</button>
          </div>
          ${
            sourceUrl || doubanUrl || tmdbUrl
              ? `<div class="featured-detail-links">${
                  sourceUrl
                    ? `<a href="${esc(sourceUrl)}" target="_blank" rel="noopener noreferrer">${esc(sourceName)} 条目 ↗</a>`
                    : ""
                }${
                  doubanUrl
                    ? `<a href="${esc(doubanUrl)}" target="_blank" rel="noopener noreferrer">豆瓣条目 ↗</a>`
                    : ""
                }${
                  tmdbUrl
                    ? `<a href="${esc(tmdbUrl)}" target="_blank" rel="noopener noreferrer">TMDB 条目 ↗</a>`
                    : ""
                }</div>`
              : ""
          }
        </div>
      </div>
      ${summaryParts.length ? `<div class="featured-detail-summary">${summaryParts.join("")}</div>` : ""}
      <section class="featured-detail-synopsis">
        <h3>剧情简介</h3>
        <p>${esc(overview)}</p>
        <small>${esc(localNote)}</small>
      </section>`;
  }

  function currentFeaturedCenterItem() {
    if (activeDeckKey() !== "featured") return null;
    const items = currentDeckItems();
    if (!items.length) return null;
    let index = Number(state.phys.activeCenterIdx);
    if (!Number.isInteger(index) || index < 0) index = Math.round(state.phys.pos);
    return items[wrapIndex(index, items.length)] || null;
  }

  function openFeaturedDetail() {
    const item = currentFeaturedCenterItem();
    if (!item || !featuredDialog || !featuredDialogBody) return;
    featuredDialogBody.innerHTML = featuredDetailHtml(item);
    if (!featuredDialog.open) featuredDialog.showModal();
    featuredDialogBody.scrollTop = 0;
    const seq = ++state.featuredDetailSeq;
    if (state.data?.tmdb?.configured && ["simkl", "anilist", "douban"].includes(item.source)) {
      enrichFeaturedDetail(item, seq).catch(() => {});
    }
  }

  function closeFeaturedDetail() {
    state.featuredDetailSeq += 1;
    if (featuredDialog?.open) featuredDialog.close();
  }

  async function fetchFeaturedDetailPayload(item) {
    if (featuredDetailCache.has(item.key)) return featuredDetailCache.get(item.key);
    if (featuredDetailPending.has(item.key)) return featuredDetailPending.get(item.key);
    const request = api("/api/cue/featured/detail", {
      method: "POST",
      body: {
        title: item.title || "",
        original_title: item.originalTitle || "",
        english_title: item.originalTitle || "",
        native_title: "",
        year: item.year || null,
        source: item.source || "",
        format: item.format || "",
        search_titles: [item.title, item.originalTitle, item.searchQuery].filter(Boolean),
      },
    })
      .then((payload) => {
        const value = payload && typeof payload === "object" ? payload : {};
        featuredDetailCache.set(item.key, value);
        return value;
      })
      .finally(() => featuredDetailPending.delete(item.key));
    featuredDetailPending.set(item.key, request);
    return request;
  }

  async function enrichFeaturedDetail(item, seq) {
    const payload = await fetchFeaturedDetailPayload(item);
    if (!payload || !Object.keys(payload).length) return;
    if (seq !== state.featuredDetailSeq || !featuredDialog?.open) return;
    applyFeaturedDetail(item, payload);
    featuredDialogBody.innerHTML = featuredDetailHtml(item);
  }

  function scheduleFeaturedDetailFetch(item) {
    if (!item || !state.data?.tmdb?.configured || !["simkl", "anilist", "douban"].includes(item.source)) return;
    if (featuredDetailCache.has(item.key) || featuredDetailPending.has(item.key)) return;
    if (item.tmdbRating && item.directors?.length && item.actors?.length) return;
    fetchFeaturedDetailPayload(item)
      .then((payload) => {
        if (!payload || !Object.keys(payload).length) return;
        applyFeaturedDetail(item, payload);
        // The stage rebuilds entry objects on every frame, so update the visible line directly.
        // Do not depend on the later surface refresh surviving unrelated UI work.
        if (currentFeaturedCenterItem()?.key === item.key) {
          const factsEl = $("#featured-facts");
          if (factsEl) factsEl.innerHTML = featuredFactsHtml(item);
          const synopsisEl = $("#featured-synopsis");
          if (synopsisEl && item.overview) synopsisEl.textContent = String(item.overview).trim();
        }
        if (featuredDialog?.open && currentFeaturedCenterItem()?.key === item.key) {
          featuredDialogBody.innerHTML = featuredDetailHtml(item);
        }
        refreshLiveSurfaces();
      })
      .catch(() => {});
  }

  function playlistPickerItems() {
    if (Array.isArray(state.playlistPickerItems) && state.playlistPickerItems.length) {
      return state.playlistPickerItems;
    }
    return state.playlistPickerItem ? [state.playlistPickerItem] : [];
  }

  function renderPlaylistDialog() {
    if (!playlistDialog || !playlistDialogBody) return;
    const titleEl = $("#playlist-dialog-title", playlistDialog);
    const mode = state.playlistDialogMode || "manage";
    const pickerItems = playlistPickerItems();
    const batchPicker = mode === "picker" && pickerItems.length > 1;
    const item = pickerItems[0] || null;
    if (titleEl) {
      titleEl.textContent =
        mode === "picker"
          ? batchPicker
            ? `批量加入片单（${pickerItems.length} 部）`
            : item?.monitorDefault
            ? "自动盯片"
            : "加入片单"
          : "管理我的片单";
    }
    const lists = customPlaylists();
    if (mode === "picker") {
      if (!item) {
        playlistDialogBody.innerHTML = `<div class="empty-row">请选择要保存的影片。</div>`;
        return;
      }
      const rows = lists
        .map(
          (list, index) => `
            <li class="row-item">
              <div class="row-main">
                <div class="row-title">${esc(list.name)}</div>
                <div class="row-sub"><span class="badge">${(list.items || []).length} 部</span></div>
              </div>
              <div class="row-actions">
                <button type="button" class="primary btn-sm" data-action="playlist-add" data-list-index="${index}">加入</button>
              </div>
            </li>`
        )
        .join("");
      playlistDialogBody.innerHTML = `
        <div class="playlist-picker-target">
          <span class="playlist-picker-eyebrow">${batchPicker ? `已选择 ${pickerItems.length} 部影片` : "要加入片单的影片"}</span>
          ${
            batchPicker
              ? `<strong>${pickerItems
                  .slice(0, 4)
                  .map((entry) => esc(entry.title))
                  .join("、")}${pickerItems.length > 4 ? ` 等 ${pickerItems.length} 部` : ""}</strong>`
              : `<strong>${esc(item.title)}${item.year ? `<span class="num">${esc(item.year)}</span>` : ""}</strong>`
          }
        </div>
        ${
          lists.length
            ? `<ul class="row-list playlist-pick-list">${rows}</ul>`
            : `<div class="empty-row">还没有自建片单，先在下面新建一个。</div>`
        }
        <div class="playlist-monitor-options">
          <label class="playlist-monitor-option">
            <input id="playlist-monitor-check" type="checkbox" ${item.anticipated || item.monitorDefault ? "checked" : ""} />
            <span>加入后自动盯片<small>后台每 6 小时检查一次，发现片源会在片单中标记${batchPicker ? "；所选影片都会应用此设置" : ""}</small></span>
          </label>
          <label class="playlist-monitor-option">
            <input id="playlist-auto-download" type="checkbox" />
            <span>找到后自动下载<small>需要当前使用迅雷模式并已连接下载器；默认关闭</small></span>
          </label>
        </div>
        <form id="playlist-create-form" class="playlist-create-form">
          <label class="playlist-create-label" for="playlist-new-name">新建片单并加入</label>
          <div class="input-row">
            <input id="playlist-new-name" class="input" type="text" maxlength="40" placeholder="例如：周末必看" autocomplete="off" />
            <button type="submit" class="primary btn-sm">新建并加入</button>
          </div>
        </form>
        <div class="playlist-dialog-foot">
          <button type="button" class="text-link" data-action="open-playlist-manager">管理已有片单 ›</button>
        </div>`;
      return;
    }
    const manageCards = lists
      .map((list) => {
        const entries = (list.items || [])
          .map((entry, entryIndex) => {
            const statusText =
              entry.status === "queued"
                ? "已提交下载"
                : entry.status === "ready"
                  ? `已发现${formatRes(entry.best_resolution) ? ` ${formatRes(entry.best_resolution)}` : ""}`
                  : entry.monitor
                    ? "盯片中"
                    : "";
            const statusClass = entry.status === "ready" ? "ok" : entry.status === "queued" ? "blue" : "";
            return `
              <span class="playlist-manage-item">
                <span class="playlist-item-title">${esc(entry.title)}${entry.year ? `<span class="num">${esc(entry.year)}</span>` : ""}</span>
                ${statusText ? `<span class="badge ${statusClass}">${esc(statusText)}</span>` : ""}
                <button
                  type="button"
                  class="playlist-order-btn"
                  data-action="playlist-item-up"
                  data-list-id="${esc(list.id)}"
                  data-item-id="${esc(entry.id)}"
                  aria-label="上移 ${esc(entry.title)}"
                  title="上移"
                  ${entryIndex === 0 ? "disabled" : ""}
                >↑</button>
                <button
                  type="button"
                  class="playlist-order-btn"
                  data-action="playlist-item-down"
                  data-list-id="${esc(list.id)}"
                  data-item-id="${esc(entry.id)}"
                  aria-label="下移 ${esc(entry.title)}"
                  title="下移"
                  ${entryIndex === (list.items || []).length - 1 ? "disabled" : ""}
                >↓</button>
                <button
                  type="button"
                  class="playlist-monitor-toggle ${entry.monitor ? "is-active" : ""}"
                  data-action="playlist-monitor"
                  data-list-id="${esc(list.id)}"
                  data-item-id="${esc(entry.id)}"
                  data-next="${entry.monitor ? "0" : "1"}"
                >${entry.monitor ? "停止盯片" : "开始盯片"}</button>
                ${
                  entry.monitor
                    ? `<button
                        type="button"
                        class="playlist-monitor-toggle ${entry.auto_download ? "is-active" : ""}"
                        data-action="playlist-auto"
                        data-list-id="${esc(list.id)}"
                        data-item-id="${esc(entry.id)}"
                        data-next="${entry.auto_download ? "0" : "1"}"
                      >${entry.auto_download ? "关闭自动下载" : "自动下载"}</button>`
                    : ""
                }
                <button
                  type="button"
                  class="playlist-item-remove"
                  data-action="playlist-remove-item"
                  data-list-id="${esc(list.id)}"
                  data-item-id="${esc(entry.id)}"
                  aria-label="从片单移除 ${esc(entry.title)}"
                  title="移除"
                >×</button>
              </span>`;
          })
          .join("");
        return `
          <section class="playlist-manage-card">
            <div class="playlist-manage-head">
              <input
                class="input playlist-name-input"
                type="text"
                maxlength="40"
                value="${esc(list.name)}"
                data-playlist-name="${esc(list.id)}"
                aria-label="片单名称"
              />
              <div class="playlist-manage-actions">
                <button type="button" class="ghost btn-sm" data-action="playlist-rename" data-list-id="${esc(list.id)}">重命名</button>
                <button type="button" class="ghost btn-sm" data-action="select-playlist" data-list-id="${esc(list.id)}">查看</button>
                <button type="button" class="text-link danger" data-action="playlist-delete" data-list-id="${esc(list.id)}">删除</button>
              </div>
            </div>
            <div class="playlist-manage-items">${entries || `<span class="playlist-manage-empty">暂无影片</span>`}</div>
          </section>`;
      })
      .join("");
    playlistDialogBody.innerHTML = `
      <p class="playlist-manage-note">自建片单只保存在本机。一部影片可以同时加入多个片单，删除片单不会影响豆瓣或迅雷中的内容。</p>
      <div class="playlist-transfer-row">
        <button type="button" class="ghost btn-sm" data-action="playlist-export">导出全部片单</button>
        <label class="ghost btn-sm" for="playlist-import-file">导入 JSON</label>
        <input id="playlist-import-file" type="file" accept=".json,application/json" hidden />
        <span class="help">导出包含片单和影片匹配规则，不包含任何账号令牌。</span>
      </div>
      <form id="playlist-create-form" class="playlist-create-form">
        <label class="playlist-create-label" for="playlist-new-name">新建片单</label>
        <div class="input-row">
          <input id="playlist-new-name" class="input" type="text" maxlength="40" placeholder="例如：周末必看" autocomplete="off" />
          <button type="submit" class="primary btn-sm">新建片单</button>
        </div>
      </form>
      <div class="playlist-manage-list">
        ${manageCards || `<div class="empty-row">还没有自建片单，先在上面新建一个。</div>`}
      </div>`;
  }

  function openPlaylistDialog({ mode = "manage", item = null, items = null, focusCreate = false } = {}) {
    if (!playlistDialog) return;
    if (state.data?.demo_mode) {
      showToast("演示模式不支持自建片单，部署到本机后即可使用");
      return;
    }
    state.playlistDialogMode = mode;
    state.playlistPickerItem = item;
    state.playlistPickerItems = Array.isArray(items) ? items : [];
    renderPlaylistDialog();
    if (!playlistDialog.open) playlistDialog.showModal();
    if (focusCreate) {
      window.setTimeout(() => $("#playlist-new-name", playlistDialog)?.focus(), 50);
    }
  }

  function openSearchMonitorPicker() {
    const query = String(state.query || "").trim();
    if (!query) {
      showToast("请先搜索影片");
      return;
    }
    openPlaylistDialog({
      mode: "picker",
      item: {
        title: query,
        year: null,
        poster: "",
        query,
        anticipated: false,
        monitorDefault: true,
      },
    });
  }

  function closePlaylistDialog() {
    if (playlistDialog?.open) playlistDialog.close();
    state.playlistDialogMode = "";
    state.playlistPickerItem = null;
    state.playlistPickerItems = [];
  }

  function rerenderAfterPlaylistChange() {
    if (state.view === "home" && activeDeckKey() === "mine") {
      renderHomeView({ animate: false, choreo: "done" });
    } else {
      refreshLiveSurfaces();
    }
  }

  function selectCustomPlaylist(nextId) {
    const id = String(nextId || "");
    if (id && !customPlaylists().some((playlist) => playlist.id === id)) {
      showToast("片单不存在，可能已在其他页面删除");
      return;
    }
    if (state.deck === "mine" && state.customListId === id && $("#cf-track")) {
      closePlaylistDialog();
      return;
    }
    const currentItems = currentDeckItems();
    if (currentItems.length > 0) {
      const key = activeDeckPositionKey();
      const round = Math.round(state.phys.pos);
      state.savedPosByDeck[key] =
        currentItems.length >= 8
          ? wrapIndex(round, currentItems.length)
          : clamp(round, 0, currentItems.length - 1);
    }
    state.customListId = id;
    saveCustomListId(id);
    state.deck = "mine";
    closePlaylistDialog();
    closeFeaturedDetail();
    if (state.drawerMode) closeDrawer();
    if (state.view === "home") {
      renderHomeView({ animate: true, choreo: "switch" });
    }
  }

  async function addPlaylistPickerItem(listId, btn) {
    const items = playlistPickerItems();
    if (!items.length || !listId) return;
    const autoDownload = Boolean($("#playlist-auto-download")?.checked);
    const monitor = Boolean($("#playlist-monitor-check")?.checked || autoDownload);
    const oldText = btn?.textContent || "加入";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "加入中…";
    }
    try {
      let added = 0;
      let failed = 0;
      for (const item of items) {
        try {
          await api(`/api/playlists/${encodeURIComponent(listId)}/items`, {
            method: "POST",
            body: {
              title: item.title,
              year: item.year || null,
              poster: item.poster || "",
              query: item.query || item.title,
              monitor,
              auto_download: autoDownload,
            },
          });
          added += 1;
        } catch (err) {
          failed += 1;
          if (items.length === 1) throw err;
        }
      }
      await loadState({ silent: true });
      const target = customPlaylists().find((playlist) => playlist.id === listId);
      closePlaylistDialog();
      rerenderAfterPlaylistChange();
      showToast(
        failed
          ? `已加入「${target?.name || "片单"}」${added} 部，${failed} 部未加入（可能已存在）`
          : `已加入「${target?.name || "片单"}」${items.length > 1 ? `（${added} 部）` : ""}`
      );
    } catch (err) {
      showToast(sanitizeUserErrorMessage(err, "加入片单失败"));
    } finally {
      if (btn?.isConnected) {
        btn.disabled = false;
        btn.textContent = oldText;
      }
    }
  }

  async function submitPlaylistCreate(btn) {
    const form = btn?.closest("form");
    const input = form ? $("#playlist-new-name", form) : null;
    const name = (input?.value || "").trim();
    if (!name) {
      showToast("请输入片单名称");
      input?.focus();
      return;
    }
    const mode = state.playlistDialogMode;
    const items = playlistPickerItems();
    const autoDownload = mode === "picker" && Boolean($("#playlist-auto-download")?.checked);
    const monitor = mode === "picker" && Boolean($("#playlist-monitor-check")?.checked || autoDownload);
    const oldText = btn.textContent;
    btn.disabled = true;
    btn.textContent = mode === "picker" ? "创建并加入中…" : "创建中…";
    try {
      const created = await api("/api/playlists", { method: "POST", body: { name } });
      let added = 0;
      let failed = 0;
      if (mode === "picker") {
        for (const item of items) {
          try {
            await api(`/api/playlists/${encodeURIComponent(created.id)}/items`, {
              method: "POST",
              body: {
                title: item.title,
                year: item.year || null,
                poster: item.poster || "",
                query: item.query || item.title,
                monitor,
                auto_download: autoDownload,
              },
            });
            added += 1;
          } catch {
            failed += 1;
          }
        }
      }
      await loadState({ silent: true });
      if (mode === "picker") {
        closePlaylistDialog();
        rerenderAfterPlaylistChange();
        showToast(
          failed
            ? `已创建「${created.name}」，加入 ${added} 部，${failed} 部未加入`
            : `已加入新建片单「${created.name}」${added > 1 ? `（${added} 部）` : ""}`
        );
      } else {
        renderPlaylistDialog();
        rerenderAfterPlaylistChange();
        showToast(`已创建片单「${created.name}」`);
      }
    } catch (err) {
      showToast(sanitizeUserErrorMessage(err, "创建片单失败"));
    } finally {
      if (btn.isConnected) {
        btn.disabled = false;
        btn.textContent = oldText;
      }
    }
  }

  async function renameCustomPlaylist(listId, btn) {
    const input = btn?.closest(".playlist-manage-head")?.querySelector("[data-playlist-name]");
    const name = (input?.value || "").trim();
    if (!name) {
      showToast("请输入片单名称");
      input?.focus();
      return;
    }
    btn.disabled = true;
    try {
      await api(`/api/playlists/${encodeURIComponent(listId)}`, { method: "POST", body: { name } });
      await loadState({ silent: true });
      renderPlaylistDialog();
      rerenderAfterPlaylistChange();
      showToast("片单已重命名");
    } catch (err) {
      showToast(sanitizeUserErrorMessage(err, "重命名失败"));
    } finally {
      if (btn.isConnected) btn.disabled = false;
    }
  }

  async function deleteCustomPlaylist(listId, btn) {
    const target = customPlaylists().find((playlist) => playlist.id === listId);
    if (!target) return;
    const confirmed = window.confirm(
      `删除片单「${target.name}」及其中保存的 ${(target.items || []).length} 部影片？不会影响豆瓣或迅雷中的内容。`
    );
    if (!confirmed) return;
    btn.disabled = true;
    try {
      await api(`/api/playlists/${encodeURIComponent(listId)}`, { method: "DELETE" });
      await loadState({ silent: true });
      renderPlaylistDialog();
      rerenderAfterPlaylistChange();
      showToast("片单已删除");
    } catch (err) {
      showToast(sanitizeUserErrorMessage(err, "删除片单失败"));
      if (btn.isConnected) btn.disabled = false;
    }
  }

  async function removeCustomPlaylistItem(listId, itemId, btn) {
    btn.disabled = true;
    try {
      await api(
        `/api/playlists/${encodeURIComponent(listId)}/items/${encodeURIComponent(itemId)}`,
        { method: "DELETE" }
      );
      await loadState({ silent: true });
      renderPlaylistDialog();
      rerenderAfterPlaylistChange();
      showToast("已从片单移除");
    } catch (err) {
      showToast(sanitizeUserErrorMessage(err, "移除失败"));
      if (btn.isConnected) btn.disabled = false;
    }
  }

  async function setCustomPlaylistMonitor(listId, itemId, body, btn) {
    btn.disabled = true;
    try {
      await api(
        `/api/playlists/${encodeURIComponent(listId)}/items/${encodeURIComponent(itemId)}/monitor`,
        { method: "POST", body }
      );
      await loadState({ silent: true });
      renderPlaylistDialog();
      rerenderAfterPlaylistChange();
      showToast(body.monitor === false ? "已停止盯片" : "自动盯片设置已更新");
    } catch (err) {
      showToast(sanitizeUserErrorMessage(err, "更新盯片设置失败"));
      if (btn.isConnected) btn.disabled = false;
    }
  }

  async function moveCustomPlaylistItem(listId, itemId, direction, btn) {
    const list = customPlaylists().find((item) => item.id === listId);
    if (!list) return;
    const ids = (list.items || []).map((item) => item.id);
    const index = ids.indexOf(itemId);
    const nextIndex = index + direction;
    if (index < 0 || nextIndex < 0 || nextIndex >= ids.length) return;
    [ids[index], ids[nextIndex]] = [ids[nextIndex], ids[index]];
    if (btn) btn.disabled = true;
    try {
      await api(`/api/playlists/${encodeURIComponent(listId)}/order`, {
        method: "POST",
        body: { item_ids: ids },
      });
      await loadState({ silent: true });
      renderPlaylistDialog();
      rerenderAfterPlaylistChange();
      showToast("片单顺序已更新");
    } catch (err) {
      showToast(sanitizeUserErrorMessage(err, "调整片单顺序失败"));
      if (btn?.isConnected) btn.disabled = false;
    }
  }

  function exportCustomPlaylistsJson() {
    const playlists = customPlaylists().map((list) => ({
      name: list.name,
      items: (list.items || []).map((item) => ({
        title: item.title,
        year: item.year || null,
        poster: item.poster || "",
        query: item.query || item.title,
        monitor: Boolean(item.monitor),
        auto_download: Boolean(item.auto_download),
      })),
    }));
    const payload = {
      version: 1,
      exported_at: new Date().toISOString(),
      playlists,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    const stamp = new Date().toISOString().slice(0, 10).replace(/-/g, "");
    link.href = url;
    link.download = `x-cue-playlists-${stamp}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast(`已导出 ${playlists.length} 个片单`);
  }

  async function importCustomPlaylistsFile(file) {
    if (!file) return;
    let data;
    try {
      data = JSON.parse(await file.text());
    } catch {
      showToast("导入文件不是有效的 JSON");
      return;
    }
    const source = Array.isArray(data) ? data : Array.isArray(data?.playlists) ? data.playlists : [];
    if (!source.length) {
      showToast("导入文件中没有片单");
      return;
    }
    const listMap = new Map(
      customPlaylists().map((list) => [String(list.name || "").toLocaleLowerCase(), list])
    );
    let created = 0;
    let added = 0;
    let skipped = 0;
    for (const entry of source.slice(0, 50)) {
      const name = String(entry?.name || "").trim().slice(0, 40);
      if (!name) continue;
      const key = name.toLocaleLowerCase();
      let target = listMap.get(key);
      if (!target) {
        try {
          target = await api("/api/playlists", { method: "POST", body: { name } });
          listMap.set(key, target);
          created += 1;
        } catch {
          skipped += 1;
          continue;
        }
      }
      for (const item of (Array.isArray(entry?.items) ? entry.items : []).slice(0, 500)) {
        const title = String(item?.title || "").trim().slice(0, 200);
        if (!title) continue;
        try {
          await api(`/api/playlists/${encodeURIComponent(target.id)}/items`, {
            method: "POST",
            body: {
              title,
              year: item?.year || null,
              poster: String(item?.poster || "").slice(0, 512),
              query: String(item?.query || title).slice(0, 200),
              monitor: Boolean(item?.monitor),
              auto_download: Boolean(item?.auto_download),
            },
          });
          added += 1;
        } catch {
          skipped += 1;
        }
      }
    }
    await loadState({ silent: true });
    renderPlaylistDialog();
    rerenderAfterPlaylistChange();
    showToast(`导入完成：新建 ${created} 个片单，加入 ${added} 部${skipped ? `，跳过 ${skipped} 项` : ""}`);
  }

  function featuredPosterForTitle(title) {
    const target = cleanMovieTitle(title).toLowerCase();
    if (!target) return "";
    for (const category of featuredCategories()) {
      for (const raw of category.items || []) {
        const values = [
          raw.title,
          raw.search_query,
          raw.english_title,
          raw.original_title,
          raw.native_title,
        ].map((value) => cleanMovieTitle(value || "").toLowerCase());
        if (values.includes(target) && safePlaylistPoster(raw.poster)) return raw.poster;
      }
    }
    return "";
  }

  function buildCustomListDeck(list) {
    const { byCleanTitle } = taskMaps();
    return (list.items || []).map((entry) => {
      const clean = cleanMovieTitle(entry.title);
      const ck = clean.toLowerCase();
      const searchQuery = cleanMovieTitle(entry.query || entry.title) || clean;
      const localMatch = matchLocalPoster(entry.title);
      const matchedTask = byCleanTitle.get(ck) || byCleanTitle.get(searchQuery.toLowerCase());
      const inXunlei = state.data?.mode === "xunlei" && matchedTask?.status === "completed";
      let statusMeta = "自建片单";
      let statusTone = "";
      if (inXunlei) {
        statusMeta = "已入库迅雷";
        statusTone = "ok";
      } else if (entry.status === "queued") {
        statusMeta = "已提交下载";
        statusTone = "blue";
      } else if (entry.status === "ready") {
        const resolution = formatRes(entry.best_resolution);
        statusMeta = resolution ? `已找到 ${resolution} 片源` : "已找到片源";
        statusTone = "ok";
      } else if (entry.monitor) {
        statusMeta = "自动盯片中";
        statusTone = "blue";
      }
      return {
        key: `custom-${list.id}-${entry.id}`,
        customListId: list.id,
        itemId: entry.id,
        cleanKey: ck,
        title: entry.title,
        searchQuery,
        year: entry.year || null,
        metaText: entry.year ? `${entry.year} · ${statusMeta}` : statusMeta,
        statusTone,
        poster:
          entry.poster ||
          featuredPosterForTitle(entry.title) ||
          localMatch?.poster ||
          makeFallbackPoster(clean, entry.year),
        paletteKey: localMatch?.paletteKey || "",
      };
    });
  }

  function buildMineDeck() {
    const d = state.data;
    if (!d) return [];
    const selectedList = activeCustomList();
    if (selectedList) return buildCustomListDeck(selectedList);
    const isXunleiMode = d.mode === "xunlei";
    const items = [];
    const seenTitles = new Set();
    const wlByCleanTitle = new Map();

    for (const w of d.watchlist || []) {
      const ck = cleanMovieTitle(w.title).toLowerCase();
      if (ck && !wlByCleanTitle.has(ck)) wlByCleanTitle.set(ck, w);
    }

    if (isXunleiMode) {
      const bestTaskByClean = new Map();
      const orderedKeys = [];
      for (const t of d.tasks || []) {
        if (t.status === "cancelled") continue;
        const clean = cleanMovieTitle(t.title);
        const ck = clean.toLowerCase();
        if (!bestTaskByClean.has(ck)) {
          orderedKeys.push(ck);
          bestTaskByClean.set(ck, { task: t, clean });
        } else if (taskStatusRank(t.status) > taskStatusRank(bestTaskByClean.get(ck).task.status)) {
          bestTaskByClean.set(ck, { task: t, clean });
        }
      }

      for (const ck of orderedKeys) {
        const { task: t, clean } = bestTaskByClean.get(ck);
        if (seenTitles.has(ck)) continue;
        seenTitles.add(ck);

        const matchedWl = wlByCleanTitle.get(ck);
        const localMatch = matchLocalPoster(t.title);
        const poster =
          matchedWl?.poster || localMatch?.poster || makeFallbackPoster(clean, t.year || matchedWl?.year);

        let statusTone = "ok";
        let statusMeta = "已入库迅雷";
        if (t.status === "downloading") {
          const pct = Math.round(t.progress || 0);
          statusTone = "blue";
          statusMeta = `正在入库 ${pct}%`;
        } else if (["queued", "submitting", "submitted", "downloaded"].includes(t.status)) {
          statusTone = "blue";
          statusMeta = "正在入库迅雷";
        } else if (t.status === "failed") {
          statusTone = "";
          statusMeta = "入库失败";
        } else if (t.status === "needs_review") {
          statusTone = "";
          statusMeta = "入库待核对";
        }

        const yr = t.year || matchedWl?.year;
        items.push({
          key: `task-${t.id}`,
          taskId: t.id,
          wlId: matchedWl?.id || "",
          cleanKey: ck,
          title: matchedWl?.title || clean,
          searchQuery: clean,
          year: yr,
          metaText: yr ? `${yr} · ${statusMeta}` : statusMeta,
          statusTone,
          poster,
          paletteKey: localMatch?.paletteKey || "",
        });
      }
    }

    const { byId } = taskMaps();
    const subEnabled = Boolean(d.douban?.enabled);
    for (const w of d.watchlist || []) {
      const clean = cleanMovieTitle(w.title);
      const ck = clean.toLowerCase();
      if (seenTitles.has(ck)) continue;

      const linkedTask = isXunleiMode && w.task_id ? byId.get(w.task_id) : null;
      const localMatch = matchLocalPoster(w.title);
      const poster = w.poster || localMatch?.poster || makeFallbackPoster(clean, w.year);

      let statusTone = "";
      let statusMeta = "既往想看";

      if (isXunleiMode && linkedTask?.status === "completed") {
        statusTone = "ok";
        statusMeta = "已入库迅雷";
      } else if (w.status === "ready_magnet" && w.best_magnet) {
        const rTag = formatRes(w.best_resolution);
        statusTone = "ok";
        statusMeta = rTag ? `已出 ${rTag} 片源` : "已出高清片源";
      } else if (w.status === "waiting" && subEnabled) {
        statusTone = "blue";
        statusMeta = "自动追更中";
      } else if (!subEnabled) {
        statusTone = "";
        statusMeta = "豆瓣想看";
      }

      items.push({
        key: `wl-${w.id}`,
        wlId: w.id,
        cleanKey: ck,
        title: w.title,
        searchQuery: clean,
        year: w.year,
        metaText: w.year ? `${w.year} · ${statusMeta}` : statusMeta,
        statusTone,
        poster,
        paletteKey: localMatch?.paletteKey || "",
      });
    }

    return items;
  }

  function activeDeckKey() {
    return state.deck === "mine" ? "mine" : "featured";
  }

  function activeDeckPositionKey() {
    return activeDeckKey() === "mine"
      ? `mine:${state.customListId || "default"}`
      : `featured:${state.featuredCategory || "default"}`;
  }

  function currentDeckItems() {
    return activeDeckKey() === "mine" ? buildMineDeck() : buildFeaturedDeck();
  }

  function wrapIndex(idx, len) {
    if (len <= 0) return 0;
    return ((idx % len) + len) % len;
  }

  /* ---------- 顶栏与克制薄玻璃底栏状态 ---------- */

  function renderTopbarAndDock() {
    const d = state.data;
    if (!d) return;

    const isHome = state.view === "home";
    document.body.classList.toggle("view-home", isHome);
    document.body.classList.toggle("view-setup", !isHome);
    document.body.classList.toggle("is-demo", Boolean(d.demo_mode));
    dockWrap.hidden = !isHome;

    if (state.view === "setup") {
      modePill.hidden = true;
    } else if (d.demo_mode) {
      modePill.hidden = false;
      modeDot.className = "status-dot blue";
      modeLabel.textContent = "在线体验版 · 部署到本机";
      modePill.title = "当前为公开在线体验站 · 点击查看 2 分钟本地与飞牛 NAS 部署命令";
    } else {
      modePill.hidden = false;
      modeDot.className = "status-dot";
      if (d.mode === "xunlei") {
        if (d.drive?.kind === "xunlei") {
          modeDot.classList.add("ok");
          const acct = d.drive?.config?.account || d.drive?.name || "迅雷";
          modeLabel.textContent = "迅雷自动下载";
          modePill.title = `${acct} · ${d.drive?.config?.download_path || "迅雷默认下载目录"} · 点击管理 NAS 迅雷连接`;
        } else if (d.drive?.kind === "cd2") {
          modeDot.classList.add("ok");
          modeLabel.textContent = "CD2 自动下载";
          modePill.title = "当前自动下载使用 CD2；点击设置可连接并优先使用迅雷";
        } else {
          modeDot.classList.add("warn");
          modeLabel.textContent = "连接迅雷";
          modePill.title = "点击连接 NAS 迅雷或切换纯复制磁力";
        }
      } else {
        modeDot.classList.add("blue");
        modeLabel.textContent = "纯复制磁力";
        modePill.title = "当前为纯复制磁力模式 · 点击可连接 NAS 迅雷";
      }
    }

    const runningTasks = (d.tasks || []).filter((t) =>
      ["queued", "submitting", "submitted", "downloading", "downloaded"].includes(t.status)
    );
    const issueTasks = (d.tasks || []).filter((t) => t.status === "failed" || t.status === "needs_review");
    const tasksDot = $(".status-dot", tasksPill);
    if (d.mode === "xunlei" && !d.demo_mode && (runningTasks.length > 0 || issueTasks.length > 0)) {
      tasksPill.hidden = false;
      if (runningTasks.length > 0) {
        if (tasksDot) tasksDot.className = "status-dot blue";
        tasksPillLabel.textContent = `入库中 ${runningTasks.length}`;
      } else {
        if (tasksDot) tasksDot.className = "status-dot warn";
        tasksPillLabel.textContent = `待处理 ${issueTasks.length}`;
      }
    } else {
      tasksPill.hidden = true;
    }

    if (d.demo_mode) {
      syncDoubanTopBtn.textContent = "绑定豆瓣 / 连接迅雷";
      syncDoubanTopBtn.title = "一行命令部署到你的电脑或飞牛 NAS 即可绑定私人账号";
    } else if (d.douban) {
      const disp = doubanDisplayName(d.douban);
      syncDoubanTopBtn.textContent = "同步豆瓣";
      syncDoubanTopBtn.title = `${disp} (@${d.douban.user_id}) · ${formatRelativeTime(d.douban.last_poll)}`;
    } else {
      syncDoubanTopBtn.textContent = "绑定豆瓣";
      syncDoubanTopBtn.title = "绑定豆瓣账号自动追想看新片";
    }

    const mineTotal = buildMineDeck().length;
    if (mineTotal > 0) {
      mineCountEl.hidden = false;
      mineCountEl.textContent = String(mineTotal);
    } else {
      mineCountEl.hidden = true;
    }

    if (openMikanBtn) {
      openMikanBtn.hidden = Boolean(d.demo_mode);
      if (!d.demo_mode) {
        const mikan = d.mikan || {};
        const subscriptions = Array.isArray(mikan.subscriptions) ? mikan.subscriptions : [];
        if (mikanCountEl) {
          mikanCountEl.hidden = subscriptions.length === 0;
          mikanCountEl.textContent = subscriptions.length > 99 ? "99+" : String(subscriptions.length);
        }
        const hasAttention = subscriptions.some(
          (sub) => Boolean(sub.last_error) || (sub.latest || []).some((item) => item.state === "waiting")
        );
        openMikanBtn.classList.toggle("has-attention", hasAttention);
        openMikanBtn.title = subscriptions.length
          ? `已追 ${subscriptions.length} 部番 · 点击管理 Mikan 追番`
          : "Mikan 追番 · 粘贴 RSS 自动追更";
      }
    }

    if (openSheetLabel && openSheetBtn) {
      if (d.mode === "xunlei") {
        openSheetLabel.textContent = "列表 / 任务";
        openSheetBtn.title = "查看豆瓣想看列表与迅雷下载任务";
      } else {
        openSheetLabel.textContent = "列表";
        openSheetBtn.title = "查看想看片单列表";
      }
    }

    const isFeatured = activeDeckKey() === "featured";
    tabFeatured.classList.toggle("active", isFeatured);
    tabFeatured.setAttribute("aria-selected", String(isFeatured));
    tabMine.classList.toggle("active", !isFeatured);
    tabMine.setAttribute("aria-selected", String(!isFeatured));

    const showMainTabs = isHome && isFeatured;
    topbar?.classList.toggle("has-main-tabs", showMainTabs);
    if (topbarMainTabs) {
      topbarMainTabs.hidden = !showMainTabs;
      topbarMainTabs.innerHTML = showMainTabs
        ? `<div class="featured-main-tabs" role="tablist" aria-label="推荐主标签">${renderFeaturedMainTabsHtml()}</div>`
        : "";
    }
  }

  function computeHeroTitle() {
    if (activeDeckKey() !== "featured") return "想看电影？X_Cue 一下就好";
    const category = activeFeaturedCategory();
    if (!category) return "今天想看哪部？";
    if (category.group === "anime") return "今天想看哪部番？";
    if (category.group === "tv") return "想追哪部好剧？";
    return "今晚看哪部电影？";
  }

  function computeHeroKicker() {
    if (activeDeckKey() !== "featured") return "";
    const category = activeFeaturedCategory();
    if (!category) return "X_CUE SELECT";
    const sourceMeta = state.featured?.sources?.[category.source];
    const date = sourceMeta?.date || state.featured?.date || "";
    const suffix = date ? ` · ${date.replace(/-/g, ".")}` : "";
    const stale = sourceMeta?.stale ? " · CACHE" : "";
    return `${category.eyebrow || "X_CUE SELECT"}${suffix}${stale}`;
  }

  function computeHeroSubtitle() {
    const d = state.data;
    if (!d) return "";
    if (activeDeckKey() === "featured") {
      const category = activeFeaturedCategory();
      if (!category) {
        return state.featured?.error ? "榜单暂时无法更新，稍后刷新重试" : "正在准备今日精选…";
      }
      const count = (category.items || []).length;
      const stale = Boolean(state.featured?.sources?.[category.source]?.stale);
      return `${category.subtitle} · ${count} 部 · ${stale ? "缓存榜单" : "每日更新"}`;
    }
    if (activeDeckKey() === "mine") {
      const customList = activeCustomList();
      if (customList) {
        const count = (customList.items || []).length;
        return `${customList.name} · 自建片单 ${count} 部${count ? "" : " · 从精选或搜索加入影片"}`;
      }
      const wl = d.watchlist || [];
      const wlCount = wl.length;
      if (d.mode === "xunlei") {
        const completedCount = (d.tasks || []).filter((t) => t.status === "completed").length;
        if (d.douban) {
          return `${doubanDisplayName(d.douban)} 的豆瓣想看 ${wlCount} 部 · 迅雷已下载 ${completedCount} 部`;
        }
        if (completedCount > 0) {
          return `我的片库 · 迅雷已下载 ${completedCount} 部`;
        }
        return "绑定豆瓣或存入影片后，你的私人海报墙会自动呈现在这里";
      }
      // 纯复制磁力模式：不显示任务完成数量。
      if (d.douban) {
        const readyCount = wl.filter((w) => w.status === "ready_magnet" && w.best_magnet).length;
        const waitingCount = wl.filter((w) => w.status === "waiting").length;
        const suffix =
          readyCount > 0
            ? ` · 已出高清磁力 ${readyCount} 部`
            : waitingCount > 0
              ? ` · 自动追更 ${waitingCount} 部`
              : "";
        return `${doubanDisplayName(d.douban)} 的豆瓣想看 ${wlCount} 部${suffix}`;
      }
      return "绑定豆瓣账号后，你在豆瓣点「想看」的电影会自动呈现在这里";
    }
    return "";
  }

  /* ---------- 120Hz 连续浮点弹簧 + 三段式出场编舞引擎 ---------- */

  function featuredToplineHtml(item) {
    const chips = [];
    if (item.rank) chips.push(`<span class="cf-chip cf-chip-rank num">NO.${String(item.rank).padStart(2, "0")}</span>`);
    if (item.kindLabel) chips.push(`<span class="cf-chip">${esc(item.kindLabel)}</span>`);
    const rating = item.rating
      ? `<span class="cf-chip cf-chip-rating num">★ ${Number(item.rating).toFixed(1)}</span>`
      : "";
    if (!chips.length && !rating) return "";
    return `<span class="cf-topline-left">${chips.join("")}</span>${rating}`;
  }

  function updateFeaturedBackdrop(item) {
    const wrap = $("#featured-backdrop");
    if (!wrap || !item) return;
    const src = item.banner || item.poster || "";
    if (!src) {
      wrap.classList.remove("is-visible");
      return;
    }
    const layers = Array.from(wrap.querySelectorAll(".featured-backdrop-layer"));
    if (!layers.length) return;
    if (wrap.dataset.src === src) {
      wrap.classList.add("is-visible");
      return;
    }
    const index = Number(wrap.dataset.index || "0") || 0;
    const next = layers[(index + 1) % layers.length];
    layers.forEach((layer) => layer.classList.remove("is-active"));
    next.style.backgroundImage = `url("${esc(src)}")`;
    next.classList.add("is-active");
    wrap.dataset.index = String((index + 1) % layers.length);
    wrap.dataset.src = src;
    wrap.classList.add("is-visible");
  }

  function createVirtualCardEl(vIdx, item) {
    const el = document.createElement("article");
    el.className = "cf-card";
    el.dataset.vidx = String(vIdx);
    el.dataset.key = item.key;
    el.setAttribute("role", "button");
    el.setAttribute("aria-label", `${item.title}，${item.metaText}`);

    const charLen = Array.from(String(item.title || "")).length;
    const sizeClass = charLen > 12 ? "is-long" : charLen > 8 ? "is-mid" : "";
    const dotHtml =
      item.statusTone === "ok"
        ? `<span class="cf-inline-dot" aria-hidden="true"></span>`
        : item.statusTone === "blue"
          ? `<span class="cf-inline-dot blue" aria-hidden="true"></span>`
          : "";

    el.innerHTML = `
      <img class="cf-poster" src="${esc(item.poster)}" alt="${esc(item.title)}" decoding="async" />
      <div class="cf-scrim" aria-hidden="true"></div>
      <div class="cf-overlay-text">
        <h2 class="cf-card-title ${sizeClass}">${esc(item.title)}</h2>
        <div class="cf-card-meta num">${dotHtml}<span class="cf-meta-span">${esc(item.metaText)}</span></div>
      </div>
      <div class="cf-shade" aria-hidden="true"></div>
      <div class="cf-topline">${featuredToplineHtml(item)}</div>
    `;

    const img = $(".cf-poster", el);
    const entry = {
      el,
      img,
      scrim: $(".cf-scrim", el),
      text: $(".cf-overlay-text", el),
      titleEl: $(".cf-card-title", el),
      metaEl: $(".cf-card-meta", el),
      shade: $(".cf-shade", el),
      topline: $(".cf-topline", el),
      itemKey: item.key,
      currentItem: item,
    };

    img.addEventListener("error", () => {
      if (!el.isConnected) return;
      const cur = entry.currentItem || item;
      const fb = makeFallbackPoster(cur.title, cur.year);
      if (img.src !== fb) img.src = fb;
    });

    return entry;
  }

  function patchVirtualCardContent(entry, item) {
    entry.currentItem = item;
    if (entry.itemKey !== item.key) {
      entry.itemKey = item.key;
      entry.el.dataset.key = item.key;
      entry.img.src = item.poster;
      entry.img.alt = item.title;
    }
    entry.el.setAttribute("aria-label", `${item.title}，${item.metaText}`);
    const charLen = Array.from(String(item.title || "")).length;
    const sizeClass = charLen > 12 ? "is-long" : charLen > 8 ? "is-mid" : "";
    entry.titleEl.className = `cf-card-title ${sizeClass}`.trim();
    if (entry.titleEl.textContent !== item.title) {
      entry.titleEl.textContent = item.title;
    }
    const dotHtml =
      item.statusTone === "ok"
        ? `<span class="cf-inline-dot" aria-hidden="true"></span>`
        : item.statusTone === "blue"
          ? `<span class="cf-inline-dot blue" aria-hidden="true"></span>`
          : "";
    entry.metaEl.innerHTML = `${dotHtml}<span class="cf-meta-span">${esc(item.metaText)}</span>`;
    if (entry.topline) entry.topline.innerHTML = featuredToplineHtml(item);
  }

  function applyAmbientForItem(item, imgEl, immediate = false) {
    if (!item) return;
    updateFeaturedBackdrop(item);
    const dur = immediate ? 0 : 1100;
    if (item.paletteKey && PALETTES[item.paletteKey]) {
      AmbientField.transitionTo(PALETTES[item.paletteKey], dur);
      return;
    }
    if (state.paletteCache.has(item.poster)) {
      AmbientField.transitionTo(state.paletteCache.get(item.poster), dur);
      return;
    }
    if (imgEl && imgEl.complete && imgEl.naturalWidth > 0) {
      const pal = samplePaletteFromImage(imgEl, item.poster);
      AmbientField.transitionTo(pal, dur);
    } else if (imgEl) {
      imgEl.addEventListener(
        "load",
        () => {
          if (state.phys.activeCenterKey === item.key) {
            const pal = samplePaletteFromImage(imgEl, item.poster);
            AmbientField.transitionTo(pal, 1100);
          }
        },
        { once: true }
      );
    }
  }

  function evaluateChoreography(now) {
    const p = state.phys;
    if (p.choreoMode === "done") {
      p.rise = 1;
      p.spread = 1;
      p.depth3d = 1;
      return false;
    }

    const elapsed = Math.max(0, now - p.choreoStart);

    if (p.choreoMode === "intro") {
      const tRise = clamp(elapsed / 430, 0, 1);
      const tSpread = clamp((elapsed - 610) / 770, 0, 1);
      const t3d = clamp((elapsed - 720) / 860, 0, 1);

      p.rise = easeRiseOut(tRise);
      p.spread = easeSlowFastSlow(tSpread);
      p.depth3d = easeSlowFastSlow(t3d);

      if (elapsed >= 1590) {
        p.choreoMode = "done";
        p.rise = 1;
        p.spread = 1;
        p.depth3d = 1;
        return false;
      }
      return true;
    }

    if (p.choreoMode === "switch") {
      const tRise = clamp(elapsed / 320, 0, 1);
      const tSpread = clamp(elapsed / 680, 0, 1);
      const t3d = clamp((elapsed - 75) / 705, 0, 1);

      p.rise = 0.8 + 0.2 * easeRiseOut(tRise);
      p.spread = 0.08 + 0.92 * easeSlowFastSlow(tSpread);
      p.depth3d = easeSlowFastSlow(t3d);

      if (elapsed >= 790) {
        p.choreoMode = "done";
        p.rise = 1;
        p.spread = 1;
        p.depth3d = 1;
        return false;
      }
      return true;
    }

    return false;
  }

  function renderStageFrame() {
    const track = $("#cf-track");
    if (!track) return;
    const items = currentDeckItems();
    const len = items.length;
    if (!len) return;

    const p = state.phys;
    // len >= 8 才开启循环，且循环窗口收紧在 ±3（共 7 张可见卡 < 8），物理级杜绝同一部电影在舞台左右两端同时出现克隆穿帮
    const circular = len >= 8;

    let renderPos = p.pos;
    if (!circular) {
      if (renderPos < 0) {
        renderPos = -Math.log1p(-renderPos * 2.2) / 2.6;
      } else if (renderPos > len - 1) {
        const over = renderPos - (len - 1);
        renderPos = len - 1 + Math.log1p(over * 2.2) / 2.6;
      }
    }

    const centerRound = Math.round(renderPos);
    const wingSpan = circular ? 3 : 4;
    const minV = circular ? centerRound - wingSpan : Math.max(0, centerRound - wingSpan);
    const maxV = circular ? centerRound + wingSpan : Math.min(len - 1, centerRound + wingSpan);

    for (const [vIdx, entry] of p.mountedByVIdx.entries()) {
      if (vIdx < minV || vIdx > maxV) {
        if (entry.img && !entry.img.complete) {
          entry.img.removeAttribute("src");
        }
        entry.el.remove();
        p.mountedByVIdx.delete(vIdx);
      }
    }

    const vw = window.innerWidth;
    const vh = window.innerHeight;
    let centerGap = 156;
    let wingStep = 112;
    if (vh <= 560) {
      centerGap = 78;
      wingStep = 52;
    } else if (vw <= 520) {
      centerGap = 90;
      wingStep = 64;
    } else if (vw <= 860) {
      centerGap = 122;
      wingStep = 86;
    } else if (vw <= 1160) {
      centerGap = 138;
      wingStep = 98;
    }

    const { rise, spread, depth3d } = p;
    const sideReveal = clamp(spread / 0.2, 0, 1);

    let centerEntry = null;
    let centerItem = null;
    const nearestIdx = circular ? wrapIndex(centerRound, len) : clamp(centerRound, 0, len - 1);
    const centerMatchVIdx = circular ? centerRound : clamp(centerRound, minV, maxV);

    for (let vIdx = minV; vIdx <= maxV; vIdx++) {
      const realIdx = circular ? wrapIndex(vIdx, len) : vIdx;
      const item = items[realIdx];
      let entry = p.mountedByVIdx.get(vIdx);
      if (!entry) {
        entry = createVirtualCardEl(vIdx, item);
        track.appendChild(entry.el);
        p.mountedByVIdx.set(vIdx, entry);
      } else {
        patchVirtualCardContent(entry, item);
      }

      const d = vIdx - renderPos;
      const ad = Math.abs(d);

      const fullX = Math.tanh(d * 1.62) * centerGap + d * wingStep;
      const fullZ = (1 / (1 + d * d * 2.15)) * 86 - ad * 44;
      const fullRy = -Math.tanh(d * 1.45) * 26.5;
      const fullScale = 0.64 + 0.36 / (1 + d * d * 0.46);
      const flatScale = 0.85 + 0.15 / (1 + d * d * 0.35);

      const x = fullX * spread;
      const y = (1 - rise) * 140 + (1 - 1 / (1 + d * d * 0.8)) * 5 * depth3d;
      const z = fullZ * depth3d;
      const ry = fullRy * depth3d;
      const s = (flatScale + (fullScale - flatScale) * depth3d) * (0.91 + 0.09 * rise);

      const distAlpha =
        ad <= 2.2
          ? 1 - ad * 0.13
          : Math.max(0, (1 - 2.2 * 0.13) * (1 - (ad - 2.2) / 0.92));

      const heroWeight = clamp(1 - (ad - 0.15) / 0.45, 0, 1);
      const choreoAlpha = heroWeight * clamp(rise * 1.35, 0, 1) + (1 - heroWeight) * sideReveal;
      const alpha = clamp(distAlpha * choreoAlpha, 0, 1);

      const textAlpha = clamp((1 - Math.pow(ad / 0.54, 1.55)) * clamp(rise * 1.2, 0, 1), 0, 1);
      const scrimAlpha = (0.22 + 0.78 * textAlpha) * clamp(rise * 1.2, 0, 1);
      const shadeAlpha = Math.min(0.42, ad * 0.135) * depth3d;

      entry.el.style.transform = `translate3d(calc(-50% + ${x.toFixed(2)}px), calc(-50% + ${y.toFixed(2)}px), ${z.toFixed(2)}px) rotateY(${ry.toFixed(2)}deg) scale(${s.toFixed(4)})`;
      entry.el.style.opacity = alpha.toFixed(3);
      entry.el.style.zIndex = String(Math.round(100 - ad * 20));
      entry.el.style.pointerEvents = alpha < 0.06 ? "none" : "auto";
      entry.el.classList.toggle("is-center", ad < 0.36);

      entry.text.style.opacity = textAlpha.toFixed(3);
      entry.text.style.transform = `translate3d(0, ${((1 - textAlpha) * 6).toFixed(2)}px, 0)`;
      if (entry.topline) entry.topline.style.opacity = textAlpha.toFixed(3);
      entry.scrim.style.opacity = scrimAlpha.toFixed(3);
      entry.shade.style.opacity = shadeAlpha.toFixed(3);

      if (vIdx === centerMatchVIdx) {
        centerEntry = entry;
        centerItem = item;
      }
    }

    if (
      centerItem &&
      (p.activeCenterKey !== centerItem.key || p.activeCenterIdx !== nearestIdx || p.activeDeckLen !== len)
    ) {
      const firstInit = p.activeCenterIdx === -1;
      const keyOrIdxChanged = p.activeCenterKey !== centerItem.key || p.activeCenterIdx !== nearestIdx;
      p.activeCenterIdx = nearestIdx;
      p.activeCenterKey = centerItem.key;
      p.activeDeckLen = len;
      state.savedPosByDeck[activeDeckPositionKey()] = nearestIdx;

      const whisperEl = $("#stage-whisper");
      if (whisperEl) {
        if (activeDeckKey() === "featured") {
          whisperEl.textContent = `点击中心海报搜片  ·  第 ${nearestIdx + 1} / ${len} 位`;
        } else {
          whisperEl.textContent = `点击中心海报搜 4K 片源  ·  ${nearestIdx + 1} / ${len}`;
        }
      }
      const boardRows = contentEl.querySelectorAll(".featured-board-item");
      let activeBoardRow = null;
      boardRows.forEach((row) => {
        const active = Number(row.dataset.index) === nearestIdx;
        row.classList.toggle("is-active", active);
        if (active) activeBoardRow = row;
      });
      const boardList = contentEl.querySelector(".featured-board-list");
      if (boardList && activeBoardRow) {
        // Keep the focused row visible without scrolling the page or stealing
        // the user's manual position on the rest of the list.
        const listRect = boardList.getBoundingClientRect();
        const rowRect = activeBoardRow.getBoundingClientRect();
        const padding = 4;
        if (rowRect.top < listRect.top + padding) {
          boardList.scrollTop -= listRect.top + padding - rowRect.top;
        } else if (rowRect.bottom > listRect.bottom - padding) {
          boardList.scrollTop += rowRect.bottom - (listRect.bottom - padding);
        }
      }
      const boardCurrent = $("#featured-board-current");
      if (boardCurrent) boardCurrent.textContent = String(nearestIdx + 1);
      const synopsisEl = $("#featured-synopsis");
      if (synopsisEl) {
        synopsisEl.textContent = String(centerItem.overview || "").trim();
      }
      const factsEl = $("#featured-facts");
      if (factsEl) {
        factsEl.innerHTML = featuredFactsHtml(centerItem);
      }
      scheduleFeaturedDetailFetch(centerItem);
      if (keyOrIdxChanged) {
        applyAmbientForItem(centerItem, centerEntry?.img, firstInit);
      }
    }
  }

  function stepPhysicsFrame(now) {
    const p = state.phys;
    const rawDt = p.lastTs ? (now - p.lastTs) / 1000 : 1 / 60;
    p.lastTs = now;
    const dt = Math.min(Math.max(rawDt, 0.001), 0.032);

    const choreoRunning = evaluateChoreography(now);

    const stiffness = p.isDragging ? 620 : 168;
    const damping = p.isDragging ? 48 : 26.2;

    const half = dt * 0.5;
    for (let s = 0; s < 2; s++) {
      const force = (p.target - p.pos) * stiffness - p.vel * damping;
      p.vel += force * half;
      p.pos += p.vel * half;
    }

    const settled = !p.isDragging && Math.abs(p.target - p.pos) < 0.0004 && Math.abs(p.vel) < 0.001;
    if (settled) {
      p.pos = p.target;
      p.vel = 0;
    }

    renderStageFrame();

    if (!settled || choreoRunning) {
      p.rafId = requestAnimationFrame(stepPhysicsFrame);
    } else {
      p.rafId = 0;
      p.lastTs = 0;
      prefetchSettledNeighbors();
    }
  }

  function prefetchSettledNeighbors() {
    const items = currentDeckItems();
    const len = items.length;
    if (len <= 8) return;
    const circular = len >= 8;
    const centerRound = Math.round(state.phys.pos);
    for (const offset of [-5, -4, 4, 5]) {
      const vIdx = centerRound + offset;
      if (!circular && (vIdx < 0 || vIdx >= len)) continue;
      const realIdx = circular ? wrapIndex(vIdx, len) : vIdx;
      const poster = items[realIdx]?.poster;
      if (!poster || poster.startsWith("data:") || state.prefetchedPosters.has(poster)) continue;
      if (state.prefetchedPosters.size >= 48) {
        const oldest = state.prefetchedPosters.values().next().value;
        state.prefetchedPosters.delete(oldest);
      }
      state.prefetchedPosters.add(poster);
      const img = new Image();
      img.decoding = "async";
      img.src = poster;
    }
  }

  function wakePhysics() {
    const p = state.phys;
    if (!p.rafId && state.view === "home" && currentDeckItems().length > 0) {
      p.lastTs = 0;
      p.rafId = requestAnimationFrame(stepPhysicsFrame);
    }
  }

  function clampTargetIfNonCircular(t) {
    const items = currentDeckItems();
    if (items.length > 0 && items.length < 8) {
      return clamp(t, 0, items.length - 1);
    }
    return t;
  }

  function clearMountedStageCards() {
    const p = state.phys;
    for (const entry of p.mountedByVIdx.values()) {
      if (entry.img && !entry.img.complete) {
        entry.img.removeAttribute("src");
      }
      entry.el.remove();
    }
    p.mountedByVIdx.clear();
  }

  function startChoreography(mode, initialIndex) {
    const p = state.phys;
    if (p.wheelSnapTimer) {
      clearTimeout(p.wheelSnapTimer);
      p.wheelSnapTimer = null;
    }
    clearMountedStageCards();
    p.pos = initialIndex;
    p.target = initialIndex;
    p.vel = 0;
    p.activeCenterIdx = -1;
    p.activeCenterKey = "";
    p.activeDeckLen = -1;
    p.choreoMode = mode;
    p.choreoStart = performance.now();

    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      p.choreoMode = "done";
      p.rise = 1;
      p.spread = 1;
      p.depth3d = 1;
    } else {
      evaluateChoreography(p.choreoStart);
    }
    renderStageFrame();
    wakePhysics();
  }

  function nudgeTargetBy(deltaCards) {
    const p = state.phys;
    const base = Math.round(p.target);
    p.target = clampTargetIfNonCircular(base + deltaCards);
    wakePhysics();
  }

  /* ---------- 主舞台视图与手势绑定 ---------- */

  function syncMineDefaultIndexIfNeeded() {
    const mineKey = activeDeckPositionKey();
    const mineLen = buildMineDeck().length;
    if (
      state.lastMineKey !== mineKey ||
      !state.mineInitialized ||
      (state.lastMineLen <= 0 && mineLen > 0) ||
      (state.lastMineLen < 8 && mineLen !== state.lastMineLen)
    ) {
      state.savedPosByDeck[mineKey] = defaultDeckIndex(mineLen);
      state.mineInitialized = true;
    }
    state.lastMineLen = mineLen;
    state.lastMineKey = mineKey;
  }

  function renderMineEmptyStageHtml() {
    const d = state.data;
    if (d?.demo_mode) {
      return `
        <div class="mine-empty-stage">
          <h2 class="mine-empty-title">在你的设备上开启私人片单与自动入库</h2>
          <p class="mine-empty-desc">当前为公开在线体验站（可直接搜片并复制 4K 磁力）。一行命令部署到你的电脑或飞牛 NAS 后，即可连接 NAS 迅雷与豆瓣「想看」24 小时自动入库，登录态 100% 保存在你本地。</p>
          <div class="mine-empty-actions">
            <button type="button" class="primary btn-sm" data-action="open-settings-douban">两分钟部署到本机</button>
            <button type="button" class="ghost btn-sm" data-action="switch-deck" data-deck="featured">返回精选</button>
          </div>
        </div>
      `;
    }
    const customList = activeCustomList();
    if (customList) {
      return `
        <div class="mine-empty-stage">
          <h2 class="mine-empty-title">「${esc(customList.name)}」还是空的</h2>
          <p class="mine-empty-desc">在精选详情或搜索结果里点「加入片单」，就能把想看的影片收进这里。</p>
          <div class="mine-empty-actions">
            <button type="button" class="primary btn-sm" data-action="switch-deck" data-deck="featured">去精选挑片</button>
            <button type="button" class="ghost btn-sm" data-action="open-playlist-manager">管理片单</button>
          </div>
        </div>
      `;
    }
    const hasDouban = Boolean(d?.douban);
    if (hasDouban) {
      return `
        <div class="mine-empty-stage">
          <h2 class="mine-empty-title">豆瓣想看片单暂无公开影片</h2>
          <p class="mine-empty-desc">在豆瓣把想看的电影标记为「想看」，点右上角同步豆瓣即可自动出现在舞台上。</p>
          <div class="mine-empty-actions">
            <button type="button" class="primary btn-sm" data-action="top-douban">立即同步豆瓣</button>
            <button type="button" class="ghost btn-sm" data-action="switch-deck" data-deck="featured">浏览精选</button>
          </div>
        </div>
      `;
    }
    return `
      <div class="mine-empty-stage">
        <h2 class="mine-empty-title">还没有绑定你的豆瓣想看</h2>
        <p class="mine-empty-desc">粘贴豆瓣个人主页链接或 ID，以后在手机豆瓣点一下「想看」，自动帮你盯紧 4K 高清片源。</p>
        <div class="mine-empty-actions">
          <button type="button" class="primary btn-sm" data-action="open-settings-douban">绑定豆瓣账号</button>
          <button type="button" class="ghost btn-sm" data-action="switch-deck" data-deck="featured">返回精选</button>
        </div>
      </div>
    `;
  }

  function featuredSourceSummary(category) {
    const sourceMeta = state.featured?.sources?.[category.source];
    const name = sourceMeta?.name || String(category.source || "").toUpperCase();
    return `${name} · ${sourceMeta?.stale ? "缓存" : "每日更新"}`;
  }

  function renderFeaturedRailHtml() {
    const group = activeFeaturedGroup();
    const categories = featuredCategories().filter(
      (category) => !group || (category.group || "") === group.id,
    );
    const fixedCount = Math.max(1, Number(group?.fixed_count) || 3);
    const fixed = categories.slice(0, fixedCount);
    const genres = categories.slice(fixedCount);
    const activeGenre = genres.find((category) => category.id === state.featuredCategory) || null;
    const fixedHtml = fixed
      .map((category, index) => {
        const active = category.id === state.featuredCategory;
        const sourceName =
          category.source === "simkl"
            ? "Simkl"
            : category.source === "anilist"
              ? "AniList"
              : category.source === "douban"
                ? "豆瓣"
                : "";
        const sourceTitle = sourceName ? `来源：${sourceName}` : "";
        return `
          <button
            type="button"
            role="tab"
            aria-selected="${active}"
            class="featured-cat ${active ? "active" : ""}"
            data-action="featured-category"
            data-cat="${esc(category.id)}"
            title="${esc(sourceTitle)}"
          >
            <span class="featured-cat-index num">${String(index + 1).padStart(2, "0")}</span>
            <span class="featured-cat-name">${esc(category.name)}</span>
          </button>`;
      })
      .join("");
    if (!genres.length) return `<div class="featured-fixed-tabs">${fixedHtml}</div>`;
    const options = genres
      .map(
        (category) =>
          `<option value="${esc(category.id)}" ${activeGenre?.id === category.id ? "selected" : ""}>${esc(category.name)}</option>`,
      )
      .join("");
    return `<div class="featured-fixed-tabs">${fixedHtml}</div>
      <div class="featured-genre-nav" role="group" aria-label="更多类型切换">
        <button type="button" class="featured-genre-step" data-action="featured-genre-step" data-dir="-1" aria-label="上一个类型" title="上一个类型" ${genres.length <= 1 ? "disabled" : ""}>‹</button>
        <label class="featured-genre-picker">
          <span class="sr-only">更多类型</span>
          <select
            id="featured-genre-select"
            class="featured-genre-select ${activeGenre ? "active" : ""}"
            aria-label="更多类型"
          >
            <option value="" disabled ${activeGenre ? "" : "selected"}>更多类型（${genres.length}）</option>
            ${options}
          </select>
        </label>
        <button type="button" class="featured-genre-step" data-action="featured-genre-step" data-dir="1" aria-label="下一个类型" title="下一个类型" ${genres.length <= 1 ? "disabled" : ""}>›</button>
      </div>`;
  }

  function switchFeaturedCategory(nextCategory) {
    if (!nextCategory || nextCategory === state.featuredCategory) return;
    const curItems = currentDeckItems();
    if (curItems.length > 0) {
      const curRound = Math.round(state.phys.pos);
      state.savedPosByDeck[activeDeckPositionKey()] =
        curItems.length >= 8 ? wrapIndex(curRound, curItems.length) : clamp(curRound, 0, curItems.length - 1);
    }
    state.featuredCategory = nextCategory;
    saveFeaturedCategory(nextCategory);
    renderHomeView({ animate: true, choreo: "switch" });
  }

  function stepFeaturedGenre(direction) {
    const group = activeFeaturedGroup();
    if (group?.id === "douban") {
      stepDoubanGenre(direction);
      return;
    }
    const genres = featuredCategories()
      .filter((category) => !group || (category.group || "") === group.id)
      .slice(3);
    if (!genres.length) return;
    const currentIndex = genres.findIndex((category) => category.id === state.featuredCategory);
    const step = direction < 0 ? -1 : 1;
    const nextIndex =
      currentIndex < 0
        ? step > 0
          ? 0
          : genres.length - 1
        : (currentIndex + step + genres.length) % genres.length;
    switchFeaturedCategory(genres[nextIndex].id);
  }

  function stepDoubanGenre(direction) {
    const group = activeFeaturedGroup();
    if (group?.id !== "douban") return;
    // 豆瓣推荐固定有 6 个二级标签，更多类型从第 7 个分类开始。
    const genres = featuredCategories()
      .filter((category) => (category.group || "") === "douban")
      .slice(6);
    if (!genres.length) return;
    const currentIndex = genres.findIndex((category) => category.id === state.featuredCategory);
    const step = direction < 0 ? -1 : 1;
    const nextIndex =
      currentIndex < 0
        ? step > 0
          ? 0
          : genres.length - 1
        : (currentIndex + step + genres.length) % genres.length;
    switchFeaturedCategory(genres[nextIndex].id);
  }

  function renderFeaturedMainTabsHtml() {
    const active = activeFeaturedGroup();
    return featuredGroups()
      .map((group) => {
        const isActive = group.id === active?.id;
        const label =
          Array.isArray(group.lines) && group.lines.length
            ? `<span class="featured-main-tab-lines">${group.lines.map((line) => `<span>${esc(line)}</span>`).join("")}</span>`
            : `<span>${esc(group.name)}</span>`;
        return `
          <button
            type="button"
            role="tab"
            aria-selected="${isActive}"
            class="featured-main-tab featured-main-tab-${esc(group.theme || group.id)} ${isActive ? "active" : ""}"
            data-action="featured-group"
            data-group="${esc(group.id)}"
          >
            <span class="featured-main-tab-dot" aria-hidden="true"></span>
            ${label}
          </button>`;
      })
      .join("");
  }

  const MIKAN_DAY_TEXT = {
    "0": ["SUN", "星期日"],
    "1": ["MON", "星期一"],
    "2": ["TUE", "星期二"],
    "3": ["WED", "星期三"],
    "4": ["THU", "星期四"],
    "5": ["FRI", "星期五"],
    "6": ["SAT", "星期六"],
    "7": ["MOV", "剧场版"],
    "8": ["OVA", "OVA"],
  };

  function isMikanActive() {
    return activeDeckKey() === "featured" && activeFeaturedGroup()?.kind === "mikan";
  }

  function mikanFollowed(bangumiId) {
    const target = String(bangumiId || "");
    return (state.data?.mikan?.subscriptions || []).some(
      (sub) => String(sub?.bangumi_id || "") === target
    );
  }

  function syncMikanPageFollowButton() {
    if (!mikanPageFollow) return;
    const id = String(mikanPageFollow.dataset.bangumi || "");
    const followed = Boolean(id) && mikanFollowed(id);
    mikanPageFollow.disabled = followed;
    mikanPageFollow.textContent = followed ? "已追番" : "追番";
  }

  function mikanSelectedDay(data = state.mikanBrowse) {
    const days = data?.days || {};
    if (state.mikanDay && Object.prototype.hasOwnProperty.call(days, state.mikanDay)) {
      return String(state.mikanDay);
    }
    const fallback = String(data?.default_day ?? "0");
    return Object.prototype.hasOwnProperty.call(days, fallback) ? fallback : "0";
  }

  function mikanDayOrder(data) {
    const defaultDay = Number(data?.default_day);
    const order = [];
    if (Number.isInteger(defaultDay) && defaultDay >= 0 && defaultDay <= 6) {
      for (let offset = 0; offset < 7; offset++) {
        order.push(String((defaultDay - offset + 7) % 7));
      }
    } else {
      order.push("1", "2", "3", "4", "5", "6", "0");
    }
    order.push("7", "8");
    return order;
  }

  function renderMikanToolbarHtml(data) {
    const selected = mikanSelectedDay(data);
    const tabs = mikanDayOrder(data)
      .map((day) => {
        const [en, label] = MIKAN_DAY_TEXT[day] || [day, day];
        return `
          <button
            type="button"
            role="tab"
            aria-selected="${selected === day}"
            class="mikan-day ${selected === day ? "active" : ""} ${day === "7" || day === "8" ? "is-special" : ""}"
            data-action="mikan-day"
            data-day="${day}"
          >
            <span class="mikan-day-en">${esc(en)}</span>
            <span>${esc(label)}</span>
          </button>`;
      })
      .join("");
    const seasons = (data.seasons || [])
      .map((season) => {
        const value = `${season.year}|${season.season}`;
        const isCurrent =
          String(season.year) === String(data.year) && String(season.season) === String(data.season);
        return `<option value="${esc(value)}" ${isCurrent ? "selected" : ""}>${esc(season.label)}</option>`;
      })
      .join("");
    return `
      <div class="mikan-toolbar">
        <div class="mikan-days" role="tablist" aria-label="Mikan 星期与类型">${tabs}</div>
        <label class="mikan-season">
          <span class="sr-only">选择季度</span>
          <select id="mikan-season-select" aria-label="Mikan 季度">${seasons}</select>
        </label>
      </div>`;
  }

  function renderMikanBrowseHtml() {
    if (!state.mikanBrowse) {
      if (state.mikanBrowseError) {
        return `
          <div class="mikan-browse-state is-error">
            <p>${esc(state.mikanBrowseError)}</p>
            <button type="button" class="ghost btn-sm" data-action="mikan-browse-retry">重新读取</button>
          </div>`;
      }
      return `<div class="mikan-browse-state">正在读取 Mikan 番组表…</div>`;
    }
    const data = state.mikanBrowse;
    const day = mikanSelectedDay(data);
    const cards = data.days?.[day] || [];
    const cardsHtml = cards
      .map((card) => {
        const followed = mikanFollowed(card.id);
        const title = String(card.title || "").trim();
        const updated = String(card.updated || "").trim();
        return `
          <article class="mikan-browse-card">
            <button type="button" class="mikan-browse-poster" data-action="mikan-preview" data-bangumi="${esc(card.id)}" data-title="${esc(title)}" title="在应用内查看《${esc(title)}》">
              ${card.image || card.poster ? `<img src="${esc(card.image || card.poster)}" alt="${esc(title)}" loading="lazy" />` : ""}
            </button>
            <div class="mikan-browse-copy">
              <button type="button" class="mikan-browse-title" data-action="mikan-preview" data-bangumi="${esc(card.id)}" data-title="${esc(title)}">${esc(title)}</button>
              ${updated ? `<div class="mikan-browse-updated">${esc(updated)}</div>` : ""}
              <button
                type="button"
                class="mikan-follow-btn ${followed ? "is-followed" : ""}"
                data-action="mikan-follow"
                data-bangumi="${esc(card.id)}"
                data-title="${esc(title)}"
                ${followed ? "disabled" : ""}
              >${followed ? "已追番" : "追番"}</button>
            </div>
          </article>`;
      })
      .join("");
    return `
      <div class="mikan-browse">
        ${renderMikanToolbarHtml(data)}
        ${state.mikanBrowseError ? `<div class="mikan-browse-state is-error"><p>${esc(state.mikanBrowseError)}</p><button type="button" class="ghost btn-sm" data-action="mikan-browse-retry">重新读取</button></div>` : ""}
        ${state.mikanBrowseLoading ? `<div class="mikan-browse-loading">正在更新 Mikan 番组表…</div>` : ""}
        <div class="mikan-browse-grid">${
          cardsHtml || `<div class="mikan-browse-empty">这一天暂无番组</div>`
        }</div>
      </div>`;
  }

  function openMikanPreview(bangumiId, title) {
    if (!mikanPageDialog || !mikanPageFrame) return;
    const id = String(bangumiId || "").trim();
    if (!/^\d{1,9}$/.test(id)) {
      showToast("Mikan 番剧 ID 无效");
      return;
    }
    if (mikanPageTitle) mikanPageTitle.textContent = String(title || "Mikan 番剧");
    if (mikanPageOpen) {
      mikanPageOpen.href = `https://mikanime.tv/Home/Bangumi/${encodeURIComponent(id)}`;
      mikanPageOpen.hidden = false;
    }
    if (mikanPageFollow) {
      mikanPageFollow.dataset.bangumi = id;
      mikanPageFollow.dataset.title = String(title || "Mikan 番剧");
      mikanPageFollow.hidden = false;
      syncMikanPageFollowButton();
    }
    if (mikanPageLoading) mikanPageLoading.hidden = false;
    const pageVersion = encodeURIComponent(String(state.data?.version || ""));
    mikanPageFrame.src = `/api/mikan/page/${encodeURIComponent(id)}${pageVersion ? `?v=${pageVersion}` : ""}`;
    if (!mikanPageDialog.open) mikanPageDialog.showModal();
  }

  function closeMikanPreview() {
    if (mikanPageDialog?.open) mikanPageDialog.close();
    if (mikanPageFrame) mikanPageFrame.src = "about:blank";
    if (mikanPageOpen) mikanPageOpen.hidden = true;
    if (mikanPageFollow) mikanPageFollow.hidden = true;
    if (mikanPageLoading) mikanPageLoading.hidden = true;
  }

  async function loadMikanBrowse({ year = null, season = "", force = false } = {}) {
    if (state.mikanBrowseLoading) return;
    const seq = ++state.mikanBrowseSeq;
    state.mikanBrowseLoading = true;
    state.mikanBrowseError = "";
    if (isMikanActive()) renderHomeView({ animate: false, choreo: "done" });
    try {
      const params = new URLSearchParams();
      if (year) params.set("year", String(year));
      if (season) params.set("season", String(season));
      const url = `/api/mikan/browse${params.toString() ? `?${params.toString()}` : ""}`;
      const payload = await api(url);
      if (seq !== state.mikanBrowseSeq) return;
      state.mikanBrowse = payload;
      if (!state.mikanDay || !Object.prototype.hasOwnProperty.call(payload?.days || {}, state.mikanDay)) {
        state.mikanDay = String(payload?.default_day ?? "0");
      }
    } catch (err) {
      if (seq !== state.mikanBrowseSeq) return;
      state.mikanBrowseError = sanitizeUserErrorMessage(err, "Mikan 番组表暂时无法读取");
    } finally {
      if (seq === state.mikanBrowseSeq) {
        state.mikanBrowseLoading = false;
        if (state.view === "home" && isMikanActive()) {
          renderHomeView({ animate: false, choreo: "done" });
        }
      }
    }
  }

  function ensureMikanBrowseLoaded() {
    if (!isMikanActive()) return;
    if (state.mikanBrowse || state.mikanBrowseLoading || state.mikanBrowseError) return;
    loadMikanBrowse().catch(() => {});
  }

  function prewarmMikanBrowse() {
    if (state.mikanBrowse || state.mikanBrowseLoading || state.mikanBrowseError) return;
    Promise.resolve(loadMikanBrowse()).then(() => {
      if (!isMikanActive() && !state.mikanBrowse) state.mikanBrowseError = "";
    });
  }

  function renderFeaturedEmptyHtml() {
    const error = String(state.featured?.error || "").trim();
    return `
      <div class="featured-empty">
        <div class="featured-empty-eyebrow">ANILIST + SIMKL</div>
        <h2>精选榜单暂时无法更新</h2>
        <p>${error ? esc(error) : "暂时没有获取到可用榜单，稍后再试一次。"}</p>
        <button type="button" class="ghost btn-sm" data-action="refresh-featured">重新加载</button>
      </div>`;
  }

  function renderFeaturedBoardHtml(items, category) {
    const rows = items
      .map(
        (item, index) => `
          <li class="featured-board-item" data-index="${index}">
            <button
              type="button"
              class="featured-board-btn"
              data-action="focus-featured"
              data-index="${index}"
              aria-label="聚焦 ${esc(item.title)}"
            >
              <span class="featured-board-rank num">${String(index + 1).padStart(2, "0")}</span>
              <img class="featured-board-thumb" src="${esc(item.poster)}" alt="" loading="lazy" />
              <span class="featured-board-copy">
                <strong class="featured-board-title">${esc(item.title)}</strong>
                <small class="featured-board-meta num">${esc(item.boardMeta)}</small>
              </span>
            </button>
          </li>`
      )
      .join("");
    return `
      <aside class="featured-board" aria-label="${esc(category.board_title)}">
        <div class="featured-board-head">
          <div class="featured-board-heading">
            <div class="featured-board-eyebrow">${esc(category.eyebrow || "DAILY RANKING")}</div>
            <h2 class="featured-board-heading-title">${esc(category.board_title)}</h2>
          </div>
          <span class="featured-board-count num"><b id="featured-board-current">1</b><span>/${items.length}</span></span>
        </div>
        <ol class="featured-board-list">${rows}</ol>
        <div class="featured-board-foot">
          <span>${esc(featuredSourceSummary(category))}</span>
          <span class="featured-board-hint">上下滚动查看全部 ${items.length} 部</span>
        </div>
      </aside>`;
  }

  function renderMinePlaylistBarHtml() {
    const activeId = activeCustomList()?.id || "";
    const chips = customPlaylists()
      .map(
        (playlist) => `
          <button
            type="button"
            class="mine-list-chip ${playlist.id === activeId ? "active" : ""}"
            data-action="select-playlist"
            data-list-id="${esc(playlist.id)}"
            aria-pressed="${playlist.id === activeId}"
          >${esc(playlist.name)}<span class="num">${(playlist.items || []).length}</span></button>`
      )
      .join("");
    return `
      <nav class="mine-list-bar" aria-label="我的片单切换">
        <button
          type="button"
          class="mine-list-chip ${activeId ? "" : "active"}"
          data-action="select-playlist"
          data-list-id=""
          aria-pressed="${!activeId}"
        >豆瓣 / 迅雷</button>
        ${chips}
        <button type="button" class="mine-list-chip is-quiet" data-action="open-playlist-manager">管理</button>
        <button type="button" class="mine-list-chip is-add" data-action="open-playlist-manager" data-create="1">＋ 新建片单</button>
      </nav>`;
  }

  function renderHomeView({ animate = true, choreo = "intro" } = {}) {
    const d = state.data;
    if (!d) return;

    syncMineDefaultIndexIfNeeded();

    const hasSources = Boolean(d.has_source || (d.sources || []).length > 0);
    const noticeHtml = !hasSources && !d.demo_mode
      ? `<button type="button" class="hero-notice-btn" data-action="open-settings-advanced">尚未配置片源接口 · 点击接入 ›</button>`
      : "";

    const deckKey = activeDeckKey();
    const isFeatured = deckKey === "featured";
    const items = currentDeckItems();
    const activeGroup = isFeatured ? activeFeaturedGroup() : null;
    const isMikanTab = Boolean(isFeatured && activeGroup?.kind === "mikan");
    const isEmptyMine = deckKey === "mine" && items.length === 0;
    const isEmptyFeatured = isFeatured && !isMikanTab && items.length === 0;
    const isEmptyStage = isEmptyMine || isEmptyFeatured || isMikanTab;
    const activeCategory = isFeatured && !isMikanTab ? activeFeaturedCategory() : null;
    const heroKicker = isFeatured ? "" : computeHeroKicker();
    const heroTitle = isFeatured ? "" : computeHeroTitle();
    const stageMarkup = `
      <section class="cf-viewport" id="cf-viewport" aria-label="${isFeatured ? "精选海报 Cover Flow 舞台" : "电影海报 Cover Flow 舞台"}">
        <div class="cf-track" id="cf-track"></div>
      </section>
      ${
        isFeatured
          ? ""
          : `<button type="button" class="stage-whisper num" id="stage-whisper" data-action="cue-center">点击中心海报搜 4K 片源</button>`
      }`;

    contentEl.innerHTML = `
      <div class="home-canvas ${isFeatured ? "is-featured" : ""}" ${isFeatured ? `data-main-group="${esc(activeGroup?.id || "movie")}"` : ""}>
        ${
          isFeatured
            ? `<div class="featured-group-glow" aria-hidden="true"></div>
               <div class="featured-backdrop" id="featured-backdrop" aria-hidden="true">
                <div class="featured-backdrop-layer"></div>
                <div class="featured-backdrop-layer"></div>
              </div>
              ${noticeHtml ? `<div class="featured-source-notice">${noticeHtml}</div>` : ""}`
            : `<header class="hero-header">
                ${heroKicker ? `<div class="hero-kicker">${esc(heroKicker)}</div>` : ""}
                <h1 class="hero-title">${esc(heroTitle)}</h1>
                <p class="hero-sub" id="hero-sub">${esc(computeHeroSubtitle())}</p>
                ${noticeHtml}
              </header>
              ${renderMinePlaylistBarHtml()}`
        }

        ${
          isFeatured
            ? isMikanTab
              ? renderMikanBrowseHtml()
              : isEmptyFeatured
                ? renderFeaturedEmptyHtml()
                : `
                  <div class="featured-rail-wrap">
                    <div class="featured-rail" role="tablist" aria-label="精选分类">${renderFeaturedRailHtml()}</div>
                  </div>
                  <div class="featured-layout">
                    <div class="featured-stage-col">
                      ${stageMarkup}
                      <div class="featured-synopsis-wrap">
                        <p class="featured-facts" id="featured-facts"></p>
                        <span class="featured-facts-divider" aria-hidden="true"></span>
                        <p class="featured-synopsis" id="featured-synopsis"></p>
                        <button type="button" class="featured-detail-link" data-action="open-featured-detail">展开简介与更多资料 ›</button>
                      </div>
                    </div>
                    ${renderFeaturedBoardHtml(items, activeCategory)}
                  </div>
                `
            : isEmptyMine
              ? renderMineEmptyStageHtml()
              : stageMarkup
        }
      </div>
    `;

    contentEl.querySelectorAll(".featured-board-thumb").forEach((img) => {
      img.addEventListener("error", () => {
        img.style.visibility = "hidden";
      }, { once: true });
    });
    const backdropEl = $("#featured-backdrop");
    if (backdropEl) {
      backdropEl.dataset.index = "0";
      backdropEl.dataset.src = "";
    }

    renderTopbarAndDock();
    if (isFeatured) {
      requestAnimationFrame(() => {
        const rail = $(".featured-rail");
        const active = rail?.querySelector(".featured-cat.active");
        if (!rail || !active) return;
        rail.scrollLeft =
          window.innerWidth > 1180
            ? 0
            : Math.max(0, active.offsetLeft - (rail.clientWidth - active.offsetWidth) / 2);
      });
    }

    if (!isEmptyStage) {
      bindCoverFlowGestures();
      const fallbackIdx = defaultDeckIndex(items.length);
      const savedIdx = state.savedPosByDeck[activeDeckPositionKey()];
      const startIdx = wrapIndex(savedIdx !== undefined ? savedIdx : fallbackIdx, items.length);
      startChoreography(animate ? choreo : "done", startIdx);
    } else {
      clearMountedStageCards();
      AmbientField.transitionTo(PALETTES.dune2, 900);
    }

    if (animate) {
      contentEl.classList.remove("entering");
      void contentEl.offsetWidth;
      contentEl.classList.add("entering");
      setTimeout(() => contentEl.classList.remove("entering"), 1200);
    }
    if (isMikanTab) ensureMikanBrowseLoaded();
  }

  function bindCoverFlowGestures() {
    const viewport = $("#cf-viewport");
    if (!viewport) return;

    viewport.addEventListener(
      "wheel",
      (e) => {
        if (state.drawerMode || dialogEl.open || playlistDialog?.open) return;
        const dominant = Math.abs(e.deltaX) >= Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
        if (Math.abs(dominant) < 1.5) return;
        e.preventDefault();

        const p = state.phys;
        const isDiscreteWheel = e.deltaMode === 1 || (Math.abs(e.deltaX) === 0 && Math.abs(e.deltaY) >= 48);

        if (isDiscreteWheel && !p.wheelSnapTimer) {
          const step = dominant > 0 ? 1 : -1;
          p.target = clampTargetIfNonCircular(Math.round(p.target) + step);
          wakePhysics();
          p.wheelSnapTimer = setTimeout(() => {
            p.wheelSnapTimer = null;
          }, 95);
          return;
        }

        const cardDelta = clamp(dominant / 230, -1.25, 1.25);
        p.target = clampTargetIfNonCircular(p.target + cardDelta);
        wakePhysics();

        if (p.wheelSnapTimer) clearTimeout(p.wheelSnapTimer);
        p.wheelSnapTimer = setTimeout(() => {
          p.wheelSnapTimer = null;
          const projected = p.target + clamp(p.vel * 0.08, -0.45, 0.45);
          p.target = clampTargetIfNonCircular(Math.round(projected));
          wakePhysics();
        }, 130);
      },
      { passive: false }
    );

    viewport.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || state.drawerMode || dialogEl.open || playlistDialog?.open) return;
      const now = performance.now();
      if (state.phys.wheelSnapTimer) {
        clearTimeout(state.phys.wheelSnapTimer);
        state.phys.wheelSnapTimer = null;
      }
      state.drag = {
        pointerId: e.pointerId,
        startX: e.clientX,
        startY: e.clientY,
        anchorPos: state.phys.pos,
        dragging: false,
        samples: [{ x: e.clientX, t: now }],
      };
    });

    viewport.addEventListener("pointermove", (e) => {
      const dr = state.drag;
      if (!dr || e.pointerId !== dr.pointerId) return;
      const dx = e.clientX - dr.startX;
      const dy = e.clientY - dr.startY;
      const now = performance.now();

      if (!dr.dragging) {
        if (Math.abs(dx) > 7 && Math.abs(dx) > Math.abs(dy) * 1.1) {
          dr.dragging = true;
          state.phys.isDragging = true;
          viewport.classList.add("is-dragging");
          try {
            viewport.setPointerCapture(e.pointerId);
          } catch {
            // 忽略捕获异常
          }
        } else {
          return;
        }
      }

      dr.samples.push({ x: e.clientX, t: now });
      while (dr.samples.length > 6 && now - dr.samples[0].t > 95) {
        dr.samples.shift();
      }

      const pxPerCard = window.innerWidth <= 600 ? 155 : 215;
      let nextTarget = dr.anchorPos - dx / pxPerCard;
      const items = currentDeckItems();
      if (items.length > 0 && items.length < 8) {
        if (nextTarget < 0) nextTarget *= 0.32;
        else if (nextTarget > items.length - 1) {
          nextTarget = items.length - 1 + (nextTarget - (items.length - 1)) * 0.32;
        }
      }
      state.phys.target = nextTarget;
      wakePhysics();
    });

    const finishPointerDrag = (e) => {
      const dr = state.drag;
      if (!dr || (e.pointerId !== undefined && e.pointerId !== dr.pointerId)) return;
      state.drag = null;
      viewport.classList.remove("is-dragging");

      if (!dr.dragging) return;
      state.phys.isDragging = false;
      state.suppressClickUntil = performance.now() + 260;

      const now = performance.now();
      const first = dr.samples[0];
      const last = dr.samples[dr.samples.length - 1];
      const dtSec = Math.max(0.016, (now - first.t) / 1000);
      const pxPerCard = window.innerWidth <= 600 ? 155 : 215;
      const vxCards = dtSec < 0.18 ? -(last.x - first.x) / pxPerCard / dtSec : 0;
      const clampedVx = clamp(vxCards, -9, 9);

      state.phys.vel = clampedVx;
      const throwDelta = clamp(clampedVx * 0.22, -3, 3);
      const snapped = Math.round(state.phys.pos + throwDelta);
      state.phys.target = clampTargetIfNonCircular(snapped);
      wakePhysics();
    };

    viewport.addEventListener("pointerup", finishPointerDrag);
    viewport.addEventListener("pointercancel", finishPointerDrag);
    if (state._globalDragCleanup) {
      window.removeEventListener("pointerup", state._globalDragCleanup);
      window.removeEventListener("blur", state._globalDragCleanup);
    }
    state._globalDragCleanup = (ev) => finishPointerDrag(ev || {});
    window.addEventListener("pointerup", state._globalDragCleanup);
    window.addEventListener("blur", state._globalDragCleanup);

    viewport.addEventListener("click", (e) => {
      if (performance.now() < state.suppressClickUntil) return;
      let cardEl = e.target.closest(".cf-card");
      if (!cardEl && typeof e.clientX === "number") {
        let bestZ = -1;
        for (const entry of state.phys.mountedByVIdx.values()) {
          const el = entry.el;
          if (!el || parseFloat(el.style.opacity || "0") < 0.08) continue;
          const r = el.getBoundingClientRect();
          if (e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom) {
            const z = parseInt(el.style.zIndex || "0", 10) || 0;
            if (z > bestZ) {
              bestZ = z;
              cardEl = el;
            }
          }
        }
      }
      if (!cardEl) return;
      const clickedVIdx = Number(cardEl.dataset.vidx);
      if (Number.isNaN(clickedVIdx)) return;

      const dist = clickedVIdx - state.phys.pos;
      if (Math.abs(dist) > 0.36) {
        state.phys.target = clampTargetIfNonCircular(clickedVIdx);
        wakePhysics();
        return;
      }
      cueCenterFilm();
    });
  }

  function cueCenterFilm() {
    const items = currentDeckItems();
    if (!items.length) return;
    const rounded = Math.round(state.phys.pos);
    const idx = items.length >= 8 ? wrapIndex(rounded, items.length) : clamp(rounded, 0, items.length - 1);
    const item = items[idx];
    if (!item) return;
    const q = item.searchQuery || cleanMovieTitle(item.title);
    state.searchTarget = currentFeaturedDownloadTarget();
    state.returnToSheet = null;
    if (searchInput) {
      searchInput.value = q;
      state.searchFilledFromCard = true;
      syncSearchInputDecor();
    }
    runSearch(q);
  }

  window.addEventListener("resize", () => {
    if (state.view === "home") renderStageFrame();
  });

  /* ---------- 丝滑进出浮层抽屉（保滚动位置刷新 + 返回列表闭环） ---------- */

  function renderWatchlistFilterTopInnerHtml(d) {
    const wl = d?.watchlist || [];
    const sub = d?.douban;
    if (!sub) return "";
    const baselineCount = wl.filter((w) => w.status === "baseline" || w.status === "needs_review").length;
    const watchAllBtn =
      baselineCount > 0
        ? `<button type="button" class="text-link" data-action="watch-all-baseline">全部纳入追更 (${baselineCount})</button>`
        : "";
    return `
      <span class="help">${esc(doubanDisplayName(sub))} · ${formatRelativeTime(sub.last_poll)} · 共 ${wl.length} 部</span>
      <div class="row-actions">
        ${watchAllBtn}
        <button type="button" class="text-link" data-action="sync-douban" data-sid="${esc(sub.id)}">立即同步</button>
        <button type="button" class="text-link muted" data-action="open-settings-douban">设置</button>
      </div>
    `;
  }

  function updateDrawerHtmlPreservingScroll(html) {
    const activeFilter = document.activeElement?.id === "sheet-filter-input";
    if (
      activeFilter &&
      state.drawerMode === "sheet" &&
      (state.data?.mode !== "xunlei" || state.sheetTab !== "tasks") &&
      state.data?.douban &&
      !state.data?.demo_mode
    ) {
      if (state.isFilterComposing) {
        state.pendingSheetRefresh = true;
        return;
      }
      // 原地更新列表与顶部计数栏，绝不销毁聚焦中的 <input> 节点防止 iOS Safari 软键盘塌陷收起
      const slot = $("#sheet-list-slot", drawerContent);
      const topBar = $(".sheet-filter-top", drawerContent);
      if (slot) {
        slot.innerHTML = renderWatchlistRowsHtml(false);
        if (topBar) topBar.innerHTML = renderWatchlistFilterTopInnerHtml(state.data);
        const inp = $("#sheet-filter-input", drawerContent);
        if (inp) {
          inp.placeholder = `在 ${(state.data.watchlist || []).length} 部想看片单中快速搜索片名或年份...`;
        }
        return;
      }
    }

    const oldBody = $(".drawer-body", drawerContent);
    const prevScroll = oldBody ? oldBody.scrollTop : 0;
    const selStart = activeFilter ? document.activeElement.selectionStart : null;
    const selEnd = activeFilter ? document.activeElement.selectionEnd : null;

    drawerContent.innerHTML = html;

    const newBody = $(".drawer-body", drawerContent);
    if (newBody && prevScroll > 0) {
      newBody.scrollTop = prevScroll;
    }
    if (activeFilter) {
      const nextInput = $("#sheet-filter-input", drawerContent);
      if (nextInput) {
        nextInput.focus({ preventScroll: true });
        if (selStart !== null && selEnd !== null) {
          try {
            nextInput.setSelectionRange(selStart, selEnd);
          } catch {
            // 忽略不支持的光标设置
          }
        }
      }
    }
  }

  function openDrawerWithMode(mode, html, { historyDepth = 1 } = {}) {
    if (state.drawerClosingTimer) {
      clearTimeout(state.drawerClosingTimer);
      state.drawerClosingTimer = null;
    }
    drawerBackdrop.classList.remove("is-closing");
    state.drawerMode = mode;
    drawerContent.innerHTML = html;
    drawerBackdrop.hidden = false;
    pushOverlayHistory(historyDepth);
    syncOverlayBackdropState();
  }

  function cancelActiveSearch() {
    state.searchSeq += 1;
    if (state.searchAbort) {
      state.searchAbort.abort();
      state.searchAbort = null;
    }
    if (state.prewarmAbort) {
      state.prewarmAbort.abort();
      state.prewarmAbort = null;
    }
    state.waitingCopyRids.clear();
    state.searching = false;
  }

  function clearAutoFilledSearchIfNeeded() {
    if (state.searchFilledFromCard && searchInput) {
      searchInput.value = "";
      state.searchFilledFromCard = false;
      syncSearchInputDecor();
    }
  }

  function restoreSheetFromSearch({ fromPopstate = false } = {}) {
    const snap = state.returnToSheet;
    state.returnToSheet = null;
    cancelActiveSearch();
    clearAutoFilledSearchIfNeeded();
    if (!fromPopstate && state.overlayDepth > 1) {
      popOverlayHistoryTo(1);
    }
    state.sheetTab = snap?.tab || "watchlist";
    state.sheetFilter = snap?.filter || "";
    state.drawerMode = "sheet";
    drawerContent.innerHTML = renderSheetDrawerHtml(false);
    const body = $(".drawer-body", drawerContent);
    if (body && snap?.scrollTop) {
      body.scrollTop = snap.scrollTop;
    }
    syncOverlayBackdropState();
  }

  function closeDrawer({ fromPopstate = false, keepHistory = false } = {}) {
    if (!state.drawerMode && drawerBackdrop.hidden) return;
    const wasSearch = state.drawerMode === "search";
    if (wasSearch) {
      cancelActiveSearch();
      clearAutoFilledSearchIfNeeded();
    }
    state.returnToSheet = null;
    state.drawerMode = "";
    const hasOpenDialog = Boolean(
      (dialogEl.open && !state.dialogClosing) || backgroundDetailDialog?.open
    );
    if (!fromPopstate && !keepHistory && state.overlayDepth > 0 && !hasOpenDialog) {
      popOverlayHistoryTo(0);
    }
    syncOverlayBackdropState();
    drawerBackdrop.classList.add("is-closing");
    if (state.drawerClosingTimer) clearTimeout(state.drawerClosingTimer);
    state.drawerClosingTimer = setTimeout(() => {
      drawerBackdrop.classList.remove("is-closing");
      drawerBackdrop.hidden = true;
      drawerContent.innerHTML = "";
      state.drawerClosingTimer = null;
    }, 330);
  }

  function getProcessedSearchItems() {
    const res = state.searchResults;
    const itemsAll = res?.items || [];
    const seenKeys = new Set();
    const deduped = [];
    for (const it of itemsAll) {
      if (it?.magnet && !it.info_hash) {
        const h = extractMagnetHash(it.magnet);
        if (h) it.info_hash = h;
      }
      const k = (it.info_hash || it.ref || it.path || `${it.name || it.title}|${it.size || ""}` || it.id || "")
        .trim()
        .toLowerCase();
      if (!k || seenKeys.has(k)) continue;
      seenKeys.add(k);
      deduped.push(it);
    }
    const sorted = sortSearchItems(deduped, state.query, state.searchSort);
    const filtered = sorted.filter((it) => {
      const r = effectiveResolution(it);
      const name = `${it.name || ""} ${it.title || ""}`;
      if (state.filterRes === "2160" && r < 2160) return false;
      if (state.filterRes === "1080" && !(r >= 1080 && r < 2160)) return false;
      if (state.filterFeature === "hdr" && !/\bHDR\b|HDR10|HLG/i.test(name)) return false;
      if (state.filterFeature === "dolby" && !/杜比视界|dolby\s*vision|\bdovi\b|\bdv\b/i.test(name)) return false;
      if (state.filterFeature === "subtitle" && !/中文字幕|中字|简繁|双语|国英|国粤|中英|chs|cht/i.test(name)) return false;
      const size = parseSizeBytes(it);
      if (state.filterSize === "small" && !(size > 0 && size <= 4 * 1024 ** 3)) return false;
      if (state.filterSize === "medium" && !(size > 4 * 1024 ** 3 && size <= 15 * 1024 ** 3)) return false;
      if (state.filterSize === "large" && !(size > 15 * 1024 ** 3)) return false;
      const seeders = knownCount(it.seeders);
      const minSeeders = state.filterSeeds === "all" ? 0 : Number(state.filterSeeds) || 0;
      if (minSeeders > 0 && (seeders === null || seeders < minSeeders)) return false;
      if (state.hideUnknownSeeds && seeders === null) return false;
      return true;
    });
    return { deduped: sorted, filtered };
  }

  async function refreshSearchSeedStats(seq) {
    const items = state.searchResults?.items || [];
    const hashes = [
      ...new Set(
        items
          .map((it) => String(it.info_hash || "").toLowerCase())
          .filter((hash) => /^[0-9a-f]{40}$/.test(hash))
      ),
    ].slice(0, 18);
    const missing = hashes.filter(
      (hash) => !state.torrentStats.has(hash) && !state.torrentStatsPending.has(hash)
    );
    if (!missing.length) return;
    missing.forEach((hash) => state.torrentStatsPending.add(hash));
    try {
      const payload = await api("/api/torrent/stats", {
        method: "POST",
        body: { info_hashes: missing },
      });
      const stats = payload?.stats && typeof payload.stats === "object" ? payload.stats : {};
      for (const hash of missing) {
        const stat = stats[hash];
        state.torrentStats.set(hash, stat || null);
        if (!stat) continue;
        for (const it of items) {
          if (String(it.info_hash || "").toLowerCase() !== hash) continue;
          if (it.seeders === null || it.seeders === undefined) it.seeders = Number(stat.seeders) || 0;
          if (it.leechers === null || it.leechers === undefined) it.leechers = Number(stat.leechers) || 0;
          if (stat.source) it.seed_source = String(stat.source);
        }
      }
      if (seq === state.searchSeq && state.drawerMode === "search") {
        drawerContent.innerHTML = renderSearchDrawerHtml(false);
        prewarmVisibleSearchMagnets(state.searchSeq);
      }
    } catch {
      // Keep "unknown" on transient failures; the next search retries.
    } finally {
      missing.forEach((hash) => state.torrentStatsPending.delete(hash));
    }
  }

  function searchFavoriteSummary(item) {
    const parts = [];
    if (item.filterRes === "2160") parts.push("4K");
    if (item.filterRes === "1080") parts.push("1080P");
    if (item.filterFeature === "hdr") parts.push("HDR");
    if (item.filterFeature === "dolby") parts.push("杜比视界");
    if (item.filterFeature === "subtitle") parts.push("中文字幕");
    if (item.filterSize === "small") parts.push("≤4GB");
    if (item.filterSize === "medium") parts.push("4–15GB");
    if (item.filterSize === "large") parts.push(">15GB");
    if (item.filterSeeds !== "all") parts.push(`做种≥${item.filterSeeds}`);
    if (item.hideUnknownSeeds) parts.push("隐藏做种未知");
    if (item.searchSort === "seeders") parts.push("做种优先");
    if (item.searchSort === "size_desc") parts.push("体积降序");
    if (item.searchSort === "size_asc") parts.push("体积升序");
    if (item.searchSort === "newest") parts.push("最新发布");
    return parts.join(" · ") || "默认筛选";
  }

  function renderSearchSavedRowsHtml() {
    const history = state.searchHistory || [];
    const favorites = state.searchFavorites || [];
    let html = "";
    if (history.length) {
      html += `
        <div class="search-filter-row search-saved-row">
          <span class="search-filter-label">历史</span>
          ${history
            .map(
              (query) =>
                `<button type="button" class="filter-chip" data-action="search-history" data-query="${esc(query)}" title="${esc(query)}">${esc(query)}</button>`
            )
            .join("")}
          <button type="button" class="text-link muted search-saved-clear" data-action="search-history-clear">清空历史</button>
        </div>`;
    }
    if (favorites.length) {
      html += `
        <div class="search-filter-row search-saved-row">
          <span class="search-filter-label">收藏</span>
          ${favorites
            .map(
              (item, index) => `
                <span class="search-favorite-chip">
                  <button type="button" class="filter-chip" data-action="search-favorite-apply" data-index="${index}" title="${esc(searchFavoriteSummary(item))}">★ ${esc(item.query)}</button>
                  <button type="button" class="search-favorite-remove" data-action="search-favorite-remove" data-index="${index}" aria-label="移除收藏条件" title="移除">×</button>
                </span>`
            )
            .join("")}
          <button type="button" class="text-link muted search-saved-clear" data-action="search-favorites-clear">清空收藏</button>
        </div>`;
    }
    return html;
  }

  function renderSearchBatchBarHtml(filtered) {
    if (!filtered.length) return "";
    const selected = filtered.filter((item) => state.selectedSearchRids.has(item.id));
    const allSelected = selected.length === filtered.length;
    return `
      <div class="search-batch-bar">
        <label class="search-batch-check">
          <input type="checkbox" data-search-select-all ${allSelected ? "checked" : ""} />
          <span>全选</span>
        </label>
        <span class="help">已选 ${selected.length} 条</span>
        <button type="button" class="ghost btn-sm" data-action="search-batch-copy" ${selected.length ? "" : "disabled"}>复制选中磁力</button>
        <button type="button" class="ghost btn-sm" data-action="search-batch-playlist" ${selected.length ? "" : "disabled"}>批量存片单</button>
        ${
          selected.length
            ? `<button type="button" class="text-link muted" data-action="search-batch-clear">取消选择</button>`
            : ""
        }
      </div>`;
  }

  function renderSearchDrawerHtml(animateRows = false) {
    const res = state.searchResults;
    const headTitle = `“${esc(state.query)}” 的高清片源`;
    const buerchenUrl = `https://buerchen.top/s/${encodeURIComponent(String(state.query || "").trim())}.html`;
    const backBtnHtml = state.returnToSheet
      ? `<button type="button" class="drawer-back-btn" data-action="back-to-sheet">‹ 返回列表</button>`
      : "";

    if (state.searching) {
      return `
        <div class="drawer-head">
          <div class="drawer-head-left">
            ${backBtnHtml}
            <h2 class="drawer-title" id="drawer-title">${headTitle}</h2>
            <span class="drawer-sub">正在检索全网 4K / 1080P 片源...</span>
          </div>
          <button type="button" class="icon-close" data-action="close-drawer" aria-label="关闭搜索结果">×</button>
        </div>
        <div class="drawer-body">
          <div class="empty-row">正在连接云端片源网关查找高清版本，请稍候...</div>
        </div>
      `;
    }

    const mode = state.data?.mode || "magnet";
    const drive = state.data?.drive;
    const activeDriveLabel = drive?.kind === "cd2" ? "CD2" : "迅雷";
    const { deduped, filtered } = getProcessedSearchItems();
    const { byId: tasksById, byHash: tasksByHash } = taskMaps();

    const rows = filtered
      .map((it) => {
        const resLabel = formatRes(effectiveResolution(it));
        const sz = formatBytes(it.size) || extractSizeFromName(it.name);
        const featTags = extractFeatureTags(it.name);
        const knownMag =
          getCachedMagnetSync(it.id) || (it.magnet && String(it.magnet).startsWith("magnet:?") ? it.magnet : "");

        const badges = [];
        if (resLabel === "4K") {
          badges.push(`<span class="badge gold">4K UHD</span>`);
        } else if (resLabel) {
          badges.push(`<span class="badge blue">${esc(resLabel)}</span>`);
        }
        for (const tg of featTags) {
          badges.push(`<span class="badge ${tg.cls ? esc(tg.cls) : ""}">${esc(tg.text)}</span>`);
        }
        if (sz) badges.push(`<span class="num">${esc(sz)}</span>`);
        if (it.year) badges.push(`<span class="num">${esc(it.year)}</span>`);
        if (it.indexer) badges.push(`<span class="badge">${esc(it.indexer)}</span>`);
        const seeders = knownCount(it.seeders);
        const leechers = knownCount(it.leechers);
        if (seeders !== null) {
          const tone = seeders === 0 ? "danger" : seeders < 10 ? "warn" : "ok";
          const label = seeders === 0 ? "无做种" : `做种 ${seeders}`;
          const seedTitle = it.seed_source
            ? `公开 Tracker（${it.seed_source}）实时抓取，仅供参考`
            : "Prowlarr 返回的当前做种人数";
          badges.push(
            `<span class="badge quality ${tone}" title="${esc(seedTitle)}">${label}</span>`
          );
        } else {
          badges.push(
            `<span class="badge quality unknown" title="当前来源没有返回做种人数，无法判断下载速度">做种未知</span>`
          );
        }
        if (leechers !== null) {
          badges.push(
            `<span class="badge quality" title="当前下载或等待中的用户数">下载中 ${leechers}</span>`
          );
        }
        const trackerCount = magnetTrackerCount(knownMag);
        if (knownMag) {
          badges.push(
            `<span class="badge quality${trackerCount > 0 ? "" : " unknown"}" title="磁力链包含的 Tracker 数量，0 表示只能依赖 DHT 等节点发现">Tracker ${trackerCount}</span>`
          );
        }
        const hash = it.info_hash || (knownMag ? extractMagnetHash(knownMag) : "");
        if (hash && !it.info_hash) it.info_hash = hash;

        const mappedTaskId = state.taskByRid.get(it.id);
        const matchedTask =
          (hash && tasksByHash.get(hash)) || (mappedTaskId && tasksById.get(mappedTaskId)) || null;

        let primaryBtn = "";
        let secondaryBtn = "";
        const magAttr = knownMag ? ` data-magnet="${esc(knownMag)}"` : "";
        const isWaitingCopy = state.waitingCopyRids.has(it.id);
        const copyBtnCls = isWaitingCopy && knownMag ? " is-ready-copy" : "";
        const copyBtnLabel = isWaitingCopy ? (knownMag ? "点此复制" : "获取中…") : "复制磁力";
        const copyBtnDisabled = isWaitingCopy && !knownMag ? " disabled" : "";

        if (mode === "xunlei") {
          if (matchedTask && matchedTask.status === "completed") {
            primaryBtn = `<span class="badge ok">已入库${esc(activeDriveLabel)}</span>`;
          } else if (
            matchedTask &&
            ["queued", "submitting", "submitted", "downloading", "downloaded"].includes(matchedTask.status)
          ) {
            const pct = matchedTask.status === "downloading" ? ` ${Math.round(matchedTask.progress || 0)}%` : "";
            primaryBtn = `<span class="badge blue num">正在nas下载${pct}</span>`;
          } else if (drive?.id) {
            primaryBtn = `<button type="button" class="primary btn-sm" data-action="save-drive" data-rid="${esc(it.id)}" data-downloader="${esc(drive.id)}">nas下载</button>`;
          } else {
            primaryBtn = `<button type="button" class="primary btn-sm" data-action="open-xunlei-bind">连接迅雷</button>`;
          }
          secondaryBtn = `<button type="button" class="text-link muted${copyBtnCls}" data-action="copy-magnet" data-rid="${esc(it.id)}" data-orig-label="复制磁力"${magAttr}${copyBtnDisabled}>${copyBtnLabel}</button>`;
        } else {
          primaryBtn = `<button type="button" class="primary btn-sm${copyBtnCls}" data-action="copy-magnet" data-rid="${esc(it.id)}" data-orig-label="复制磁力"${magAttr}${copyBtnDisabled}>${copyBtnLabel}</button>`;
          secondaryBtn = `<button type="button" class="text-link" data-action="xunlei-download" data-rid="${esc(it.id)}"${magAttr}>迅雷下载 ›</button>`;
        }

        const displayTitle = formatSearchDisplayTitle(it);
        return `
          <li class="row-item" data-row-rid="${esc(it.id)}">
            <label class="search-select-box" title="选择此片源">
              <input type="checkbox" data-search-select="${esc(it.id)}" ${state.selectedSearchRids.has(it.id) ? "checked" : ""} aria-label="选择 ${esc(displayTitle)}" />
            </label>
            <div class="row-main">
              <div class="row-title">${esc(displayTitle)}</div>
              <div class="row-sub">${badges.join("")}</div>
            </div>
            <div class="row-actions">${primaryBtn}${secondaryBtn}<button type="button" class="text-link muted" data-action="playlist-pick" data-title="${esc(cleanMovieTitle(it.title || state.query))}" data-year="${esc(it.year || "")}" data-poster="" data-query="${esc(cleanMovieTitle(it.title || state.query))}">存片单</button></div>
          </li>
        `;
      })
      .join("");

    const errors = res?.errors || [];
    const errBanner = errors.length
      ? `<div class="help error">${esc(errors.map((e) => `${e.source}：${e.message}`).join("；"))}</div>`
      : "";

    let emptyHtml = "";
    const hasActiveFilters =
      state.filterRes !== "all" ||
      state.filterFeature !== "all" ||
      state.filterSize !== "all" ||
      state.filterSeeds !== "all" ||
      state.hideUnknownSeeds;
    if (!rows) {
      if (errors.length > 0 && deduped.length === 0) {
        emptyHtml = `<div class="empty-row"><span>暂时无法获取片源，请稍后重试。</span><div class="empty-actions"><button type="button" class="ghost btn-sm" data-action="retry-search">重新搜索</button><button type="button" class="primary btn-sm" data-action="search-monitor">自动盯片</button></div></div>`;
      } else if (deduped.length > 0 && hasActiveFilters) {
        emptyHtml = `<div class="empty-row"><span>当前筛选条件下没有匹配片源，可清除筛选查看全部版本。</span><button type="button" class="ghost btn-sm" data-action="search-clear-filters">清除筛选 (${deduped.length})</button></div>`;
      } else {
        emptyHtml = `<div class="empty-row"><span>未找到相关高清片源，试试更简短的中文片名或英文原名。</span><div class="empty-actions"><button type="button" class="ghost btn-sm" data-action="retry-search">忽略缓存并重搜</button><button type="button" class="primary btn-sm" data-action="search-monitor">自动盯片</button></div></div>`;
      }
    }

    const bestItem = filtered[0] || null;
    const seedKnownCount = filtered.filter((it) => knownCount(it.seeders) !== null).length;
    const unknownSeedCount = filtered.length - seedKnownCount;
    const seedStatsPending = state.torrentStatsPending.size > 0;
    const qualityHint =
      unknownSeedCount > 0
        ? `<div class="search-quality-note">${
            seedStatsPending ? '<span class="search-seed-loading">正在后台查询做种数…</span> ' : ""
          }${
            seedKnownCount > 0
              ? `${seedKnownCount} 条已获取做种数据；其余 ${unknownSeedCount} 条未查到做种数。`
              : seedStatsPending
                ? ""
                : `当前 ${unknownSeedCount} 条来源均未提供做种数。`
          }接入 Prowlarr 可提高做种数据覆盖率，并查看下载中人数。</div>`
        : "";
    return `
      <div class="drawer-head">
        <div class="drawer-head-left">
          ${backBtnHtml}
          <h2 class="drawer-title" id="drawer-title">${headTitle}</h2>
          <span class="drawer-sub num">共 ${filtered.length} 条可用源</span>
        </div>
        <div class="drawer-head-right">
          <div class="segmented compact" role="tablist" aria-label="画质筛选">
            <button type="button" class="${state.filterRes === "all" ? "active" : ""}" data-action="filter-res" data-res="all">全部</button>
            <button type="button" class="${state.filterRes === "2160" ? "active" : ""}" data-action="filter-res" data-res="2160">4K</button>
            <button type="button" class="${state.filterRes === "1080" ? "active" : ""}" data-action="filter-res" data-res="1080">1080P</button>
          </div>
          <button type="button" class="ghost btn-sm" data-action="search-monitor" title="加入自建片单并自动盯片">自动盯片</button>
          <button type="button" class="ghost btn-sm" data-action="search-favorite-toggle" title="收藏当前关键词、筛选和排序">${searchFavoriteActive() ? "★ 已收藏条件" : "☆ 收藏条件"}</button>
          <button type="button" class="ghost btn-sm" data-action="search-best" ${bestItem ? "" : "disabled"} title="按当前筛选与排序自动选择最佳片源">★ 一键最佳</button>
        </div>
        <button type="button" class="icon-close" data-action="close-drawer" aria-label="关闭">×</button>
      </div>
      <div class="drawer-body">
        ${errBanner}
        ${renderSearchBatchBarHtml(filtered)}
        <div class="search-filter-panel">
          ${renderSearchSavedRowsHtml()}
          <div class="search-filter-row">
            <span class="search-filter-label">特性</span>
            ${[
              ["all", "全部"],
              ["hdr", "HDR"],
              ["dolby", "杜比视界"],
              ["subtitle", "中文字幕"],
            ]
              .map(
                ([value, label]) =>
                  `<button type="button" class="filter-chip ${state.filterFeature === value ? "active" : ""}" data-action="filter-feature" data-feature="${value}">${label}</button>`
              )
              .join("")}
            <a class="ghost btn-sm buerchen-open" href="${esc(buerchenUrl)}" target="_blank" rel="noopener noreferrer">在不二资源搜索中打开 ↗</a>
          </div>
          <div class="search-filter-row">
            <span class="search-filter-label">体积</span>
            ${[
              ["all", "全部"],
              ["small", "≤ 4GB"],
              ["medium", "4–15GB"],
              ["large", "> 15GB"],
            ]
              .map(
                ([value, label]) =>
                  `<button type="button" class="filter-chip ${state.filterSize === value ? "active" : ""}" data-action="filter-size" data-size="${value}">${label}</button>`
              )
              .join("")}
          </div>
          <div class="search-filter-row">
            <span class="search-filter-label">做种</span>
            ${[
              ["all", "全部"],
              ["10", "≥ 10"],
              ["30", "≥ 30"],
              ["100", "≥ 100"],
            ]
              .map(
                ([value, label]) =>
                  `<button type="button" class="filter-chip ${String(state.filterSeeds) === value ? "active" : ""}" data-action="filter-seeds" data-seeds="${value}">${label}</button>`
              )
              .join("")}
            <button type="button" class="filter-chip ${state.hideUnknownSeeds ? "active" : ""}" data-action="toggle-seed-unknown">隐藏做种未知</button>
          </div>
          <div class="search-filter-row">
            <span class="search-filter-label">排序</span>
            ${[
              ["smart", "智能推荐"],
              ["seeders", "做种优先"],
              ["size_desc", "体积从大到小"],
              ["size_asc", "体积从小到大"],
              ["newest", "最新发布"],
            ]
              .map(
                ([value, label]) =>
                  `<button type="button" class="filter-chip ${state.searchSort === value ? "active" : ""}" data-action="search-sort" data-sort="${value}">${label}</button>`
              )
              .join("")}
          </div>
          ${qualityHint}
          ${bestItem ? `<div class="search-best-line">当前筛选下最佳：<strong>${esc(formatSearchDisplayTitle(bestItem))}</strong></div>` : ""}
        </div>
        ${rows ? `<ul class="row-list ${animateRows ? "stagger-in" : ""}">${rows}</ul>` : emptyHtml}
      </div>
    `;
  }

  function renderWatchlistRowsHtml(animateRows = false) {
    const d = state.data;
    if (!d) return "";
    const wl = d.watchlist || [];
    const sub = d.douban;
    const isXunleiMode = d.mode === "xunlei";
    const kw = state.sheetFilter.trim().toLowerCase();
    const filteredWl = kw
      ? wl.filter(
          (w) =>
            String(w.title || "").toLowerCase().includes(kw) ||
            String(w.year || "").includes(kw)
        )
      : wl;
    const { byId, byCleanTitle } = taskMaps();

    if (!filteredWl.length) {
      return `<div class="empty-row">${kw ? `没有匹配“${esc(state.sheetFilter.trim())}”的想看影片。` : "想看列表暂无影片。"}</div>`;
    }

    const rows = filteredWl
      .map((w) => {
        const clean = cleanMovieTitle(w.title);
        const linked =
          isXunleiMode && ((w.task_id && byId.get(w.task_id)) || byCleanTitle.get(clean.toLowerCase()));

        let badge = `<span class="badge">既往想看</span>`;
        let watchBtn = "";
        let extraBtn = `<button type="button" class="primary btn-sm" data-action="quick-search" data-title="${esc(clean)}">X_Cue 搜片</button>`;

        if (isXunleiMode && linked) {
          if (linked.status === "completed") {
            badge = `<span class="badge ok">已入库迅雷</span>`;
            extraBtn = `<button type="button" class="ghost btn-sm" data-action="quick-search" data-title="${esc(clean)}">重搜</button>`;
          } else if (["queued", "submitting", "submitted", "downloading", "downloaded"].includes(linked.status)) {
            badge = `<span class="badge blue">正在存迅雷</span>`;
            extraBtn = "";
          }
        } else if (w.status === "ready_magnet" && w.best_magnet) {
          const rTag = formatRes(w.best_resolution);
          badge = `<span class="badge ok">已找到${rTag ? ` ${rTag}` : "高清"}磁力</span>`;
          extraBtn = `<button type="button" class="primary btn-sm" data-action="copy-raw-magnet" data-magnet="${esc(w.best_magnet)}">复制磁力</button>`;
        } else if (w.status === "waiting" && sub?.enabled) {
          badge = `<span class="badge blue">自动追更中</span>`;
        } else if (w.status === "baseline" || w.status === "needs_review") {
          badge = `<span class="badge">既往想看</span>`;
          watchBtn = `<button type="button" class="ghost btn-sm" data-action="watch-item" data-wid="${esc(w.id)}">开启追更</button>`;
        }

        return `
          <li class="row-item">
            <div class="row-main">
              <div class="row-title">${esc(w.title)}</div>
              <div class="row-sub">${badge}${w.year ? `<span class="num">${esc(w.year)}</span>` : ""}</div>
            </div>
            <div class="row-actions">
              <button type="button" class="text-link muted" data-action="focus-on-stage" data-key="wl-${esc(w.id)}" data-wl-id="${esc(w.id)}" data-clean="${esc(clean.toLowerCase())}">舞台定位</button>
              <button type="button" class="text-link muted" data-action="playlist-pick" data-title="${esc(clean)}" data-year="${esc(w.year || "")}" data-poster="${esc(safePlaylistPoster(w.poster || ""))}" data-query="${esc(clean)}">存片单</button>
              ${watchBtn}
              ${extraBtn}
            </div>
          </li>
        `;
      })
      .join("");

    return `<ul class="row-list ${animateRows ? "stagger-in" : ""}">${rows}</ul>`;
  }

  async function loadXunleiRemoteTasks({ silent = false } = {}) {
    if (!state.data || state.data.demo_mode) return;
    const seq = ++state.xunleiTasksSeq;
    state.xunleiSelected.clear();
    if (!silent) {
      state.xunleiTasksLoading = true;
      state.xunleiTasksError = "";
      state.xunleiTasks = [];
      if (state.drawerMode === "sheet" && state.sheetTab === "xunlei") {
        drawerContent.innerHTML = renderSheetDrawerHtml(false);
      }
    }
    try {
      const res = await api("/api/xunlei/tasks");
      if (seq !== state.xunleiTasksSeq) return;
      state.xunleiTasks = Array.isArray(res?.tasks) ? res.tasks : [];
      state.xunleiTasksError = "";
    } catch (err) {
      if (seq !== state.xunleiTasksSeq) return;
      state.xunleiTasksError = sanitizeUserErrorMessage(err, "读取迅雷任务失败");
    } finally {
      if (seq === state.xunleiTasksSeq) {
        state.xunleiTasksLoading = false;
        if (state.drawerMode === "sheet" && state.sheetTab === "xunlei") {
          updateDrawerHtmlPreservingScroll(renderSheetDrawerHtml(false));
        }
      }
    }
  }

  async function loadXunleiDownloadDirs() {
    if (!state.data || state.data.demo_mode) return;
    const conn = (state.data.connections || []).find((c) => c.kind === "xunlei");
    if (!conn) {
      state.xunleiDirs = [];
      state.xunleiDirsConnectionId = "";
      return;
    }
    const seq = ++state.xunleiDirsSeq;
    state.xunleiDirsLoading = true;
    state.xunleiDirsError = "";
    try {
      const res = await api("/api/xunlei/download-dirs");
      if (seq !== state.xunleiDirsSeq) return;
      state.xunleiDirs = Array.isArray(res?.dirs) ? res.dirs : [];
      state.xunleiDirsConnectionId = conn.id;
    } catch (err) {
      if (seq !== state.xunleiDirsSeq) return;
      state.xunleiDirs = [];
      state.xunleiDirsConnectionId = conn.id;
      state.xunleiDirsError = sanitizeUserErrorMessage(err, "读取迅雷下载目录失败");
    } finally {
      if (seq === state.xunleiDirsSeq) {
        state.xunleiDirsLoading = false;
        // 下载确认框叠在设置弹窗之上时不要重绘底层设置，否则表单引用会失效。
        if (
          dialogEl.open &&
          !state.dialogClosing &&
          state.settingsMode === "xunlei" &&
          !downloadDialog?.open
        ) {
          renderSettingsDialog({ preserveDrafts: true });
        }
      }
    }
  }

  function renderXunleiRemoteRowsHtml() {
    return (state.xunleiTasks || [])
      .map((t) => {
        const status = t.status || "pending";
        let badgeClass = "badge";
        let badgeText = "等待中";
        if (status === "downloading") {
          badgeClass = "badge blue";
          badgeText = "下载中";
        } else if (status === "finished") {
          badgeClass = "badge ok";
          badgeText = "已完成";
        } else if (status === "error") {
          badgeClass = "badge danger";
          badgeText = "失败";
        } else if (status === "paused") {
          badgeClass = "badge";
          badgeText = "已暂停";
        }
        const pct = t.progress == null ? null : Math.max(0, Math.min(100, Math.round(Number(t.progress) || 0)));
        const size = formatBytes(t.file_size);
        const speed = status === "downloading" ? formatSpeed(t.speed_bps) : "";
        const eta = status === "downloading" ? formatEta(t.eta_seconds) : "";
        const target = t.folder_path || (t.real_path ? String(t.real_path).replace(/\/[^/]*$/, "") : "");
        const meta = [
          size ? `<span class="num">${esc(size)}</span>` : "",
          pct != null ? `<span class="num">${pct}%</span>` : "",
          speed ? `<span class="num">${esc(speed)}</span>` : "",
          eta ? `<span class="num">剩余 ${esc(eta)}</span>` : "",
        ]
          .filter(Boolean)
          .join("");
        const errorText =
          status === "error" && t.message
            ? `<span class="task-err-text">${esc(t.message)}</span>`
            : "";
        return `
          <li class="row-item">
            <label class="xunlei-task-check" title="选择此任务">
              <input type="checkbox" data-xunlei-select="${esc(t.id)}" ${state.xunleiSelected.has(t.id) ? "checked" : ""} aria-label="选择迅雷任务 ${esc(t.name || "未命名任务")}" />
            </label>
            <div class="row-main">
              <div class="row-title">${esc(t.name || "未命名任务")}</div>
              <div class="row-sub">
                <span class="${badgeClass}">${badgeText}</span>
                ${meta}
                <span>${esc(target || "迅雷默认下载目录")}</span>
              </div>
              ${errorText}
              ${pct != null ? `<progress class="task-progress" max="100" value="${pct}"></progress>` : ""}
            </div>
            <div class="row-actions">
              <button type="button" class="text-link danger" data-action="xunlei-task-delete" data-xid="${esc(t.id)}">删除</button>
            </div>
          </li>
        `;
      })
      .join("");
  }

  function renderSheetDrawerHtml(animateRows = false) {
    const d = state.data;
    if (!d) return "";
    const isXunleiMode = d.mode === "xunlei";
    const remoteTabAllowed =
      isXunleiMode && (d.connections || []).some((c) => c.kind === "xunlei" && c.enabled);
    const wl = d.watchlist || [];
    const tasks = (d.tasks || []).filter((t) => t.status !== "cancelled");
    if (!isXunleiMode && state.sheetTab === "tasks") {
      state.sheetTab = "watchlist";
    }
    if (state.sheetTab === "xunlei" && !remoteTabAllowed) {
      state.sheetTab = "watchlist";
    }
    const isWl = state.sheetTab === "watchlist" || !isXunleiMode;
    const isRemote = remoteTabAllowed && state.sheetTab === "xunlei";
    const sub = d.douban;

    let bodyHtml = "";
    if (isWl) {
      if (d.demo_mode) {
        bodyHtml = `
          <div class="empty-row">
            <span>当前为公开在线体验站（可直接搜片并复制 4K 磁力）。一行命令部署到你的电脑或飞牛 NAS 后，即可绑定豆瓣「想看」与 迅雷自动下载入库。</span>
            <button type="button" class="primary btn-sm" data-action="open-settings-douban">两分钟部署到本机</button>
          </div>
        `;
      } else if (!sub) {
        bodyHtml = `
          <div class="empty-row">
            <span>尚未绑定豆瓣账号，绑定后在豆瓣点“想看”即可自动追更。</span>
            <button type="button" class="primary btn-sm" data-action="open-settings-douban">绑定豆瓣账号</button>
          </div>
        `;
      } else {
        const baselineCount = wl.filter((w) => w.status === "baseline" || w.status === "needs_review").length;
        const watchAllBtn =
          baselineCount > 0
            ? `<button type="button" class="text-link" data-action="watch-all-baseline">全部纳入追更 (${baselineCount})</button>`
            : "";

        bodyHtml = `
          <div class="sheet-filter-bar">
            <div class="sheet-filter-top">
              <span class="help">${esc(doubanDisplayName(sub))} · ${formatRelativeTime(sub.last_poll)} · 共 ${wl.length} 部</span>
              <div class="row-actions">
                ${watchAllBtn}
                <button type="button" class="text-link" data-action="sync-douban" data-sid="${esc(sub.id)}">立即同步</button>
                <button type="button" class="text-link muted" data-action="open-settings-douban">设置</button>
              </div>
            </div>
            <input
              id="sheet-filter-input"
              class="input sheet-search-input"
              type="search"
              value="${esc(state.sheetFilter)}"
              placeholder="在 ${wl.length} 部想看片单中快速搜索片名或年份..."
              autocomplete="off"
              aria-label="过滤想看片单"
            />
          </div>
          <div id="sheet-list-slot">${renderWatchlistRowsHtml(animateRows)}</div>
        `;
      }
    } else if (isRemote) {
      const remoteRows = renderXunleiRemoteRowsHtml();
      const visibleIds = new Set((state.xunleiTasks || []).map((task) => task.id));
      const selectedCount = [...state.xunleiSelected].filter((id) => visibleIds.has(id)).length;
      const allSelected =
        visibleIds.size > 0 && [...visibleIds].every((id) => state.xunleiSelected.has(id));
      const errorHtml = state.xunleiTasksError
        ? `<div class="help error">${esc(state.xunleiTasksError)}</div>`
        : "";
      const refreshBar = `
        <div class="sheet-filter-top" style="margin-bottom:10px;">
          <span class="help">来自 NAS 官方迅雷客户端 · 当前客户端不支持远程暂停/继续，可批量删除</span>
          <div class="row-actions">
            <button type="button" class="text-link muted" data-action="xunlei-select-all">${allSelected ? "取消全选" : "全选"}</button>
            <button type="button" class="text-link danger" data-action="xunlei-batch-delete" ${selectedCount ? "" : "disabled"}>删除选中${selectedCount ? ` (${selectedCount})` : ""}</button>
            <button type="button" class="text-link" data-action="xunlei-tasks-refresh">刷新</button>
          </div>
        </div>
      `;
      if (state.xunleiTasksLoading && !remoteRows) {
        bodyHtml = `${refreshBar}${errorHtml}<div class="empty-row">正在读取迅雷任务…</div>`;
      } else if (!remoteRows) {
        bodyHtml = `${refreshBar}${errorHtml}<div class="empty-row">迅雷客户端当前没有下载任务。</div>`;
      } else {
        bodyHtml = `${refreshBar}${errorHtml}<ul class="row-list ${animateRows ? "stagger-in" : ""}">${remoteRows}</ul>`;
      }
    } else {
      const taskRows = tasks
        .map((t) => {
          let badge = `<span class="badge blue">排队中</span>`;
          let extra = "";
          let actions = "";
          let subInfoHtml = `<span>${esc(t.folder || t.message || "")}</span>`;

          if (t.status === "completed") {
            badge = `<span class="badge ok">已入库迅雷</span>`;
            actions = `
              <button type="button" class="text-link muted" data-action="focus-on-stage" data-key="task-${esc(t.id)}" data-clean="${esc(cleanMovieTitle(t.title).toLowerCase())}">舞台定位</button>
              <button type="button" class="text-link muted" data-action="task-delete" data-tid="${esc(t.id)}">移除记录</button>
            `;
          } else if (t.status === "downloading") {
            const pct = Math.max(0, Math.min(100, Math.round(t.progress || 0)));
            badge = `<span class="badge blue num">下载中 ${pct}%</span>`;
            extra = `<progress class="task-progress" max="100" value="${pct}"></progress>`;
          } else if (t.status === "submitted" || t.status === "downloaded" || t.status === "submitting") {
            badge = `<span class="badge blue">正在入库</span>`;
            subInfoHtml = `<span>${esc(t.message || t.folder || "")}</span>`;
          } else if (t.status === "failed") {
            badge = `<span class="badge danger">失败</span>`;
            // 优先醒目展示真实迅雷错误原因，不再被 t.folder 短路吞掉
            subInfoHtml = `<span class="task-err-text">${esc(t.message || "提交失败，请检查迅雷登录态、配额或连接地址")}</span>`;
            actions = `
              <button type="button" class="ghost btn-sm" data-action="task-retry" data-tid="${esc(t.id)}">重试</button>
              <button type="button" class="text-link danger" data-action="task-delete" data-tid="${esc(t.id)}">移除</button>
            `;
          } else if (t.status === "needs_review") {
            badge = `<span class="badge warn">待核对</span>`;
            subInfoHtml = `<span class="task-warn-text">${esc(t.message || "提交超时待核对")}</span>`;
            actions = `
              <button type="button" class="ghost btn-sm" data-action="task-retry-confirm" data-tid="${esc(t.id)}">确认重试</button>
              <button type="button" class="text-link danger" data-action="task-delete" data-tid="${esc(t.id)}">移除</button>
            `;
          } else if (t.status === "queued") {
            actions = `<button type="button" class="text-link muted" data-action="task-cancel" data-tid="${esc(t.id)}">取消</button>`;
          }
          return `
            <li class="row-item">
              <div class="row-main">
                <div class="row-title">${esc(cleanMovieTitle(t.title))}</div>
                <div class="row-sub">${badge}${extra}${subInfoHtml}</div>
              </div>
              <div class="row-actions">${actions}</div>
            </li>
          `;
        })
        .join("");

      const localQueued = tasks.filter((task) => task.status === "queued").length;
      const localFailed = tasks.filter((task) => task.status === "failed").length;
      const localDownloading = tasks.filter((task) => task.status === "downloading").length;
      const taskBar = `
        <div class="sheet-filter-top" style="margin-bottom:10px;">
          <span class="help">排队 ${localQueued} · 下载中 ${localDownloading} · 失败 ${localFailed} · 共 ${tasks.length} 条</span>
          <div class="row-actions">
            ${
              localFailed
                ? `<button type="button" class="text-link" data-action="tasks-retry-failed">重试失败 (${localFailed})</button>`
                : ""
            }
            ${
              localQueued
                ? `<button type="button" class="text-link danger" data-action="tasks-cancel-queued">取消全部排队 (${localQueued})</button>`
                : ""
            }
          </div>
        </div>`;
      bodyHtml = `${taskBar}${
        taskRows
          ? `<ul class="row-list ${animateRows ? "stagger-in" : ""}">${taskRows}</ul>`
          : `<div class="empty-row">暂无迅雷下载记录；搜到影片点“存迅雷”后会出现在这里。</div>`
      }`;
    }

    const headerTitle = isXunleiMode ? "我的片单与任务" : "我的想看片单";
    const tabsHtml = isXunleiMode
      ? `
        <div class="segmented compact" role="tablist">
          <button type="button" class="${isWl ? "active" : ""}" data-action="sheet-tab" data-tab="watchlist">豆瓣想看 (${wl.length})</button>
          <button type="button" class="${state.sheetTab === "tasks" ? "active" : ""}" data-action="sheet-tab" data-tab="tasks">迅雷下载 (${tasks.length})</button>
          ${
            remoteTabAllowed
              ? `<button type="button" class="${isRemote ? "active" : ""}" data-action="sheet-tab" data-tab="xunlei">迅雷任务${
                  state.xunleiTasks.length ? ` (${state.xunleiTasks.length})` : ""
                }</button>`
              : ""
          }
        </div>
      `
      : `<span class="drawer-sub num">${sub ? `共 ${wl.length} 部` : ""}</span>`;

    return `
      <div class="drawer-head">
        <div class="drawer-head-left">
          <h2 class="drawer-title" id="drawer-title">${headerTitle}</h2>
          ${tabsHtml}
        </div>
        <button type="button" class="icon-close" data-action="close-drawer" aria-label="关闭">×</button>
      </div>
      <div class="drawer-body">${bodyHtml}</div>
    `;
  }

  function openSearchDrawer(animateRows = false) {
    const depth = state.returnToSheet ? 2 : 1;
    openDrawerWithMode("search", renderSearchDrawerHtml(animateRows), { historyDepth: depth });
  }

  function openSheetDrawer(tab = "watchlist") {
    state.returnToSheet = null;
    state.sheetTab = state.data?.mode === "xunlei" ? tab : "watchlist";
    openDrawerWithMode("sheet", renderSheetDrawerHtml(true), { historyDepth: 1 });
    if (state.sheetTab === "xunlei") loadXunleiRemoteTasks();
  }

  function focusFeaturedIndex(rawIndex) {
    const items = currentDeckItems();
    if (!items.length || !Number.isFinite(rawIndex)) return;
    const len = items.length;
    const idx = wrapIndex(Math.trunc(rawIndex), len);
    if (len >= 8) {
      const base = Math.round(state.phys.pos);
      const current = wrapIndex(base, len);
      let delta = idx - current;
      if (delta > len / 2) delta -= len;
      else if (delta < -len / 2) delta += len;
      state.phys.target = base + delta;
    } else {
      state.phys.target = clampTargetIfNonCircular(idx);
    }
    wakePhysics();
  }

  function mikanQualityLabel(value) {
    if (value === "1080p_only") return "仅 1080P";
    if (value === "auto") return "最高画质优先";
    return "1080P 优先";
  }

  function renderMikanDrawerHtml() {
    const mikan = state.data?.mikan || {};
    const subscriptions = Array.isArray(mikan.subscriptions) ? mikan.subscriptions : [];
    const pollMinutes = Math.max(1, Math.round((Number(mikan.poll_interval) || 600) / 60));
    const globalAuto = mikan.auto_download !== false;
    const lastPoll = mikan.last_poll ? formatRelativeTime(mikan.last_poll) : "尚未检查";
    const downloaderNote = mikan.downloader_available
      ? `<span class="status-dot ok" aria-hidden="true"></span><span>下载器已连接</span>`
      : `<span class="status-dot warn" aria-hidden="true"></span><span>尚未连接迅雷或 CD2</span>`;
    const cards = subscriptions
      .map((sub) => {
        const latest = Array.isArray(sub.latest) ? sub.latest : [];
        const latestHtml = latest.length
          ? `<ul class="mikan-latest">${latest
              .map((item) => {
                const stateLabel = item.state === "downloaded" ? "已提交" : item.state === "waiting" ? "等待" : "已有";
                const badgeClass = item.state === "downloaded" ? "blue" : item.state === "waiting" ? "gold" : "";
                return `<li>
                  <a href="${esc(item.link)}" target="_blank" rel="noopener">${esc(item.title)}</a>
                  <span class="badge ${badgeClass}">${stateLabel}</span>
                </li>`;
              })
              .join("")}</ul>`
          : `<div class="help">暂未读取到 RSS 条目</div>`;
        const lastDownload = sub.last_download?.title
          ? `<div class="mikan-last-download">
              <span class="status-dot ok" aria-hidden="true"></span>
              <span>最近自动下载：${esc(sub.last_download.title)}</span>
              <span class="num">${esc(formatRelativeTime(sub.last_download.at))}</span>
            </div>`
          : "";
        const checked = sub.last_checked ? formatRelativeTime(sub.last_checked) : "未检查";
        const groupLabel = sub.subgroup_id
          ? sub.subgroup_name || `字幕组 #${sub.subgroup_id}`
          : "全部字幕组";
        return `
          <li class="mikan-card">
            <div class="mikan-card-head">
              <div class="mikan-card-title-wrap">
                <div class="mikan-card-title">${esc(sub.name || "Mikan 追番")}</div>
                <div class="help mikan-card-sub">${esc(groupLabel)} · 上次检查 ${esc(checked)} · ${sub.auto_download ? "自动下载开" : "自动下载关"}</div>
              </div>
              <div class="row-actions">
                <button type="button" class="text-link" data-action="mikan-toggle" data-sid="${esc(sub.id)}" data-auto="${sub.auto_download ? "1" : "0"}">${
                  sub.auto_download ? "暂停自动下载" : "恢复自动下载"
                }</button>
                <button type="button" class="text-link danger" data-action="mikan-delete" data-sid="${esc(sub.id)}">移除</button>
              </div>
            </div>
            ${sub.last_error ? `<div class="mikan-error">${esc(sub.last_error)}</div>` : ""}
            ${lastDownload}
            ${latestHtml}
            <div class="mikan-card-foot">
              <span>Mikan RSS</span>
              <a href="${esc(sub.rss_url)}" target="_blank" rel="noopener">查看源</a>
              <span>已自动提交 ${Number(sub.downloaded_count || 0)} 条</span>
            </div>
          </li>`;
      })
      .join("");
    return `
      <div class="drawer-head">
        <div class="drawer-head-left">
          <h2 class="drawer-title" id="drawer-title">追番 · Mikan</h2>
          <span class="drawer-sub">RSS 自动追更并提交到迅雷</span>
        </div>
        <button type="button" class="icon-close" data-action="close-drawer" aria-label="关闭">×</button>
      </div>
      <div class="drawer-body mikan-drawer-body">
        <div class="mikan-toolbar">
          <div class="mikan-status">
            ${downloaderNote}
            <span class="mikan-sep" aria-hidden="true">·</span>
            <span>清晰度 ${esc(mikanQualityLabel(mikan.quality_pref))}</span>
            <span class="mikan-sep" aria-hidden="true">·</span>
            <span>上次检查 ${esc(lastPoll)}</span>
          </div>
          <div class="mikan-toolbar-actions">
            <label class="toggle-inline" title="Mikan 追番自动下载总开关">
              <input id="mikan-global-auto" type="checkbox" ${globalAuto ? "checked" : ""} />
              <span>自动下载</span>
            </label>
            <button type="button" class="ghost btn-sm" data-action="mikan-check">立即检查</button>
          </div>
        </div>
        <p class="help mikan-intro">每 ${pollMinutes} 分钟检查一次。在追番页点“追番”时会先让你选择字幕组，“仅追番”只加入后续追更，“追番并下载”会同时补下该字幕组已有的全部剧集；手动在下方粘贴 RSS/链接/ID 时，当前条目作为基线，只下载之后的新剧集。每集按当前清晰度偏好只选一条，任务默认使用【动画】目录，目录不可用时会直接提示。</p>
        <form id="mikan-add-form" class="mikan-add-form stack">
          <div class="mikan-form-head">
            <span class="setting-title">添加追番</span>
            <a class="text-link" href="https://mikanime.tv/" target="_blank" rel="noopener">到 Mikan 选择番剧 ↗</a>
          </div>
          <label class="field-label" for="mikan-url-input">番剧 RSS / 番剧页面链接 / 番剧 ID</label>
          <input
            id="mikan-url-input"
            class="input"
            type="text"
            autocomplete="off"
            placeholder="https://mikanime.tv/RSS/Bangumi?bangumiId=4056"
          />
          <label class="field-label" for="mikan-name-input">显示名称（可选）</label>
          <input
            id="mikan-name-input"
            class="input"
            type="text"
            autocomplete="off"
            maxlength="100"
            placeholder="留空则读取 RSS 标题"
          />
          <label class="toggle-row">
            <input id="mikan-sub-auto" type="checkbox" checked />
            <span>新剧集自动提交到迅雷</span>
          </label>
          <div class="btn-row">
            <button type="submit" class="primary btn-sm">添加追番</button>
            <span class="help">只读取公开 RSS，不需要 Mikan 密码</span>
          </div>
        </form>
        <div class="mikan-list-head">
          <h3>正在追的番</h3>
          <span class="num">${subscriptions.length}</span>
        </div>
        ${
          cards
            ? `<ul class="mikan-list">${cards}</ul>`
            : `<div class="empty-row">还没有追番。把 Mikan 番剧 RSS 粘贴到上方即可开始。</div>`
        }
      </div>`;
  }

  function openMikanDrawer() {
    if (state.data?.demo_mode) {
      showToast("公开体验站不提供 Mikan 追番管理");
      return;
    }
    state.returnToSheet = null;
    openDrawerWithMode("mikan", renderMikanDrawerHtml(), { historyDepth: 1 });
  }

  /* ---------- 两步极简引导视图（仅当 URL 显式 #setup 或从高级设置进入） ---------- */

  function renderSetupView({ animate = true, preserveDrafts = false } = {}) {
    if (state.phys.rafId) {
      cancelAnimationFrame(state.phys.rafId);
      state.phys.rafId = 0;
    }
    const d = state.data;
    if (!d) return;
    const prevDoubanDraft = preserveDrafts ? $("#setup-douban-input")?.value : undefined;
    const doubanVal = prevDoubanDraft !== undefined ? prevDoubanDraft : d.douban ? d.douban.user_id : "";
    const prevXunleiUrlDraft = preserveDrafts ? $("#setup-xunlei-url-input")?.value : undefined;
    const prevXunleiPathDraft = preserveDrafts ? $("#setup-xunlei-path-input")?.value : undefined;
    const prevXunleiMinFreeDraft = preserveDrafts ? $("#setup-xunlei-min-free-input")?.value : undefined;
    const drive = d.drive;
    const xunleiConn = (d.connections || []).find((c) => c.kind === "xunlei");
    const xunleiUrl =
      prevXunleiUrlDraft !== undefined
        ? prevXunleiUrlDraft
        : xunleiConn?.config?.url || "http://127.0.0.1:23754";
    const xunleiPath =
      prevXunleiPathDraft !== undefined ? prevXunleiPathDraft : xunleiConn?.config?.download_path || "";
    const xunleiMinFree =
      prevXunleiMinFreeDraft !== undefined
        ? prevXunleiMinFreeDraft
        : xunleiConn?.config?.min_free_gb || "10";
    const isXunlei = state.setupMode === "xunlei";

    const xunleiBlock = `
      <div class="step-desc">在飞牛 NAS 的官方迅雷应用里登录，再填写它的本机地址。X_Cue 使用官方客户端自己的登录态，不保存临时令牌，也不绕过迅雷账号的配额和会员限制。</div>
      ${
        drive?.kind === "xunlei"
          ? `<div class="connected-bar">
              <div class="connected-title">
                <span class="status-dot ok" aria-hidden="true"></span>
                <span>已连接迅雷 · ${esc(drive.config?.account || drive.name)}</span>
              </div>
              <div class="row-actions">
                <button type="button" class="text-link" data-action="test-conn" data-cid="${esc(drive.id)}">测试连接</button>
                <button type="button" class="text-link" data-action="xunlei-unbind">断开迅雷</button>
              </div>
            </div>`
          : drive?.kind === "cd2"
            ? `<p class="help">当前自动下载使用 CD2 连接；连接官方迅雷后，X_Cue 会优先使用迅雷。</p>`
            : ""
      }
      <div class="stack">
        <label class="field-label" for="setup-xunlei-url-input">官方迅雷客户端地址</label>
        <div class="input-row">
          <input id="setup-xunlei-url-input" class="input" type="text" value="${esc(xunleiUrl)}" placeholder="http://127.0.0.1:23754" />
        </div>
        <label class="field-label" for="setup-xunlei-path-input">默认下载目录（可选）</label>
        <input id="setup-xunlei-path-input" class="input" type="text" value="${esc(xunleiPath)}" placeholder="/vol2/1000/【电影】/" />
        <label class="field-label" for="setup-xunlei-min-free-input">最低保留空间（GB）</label>
        <input id="setup-xunlei-min-free-input" class="input" type="number" min="0" step="1" value="${esc(xunleiMinFree)}" />
      </div>
      <div class="btn-row" style="margin-top:12px;">
        <button type="button" class="primary btn-sm" data-action="xunlei-save" data-scope="setup">${xunleiConn ? "测试并保存" : "连接迅雷"}</button>
      </div>
      <p class="help">下载目录填官方迅雷客户端已有下载记录的路径，留空则使用迅雷默认目录。提交前会检查目标磁盘剩余空间是否低于“最低保留空间”。fnOS 默认地址通常为 http://127.0.0.1:23754；X_Cue 容器需使用 host 网络。</p>
    `;

    const magnetBlock = `<div class="step-desc">不需要迅雷或 CD2。搜片和豆瓣追更都会整理好高清磁力链，点一下复制；连接 NAS 迅雷后也可以用“迅雷下载”一键提交。</div>`;

    contentEl.innerHTML = `
      <div class="setup-shell">
        <div class="setup-head">
          <h1>想看电影？X_Cue 一下就好</h1>
          <p>最多配两步，在豆瓣点一下「想看」就能自动收高清片。</p>
        </div>

        <section class="step-block">
          <div class="step-kicker">第 1 步 · 可选</div>
          <h2 class="step-title">监测你的豆瓣想看</h2>
          <p class="step-desc">支持粘贴豆瓣网页链接、手机豆瓣 App 分享整段文案、个性域名或数字 ID。</p>
          <div class="input-row">
            <input id="setup-douban-input" class="input" type="text" value="${esc(doubanVal)}" placeholder="粘贴豆瓣个人主页链接、App 分享文案或豆瓣 ID" aria-label="豆瓣主页链接或 ID" />
          </div>
          <p class="help">暂时不绑也可以，留空跳过，随时在右上角设置里补填。</p>
        </section>

        <section class="step-block">
          <div class="step-kicker">第 2 步</div>
          <h2 class="step-title">片子找到后放哪里</h2>
          <p class="step-desc">有 NAS 迅雷就走全自动下载；没有也可以只用纯复制磁力，界面清爽无多余提示。</p>
          <div class="segmented" role="tablist" aria-label="保存方式">
            <button type="button" role="tab" aria-selected="${isXunlei}" class="${isXunlei ? "active" : ""}" data-action="setup-mode" data-mode="xunlei">迅雷自动下载</button>
            <button type="button" role="tab" aria-selected="${!isXunlei}" class="${!isXunlei ? "active" : ""}" data-action="setup-mode" data-mode="magnet">纯复制磁力</button>
          </div>
          <div class="mode-panel">${isXunlei ? xunleiBlock : magnetBlock}</div>
        </section>

        <div class="setup-footer">
          <button type="button" class="text-link muted" data-action="setup-skip">返回海报舞台 ›</button>
          <button type="button" class="primary" id="setup-finish-btn" data-action="setup-finish">${isXunlei ? (drive ? "完成并进入 X_Cue" : "连接迅雷后点击完成") : "进入 X_Cue"}</button>
        </div>
        <p class="help" style="margin:14px 4px 0;opacity:0.65;font-size:12px;line-height:1.55;text-align:center;">免责声明：X_Cue 是基于 Cue 的开源本地媒体库自动化管理工具，不存储或传播任何音视频文件，仅供个人技术学习与管理合法享有版权的内容，请支持正版。</p>
      </div>
    `;

    renderTopbarAndDock();
    AmbientField.transitionTo(PALETTES.dune2, 1000);
    if (animate) {
      contentEl.classList.remove("entering");
      void contentEl.offsetWidth;
      contentEl.classList.add("entering");
      setTimeout(() => contentEl.classList.remove("entering"), 1150);
    }
  }

  /* ---------- 设置弹窗 ---------- */

  function isLoopbackHost(host) {
    const h = String(host || "").trim().toLowerCase();
    return !h || h === "localhost" || h === "127.0.0.1" || h === "::1" || h === "[::1]" || h === "0.0.0.0";
  }

  function resolveLanBaseUrl(d) {
    if (!isLoopbackHost(window.location.hostname)) {
      const curOrigin = String(window.location.origin || "").trim().replace(/\/+$/, "");
      if (curOrigin && /^https?:\/\//i.test(curOrigin)) return curOrigin;
    }
    const fromApi = String(d?.lan_url || "").trim().replace(/\/+$/, "");
    if (fromApi && /^https?:\/\//i.test(fromApi)) return fromApi;
    return "";
  }

  function resolveLanShortcutUrl(d) {
    const base = resolveLanBaseUrl(d);
    if (!base) return "";
    return base.endsWith("/api/cue/shortcut") ? base : `${base}/api/cue/shortcut`;
  }

  function snapshotSettingsFormDrafts() {
    if (!dialogContent) return null;
    const adv = $(".advanced-drawer", dialogContent);
    return {
      advOpen: Boolean(adv?.open),
      doubanInput: $("#settings-douban-input", dialogContent)?.value,
      doubanEnabled: $("#settings-douban-enabled", dialogContent)?.checked,
      remotePassword: $("#remote-access-password", dialogContent)?.value,
      tmdbToken: $("#settings-tmdb-token", dialogContent)?.value,
      srcKind: $("#src-kind", dialogContent)?.value,
      srcName: $("#src-name", dialogContent)?.value,
      srcUrl: $("#src-url", dialogContent)?.value,
      srcToken: $("#src-token", dialogContent)?.value,
      impTitle: $("#imp-title", dialogContent)?.value,
      impMagnet: $("#imp-magnet", dialogContent)?.value,
      cd2Url: $("#cd2-url", dialogContent)?.value,
      cd2Root: $("#cd2-root", dialogContent)?.value,
      cd2Token: $("#cd2-token", dialogContent)?.value,
      xunleiUrl: $("#settings-xunlei-url-input", dialogContent)?.value,
      xunleiPath: $("#settings-xunlei-path-input", dialogContent)?.value,
      xunleiMinFree: $("#settings-xunlei-min-free-input", dialogContent)?.value,
      xunleiAutoCategory: $("#settings-xunlei-auto-category", dialogContent)?.checked,
    };
  }

  function restoreSettingsFormDrafts(snap) {
    if (!snap || !dialogContent) return;
    if (snap.advOpen) {
      const adv = $(".advanced-drawer", dialogContent);
      if (adv) adv.open = true;
    }
    const pairs = [
      ["#settings-douban-input", snap.doubanInput],
      ["#remote-access-password", snap.remotePassword],
      ["#settings-tmdb-token", snap.tmdbToken],
      ["#src-kind", snap.srcKind],
      ["#src-name", snap.srcName],
      ["#src-url", snap.srcUrl],
      ["#src-token", snap.srcToken],
      ["#imp-title", snap.impTitle],
      ["#imp-magnet", snap.impMagnet],
      ["#cd2-url", snap.cd2Url],
      ["#cd2-root", snap.cd2Root],
      ["#cd2-token", snap.cd2Token],
      ["#settings-xunlei-url-input", snap.xunleiUrl],
      ["#settings-xunlei-path-input", snap.xunleiPath],
      ["#settings-xunlei-min-free-input", snap.xunleiMinFree],
    ];
    for (const [sel, val] of pairs) {
      if (val !== undefined) {
        const el = $(sel, dialogContent);
        if (el) el.value = val;
      }
    }
    if (typeof snap.doubanEnabled === "boolean") {
      const chk = $("#settings-douban-enabled", dialogContent);
      if (chk) chk.checked = snap.doubanEnabled;
    }
    if (typeof snap.xunleiAutoCategory === "boolean") {
      const chk = $("#settings-xunlei-auto-category", dialogContent);
      if (chk) chk.checked = snap.xunleiAutoCategory;
    }
  }

  function openSettingsDialog({ openAdvanced = false, focusDouban = false } = {}) {
    if (!state.data) return;
    if (state.dialogClosingTimer) {
      clearTimeout(state.dialogClosingTimer);
      state.dialogClosingTimer = null;
      dialogEl.classList.remove("closing");
    }
    state.dialogClosing = false;
    state.settingsMode = state.data?.mode || "magnet";
    if (!state.data.demo_mode && !state.cachedDiagText) {
      refreshDiagnosticsSnapshot();
    }
    renderSettingsDialog({ openAdvanced });
    if (!dialogEl.open) {
      dialogEl.classList.remove("closing");
      dialogEl.showModal();
      const targetDepth = state.drawerMode ? state.overlayDepth + 1 : 1;
      pushOverlayHistory(targetDepth);
    }
    promoteToastToTopLayer();
    syncOverlayBackdropState();
    if (state.settingsMode === "xunlei" && (state.data.connections || []).some((c) => c.kind === "xunlei")) {
      loadXunleiDownloadDirs();
    }
    if (focusDouban) {
      const inp = $("#settings-douban-input");
      if (inp) inp.focus();
    }
  }

  function openSettingsDialogFromOverlay(options = {}) {
    if (state.drawerMode || !drawerBackdrop.hidden) {
      closeDrawer();
      setTimeout(() => openSettingsDialog(options), 350);
      return;
    }
    openSettingsDialog(options);
  }

  function closeDialog({ fromPopstate = false } = {}) {
    if (!dialogEl.open || state.dialogClosing) return;
    state.dialogClosing = true;
    if (!fromPopstate) {
      const targetDepth = state.drawerMode ? (state.returnToSheet ? 2 : 1) : 0;
      popOverlayHistoryTo(targetDepth);
    }
    syncOverlayBackdropState();
    dialogEl.classList.add("closing");
    if (state.dialogClosingTimer) clearTimeout(state.dialogClosingTimer);
    state.dialogClosingTimer = setTimeout(() => {
      state.dialogClosingTimer = null;
      state.dialogClosing = false;
      dialogEl.classList.remove("closing");
      if (!supportsToastPopover && toastEl && toastEl.parentElement !== document.body) {
        document.body.appendChild(toastEl);
      }
      if (dialogEl.open) dialogEl.close();
      syncOverlayBackdropState();
      if (state.pendingSurfaceRefresh) {
        state.pendingSurfaceRefresh = false;
        refreshLiveSurfaces();
      }
    }, 270);
  }

  const DEMO_CMD_MAC = "git clone https://github.com/zhangjunmiao123/X_Cue.git && cd X_Cue && docker compose up -d --build";
  const DEMO_CMD_WIN = "git clone https://github.com/zhangjunmiao123/X_Cue.git; cd X_Cue; docker compose up -d --build";
const DEMO_CMD_FNOS = `git clone https://github.com/zhangjunmiao123/X_Cue.git
cd X_Cue
docker compose -f docker-compose.fnos.yml up -d --build`;


  async function applyTmdbToken(token, btn) {
    const oldText = btn?.textContent || "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = token ? "保存中…" : "清除中…";
    }
    try {
      const result = await api("/api/cue/tmdb-token", {
        method: "POST",
        body: { token },
      });
      const input = $("#settings-tmdb-token");
      if (input) input.value = "";
      await loadState({ silent: true });
      await loadFeatured();
      refreshLiveSurfaces();
      if (dialogEl.open && !state.dialogClosing) {
        renderSettingsDialog({
          preserveDrafts: true,
          openAdvanced: Boolean($(".advanced-drawer", dialogContent)?.open),
        });
      }
      showToast(result?.message || (token ? "TMDB 令牌已保存" : "已清除本地 TMDB 令牌"));
    } catch (err) {
      showToast(sanitizeUserErrorMessage(err, "保存 TMDB 令牌失败"));
    } finally {
      if (btn?.isConnected) {
        btn.disabled = false;
        btn.textContent = oldText;
      }
    }
  }

  function renderProwlarrSectionHtml(d) {
    const conn = (d.connections || []).find((item) => item.kind === "prowlarr");
    const probe =
      state.prowlarrProbe && (!conn || state.prowlarrProbe.connection_id === conn.id)
        ? state.prowlarrProbe
        : null;
    const statusHtml = probe
      ? `<div class="prowlarr-status is-ready">
          <strong>已连上 Prowlarr，启用索引器 ${Number(probe.enabled_indexers) || 0}/${Number(probe.total_indexers) || 0}</strong>
          ${(probe.indexers || []).length ? `<span>${esc((probe.indexers || []).join("、"))}${probe.total_indexers > (probe.indexers || []).length ? " 等" : ""}</span>` : ""}
        </div>`
      : conn
        ? `<div class="prowlarr-status">
            <strong>已保存连接「${esc(conn.name)}」</strong>
            <span>填写地址后可再次测试并更新；API Key 已加密保存，不会回显。</span>
          </div>`
        : `<div class="prowlarr-status">
            <strong>尚未接入 Prowlarr</strong>
            <span>接入后搜索结果会带出当前做种和下载中人数，可直接配合下方做种筛选使用。</span>
          </div>`;
    return `
      <section class="setting-group prowlarr-setup">
        <div class="setting-head">
          <h3 class="setting-title">Prowlarr 一键接入</h3>
          <span class="badge ${conn ? "ok" : ""}">${conn ? "已配置" : "未配置"}</span>
        </div>
        <p class="step-desc" style="margin-top:0;">适合已有自建 Prowlarr 的用户。填写根地址和 API Key，点一次按钮即可完成<strong>连接测试 + 保存</strong>，并读取已启用的索引器数量。</p>
        <form id="prowlarr-connect-form" class="stack">
          <label class="field-label" for="prowlarr-url">Prowlarr 地址</label>
          <input id="prowlarr-url" class="input" type="url" required value="${esc(conn?.config?.url || "")}" placeholder="http://192.168.1.2:9696" autocomplete="off" />
          <label class="field-label" for="prowlarr-token">API Key</label>
          <input id="prowlarr-token" class="input" type="password" placeholder="${conn ? "已保存 API Key，留空则沿用现有 Key" : "Prowlarr → Settings → General → API Key"}" autocomplete="new-password" />
          <label class="field-label" for="prowlarr-name">连接名称</label>
          <input id="prowlarr-name" class="input" type="text" maxlength="100" value="${esc(conn?.name || "Prowlarr")}" placeholder="我的 Prowlarr" autocomplete="off" />
          <div class="btn-row">
            <button type="submit" class="primary btn-sm">${conn ? "重新测试并保存" : "一键测试并接入"}</button>
            <span class="help">Prowlarr 自建地址可使用局域网 HTTP。</span>
          </div>
        </form>
        <div id="prowlarr-status">${statusHtml}</div>
      </section>`;
  }

  function renderBackgroundJobsHtml() {
    const jobs = state.backgroundJobs;
    if (!jobs) {
      if (state.backgroundJobsError) {
        return `<div class="empty-row">${esc(state.backgroundJobsError)}</div>`;
      }
      return `<div class="empty-row">${state.backgroundJobsLoading ? "正在读取后台任务与补全队列…" : "尚未读取后台状态"}</div>`;
    }
    const loc = jobs.localization || {};
    const taskCounts = jobs.tasks?.counts || {};
    const total = Number(loc.total) || 0;
    const pending = Number(loc.pending) || 0;
    const failed = Number(loc.failed) || 0;
    const completed = Math.max(0, total - pending);
    const progress = total ? Math.max(0, Math.min(100, Math.round((completed / total) * 100))) : 0;
    const worker = jobs.worker || {};
    const monitors = jobs.monitors || {};
    const mikan = jobs.mikan || {};
    const failedItems = (loc.failed_items || [])
      .map(
        (item) =>
          `<li><span>${esc(item.title || "未命名影片")}</span><small>${esc(item.error || "补全失败")}</small></li>`
      )
      .join("");
    const pendingItems = (loc.pending_items || [])
      .map((item) => `<li><span>${esc(item.title || "未命名影片")}</span><small>${esc(item.source || "")}</small></li>`)
      .join("");
    const monitorItems = (monitors.items || [])
      .map(
        (item) =>
          `<li><span>${esc(item.title || "未命名影片")}</span><small>${esc(
            item.last_error || (item.status === "ready" ? "已找到片源" : item.status === "queued" ? "已提交下载" : "持续盯片中")
          )}</small></li>`
      )
      .join("");
    return `
      <div class="bg-jobs-grid">
        <article class="bg-job-card">
          <div class="bg-job-head"><strong>后台工作线程</strong><span class="badge ${worker.enabled ? "ok" : "warn"}">${worker.enabled ? "运行中" : "未启用"}</span></div>
          <div class="bg-job-metrics">
            <div><b>${worker.last_tick ? esc(formatRelativeTime(worker.last_tick)) : "尚未执行"}</b><span>最近一轮</span></div>
          </div>
          ${worker.message ? `<p class="help error">${esc(worker.message)}</p>` : `<p class="help">下载、Mikan 追番与片单盯片都在这一线程中排队执行。</p>`}
        </article>
        <article class="bg-job-card">
          <div class="bg-job-head"><strong>下载任务</strong><span class="help">共 ${Number(jobs.tasks?.total) || 0} 条</span></div>
          <div class="bg-job-metrics">
            <div><b>${Number(taskCounts.queued) || 0}</b><span>排队</span></div>
            <div><b>${Number(taskCounts.downloading) || 0}</b><span>下载中</span></div>
            <div><b>${Number(taskCounts.completed) || 0}</b><span>已完成</span></div>
            <div><b>${Number(taskCounts.failed) || 0}</b><span>失败</span></div>
          </div>
        </article>
        <article class="bg-job-card">
          <div class="bg-job-head"><strong>自建片单盯片</strong><span class="help">${Number(monitors.total) || 0} 部</span></div>
          <div class="bg-job-metrics">
            <div><b>${Number(monitors.counts?.waiting) || 0}</b><span>等待中</span></div>
            <div><b>${Number(monitors.counts?.ready) || 0}</b><span>已发现</span></div>
            <div><b>${Number(monitors.counts?.queued) || 0}</b><span>已提交</span></div>
          </div>
          ${monitorItems ? `<ul class="bg-job-list">${monitorItems}</ul>` : `<p class="help">暂无盯片中的自建片单影片。</p>`}
        </article>
        <article class="bg-job-card">
          <div class="bg-job-head"><strong>Mikan 追番</strong><span class="help">${Number(mikan.enabled) || 0}/${Number(mikan.total) || 0} 已启用</span></div>
          <div class="bg-job-metrics">
            <div><b>${Number(mikan.errors) || 0}</b><span>异常订阅</span></div>
            <div><b>${mikan.poll_interval ? Math.round(Number(mikan.poll_interval) / 60) + " 分钟" : "—"}</b><span>检查间隔</span></div>
            <div><b>${mikan.last_poll ? esc(formatRelativeTime(mikan.last_poll)) : "尚未"}</b><span>上次轮询</span></div>
          </div>
        </article>
        <article class="bg-job-card bg-job-card-wide">
          <div class="bg-job-head"><strong>豆瓣 / TMDB 本地化队列</strong><span class="badge ${loc.tmdb_configured ? "blue" : ""}">${loc.tmdb_configured ? "TMDB 已配置" : "仅公开资料补全"}</span></div>
          <div class="bg-progress-row"><progress max="100" value="${progress}"></progress><span>${completed}/${total} 已完成 · ${progress}%</span></div>
          <div class="bg-job-metrics">
            <div><b>${pending}</b><span>待补全</span></div>
            <div><b>${Number(loc.queued) || 0}</b><span>排队中</span></div>
            <div><b>${failed}</b><span>失败</span></div>
            <div><b>${Number(loc.zh_titles) || 0}</b><span>中文标题</span></div>
            <div><b>${Number(loc.zh_overviews) || 0}</b><span>中文简介</span></div>
          </div>
          <div class="btn-row">
            <button type="button" class="ghost btn-sm" data-action="background-refresh">刷新状态</button>
            <button type="button" class="ghost btn-sm" data-action="localization-retry" data-mode="failed" ${failed || pending ? "" : "disabled"}>重试失败项${failed ? ` (${failed})` : ""}</button>
            <button type="button" class="ghost btn-sm" data-action="localization-retry" data-mode="pending" ${pending ? "" : "disabled"}>重新补全待处理${pending ? ` (${pending})` : ""}</button>
            <span class="help">${loc.running ? "后台补全正在运行…" : loc.background_finished_at ? `上一轮完成于 ${esc(formatRelativeTime(loc.background_finished_at))}` : "等待后台补全"}</span>
          </div>
          ${failedItems ? `<div class="bg-job-subhead">失败原因</div><ul class="bg-job-list">${failedItems}</ul>` : ""}
          ${pendingItems ? `<div class="bg-job-subhead">接下来处理</div><ul class="bg-job-list">${pendingItems}</ul>` : ""}
        </article>
      </div>`;
  }

  function updateBrandStatusPopover() {
    const titleEl = $("#brand-status-title");
    if (!titleEl) return;
    const dotEl = $("#brand-status-dot");
    const badgeEl = $("#brand-status-badge");
    const summaryEl = $("#brand-status-summary");
    const metaEl = $("#brand-status-meta");
    const jobs = state.backgroundJobs;
    if (state.data?.demo_mode) {
      titleEl.textContent = "演示模式";
      dotEl.className = "status-dot";
      badgeEl.textContent = "";
      summaryEl.textContent = "演示环境不运行后台任务与本地化队列。";
      metaEl.textContent = "";
      return;
    }
    if (!jobs) {
      titleEl.textContent = state.backgroundJobsError ? "后台状态不可用" : "后台状态读取中";
      dotEl.className = `status-dot${state.backgroundJobsError ? " warn" : ""}`;
      badgeEl.textContent = "";
      summaryEl.textContent = state.backgroundJobsError || "正在读取后台任务与本地化队列…";
      metaEl.textContent = "";
      return;
    }
    const worker = jobs.worker || {};
    const loc = jobs.localization || {};
    const taskCounts = jobs.tasks?.counts || {};
    const monitors = jobs.monitors || {};
    const mikan = jobs.mikan || {};
    const total = Number(loc.total) || 0;
    const pending = Number(loc.pending) || 0;
    const failed = Number(loc.failed) || 0;
    const completed = Math.max(0, total - pending);
    const progress = total ? Math.max(0, Math.min(100, Math.round((completed / total) * 100))) : 0;
    const hasError = Boolean(worker.message);
    titleEl.textContent = !worker.enabled
      ? "后台未启用"
      : hasError
        ? "后台线程异常"
        : loc.running
          ? "后台补全中"
          : "后台运行中";
    dotEl.className = `status-dot${hasError || failed ? " warn" : worker.enabled ? " ok" : ""}`;
    badgeEl.textContent = total ? `${progress}%` : "空闲";
    summaryEl.textContent = total
      ? `本地化 ${completed}/${total} · 待补全 ${pending} · 失败 ${failed}`
      : worker.message || "本地化队列暂无条目";
    metaEl.textContent = `下载中 ${Number(taskCounts.downloading) || 0} · 排队 ${Number(taskCounts.queued) || 0} · 盯片 ${Number(monitors.total) || 0} · Mikan ${Number(mikan.enabled) || 0}/${Number(mikan.total) || 0}`;
  }

  function updateBackgroundJobsPanel() {
    const slot = $("#background-jobs-slot");
    if (slot) slot.innerHTML = renderBackgroundJobsHtml();
    updateBrandStatusPopover();
  }

  async function loadBackgroundJobs({ silent = false } = {}) {
    if (!state.data || state.data.demo_mode) return;
    if (state.backgroundJobsLoading) return;
    state.backgroundJobsLoading = true;
    if (!silent) state.backgroundJobsError = "";
    if (!silent) updateBackgroundJobsPanel();
    try {
      const jobs = await api("/api/cue/background");
      if (jobs && typeof jobs === "object") {
        state.backgroundJobs = jobs;
        state.backgroundJobsError = "";
        state.backgroundJobsFetchedAt = Date.now();
      }
    } catch (err) {
      if (!state.backgroundJobs) {
        state.backgroundJobsError = sanitizeUserErrorMessage(err, "读取后台任务失败");
      }
    } finally {
      state.backgroundJobsLoading = false;
      updateBackgroundJobsPanel();
    }
  }

  function openBackgroundJobDetail() {
    if (!backgroundDetailDialog || !backgroundDetailBody) return;
    if (state.data?.demo_mode) {
      backgroundDetailBody.innerHTML = `<div class="empty-row">演示环境不运行后台任务与本地化队列。</div>`;
    } else {
      backgroundDetailBody.innerHTML = `
        <p class="background-detail-lede">悬停左上角 X_Cue 可查看简略状态；本窗口展示完整后台队列，面板打开期间会自动刷新。</p>
        <div id="background-jobs-slot">${renderBackgroundJobsHtml()}</div>
      `;
    }
    if (!backgroundDetailDialog.open) backgroundDetailDialog.showModal();
    if (!state.data?.demo_mode) {
      loadBackgroundJobs({ silent: Boolean(state.backgroundJobs) });
    }
    syncOverlayBackdropState();
  }

  function closeBackgroundJobDetail() {
    if (backgroundDetailDialog?.open) backgroundDetailDialog.close();
  }

  function renderSettingsDialog({ openAdvanced = false, preserveDrafts = false } = {}) {
    const d = state.data;
    if (!d) return;
    const tmdb = d.tmdb || {};
    const tmdbSourceLabel =
      tmdb.source === "local"
        ? "本地令牌已生效"
        : tmdb.source === "env"
          ? "环境变量已生效"
          : "未配置";
    const draftSnap = preserveDrafts ? snapshotSettingsFormDrafts() : null;
    if (d.demo_mode) {
      dialogContent.innerHTML = `
        <div class="dialog-head">
          <h2 class="dialog-title" id="dialog-title">将 X_Cue 部署到你的设备</h2>
          <button type="button" class="icon-close" data-action="close-dialog" aria-label="关闭">×</button>
        </div>
        <div class="dialog-body">
          <section class="setting-group" style="padding-bottom:12px;">
            <p class="step-desc" style="margin:0;">公开体验站已开放 3D 海报舞台与 4K 搜片复制磁力。<strong>迅雷连接与豆瓣 24 小时自动入库</strong>仅在你自己的设备上运行，凭据 100% 加密保存在本地。</p>
          </section>

          <section class="setting-group" style="padding:12px 0;">
            <div class="setting-head">
              <h3 class="setting-title">方式一 · Mac / Linux（需 Docker 与 Git）</h3>
            </div>
            <div class="input-row">
              <input class="input" type="text" readonly value="${esc(DEMO_CMD_MAC)}" aria-label="Mac 安装命令" />
              <button type="button" class="primary btn-sm" data-action="copy-deploy-cmd" data-cmd="mac">复制命令</button>
            </div>
          </section>

          <section class="setting-group" style="padding:12px 0;">
            <div class="setting-head">
              <h3 class="setting-title">方式二 · Windows（PowerShell + Docker + Git）</h3>
            </div>
            <div class="input-row">
              <input class="input" type="text" readonly value="${esc(DEMO_CMD_WIN)}" aria-label="Windows 安装命令" />
              <button type="button" class="primary btn-sm" data-action="copy-deploy-cmd" data-cmd="win">复制命令</button>
            </div>
          </section>

          <section class="setting-group" style="padding:12px 0;">
            <div class="setting-head">
              <h3 class="setting-title">方式三 · 飞牛 NAS（fnOS · SSH 或终端中执行）</h3>
              <button type="button" class="primary btn-sm" data-action="copy-deploy-cmd" data-cmd="fnos">复制 Compose</button>
            </div>
            <pre class="code-block">${esc(DEMO_CMD_FNOS)}</pre>
          </section>

          <section class="setting-group" style="border-bottom:none;padding:10px 0 2px;">
            <div class="btn-row">
              <a class="secondary btn-sm" href="https://github.com/zhangjunmiao123/X_Cue" target="_blank" rel="noopener noreferrer" style="text-decoration:none;">访问 X_Cue 项目主页 ›</a>
            </div>
          </section>
        </div>
      `;
      return;
    }
    const sub = d.douban;
    const drive = d.drive;
    const xunleiConn = (d.connections || []).find((c) => c.kind === "xunlei");
    const xunleiUrlVal = xunleiConn?.config?.url || "http://127.0.0.1:23754";
    const xunleiPathVal = xunleiConn?.config?.download_path || "";
    const xunleiMinFreeVal = xunleiConn?.config?.min_free_gb || "10";
    const xunleiAutoCategory = Boolean(xunleiConn?.config?.auto_category);
    const xunleiDirsLoaded =
      Boolean(xunleiConn) && state.xunleiDirsConnectionId === xunleiConn.id && !state.xunleiDirsLoading;
    const availableXunleiDirs = (state.xunleiDirs || []).filter((item) => item.available && !item.is_root);
    const unavailableXunleiDirs = (state.xunleiDirs || [])
      .filter((item) => item.category && !item.available && !item.is_root)
      .map((item) => String(item.path || "").replace(/\/+$/, "").split("/").pop())
      .filter(Boolean);
    const dirLabel = (path) => String(path || "").replace(/\/+$/, "").split("/").pop() || path;
    const xunleiDirsHelp = !xunleiConn
      ? "连接保存后会自动读取迅雷客户端的可用下载目录。"
      : state.xunleiDirsLoading
        ? "正在读取迅雷下载目录…"
        : state.xunleiDirsError
          ? state.xunleiDirsError
          : !xunleiDirsLoaded
            ? "正在等待迅雷下载目录。"
            : availableXunleiDirs.length
              ? `可用目录：${availableXunleiDirs.map((item) => dirLabel(item.path)).join("、")}${
                  unavailableXunleiDirs.length
                    ? `；尚无目录 ID：${unavailableXunleiDirs.join("、")}`
                    : ""
                }`
              : "迅雷尚未提供可用目录 ID；请先在官方迅雷中下载过一次到目标目录。留空则使用迅雷默认目录。";
    const isXunlei = state.settingsMode === "xunlei";
    const qualityPref = d.quality_pref || "1080p";
    const sources = (d.connections || []).filter((c) => c.kind !== "xunlei" && c.kind !== "cd2");
    const cd2s = (d.connections || []).filter((c) => c.kind === "cd2");
    const baselineCount = (d.watchlist || []).filter(
      (w) => w.status === "baseline" || w.status === "needs_review"
    ).length;

    const modeSection = isXunlei
      ? `
        <div class="mode-panel">
          ${
            drive?.kind === "xunlei"
              ? `<div class="connected-bar">
                  <div class="connected-title">
                    <span class="status-dot ok" aria-hidden="true"></span>
                    <span>已连接迅雷 · ${esc(drive.config?.account || drive.name)}</span>
                  </div>
                  <div class="row-actions">
                    <button type="button" class="text-link" data-action="test-conn" data-cid="${esc(drive.id)}">测试连接</button>
                    <button type="button" class="text-link danger" data-action="xunlei-unbind">断开迅雷</button>
                  </div>
                </div>`
              : drive?.kind === "cd2"
                ? `<p class="help">当前自动下载使用 CD2 连接；连接官方迅雷后，X_Cue 会优先使用迅雷。</p>`
                : ""
          }
          <p class="step-desc">连接飞牛 NAS 上已登录的官方迅雷客户端；X_Cue 不保存临时令牌，也不会绕过迅雷账号自身的配额和会员限制。</p>
          <div class="stack">
            <label class="field-label" for="settings-xunlei-url-input">官方迅雷客户端地址</label>
            <div class="input-row">
              <input id="settings-xunlei-url-input" class="input" type="text" value="${esc(xunleiUrlVal)}" placeholder="http://127.0.0.1:23754" />
            </div>
            <label class="field-label" for="settings-xunlei-path-input">默认下载目录（可选）</label>
            <div class="input-row">
              <input id="settings-xunlei-path-input" class="input" type="text" value="${esc(xunleiPathVal)}" placeholder="/vol2/1000/【电影】/" ${xunleiConn ? 'list="settings-xunlei-dir-list"' : ""} />
              <button type="button" class="ghost btn-sm" data-action="xunlei-refresh-dirs" ${xunleiConn ? "" : "disabled"}>读取目录</button>
            </div>
            <datalist id="settings-xunlei-dir-list">
              ${availableXunleiDirs
                .map((item) => `<option value="${esc(item.path)}" label="${esc(dirLabel(item.path))}${item.free_bytes != null ? ` · 可用 ${esc(formatBytes(item.free_bytes))}` : ""}"></option>`)
                .join("")}
            </datalist>
            <p class="help">${esc(xunleiDirsHelp)}</p>
            <label class="field-label" for="settings-xunlei-min-free-input">最低保留空间（GB）</label>
            <input id="settings-xunlei-min-free-input" class="input" type="number" min="0" step="1" value="${esc(xunleiMinFreeVal)}" />
            <label class="toggle-row">
              <input id="settings-xunlei-auto-category" type="checkbox" ${xunleiAutoCategory ? "checked" : ""} />
              <span>按标题自动分流到剧集 / 动画 / 合辑目录（仅使用已有目录 ID 的分类目录）</span>
            </label>
          </div>
          <div class="btn-row" style="margin-top:12px;">
            <button type="button" class="primary btn-sm" data-action="xunlei-save" data-scope="settings">${xunleiConn ? "测试并保存" : "连接迅雷"}</button>
          </div>
          <p class="help">下载目录必须已有迅雷下载路径记录；留空则使用迅雷默认目录。X_Cue 容器需使用 host 网络才能访问 127.0.0.1。</p>
        </div>
      `
      : `
        <div class="mode-panel">
          <p class="step-desc">纯复制磁力模式：搜片和豆瓣监测只提取高清磁力链；搜索结果的“迅雷下载”按钮仍会把磁力提交到已连接的 NAS 迅雷。</p>
          ${
            d.mode === "magnet"
              ? `<button type="button" class="ghost btn-sm" disabled>当前已是此模式</button>`
              : `<button type="button" class="primary btn-sm" data-action="apply-magnet-mode">切换为纯复制磁力</button>`
          }
        </div>
      `;

    const sourceListHtml = sources.length
      ? sources
          .map(
            (s) => `
          <li class="row-item">
            <div class="row-main">
              <div class="row-title">${esc(s.name)}</div>
              <div class="row-sub"><span>${esc(s.kind.toUpperCase())}</span><span>·</span><span>${esc(s.config?.url || "")}</span></div>
            </div>
            <div class="row-actions">
              <button type="button" class="text-link" data-action="test-conn" data-cid="${esc(s.id)}">测试</button>
              <button type="button" class="text-link danger" data-action="del-conn" data-cid="${esc(s.id)}">删除</button>
            </div>
          </li>`
          )
          .join("")
      : `<div class="help">${d.has_source ? "当前已内置公开云端片源网关（开箱即用）；你也可以在下方添加私有片源接口。" : "还没有配置片源接口。"}</div>`;

    const cd2ListHtml = cd2s
      .map(
        (c) => `
        <li class="row-item">
          <div class="row-main">
            <div class="row-title">${esc(c.name)}</div>
            <div class="row-sub"><span>${esc(c.config?.url || "")}</span><span>·</span><span>${esc(c.config?.root || "/")}</span></div>
          </div>
          <div class="row-actions">
            <button type="button" class="text-link" data-action="test-conn" data-cid="${esc(c.id)}">测试</button>
            <button type="button" class="text-link danger" data-action="del-conn" data-cid="${esc(c.id)}">删除</button>
          </div>
        </li>`
      )
      .join("");

    const baselineNoticeHtml =
      sub && baselineCount > 0
        ? `
          <div class="sub-block" style="margin-top: 10px;">
            <p class="help" style="margin-top: 0;">为避免首次绑定把旧片一次性塞满队列，绑定前已有的 <strong>${baselineCount}</strong> 部“既往想看”默认不自动下载；之后新点“想看”的影片会自动追更。</p>
            <div class="btn-row">
              <button type="button" class="secondary btn-sm" data-action="watch-all-baseline">将既往想看也纳入自动追更 (${baselineCount})</button>
            </div>
          </div>
        `
        : "";

    dialogContent.innerHTML = `
      <div class="dialog-head">
        <h2 class="dialog-title" id="dialog-title">X_Cue 设置</h2>
        <button type="button" class="icon-close" data-action="close-dialog" aria-label="关闭">×</button>
      </div>
      <div class="dialog-body">
        <section class="setting-group">
          <div class="setting-head">
            <h3 class="setting-title">1. 豆瓣监测${sub ? `（${esc(doubanDisplayName(sub))}）` : ""}</h3>
            ${sub ? `<button type="button" class="text-link danger" data-action="unbind-douban">取消绑定</button>` : ""}
          </div>
          <form id="settings-douban-form" class="stack">
            <input
              id="settings-douban-input"
              class="input"
              type="text"
              value="${esc(sub ? sub.user_id : "")}"
              placeholder="粘贴豆瓣主页链接、手机豆瓣 App 分享文案或豆瓣 ID"
              aria-label="豆瓣主页链接或 ID"
            />
            <label class="toggle-row">
              <input id="settings-douban-enabled" type="checkbox" ${!sub || sub.enabled ? "checked" : ""} />
              <span>开启自动监测新标记的“想看”影片</span>
            </label>
            <div class="btn-row">
              <button type="submit" id="settings-douban-submit" class="primary btn-sm">保存并同步</button>
              <span class="help">${sub ? `${formatRelativeTime(sub.last_poll)}${sub.message ? ` · ${esc(sub.message)}` : ""}` : "支持网页链接、App 分享短链与带点号个性域名"}</span>
            </div>
          </form>
          ${baselineNoticeHtml}
        </section>

        <section class="setting-group">
          <div class="setting-head">
            <h3 class="setting-title">2. 影片去向</h3>
          </div>
          <div class="segmented" role="tablist" aria-label="影片去向">
            <button type="button" role="tab" aria-selected="${isXunlei}" class="${isXunlei ? "active" : ""}" data-action="settings-mode" data-mode="xunlei">迅雷自动下载</button>
            <button type="button" role="tab" aria-selected="${!isXunlei}" class="${!isXunlei ? "active" : ""}" data-action="settings-mode" data-mode="magnet">纯复制磁力</button>
          </div>
          <div class="stack" style="margin-top:12px;">
            <label class="field-label" for="settings-quality-pref">自动选片清晰度</label>
            <select id="settings-quality-pref" class="select">
              <option value="auto" ${qualityPref === "auto" ? "selected" : ""}>最高画质优先（4K 优先）</option>
              <option value="1080p" ${qualityPref === "1080p" ? "selected" : ""}>1080P 优先（无 1080P 时回落）</option>
              <option value="1080p_only" ${qualityPref === "1080p_only" ? "selected" : ""}>仅 1080P（没有就继续等待）</option>
            </select>
            <p class="help">只影响豆瓣自动追更和 iPhone 识屏自动入库；手动搜索仍会列出全部清晰度，点哪条就下哪条。</p>
          </div>
          ${modeSection}
        </section>

        <section class="setting-group">
          <div class="setting-head">
            <h3 class="setting-title">3. TMDB 中文资料</h3>
            <span class="badge ${tmdb.configured ? "blue" : ""}">${esc(tmdbSourceLabel)}</span>
          </div>
          <p class="step-desc" style="margin-top:0;">填入 TMDB 的 <strong>API Read Access Token（v4）</strong>或 <strong>API Key（v3）</strong>。保存后立即生效并由后台补全中文标题与简介；留空不会修改当前配置。本地令牌优先于环境变量，清除本地令牌后自动回退到环境变量。</p>
          <form id="settings-tmdb-form" class="stack">
            <div class="input-row">
              <input
                id="settings-tmdb-token"
                class="input"
                type="password"
                maxlength="4096"
                autocomplete="new-password"
                placeholder="${tmdb.has_local ? "已保存本地令牌，输入新令牌可替换" : "粘贴 TMDB 令牌（v4 Read Access Token 或 v3 API Key）"}"
                aria-label="TMDB 令牌"
              />
              <button type="submit" class="primary btn-sm">保存并应用</button>
            </div>
            <div class="btn-row">
              ${
                tmdb.has_local
                  ? `<button type="button" class="ghost btn-sm" data-action="clear-tmdb-token">清除本地令牌${tmdb.env_available ? "（回退环境变量）" : ""}</button>`
                  : ""
              }
              <span class="help">${tmdb.configured ? `当前：${esc(tmdbSourceLabel)}` : "未配置 TMDB；榜单和追番仍可使用，但中文资料覆盖有限"}。令牌只保存在本机加密数据中，不会回显。</span>
            </div>
          </form>
        </section>

        ${renderProwlarrSectionHtml(d)}

        ${
          d.shortcut_available
            ? (() => {
                const lanUrl = resolveLanShortcutUrl(d);
                const lanRowHtml = lanUrl
                  ? `
          <div class="input-row" style="margin-bottom:10px;">
            <input class="input num" type="text" readonly value="${esc(lanUrl)}" aria-label="快捷指令识屏接口地址" />
            <button type="button" class="primary btn-sm" data-action="copy-lan-url" data-url="${esc(lanUrl)}">复制地址</button>
          </div>
          `
                  : `<p class="help" style="margin:0 0 10px;">地址格式：<code>http://你的电脑或NAS局域网IP:${esc(window.location.port || "8766")}/api/cue/shortcut</code>（请用局域网 IP 打开本页后复制，切勿填 <code>127.0.0.1</code> 或 <code>localhost</code>）。</p>`;
                return `
        <section class="setting-group">
          <div class="setting-head">
            <h3 class="setting-title">4. iPhone 侧键识屏入库（Action Button / 轻点背面）</h3>
          </div>
          <p class="step-desc" style="margin-top:0;">在同一个 Wi-Fi 下安装快捷指令并粘贴下方接口地址（<strong>切勿填 <code>127.0.0.1</code> 或 <code>localhost</code></strong>）；刷到电影画面按一下侧键即可自动识屏入库。</p>
          ${lanRowHtml}
          <div class="btn-row">
            <a class="secondary btn-sm" href="/api/cue/shortcut.shortcut" download="X_Cue.shortcut" style="text-decoration:none;">下载 iPhone 识屏快捷指令</a>
          </div>
        </section>
        `;
              })()
            : ""
        }

        <section class="setting-group">
          <div class="setting-head">
            <h3 class="setting-title">${d.shortcut_available ? "5" : "4"}. 外网访问保护</h3>
            <span class="badge ${d.remote_password_enabled ? "blue" : ""}">${
              d.remote_password_enabled ? "局域网免密 · 外网凭密码访问" : "局域网免密 · 外网已自动拦截"
            }</span>
          </div>
          <p class="step-desc" style="margin-top:0;">${
            d.remote_password_enabled
              ? "家庭局域网与 Tailscale 设备始终免密直开；公网或外部域名访问须验证密码（外网调用快捷指令可在接口地址后附加 ?key=你的密码）。"
              : "家庭局域网与 Tailscale 设备始终免密直开；公网访问默认自动拦截，设置个人访问密码后方可从外部网络远程访问。"
          }</p>
          <form id="remote-access-form" class="stack">
            <div class="input-row">
              <input
                id="remote-access-password"
                class="input"
                type="password"
                minlength="4"
                maxlength="128"
                autocomplete="new-password"
                placeholder="${d.remote_password_enabled ? "输入新密码（至少 4 位）" : "设置个人访问密码（至少 4 位）"}"
                aria-label="个人访问密码"
              />
              <button type="submit" id="remote-access-save-btn" class="primary btn-sm">${
                d.remote_password_enabled ? "修改密码" : "保存密码"
              }</button>
            </div>
            ${
              d.remote_password_enabled
                ? `
            <div class="btn-row" style="margin-top:2px;">
              <button type="button" class="ghost btn-sm" data-action="disable-remote-access">关闭外网访问（恢复拦截）</button>
              ${
                d.is_external_request
                  ? `<button type="button" class="text-link danger" data-action="remote-logout">退出当前设备登录</button>`
                  : ""
              }
            </div>
            `
                : ""
            }
          </form>
        </section>

        <details class="advanced-drawer" ${openAdvanced ? "open" : ""}>
          <summary>高级设置与 AI 排障</summary>
          <div class="advanced-body">
            <div class="sub-block">
              <h4>片源接口</h4>
              <ul class="row-list">${sourceListHtml}</ul>
              <form id="add-source-form" class="stack">
                <label class="field-label" for="src-kind">新增自定义片源</label>
                <select id="src-kind" class="select">
                  <option value="gateway">云端搜索网关（推荐）</option>
                  <option value="prowlarr">Prowlarr 聚合（自建，API Key 填访问令牌）</option>
                  <option value="alist">AList / OpenList</option>
                  <option value="json">JSON 订阅清单</option>
                </select>
                <input id="src-name" class="input" type="text" placeholder="名称，例如 我的片源" />
                <input id="src-url" class="input" type="url" placeholder="https://..." required />
                <input id="src-token" class="input" type="password" placeholder="访问令牌（Prowlarr 填 API Key，必填）" />
                <p class="help">Prowlarr 请填根地址（如 http://192.168.1.2:9696）和 API Key；X_Cue 会通过它的搜索接口聚合你在 Prowlarr 中配置的多个索引器。自建地址可使用局域网 HTTP。</p>
                <div class="btn-row">
                  <button type="submit" class="primary btn-sm">保存片源</button>
                  <label class="ghost btn-sm" for="import-client-json">导入 client.json</label>
                  <input id="import-client-json" type="file" accept=".json,application/json" hidden />
                </div>
              </form>
            </div>

            <div class="sub-block">
              <h4>手动提交磁力链</h4>
              <form id="manual-import-form" class="stack">
                <input id="imp-title" class="input" type="text" placeholder="片名，例如 沙丘 2 2024" required />
                <input id="imp-magnet" class="input" type="text" placeholder="magnet:?xt=urn:btih:..." required />
                <div class="btn-row">
                  <button type="submit" class="ghost btn-sm">${d.mode === "xunlei" && d.has_xunlei ? "存到迅雷" : "保存到本地列表"}</button>
                </div>
              </form>
            </div>

            <div class="sub-block">
              <h4>旧版 CloudDrive2（CD2）兼容</h4>
              ${cd2ListHtml ? `<ul class="row-list">${cd2ListHtml}</ul>` : `<p class="help">普通用户直接连接上方迅雷即可，无需配置 CD2。</p>`}
              <form id="add-cd2-form" class="stack">
                <input id="cd2-url" class="input" type="url" placeholder="http://192.168.x.x:19798" required />
                <input id="cd2-root" class="input" type="text" placeholder="/media/电影" required />
                <input id="cd2-token" class="input" type="password" placeholder="CD2 API Token（可选）" />
                <div class="btn-row">
                  <button type="submit" class="ghost btn-sm">保存 CD2 连接</button>
                </div>
              </form>
            </div>

            <div class="sub-block">
              <h4>排障与引导</h4>
              <p class="help">遇到报错点下方按钮复制脱敏诊断信息直接发给 AI 即可快速定位。</p>
              <div class="btn-row">
                <button type="button" class="secondary btn-sm" data-action="copy-diag">复制诊断给 AI</button>
                <button type="button" class="text-link muted" data-action="reopen-setup">打开两步设置向导 ›</button>
              </div>
            </div>
          </div>
        </details>
        <p class="help" style="margin:16px 0 2px;opacity:0.62;font-size:12px;line-height:1.55;">免责声明：X_Cue（基于 Cue）仅为开源本地媒体库自动化管理工具，不存储或传播任何音视频文件，仅供个人技术学习与管理合法享有版权的内容，严禁用于商业或侵权用途，请支持正版。</p>
      </div>
    `;
    if (draftSnap) {
      restoreSettingsFormDrafts(draftSnap);
    }
  }

  /* ---------- 核心业务流程 ---------- */

  function refreshLiveSurfaces() {
    syncMineDefaultIndexIfNeeded();
    renderTopbarAndDock();
    if (state.view === "home") {
      const hasTrack = Boolean($("#cf-track"));
      const items = currentDeckItems();
      const len = items.length;
      const wantEmptyMine = activeDeckKey() === "mine" && len === 0;
      if ((wantEmptyMine && hasTrack) || (!wantEmptyMine && !hasTrack)) {
        renderHomeView({ animate: false, choreo: "done" });
      } else {
        const subEl = $("#hero-sub");
        if (subEl) subEl.textContent = computeHeroSubtitle();
        // 当片单缩减（如从 >=8 退回 <8 非循环，或尾卡被移除导致 pos/target 越界）时自动收拢回合法区间并唤醒弹簧
        if (len > 0 && len < 8 && !state.phys.isDragging) {
          const p = state.phys;
          if (p.pos < -0.5) {
            p.pos = wrapIndex(Math.round(p.pos), len);
            p.target = p.pos;
          } else if (p.target < 0 || p.target > len - 1 || p.pos < -0.001 || p.pos > len - 0.999) {
            p.target = clamp(Math.round(p.target), 0, len - 1);
            wakePhysics();
          }
        }
        renderStageFrame();
      }
    }
    if (state.drawerMode === "search") {
      updateDrawerHtmlPreservingScroll(renderSearchDrawerHtml(false));
    } else if (state.drawerMode === "sheet") {
      updateDrawerHtmlPreservingScroll(renderSheetDrawerHtml(false));
    } else if (state.drawerMode === "mikan") {
      updateDrawerHtmlPreservingScroll(renderMikanDrawerHtml(false));
    }
  }

  function mergeFeaturedPayload(payload) {
    const incoming = Array.isArray(payload?.categories) ? payload.categories : [];
    if (!state.featured) {
      state.featured = { ...payload, categories: [...incoming] };
      return;
    }
    const incomingGroups = new Set(incoming.map((category) => category.group).filter(Boolean));
    const kept = (state.featured.categories || []).filter((category) => !incomingGroups.has(category.group));
    const byId = new Map();
    for (const category of [...kept, ...incoming]) {
      if (category?.id) byId.set(category.id, category);
    }
    state.featured = {
      ...state.featured,
      ...payload,
      categories: [...byId.values()],
    };
  }

  async function loadFeatured({ force = false } = {}) {
    if (state.featuredLoading) return state.featuredLoading;
    const params = new URLSearchParams({ group: featuredRequestGroup() });
    if (force) params.set("force", "1");
    state.featuredLoading = api(`/api/cue/featured?${params.toString()}`)
      .then((payload) => {
        if (payload && Array.isArray(payload.categories)) {
          mergeFeaturedPayload(payload);
          syncFeaturedCategory();
        }
        return state.featured;
      })
      .catch(() => state.featured)
      .finally(() => {
        state.featuredLoading = null;
      });
    return state.featuredLoading;
  }

  async function loadState({ silent = false } = {}) {
    const reqSeq = ++state.loadStateSeq;
    const featuredPromise = silent ? Promise.resolve(null) : loadFeatured();
    let data;
    try {
      data = await api("/api/cue/state");
    } finally {
      if (!silent) await featuredPromise;
    }
    if (reqSeq !== state.loadStateSeq) return;
    const fp = computeFingerprint(data);
    const changed = fp !== state.lastFingerprint;
    state.data = data;
    syncCustomListSelection();
    state.lastFingerprint = fp;
    if (changed) {
      state.cachedDiagText = "";
    }
    if (!silent) {
      state.setupMode = data.has_xunlei ? "xunlei" : data.mode || "magnet";
      // 开箱第 0 秒直达满血 3D Cover Flow 海报舞台，仅当非演示模式且 URL 显式带 #setup 才进向导页
      const wantSetup = !data.demo_mode && window.location.hash === "#setup";
      state.view = wantSetup ? "setup" : "home";
      if (state.view === "setup") {
        renderSetupView({ animate: true });
      } else {
        renderHomeView({ animate: true, choreo: "intro" });
      }
    } else if (changed) {
      if (dialogEl.open && !state.dialogClosing) {
        state.pendingSurfaceRefresh = true;
      } else {
        refreshLiveSurfaces();
      }
    }
  }

  function featuredSearchAlternates(query) {
    const key = String(query || "").trim().toLocaleLowerCase();
    if (!key) return [];
    for (const category of featuredCategories()) {
      for (const raw of category.items || []) {
        const values = [
          raw.search_query,
          raw.english_title,
          raw.original_title,
          raw.native_title,
          raw.title,
          ...(Array.isArray(raw.search_titles) ? raw.search_titles : []),
        ]
          .map((value) => String(value || "").trim())
          .filter(Boolean);
        if (!values.some((value) => value.toLocaleLowerCase() === key)) continue;
        const alternates = [];
        for (const value of values) {
          if (value.toLocaleLowerCase() === key || alternates.includes(value)) continue;
          alternates.push(value);
          if (alternates.length >= 4) break;
        }
        return alternates;
      }
    }
    return [];
  }

  async function runSearch(query, alternates = [], force = false) {
    const q = (query || "").trim();
    if (!q) return;
    if (searchInput && document.activeElement === searchInput) {
      searchInput.blur();
    }
    if (state.searchAbort) {
      state.searchAbort.abort();
    }
    const controller = new AbortController();
    state.searchAbort = controller;
    const seq = ++state.searchSeq;
    state.query = q;
    state.searching = true;
    state.selectedSearchRids.clear();
    openSearchDrawer(false);

    try {
      const altList = [];
      for (const value of alternates?.length ? alternates : featuredSearchAlternates(q)) {
        const text = String(value || "").trim();
        if (!text || text.toLocaleLowerCase() === q.toLocaleLowerCase() || altList.includes(text)) continue;
        if (text.length > 100) continue;
        altList.push(text);
        if (altList.length >= 4) break;
      }
      const searchParams = new URLSearchParams({ q });
      if (altList.length) searchParams.set("alt", altList.join("|"));
      if (force) searchParams.set("force", "1");
      const res = await api(`/api/search?${searchParams.toString()}`, { signal: controller.signal });
      if (seq !== state.searchSeq) return;
      state.searchAbort = null;
      state.searching = false;
      state.searchResults = res;
      recordSearchHistory(q);
      for (const it of res?.items || []) {
        if (it?.magnet && String(it.magnet).startsWith("magnet:?")) {
          if (it.id) setCachedMagnet(it.id, it.magnet);
          if (!it.info_hash) {
            const h = extractMagnetHash(it.magnet);
            if (h) it.info_hash = h;
          }
        }
      }
      const seedStatsTask = refreshSearchSeedStats(seq);
      if (state.drawerMode === "search") {
        drawerContent.innerHTML = renderSearchDrawerHtml(true);
      }
      prewarmVisibleSearchMagnets(seq);
      seedStatsTask.catch(() => {});
    } catch (err) {
      if (seq !== state.searchSeq || err?.name === "AbortError") return;
      state.searchAbort = null;
      state.searching = false;
      state.searchResults = {
        items: [],
        errors: [{ source: "搜索", message: sanitizeUserErrorMessage(err, "搜索失败，请检查网络连接") }],
      };
      if (state.drawerMode === "search") {
        drawerContent.innerHTML = renderSearchDrawerHtml(false);
      }
    }
  }

  async function oneClickBestSearch(btn) {
    const { filtered } = getProcessedSearchItems();
    const best = filtered[0];
    if (!best) {
      showToast("当前筛选条件下没有可用片源");
      return;
    }
    const mode = state.data?.mode || "magnet";
    const drive = state.data?.drive;
    if (mode === "xunlei" && drive?.kind === "xunlei") {
      await openDownloadConfirm({
        kind: "resource",
        rid: best.id,
        downloaderId: drive.id,
        btn,
        replaceWithBadge: true,
        label: "迅雷",
        requestedTarget: state.searchTarget || "",
      });
      return;
    }
    const oldText = btn?.textContent || "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "获取中…";
    }
    try {
      const resolved = await api(`/api/resources/${encodeURIComponent(best.id)}/resolve`, { method: "POST" });
      if (!resolved?.magnet) throw new Error("片源缺少磁力链");
      copySyncNow(resolved.magnet, "已复制最佳片源磁力", btn);
    } catch (err) {
      showToast(sanitizeUserErrorMessage(err, "最佳片源解析失败"));
    } finally {
      if (btn?.isConnected) {
        btn.disabled = false;
        btn.textContent = oldText;
      }
    }
  }

  async function copySelectedSearchMagnets(btn) {
    const { filtered } = getProcessedSearchItems();
    const picked = filtered
      .filter((item) => state.selectedSearchRids.has(item.id))
      .slice(0, 30);
    if (!picked.length) {
      showToast("请先选择要复制的片源");
      return;
    }
    const oldText = btn?.textContent || "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "解析中…";
    }
    try {
      const magnets = [];
      let failed = 0;
      for (const item of picked) {
        try {
          const magnet = await resolveResourceMagnet(item.id);
          if (magnet && magnet.startsWith("magnet:?")) magnets.push(magnet);
          else failed += 1;
        } catch {
          failed += 1;
        }
      }
      if (!magnets.length) {
        showToast("所选片源暂未解析到可用磁力");
        return;
      }
      copySyncNow(
        magnets.join("\n"),
        failed ? `已复制 ${magnets.length} 条磁力，${failed} 条解析失败` : `已复制 ${magnets.length} 条磁力`
      );
    } finally {
      if (btn?.isConnected) {
        btn.disabled = false;
        btn.textContent = oldText;
      }
    }
  }

  function openSearchBatchPicker() {
    const { filtered } = getProcessedSearchItems();
    const picked = filtered.filter((item) => state.selectedSearchRids.has(item.id));
    if (!picked.length) {
      showToast("请先选择要存入片单的片源");
      return;
    }
    const seen = new Set();
    const items = [];
    for (const entry of picked) {
      const title = cleanMovieTitle(entry.title || state.query);
      const year = entry.year || null;
      const key = `${title}|${year || ""}`;
      if (!title || seen.has(key)) continue;
      seen.add(key);
      items.push({
        title,
        year,
        poster: "",
        query: title,
        anticipated: false,
        monitorDefault: false,
      });
    }
    if (!items.length) {
      showToast("所选片源没有可加入片单的片名");
      return;
    }
    openPlaylistDialog({ mode: "picker", items });
  }

  function setCachedMagnet(rid, magnet) {
    if (!rid || !magnet || !String(magnet).startsWith("magnet:?")) return;
    if (!state.magnetCache.has(rid) && state.magnetCache.size >= 400) {
      const oldestKey = state.magnetCache.keys().next().value;
      if (oldestKey !== undefined) state.magnetCache.delete(oldestKey);
    }
    state.magnetCache.set(rid, magnet);
  }

  function getCachedMagnetSync(rid) {
    if (!rid) return "";
    const cached = state.magnetCache.get(rid);
    if (cached && cached.startsWith("magnet:?")) return cached;
    const items = state.searchResults?.items || [];
    const hit = items.find((x) => x.id === rid);
    if (hit && hit.magnet && String(hit.magnet).startsWith("magnet:?")) {
      setCachedMagnet(rid, hit.magnet);
      return hit.magnet;
    }
    return "";
  }

  function findLiveSearchActionBtn(rid, action) {
    if (!rid || !drawerContent) return null;
    return drawerContent.querySelector(`[data-action="${CSS.escape(action)}"][data-rid="${CSS.escape(rid)}"]`);
  }

  function syncResolvedMagnetToDom(rid, magnet) {
    if (!rid || !magnet || !drawerContent) return;
    const btns = drawerContent.querySelectorAll(`[data-rid="${CSS.escape(rid)}"]`);
    for (const b of btns) {
      b.dataset.magnet = magnet;
      if (b.dataset.action === "copy-magnet" && state.waitingCopyRids.has(rid)) {
        markButtonReadyToCopy(b, magnet);
      }
    }
  }

  function resolveResourceMagnet(rid, { signal } = {}) {
    const syncHit = getCachedMagnetSync(rid);
    if (syncHit) return Promise.resolve(syncHit);
    if (state.magnetInflight.has(rid)) return state.magnetInflight.get(rid);
    const p = api(`/api/resources/${encodeURIComponent(rid)}/resolve`, { method: "POST", signal })
      .then((res) => {
        const mag = res?.magnet || "";
        if (mag && mag.startsWith("magnet:?")) {
          setCachedMagnet(rid, mag);
          const h = res?.info_hash || extractMagnetHash(mag);
          const items = state.searchResults?.items || [];
          const hit = items.find((x) => x.id === rid);
          if (hit) {
            hit.magnet = mag;
            if (h) hit.info_hash = h;
          }
          syncResolvedMagnetToDom(rid, mag);
        }
        return mag;
      })
      .finally(() => {
        state.magnetInflight.delete(rid);
      });
    state.magnetInflight.set(rid, p);
    return p;
  }

  function prewarmVisibleSearchMagnets(seq = state.searchSeq) {
    if (state.prewarmAbort) {
      state.prewarmAbort.abort();
      state.prewarmAbort = null;
    }
    const { filtered } = getProcessedSearchItems();
    if (!filtered.length) return;
    const queue = [];
    for (const it of filtered) {
      if (it.id && !getCachedMagnetSync(it.id)) {
        queue.push(it.id);
        if (queue.length >= 16) break;
      }
    }
    if (!queue.length) return;
    const controller = new AbortController();
    state.prewarmAbort = controller;
    let idx = 0;
    // 局域网 HTTP/1.1 同源仅 6 条并发连接上限，限制后台预热为 2 并发，留足 4 条通道给即时搜片与操作请求
    const maxConc = window.isSecureContext ? 4 : 2;
    const concurrency = Math.min(maxConc, queue.length);
    for (let w = 0; w < concurrency; w++) {
      (async () => {
        while (
          idx < queue.length &&
          seq === state.searchSeq &&
          state.drawerMode === "search" &&
          !controller.signal.aborted
        ) {
          const rid = queue[idx++];
          try {
            await resolveResourceMagnet(rid, { signal: controller.signal });
          } catch {
            // 静默忽略单条预热失败或主动取消
          }
        }
      })();
    }
  }

  function buildFallbackDiagText() {
    const d = state.data || {};
    const payload = {
      app: "X_Cue",
      version: d.version || "",
      mode: d.mode || "",
      has_xunlei: Boolean(d.has_xunlei),
      subscriptions: d.douban ? 1 : 0,
      watchlist_count: (d.watchlist || []).length,
      tasks_count: (d.tasks || []).length,
      worker: d.worker || {},
    };
    return (
      "我在使用 X_Cue 时遇到问题，以下是自动导出的脱敏诊断信息（不含密码和令牌），请帮我分析原因并给出解决步骤：\n\n" +
      JSON.stringify(payload, null, 2)
    );
  }

  function refreshDiagnosticsSnapshot() {
    api("/api/diagnostics")
      .then((diag) => {
        if (diag) {
          state.cachedDiagText =
            "我在使用 X_Cue 时遇到问题，以下是自动导出的脱敏诊断信息（不含密码和令牌），请帮我分析原因并给出解决步骤：\n\n" +
            JSON.stringify(diag, null, 2);
        }
      })
      .catch(() => {});
  }

  function copyDiagnosticsSync(triggerBtn = null) {
    const text = state.cachedDiagText || buildFallbackDiagText();
    copySyncNow(text, "已复制脱敏诊断信息，直接发给 AI 即可", triggerBtn);
    refreshDiagnosticsSnapshot();
  }

  const DOWNLOAD_DIR_ORDER = ["movie", "tv", "anime"];
  const DOWNLOAD_DIR_TEXT = { movie: "电影", tv: "剧集", anime: "动画" };

  function xunleiDirForCategory(category) {
    return (state.xunleiDirs || []).find(
      (dir) => !dir.is_root && dir.category === category,
    ) || null;
  }

  function currentFeaturedDownloadTarget() {
    if (state.view !== "home" || activeDeckKey() !== "featured") return "";
    return activeFeaturedGroup()?.target || "";
  }

  function chooseDownloadTarget(requested = "") {
    const value = String(requested || "").trim().toLowerCase();
    if (DOWNLOAD_DIR_ORDER.includes(value)) {
      // 当前主标签对应的目录不可用时让用户显式选择，不静默换成其他分类。
      return xunleiDirForCategory(value)?.available ? value : "";
    }
    return DOWNLOAD_DIR_ORDER.find((category) => xunleiDirForCategory(category)?.available) || "";
  }

  function renderDownloadConfirmDialog() {
    const ctx = state.downloadConfirm;
    if (!ctx || !downloadDialogBody) return;
    if (ctx.error) {
      downloadDialogBody.innerHTML = `
        <div class="download-confirm">
          <p class="download-confirm-desc">${esc(ctx.error)}</p>
          <div class="download-confirm-actions">
            <button type="button" class="ghost btn-sm" data-action="close-download-dialog">关闭</button>
          </div>
        </div>`;
      return;
    }
    const isMikan = ctx.kind === "mikan";
    const title = String(ctx.subjectTitle || "").trim();
    const subgroups = isMikan && Array.isArray(ctx.subgroups) ? ctx.subgroups : [];
    const selectedSubgroupId = String(ctx.subgroupId || "");
    const subgroupOptions = subgroups
      .map(
        (group) =>
          `<option value="${esc(group.id)}" data-name="${esc(group.name)}" data-updated="${esc(group.updated || "")}" ${
            selectedSubgroupId === String(group.id) ? "selected" : ""
          }>${esc(group.name)}${group.updated ? ` · 最近更新 ${esc(group.updated)}` : ""}</option>`,
      )
      .join("");
    const subgroupPickerHtml = isMikan
      ? ctx.subgroupsError
        ? `<p class="download-subgroup-error">${esc(ctx.subgroupsError)}</p>`
        : `<label class="field-label" for="mikan-subgroup-select">字幕组（必选）</label>
           <select id="mikan-subgroup-select" class="select download-subgroup-select" aria-label="选择字幕组">
             <option value="">请选择字幕组</option>
             ${subgroupOptions}
           </select>`
      : "";
    const note = isMikan
      ? "只会订阅你选择的字幕组。选择“仅追番”只加入追番列表；选择“追番并下载”会同时下载该字幕组已有的全部剧集（按当前清晰度偏好每集只选一条），之后的新集都会自动继续下载。"
      : "确认后才会把任务提交给 NAS 迅雷。本次可选择以下三个目录之一。";
    const options = DOWNLOAD_DIR_ORDER.map((category) => {
      const dir = xunleiDirForCategory(category);
      const available = Boolean(dir?.available);
      const selected = available && ctx.target === category;
      return `
        <button
          type="button"
          class="download-dir-option ${selected ? "active" : ""}"
          data-action="download-target"
          data-target="${category}"
          ${available ? "" : "disabled"}
        >
          <span class="download-dir-radio" aria-hidden="true"></span>
          <span class="download-dir-main">
            <strong>${esc(DOWNLOAD_DIR_TEXT[category] || category)}</strong>
            <small>${esc(dir?.path || "目录暂不可用")}</small>
          </span>
          <span class="download-dir-state">${available ? "可用" : "不可用"}</span>
        </button>`;
    }).join("");
    const groupReady = !isMikan || Boolean(selectedSubgroupId);
    const canConfirm = Boolean(groupReady && ctx.target && xunleiDirForCategory(ctx.target)?.available);
    downloadDialogBody.innerHTML = `
      <div class="download-confirm">
        <h3 class="download-confirm-title">${isMikan ? "选择字幕组并追番" : "选择下载目录"}</h3>
        <p class="download-confirm-desc">${title ? `《${esc(title)}》` : ""}${esc(note)}</p>
        ${
          isMikan
            ? `<div class="download-subgroup-picker">
                 ${subgroupPickerHtml}
               </div>`
            : ""
        }
        <div class="download-dir-list" role="radiogroup" aria-label="迅雷下载目录">${options}</div>
        <div class="download-confirm-actions">
          <button type="button" class="ghost btn-sm" data-action="close-download-dialog">取消</button>
          ${
            isMikan
              ? `<button type="button" class="secondary btn-sm" data-action="confirm-mikan-follow-only" ${canConfirm ? "" : "disabled"}>仅追番</button>`
              : ""
          }
          <button type="button" class="primary btn-sm" data-action="confirm-download" ${canConfirm ? "" : "disabled"}>
            ${isMikan ? "追番并下载" : "确认下载"}
          </button>
        </div>
      </div>`;
  }

  async function openDownloadConfirm(context) {
    if (!downloadDialog || !downloadDialogBody) return;
    const resourceMode = context.kind !== "mikan";
    const conn = resourceMode
      ? (state.data?.connections || []).find((item) => item.id === context.downloaderId)
      : (state.data?.connections || []).find((item) => item.kind === "xunlei" && item.enabled);
    if (!conn || conn.kind !== "xunlei") {
      showToast("请先连接 NAS 迅雷");
      return;
    }
    const hit = resourceMode
      ? (state.searchResults?.items || []).find((item) => item.id === context.rid)
      : null;
    const subjectTitle = String(context.subjectTitle || hit?.title || hit?.name || "").trim();
    const requestedTarget =
      context.requestedTarget !== undefined
        ? context.requestedTarget
        : state.searchTarget || "";
    state.downloadConfirm = {
      ...context,
      downloaderId: conn.id,
      subjectTitle,
      target: "",
      requestedTarget,
      subgroups: [],
      subgroupsError: "",
      subgroupId: "",
      subgroupName: "",
      error: "",
    };
    const session = state.downloadConfirm;
    downloadDialogBody.innerHTML = `<div class="download-confirm"><p class="download-confirm-desc">${
      resourceMode ? "正在读取迅雷下载目录…" : "正在读取字幕组和迅雷下载目录…"
    }</p></div>`;
    if (!downloadDialog.open) downloadDialog.showModal();
    const groupsPromise = resourceMode
      ? Promise.resolve()
      : api(`/api/mikan/bangumi/${encodeURIComponent(context.bangumiId || "")}/groups`)
          .then((payload) => {
            if (state.downloadConfirm !== session) return;
            session.subgroups = Array.isArray(payload?.groups) ? payload.groups : [];
            if (!session.subgroups.length) session.subgroupsError = "该番剧暂无可选字幕组";
          })
          .catch((err) => {
            if (state.downloadConfirm !== session) return;
            session.subgroupsError = sanitizeUserErrorMessage(err, "读取字幕组失败，请稍后重试");
          });
    await Promise.all([loadXunleiDownloadDirs(), groupsPromise]);
    if (!downloadDialog.open || state.downloadConfirm !== session) return;
    if (state.xunleiDirsError) {
      session.error = state.xunleiDirsError;
    } else {
      session.target = chooseDownloadTarget(requestedTarget);
    }
    renderDownloadConfirmDialog();
  }

  function closeDownloadDialog() {
    if (downloadDialog?.open) downloadDialog.close();
  }

  async function subscribeMikanCard(
    bangumiId,
    title,
    target,
    downloadExisting = true,
    subgroupId = "",
    subgroupName = "",
  ) {
    showToast(downloadExisting ? "正在追番并读取已有剧集…" : "正在读取该字幕组 RSS 并加入追番…");
    try {
      const rssParams = new URLSearchParams({
        bangumiId: String(bangumiId || ""),
        subgroupid: String(subgroupId || ""),
      });
      const result = await api("/api/mikan/subscriptions", {
        method: "POST",
        body: {
          input: `https://mikanime.tv/RSS/Bangumi?${rssParams.toString()}`,
          name: String(title || ""),
          auto_download: true,
          download_existing: Boolean(downloadExisting),
          target,
          subgroup_name: String(subgroupName || ""),
        },
      });
      await loadState({ silent: true });
      refreshLiveSurfaces();
      showToast(result?.message || "已加入 Mikan 追番");
    } catch (err) {
      showToast(sanitizeUserErrorMessage(err, "添加 Mikan 追番失败"));
    }
  }

  async function confirmDownloadDialog({ downloadExisting = true } = {}) {
    const ctx = state.downloadConfirm;
    if (!ctx) return;
    const target = ctx.target;
    if (!target || !xunleiDirForCategory(target)?.available) {
      showToast("请选择一个可用的下载目录");
      return;
    }
    if (downloadDialog?.open) downloadDialog.close();
    state.downloadConfirm = null;
    if (ctx.kind === "mikan") {
      if (!ctx.subgroupId) {
        showToast("请选择字幕组");
        return;
      }
      await subscribeMikanCard(
        ctx.bangumiId,
        ctx.subjectTitle || ctx.title,
        target,
        downloadExisting,
        ctx.subgroupId,
        ctx.subgroupName,
      );
      syncMikanPageFollowButton();
    } else {
      const btn = ctx.btn;
      const oldText = btn?.textContent || "";
      await submitResourceToDrive(
        ctx.rid,
        ctx.downloaderId,
        btn,
        Boolean(ctx.replaceWithBadge),
        ctx.label || "迅雷",
        target,
      );
      // 未替换成徽标的按钮（搜索页次要操作、设置页手动提交）在成功后恢复可点。
      if (btn?.isConnected) {
        btn.disabled = false;
        btn.textContent = oldText;
      }
    }
  }

  async function submitResourceToDrive(rid, downloaderId, btn, replaceWithBadge = false, label = "迅雷", target = "") {
    if (!rid || !downloaderId) {
      showToast("请先选择有效的下载连接");
      return null;
    }
    btn.disabled = true;
    const oldText = btn.textContent;
    btn.textContent = "提交中…";
    try {
      const task = await api("/api/tasks", {
        method: "POST",
        body: {
          resource_id: rid,
          downloader_id: downloaderId,
          ...(target ? { target } : {}),
        },
      });
      if (task?.id && rid) {
        state.taskByRid.set(rid, task.id);
        const hit = (state.searchResults?.items || []).find((x) => x.id === rid);
        if (hit && task.info_hash) hit.info_hash = task.info_hash;
      }
      if (replaceWithBadge && btn.isConnected) {
        const badgeEl = document.createElement("span");
        badgeEl.className = "badge blue num";
        badgeEl.textContent = "正在nas下载";
        btn.replaceWith(badgeEl);
      }
      await loadState({ silent: true });
      refreshLiveSurfaces();
      showToast(`已提交到 ${label === "CD2" ? "CD2" : "NAS 迅雷"}`);
      return task;
    } catch (err) {
      if (btn.isConnected) {
        btn.disabled = false;
        btn.textContent = oldText;
      }
      showToast(sanitizeUserErrorMessage(err, `提交${label}失败`));
      return null;
    }
  }

  async function submitResourceToXunlei(rid, btn) {
    const conn = (state.data?.connections || []).find((c) => c.kind === "xunlei" && c.enabled);
    if (!conn) {
      showToast("请先在设置中连接 NAS 迅雷");
      openSettingsDialog();
      if (!state.data?.demo_mode) {
        state.settingsMode = "xunlei";
        renderSettingsDialog();
      }
      return;
    }
    await openDownloadConfirm({
      kind: "resource",
      rid,
      downloaderId: conn.id,
      btn,
      replaceWithBadge: false,
      label: "迅雷",
      requestedTarget: state.searchTarget || "",
    });
  }

  async function saveXunleiConnection(scope, btn) {
    const inputId = scope === "setup" ? "#setup-xunlei-url-input" : "#settings-xunlei-url-input";
    const pathInputId = scope === "setup" ? "#setup-xunlei-path-input" : "#settings-xunlei-path-input";
    const url = ($(inputId)?.value || "").trim();
    const downloadPath = ($(pathInputId)?.value || "").trim();
    const minFreeId = scope === "setup" ? "#setup-xunlei-min-free-input" : "#settings-xunlei-min-free-input";
    const minFree = ($(minFreeId)?.value || "").trim() || "0";
    const autoInput = scope === "settings" ? $("#settings-xunlei-auto-category") : null;
    if (!url) {
      showToast("请填写官方迅雷客户端的本地地址");
      return;
    }
    const existing = (state.data?.connections || []).find((c) => c.kind === "xunlei");
    btn.disabled = true;
    const oldText = btn.textContent;
    btn.textContent = "连接中…";
    try {
      const config = { url, download_path: downloadPath, min_free_gb: minFree };
      if (scope === "settings") {
        config.auto_category = autoInput?.checked ? "1" : "";
      }
      // The server verifies the official client before overwriting an existing connection.
      const saved = await api("/api/connections", {
        method: "POST",
        body: {
          ...(existing ? { id: existing.id } : {}),
          name: existing?.name || "飞牛迅雷",
          kind: "xunlei",
          config,
          enabled: true,
        },
      });
      await api("/api/cue/mode", { method: "POST", body: { mode: "xunlei", setup_done: true } });
      await loadState({ silent: true });
      refreshLiveSurfaces();
      if (scope === "setup") {
        state.setupMode = "xunlei";
        if (state.view === "setup") renderSetupView({ animate: false, preserveDrafts: true });
      } else if (dialogEl.open && !state.dialogClosing) {
        state.settingsMode = "xunlei";
        renderSettingsDialog({ preserveDrafts: true });
      }
      const savedPath = saved?.config?.download_path || "";
      showToast(savedPath ? `已连接 NAS 迅雷，下载到 ${savedPath}` : "已连接 NAS 迅雷（使用迅雷默认下载目录）");
      if (scope === "settings") loadXunleiDownloadDirs();
    } catch (err) {
      showToast(sanitizeUserErrorMessage(err, "连接迅雷失败"));
    } finally {
      if (btn.isConnected) {
        btn.disabled = false;
        btn.textContent = oldText;
      }
    }
  }

  async function finishSetup() {
    const finishBtn = $("#setup-finish-btn");
    const origText = finishBtn ? finishBtn.textContent : "";
    const doubanInput = ($("#setup-douban-input")?.value || "").trim();
    if (doubanInput) {
      if (finishBtn) finishBtn.textContent = "正在同步豆瓣…";
      try {
        const res = await api("/api/cue/douban", { method: "POST", body: { input: doubanInput, enabled: true } });
        if (res?.sync_error) {
          showToast(`豆瓣同步失败：${res.sync_error}`);
          if (finishBtn) finishBtn.textContent = origText;
          return;
        }
      } catch (err) {
        showToast(sanitizeUserErrorMessage(err, "豆瓣配置有误"));
        if (finishBtn) finishBtn.textContent = origText;
        return;
      }
    }
    if (state.setupMode === "xunlei") {
      if (!state.data?.drive) {
        showToast("请先连接迅雷，或切到“纯复制磁力”模式");
        if (finishBtn) finishBtn.textContent = origText;
        return;
      }
      await api("/api/cue/mode", { method: "POST", body: { mode: "xunlei", setup_done: true } });
    } else {
      await api("/api/cue/mode", { method: "POST", body: { mode: "magnet", setup_done: true } });
    }
    if (window.location.hash === "#setup") {
      history.replaceState(null, "", "#home");
    }
    await loadState({ silent: false });
    showToast("配置已保存");
  }

  function syncSearchInputDecor() {
    if (!searchInput) return;
    if (searchClear) searchClear.hidden = !searchInput.value;
  }

  /* ---------- 全局事件代理 ---------- */

  document.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-action]");
    if (!btn) return;
    const action = btn.dataset.action;

    try {
      if (action === "cue-center") {
        cueCenterFilm();
      } else if (action === "switch-deck") {
        const nextDeck = btn.dataset.deck;
        if (state.deck !== nextDeck) {
          const curItems = currentDeckItems();
          if (curItems.length > 0) {
            const curRound = Math.round(state.phys.pos);
            state.savedPosByDeck[activeDeckPositionKey()] =
              curItems.length >= 8 ? wrapIndex(curRound, curItems.length) : clamp(curRound, 0, curItems.length - 1);
          }
          state.deck = nextDeck;
          closeDrawer();
          renderHomeView({ animate: true, choreo: "switch" });
        }
      } else if (action === "select-playlist") {
        selectCustomPlaylist(btn.dataset.listId || "");
      } else if (action === "open-playlist-manager") {
        openPlaylistDialog({ mode: "manage", focusCreate: btn.dataset.create === "1" });
      } else if (action === "playlist-pick") {
        const title = String(btn.dataset.title || "").trim();
        if (!title) {
          showToast("没有可保存的影片名称");
          return;
        }
        const year = Number(btn.dataset.year);
        openPlaylistDialog({
          mode: "picker",
          item: {
            title,
            year: Number.isInteger(year) && year > 0 ? year : null,
            poster: safePlaylistPoster(btn.dataset.poster),
            query: String(btn.dataset.query || title).trim() || title,
            anticipated: btn.dataset.anticipated === "1",
          },
        });
      } else if (action === "playlist-add") {
        const list = customPlaylists()[Number(btn.dataset.listIndex)];
        if (list) await addPlaylistPickerItem(list.id, btn);
      } else if (action === "playlist-item-up") {
        await moveCustomPlaylistItem(btn.dataset.listId || "", btn.dataset.itemId || "", -1, btn);
      } else if (action === "playlist-item-down") {
        await moveCustomPlaylistItem(btn.dataset.listId || "", btn.dataset.itemId || "", 1, btn);
      } else if (action === "playlist-export") {
        exportCustomPlaylistsJson();
      } else if (action === "playlist-monitor") {
        await setCustomPlaylistMonitor(
          btn.dataset.listId || "",
          btn.dataset.itemId || "",
          { monitor: btn.dataset.next === "1" },
          btn
        );
      } else if (action === "playlist-auto") {
        await setCustomPlaylistMonitor(
          btn.dataset.listId || "",
          btn.dataset.itemId || "",
          { auto_download: btn.dataset.next === "1" },
          btn
        );
      } else if (action === "playlist-rename") {
        await renameCustomPlaylist(btn.dataset.listId || "", btn);
      } else if (action === "playlist-delete") {
        await deleteCustomPlaylist(btn.dataset.listId || "", btn);
      } else if (action === "playlist-remove-item") {
        await removeCustomPlaylistItem(btn.dataset.listId || "", btn.dataset.itemId || "", btn);
      } else if (action === "close-playlist-dialog") {
        closePlaylistDialog();
      } else if (action === "featured-group") {
        const nextGroup = btn.dataset.group || "";
        if (nextGroup && nextGroup !== state.featuredGroup) {
          const curItems = currentDeckItems();
          if (curItems.length > 0) {
            const curRound = Math.round(state.phys.pos);
            state.savedPosByDeck[activeDeckPositionKey()] =
              curItems.length >= 8 ? wrapIndex(curRound, curItems.length) : clamp(curRound, 0, curItems.length - 1);
          }
          state.featuredGroup = nextGroup;
          saveFeaturedGroup(nextGroup);
          state.featuredCategory = "";
          if (nextGroup !== "mikan") {
            try {
              await ensureFeaturedGroupLoaded(nextGroup);
            } catch {
              showToast("该榜单分组暂时无法加载，请稍后重试");
            }
          }
          if (state.featuredGroup !== nextGroup) return;
          syncFeaturedCategory();
          renderHomeView({ animate: true, choreo: "switch" });
        }
      } else if (action === "featured-category") {
        switchFeaturedCategory(btn.dataset.cat || "");
      } else if (action === "featured-genre-step") {
        stepFeaturedGenre(Number(btn.dataset.dir) || 1);
      } else if (action === "focus-featured") {
        focusFeaturedIndex(Number(btn.dataset.index));
      } else if (action === "refresh-featured") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          const payload = await loadFeatured({ force: true });
          if (state.view === "home" && activeDeckKey() === "featured") {
            renderHomeView({ animate: true, choreo: "switch" });
          }
          showToast(payload?.categories?.length ? "精选榜单已更新" : "精选榜单暂时仍不可用");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "open-featured-detail") {
        openFeaturedDetail();
      } else if (action === "close-background-detail") {
        closeBackgroundJobDetail();
      } else if (action === "close-featured-detail") {
        closeFeaturedDetail();
      } else if (action === "close-download-dialog") {
        closeDownloadDialog();
      } else if (action === "download-target") {
        const ctx = state.downloadConfirm;
        const target = btn.dataset.target || "";
        if (ctx && xunleiDirForCategory(target)?.available) {
          ctx.target = target;
          renderDownloadConfirmDialog();
        }
      } else if (action === "confirm-download") {
        await confirmDownloadDialog();
      } else if (action === "confirm-mikan-follow-only") {
        await confirmDownloadDialog({ downloadExisting: false });
      } else if (action === "clear-tmdb-token") {
        if (btn.disabled) return;
        const confirmed = window.confirm(
          "清除保存在 X_Cue 中的 TMDB 令牌？环境变量中的令牌（如果有）会重新生效，已缓存的中文资料不会删除。",
        );
        if (!confirmed) return;
        await applyTmdbToken("", btn);
      } else if (action === "mikan-day") {
        state.mikanDay = String(btn.dataset.day || "0");
        renderHomeView({ animate: false, choreo: "done" });
      } else if (action === "mikan-browse-retry") {
        state.mikanBrowseError = "";
        await loadMikanBrowse({ force: true });
      } else if (action === "mikan-preview") {
        openMikanPreview(btn.dataset.bangumi || "", btn.dataset.title || "");
      } else if (action === "close-mikan-preview") {
        closeMikanPreview();
      } else if (action === "mikan-page-follow") {
        if (btn.disabled) return;
        await openDownloadConfirm({
          kind: "mikan",
          bangumiId: btn.dataset.bangumi || "",
          subjectTitle: btn.dataset.title || "",
          requestedTarget: "anime",
        });
      } else if (action === "mikan-follow") {
        if (btn.disabled) return;
        await openDownloadConfirm({
          kind: "mikan",
          bangumiId: btn.dataset.bangumi || "",
          subjectTitle: btn.dataset.title || "",
          requestedTarget: "anime",
        });
      } else if (action === "open-mikan") {
        openMikanDrawer();
      } else if (action === "open-settings-douban") {
        openSettingsDialogFromOverlay({ focusDouban: true });
      } else if (action === "open-settings-advanced") {
        openSettingsDialogFromOverlay({ openAdvanced: true });
      } else if (action === "close-dialog") {
        closeDialog();
      } else if (action === "close-drawer") {
        closeDrawer();
      } else if (action === "back-to-sheet") {
        restoreSheetFromSearch();
      } else if (action === "retry-search") {
        if (state.query) await runSearch(state.query, [], true);
      } else if (action === "open-sheet") {
        openSheetDrawer(btn.dataset.tab || "watchlist");
      } else if (action === "sheet-tab") {
        state.sheetTab = btn.dataset.tab || "watchlist";
        drawerContent.innerHTML = renderSheetDrawerHtml(true);
        if (state.sheetTab === "xunlei") loadXunleiRemoteTasks();
      } else if (action === "focus-on-stage") {
        const key = btn.dataset.key || "";
        const wlId = btn.dataset.wlId || "";
        const cleanTitle = btn.dataset.clean || "";
        let mine = buildMineDeck();
        let idx = mine.findIndex(
          (x) =>
            x.key === key ||
            (wlId && x.wlId === wlId) ||
            (cleanTitle && x.cleanKey === cleanTitle)
        );
        if (idx < 0 && state.customListId) {
          state.customListId = "";
          saveCustomListId("");
          mine = buildMineDeck();
          idx = mine.findIndex(
            (x) =>
              x.key === key ||
              (wlId && x.wlId === wlId) ||
              (cleanTitle && x.cleanKey === cleanTitle)
          );
        }
        if (idx >= 0) {
          const switchedDeck = state.deck !== "mine" || !$("#cf-track");
          state.deck = "mine";
          state.savedPosByDeck[activeDeckPositionKey()] = idx;
          closeDrawer();
          if (switchedDeck) {
            renderHomeView({ animate: true, choreo: "switch" });
          } else {
            renderTopbarAndDock();
            const subEl = $("#hero-sub");
            if (subEl) subEl.textContent = computeHeroSubtitle();
            const len = mine.length;
            if (len >= 8) {
              // 按模 len 最短圆周距离滑过去，绝不狂甩 200 张卡
              const baseRound = Math.round(state.phys.pos);
              const curMod = wrapIndex(baseRound, len);
              let delta = idx - curMod;
              if (delta > len / 2) delta -= len;
              else if (delta < -len / 2) delta += len;
              state.phys.target = baseRound + delta;
            } else {
              state.phys.target = clampTargetIfNonCircular(idx);
            }
            wakePhysics();
          }
        }
      } else if (action === "watch-item") {
        btn.disabled = true;
        btn.textContent = "开启中…";
        try {
          await api(`/api/watchlist/${encodeURIComponent(btn.dataset.wid)}/watch`, { method: "POST" });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          showToast("已开启自动追更，正在后台检索高清片源");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "watch-all-baseline") {
        btn.disabled = true;
        const old = btn.textContent;
        btn.textContent = "正在开启…";
        try {
          const r = await api("/api/watchlist/watch-all", { method: "POST" });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          if (dialogEl.open && !state.dialogClosing) renderSettingsDialog({ preserveDrafts: true });
          showToast(`已将 ${r.updated || 0} 部既往想看纳入自动追更`);
        } finally {
          if (btn.isConnected) {
            btn.disabled = false;
            btn.textContent = old;
          }
        }
      } else if (action === "top-douban") {
        if (!state.data?.douban) {
          openSettingsDialog({ focusDouban: true });
        } else {
          btn.disabled = true;
          const origText = btn.textContent;
          btn.textContent = "同步中…";
          try {
            await api(`/api/subscriptions/${encodeURIComponent(state.data.douban.id)}/sync`, { method: "POST" });
            await loadState({ silent: true });
            refreshLiveSurfaces();
            showToast("豆瓣想看已同步");
          } finally {
            btn.disabled = false;
            btn.textContent = origText;
          }
        }
      } else if (action === "setup-mode") {
        state.setupMode = btn.dataset.mode;
        renderSetupView({ animate: false });
      } else if (action === "setup-finish") {
        btn.disabled = true;
        try {
          await finishSetup();
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "setup-skip") {
        if (window.location.hash === "#setup") history.replaceState(null, "", "#home");
        await loadState({ silent: false });
      } else if (action === "xunlei-save") {
        await saveXunleiConnection(btn.dataset.scope || "settings", btn);
      } else if (action === "xunlei-refresh-dirs") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          await loadXunleiDownloadDirs();
          showToast(state.xunleiDirsError ? state.xunleiDirsError : "已刷新迅雷下载目录");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "xunlei-unbind") {
        btn.disabled = true;
        try {
          await api("/api/cue/xunlei", { method: "DELETE" });
          await loadState({ silent: true });
          state.settingsMode = state.data?.mode || "magnet";
          state.setupMode = state.data?.has_xunlei ? "xunlei" : state.data?.mode || "magnet";
          state.xunleiDirs = [];
          state.xunleiDirsConnectionId = "";
          state.xunleiTasks = [];
          state.xunleiTasksSeq += 1;
          state.xunleiDirsSeq += 1;
          refreshLiveSurfaces();
          if (dialogEl.open && !state.dialogClosing) renderSettingsDialog({ preserveDrafts: true });
          else if (state.view === "setup") renderSetupView({ animate: false, preserveDrafts: true });
          showToast("已断开迅雷连接");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "settings-mode") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          state.settingsMode = btn.dataset.mode;
          if (state.settingsMode === "xunlei" && state.data?.drive && state.data?.mode !== "xunlei") {
            await api("/api/cue/mode", { method: "POST", body: { mode: "xunlei", setup_done: true } });
            await loadState({ silent: true });
            refreshLiveSurfaces();
            showToast("已切换为迅雷自动下载模式");
          } else if (state.settingsMode === "magnet" && state.data?.mode !== "magnet") {
            await api("/api/cue/mode", { method: "POST", body: { mode: "magnet", setup_done: true } });
            await loadState({ silent: true });
            refreshLiveSurfaces();
            showToast("已切换为纯复制磁力模式");
          }
          if (dialogEl.open && !state.dialogClosing) renderSettingsDialog({ preserveDrafts: true });
          if (state.settingsMode === "xunlei" && (state.data.connections || []).some((c) => c.kind === "xunlei")) {
            loadXunleiDownloadDirs();
          }
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "apply-magnet-mode") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          await api("/api/cue/mode", { method: "POST", body: { mode: "magnet", setup_done: true } });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          if (dialogEl.open && !state.dialogClosing) renderSettingsDialog({ preserveDrafts: true });
          showToast("已切换为纯复制磁力模式");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "open-xunlei-bind") {
        const hadDrawer = Boolean(state.drawerMode);
        if (hadDrawer && state.overlayDepth > 1) popOverlayHistoryTo(1);
        closeDrawer({ keepHistory: hadDrawer });
        openSettingsDialog();
        if (!state.data?.demo_mode) {
          state.settingsMode = "xunlei";
          renderSettingsDialog();
          if ((state.data.connections || []).some((c) => c.kind === "xunlei")) loadXunleiDownloadDirs();
        }
      } else if (action === "reopen-setup") {
        closeDialog();
        closeDrawer();
        if (!state.data?.demo_mode && window.location.hash !== "#setup") {
          history.replaceState(null, "", "#setup");
        }
        contentEl.classList.add("view-fading");
        setTimeout(() => {
          contentEl.classList.remove("view-fading");
          state.view = "setup";
          state.setupMode = state.data?.has_xunlei ? "xunlei" : state.data?.mode || "magnet";
          renderSetupView({ animate: true });
        }, 200);
      } else if (action === "copy-lan-url") {
        const url = btn.dataset.url || resolveLanShortcutUrl(state.data);
        copySyncNow(url, "已复制快捷指令接口地址，可在 iPhone 快捷指令中直接粘贴", btn);
      } else if (action === "disable-remote-access") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          const wasExternal = Boolean(state.data?.is_external_request);
          await api("/api/cue/remote-access", { method: "POST", body: { enabled: false, password: "" } });
          if (wasExternal) {
            window.location.replace("/");
            return;
          }
          await loadState({ silent: true });
          refreshLiveSurfaces();
          if (dialogEl.open && !state.dialogClosing) renderSettingsDialog({ preserveDrafts: true });
          showToast("已关闭外网访问，恢复公网自动拦截");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "remote-logout") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          await api("/api/auth/logout", { method: "POST" });
          window.location.replace("/");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "copy-deploy-cmd") {
        const which = btn.dataset.cmd;
        const txt = which === "win" ? DEMO_CMD_WIN : which === "fnos" ? DEMO_CMD_FNOS : DEMO_CMD_MAC;
        const label = which === "fnos" ? "已复制飞牛 Compose 配置，打开飞牛 Docker 粘贴即可" : "已复制一键启动命令";
        copySyncNow(txt, label, btn);
      } else if (action === "copy-diag") {
        copyDiagnosticsSync(btn);
      } else if (action === "background-refresh") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          await loadBackgroundJobs();
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "localization-retry") {
        if (btn.disabled) return;
        const mode = btn.dataset.mode === "pending" ? "pending" : "failed";
        const oldText = btn.textContent;
        btn.disabled = true;
        btn.textContent = "重新排队中…";
        try {
          const result = await api("/api/cue/localization/retry", {
            method: "POST",
            body: { mode },
          });
          await loadBackgroundJobs({ silent: true });
          showToast(
            result?.cleared
              ? `已重新排队 ${result.cleared} 条本地化任务`
              : mode === "failed"
                ? "当前没有失败条目"
                : "当前没有待补全条目"
          );
        } catch (err) {
          showToast(sanitizeUserErrorMessage(err, "重新排队失败"));
          if (btn.isConnected) btn.textContent = oldText;
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "filter-res") {
        state.filterRes = btn.dataset.res;
        saveSearchPrefs();
        if (state.drawerMode === "search") {
          drawerContent.innerHTML = renderSearchDrawerHtml(true);
          prewarmVisibleSearchMagnets(state.searchSeq);
        }
      } else if (action === "filter-feature") {
        state.filterFeature = btn.dataset.feature || "all";
        saveSearchPrefs();
        if (state.drawerMode === "search") {
          drawerContent.innerHTML = renderSearchDrawerHtml(false);
          prewarmVisibleSearchMagnets(state.searchSeq);
        }
      } else if (action === "filter-size") {
        state.filterSize = btn.dataset.size || "all";
        saveSearchPrefs();
        if (state.drawerMode === "search") {
          drawerContent.innerHTML = renderSearchDrawerHtml(false);
          prewarmVisibleSearchMagnets(state.searchSeq);
        }
      } else if (action === "filter-seeds") {
        state.filterSeeds = String(btn.dataset.seeds || "all");
        saveSearchPrefs();
        if (state.drawerMode === "search") {
          drawerContent.innerHTML = renderSearchDrawerHtml(false);
          prewarmVisibleSearchMagnets(state.searchSeq);
        }
      } else if (action === "toggle-seed-unknown") {
        state.hideUnknownSeeds = !state.hideUnknownSeeds;
        saveSearchPrefs();
        if (state.drawerMode === "search") {
          drawerContent.innerHTML = renderSearchDrawerHtml(false);
          prewarmVisibleSearchMagnets(state.searchSeq);
        }
      } else if (action === "search-sort") {
        state.searchSort = btn.dataset.sort || "smart";
        saveSearchPrefs();
        if (state.drawerMode === "search") {
          drawerContent.innerHTML = renderSearchDrawerHtml(false);
          prewarmVisibleSearchMagnets(state.searchSeq);
        }
      } else if (action === "search-clear-filters") {
        Object.assign(state, SEARCH_PREF_DEFAULTS);
        saveSearchPrefs();
        if (state.drawerMode === "search") {
          drawerContent.innerHTML = renderSearchDrawerHtml(false);
          prewarmVisibleSearchMagnets(state.searchSeq);
        }
      } else if (action === "search-history") {
        const query = btn.dataset.query || "";
        if (!query) return;
        if (searchInput) searchInput.value = query;
        state.searchFilledFromCard = true;
        syncSearchInputDecor();
        await runSearch(query);
      } else if (action === "search-history-clear") {
        state.searchHistory = [];
        saveStoredJson(SEARCH_HISTORY_STORAGE, []);
        if (state.drawerMode === "search") drawerContent.innerHTML = renderSearchDrawerHtml(false);
      } else if (action === "search-favorites-clear") {
        state.searchFavorites = [];
        saveStoredJson(SEARCH_FAVORITES_STORAGE, []);
        if (state.drawerMode === "search") drawerContent.innerHTML = renderSearchDrawerHtml(false);
      } else if (action === "search-favorite-remove") {
        const index = Number(btn.dataset.index);
        if (!Number.isInteger(index)) return;
        state.searchFavorites.splice(index, 1);
        saveStoredJson(SEARCH_FAVORITES_STORAGE, state.searchFavorites);
        if (state.drawerMode === "search") drawerContent.innerHTML = renderSearchDrawerHtml(false);
      } else if (action === "search-favorite-apply") {
        const index = Number(btn.dataset.index);
        const favorite = state.searchFavorites[index];
        if (!favorite) return;
        state.filterRes = favorite.filterRes;
        state.filterFeature = favorite.filterFeature;
        state.filterSize = favorite.filterSize;
        state.filterSeeds = String(favorite.filterSeeds || "all");
        state.hideUnknownSeeds = Boolean(favorite.hideUnknownSeeds);
        state.searchSort = favorite.searchSort;
        saveSearchPrefs();
        if (searchInput) searchInput.value = favorite.query;
        state.searchFilledFromCard = true;
        syncSearchInputDecor();
        await runSearch(favorite.query);
      } else if (action === "search-favorite-toggle") {
        const query = String(state.query || "").trim();
        if (!query) return;
        const condition = searchCondition();
        const index = state.searchFavorites.findIndex(
          (item) => item.query === query && sameSearchCondition(item, condition)
        );
        if (index >= 0) {
          state.searchFavorites.splice(index, 1);
          showToast("已移除当前条件收藏");
        } else {
          state.searchFavorites.unshift({ query, ...condition });
          state.searchFavorites = state.searchFavorites.slice(0, 20);
          showToast("已收藏当前关键词、筛选和排序");
        }
        saveStoredJson(SEARCH_FAVORITES_STORAGE, state.searchFavorites);
        if (state.drawerMode === "search") drawerContent.innerHTML = renderSearchDrawerHtml(false);
      } else if (action === "search-batch-clear") {
        state.selectedSearchRids.clear();
        if (state.drawerMode === "search") drawerContent.innerHTML = renderSearchDrawerHtml(false);
      } else if (action === "search-batch-copy") {
        await copySelectedSearchMagnets(btn);
      } else if (action === "search-batch-playlist") {
        openSearchBatchPicker();
      } else if (action === "search-best") {
        await oneClickBestSearch(btn);
      } else if (action === "search-monitor") {
        openSearchMonitorPicker();
      } else if (action === "save-drive") {
        const dl = btn.dataset.downloader || state.data?.drive?.id;
        const conn = (state.data?.connections || []).find((item) => item.id === dl);
        const label = conn?.kind === "cd2" ? "CD2" : "迅雷";
        if (conn?.kind === "xunlei") {
          await openDownloadConfirm({
            kind: "resource",
            rid: btn.dataset.rid,
            downloaderId: dl,
            btn,
            replaceWithBadge: true,
            label: "迅雷",
            requestedTarget: state.searchTarget || "",
          });
        } else {
          await submitResourceToDrive(btn.dataset.rid, dl, btn, true, label);
        }
      } else if (action === "xunlei-download") {
        await submitResourceToXunlei(btn.dataset.rid, btn);
      } else if (action === "copy-magnet") {
        const rid = btn.dataset.rid;
        const readyMag = btn.dataset.magnet || getCachedMagnetSync(rid);
        if (readyMag && readyMag.startsWith("magnet:?")) {
          state.waitingCopyRids.delete(rid);
          copySyncNow(readyMag, "已复制磁力链", btn);
          return;
        }
        const reqSeq = state.searchSeq;
        const orig = rememberOrigButtonLabel(btn, "复制磁力");
        if (
          window.isSecureContext &&
          navigator.clipboard &&
          typeof navigator.clipboard.write === "function" &&
          typeof window.ClipboardItem === "function"
        ) {
          btn.disabled = true;
          state.waitingCopyRids.add(rid);
          btn.textContent = "获取中…";
          try {
            const blobPromise = resolveResourceMagnet(rid).then((mag) => {
              if (!mag || !mag.startsWith("magnet:?")) throw new Error("无效的磁力链");
              return new Blob([mag], { type: "text/plain" });
            });
            await navigator.clipboard.write([new window.ClipboardItem({ "text/plain": blobPromise })]);
            state.waitingCopyRids.delete(rid);
            if (reqSeq !== state.searchSeq || state.drawerMode !== "search") return;
            const liveBtn = findLiveSearchActionBtn(rid, "copy-magnet") || btn;
            liveBtn.disabled = false;
            flashCopiedButton(liveBtn, orig);
            showToast("已复制磁力链");
          } catch (err) {
            if (reqSeq !== state.searchSeq || state.drawerMode !== "search") {
              state.waitingCopyRids.delete(rid);
              return;
            }
            const liveBtn = findLiveSearchActionBtn(rid, "copy-magnet") || btn;
            liveBtn.disabled = false;
            let lateMag = getCachedMagnetSync(rid);
            if (!lateMag && state.magnetInflight.has(rid)) {
              try {
                lateMag = await state.magnetInflight.get(rid);
              } catch {
                lateMag = "";
              }
            }
            if (reqSeq !== state.searchSeq || state.drawerMode !== "search") {
              state.waitingCopyRids.delete(rid);
              return;
            }
            const curBtn = findLiveSearchActionBtn(rid, "copy-magnet") || liveBtn;
            if (lateMag && lateMag.startsWith("magnet:?")) {
              if (execCopyFallback(lateMag)) {
                state.waitingCopyRids.delete(rid);
                flashCopiedButton(curBtn, orig);
                showToast("已复制磁力链");
              } else {
                markButtonReadyToCopy(curBtn, lateMag);
                showToast("磁力已就绪，再点一下即可复制");
              }
            } else {
              state.waitingCopyRids.delete(rid);
              curBtn.classList.remove("is-ready-copy");
              curBtn.textContent = orig;
              showToast(sanitizeUserErrorMessage(err, "获取磁力链失败，请稍后重试"));
            }
          }
          return;
        }
        btn.disabled = true;
        state.waitingCopyRids.add(rid);
        btn.textContent = "获取中…";
        try {
          const magnet = await resolveResourceMagnet(rid);
          if (!magnet || !magnet.startsWith("magnet:?")) throw new Error("无效的磁力链");
          if (reqSeq !== state.searchSeq || state.drawerMode !== "search") {
            state.waitingCopyRids.delete(rid);
            return;
          }
          const liveBtn = findLiveSearchActionBtn(rid, "copy-magnet") || btn;
          liveBtn.disabled = false;
          if (execCopyFallback(magnet)) {
            state.waitingCopyRids.delete(rid);
            flashCopiedButton(liveBtn, orig);
            showToast("已复制磁力链");
          } else {
            markButtonReadyToCopy(liveBtn, magnet);
            showToast("磁力已就绪，再点一下即可复制");
          }
        } catch (err) {
          state.waitingCopyRids.delete(rid);
          if (reqSeq !== state.searchSeq || state.drawerMode !== "search") return;
          const liveBtn = findLiveSearchActionBtn(rid, "copy-magnet") || btn;
          liveBtn.disabled = false;
          liveBtn.classList.remove("is-ready-copy");
          liveBtn.textContent = orig;
          showToast(sanitizeUserErrorMessage(err, "获取磁力链失败，请稍后重试"));
        }
      } else if (action === "copy-raw-magnet") {
        copySyncNow(btn.dataset.magnet || "", "已复制高清磁力链", btn);
      } else if (action === "quick-search") {
        const title = btn.dataset.title || "";
        if (state.drawerMode === "sheet") {
          const curBody = $(".drawer-body", drawerContent);
          state.returnToSheet = {
            tab: state.sheetTab,
            filter: state.sheetFilter,
            scrollTop: curBody ? curBody.scrollTop : 0,
          };
        }
        if (searchInput) {
          searchInput.value = title;
          state.searchFilledFromCard = true;
          syncSearchInputDecor();
        }
        state.searchTarget = "";
        await runSearch(title);
      } else if (action === "sync-douban") {
        btn.disabled = true;
        const orig = btn.textContent;
        btn.textContent = "同步中…";
        try {
          await api(`/api/subscriptions/${encodeURIComponent(btn.dataset.sid)}/sync`, { method: "POST" });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          showToast("豆瓣想看已同步");
        } finally {
          if (btn.isConnected) {
            btn.disabled = false;
            btn.textContent = orig;
          }
        }
      } else if (action === "task-retry") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          await api(`/api/tasks/${encodeURIComponent(btn.dataset.tid)}/retry`, { method: "POST", body: {} });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          showToast("已重新排队提交");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "task-retry-confirm") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          await api(`/api/tasks/${encodeURIComponent(btn.dataset.tid)}/retry`, {
            method: "POST",
            body: { confirm_not_submitted: true },
          });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          showToast("已重新提交到迅雷");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "task-cancel") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          await api(`/api/tasks/${encodeURIComponent(btn.dataset.tid)}/cancel`, { method: "POST" });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          showToast("已取消任务");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "task-delete") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          await api(`/api/tasks/${encodeURIComponent(btn.dataset.tid)}`, { method: "DELETE" });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          showToast("已移除任务记录");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "tasks-cancel-queued") {
        if (btn.disabled) return;
        const confirmed = window.confirm(
          "取消全部仍在本地排队的任务？已经提交给迅雷的任务不受影响。"
        );
        if (!confirmed) return;
        btn.disabled = true;
        try {
          const result = await api("/api/tasks/cancel-queued", { method: "POST" });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          showToast(`已取消 ${Number(result?.cancelled) || 0} 条排队任务`);
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "tasks-retry-failed") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          const result = await api("/api/tasks/retry-failed", { method: "POST" });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          showToast(`已重新排队 ${Number(result?.retried) || 0} 条失败任务`);
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "xunlei-task-delete") {
        if (btn.disabled) return;
        const confirmed = window.confirm(
          "确定从迅雷客户端删除这个任务吗？X_Cue 不会额外删除已下载文件，文件是否保留由迅雷客户端决定。"
        );
        if (!confirmed) return;
        btn.disabled = true;
        try {
          await api(`/api/xunlei/tasks/${encodeURIComponent(btn.dataset.xid)}`, { method: "DELETE" });
          await loadState({ silent: true });
          await loadXunleiRemoteTasks({ silent: true });
          refreshLiveSurfaces();
          showToast("已从迅雷删除任务");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "xunlei-select-all") {
        const ids = (state.xunleiTasks || []).map((task) => task.id).filter(Boolean);
        const allSelected = ids.length > 0 && ids.every((id) => state.xunleiSelected.has(id));
        state.xunleiSelected.clear();
        if (!allSelected) ids.forEach((id) => state.xunleiSelected.add(id));
        if (state.drawerMode === "sheet" && state.sheetTab === "xunlei") {
          drawerContent.innerHTML = renderSheetDrawerHtml(false);
        }
      } else if (action === "xunlei-batch-delete") {
        if (btn.disabled) return;
        const visibleIds = new Set((state.xunleiTasks || []).map((task) => task.id));
        const ids = [...state.xunleiSelected].filter((id) => visibleIds.has(id));
        if (!ids.length) {
          showToast("请先选择要删除的迅雷任务");
          return;
        }
        const confirmed = window.confirm(
          `确定从迅雷客户端删除选中的 ${ids.length} 个任务吗？X_Cue 不会额外删除已下载文件，文件是否保留由迅雷客户端决定。`
        );
        if (!confirmed) return;
        btn.disabled = true;
        try {
          const result = await api("/api/xunlei/tasks/batch-delete", {
            method: "POST",
            body: { task_ids: ids },
          });
          await loadState({ silent: true });
          await loadXunleiRemoteTasks({ silent: true });
          refreshLiveSurfaces();
          showToast(
            result?.failed?.length
              ? `已删除 ${Number(result.deleted) || 0} 个，${result.failed.length} 个失败`
              : `已从迅雷删除 ${Number(result?.deleted) || 0} 个任务`
          );
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "xunlei-tasks-refresh") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          await loadXunleiRemoteTasks();
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "mikan-check") {
        if (btn.disabled) return;
        const originalLabel = btn.textContent;
        btn.disabled = true;
        btn.textContent = "检查中…";
        try {
          const result = await api("/api/mikan/check", { method: "POST" });
          if (result?.mikan && state.data) state.data.mikan = result.mikan;
          await loadState({ silent: true });
          refreshLiveSurfaces();
          showToast("已检查 Mikan 追番更新");
        } finally {
          if (btn.isConnected) {
            btn.disabled = false;
            btn.textContent = originalLabel;
          }
        }
      } else if (action === "mikan-toggle") {
        if (btn.disabled) return;
        const sid = btn.dataset.sid || "";
        const nextAuto = btn.dataset.auto !== "1";
        btn.disabled = true;
        try {
          await api(`/api/mikan/subscriptions/${encodeURIComponent(sid)}`, {
            method: "POST",
            body: { auto_download: nextAuto },
          });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          showToast(nextAuto ? "已恢复自动下载" : "已暂停该追番的自动下载");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "mikan-delete") {
        if (btn.disabled) return;
        const confirmed = window.confirm("确定移除这条 Mikan 追番吗？已经下载的文件不会删除。");
        if (!confirmed) return;
        btn.disabled = true;
        try {
          await api(`/api/mikan/subscriptions/${encodeURIComponent(btn.dataset.sid || "")}`, { method: "DELETE" });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          showToast("已移除 Mikan 追番");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "test-conn") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          const r = await api(`/api/connections/${encodeURIComponent(btn.dataset.cid)}/test`, { method: "POST" });
          if (r?.probe) {
            state.prowlarrProbe = { ...r.probe, connection_id: btn.dataset.cid || "" };
            if (dialogEl.open && !state.dialogClosing) {
              renderSettingsDialog({
                preserveDrafts: true,
                openAdvanced: Boolean($(".advanced-drawer", dialogContent)?.open),
              });
            }
          }
          showToast(r.message || "连接正常");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      } else if (action === "del-conn") {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          await api(`/api/connections/${encodeURIComponent(btn.dataset.cid)}`, { method: "DELETE" });
          await loadState({ silent: true });
          refreshLiveSurfaces();
          if (dialogEl.open && !state.dialogClosing) renderSettingsDialog({ openAdvanced: true, preserveDrafts: true });
          showToast("已删除连接");
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      }
    } catch (err) {
      showToast(sanitizeUserErrorMessage(err, "操作失败"));
    }
  });

  /* ---------- 表单提交、实时过滤与全局键盘控制 ---------- */

  searchForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const q = (searchInput?.value || "").trim();
    if (!q) {
      cueCenterFilm();
      return;
    }
    state.searchTarget = currentFeaturedDownloadTarget();
    state.returnToSheet = null;
    await runSearch(q);
  });

  searchInput.addEventListener("input", () => {
    state.searchFilledFromCard = false;
    syncSearchInputDecor();
  });

  searchInput.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      if (typeof searchForm.requestSubmit === "function") searchForm.requestSubmit();
      else searchForm.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    }
  });

  searchClear.addEventListener("click", () => {
    cancelActiveSearch();
    searchInput.value = "";
    state.query = "";
    state.searchFilledFromCard = false;
    syncSearchInputDecor();
    if (state.drawerMode === "search") closeDrawer();
    searchInput.focus();
  });

  drawerContent.addEventListener("compositionstart", (e) => {
    if (e.target && e.target.id === "sheet-filter-input") state.isFilterComposing = true;
  });
  drawerContent.addEventListener("compositionend", (e) => {
    if (e.target && e.target.id === "sheet-filter-input") {
      state.isFilterComposing = false;
      state.sheetFilter = e.target.value || "";
      const slot = $("#sheet-list-slot", drawerContent);
      if (slot) slot.innerHTML = renderWatchlistRowsHtml(false);
      if (state.pendingSheetRefresh) {
        state.pendingSheetRefresh = false;
        const topBar = $(".sheet-filter-top", drawerContent);
        if (topBar && state.data?.douban) {
          topBar.innerHTML = renderWatchlistFilterTopInnerHtml(state.data);
        }
        e.target.placeholder = `在 ${(state.data?.watchlist || []).length} 部想看片单中快速搜索片名或年份...`;
      }
    }
  });

  drawerContent.addEventListener("input", (e) => {
    if (e.target && e.target.id === "sheet-filter-input") {
      if (state.isFilterComposing) return;
      state.sheetFilter = e.target.value || "";
      const slot = $("#sheet-list-slot", drawerContent);
      if (slot) {
        slot.innerHTML = renderWatchlistRowsHtml(false);
      }
    }
  });

  drawerContent.addEventListener("change", (e) => {
    const target = e.target;
    if (!(target instanceof HTMLInputElement)) return;
    if (target.matches("[data-xunlei-select]")) {
      const taskId = target.dataset.xunleiSelect || "";
      if (!taskId) return;
      if (target.checked) state.xunleiSelected.add(taskId);
      else state.xunleiSelected.delete(taskId);
      const body = $(".drawer-body", drawerContent);
      const scrollTop = body ? body.scrollTop : 0;
      drawerContent.innerHTML = renderSheetDrawerHtml(false);
      const nextBody = $(".drawer-body", drawerContent);
      if (nextBody) nextBody.scrollTop = scrollTop;
      return;
    }
    const { filtered } = getProcessedSearchItems();
    if (target.matches("[data-search-select]")) {
      const rid = target.dataset.searchSelect || "";
      if (!rid) return;
      if (target.checked) state.selectedSearchRids.add(rid);
      else state.selectedSearchRids.delete(rid);
    } else if (target.matches("[data-search-select-all]")) {
      for (const item of filtered) {
        if (target.checked) state.selectedSearchRids.add(item.id);
        else state.selectedSearchRids.delete(item.id);
      }
    } else {
      return;
    }
    const body = $(".drawer-body", drawerContent);
    const scrollTop = body ? body.scrollTop : 0;
    drawerContent.innerHTML = renderSearchDrawerHtml(false);
    const nextBody = $(".drawer-body", drawerContent);
    if (nextBody) nextBody.scrollTop = scrollTop;
  });

  let drawerBackdropDownTarget = null;
  drawerBackdrop.addEventListener("pointerdown", (e) => {
    drawerBackdropDownTarget = e.target;
  });
  drawerBackdrop.addEventListener("click", (e) => {
    if (e.target === drawerBackdrop && drawerBackdropDownTarget === drawerBackdrop) closeDrawer();
    drawerBackdropDownTarget = null;
  });

  const prewarmRowOnApproach = (e) => {
    if (state.drawerMode !== "search") return;
    const row = e.target.closest?.(".row-item");
    if (!row) return;
    const btn = row.querySelector?.("[data-rid]");
    const rid = btn?.dataset?.rid;
    if (rid && !getCachedMagnetSync(rid)) {
      resolveResourceMagnet(rid).catch(() => {});
    }
  };
  drawerContent.addEventListener("pointerover", prewarmRowOnApproach, { passive: true });
  drawerContent.addEventListener("touchstart", prewarmRowOnApproach, { passive: true });

  document.addEventListener("submit", async (e) => {
    const form = e.target;
    if (form.id === "playlist-create-form") {
      e.preventDefault();
      const submitBtn = form.querySelector('[type="submit"]');
      if (!submitBtn?.disabled) await submitPlaylistCreate(submitBtn);
    } else if (form.id === "mikan-add-form") {
      e.preventDefault();
      const submitBtn = form.querySelector('[type="submit"]');
      if (submitBtn?.disabled) return;
      const input = ($("#mikan-url-input")?.value || "").trim();
      const name = ($("#mikan-name-input")?.value || "").trim();
      const autoDownload = Boolean($("#mikan-sub-auto")?.checked);
      if (!input) {
        showToast("请填写 Mikan 番剧 RSS 或番剧页面链接");
        $("#mikan-url-input")?.focus();
        return;
      }
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = "正在读取 RSS…";
      }
      try {
        const result = await api("/api/mikan/subscriptions", {
          method: "POST",
          body: { input, name, auto_download: autoDownload },
        });
        await loadState({ silent: true });
        refreshLiveSurfaces();
        showToast(result?.message || "已加入 Mikan 追番");
      } catch (err) {
        showToast(sanitizeUserErrorMessage(err, "添加 Mikan 追番失败"));
      } finally {
        if (submitBtn?.isConnected) {
          submitBtn.disabled = false;
          submitBtn.textContent = "添加追番";
        }
      }
    } else if (form.id === "settings-tmdb-form") {
      e.preventDefault();
      const input = $("#settings-tmdb-token");
      const token = (input?.value || "").trim();
      if (!token) {
        showToast("请输入 TMDB 令牌");
        input?.focus();
        return;
      }
      await applyTmdbToken(token, form.querySelector('[type="submit"]'));
    } else if (form.id === "settings-douban-form") {
      e.preventDefault();
      const input = ($("#settings-douban-input")?.value || "").trim();
      const enabled = Boolean($("#settings-douban-enabled")?.checked);
      if (!input) {
        showToast("请先粘贴豆瓣主页链接或 ID");
        return;
      }
      const submitBtn = $("#settings-douban-submit");
      const origLabel = submitBtn ? submitBtn.textContent : "保存并同步";
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = "正在同步豆瓣…";
      }
      try {
        const res = await api("/api/cue/douban", { method: "POST", body: { input, enabled } });
        await loadState({ silent: true });
        refreshLiveSurfaces();
        renderSettingsDialog();
        showToast(res.sync_error ? `已保存账号，但同步未完成：${res.sync_error}` : "豆瓣账号已保存并同步");
      } catch (err) {
        if (submitBtn && submitBtn.isConnected) {
          submitBtn.disabled = false;
          submitBtn.textContent = origLabel;
        }
        showToast(sanitizeUserErrorMessage(err, "豆瓣保存失败"));
      }
    } else if (form.id === "remote-access-form") {
      e.preventDefault();
      const pwInput = $("#remote-access-password");
      const password = (pwInput?.value || "").trim();
      if (password.length < 4 || password.length > 128) {
        showToast("个人访问密码长度须在 4 至 128 位之间");
        pwInput?.focus();
        return;
      }
      const submitBtn = $("#remote-access-save-btn");
      if (submitBtn?.disabled) return;
      const hadPassword = Boolean(state.data?.remote_password_enabled);
      if (submitBtn) submitBtn.disabled = true;
      try {
        await api("/api/cue/remote-access", {
          method: "POST",
          body: { enabled: true, password },
        });
        if (pwInput) pwInput.value = "";
        await loadState({ silent: true });
        refreshLiveSurfaces();
        if (dialogEl.open && !state.dialogClosing) renderSettingsDialog({ preserveDrafts: true });
        showToast(hadPassword ? "个人访问密码已更新，旧登录设备已失效" : "外网访问密码已保存");
      } catch (err) {
        showToast(sanitizeUserErrorMessage(err, "保存访问密码失败"));
      } finally {
        if (submitBtn?.isConnected) submitBtn.disabled = false;
      }
    } else if (form.id === "prowlarr-connect-form") {
      e.preventDefault();
      const submitBtn = form.querySelector('[type="submit"]');
      if (submitBtn?.disabled) return;
      const url = ($("#prowlarr-url")?.value || "").trim();
      const token = ($("#prowlarr-token")?.value || "").trim();
      const name = ($("#prowlarr-name")?.value || "").trim() || "Prowlarr";
      const existing = (state.data?.connections || []).find((item) => item.kind === "prowlarr");
      if (!url) {
        showToast("请填写 Prowlarr 地址");
        $("#prowlarr-url")?.focus();
        return;
      }
      if (!token && !existing) {
        showToast("请填写 Prowlarr API Key");
        $("#prowlarr-token")?.focus();
        return;
      }
      const oldText = submitBtn?.textContent || "";
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = "测试连接中…";
      }
      try {
        const result = await api("/api/prowlarr/connect", {
          method: "POST",
          body: {
            url,
            token,
            name,
            connection_id: existing?.id || null,
          },
        });
        state.prowlarrProbe = {
          ...(result?.probe || {}),
          connection_id: result?.connection?.id || existing?.id || "",
        };
        await loadState({ silent: true });
        refreshLiveSurfaces();
        const advancedOpen = Boolean($(".advanced-drawer", dialogContent)?.open);
        renderSettingsDialog({ openAdvanced: advancedOpen });
        showToast(result?.message || "Prowlarr 已接入");
      } catch (err) {
        showToast(sanitizeUserErrorMessage(err, "Prowlarr 接入失败"));
      } finally {
        if (submitBtn?.isConnected) {
          submitBtn.disabled = false;
          submitBtn.textContent = oldText;
        }
      }
    } else if (form.id === "add-source-form") {
      e.preventDefault();
      const submitBtn = form.querySelector('[type="submit"]');
      if (submitBtn?.disabled) return;
      const kind = $("#src-kind").value;
      const url = $("#src-url").value.trim();
      const token = $("#src-token").value.trim();
      const name = $("#src-name").value.trim() || "默认片源";
      const config = { url };
      if (token) config.token = token;
      if (kind === "prowlarr" && !token) {
        showToast("请填写 Prowlarr API Key");
        $("#src-token")?.focus();
        return;
      }
      if (kind === "alist") config.root = "/";
      if (submitBtn) submitBtn.disabled = true;
      try {
        await api("/api/connections", { method: "POST", body: { name, kind, config, enabled: true } });
        await loadState({ silent: true });
        refreshLiveSurfaces();
        renderSettingsDialog({ openAdvanced: true });
        showToast("片源已保存");
      } catch (err) {
        showToast(sanitizeUserErrorMessage(err, "片源保存失败"));
      } finally {
        if (submitBtn?.isConnected) submitBtn.disabled = false;
      }
    } else if (form.id === "manual-import-form") {
      e.preventDefault();
      const submitBtn = form.querySelector('[type="submit"]');
      if (submitBtn?.disabled) return;
      const title = $("#imp-title").value.trim();
      const magnet = $("#imp-magnet").value.trim();
      if (submitBtn) submitBtn.disabled = true;
      try {
        const item = await api("/api/import", { method: "POST", body: { title, magnet } });
        if (state.data?.mode === "xunlei" && state.data?.has_xunlei) {
          const conn = (state.data?.connections || []).find((row) => row.kind === "xunlei" && row.enabled);
          if (!conn) {
            showToast("未找到可用的 NAS 迅雷连接");
          } else {
            await openDownloadConfirm({
              kind: "resource",
              rid: item.id,
              downloaderId: conn.id,
              btn: submitBtn,
              replaceWithBadge: false,
              label: "迅雷",
              requestedTarget: "",
              subjectTitle: title,
            });
            form.reset();
          }
        } else {
          showToast("已保存到本地索引，搜片时可直接找到");
          form.reset();
        }
      } catch (err) {
        showToast(sanitizeUserErrorMessage(err, "提交失败"));
      } finally {
        if (submitBtn?.isConnected) submitBtn.disabled = false;
      }
    } else if (form.id === "add-cd2-form") {
      e.preventDefault();
      const submitBtn = form.querySelector('[type="submit"]');
      if (submitBtn?.disabled) return;
      const url = $("#cd2-url").value.trim();
      const root = $("#cd2-root").value.trim();
      const token = $("#cd2-token").value.trim();
      const config = { url, root };
      if (token) config.token = token;
      if (submitBtn) submitBtn.disabled = true;
      try {
        await api("/api/connections", {
          method: "POST",
          body: { name: "CD2 · 备用下载", kind: "cd2", config, enabled: true },
        });
        await loadState({ silent: true });
        refreshLiveSurfaces();
        renderSettingsDialog({ openAdvanced: true });
        showToast("CD2 连接已保存");
      } catch (err) {
        showToast(sanitizeUserErrorMessage(err, "CD2 保存失败"));
      } finally {
        if (submitBtn?.isConnected) submitBtn.disabled = false;
      }
    }
  });

  document.addEventListener("change", async (e) => {
    if (e.target.id === "featured-genre-select") {
      switchFeaturedCategory(String(e.target.value || ""));
      return;
    }
    if (e.target.id === "mikan-subgroup-select") {
      const ctx = state.downloadConfirm;
      if (ctx) {
        const option = e.target.selectedOptions?.[0];
        ctx.subgroupId = String(e.target.value || "");
        ctx.subgroupName = String(option?.dataset?.name || option?.textContent || "").trim();
        if (ctx.subgroupId === "") ctx.subgroupName = "";
        renderDownloadConfirmDialog();
      }
      return;
    }
    if (e.target.id === "mikan-season-select") {
      const [year, season] = String(e.target.value || "").split("|");
      if (year && season) {
        await loadMikanBrowse({ year, season, force: true }).catch(() => {});
      }
      return;
    }
    if (e.target.id === "mikan-global-auto") {
      const el = e.target;
      el.disabled = true;
      try {
        await api("/api/mikan/settings", { method: "POST", body: { auto_download: el.checked } });
        await loadState({ silent: true });
        refreshLiveSurfaces();
        showToast(el.checked ? "Mikan 追番自动下载已开启" : "Mikan 追番自动下载已关闭");
      } catch (err) {
        el.checked = !el.checked;
        showToast(sanitizeUserErrorMessage(err, "保存 Mikan 设置失败"));
      } finally {
        if (el.isConnected) el.disabled = false;
      }
      return;
    }
    if (e.target.id === "settings-quality-pref") {
      const el = e.target;
      const previous = state.data?.quality_pref || "1080p";
      el.disabled = true;
      try {
        await api("/api/cue/quality", { method: "POST", body: { quality_pref: el.value } });
        await loadState({ silent: true });
        refreshLiveSurfaces();
        showToast("已保存自动选片清晰度");
      } catch (err) {
        el.value = previous;
        showToast(sanitizeUserErrorMessage(err, "清晰度设置保存失败"));
      } finally {
        if (el.isConnected) el.disabled = false;
      }
      return;
    }
    if (e.target.id === "import-client-json") {
      const file = e.target.files?.[0];
      if (!file) return;
      try {
        const obj = JSON.parse(await file.text());
        const url = obj.url || obj.gateway_url || "";
        const token = obj.token || obj.access_token || "";
        if (!url) throw new Error("文件中未找到网关地址 url");
        const config = { url };
        if (token) config.token = token;
        await api("/api/connections", {
          method: "POST",
          body: { name: obj.name || "导入的片源网关", kind: "gateway", config, enabled: true },
        });
        await loadState({ silent: true });
        refreshLiveSurfaces();
        renderSettingsDialog({ openAdvanced: true });
        showToast("已导入片源配置");
      } catch (err) {
        showToast(sanitizeUserErrorMessage(err, "配置文件格式不正确"));
      }
      e.target.value = "";
    }
  });

  document.addEventListener("keydown", (e) => {
    const tag = (e.target?.tagName || "").toLowerCase();
    const isTyping = tag === "input" || tag === "textarea" || tag === "select" || e.target?.isContentEditable;

    const hasOpenDialog = Boolean(dialogEl.open && !state.dialogClosing);

    if (e.key === "Escape") {
      if (hasOpenDialog) return;
      if (state.drawerMode === "search" && state.returnToSheet) {
        e.preventDefault();
        restoreSheetFromSearch();
        return;
      }
      if (state.drawerMode) {
        e.preventDefault();
        closeDrawer();
      }
      return;
    }

    if (isTyping) return;

    if (e.key === "/" && state.view === "home" && !hasOpenDialog) {
      e.preventDefault();
      if (searchInput) {
        searchInput.focus();
        searchInput.select();
      }
      return;
    }

    if (state.view === "home" && !state.drawerMode && !hasOpenDialog) {
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        nudgeTargetBy(-1);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        nudgeTargetBy(1);
      } else if (e.key === "Enter") {
        e.preventDefault();
        cueCenterFilm();
      }
    }
  });

  let dialogDownTarget = null;
  dialogEl.addEventListener("pointerdown", (e) => {
    dialogDownTarget = e.target;
  });
  dialogEl.addEventListener("click", (e) => {
    if (e.target === dialogEl && dialogDownTarget === dialogEl) closeDialog();
    dialogDownTarget = null;
  });

  dialogEl.addEventListener("close", () => {
    state.dialogClosing = false;
    if (!supportsToastPopover && toastEl && toastEl.parentElement !== document.body) {
      document.body.appendChild(toastEl);
    }
    syncOverlayBackdropState();
    if (state.pendingSurfaceRefresh) {
      state.pendingSurfaceRefresh = false;
      refreshLiveSurfaces();
    }
  });

  dialogEl.addEventListener("focusin", (e) => {
    if (window.innerWidth > 820) return;
    const tag = (e.target?.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") {
      setTimeout(() => {
        if (document.activeElement === e.target && e.target.isConnected) {
          try {
            e.target.scrollIntoView({ block: "nearest", behavior: "smooth" });
          } catch {
            // 忽略旧浏览器不支持项
          }
        }
      }, 280);
    }
  });

  dialogEl.addEventListener("cancel", (e) => {
    e.preventDefault();
    closeDialog();
  });

  let backgroundDetailDownTarget = null;
  if (backgroundDetailDialog) {
    backgroundDetailDialog.addEventListener("pointerdown", (e) => {
      backgroundDetailDownTarget = e.target;
    });
    backgroundDetailDialog.addEventListener("click", (e) => {
      if (e.target === backgroundDetailDialog && backgroundDetailDownTarget === backgroundDetailDialog) {
        closeBackgroundJobDetail();
      }
      backgroundDetailDownTarget = null;
    });
    backgroundDetailDialog.addEventListener("cancel", (e) => {
      e.preventDefault();
      closeBackgroundJobDetail();
    });
  }

  let featuredDialogDownTarget = null;
  if (featuredDialog) {
    featuredDialog.addEventListener("pointerdown", (e) => {
      featuredDialogDownTarget = e.target;
    });
    featuredDialog.addEventListener("click", (e) => {
      if (e.target === featuredDialog && featuredDialogDownTarget === featuredDialog) {
        closeFeaturedDetail();
      }
      featuredDialogDownTarget = null;
    });
  }

  let downloadDialogDownTarget = null;
  if (downloadDialog) {
    downloadDialog.addEventListener("pointerdown", (e) => {
      downloadDialogDownTarget = e.target;
    });
    downloadDialog.addEventListener("click", (e) => {
      if (e.target === downloadDialog && downloadDialogDownTarget === downloadDialog) {
        closeDownloadDialog();
      }
      downloadDialogDownTarget = null;
    });
    downloadDialog.addEventListener("close", () => {
      state.downloadConfirm = null;
    });
  }

  let playlistDialogDownTarget = null;
  if (playlistDialog) {
    playlistDialog.addEventListener("pointerdown", (e) => {
      playlistDialogDownTarget = e.target;
    });
    playlistDialog.addEventListener("click", (e) => {
      if (e.target === playlistDialog && playlistDialogDownTarget === playlistDialog) {
        closePlaylistDialog();
      }
      playlistDialogDownTarget = null;
    });
    playlistDialog.addEventListener("cancel", (e) => {
      e.preventDefault();
      closePlaylistDialog();
    });
    playlistDialog.addEventListener("close", () => {
      state.playlistDialogMode = "";
      state.playlistPickerItem = null;
      state.playlistPickerItems = [];
    });
    playlistDialogBody?.addEventListener("change", async (e) => {
      if (e.target?.id !== "playlist-import-file") return;
      const file = e.target.files?.[0] || null;
      e.target.value = "";
      await importCustomPlaylistsFile(file);
    });
  }

  let mikanPageDialogDownTarget = null;
  if (mikanPageFrame) {
    mikanPageFrame.addEventListener("load", () => {
      const src = String(mikanPageFrame.getAttribute("src") || "");
      if (!src.includes("/api/mikan/page/")) return;
      if (mikanPageLoading) mikanPageLoading.hidden = true;
    });
  }
  if (mikanPageDialog) {
    mikanPageDialog.addEventListener("pointerdown", (e) => {
      mikanPageDialogDownTarget = e.target;
    });
    mikanPageDialog.addEventListener("click", (e) => {
      if (e.target === mikanPageDialog && mikanPageDialogDownTarget === mikanPageDialog) {
        closeMikanPreview();
      }
      mikanPageDialogDownTarget = null;
    });
    mikanPageDialog.addEventListener("cancel", (e) => {
      e.preventDefault();
      closeMikanPreview();
    });
    mikanPageDialog.addEventListener("close", () => {
      if (mikanPageFrame) mikanPageFrame.src = "about:blank";
      if (mikanPageOpen) mikanPageOpen.hidden = true;
      if (mikanPageFollow) mikanPageFollow.hidden = true;
      if (mikanPageLoading) mikanPageLoading.hidden = true;
    });
  }

  openSettingsBtn.addEventListener("click", () => openSettingsDialog());
  modePill.addEventListener("click", () => openSettingsDialog());

  brandWrap?.addEventListener("mouseenter", () => {
    brandWrap.classList.add("is-peeking");
    if (
      state.data &&
      !state.data.demo_mode &&
      !state.backgroundJobsLoading &&
      Date.now() - (state.backgroundJobsFetchedAt || 0) > 8000
    ) {
      loadBackgroundJobs({ silent: Boolean(state.backgroundJobs) }).catch(() => {});
    }
  });
  brandWrap?.addEventListener("mouseleave", () => {
    brandWrap.classList.remove("is-peeking");
  });
  brandLink.addEventListener("click", (e) => {
    e.preventDefault();
    openBackgroundJobDetail();
  });

  window.addEventListener("hashchange", () => {
    const d = state.data;
    if (!d || d.demo_mode) return;
    const wantSetup = window.location.hash === "#setup";
    const nextView = wantSetup ? "setup" : "home";
    if (state.view !== nextView) {
      if (dialogEl.open && !state.dialogClosing) closeDialog();
      if (state.drawerMode) closeDrawer();
      state.view = nextView;
      if (nextView === "setup") {
        state.setupMode = d.has_xunlei ? "xunlei" : d.mode || "magnet";
        renderSetupView({ animate: true });
      } else {
        renderHomeView({ animate: true, choreo: "intro" });
      }
    }
  });

  /* ---------- 初始化与静默指纹轮询 ---------- */

  async function boot() {
    try {
      state.featuredCategory = window.localStorage.getItem(FEATURED_CATEGORY_STORAGE) || "";
      state.featuredGroup = window.localStorage.getItem(FEATURED_GROUP_STORAGE) || "";
      state.customListId = window.localStorage.getItem(CUSTOM_LIST_STORAGE) || "";
    } catch {
      state.featuredCategory = "";
      state.featuredGroup = "";
      state.customListId = "";
    }
    try {
      await loadState({ silent: false });
    } catch (err) {
      dockWrap.hidden = true;
      contentEl.innerHTML = `
        <div class="setup-shell">
          <div class="setup-head">
            <h1>X_Cue 服务暂未就绪</h1>
            <p>${esc(sanitizeUserErrorMessage(err, "无法连接后端接口，请检查 8766 服务状态"))}</p>
          </div>
        </div>
      `;
    }
    if (state.data && !state.data.demo_mode) {
      loadBackgroundJobs({ silent: true }).catch(() => {});
    }
    state.pollTimer = setInterval(() => {
      if (document.hidden) return;
      loadState({ silent: true }).catch(() => {});
      if (state.drawerMode === "sheet" && state.sheetTab === "xunlei" && state.data?.mode === "xunlei") {
        loadXunleiRemoteTasks({ silent: true }).catch(() => {});
      }
    }, 6000);
    setInterval(() => {
      if (document.hidden || state.data?.demo_mode || state.backgroundJobsLoading) return;
      loadBackgroundJobs({ silent: true }).catch(() => {});
    }, 30000);
    window.setTimeout(() => {
      if (state.view === "home" && state.data && !state.data.demo_mode) {
        prewarmMikanBrowse();
        ["movie", "tv", "anime"].forEach((groupId) => {
          ensureFeaturedGroupLoaded(groupId).catch(() => {});
        });
      }
    }, 1000);
  }

  boot();
})();
