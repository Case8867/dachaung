const assert = require('node:assert/strict');
const test = require('node:test');

// 验证 aiStreamMessage 在真实微信回调形态下工作：
// - onChunkReceived 的 chunk.data 是 ArrayBuffer（而非 Uint8Array/字符串）
// - 中文 UTF-8 字节被拆到两个 chunk，需合并后正确解析
// - meta -> delta(delta) -> done 事件顺序，onDone 收到完成回调
// 通过 mock wx.request 完全隔离，不发起任何网络请求。

test.describe('aiStreamMessage 真实 onChunkReceived(ArrayBuffer) 回调', () => {
  test('ArrayBuffer 分块 + 中文跨块：meta/delta/done 正确解析并触发 onDone', (t) => {
    const savedWx = global.wx;
    const events = [];
    let donePayload = null;
    let errorMsg = null;
    let onChunkHandler = null;
    let capturedOptions = null;

    global.wx = {
      getStorageSync: (key) => (key === 'sessionToken' ? 'test-token' : ''),
      request(options) {
        capturedOptions = options;
        const task = {
          onChunkReceived(fn) { onChunkHandler = fn; },
          abort() {},
        };
        // 模拟微信在同步返回 task 后才开始推流：这里不主动调用 success，交由测试驱动
        return task;
      },
    };

    try {
      // 每次 require 都拿到模块，但 aiStreamMessage 读的是运行时 global.wx
      const api = require('../miniprogram/utils/api');
      const task = api.aiStreamMessage('conv-1', { content: '你好' }, {
        onEvent: (e) => events.push(e),
        onDone: (p) => { donePayload = p; },
        onError: (m) => { errorMsg = m; },
      });

      assert.ok(task, '应返回 RequestTask');
      assert.equal(capturedOptions.enableChunked, true, '必须开启分块');
      assert.ok(typeof onChunkHandler === 'function', '必须注册 onChunkReceived');

      // 构造真实 SSE 文本，切成两个 chunk，且在中文"你"的 UTF-8 中间切开
      const frame = (obj, type) => Buffer.from(
        'event: ' + type + '\ndata: ' + JSON.stringify(obj) + '\n\n', 'utf8'
      );
      const meta = frame({ type: 'meta', model: 'gpt-test' }, 'meta');
      const delta = frame({ type: 'delta', content: '你好' }, 'delta');
      const done = frame({ type: 'done', status: 'COMPLETED' }, 'done');
      const all = Buffer.concat([meta, delta, done]);

      // 在"你"字节序列中间切开，验证跨块 UTF-8 重组
      const ni = all.indexOf(Buffer.from('你', 'utf8')[0], meta.length);
      const cut = ni + 1;
      const part1 = all.slice(0, cut);
      const part2 = all.slice(cut);

      function toArrayBuffer(buf) {
        const u8 = new Uint8Array(buf.length);
        buf.copy(u8);
        return u8.buffer; // 真正的 ArrayBuffer
      }

      // 喂入真正的 ArrayBuffer（微信真实回调类型）
      // 第一块可能产出 0~1 个事件：切点落在中文 UTF-8 中间，整段解码会失败并整块留到下一块，
      // 这是允许的（解析器按完整帧产出，不产出半帧）。关键是第二块合并后全部正确。
      onChunkHandler({ data: toArrayBuffer(part1) });
      assert.ok(events.length <= 1, '第一块不应产出超过 meta 的事件');

      onChunkHandler({ data: toArrayBuffer(part2) });
      assert.deepEqual(events.map(e => e.type), ['meta', 'delta', 'done']);
      const deltaEvent = events.find(e => e.type === 'delta');
      assert.ok(deltaEvent, '应有 delta 事件');
      assert.equal(deltaEvent.payload.content, '你好', '跨块中文应正确还原');
      assert.ok(donePayload, 'onDone 应被触发');
      assert.equal(donePayload.status, 'COMPLETED');
      assert.equal(errorMsg, null, '不应有错误');
    } finally {
      global.wx = savedWx;
    }
  });
});
