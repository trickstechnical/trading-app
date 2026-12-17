import { NextResponse } from 'next/server';
import { proxyOptionsRequest } from '@/lib/api/options-proxy';

export async function GET(request: Request) {
  const { searchParams } = new URL(request.url);
  const optionContractId = searchParams.get('option_contract_id');

  if (!optionContractId) {
    return NextResponse.json({ error: 'option_contract_id is required' }, { status: 400 });
  }

  return proxyOptionsRequest(
    `market-snapshot?option_contract_id=${encodeURIComponent(optionContractId)}`,
  );
}
