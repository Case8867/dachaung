/** 地图数据工具：bbox、防抖、旧请求丢弃、视野缓存、距离展示。 */
function isValidPoint(latitude, longitude) {
  return Number.isFinite(latitude) && Number.isFinite(longitude)
    && latitude >= -90 && latitude <= 90 && longitude >= -180 && longitude <= 180;
}

function bboxFromRegion(region) {
  if (!region || !region.southwest || !region.northeast) return null;
  const south = Number(region.southwest.latitude);
  const west = Number(region.southwest.longitude);
  const north = Number(region.northeast.latitude);
  const east = Number(region.northeast.longitude);
  if (![south, west, north, east].every(Number.isFinite)) return null;
  if (south >= north || west >= east) return null;
  return { south, west, north, east };
}

function formatDistance(meters) {
  if (!Number.isFinite(meters) || meters < 0) return '';
  return meters < 1000 ? Math.round(meters) + 'm' : (meters / 1000).toFixed(1) + 'km';
}

/**
 * 地图视野加载器：400ms 防抖 + 只保留最后一次请求 + 相邻 bbox 缓存。
 * fetch(params) 返回 Promise<{items,...}>。
 */
function createMapLoader(fetch, options) {
  const settings = options || {};
  const delay = settings.delay === undefined ? 400 : settings.delay;
  const clock = settings.clock || (() => Date.now());
  const cacheLimit = settings.cacheLimit || 8;
  const cache = new Map();
  let timer = null;
  let generation = 0;
  let lastKey = '';

  function keyOf(params) {
    return [params.south, params.west, params.north, params.east, params.zoom].join(',');
  }

  function remember(key, value) {
    cache.set(key, value);
    if (cache.size > cacheLimit) cache.delete(cache.keys().next().value);
  }

  function schedule(region, zoom) {
    const bbox = bboxFromRegion(region);
    if (!bbox) return Promise.resolve(null);
    const params = { ...bbox, zoom: Number(zoom) || 14 };
    const key = keyOf(params);
    if (key === lastKey && cache.has(key)) return Promise.resolve(cache.get(key));
    lastKey = key;
    return new Promise(resolve => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(async () => {
        timer = null;
        const current = ++generation;
        try {
          const result = await fetch(params);
          remember(key, result);
          if (current !== generation) return resolve(null); // 旧请求不覆盖新结果
          resolve(result);
        } catch (error) {
          if (current !== generation) return resolve(null);
          resolve({ error });
        }
      }, delay);
    });
  }

  function cancel() {
    if (timer) clearTimeout(timer);
    timer = null;
    generation += 1;
  }

  return { schedule, cancel, cache, keyOf, bboxFromRegion };
}

module.exports = { bboxFromRegion, formatDistance, createMapLoader, isValidPoint };
