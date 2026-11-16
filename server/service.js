const { randomUUID, randomBytes, createHash, createHmac } = require('node:crypto');
const { openDatabase } = require('./database');
const { providers, check, ServiceError } = require('./providers');
const time = () => new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 16).replace('T', ' ');
const sameCity = (a, b) => String(a || '').replace(/市$/, '') === String(b || '').replace(/市$/, '');
const safeText = (value, max) => typeof value === 'string' && value.trim().length > 0 && value.length <= max;
function createService({ dbPath = ':memory:', directory = {}, env = process.env, fetcher = fetch, exchangeCode, clock = Date.now } = {}) {
  const db = openDatabase(dbPath), upstream = providers(env, fetcher), recent = new Map(), hospitalCache = new Map();
  const hospitals = directory.hospitals || [], doctors = directory.doctors || [], guides = directory.guides || [];
  function userFor(token) {
    const session = db.prepare('SELECT user_json FROM sessions WHERE token=? AND expires>?').get(token || '', clock());
    check(session, '请先登录或重新登录', 401); const user = normalizeUser(JSON.parse(session.user_json));
    db.prepare('INSERT INTO users(id,name,role) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,role=excluded.role').run(user.id, user.name || '本人', user.role);
    if (user.role === 'guide') check(guides.some(g => g.id === user.guideId && g.reviewStatus === 'approved'), '陪诊师身份未通过审核', 403);
    return user;
  }
  function normalizeUser(user) { if (user.role === 'elder' || user.role === 'family') user.role = 'user'; return user; }
  function rate(user, name, max) { const key = user.id + ':' + name, cutoff = Date.now() - 60000; const entries = (recent.get(key) || []).filter(t => t > cutoff); check(entries.length < max, '操作过于频繁，请稍后重试', 429); entries.push(Date.now()); recent.set(key, entries); if (recent.size > 10000) for (const [k,v] of recent) if (!v.some(t => t > cutoff)) recent.delete(k); }
  function getOrder(id) { const row = db.prepare('SELECT body FROM orders WHERE id=?').get(id); check(row, '订单不存在', 404); return JSON.parse(row.body); }
  function participant(order, user) { return order.ownerId === user.id || (user.role === 'guide' && order.guideId === user.guideId); }
  function approved(user) { check(user.role === 'guide', '仅陪诊师可以操作', 403); return guides.find(g => g.id === user.guideId && g.reviewStatus === 'approved'); }
  function available(order, user) { const guide = user.role === 'guide' && guides.find(g => g.id === user.guideId); return guide && order.status === 'pending' && (!order.guideId || order.guideId === guide.id) && sameCity(order.city, guide.city) && (guide.hospitalIds || []).includes(order.hospitalId); }
  function publicOrder(order) { const { id, hospitalId, hospital, department, city, visitAt, serviceItems, budgetMin, budgetMax, status } = order; return { id, hospitalId, hospital, department, city, visitAt, serviceItems, budgetMin, budgetMax, status, events: [] }; }
  function saveOrder(order) { db.prepare('UPDATE orders SET guide_id=?,status=?,body=? WHERE id=?').run(order.guideId || '', order.status, JSON.stringify(order), order.id); return order; }
  function ownOrders(user) { return db.prepare(user.role === 'guide' ? 'SELECT body FROM orders WHERE guide_id=? ORDER BY rowid DESC' : 'SELECT body FROM orders WHERE owner=? ORDER BY rowid DESC').all(user.role === 'guide' ? user.guideId : user.id).map(r => JSON.parse(r.body)); }
  function patients(user) {
    check(user.role === 'user', '仅用户账号可选择服务对象', 403);
    const targets = db.prepare("SELECT u.id,u.name FROM bindings b JOIN users u ON u.id=b.target_id WHERE b.requester_id=? AND b.state='active' AND u.role='user' ORDER BY b.created_at,b.id").all(user.id);
    return [{ id: 'self', name: user.name || '本人' }, ...targets];
  }
  const publicGuide = g => { const { id, name, city, area, experience, hospitalIds, services, reviewStatus } = g; return { id, name, city, area, experience, hospitalIds, services, reviewStatus }; };
  async function dispatch(method, rawUrl, body = {}, token = '') {
    check(body && typeof body === 'object' && !Array.isArray(body), '请求参数无效');
    const url = new URL(rawUrl, 'http://service.local'), path = url.pathname.replace(/^\/api\/v1/, ''), q = Object.fromEntries(url.searchParams);
    if (method === 'GET' && path === '/health') return { status: 'ok' };
    if (method === 'POST' && path === '/auth/wechat') {
      check(safeText(body.code, 256), '微信登录凭证无效');
      const identity = await (exchangeCode || upstream.exchangeCode)(body.code); check(identity && identity.openid, '微信登录失败', 401);
      const configured = (directory.users || []).find(u => u.openid === identity.openid);
      const user = normalizeUser({ ...(configured || { name: '本人', role: 'user' }), id: createHash('sha256').update(identity.openid).digest('hex') });
      check(['user', 'guide'].includes(user.role), '账号角色未配置', 403);
      delete user.openid;
      db.prepare('INSERT INTO users(id,name,role) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,role=excluded.role').run(user.id, user.name || '本人', user.role);
      const sessionToken = randomBytes(32).toString('hex');
      db.prepare('DELETE FROM sessions WHERE expires<=?').run(clock());
      db.prepare('INSERT INTO sessions VALUES(?,?,?)').run(sessionToken, JSON.stringify(user), clock() + 2 * 3600000);
      return { token: sessionToken, role: user.role };
    }
    const user = userFor(token); rate(user, 'requests', 180);
    if (method === 'POST' && path === '/auth/logout') { db.prepare('DELETE FROM sessions WHERE token=?').run(token); return { ok: true }; }
    if (method === 'POST' && path === '/account/phone') {
      check(user.role === 'user', '仅用户账号可绑定手机号', 403);
      check(env.PHONE_LOOKUP_SECRET && env.PHONE_LOOKUP_SECRET.length >= 32, '手机号查询服务未配置', 503);
      const verified = await upstream.exchangePhoneCode(body.code);
      const phoneHash = createHmac('sha256', env.PHONE_LOOKUP_SECRET).update(verified.phone).digest('hex');
      try { db.prepare('UPDATE users SET phone_hash=? WHERE id=?').run(phoneHash, user.id); }
      catch (error) { if (/UNIQUE/.test(error.message)) throw new ServiceError(409, '该手机号已绑定其他账号'); throw error; }
      return { verified: true, maskedPhone: '+' + verified.countryCode + ' **** ****' + verified.purePhoneNumber.slice(-2) };
    }
    if (path.startsWith('/bindings')) check(user.role === 'user', '仅用户账号可管理绑定', 403);
    const bindingSecret = () => { check(env.PHONE_LOOKUP_SECRET && env.PHONE_LOOKUP_SECRET.length >= 32, '绑定服务未配置', 503); return env.PHONE_LOOKUP_SECRET; };
    const phoneDigest = phone => createHmac('sha256', bindingSecret()).update(phone).digest('hex');
    const inviteDigest = tokenValue => createHmac('sha256', bindingSecret()).update('binding-invite:' + tokenValue).digest('hex');
    const normalizePhone = value => {
      check(safeText(value, 32), '请输入手机号');
      const input = value.trim(), digits = input.replace(/\D/g, '');
      const phone = input.startsWith('+') ? '+' + digits : digits.length === 11 ? '+86' + digits : '';
      check(/^\+[1-9]\d{7,14}$/.test(phone), '请输入带国家区号的有效手机号');
      return phone;
    };
    const bindingSummary = (row, currentId) => {
      const outgoing = row.requester_id === currentId, otherId = outgoing ? row.target_id : row.requester_id;
      const other = db.prepare('SELECT name FROM users WHERE id=?').get(otherId);
      return { id: row.id, direction: outgoing ? 'outgoing' : 'incoming', userId: otherId, name: other ? other.name : '用户', state: row.state, createdAt: row.created_at, updatedAt: row.updated_at };
    };
    if (method === 'POST' && path === '/bindings/lookup-phone') {
      rate(user, 'binding-lookup', 10);
      const phoneHash = phoneDigest(normalizePhone(body.phone));
      const target = db.prepare("SELECT id,name FROM users WHERE phone_hash=? AND role='user'").get(phoneHash);
      check(target, '未找到已验证账号', 404); check(target.id !== user.id, '不能绑定本人账号', 422);
      return target;
    }
    if (method === 'GET' && path === '/bindings') {
      const rows = db.prepare('SELECT * FROM bindings WHERE requester_id=? OR target_id=? ORDER BY created_at DESC').all(user.id, user.id);
      return { incoming: rows.filter(row => row.target_id === user.id).map(row => bindingSummary(row, user.id)), outgoing: rows.filter(row => row.requester_id === user.id).map(row => bindingSummary(row, user.id)) };
    }
    if (method === 'POST' && path === '/bindings') {
      rate(user, 'binding-create', 10);
      check(safeText(body.targetId, 128), '绑定对象无效'); check(body.targetId !== user.id, '不能绑定本人账号');
      const target = db.prepare("SELECT id FROM users WHERE id=? AND role='user'").get(body.targetId);
      check(target, '绑定对象不存在', 404);
      const duplicate = db.prepare("SELECT id FROM bindings WHERE requester_id=? AND target_id=? AND state IN ('pending','active')").get(user.id, target.id);
      check(!duplicate, '绑定关系已存在或正在确认', 409);
      const stamp = time(), request = { id: randomUUID(), state: 'pending', requester_id: user.id, target_id: target.id, created_at: stamp, updated_at: stamp };
      db.prepare('INSERT INTO bindings VALUES(?,?,?,?,?,?)').run(request.id, request.requester_id, request.target_id, request.state, request.created_at, request.updated_at);
      return bindingSummary(request, user.id);
    }
    if (method === 'POST' && path === '/bindings/invites') {
      rate(user, 'binding-invite', 5);
      const tokenValue = randomBytes(16).toString('base64url'), expires = clock() + 15 * 60 * 1000;
      const qr = await upstream.generateMiniProgramCode(tokenValue);
      db.prepare('INSERT INTO binding_invites VALUES(?,?,?,NULL)').run(inviteDigest(tokenValue), user.id, expires);
      return { token: tokenValue, qrBase64: qr.toString('base64'), expiresAt: new Date(expires).toISOString() };
    }
    if (method === 'POST' && path === '/bindings/invites/redeem') {
      rate(user, 'binding-redeem', 20);
      check(safeText(body.token, 32), '邀请码无效'); const digest = inviteDigest(body.token.trim());
      const invite = db.prepare('SELECT * FROM binding_invites WHERE token_hash=?').get(digest);
      check(invite && invite.owner_id !== user.id && !invite.used_at && invite.expires > clock(), '邀请码已使用或已过期', 410);
      const consumed = db.prepare('UPDATE binding_invites SET used_at=? WHERE token_hash=? AND used_at IS NULL AND expires>?').run(clock(), digest, clock());
      check(consumed.changes === 1, '邀请码已使用或已过期', 410);
      const owner = db.prepare("SELECT id,name FROM users WHERE id=? AND role='user'").get(invite.owner_id);
      check(owner, '邀请码对应账号不存在', 404); return owner;
    }
    const bindingAction = path.match(/^\/bindings\/([^/]+)\/(accept|reject|revoke)$/);
    if (method === 'POST' && bindingAction) {
      const binding = db.prepare('SELECT * FROM bindings WHERE id=?').get(decodeURIComponent(bindingAction[1]));
      check(binding, '绑定请求不存在', 404);
      const action = bindingAction[2], stamp = time(); let next;
      if (action === 'accept' || action === 'reject') {
        check(binding.target_id === user.id, '只有目标用户可以处理绑定请求', 403);
        check(binding.state === 'pending', '绑定请求已处理', 409);
        next = action === 'accept' ? 'active' : 'rejected';
        const result = db.prepare("UPDATE bindings SET state=?,updated_at=? WHERE id=? AND target_id=? AND state='pending'").run(next, stamp, binding.id, user.id);
        check(result.changes === 1, '绑定请求已处理', 409);
      } else {
        check(binding.requester_id === user.id || binding.target_id === user.id, '无权撤销此绑定', 403);
        check(binding.state === 'active' || binding.state === 'pending' && binding.requester_id === user.id, '当前绑定不可撤销', 409);
        next = 'revoked';
        const result = db.prepare("UPDATE bindings SET state='revoked',updated_at=? WHERE id=? AND state IN ('active','pending')").run(stamp, binding.id);
        check(result.changes === 1, '绑定已撤销', 409);
      }
      return bindingSummary({ ...binding, state: next, updated_at: stamp }, user.id);
    }
    if (method === 'GET' && path === '/patients') return patients(user);
    if (method === 'GET' && path === '/location/reverse') { rate(user, 'map', 30); return upstream.reverse(q); }
    if (method === 'GET' && path === '/directory/hospitals') {
      check(safeText(q.city, 60), '请选择城市');
      const known = hospitals.filter(h => sameCity(h.city, q.city));
      if (!env.TENCENT_MAP_KEY) return known;
      rate(user, 'map', 30);
      let nearby;
      try { nearby = await upstream.hospitals(q); } catch (error) { if (known.length && error.status === 502) return known.map(h => ({ ...h, notice: '地图暂不可用，按所选城市展示已核验医院' })); throw error; }
      nearby.forEach(h => hospitalCache.set(h.id, h));
      // Prefer verified hospital IDs so doctors and companion coverage remain linked.
      const matched = nearby.map(h => { const verified = known.find(k => k.name === h.name); return verified ? { ...h, ...verified, distanceText: h.distanceText } : h; });
      return [...matched, ...known.filter(k => !matched.some(h => h.id === k.id))];
    }
    if (method === 'GET' && path === '/directory/search') {
      check(safeText(q.q, 60), '请输入城市或医院名称');
      const term = q.q.trim().toLocaleLowerCase();
      const matched = hospitals.filter(h => h.name.toLocaleLowerCase().includes(term) || String(h.city || '').toLocaleLowerCase().includes(term) || String(h.address || '').toLocaleLowerCase().includes(term));
      const citiesFound = [...new Set(matched.map(h => h.city).filter(Boolean))].map(city => ({ id: 'city:' + city, type: 'city', city, label: city, address: '按城市查看医院和陪诊师' }));
      const hospitalResults = matched.slice(0, 20).map(h => ({ ...h, type: 'hospital', label: h.name }));
      return [...citiesFound, ...hospitalResults].slice(0, 20);
    }
    if (method === 'GET' && path === '/directory/doctors') return doctors.filter(d => d.hospitalId === q.hospitalId && (!q.department || d.department === q.department));
    if (method === 'GET' && path === '/directory/guides') return guides.filter(g => g.reviewStatus === 'approved' && sameCity(g.city, q.city) && (!q.hospitalId || (g.hospitalIds || []).includes(q.hospitalId))).map(publicGuide);
    if (method === 'POST' && path === '/agent/reply') {
      check(Array.isArray(body.messages) && body.messages.length > 0 && body.messages.length <= 20 && body.messages.every(m => m && ['user', 'assistant'].includes(m.role) && safeText(m.content, m.role === 'assistant' ? 16000 : 1000)) && body.messages.reduce((sum, m) => sum + Buffer.byteLength(m.content || '', 'utf8'), 0) <= 55000 && body.messages.at(-1).role === 'user', 'AI 消息格式或长度无效');
      rate(user, 'ai', 10); return upstream.agent(body.messages.map(m => ({ role: m.role, content: m.content })));
    }
    if (method === 'GET' && path === '/orders') return ownOrders(user);
    if (method === 'GET' && path === '/orders/available') { approved(user); return db.prepare("SELECT body FROM orders WHERE status='pending'").all().map(r => JSON.parse(r.body)).filter(o => available(o, user)).map(o => participant(o, user) ? o : publicOrder(o)); }
    if (method === 'POST' && path === '/orders') {
      check(user.role !== 'guide', '请使用用户端预约', 403); rate(user, 'orders', 10);
      const patient = patients(user).find(p => p.id === body.patientId); check(patient, '服务对象未授权', 403);
      const hospital = hospitals.find(h => h.id === body.hospitalId) || hospitalCache.get(body.hospitalId); check(hospital, '请选择有效医院');
      check((hospital.departments || []).includes(body.department), '科室不属于当前医院');
      const doctor = body.doctorId ? doctors.find(d => d.id === body.doctorId && d.hospitalId === hospital.id && d.department === body.department) : null; check(!body.doctorId || doctor, '医生不属于当前医院或科室');
      const guide = body.guideId ? guides.find(g => g.id === body.guideId && g.reviewStatus === 'approved' && sameCity(g.city, hospital.city) && (g.hospitalIds || []).includes(hospital.id)) : null; check(!body.guideId || guide, '陪诊师不服务于当前医院');
      check(typeof body.visitAt === 'string' && /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(body.visitAt) && Number.isFinite(Date.parse(body.visitAt.replace(' ', 'T') + ':00+08:00')) && Date.parse(body.visitAt.replace(' ', 'T') + ':00+08:00') > Date.now() && new Date(Date.parse(body.visitAt.replace(' ', 'T') + ':00+08:00') + 8 * 3600000).toISOString().slice(0, 16).replace('T', ' ') === body.visitAt, '请选择未来的有效就诊时间');
      check(Number.isInteger(body.budgetMin) && Number.isInteger(body.budgetMax) && body.budgetMin > 0 && body.budgetMax >= body.budgetMin && body.budgetMax <= 100000, '预算区间无效');
      check(Array.isArray(body.serviceItems) && body.serviceItems.length > 0 && body.serviceItems.length <= 3 && body.serviceItems.every(x => ['陪同挂号', '候诊陪同', '检查引导'].includes(x)), '请选择有效服务事项');
      check(!body.notes || (typeof body.notes === 'string' && body.notes.length <= 500), '协助事项过长');
      const order = { id: randomUUID(), ownerId: user.id, patientId: patient.id, patientName: patient.name, hospitalId: hospital.id, hospital: hospital.name, city: hospital.city, department: body.department, doctorId: doctor ? doctor.id : '', doctorName: doctor ? doctor.name : '', guideId: guide ? guide.id : '', guideName: guide ? guide.name : '', visitAt: body.visitAt, budgetMin: body.budgetMin, budgetMax: body.budgetMax, serviceItems: [...new Set(body.serviceItems)], notes: body.notes || '', status: 'pending', events: [{ title: guide ? '已发送陪诊预约' : '已发布陪诊需求', at: time(), by: user.name }] };
      db.prepare('INSERT INTO orders VALUES(?,?,?,?,?)').run(order.id, user.id, order.guideId, order.status, JSON.stringify(order)); return order;
    }
    if (method === 'GET' && path === '/conversations') return ownOrders(user).filter(o => o.guideId).map(o => ({ id: o.id, title: user.role === 'guide' ? o.patientName : o.guideName, subtitle: o.hospital, status: o.status }));
    const match = path.match(/^\/orders\/([^/]+)(?:\/(chat|accept|cancel|events|review))?$/);
    if (match) {
      const order = getOrder(decodeURIComponent(match[1])), action = match[2];
      if (!action && method === 'GET') { check(participant(order, user) || available(order, user), '无权查看订单，缺少权限', 403); return participant(order, user) ? order : publicOrder(order); }
      if (action === 'accept' && method === 'POST') {
        const guide = approved(user); check(available(order, user), order.status !== 'pending' ? '订单已接单或不可接单' : '此预约无接单权限', 409);
        order.guideId = guide.id; order.guideName = guide.name; order.status = 'accepted'; order.events.push({ title: '陪诊师已确认预约', at: time(), by: guide.name });
        const result = db.prepare("UPDATE orders SET guide_id=?,status='accepted',body=? WHERE id=? AND status='pending' AND (guide_id='' OR guide_id=?)").run(guide.id, JSON.stringify(order), order.id, guide.id); check(result.changes === 1, '订单已被接单', 409); return order;
      }
      check(participant(order, user), '缺少订单访问权限', 403);
      if (action === 'chat') {
        check(order.guideId, '请先选择陪诊师或等待接单', 409);
        if (method === 'POST') {
          check(!['cancelled', 'completed'].includes(order.status), '订单已结束，仅可查看聊天记录', 409);
          check(safeText(body.content, 1000), '请输入 1–1000 字聊天内容'); check(safeText(body.clientId, 100), '消息标识无效'); rate(user, 'chat', 60);
          db.prepare('INSERT OR IGNORE INTO messages VALUES(?,?,?,?,?,?,?)').run(randomUUID(), order.id, user.id, body.clientId, body.content.trim(), user.name, time());
          const m = db.prepare('SELECT * FROM messages WHERE order_id=? AND sender=? AND client_id=?').get(order.id, user.id, body.clientId); return { id: m.id, content: m.content, senderName: m.sender_name, at: m.at, mine: true };
        }
        if (method === 'GET') return db.prepare('SELECT * FROM (SELECT rowid AS seq,* FROM messages WHERE order_id=? ORDER BY rowid DESC LIMIT 200) ORDER BY seq').all(order.id).map(m => ({ id: m.id, content: m.content, senderName: m.sender_name, at: m.at, mine: m.sender === user.id }));
      }
      if (action === 'cancel' && method === 'POST') { check(order.ownerId === user.id && ['pending','accepted'].includes(order.status), '当前订单不可取消', 409); order.status = 'cancelled'; order.events.push({ title: '用户已取消预约', at: time(), by: user.name }); return saveOrder(order); }
      if (action === 'events' && method === 'POST') {
        approved(user); check(order.guideId === user.guideId && ['accepted','serving'].includes(order.status), '当前订单不能记录服务', 409);
        const title = body.title, arrived = order.events.some(e => e.title === '到达医院'), started = order.events.some(e => e.title === '开始陪诊');
        check(['到达医院','开始陪诊','添加服务节点','完成交接'].includes(title), '服务节点无效');
        check(title === '到达医院' ? !arrived : title === '开始陪诊' ? arrived && !started : started, '请按到院、开始陪诊、完成交接的顺序操作', 409);
        order.status = title === '完成交接' ? 'completed' : 'serving'; order.events.push({ title, at: time(), by: user.name }); return saveOrder(order);
      }
      if (action === 'review' && method === 'POST') { check(order.ownerId === user.id && order.status === 'completed' && !order.review, '当前订单不能评价', 409); check([3,4,5].includes(body.rating) && typeof body.content === 'string' && body.content.length <= 500, '评价无效'); order.review = { rating: body.rating, content: body.content }; return saveOrder(order); }
    }
    if (method === 'GET' && path === '/family') return (user.patients || []).filter(p => p.status === 'confirmed');
    if (method === 'GET' && path === '/records') return [];
    if (path.startsWith('/records') || path.startsWith('/grants')) throw new ServiceError(501, '病历存储与授权服务尚未配置');
    if (path === '/reminders') {
      if (method === 'GET') return db.prepare("SELECT body FROM items WHERE owner=? AND kind='reminder' ORDER BY rowid DESC").all(user.id).map(r => JSON.parse(r.body));
      if (method === 'POST') { check(safeText(body.title, 40) && safeText(body.content, 300) && safeText(body.remindAt, 30), '提醒内容无效'); const reminder = { id: randomUUID(), title: body.title, content: body.content, remindAt: body.remindAt, done: false }; db.prepare('INSERT INTO items VALUES(?,?,?,?)').run(reminder.id, user.id, 'reminder', JSON.stringify(reminder)); return reminder; }
    }
    const reminderMatch = path.match(/^\/reminders\/([^/]+)\/complete$/);
    if (reminderMatch && method === 'POST') { const row = db.prepare("SELECT body FROM items WHERE id=? AND owner=? AND kind='reminder'").get(reminderMatch[1], user.id); check(row, '提醒不存在', 404); const reminder = JSON.parse(row.body); reminder.done = !reminder.done; db.prepare('UPDATE items SET body=? WHERE id=?').run(JSON.stringify(reminder), reminder.id); return reminder; }
    if (path === '/guide/profile' && method === 'GET') return publicGuide(approved(user));
    if (path === '/guide/income' && method === 'GET') { approved(user); return { total: 0, pending: 0, settled: 0, items: [] }; }
    if (path === '/guide/reviews' && method === 'GET') { approved(user); const items = ownOrders(user).filter(o => o.review).map(o => o.review); return { rating: items.length ? Number((items.reduce((s,r) => s + r.rating, 0) / items.length).toFixed(1)) : 0, count: items.length, items }; }
    if (path === '/messages' && method === 'GET') return [];
    throw new ServiceError(404, '接口不存在');
  }
  return { dispatch, close: () => db.close() };
}
module.exports = { createService };
