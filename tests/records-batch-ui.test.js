const assert = require('node:assert/strict');
const test = require('node:test');
const config = require('../miniprogram/config');
const store = require('../miniprogram/utils/store');

test.describe('health record batch client', () => {
  let previousMode, sent, uploads;
  test.beforeEach(() => {
    previousMode = config.mode; config.mode = 'api'; sent = []; uploads = [];
    global.wx = {
      getStorageSync: key => key === 'sessionToken' ? 'records-session' : '',
      setStorageSync() {},
      request(options) {
        sent.push(options);
        options.success({ statusCode: 200, data: { code: 0, data: { id: 'batch-1' } } });
      },
      uploadFile(options) {
        uploads.push(options);
        options.success({ statusCode: 200, data: JSON.stringify({ code: 0, data: { id: 'img-1' } }) });
      },
    };
  });
  test.afterEach(() => { config.mode = previousMode; });

  test('batch upload, confirm and pending archive map to documented endpoints', async () => {
    await store.createUploadBatch({ uploadSource: 'album' });
    await store.uploadBatchImage('batch-1', '/tmp/page1.png');
    await store.confirmUploadBatch('batch-1', {
      records: [{ title: '检验报告', recordType: 'lab', visitDate: '2026-11-20', imageIds: ['img-1'] }],
    });
    await store.listPendingRecords('self');
    await store.updateRecordMetadata('record-1', { visitDate: '2026-11-21' });
    await store.splitRecordImages('record-1', ['img-2']);
    await store.mergeRecordImages('record-1', ['img-2']);
    await store.confirmRecord('record-1');

    assert.deepEqual(sent.map(item => [item.url.split('/api/v1')[1], item.method]), [
      ['/upload-batches', 'POST'],
      ['/upload-batches/batch-1/confirm', 'POST'],
      ['/patients/self/records/pending', 'GET'],
      ['/records/record-1/metadata', 'PUT'],
      ['/records/record-1/split-images', 'POST'],
      ['/records/record-1/merge-images', 'POST'],
      ['/records/record-1/confirm', 'POST'],
    ]);
    assert.equal(uploads.length, 1);
    assert.equal(uploads[0].url.split('/api/v1')[1], '/upload-batches/batch-1/images');
    assert.equal(uploads[0].name, 'file');
    assert.equal(uploads[0].header.Authorization, 'Bearer records-session');
    assert.deepEqual(sent[1].data.records[0].imageIds, ['img-1']);
  });

  test('demo mode refuses batch writes instead of faking success', async () => {
    config.mode = 'demo';
    await assert.rejects(store.createUploadBatch({}), /连接服务/);
    await assert.rejects(store.uploadBatchImage('batch-1', '/tmp/a.png'), /连接服务/);
    await assert.rejects(store.confirmRecord('record-1'), /连接服务/);
    assert.deepEqual(await store.listPendingRecords('self'), []);
  });
});
