import React, { useCallback, useEffect, useState } from 'react';
import axios from 'axios';

const API = 'http://localhost:5001/api';

const rupees = (value) => `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const whole = (value) => Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });
const contractName = (order) => order.symbol;

export default function PaperTradingDashboard() {
  const [universe, setUniverse] = useState({ indices: ['NIFTY'], stocks: [] });
  const [underlying, setUnderlying] = useState('NIFTY');
  const [spec, setSpec] = useState(null);
  const [chain, setChain] = useState(null);
  const [expiry, setExpiry] = useState('');
  const [strike, setStrike] = useState('');
  const [optionType, setOptionType] = useState('CE');
  const [premium, setPremium] = useState('');
  const [lots, setLots] = useState(1);
  const [side, setSide] = useState('BUY');

  const [orders, setOrders] = useState([]);
  const [portfolio, setPortfolio] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');

  const lotSize = spec?.lot_size || chain?.lot_size || 1;
  const quantity = lotSize * Number(lots || 0);
  const outlay = Number(premium || 0) * quantity;

  useEffect(() => {
    axios.get(`${API}/options/universe`).then((r) => setUniverse(r.data)).catch(() => {});
  }, []);

  useEffect(() => {
    setChain(null);
    axios.get(`${API}/options/chain`, { params: { underlying, depth: 7 } })
      .then((response) => {
        setChain(response.data);
        setSpec({ lot_size: response.data.lot_size });
        setExpiry(response.data.expiry || '');
        setStrike(String(response.data.atm_strike));
        const atmRow = response.data.rows.find((row) => row.strike === response.data.atm_strike);
        if (atmRow) setPremium(String(atmRow.call.premium));
        setError('');
      })
      .catch((requestError) => setError(requestError.response?.data?.error || 'Could not load the chain.'));
  }, [underlying]);

  // Keep the premium box in step with whichever leg is selected.
  useEffect(() => {
    if (!chain || !strike) return;
    const row = chain.rows.find((item) => String(item.strike) === String(strike));
    if (row) setPremium(String(optionType === 'CE' ? row.call.premium : row.put.premium));
  }, [chain, strike, optionType]);

  const refreshPortfolio = useCallback(async () => {
    try {
      const response = await axios.get(`${API}/paper-trading/portfolio`);
      setPortfolio(response.data.portfolio);
    } catch {
      setPortfolio(null);
    }
  }, []);

  useEffect(() => { refreshPortfolio(); }, [refreshPortfolio]);

  const placeOrder = async () => {
    setBusy(true);
    setError('');
    setStatus('');
    const label = `${underlying} ${whole(strike)} ${optionType}`;
    try {
      const response = await axios.post(`${API}/paper-trading/place-order`, {
        symbol: label, quantity, price: Number(premium), order_type: side,
      });
      setOrders((current) => [{ ...response.data, lots, lotSize, expiry, optionType }, ...current]);
      setStatus(`${side} ${lots} lot${lots > 1 ? 's' : ''} of ${label} queued at ${rupees(premium)}.`);
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not place the paper order.');
    } finally {
      setBusy(false);
    }
  };

  const executeOrder = async (order) => {
    setError('');
    try {
      await axios.post(`${API}/paper-trading/execute-order`, {
        order_id: order.order_id, executed_price: order.price,
      });
      setOrders((current) => current.map((item) => (
        item.order_id === order.order_id ? { ...item, status: 'EXECUTED' } : item
      )));
      setStatus(`${order.order_id} filled at ${rupees(order.price)}.`);
      refreshPortfolio();
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'That order could not be filled.');
    }
  };

  const strikes = chain?.rows?.map((row) => row.strike) || [];

  return (
    <main className="market-dashboard">
      <div className="market-intro">
        <div>
          <div className="eyebrow">PAPER BOOK <span className="session-tag">NO REAL MONEY</span></div>
          <h1>Practise the leg<span className="period-mark">.</span></h1>
          <p>Same contracts, same lot sizes, same premium. Only the money is imaginary.</p>
        </div>
        <button className="refresh-button" onClick={refreshPortfolio}><span>↻</span> Refresh book</button>
      </div>

      {error && <div role="alert" className="error-note">{error}</div>}
      {status && <div className="paper-status">{status}</div>}

      <section className="market-card ticket-card">
        <div className="section-heading">
          <div><div className="eyebrow">ORDER TICKET</div><h2>Build a position</h2></div>
          <span className="chain-meta">{chain ? `spot ${whole(chain.spot)} · lot ${lotSize}` : 'loading chain…'}</span>
        </div>

        <div className="ticket-grid">
          <label>
            <span className="small-label">UNDERLYING</span>
            <select value={underlying} onChange={(event) => setUnderlying(event.target.value)}>
              <optgroup label="Indices">
                {(universe.indices || []).map((item) => <option key={item}>{item}</option>)}
              </optgroup>
              <optgroup label="F&O stocks">
                {(universe.stocks || []).map((item) => <option key={item}>{item}</option>)}
              </optgroup>
            </select>
          </label>

          <label>
            <span className="small-label">EXPIRY</span>
            <select value={expiry} onChange={(event) => setExpiry(event.target.value)}>
              {(chain?.expiries || []).map((item) => <option key={item}>{item}</option>)}
            </select>
          </label>

          <label>
            <span className="small-label">STRIKE</span>
            <select value={strike} onChange={(event) => setStrike(event.target.value)}>
              {strikes.map((item) => (
                <option key={item} value={item}>
                  {whole(item)}{item === chain?.atm_strike ? ' (ATM)' : ''}
                </option>
              ))}
            </select>
          </label>

          <label>
            <span className="small-label">LEG</span>
            <div className="range-switch leg-switch">
              <button className={optionType === 'CE' ? 'range-active' : ''} onClick={() => setOptionType('CE')}>CALL</button>
              <button className={optionType === 'PE' ? 'range-active' : ''} onClick={() => setOptionType('PE')}>PUT</button>
            </div>
          </label>

          <label>
            <span className="small-label">PREMIUM</span>
            <input type="number" step="0.05" value={premium} onChange={(event) => setPremium(event.target.value)} />
          </label>

          <label>
            <span className="small-label">LOTS</span>
            <input type="number" min="1" value={lots} onChange={(event) => setLots(event.target.value)} />
          </label>

          <label>
            <span className="small-label">SIDE</span>
            <div className="range-switch leg-switch">
              <button className={side === 'BUY' ? 'range-active' : ''} onClick={() => setSide('BUY')}>BUY</button>
              <button className={side === 'SELL' ? 'range-active' : ''} onClick={() => setSide('SELL')}>SELL</button>
            </div>
          </label>

          <div className="ticket-submit">
            <button className="ticket-button" onClick={placeOrder} disabled={busy || !strike || !premium}>
              {busy ? 'Placing…' : `${side} ${underlying} ${whole(strike)} ${optionType}`}
            </button>
          </div>
        </div>

        <div className="ticket-summary">
          <span>QTY <b>{quantity}</b> ({lots} × {lotSize})</span>
          <span>OUTLAY <b>{rupees(outlay)}</b></span>
          <span>CONTRACT <b>{underlying} {whole(strike)} {optionType}</b></span>
          <span>EXPIRY <b>{expiry || '—'}</b></span>
        </div>
      </section>

      {orders.length > 0 && (
        <section className="market-card chain-card">
          <div className="section-heading">
            <div><div className="eyebrow">ORDER BOOK</div><h2>Paper orders</h2></div>
            <span className="watch-count">{orders.length}</span>
          </div>
          <div className="chain-scroll">
            <table className="chain-table book-table">
              <thead>
                <tr className="chain-subhead">
                  <th>Order</th><th>Contract</th><th>Side</th><th>Lots</th><th>Qty</th>
                  <th>Premium</th><th>Outlay</th><th>Status</th><th />
                </tr>
              </thead>
              <tbody>
                {orders.map((order) => (
                  <tr key={order.order_id}>
                    <td className="chain-dim">{order.order_id}</td>
                    <td className="book-contract">{contractName(order)}</td>
                    <td className={order.type === 'BUY' ? 'positive' : 'negative'}>{order.type}</td>
                    <td>{order.lots}</td>
                    <td>{order.quantity}</td>
                    <td>{rupees(order.price)}</td>
                    <td>{rupees(order.price * order.quantity)}</td>
                    <td>
                      <span className={`signal-pill ${order.status === 'EXECUTED' ? 'buy' : 'hold'}`}>{order.status}</span>
                    </td>
                    <td>
                      {order.status === 'PENDING' && (
                        <button className="mini-button" onClick={() => executeOrder(order)}>Fill</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {portfolio && (
        <section className="market-card chain-card">
          <div className="section-heading">
            <div><div className="eyebrow">POSITION SUMMARY</div><h2>Paper book</h2></div>
          </div>
          <div className="book-stats">
            <div><span className="small-label">STARTING CAPITAL</span><strong>{rupees(portfolio.initial_capital)}</strong></div>
            <div><span className="small-label">CASH</span><strong>{rupees(portfolio.cash_balance)}</strong></div>
            <div><span className="small-label">BOOK VALUE</span><strong>{rupees(portfolio.portfolio_value)}</strong></div>
            <div>
              <span className="small-label">P&L</span>
              <strong className={portfolio.total_pnl >= 0 ? 'positive' : 'negative'}>{rupees(portfolio.total_pnl)}</strong>
              <small className={portfolio.total_pnl >= 0 ? 'positive' : 'negative'}>{portfolio.total_pnl_percent}%</small>
            </div>
            <div><span className="small-label">FILLS</span><strong>{portfolio.total_trades}</strong></div>
          </div>
        </section>
      )}
    </main>
  );
}
