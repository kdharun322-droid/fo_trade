import React, { useEffect, useRef, useState } from 'react';
import axios from 'axios';

const API = 'http://localhost:5001/api';

const rupees = (value) => {
  const number = Number(value || 0);
  const sign = number < 0 ? '-' : '';
  return `${sign}₹${Math.abs(number).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};
const whole = (value) => Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });

/**
 * One live order ticket, used by the live desk and by the minute desk.
 *
 * It exists once rather than twice because the two screens had started to want
 * the same thing, and a second copy of an order form is a second place for the
 * margin check, the confirm wording or the exchange mapping to drift.
 *
 * `onUnderlyingChange` is what decides whether the underlying can be picked
 * here or is handed down fixed by the screen around it.
 */
export default function OrderTicket({
  underlying,
  onUnderlyingChange = null,
  universe = { indices: [], stocks: [] },
  connected = false,
  allowTracking = true,
  preset = null,
  heading = 'Live option order',
  eyebrow = 'ORDER TICKET',
  onPlaced = () => {},
}) {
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

  const [available, setAvailable] = useState(null);
  const [margin, setMargin] = useState(null);
  const [marginBusy, setMarginBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const marginTimer = useRef(null);

  const presetApplied = useRef(null);
  const [risk, setRisk] = useState(null);

  const readFunds = () => axios.get(`${API}/portfolio`)
    .then((response) => setAvailable(Number(response.data.funds?.equity?.net ?? 0)))
    .catch(() => setAvailable(null));

  useEffect(() => { readFunds(); }, []);

  useEffect(() => {
    const read = () => axios.get(`${API}/risk/cap`)
      .then((response) => setRisk(response.data)).catch(() => setRisk(null));
    read();
    const timer = window.setInterval(read, 10000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    setChain(null);
    setResult(null);
    setError('');
    // Drop the old leg immediately. A strike belongs to the underlying it came
    // from, and leaving it on screen while the next chain loads shows a
    // contract that does not exist, built from two different instruments.
    setStrike('');
    setMargin(null);
    presetApplied.current = null;
    axios.get(`${API}/options/chain`, { params: { underlying, depth: 7 } })
      .then((response) => {
        setChain(response.data);
        setStrike(String(response.data.atm_strike));
      })
      .catch((requestError) => setError(requestError.response?.data?.error || 'Could not load the chain.'));
  }, [underlying]);

  // A screen can hand the ticket a leg to start from: the scalper's own setup,
  // say, so the desk's suggestion and the order form agree to begin with.
  //
  // Applied once per underlying, and deliberately not on every change. The
  // scalper re-reads the tape every ten seconds and often moves its strike;
  // following that would reach into the form and overwrite a strike the user
  // had chosen by hand, seconds before they sent the order.
  useEffect(() => {
    if (!preset || !chain || presetApplied.current === underlying) return;
    if (preset.strike) setStrike(String(preset.strike));
    if (preset.option_type) setOptionType(preset.option_type);
    presetApplied.current = underlying;
  }, [preset, chain, underlying]);

  const row = chain?.rows?.find((item) => String(item.strike) === String(strike));
  const leg = row ? (optionType === 'CE' ? row.call : row.put) : null;
  const lotSize = chain?.lot_size || 1;
  const quantity = lotSize * Number(lots || 0);
  const tradingsymbol = leg?.tradingsymbol;
  const exchange = chain?.underlying === 'SENSEX' || chain?.underlying === 'BANKEX' ? 'BFO' : 'NFO';
  const premium = Number(orderType === 'LIMIT' ? limitPrice : leg?.premium || 0);
  const estimated = premium * quantity;
  const shorting = side === 'SELL';
  const trackable = allowTracking && side === 'BUY' && stopPremium && targetPremium;

  // Asked of the exchange rather than guessed, and debounced, because every
  // keystroke in the lots box would otherwise be a call.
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
      setConfirming(false);
      readFunds();
      onPlaced(response.data);
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'The broker rejected this order.');
      setConfirming(false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="market-card ticket-card live-ticket">
      <div className="section-heading">
        <div><div className="eyebrow">{eyebrow}</div><h2>{heading}</h2></div>
        <span className="chain-meta">
          {chain ? `spot ${whole(chain.spot)} · lot ${lotSize} · ${chain.expiry}` : 'loading chain…'}
        </span>
      </div>

      {error && <div role="alert" className="error-note">{error}</div>}

      {!connected && (
        <div className="live-gate">
          No live Kite session, so nothing can be routed. In <code>backend/</code> run
          {' '}<code>./fo auth refresh</code> and sign in. The token lasts one trading day.
        </div>
      )}

      <div className="ticket-grid">
        {onUnderlyingChange && (
          <label>
            <span className="small-label">UNDERLYING</span>
            <select value={underlying} onChange={(event) => onUnderlyingChange(event.target.value)}>
              <optgroup label="Indices">
                {(universe.indices || []).map((item) => <option key={item}>{item}</option>)}
              </optgroup>
              <optgroup label="F&O stocks">
                {(universe.stocks || []).map((item) => <option key={item}>{item}</option>)}
              </optgroup>
            </select>
          </label>
        )}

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
            <button className={side === 'BUY' ? 'range-active side-buy' : ''} onClick={() => setSide('BUY')}>BUY</button>
            <button className={side === 'SELL' ? 'range-active side-sell' : ''} onClick={() => setSide('SELL')}>SELL</button>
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
        <span>CONTRACT <b>{chain ? (tradingsymbol || `${underlying} ${whole(strike)} ${optionType}`) : '—'}</b></span>
        <span>QTY <b>{chain ? quantity : '—'}</b>{chain ? ` (${lots} × ${lotSize})` : ''}</span>
        <span>LAST <b>{leg ? rupees(leg.premium) : '—'}</b></span>
        <span>EST. VALUE <b>{chain ? rupees(estimated) : '—'}</b></span>
        {available !== null && <span>FREE <b>{rupees(available)}</b></span>}
      </div>

      {(margin || marginBusy) && (
        <div className={shortOfFunds ? 'margin-line margin-short' : 'margin-line'}>
          {marginBusy && !margin ? <span>CHECKING MARGIN WITH ZERODHA…</span> : (
            <>
              <span>MARGIN NEEDED <b>{rupees(margin.total)}</b></span>
              {margin.span > 0 && <span>SPAN <b>{rupees(margin.span)}</b></span>}
              {margin.exposure > 0 && <span>EXPOSURE <b>{rupees(margin.exposure)}</b></span>}
              {margin.option_premium > 0 && <span>PREMIUM <b>{rupees(margin.option_premium)}</b></span>}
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

      {risk?.enabled && risk.blocked && (
        <p className="short-warning">
          {risk.reason} A new trade will be refused. An order that closes something you already
          hold still goes through, because a cap must not trap you in a position.
        </p>
      )}

      {shorting && (
        <p className="short-warning">
          Selling an option carries unbounded loss, so the daily cap cannot size this trade and
          will not be applied to it. Only a blown cap stops a short.
        </p>
      )}

      {allowTracking && side === 'BUY' && (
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
          The exact exchange tradingsymbol for this strike is not in the chain yet. It appears once
          the live instrument master loads.
        </p>
      )}

      {!confirming ? (
        <button
          className={side === 'BUY' ? 'live-button' : 'live-button live-sell'}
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
            <button className="live-button" onClick={submit} disabled={busy}>
              {busy ? 'Sending…' : 'Confirm and send'}
            </button>
            <button className="refresh-button" onClick={() => setConfirming(false)}>Cancel</button>
          </div>
        </div>
      )}

      {result && (
        <div className={`order-result ${result.done ? 'result-done' : result.dead ? 'result-dead' : ''}`}>
          <b>{result.status}</b> · order {result.order_id}
          {result.done && result.average_price
            ? <> · filled {result.filled_quantity} at {rupees(result.average_price)}</> : null}
          {result.message ? <><br />{result.message}</> : null}
          {result.tracked ? <><br />Handed to the position monitor as {result.tracked.id}.</> : null}
          {result.note ? <><br />{result.note}</> : null}
          {result.reduces_position ? <><br />This reduced an existing position, so the daily cap was not applied.</> : null}
        </div>
      )}
    </section>
  );
}
