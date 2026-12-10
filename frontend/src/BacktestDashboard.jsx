import React, { useState } from 'react';
import axios from 'axios';

const API = 'http://localhost:5001/api';

const rupees = (value) => `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const SEED = [
  { symbol: 'NIFTY 25700 CE', entry_price: 68, exit_price: 102, quantity: 75, type: 'LONG' },
  { symbol: 'NIFTY 25650 PE', entry_price: 55, exit_price: 41, quantity: 75, type: 'LONG' },
  { symbol: 'BANKNIFTY 57400 CE', entry_price: 240, exit_price: 318, quantity: 35, type: 'LONG' },
];

export default function BacktestDashboard() {
  const [trades, setTrades] = useState(SEED);
  const [draft, setDraft] = useState({ symbol: '', entry_price: '', exit_price: '', quantity: '' });
  const [results, setResults] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const update = (field) => (event) => setDraft({ ...draft, [field]: event.target.value });

  const addTrade = () => {
    if (!draft.symbol || !draft.entry_price || !draft.exit_price || !draft.quantity) return;
    setTrades([...trades, {
      symbol: draft.symbol.toUpperCase(),
      entry_price: Number(draft.entry_price),
      exit_price: Number(draft.exit_price),
      quantity: Number(draft.quantity),
      type: 'LONG',
    }]);
    setDraft({ symbol: '', entry_price: '', exit_price: '', quantity: '' });
  };

  const run = async () => {
    setBusy(true);
    setError('');
    try {
      const response = await axios.post(`${API}/backtest`, { trades });
      setResults(response.data.backtest_results);
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'The backtest could not be run.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="market-dashboard">
      <div className="market-intro">
        <div>
          <div className="eyebrow">BACKTEST <span className="session-tag">PREMIUM IN, PREMIUM OUT</span></div>
          <h1>Check the edge<span className="period-mark">.</span></h1>
          <p>Enter the premium you paid and the premium you sold at. The rest is arithmetic.</p>
        </div>
        <button className="refresh-button" onClick={run} disabled={busy || trades.length === 0}>
          <span>▶</span> {busy ? 'Running…' : 'Run backtest'}
        </button>
      </div>

      {error && <div role="alert" className="error-note">{error}</div>}

      <section className="market-card ticket-card">
        <div className="section-heading">
          <div><div className="eyebrow">ADD A LEG</div><h2>Closed trades</h2></div>
          <span className="watch-count">{trades.length} LEGS</span>
        </div>
        <div className="ticket-grid backtest-grid">
          <label>
            <span className="small-label">CONTRACT</span>
            <input placeholder="NIFTY 25700 CE" value={draft.symbol} onChange={update('symbol')} />
          </label>
          <label>
            <span className="small-label">ENTRY PREMIUM</span>
            <input type="number" step="0.05" value={draft.entry_price} onChange={update('entry_price')} />
          </label>
          <label>
            <span className="small-label">EXIT PREMIUM</span>
            <input type="number" step="0.05" value={draft.exit_price} onChange={update('exit_price')} />
          </label>
          <label>
            <span className="small-label">QUANTITY</span>
            <input type="number" value={draft.quantity} onChange={update('quantity')} />
          </label>
          <div className="ticket-submit">
            <button className="ticket-button" onClick={addTrade}>Add leg</button>
          </div>
        </div>
      </section>

      <section className="market-card chain-card">
        <div className="chain-scroll">
          <table className="chain-table book-table">
            <thead>
              <tr className="chain-subhead">
                <th>Contract</th><th>Entry</th><th>Exit</th><th>Qty</th><th>P&L</th><th>Move</th><th />
              </tr>
            </thead>
            <tbody>
              {trades.map((trade, index) => {
                const pnl = (trade.exit_price - trade.entry_price) * trade.quantity;
                const move = ((trade.exit_price / trade.entry_price - 1) * 100).toFixed(1);
                return (
                  <tr key={`${trade.symbol}-${index}`}>
                    <td className="book-contract">{trade.symbol}</td>
                    <td>{rupees(trade.entry_price)}</td>
                    <td>{rupees(trade.exit_price)}</td>
                    <td>{trade.quantity}</td>
                    <td className={pnl >= 0 ? 'positive' : 'negative'}>{rupees(pnl)}</td>
                    <td className={pnl >= 0 ? 'positive' : 'negative'}>{move}%</td>
                    <td>
                      <button className="mini-button" onClick={() => setTrades(trades.filter((_, i) => i !== index))}>
                        Remove
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {results && (
        <section className="market-card chain-card">
          <div className="section-heading">
            <div><div className="eyebrow">RESULT</div><h2>How the book did</h2></div>
          </div>
          <div className="book-stats">
            <div><span className="small-label">LEGS</span><strong>{results.total_trades}</strong></div>
            <div><span className="small-label">WIN RATE</span><strong>{results.win_rate?.toFixed(1)}%</strong></div>
            <div><span className="small-label">PROFIT FACTOR</span><strong>{results.profit_factor}</strong></div>
            <div><span className="small-label">MAX DRAWDOWN</span><strong className="negative">{results.max_drawdown}%</strong></div>
            <div>
              <span className="small-label">NET P&L</span>
              <strong className={results.total_pnl >= 0 ? 'positive' : 'negative'}>{rupees(results.total_pnl)}</strong>
              <small>{results.total_pnl_percent}%</small>
            </div>
          </div>
          <div className="book-stats">
            <div><span className="small-label">AVG WIN</span><strong className="positive">{rupees(results.avg_win)}</strong></div>
            <div><span className="small-label">AVG LOSS</span><strong className="negative">{rupees(results.avg_loss)}</strong></div>
            <div><span className="small-label">BEST</span><strong className="positive">{rupees(results.largest_win)}</strong></div>
            <div><span className="small-label">WORST</span><strong className="negative">{rupees(results.largest_loss)}</strong></div>
            <div><span className="small-label">CLOSING CAPITAL</span><strong>{rupees(results.final_capital)}</strong></div>
          </div>
          <p className="chain-footnote">
            Brokerage, STT and slippage are not deducted. On a scalping book those costs are the difference
            between an edge and a hobby.
          </p>
        </section>
      )}
    </main>
  );
}
