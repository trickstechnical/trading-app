import { NextRequest } from 'next/server';
import { proxyOptionsRequest } from '@/lib/api/options-proxy';

export async function POST(request: NextRequest) {
  try {
    const body = await request.json();
    return proxyOptionsRequest('paper/sell', 'POST', body);
  } catch {
    return Response.json({ error: 'Invalid request body.' }, { status: 400 });
  }
}
