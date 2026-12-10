const assert = require('node:assert/strict');
const test = require('node:test');
const { bboxFromRegion, formatDistance, isValidPoint, createMapLoader } = require('../miniprogram/utils/map');

const region = {
  southwest: { latitude: 39.8, longitude: 116.2 },
  northeast: { latitude: 40.0, longitude: 116.6 },
};

test('bbox converts region and rejects invalid bounds', () => {
  assert.deepEqual(bboxFromRegion(region), { south: 39.8, west: 116.2, north: 40.0, east: 116.6 });
  assert.equal(bboxFromRegion({ southwest: { latitude: 40, longitude: 116 }, northeast: { latitude: 39, longitude: 117 } }), null);
  assert.equal(bboxFromRegion(null), null);
});

test('distance formatting follows meter/kilometer rule', () => {
  assert.equal(formatDistance(0), '0m');
  assert.equal(formatDistance(999), '999m');
  assert.equal(formatDistance(1000), '1.0km');
  assert.equal(formatDistance(1234), '1.2km');
  assert.equal(formatDistance(undefined), '');
});

test('point validation', () => {
  assert.equal(isValidPoint(39.9, 116.4), true);
  assert.equal(isValidPoint(200, 116.4), false);
  assert.equal(isValidPoint(39.9, 'x'), false);
});

test('loader debounces and only fetches once for rapid changes', async () => {
  const calls = [];
  const loader = createMapLoader(params => { calls.push(params); return Promise.resolve({ items: [params.south] }); }, { delay: 20 });
  loader.schedule(region, 14);
  loader.schedule(region, 14);
  await new Promise(resolve => setTimeout(resolve, 60));
  assert.equal(calls.length, 1);
});

test('same bbox is served from cache', async () => {
  const calls = [];
  const loader = createMapLoader(params => { calls.push(params); return Promise.resolve({ items: [] }); }, { delay: 5 });
  await loader.schedule(region, 14);
  await loader.schedule(region, 14);
  assert.equal(calls.length, 1);
});

test('in-flight old request cannot override newer bbox', async () => {
  let resolveFirst;
  const calls = [];
  const loader = createMapLoader(params => {
    calls.push(params.south);
    if (calls.length === 1) return new Promise(resolve => { resolveFirst = resolve; });
    return Promise.resolve({ items: ['new'] });
  }, { delay: 5 });

  const first = loader.schedule(region, 14);
  await new Promise(resolve => setTimeout(resolve, 15));
  const second = loader.schedule({ ...region, southwest: { latitude: 30, longitude: 120 }, northeast: { latitude: 31, longitude: 121 } }, 14);
  const secondResult = await second;
  resolveFirst({ items: ['old'] });
  const firstResult = await first;
  assert.deepEqual(secondResult, { items: ['new'] });
  assert.equal(firstResult, null);
});
