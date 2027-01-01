import assert from 'node:assert/strict';
import test from 'node:test';

const id = 'a'.repeat(32);
const path = '/api/attempts/' + id;

class Element {
    constructor(text = '') { this.textContent = text; }
    children = [];
    handlers = {};
    append(...elements) { this.children.push(...elements); }
    replaceChildren(...elements) { this.children = elements; }
    addEventListener(event, fn) { this.handlers[event] = fn; }
    getContext() { return {}; }
    set innerHTML(_) { throw new Error('Unexpected HTML interpretation'); }
}

function page(t, respond) {
    const restart = new Element();
    const nodes = {};
    const navigation = [];
    const doubles = {
        document: {
            getElementById: key => nodes[key] ??= new Element(), body: new Element(),
            querySelectorAll: () => [restart, new Element()], createElement: () => new Element()
        },
        sessionStorage: { getItem: () => 'before' },
        window: { addEventListener() {}, innerWidth: 320 },
        location: { search: '?id=' + id, assign: url => navigation.push(url), replace: url => navigation.push(url) },
        setInterval: () => 0,
        fetch: async (url, options) => {
            assert.equal(options.credentials, 'same-origin');
            if (options.method) assert.equal(options.headers['X-CSRF-Token'], 'synthetic');
            const data = url === '/api/session' ?
                { csrfToken: 'synthetic', authenticated: true, candidateId: 'before' } : await respond(url, options);
            return Response.json({ success: true, data });
        }
    };
    for (const [name, value] of Object.entries(doubles)) {
        const old = globalThis[name];
        globalThis[name] = value;
        t.after(() => { globalThis[name] = old; });
    }
    return { nodes, restart, navigation };
}

test('report renders code literally and starting again preserves the interview', async t => {
    const code = 'if (a < b) return "<strong>yes</strong>";';
    const calls = [];
    const ui = page(t, url => {
        calls.push(url);
        return { answers: [{ question: 'Example', expected_answer: code, user_answer: code }] };
    });
    await import('../frontend/result.js');
    const compare = ui.nodes.auditLog.children[0].children[2];
    assert.equal(compare.children[0].children[1].textContent, code);
    assert.equal(compare.children[1].children[1].textContent, code);
    await ui.restart.handlers.click();
    assert.deepEqual(calls, [path + '/report']);
    assert.deepEqual(ui.navigation, ['/selection.html']);
});

test('lost confirmation keeps the draft and resends the original request once', async t => {
    const writes = [];
    const ui = page(t, (url, options) => {
        if (url === path) {
            return { status: 'active', skills: ['SQL'], questions: [
                { id: 'one', question: 'First', draft: 'draft', revision: 1 },
                { id: 'two', question: 'Second', draft: '', revision: 0 }
            ] };
        }
        assert.equal(options.method, 'PUT');
        assert.equal(ui.nodes.skipBtn.disabled, true);
        assert.equal(ui.nodes.submitBtn.disabled, true);
        if (url.endsWith('/draft')) {
            assert.deepEqual(JSON.parse(options.body), { text: 'updated', revision: 1 });
            return { revision: 2 };
        }
        assert.equal(url, path + '/questions/one/submission');
        writes.push(JSON.parse(options.body));
        if (writes.length === 1) throw new Error('Dropped connection');
        return { receivedAt: 123 };
    });
    const old = console.error;
    console.error = () => {}; // No camera in this DOM double.
    t.after(() => { console.error = old; });
    await import('../frontend/interview.js');
    const { ansInput, qDisplay, submitBtn, retrySave } = ui.nodes;
    assert.equal(ansInput.value, 'draft');
    ansInput.value = 'updated';
    ansInput.handlers.input();
    await submitBtn.handlers.click();
    assert.equal(qDisplay.textContent, 'First');
    assert.equal(ansInput.value, 'updated');
    assert.equal(retrySave.hidden, false);
    await retrySave.handlers.click();
    assert.equal(writes.length, 2);
    assert.equal(writes[0].revision, 2);
    assert.deepEqual(writes[0], writes[1]);
    assert.equal(qDisplay.textContent, 'Second');
});


test('history resumes the chosen attempt and requires confirmation before deleting just that row', async t => {
    const items = [{ id, skills: ['SQL'], persona: 'Formal', status: 'active', createdAt: 10, expiresAt: 100 }];
    let deletes = 0;
    const ui = page(t, (url, options) => {
        if (url === '/api/attempts?page=1') return { items, hasMore: false };
        assert.equal(url, path);
        assert.equal(options.method, 'DELETE');
        assert.equal(options.headers['X-CSRF-Token'], 'synthetic');
        assert.deepEqual(JSON.parse(options.body), { confirm: id });
        deletes++;
        items.pop();
        return null;
    });
    const original = globalThis.confirm;
    globalThis.confirm = () => false;
    t.after(() => { globalThis.confirm = original; });
    await import('../frontend/history.js');
    const list = ui.nodes.list;
    const [resume, end, remove] = list.children[0].children[1].children;
    assert.equal(resume.href, '/interview.html?id=' + id);
    assert.equal(end.textContent, 'End early');
    await remove.handlers.click();
    assert.equal(deletes, 0);
    globalThis.confirm = () => true;
    await remove.handlers.click();
    assert.equal(deletes, 1);
    assert.equal(list.children.length, 0);
});
