'use client';
import { useState, type FormEvent } from 'react';

// Render behind the same origin as the Next.js or FastAPI example.
export default function Support() {
  const [answer,setAnswer] = useState('');
  const [busy,setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const question = new FormData(event.currentTarget).get('question');
    setBusy(true);
    try {
      const res = await fetch('/api/support', {
        method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({question})
      });
      if (!res.ok) throw new Error();
      const data = await res.json();
      setAnswer(data.answer || data.reason || data.status);
    } catch { setAnswer('Unable to answer right now.'); }
    finally { setBusy(false); }
  }
  return <form onSubmit={submit}>
    <label>Question <input name="question" maxLength={1200} required /></label>
    <button disabled={busy}>Ask</button>
    <p aria-live="polite">{answer}</p>
  </form>;
}
