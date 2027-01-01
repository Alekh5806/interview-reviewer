// No browser or provider needed. Exercise the real page module with minimal DOM doubles.
import assert from 'node:assert/strict';
import test from 'node:test';

test('report renders code literally and uses the session when clearing history', async t => {
    class Element {
        children = [];
        handlers = {};
        append(...elements) { this.children.push(...elements); }
        addEventListener(event, fn) { this.handlers[event] = fn; }
        getContext() { return {}; }
        set innerHTML(_) { throw new Error('Unexpected HTML interpretation'); }
    }
    const [restart, print] = [new Element(), new Element()];
    const nodes = { auditLog: new Element(), auditStatus: new Element(), matrixBg: new Element() };
    const state = new Map([['candidate_id', 'before'], ['active_questions', 'old']]);
    const code = 'if (a < b) return "<strong>yes</strong>";';
    const posts = [];
    const navigation = [];
    const doubles = {
        document: {
            getElementById: id => nodes[id], body: new Element(),
            querySelectorAll: () => [restart, print], createElement: () => new Element()
        },
        sessionStorage: {
            getItem: key => state.get(key), setItem: (key, value) => state.set(key, value),
            removeItem: key => state.delete(key)
        },
        window: { addEventListener() {}, innerWidth: 320 },
        location: { assign: url => navigation.push(url), replace: url => navigation.push(url) },
        confirm: () => true,
        setInterval: () => 0,
        fetch: async (path, options) => {
            assert.equal(options.credentials, 'same-origin');
            const data = {
                '/api/session': { csrfToken: 'synthetic', authenticated: true, candidateId: 'before' },
                '/api/history': [{ question: 'Example', expected_answer: code, user_answer: code }],
                '/api/clear-session': { status: 'cleared' }
            };
            assert.ok(Object.hasOwn(data, path));
            if (options.method === 'POST') posts.push([path, options.headers['X-CSRF-Token'], options.body]);
            return Response.json({ success: true, data: data[path] });
        }
    };
    for (const [name, value] of Object.entries(doubles)) {
        const old = globalThis[name];
        globalThis[name] = value;
        t.after(() => { globalThis[name] = old; });
    }
    await import('../frontend/result.js');
    const compare = nodes.auditLog.children[0].children[2];
    assert.equal(compare.children[0].children[1].textContent, code);
    assert.equal(compare.children[1].children[1].textContent, code);
    await restart.handlers.click();
    assert.deepEqual(posts, [['/api/clear-session', 'synthetic', '{}']]);
    assert.equal(state.has('active_questions'), false);
    assert.deepEqual(navigation, ['/selection.html']);
});
