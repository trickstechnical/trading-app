import { NextResponse } from 'next/server';

const API_BASE_URL = process.env.PAPER_TRADING_API_URL;

export async function proxyOptionsRequest(
  path: string,
  method: 'GET' | 'POST' = 'GET',
  body?: unknown,
) {
  try {
    if (!API_BASE_URL) {
      throw new Error('PAPER_TRADING_API_URL is not configured.');
    }

    const response = await fetch(`${API_BASE_URL}/api/options/${path}`, {
      method,
      headers: {
        ...(body !== undefined && {
          'Content-Type': 'application/json',
        }),
      },
      ...(body !== undefined && {
        body: JSON.stringify(body),
      }),
      cache: 'no-store',
    });

    const data = await response.json();

    return NextResponse.json(data, {
      status: response.status,
      headers: {
        'Cache-Control': 'no-store',
      },
    });
  } catch {
    return NextResponse.json({ error: 'Unable to connect to the options API.' }, { status: 502 });
  }
}
