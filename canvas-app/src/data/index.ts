import arenasData from '../../data/arenas.json';
import teamsData from '../../data/teams.json';
import finalsData from '../../data/finals.json';
import injuryReportPrev from '../../data/injuries/report_2026-12-15_1800ET.json';
import injuryReportCurr from '../../data/injuries/report_2026-12-15_2230ET.json';
import injuryDiff from '../../data/injuries/diff_latest.json';
import playerLogsData from '../../data/player_logs.json';
import rotationSharesData from '../../data/rotation_shares.json';
import kalshiMarketsData from '../../data/kalshi_markets.json';
import modelOutputsData from '../../data/model_outputs.json';
import ledgerRootsData from '../../data/ledger_roots.json';
import leaderboardData from '../../data/strategies_leaderboard.json';
import reviewItemsData from '../../data/review_items.json';
import openQuestionsData from '../../data/open_questions.json';
import suggestionsData from '../../data/suggestions.json';
import toolsStatusData from '../../data/tools_status.json';
import runtimeStatusData from '../../data/runtime_status.json';
import ledgerRaw from '../../data/ledger.jsonl?raw';

import type { ArenaRow, FinalGameRow, GatedBetRow, KalshiTopic, LedgerEntry, LuckRow, ProjectionRow, TeamRow } from '../types';

export const arenas = arenasData.arenas as ArenaRow[];
export const arenasMeta = arenasData.metadata;
export const teams = teamsData.teams as TeamRow[];
export const teamsMeta = teamsData.metadata;
export const finals = finalsData.games as FinalGameRow[];
export const finalsMeta = finalsData.metadata;
export const injuryPrev = injuryReportPrev;
export const injuryCurr = injuryReportCurr;
export const injuryDiffLatest = injuryDiff;
export const playerLogs = playerLogsData;
export const rotationShares = rotationSharesData;
export const kalshiMeta = kalshiMarketsData.metadata;
export const kalshiTopics = kalshiMarketsData.topics as KalshiTopic[];
export const modelOutputs = modelOutputsData;
export const projections = modelOutputsData.surfaces.projection as ProjectionRow[];
export const gatedBets = modelOutputsData.surfaces.bet as GatedBetRow[];
export const luckTable = modelOutputsData.luck_table as LuckRow[];
export const ledgerRoots = ledgerRootsData;
export const leaderboard = leaderboardData;
export const reviewItems = reviewItemsData;
export const openQuestions = openQuestionsData;
export const suggestionsDataDoc = suggestionsData;
export const toolsStatus = toolsStatusData;
export const runtimeStatus = runtimeStatusData;

export const ledgerEntries: LedgerEntry[] = ledgerRaw
  .split('\n')
  .map((line) => line.trim())
  .filter(Boolean)
  .map((line) => JSON.parse(line) as LedgerEntry);
