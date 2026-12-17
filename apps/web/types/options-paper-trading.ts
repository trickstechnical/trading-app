export interface OptionsPaperAccount {
  id: number;
  name: string;
  initial_balance: string;
  balance: string;
  used_capital: string;
  created_at: string | null;
}

export interface OptionsPaperPosition {
  id: number;
  account_id: number;
  option_contract_id: number;
  symbol: string;
  quantity: number;
  average_price: string;
  total_entry_value: string;
  entry_charges: string;
  stop_loss: string | null;
  target_price: string | null;
  updated_at: string | null;
}

export interface OptionsPaperOrder {
  id: number;
  account_id: number;
  option_contract_id: number;
  symbol: string;
  side: 'BUY' | 'SELL';
  quantity: number;
  price: string;
  total_value: string;
  charges: string;
  status: string;
  order_type: string;
  created_at: string | null;
}

export interface OptionsPaperTrade {
  id: number;
  account_id: number;
  option_contract_id: number;
  symbol: string;
  order_id: number;
  quantity: number;
  entry_price: string;
  exit_price: string;
  entry_charges: string;
  exit_charges: string;
  gross_pnl: string;
  net_pnl: string;
  realized_pnl: string;
  exit_reason: string;
  created_at: string | null;
}

export interface OptionsPaperPositionsResponse {
  count: number;
  positions: OptionsPaperPosition[];
}

export interface OptionsPaperOrdersResponse {
  count: number;
  orders: OptionsPaperOrder[];
}

export interface OptionsPaperTradesResponse {
  count: number;
  total_realized_pnl: string;
  trades: OptionsPaperTrade[];
}

export interface OptionsPaperDashboard {
  account: OptionsPaperAccount;
  positions: OptionsPaperPosition[];
  orders: OptionsPaperOrder[];
  trades: OptionsPaperTrade[];
  total_realized_pnl: string;
}

export interface OptionsContract {
  id: number;
  symbol: string;
  underlying_instrument_id: number;
  exchange: string;
  expiry_date: string;
  strike_price: number;
  option_type: 'CE' | 'PE';
  lot_size: number;
  tick_size: number;
  tradable: boolean;
}

export interface OptionsPaperBuyRequest {
  option_contract_id: number;
  lots: number;
  price: number;
  stop_loss: number | null;
  target_price: number | null;
}

export interface OptionsPaperSellRequest {
  option_contract_id: number;
  quantity: number;
  price: number;
  exit_reason: string;
}
