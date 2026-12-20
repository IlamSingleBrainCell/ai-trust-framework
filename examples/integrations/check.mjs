import assert from 'node:assert/strict';
import { APIError, Client } from '@aitrust/client';
import { POST } from './dist/route.js';
const url = 'http://127.0.0.1:8092';
const client = new Client(url, 'sandbox');
const result = await client.ask('shipping');
assert.match(result.answer,/three business days/);
let answer = '', final;
for await(const event of client.stream('shipping')) {
  if (event.type==='delta') answer += event.text;
  else final = event.result;
}
assert.equal(answer,result.answer);
assert.deepEqual(final.sources,result.sources);
await assert.rejects(new Client(url,'sandbox','fixture').ask('shipping'),APIError);
assert.throws(()=>new Client('http://untrusted.invalid','sandbox'));
const response = await POST(new Request(url+'/api/support',{method:'POST',body:JSON.stringify({question:'shipping'})}));
assert.equal((await response.json()).answer,answer);
const original = globalThis.fetch;
try {
  globalThis.fetch = async () => new Response('data: {"type":"delta","text":"partial"}\n\n',
    {headers:{'Content-Type':'text/event-stream'}});
  await assert.rejects(async () => {
    for await (const event of client.stream('shipping')) assert.equal(event.text,'partial');
  }, /before done/);
} finally {globalThis.fetch = original;}
