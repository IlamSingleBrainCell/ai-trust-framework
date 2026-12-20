// Next.js App Router: app/api/support/route.ts. Sandbox only.
import { Client } from '@aitrust/client';
const client = new Client('http://127.0.0.1:8092','sandbox');

export async function POST(req: Request) {
  const body = await req.json().catch(() => null);
  if (typeof body?.question !== 'string' || !body.question.trim() || body.question.length > 1200)
    return Response.json({error:'Invalid question'}, {status:400});
  try {
    return Response.json(await client.ask(body.question,{signal:req.signal}));
  } catch {
    return Response.json({error:'Upstream unavailable'}, {status:502});
  }
}
