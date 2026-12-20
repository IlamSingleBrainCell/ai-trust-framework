export class APIError extends Error {
  constructor(status) {
    super('AI Trust request failed (HTTP ' + status + ')');
    this.status = status;
  }
}

export class Client {
  #url;
  #token;
  constructor(baseUrl, workspace, token) {
    const url = new URL(baseUrl);
    const loopback = ['localhost','127.0.0.1','[::1]'].includes(url.hostname);
    if ((url.protocol !== 'https:' && !(loopback && url.protocol === 'http:')) ||
        url.username || url.password || url.search || url.hash ||
        !/^[a-z0-9][a-z0-9_-]{0,63}$/.test(workspace)) throw new Error('Invalid workspace or URL');
    this.#url = url.href.replace(/\/+$/, '') + '/v1/' + workspace;
    this.#token = token;
  }
  async #post(action, body, signal) {
    const headers = {'Content-Type':'application/json'};
    if (this.#token) headers.Authorization = 'Bearer ' + this.#token;
    const response = await fetch(this.#url + '/' + action, {
      method:'POST', headers, body:JSON.stringify(body), signal, redirect:'error', credentials:'omit'
    });
    if (!response.ok) throw new APIError(response.status);
    return response;
  }
  async ask(question, {tool, signal}={}) {
    return (await this.#post('ask', {question,tool}, signal)).json();
  }
  async *stream(question, {tool, signal}={}) {
    const res = await this.#post('stream', {question,tool}, signal);
    if (!res.headers.get('content-type')?.startsWith('text/event-stream')) throw new Error('Expected event stream');
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let pending = '';
    try {
      while (true) {
        const {value,done} = await reader.read();
        if (done) throw new Error('Stream closed before done');
        pending += value;
        const lines = pending.split('\n');
        pending = lines.pop();
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          const event = JSON.parse(line.slice(6));
          yield event;
          if (event.type === 'done') return;
        }
      }
    } finally { await reader.cancel(); }
  }
  async start(question) {
    return (await this.#post('start',{question})).json();
  }
  async status(run_id) {
    return (await this.#post('status',{run_id})).json();
  }
  async decide(run_id, approval_id, approve) {
    if (typeof approve !== 'boolean') throw new TypeError('Explicit boolean decision required');
    return (await this.#post(approve?'approve':'reject',{run_id,approval_id})).json();
  }
}
