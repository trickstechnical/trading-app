import { proxyOptionsRequest } from '@/lib/api/options-proxy';

export async function GET() {
  return proxyOptionsRequest('paper/positions');
}
