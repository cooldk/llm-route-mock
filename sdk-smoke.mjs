// Usage: node sdk-smoke.mjs http://127.0.0.1:<port>/v1
import assert from 'node:assert/strict';
// Keep this process independent of SDK credentials and custom headers.
for (const key of Object.keys(process.env)) {
  if (/^(OPENAI_|ANTHROPIC_)/i.test(key)) delete process.env[key];
}
const { default: OpenAI } = await import('openai');
const { default: Anthropic } = await import('@anthropic-ai/sdk');

const baseURL = process.argv[2];
assert.match(baseURL, /^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}\/v1$/);
const { origin } = new URL(baseURL);
const options = {
  apiKey: 'local-test', maxRetries: 0, timeout: 5000,
  fetch(url, init) {
    assert.equal(new URL(url instanceof Request ? url.url : url).origin, origin);
    return fetch(url, { ...init, redirect: 'error' });
  },
};
const ai = new OpenAI({ ...options, baseURL });
const claude = new Anthropic({ ...options, baseURL: origin });
const model = 'demo-model';
const messages = [{ role: 'user', content: 'ping' }];

function check(label, result, text, format = 'other') {
  assert.equal(result.model, model);
  assert.equal(text, 'ROUTE_OK');
  const u = result.usage;
  assert.equal(format === 'chat' ? u.prompt_tokens : u.input_tokens, 7);
  assert.equal(format === 'chat' ? u.completion_tokens : u.output_tokens, 3);
  if (format !== 'messages') assert.equal(u.total_tokens, 10);
  console.log(label, text, '7+3');
}

const page = await ai.models.list();
assert(page.data.some(entry => entry.id === model));
console.log('Models', model);
const chat = await ai.chat.completions.create({ model, messages });
check('Chat JSON', chat, chat.choices[0].message.content, 'chat');
const chatStream = ai.chat.completions.stream({
  model, messages, stream_options: { include_usage: true },
});
const full = await chatStream.finalChatCompletion();
check('Chat SSE', full, full.choices[0].message.content, 'chat');

const response = await ai.responses.create({ model, input: 'ping' });
check('Responses JSON', response, response.output_text);
const stream = ai.responses.stream({ model, input: 'ping' });
const final = await stream.finalResponse();
check('Responses SSE', final, final.output_text);

const body = { model, messages, max_tokens: 32 };
const message = await claude.messages.create(body);
check('Messages JSON', message, message.content[0].text, 'messages');
const end = await claude.messages.stream(body).finalMessage();
check('Messages SSE', end, end.content[0].text, 'messages');
