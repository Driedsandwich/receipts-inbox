// Run with node --test tests/inbox.test.js.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const html = readFileSync(__dirname + "/../ui/index.html", "utf8");
const script = html.split("<script>")[1].split("</script>")[0];

function inbox() {
  const elements = {};
  function element() {
    return {
      dataset: {}, style: {}, children: [],
      append(...items) { this.children.push(...items); },
      replaceChildren(...items) { this.children = items; },
      addEventListener(type, handler) { this[type] = handler; },
      showModal() { this.open = true; },
      close() { this.open = false; },
      reset() { this.body = ""; },
      setAttribute() {},
      focus() {},
    };
  }
  const get = id => elements[id] ??= element();
  const requests = {};
  runInNewContext(script, {
    document: {
      getElementById: get,
      createElement: element,
      createDocumentFragment: element,
      createTextNode: String,
    },
    FormData: class { constructor(form) { return [["body", form.body]]; } },
    setInterval() {},
    fetch: path => new Promise(resolve => {
      requests[path] = data => resolve({ ok: true, json: async () => data });
    }),
  });
  const form = get("paste-form");
  const first = { id: "first", subject: "First message", body: "First content", category: "spam", flags: [] };
  function submit() {
    get("open-paste").click();
    form.body = first.body;
    return form.submit({ preventDefault() {}, currentTarget: form });
  }
  const answer = { ...first, terms: {}, source: {}, dropped_terms: [] };
  const finishPaste = () => requests["/api/analyze"]({ email: first, answer });
  const finishDetail = () => requests["/api/answer/first"]({ email: first, answer });
  return { get, form, first, submit, finishPaste, finishDetail, load: requests["/api/emails"] };
}

test("a paste response preserves input entered after reopening the dialog", async () => {
  const { get, form, submit, finishPaste, load } = inbox();
  load({ emails: [] });
  const pending = submit();
  get("cancel-paste").click();
  get("open-paste").click();
  form.body = "Next message 🎬";
  finishPaste();
  await pending;
  assert.equal(form.body, "Next message 🎬");
  assert.equal(get("paste-dialog").open, true);
  assert.equal(get("inbox-count").textContent, "1 message");
});

test("a late empty list keeps the message pasted during startup", async () => {
  const { get, submit, finishPaste, load } = inbox();
  const pending = submit();
  finishPaste();
  await pending;
  load({ emails: [] });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(get("inbox-count").textContent, "1 message");
  assert.equal(get("email-subject").textContent, "First message");
});

test("a late list that already includes the paste keeps the server order and selection", async () => {
  const { get, first, submit, finishPaste, load } = inbox();
  const pending = submit();
  finishPaste();
  await pending;
  load({ emails: [
    { id: "second", subject: "Newer message from the other window", category: "spam", flags: [] },
    first,
  ] });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(get("inbox-count").textContent, "2 messages");
  assert.equal(get("email-list").children[0].children[1].textContent, "Newer message from the other window");
  assert.equal(get("email-subject").textContent, "First message");
});

test("the paste response does not duplicate a message already in the list", async () => {
  const { get, first, submit, finishPaste, finishDetail, load } = inbox();
  const pending = submit();
  load({ emails: [first] });
  await new Promise(resolve => setImmediate(resolve));
  finishDetail();
  finishPaste();
  await pending;
  assert.equal(get("inbox-count").textContent, "1 message");
});
