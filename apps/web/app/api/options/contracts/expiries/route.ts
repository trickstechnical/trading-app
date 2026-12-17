import { NextRequest } from 'next/server';
import { proxyOptionsRequest } from '@/lib/api/options-proxy';

export async function GET(request: NextRequest) {
  const params = request.nextUrl.searchParams;
  const underlyingSymbol = params.get('underlying_symbol');

  if (!underlyingSymbol) {
    return Response.json({ error: 'underlying_symbol is required.' }, { status: 400 });
  }

  return proxyOptionsRequest(
    `contracts/expiries?${new URLSearchParams({
      underlying_symbol: underlyingSymbol,
    })}`,
  );
}
