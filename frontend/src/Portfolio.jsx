import React, { useCallback, useEffect, useState } from 'react';
import axios from 'axios';

const API = 'http://localhost:5001/api';

const rupees = (value) => {
  const number = Number(value || 0);
  const sign = number < 0 ? '-' : '';
  return `${sign}₹${Math.abs(number).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};
const signed = (value) => (Number(value || 0) > 0 ? `+${rupees(value)}` : rupees(value));
const tone = (value) => (Number(value || 0) > 0 ? 'positive' : Number(value || 0) < 0 ? 'negative' : 'chain-dim');

function Money({ label, value, hint, emphasise }) {
  return (
    <div className={emphasise ? 'fund-tile fund-lead' : 'fund-tile'}>
      <span className="small-label">{label}</span>
      <b className={emphasise ? tone(value) : ''}>{emphasise ? signed(value) : rupees(value)}</b>
      {hint && <span className="fund-hint">{hint}</span>}
    </div>
  );
}

function RowTicket({ row, intent, onDone, onCancel }) {
  // "exit" reduces the position, "add" pushes it further the same way. The side
  // is never chosen here: it follows from which way the position already points,
  // so neither button can be the one that accidentally doubles a losing leg.
  const long = row.quantity > 0;
  const closing = intent === 'exit';
  const side = closing ? (long ? 'SELL' : 'BUY') : (long ? 'BUY' : 'SELL');
  const held = Math.abs(row.quantity);
  const lot = row.lot_size || 0;

  const [quantity, setQuantity] = useState(closing ? held : lot || held);
  const [orderType, setOrderType] = useState('MARKET');
  const [limitPrice, setLimitPrice] = useState(String(row.last_price || ''));
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const asked = Number(quantity || 0);
  const lots = lot ? asked / lot : null;
  const tooMuch = closing && asked > held;
  const ragged = Boolean(lot && asked % lot !== 0);
  const ready = asked > 0 && !tooMuch && (orderType === 'MARKET' || Number(limitPrice) > 0);

  const send = async () => {
    setBusy(true);
    setError('');
    try {
      const payload = closing
        ? { tradingsymbol: row.tradingsymbol, quantity: asked, order_type: orderType,
            ...(orderType === 'LIMIT' ? { price: Number(limitPrice) } : {}) }
        : { tradingsymbol: row.tradingsymbol, exchange: row.exchange, transaction_type: side,
            quantity: asked, product: row.product, order_type: orderType,
            entry_premium: row.last_price,
            ...(orderType === 'LIMIT' ? { price: Number(limitPrice) } : {}) };
      const url = closing ? `${API}/portfolio/square-off` : `${API}/place-order`;
      const response = await axios.post(url, payload);
      onDone(response.data);
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'The broker rejected this order.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <tr className="row-ticket">
      <td colSpan={8}>
        <div className="row-ticket-body">
          <div className="row-ticket-head">
            <b>{closing ? 'Close' : 'Add to'} {row.tradingsymbol}</b>
            <span className="chain-dim">
              holding {long ? 'long' : 'short'} {held}{lot ? ` · lot ${lot}` : ''} · {row.product}
            </span>
          </div>

          <div className="row-ticket-grid">
            <label>
              <span className="small-label">QUANTITY</span>
              <input type="number" min="1" step="any" value={quantity}
                     onChange={(event) => setQuantity(event.target.value)} />
            </label>
            <label>
              <span className="small-label">ORDER TYPE</span>
              <div className="range-switch leg-switch">
                <button className={orderType === 'MARKET' ? 'range-active' : ''}
                        onClick={() => setOrderType('MARKET')}>MKT</button>
                <button className={orderType === 'LIMIT' ? 'range-active' : ''}
                        onClick={() => setOrderType('LIMIT')}>LMT</button>
              </div>
            </label>
            {orderType === 'LIMIT' && (
              <label>
                <span className="small-label">LIMIT PRICE</span>
                <input type="number" step="any" value={limitPrice}
                       onChange={(event) => setLimitPrice(event.target.value)} />
              </label>
            )}
            {closing && lot > 0 && (
              <div className="quick-quantities">
                <span className="small-label">QUICK</span>
                <div className="range-switch leg-switch">
                  <button onClick={() => setQuantity(held)}>ALL</button>
                  <button onClick={() => setQuantity(Math.max(lot, Math.floor(held / 2 / lot) * lot))}>HALF</button>
                  <button onClick={() => setQuantity(lot)}>1 LOT</button>
                </div>
              </div>
            )}
          </div>

          {tooMuch && (
            <p className="short-warning">Only {held} is held, so {asked} cannot be closed.</p>
          )}
          {!tooMuch && ragged && (
            <p className="short-warning">
              {asked} is not a whole number of {lot}-lots. The exchange will reject it.
            </p>
          )}
          {error && <p className="short-warning">{error}</p>}

          {!confirming ? (
            <div className="row-ticket-actions">
              <button className="live-button" disabled={!ready} onClick={() => setConfirming(true)}>
                Review {side} {asked || 0}
              </button>
              <button className="refresh-button" onClick={onCancel}>Cancel</button>
            </div>
          ) : (
            <div className="live-confirm">
              <p>
                Send <b>{side} {asked}</b>{lots ? ` (${lots} lot${lots === 1 ? '' : 's'})` : ''} of{' '}
                <b>{row.tradingsymbol}</b> as a <b>{orderType}</b> {row.product} order
                {orderType === 'LIMIT' ? <> at <b>{rupees(limitPrice)}</b></> : null}?
                {closing && asked === held ? ' This closes the position in full.' : ''}
                {!closing ? ' This increases your exposure.' : ''} It goes to the exchange immediately.
              </p>
              <div className="live-confirm-actions">
                <button className="live-button" onClick={send} disabled={busy}>
                  {busy ? 'Sending…' : 'Confirm and send'}
                </button>
                <button className="refresh-button" onClick={() => setConfirming(false)}>Back</button>
              </div>
            </div>
          )}
        </div>
      </td>
    </tr>
  );
}

function OpenPositions({ rows, onOrder }) {
  const [ticket, setTicket] = useState(null);

  if (!rows.length) {
    return <p className="chain-footnote">Nothing open. Every leg today has been closed out.</p>;
  }
  const key = (row) => `${row.tradingsymbol}-${row.product}`;
  return (
    <div className="chain-scroll">
      <table className="chain-table book-table">
        <thead>
          <tr className="chain-subhead">
            <th>Contract</th><th>Product</th><th>Side</th><th>Qty</th>
            <th>Average</th><th>Last</th><th>P&amp;L</th><th>Act</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <React.Fragment key={key(row)}>
              <tr>
                <td className="book-contract">{row.tradingsymbol}</td>
                <td className="chain-dim">{row.product}</td>
                <td className={row.side === 'LONG' ? 'positive' : 'negative'}>{row.side}</td>
                <td>{Math.abs(row.quantity)}</td>
                <td>{rupees(row.average_price)}</td>
                <td>{rupees(row.last_price)}</td>
                <td className={tone(row.pnl)}>{signed(row.pnl)}</td>
                <td className="row-actions">
                  <button
                    className="row-action row-exit"
                    onClick={() => setTicket(ticket?.key === key(row) && ticket.intent === 'exit'
                      ? null : { key: key(row), intent: 'exit' })}
                  >
                    EXIT
                  </button>
                  <button
                    className="row-action"
                    onClick={() => setTicket(ticket?.key === key(row) && ticket.intent === 'add'
                      ? null : { key: key(row), intent: 'add' })}
                  >
                    ADD
                  </button>
                </td>
              </tr>
              {ticket?.key === key(row) && (
                <RowTicket
                  row={row}
                  intent={ticket.intent}
                  onCancel={() => setTicket(null)}
                  onDone={(order) => { setTicket(null); onOrder(order); }}
                />
              )}
            </React.Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SquareOffAll({ rows, totals, onDone }) {
  const [armed, setArmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  if (!rows.length) return null;

  const fire = async () => {
    setBusy(true);
    setError('');
    try {
      const response = await axios.post(`${API}/portfolio/square-off-all`, {});
      setArmed(false);
      onDone(response.data);
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not close the book.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="square-all">
      {error && <p className="short-warning">{error}</p>}
      {!armed ? (
        <button className="refresh-button" onClick={() => setArmed(true)}>
          <span>⨯</span> Square off everything
        </button>
      ) : (
        <div className="kill-confirm">
          <p>
            Close all <b>{rows.length}</b> open position{rows.length === 1 ? '' : 's'} at market,
            booking <b className={tone(totals?.open_pnl)}>{signed(totals?.open_pnl)}</b>?
            Every leg goes to the exchange immediately.
          </p>
          <div className="live-confirm-actions">
            <button className="live-button" onClick={fire} disabled={busy}>
              {busy ? 'Closing…' : 'CLOSE EVERYTHING'}
            </button>
            <button className="refresh-button" onClick={() => setArmed(false)}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  );
}

function ClosedToday({ rows }) {
  if (!rows.length) return <p className="chain-footnote">No round trips closed today.</p>;
  return (
    <div className="chain-scroll">
      <table className="chain-table book-table">
        <thead>
          <tr className="chain-subhead">
            <th>Contract</th><th>Product</th><th>Bought</th><th>Sold</th><th>Realised</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={`${row.tradingsymbol}-${row.product}`}>
              <td className="book-contract">{row.tradingsymbol}</td>
              <td className="chain-dim">{row.product}</td>
              <td>{rupees(row.buy_value)}</td>
              <td>{rupees(row.sell_value)}</td>
              <td className={tone(row.realised)}>{signed(row.realised)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function OrderBook({ rows, onlyOurs, setOnlyOurs }) {
  const shown = onlyOurs ? rows.filter((row) => row.ours) : rows;
  return (
    <>
      <div className="range-switch order-filter">
        <button className={onlyOurs ? '' : 'range-active'} onClick={() => setOnlyOurs(false)}>
          EVERYTHING ({rows.length})
        </button>
        <button className={onlyOurs ? 'range-active' : ''} onClick={() => setOnlyOurs(true)}>
          FROM THIS DESK ({rows.filter((row) => row.ours).length})
        </button>
      </div>
      {!shown.length ? (
        <p className="chain-footnote">
          {onlyOurs ? 'Nothing was sent from this desk today.' : 'No orders today.'}
        </p>
      ) : (
        <div className="chain-scroll">
          <table className="chain-table book-table">
            <thead>
              <tr className="chain-subhead">
                <th>Time</th><th>Contract</th><th>Side</th><th>Type</th>
                <th>Qty</th><th>Filled</th><th>Average</th><th>Status</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => (
                <tr key={row.order_id}>
                  <td className="chain-dim">{row.at}</td>
                  <td className="book-contract">
                    {row.tradingsymbol}
                    {row.ours && <span className="ours-mark" title="Sent from this desk">●</span>}
                  </td>
                  <td className={row.transaction_type === 'BUY' ? 'positive' : 'negative'}>{row.transaction_type}</td>
                  <td className="chain-dim">{row.order_type}</td>
                  <td>{row.quantity}</td>
                  <td>{row.filled_quantity}</td>
                  <td>{row.average_price ? rupees(row.average_price) : '—'}</td>
                  <td title={row.message}>
                    <span className={`signal-pill ${row.done ? 'buy' : row.dead ? 'sell' : 'hold'}`}>
                      {row.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {shown.some((row) => row.dead && row.message) && (
        <div className="reject-notes">
          {shown.filter((row) => row.dead && row.message).map((row) => (
            <p key={row.order_id}><b>{row.at} {row.tradingsymbol}</b> — {row.message}</p>
          ))}
        </div>
      )}
    </>
  );
}

export default function Portfolio() {
  const [account, setAccount] = useState(null);
  const [error, setError] = useState('');
  const [gate, setGate] = useState('');
  const [busy, setBusy] = useState(false);
  const [onlyOurs, setOnlyOurs] = useState(false);
  const [lastOrder, setLastOrder] = useState(null);
  const [sweep, setSweep] = useState(null);

  const load = useCallback(async () => {
    setBusy(true);
    try {
      const response = await axios.get(`${API}/portfolio`);
      setAccount(response.data);
      setError('');
      setGate('');
    } catch (requestError) {
      const body = requestError.response?.data;
      if (requestError.response?.status === 409) setGate(body?.error || 'No live Kite session.');
      else setError(body?.error || 'Could not read the account.');
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    load();
    const timer = window.setInterval(load, 15000);
    return () => window.clearInterval(timer);
  }, [load]);

  const equity = account?.funds?.equity;
  const totals = account?.positions?.totals;

  return (
    <main className="market-dashboard">
      <div className="market-intro">
        <div>
          <div className="eyebrow">
            KITE PORTFOLIO
            {account && <span className="session-tag">AS OF {account.as_of}</span>}
          </div>
          <h1>What the account is holding<span className="period-mark">.</span></h1>
          <p>Read straight from Zerodha, including orders placed anywhere else. Refreshes every 15 seconds.</p>
        </div>
        <button className="refresh-button" onClick={load} disabled={busy}>
          <span>↻</span> {busy ? 'Reading…' : 'Refresh'}
        </button>
      </div>

      {error && <div role="alert" className="error-note">{error}</div>}
      {gate && (
        <div className="live-gate">
          {gate} Until then this screen has nothing to show.
        </div>
      )}

      {account && (
        <>
          <section className="market-card fund-card">
            <div className="section-heading">
              <div><div className="eyebrow">FUNDS</div><h2>Equity segment</h2></div>
              <span className="chain-meta">day P&amp;L {signed(totals?.pnl)}</span>
            </div>
            <div className="fund-grid">
              <Money label="AVAILABLE" value={equity?.net} hint="free to trade with" />
              <Money label="USED" value={equity?.used} hint="blocked as margin" />
              <Money label="CASH" value={equity?.cash} />
              <Money label="OPENING" value={equity?.opening_balance} />
              <Money label="OPEN P&L" value={totals?.open_pnl} emphasise hint={`${totals?.open_legs || 0} leg(s) still on`} />
              <Money label="CLOSED P&L" value={totals?.closed_pnl} emphasise hint="booked today" />
            </div>
            {Number(equity?.net) < Number(equity?.used) * 0.02 && (
              <p className="fund-warning">
                Available margin is {rupees(equity?.net)} against {rupees(equity?.used)} already blocked.
                New orders will be rejected for want of funds before they reach the book.
              </p>
            )}
          </section>

          <section className="market-card chain-card">
            <div className="section-heading">
              <div><div className="eyebrow">OPEN</div><h2>Positions still on</h2></div>
              <span className={`watch-count ${tone(totals?.open_pnl)}`}>{signed(totals?.open_pnl)}</span>
            </div>
            <OpenPositions
              rows={account.positions.open}
              onOrder={(order) => { setSweep(null); setLastOrder(order); load(); }}
            />
            <SquareOffAll
              rows={account.positions.open}
              totals={totals}
              onDone={(report) => { setLastOrder(null); setSweep(report); load(); }}
            />
            {lastOrder && (
              <div className={`order-result ${lastOrder.done ? 'result-done' : lastOrder.dead ? 'result-dead' : ''}`}>
                <b>{lastOrder.status}</b> · {lastOrder.transaction_type} {lastOrder.quantity} of{' '}
                {lastOrder.tradingsymbol} · order {lastOrder.order_id}
                {lastOrder.done && lastOrder.average_price
                  ? <> · filled at {rupees(lastOrder.average_price)}</> : null}
                {lastOrder.message ? <><br />{lastOrder.message}</> : null}
                {lastOrder.partial ? <><br />A partial exit: the rest of the position is still on.</> : null}
                {lastOrder.note ? <><br />{lastOrder.note}</> : null}
              </div>
            )}
            {sweep && (
              <div className={`order-result ${sweep.failed.length ? 'result-dead' : 'result-done'}`}>
                <b>{sweep.summary}</b>
                {sweep.closed.map((order) => (
                  <div key={order.order_id}>
                    {order.status} · {order.transaction_type} {order.quantity} of {order.tradingsymbol}
                    {order.message ? ` — ${order.message}` : ''}
                  </div>
                ))}
                {sweep.failed.map((item) => (
                  <div key={item.tradingsymbol}>{item.tradingsymbol} — {item.error}</div>
                ))}
              </div>
            )}
          </section>

          <section className="market-card chain-card">
            <div className="section-heading">
              <div><div className="eyebrow">CLOSED</div><h2>Round trips today</h2></div>
              <span className={`watch-count ${tone(totals?.closed_pnl)}`}>{signed(totals?.closed_pnl)}</span>
            </div>
            <ClosedToday rows={account.positions.closed} />
          </section>

          {account.holdings.length > 0 && (
            <section className="market-card chain-card">
              <div className="section-heading">
                <div><div className="eyebrow">HOLDINGS</div><h2>Delivery stock</h2></div>
                <span className="watch-count">{account.holdings.length}</span>
              </div>
              <div className="chain-scroll">
                <table className="chain-table book-table">
                  <thead>
                    <tr className="chain-subhead">
                      <th>Symbol</th><th>Qty</th><th>Average</th><th>Last</th><th>Value</th><th>P&amp;L</th>
                    </tr>
                  </thead>
                  <tbody>
                    {account.holdings.map((row) => (
                      <tr key={row.tradingsymbol}>
                        <td className="book-contract">{row.tradingsymbol}</td>
                        <td>{row.quantity}</td>
                        <td>{rupees(row.average_price)}</td>
                        <td>{rupees(row.last_price)}</td>
                        <td>{rupees(row.value)}</td>
                        <td className={tone(row.pnl)}>{signed(row.pnl)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <section className="market-card chain-card">
            <div className="section-heading">
              <div><div className="eyebrow">ORDER BOOK</div><h2>Everything sent today</h2></div>
              <span className="watch-count">{account.orders.length}</span>
            </div>
            <OrderBook rows={account.orders} onlyOurs={onlyOurs} setOnlyOurs={setOnlyOurs} />
          </section>
        </>
      )}
    </main>
  );
}
