export interface TeamRow {
  abbr: string;
  name: string;
  conf: string;
  div: string;
  w: number;
  l: number;
  home_w: number;
  home_l: number;
  road_w: number;
  road_l: number;
  neutral_w: number;
  neutral_l: number;
  ppg: number;
  opp_ppg: number;
  diff: number;
  bref_w: number;
  bref_l: number;
  pw: number;
  pl: number;
  mov: number;
  sos: number;
  srs: number;
  ortg: number;
  drtg: number;
  nrtg: number;
  pace: number;
  off_efg: number;
  off_tov: number;
  off_orb: number;
  off_ft_fga: number;
  def_efg: number;
  def_tov: number;
  def_drb: number;
  def_ft_fga: number;
  freshness_flag: string | null;
  standings_url: string;
  efficiency_url: string;
}

export interface ArenaRow {
  abbr: string;
  team_id: number;
  city: string;
  name: string;
  arena: string;
  lat: number;
  lon: number;
  tz: string;
  source_url: string;
  status: string;
}

export interface RestContext {
  rest_days: number | null;
  is_b2b: boolean | null;
  is_3_in_4: boolean | null;
  prev_venue: string | null;
  travel_miles: number | null;
  context_flag: string;
}

export interface ProjectionRow {
  date: string;
  tip_et: string;
  nba_game_id: string;
  espn_game_id: string | null;
  matchup: string;
  away: string;
  home: string;
  kalshi_event_ticker: string;
  kalshi_url: string | null;
  source_url: string;
  lines_url: string;
  headline_disagreement_prob: number;
  headline_disagreement_pts: number;
  confidence_tier: string;
  est_a_efficiency_margin_home: number;
  est_a_efficiency_prob_home: number;
  est_b_srs_margin_home: number;
  est_b_srs_prob_home: number;
  four_factors_diag_diff: number;
  secondary_blended_margin_home: number;
  secondary_blended_prob_home: number;
  expected_possessions: number;
  ppp_home: number;
  ppp_away: number;
  model_total_poss_ppp: number;
  comparison_naive_ppg_total: number;
  dk_home_spread: number | null;
  dk_implied_prob_home: number | null;
  dk_total: number | null;
  total_diff_vs_dk: number | null;
  kalshi_home_mid: number | null;
  edge_vs_kalshi_mid: number | null;
  market_anchor_weight_w: number | null;
  market_anchor_status: string;
  home_rest_ctx: RestContext;
  away_rest_ctx: RestContext;
  home_luck_z: number;
  away_luck_z: number;
  home_luck_status: string;
  away_luck_status: string;
  luck_gate_excluded: boolean;
  rotation_availability: string;
  surface: string;
  bet_surface_status: string;
  bet_blocking_gates: string[];
  freshness_flags: string[];
}

export interface GatedBetRow {
  nba_game_id: string;
  date: string;
  matchup: string;
  kalshi_event_ticker: string;
  surface: string;
  status: string;
  published_for_execution: boolean;
  blocking_gates: string[];
  gate_count: number;
  headline_disagreement_prob: number;
  source_url: string;
}

export interface LuckRow {
  abbr: string;
  bref_record: string;
  pyth_record: string;
  win_diff_vs_pyth: number;
  luck_z: number;
  noise_band_limit: number;
  status: string;
  bet_surface_allowed: boolean;
}

export interface FinalGameRow {
  date: string;
  nba_game_id: string;
  away: string;
  home: string;
  away_score: number | null;
  home_score: number | null;
  away_q: number[] | null;
  home_q: number[] | null;
  venue: string;
  status: string;
  kalshi_pregame_note: string | null;
  source_url: string;
  kalshi_url: string | null;
}

export interface MarketHistoryPoint {
  label: string;
  t_sec: number;
  price: number;
  event: string | null;
  event_url: string | null;
}

export interface OrderLevel {
  price: number;
  contracts: number;
}

export interface KalshiMarket {
  ticker: string;
  event_ticker: string;
  title: string;
  subtitle: string;
  category: string;
  status: string;
  yes_price: number | null;
  no_price: number | null;
  pregame_yes_price?: number;
  volume_usd: number | null;
  quote_timestamp_et: string;
  snapshot_type: string;
  spread_ref: number | null;
  total_ref: number | null;
  settlement_rule: string;
  source_url: string;
  orderbook_replay: {
    note: string;
    is_simulated_depth: boolean;
    yes_bids: OrderLevel[];
    no_bids: OrderLevel[];
  };
  history_replay: {
    note: string;
    is_simulated: boolean;
    points: MarketHistoryPoint[];
  };
}

export interface KalshiTopic {
  topic_id: string;
  label: string;
  series_tickers: string[];
  markets: KalshiMarket[];
}

export interface LedgerEntry {
  seq: number;
  prev_hash: string;
  entry_hash: string;
  recorded_at_utc: string;
  event_type: string;
  surface: string;
  nba_game_id: string;
  date: string;
  matchup: string;
  headline_disagreement_prob?: number;
  secondary_blended_prob_home?: number;
  model_total_poss_ppp?: number;
  outcome?: string;
  official_final?: string;
  stake_usd?: number;
  source_url: string;
  note?: string;
}

export interface PaperTrade {
  id: string;
  createdAt: string;
  ticker: string;
  title: string;
  side: 'YES' | 'NO';
  role: 'taker' | 'maker';
  price: number;
  contracts: number;
  feeUsd: number;
  totalCostUsd: number;
  category: string;
}
