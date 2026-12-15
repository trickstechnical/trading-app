import { NextRequest } from 'next/server';
import { proxyOptionsRequest } from '@/lib/api/options-proxy';

export async function GET(request: NextRequest) {
  const params = request.nextUrl.searchParams;
  const underlyingSymbol = params.get('underlying_symbol');
  const expiry = params.get('expiry');
  const optionType = params.get('option_type');

  if (!underlyingSymbol || !expiry || !optionType) {
    return Response.json(
      { error: 'underlying_symbol, expiry and option_type are required.' },
      { status: 400 },
    );
  }

  if (optionType !== 'CE' && optionType !== 'PE') {
    return Response.json({ error: 'option_type must be CE or PE.' }, { status: 400 });
  }

  const query = new URLSearchParams({
    underlying_symbol: underlyingSymbol,
    expiry,
    option_type: optionType,
  });

  return proxyOptionsRequest(`contracts?${query}`);
}
