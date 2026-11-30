
import { NextRequest, NextResponse } from 'next/server';

export async function GET(request: NextRequest) {
  try {
    const symbol = request.nextUrl.searchParams.get('symbol')
      || 'NSE:SBIN-EQ';

    const response = await fetch(
      `${process.env.PAPER_TRADING_API_URL}/api/signals/latest?symbol=${encodeURIComponent(symbol)}`,
      {
        cache: 'no-store',
      },
    );

    const data = await response.json();

    return NextResponse.json(data, {
      status: response.status,
      headers: {
        'Cache-Control': 'no-store',
      },
    });
  } catch {
    return NextResponse.json(
      { error: 'Unable to fetch latest trading signal.' },
      { status: 502 },
    );
  }
}
