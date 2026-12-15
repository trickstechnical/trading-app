import { NextResponse } from 'next/server';

const ALLOWED_RESOURCES = ['account', 'positions', 'orders', 'trades'] as const;

type Resource = (typeof ALLOWED_RESOURCES)[number];

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ resource: string }> },
) {
  const { resource } = await params;

  if (!ALLOWED_RESOURCES.includes(resource as Resource)) {
    return NextResponse.json({ error: 'Invalid options paper-trading resource.' }, { status: 404 });
  }

  try {
    const baseUrl = process.env.PAPER_TRADING_API_URL;

    if (!baseUrl) {
      throw new Error('PAPER_TRADING_API_URL is not configured.');
    }

    const response = await fetch(`${baseUrl}/api/options/paper/${resource}`, { cache: 'no-store' });

    const data = await response.json();

    return NextResponse.json(data, {
      status: response.status,
      headers: {
        'Cache-Control': 'no-store',
      },
    });
  } catch {
    return NextResponse.json(
      { error: 'Unable to fetch options paper-trading data.' },
      { status: 502 },
    );
  }
}
