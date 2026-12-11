const assert = require('node:assert/strict');
const test = require('node:test');

const { parseSseFrames } = require('../miniprogram/utils/api');

function utf8(s) { return Array.from(Buffer.from(s, 'utf8')); }

test.describe('parseSseFrames (SSE 流式帧解析)', () => {
  test('解析 meta/delta/done 完整帧', () => {
    const text = 'event: meta\ndata: {"type":"meta","model":"gpt"}\n\nevent: delta\ndata: {"type":"delta","content":"你好"}\n\nevent: done\ndata: {"type":"done","status":"COMPLETED"}\n\n';
    const { events, remainder } = parseSseFrames(utf8(text));
    assert.deepEqual(events.map(e => e.type), ['meta', 'delta', 'done']);
    assert.equal(events[1].payload.content, '你好');
    assert.equal(remainder.length, 0);
  });

  test('UTF-8 多字节被块边界截断时暂不产出，等下一块合并后正确解析', () => {
    const text = 'event: delta\ndata: {"type":"delta","content":"你好"}\n\n';
    const bytes = utf8(text);
    // 在"你"的 UTF-8 编码中间切开（"你"=3字节，切开后第一块末尾是不完整序列）
    const cut = bytes.indexOf(Buffer.from('你')[0]) + 1;
    const first = parseSseFrames(bytes.slice(0, cut));
    assert.equal(first.events.length, 0, '不完整 UTF-8 不应产出事件');
    assert.ok(first.remainder.length > 0, '应保留剩余字节');

    const second = parseSseFrames(first.remainder.concat(bytes.slice(cut)));
    assert.deepEqual(second.events.map(e => e.type), ['delta']);
    assert.equal(second.events[0].payload.content, '你好');
  });

  test('忽略注释行，坏 JSON 帧被跳过、后续合法帧仍解析', () => {
    const text = ': keepalive\n\n'
      + 'event: delta\ndata: not-json\n\n'
      + 'event: delta\ndata: {"type":"delta","content":"A"}\n\n';
    const { events } = parseSseFrames(utf8(text));
    assert.deepEqual(events.map(e => e.payload.content), ['A']);
  });

  test('识别 error 事件并带出 errorClass', () => {
    const text = 'event: error\ndata: {"type":"error","errorClass":"RATE_LIMITED","status":429,"message":"忙"}\n\n';
    const { events } = parseSseFrames(utf8(text));
    assert.equal(events[0].type, 'error');
    assert.equal(events[0].payload.errorClass, 'RATE_LIMITED');
  });

  test('只给不完整尾部时返回 remainder，不产出事件', () => {
    const { events, remainder } = parseSseFrames(utf8('event: delta\ndata: {"type":'));
    assert.equal(events.length, 0);
    assert.ok(remainder.length > 0);
  });

  test('接受普通字节数组与 Uint8Array 两种输入（ArrayBuffer 场景）', () => {
    const text = 'event: done\ndata: {"type":"done"}\n\n';
    const bytes = utf8(text);
    const viaArray = parseSseFrames(bytes);
    const viaU8 = parseSseFrames(new Uint8Array(bytes));
    assert.equal(viaArray.events[0].type, 'done');
    assert.equal(viaU8.events[0].type, 'done');
  });
});
