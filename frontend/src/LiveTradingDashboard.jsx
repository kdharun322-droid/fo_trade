import React, { useEffect, useRef, useState } from 'react';
import axios from 'axios';

const API = 'http://localhost:5001/api';

const rupees = (value) => {
  const number = Number(value || 0);
  const sign = number < 0 ? '-' : '';
  return `${sign}₹${Math.abs(number).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};
const whole = (value) => Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });

export default function LiveTradingDashboard() {
  const [universe, setUniverse] = useState({ indices: ['NIFTY'], stocks: [] });
  const [underlying, setUnderlying] = useState('NIFTY');
  const [chain, setChain] = useState(null);
  const [strike, setStrike] = useState('');
  const [optionType, setOptionType] = useState('CE');
  const [lots, setLots] = useState(1);
  const [side, setSide] = useState('BUY');
  const [orderType, setOrderType] = useState('MARKET');
  const [limitPrice, setLimitPrice] = useState('');
  const [product, setProduct] = useState('MIS');
  const [confirming, setConfirming] = useState(false);

  const [track, setTrack] = useState(false);
  const [stopPremium, setStopPremium] = useState('');
  const [targetPremium, setTargetPremium] = useState('');

  const [connected, setConnected] = useState(false);
  const [available, setAvailable] = useState(null);
  const [margin, setMargin] = useState(null);
  const [marginBusy, setMarginBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [orders, setOrders] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const marginTimer = useRef(null);

  useEffect(() => {
    axios.get(`${API}/health`).then((r) => setConnected(Boolean(r.data.broker_connected))).catch(() => setConnected(false));
    axios.get(`${API}/options/universe`).then((r) => setUniverse(r.data)).catch(() => {});
  }, []);

  const readFunds = () => axios.get(`${API}/portfolio`)
    .then((r) => setAvailable(Number(r.data.funds?.equity?.net ?? 0)))
    .catch(() => setAvailable(null));

  useEffect(() => { readFunds(); }, []);

  useEffect(() => {
    setChain(null);
    axios.get(`${API}/options/chain`, { params: { underlying, depth: 7 } })
      .then((response) => {
        setChain(response.data);
        setStrike(String(response.data.atm_strike));
      })
      .catch((requestError) => setError(requestError.response?.data?.error || 'Could not load the chain.'));
  }, [underlying]);

  const row = chain?.rows?.find((item) => String(item.strike) === String(strike));
  const leg = row ? (optionType === 'CE' ? row.call : row.put) : null;
  const lotSize = chain?.lot_size || 1;
  const quantity = lotSize * Number(lots || 0);
  const tradingsymbol = leg?.tradingsymbol;
  const exchange = chain?.underlying === 'SENSEX' || chain?.underlying === 'BANKEX' ? 'BFO' : 'NFO';
  const premium = Number(orderType === 'LIMIT' ? limitPrice : leg?.premium || 0);
  const estimated = premium * quantity;
  const shorting = side === 'SELL';

  // Ask the exchange what this order blocks, rather than guessing from the premium.
  // Debounced, because every keystroke in the lots box would otherwise be a call.
  useEffect(() => {
    setMargin(null);
    if (!connected || !tradingsymbol || !quantity) return undefined;
    window.clearTimeout(marginTimer.current);
    marginTimer.current = window.setTimeout(() => {
      setMarginBusy(true);
      axios.post(`${API}/order-margin`, {
        tradingsymbol, exchange, transaction_type: side, quantity, product, order_type: orderType,
        ...(orderType === 'LIMIT' ? { price: Number(limitPrice) } : {}),
      })
        .then((response) => setMargin(response.data.margin))
        .catch(() => setMargin(null))
        .finally(() => setMarginBusy(false));
    }, 400);
    return () => window.clearTimeout(marginTimer.current);
  }, [connected, tradingsymbol, exchange, side, quantity, product, orderType, limitPrice]);

  const shortOfFunds = margin && available !== null && margin.total > available;
  const trackable = side === 'BUY' && stopPremium && targetPremium;

  const submit = async () => {
    setBusy(true);
    setError('');
    try {
      const response = await axios.post(`${API}/place-order`, {
        tradingsymbol,
        exchange,
        transaction_type: side,
        quantity,
        order_type: orderType,
        product,
        entry_premium: leg?.premium,
        ...(orderType === 'LIMIT' ? { price: Number(limitPrice) } : {}),
        ...(track && trackable ? {
          underlying: chain?.underlying,
          strike: Number(strike),
          option_type: optionType,
          expiry: chain?.expiry,
          lot_size: lotSize,
          lots: Number(lots),
          stop_premium: Number(stopPremium),
          target_premium: Number(targetPremium),
        } : {}),
      });
      setResult(response.data);
      setOrders((current) => [{ ...response.data, at: new Date().toLocaleTimeString('en-IN') }, ...current]);
      setConfirming(false);
      readFunds();
    } catch (requestError) {
      const body = requestError.response?.data;
      setError(body?.error || 'The broker rejected this order.');
      setConfirming(false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="market-dashboard">
      <div className="market-intro">
        <div>
          <div className="eyebrow">LIVE ORDERS <span className="session-tag live-tag">REAL MONEY</span></div>
          <h1>Send it to the exchange<span className="period-mark">.</span></h1>
          <p>Orders here reach Zerodha and fill against the live book. Nothing is reversible once sent.</p>
        </div>
        {available !== null && (
          <div className="fund-tile">
            <span className="small-label">AVAILABLE</span>
            <b>{rupees(available)}</b>
          </div>
        )}
      </div>

      {error && <div role="alert" className="error-note">{error}</div>}

      {!connected && (
        <div className="live-gate">
          No live Kite session, so this desk cannot route anything. In <code>backend/</code> run
          {' '}<code>./fo auth refresh</code> and sign in. The token lasts one trading day.
        </div>
      )}

      <section className="market-card ticket-card live-ticket">
        <div className="section-heading">
          <div><div className="eyebrow">ORDER TICKET</div><h2>Live option order</h2></div>
          <span className="chain-meta">{chain ? `spot ${whole(chain.spot)} · lot ${lotSize} · ${chain.expiry}` : 'loading chain…'}</span>
        </div>

        <div className="ticket-grid">
          <label>
            <span className="small-label">UNDERLYING</span>
            <select value={underlying} onChange={(event) => setUnderlying(event.target.value)}>
              <optgroup label="Indices">{(universe.indices || []).map((i) => <option key={i}>{i}</option>)}</optgroup>
              <optgroup label="F&O stocks">{(universe.stocks || []).map((i) => <option key={i}>{i}</option>)}</optgroup>
            </select>
          </label>

          <label>
            <span className="small-label">STRIKE</span>
            <select value={strike} onChange={(event) => setStrike(event.target.value)}>
              {(chain?.rows || []).map((item) => (
                <option key={item.strike} value={item.strike}>
                  {whole(item.strike)}{item.strike === chain?.atm_strike ? ' (ATM)' : ''}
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
            <span className="small-label">SIDE</span>
            <div className="range-switch leg-switch">
              <button className={side === 'BUY' ? 'range-active' : ''} onClick={() => setSide('BUY')}>BUY</button>
              <button className={side === 'SELL' ? 'range-active' : ''} onClick={() => setSide('SELL')}>SELL</button>
            </div>
          </label>

          <label>
            <span className="small-label">LOTS</span>
            <input type="number" min="1" step="any" value={lots} onChange={(event) => setLots(event.target.value)} />
          </label>

          <label>
            <span className="small-label">ORDER TYPE</span>
            <div className="range-switch leg-switch">
              <button className={orderType === 'MARKET' ? 'range-active' : ''} onClick={() => setOrderType('MARKET')}>MKT</button>
              <button className={orderType === 'LIMIT' ? 'range-active' : ''} onClick={() => setOrderType('LIMIT')}>LMT</button>
            </div>
          </label>

          {orderType === 'LIMIT' && (
            <label>
              <span className="small-label">LIMIT PRICE</span>
              <input type="number" step="any" value={limitPrice} onChange={(event) => setLimitPrice(event.target.value)} />
            </label>
          )}

          <label>
            <span className="small-label">PRODUCT</span>
            <div className="range-switch leg-switch">
              <button className={product === 'MIS' ? 'range-active' : ''} onClick={() => setProduct('MIS')}>MIS</button>
              <button className={product === 'NRML' ? 'range-active' : ''} onClick={() => setProduct('NRML')}>NRML</button>
            </div>
          </label>
        </div>

        <div className="ticket-summary">
          <span>CONTRACT <b>{tradingsymbol || `${underlying} ${whole(strike)} ${optionType}`}</b></span>
          <span>QTY <b>{quantity}</b> ({lots} × {lotSize})</span>
          <span>LAST <b>{leg ? rupees(leg.premium) : '—'}</b></span>
          <span>EST. VALUE <b>{rupees(estimated)}</b></span>
        </div>

        {(margin || marginBusy) && (
          <div className={shortOfFunds ? 'margin-line margin-short' : 'margin-line'}>
            {marginBusy && !margin ? <span>CHECKING MARGIN WITH ZERODHA…</span> : (
              <>
                <span>MARGIN NEEDED <b>{rupees(margin.total)}</b></span>
                {margin.span > 0 && <span>SPAN <b>{rupees(margin.span)}</b></span>}
                {margin.exposure > 0 && <span>EXPOSURE <b>{rupees(margin.exposure)}</b></span>}
                {margin.option_premium > 0 && <span>PREMIUM <b>{rupees(margin.option_premium)}</b></span>}
                {available !== null && <span>AVAILABLE <b>{rupees(available)}</b></span>}
              </>
            )}
          </div>
        )}

        {shortOfFunds && (
          <p className="short-warning">
            This order needs {rupees(margin.total)} and the account has {rupees(available)} free.
            Zerodha will reject it for want of funds.
          </p>
        )}

        {shorting && (
          <p className="short-warning">
            Selling an option carries unbounded loss, so the daily cap cannot size this trade and
            will not be applied to it. Only a blown cap stops a short.
          </p>
        )}

        {side === 'BUY' && (
          <>
            <label className="track-toggle">
              <input type="checkbox" checked={track} onChange={(event) => setTrack(event.target.checked)} />
              Watch this leg in the position monitor, with a stop and a target
            </label>
            {track && (
              <div className="ticket-grid">
                <label>
                  <span className="small-label">STOP PREMIUM</span>
                  <input type="number" step="any" value={stopPremium}
                         onChange={(event) => setStopPremium(event.target.value)} />
                </label>
                <label>
                  <span className="small-label">TARGET PREMIUM</span>
                  <input type="number" step="any" value={targetPremium}
                         onChange={(event) => setTargetPremium(event.target.value)} />
                </label>
              </div>
            )}
            {track && !trackable && (
              <p className="chain-footnote">
                Both a stop and a target are needed before the monitor will take this leg. Without
                them the order still goes through, untracked.
              </p>
            )}
          </>
        )}

        {!tradingsymbol && connected && (
          <p className="chain-footnote">
            The exact exchange tradingsymbol for this strike is not in the chain yet. It appears once the
            live instrument master loads.
          </p>
        )}

        {!confirming ? (
          <button
            className="live-button"
            disabled={!connected || !tradingsymbol || !quantity}
            onClick={() => { setResult(null); setConfirming(true); }}
          >
            Review {side} order
          </button>
        ) : (
          <div className="live-confirm">
            <p>
              Send <b>{side} {quantity}</b> of <b>{tradingsymbol}</b> as a <b>{orderType}</b> {product} order
              {orderType === 'LIMIT' ? <> at <b>{rupees(limitPrice)}</b></> : null}
              {margin ? <>, blocking <b>{rupees(margin.total)}</b> of margin</> : null}
              {track && trackable ? <>, watched from <b>{rupees(stopPremium)}</b> to <b>{rupees(targetPremium)}</b></> : null}
              ? This goes to the exchange immediately.
            </p>
            <div className="live-confirm-actions">
              <button className="live-button" onClick={submit} disabled={busy}>{busy ? 'Sending…' : 'Confirm and send'}</button>
              <button className="refresh-button" onClick={() => setConfirming(false)}>Cancel</button>
            </div>
          </div>
        )}

        {result && (
          <div className={`order-result ${result.done ? 'result-done' : result.dead ? 'result-dead' : ''}`}>
            <b>{result.status}</b> · order {result.order_id}
            {result.done && result.average_price ? <> · filled {result.filled_quantity} at {rupees(result.average_price)}</> : null}
            {result.message ? <><br />{result.message}</> : null}
            {result.tracked ? <><br />Handed to the position monitor as {result.tracked.id}.</> : null}
            {result.note ? <><br />{result.note}</> : null}
            {result.reduces_position ? <><br />This reduced an existing position, so the daily cap was not applied.</> : null}
          </div>
        )}
      </section>

      {orders.length > 0 && (
        <section className="market-card chain-card">
          <div className="section-heading">
            <div><div className="eyebrow">SENT FROM HERE</div><h2>This session</h2></div>
            <span className="watch-count">{orders.length}</span>
          </div>
          <div className="chain-scroll">
            <table className="chain-table book-table">
              <thead>
                <tr className="chain-subhead">
                  <th>Time</th><th>Order ID</th><th>Contract</th><th>Side</th><th>Qty</th><th>Average</th><th>Status</th>
                </tr>
              </thead>
              <tbody>
                {orders.map((order) => (
                  <tr key={order.order_id}>
                    <td className="chain-dim">{order.at}</td>
                    <td className="chain-dim">{order.order_id}</td>
                    <td className="book-contract">{order.tradingsymbol}</td>
                    <td className={order.transaction_type === 'BUY' ? 'positive' : 'negative'}>{order.transaction_type}</td>
                    <td>{order.quantity}</td>
                    <td>{order.average_price ? rupees(order.average_price) : '—'}</td>
                    <td title={order.message}>
                      <span className={`signal-pill ${order.done ? 'buy' : order.dead ? 'sell' : 'hold'}`}>{order.status}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="chain-footnote">The full book, including orders placed in Kite itself, is on the Portfolio tab.</p>
        </section>
      )}
    </main>
  );
}
