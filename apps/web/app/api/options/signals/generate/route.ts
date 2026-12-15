import { NextRequest } from 'next/server';
import { proxyOptionsRequest } from '@/lib/api/options-proxy';

export async function POST(request: NextRequest) {
  const body = await request.json();

  return proxyOptionsRequest('signals/generate', 'POST', body);
}
