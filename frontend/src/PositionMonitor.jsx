import React, { useCallback, useEffect, useState } from 'react';
import axios from 'axios';

const API = 'http://localhost:5001/api';
const REFRESH_MS = 5000;

const rupees = (value) => `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const whole = (value) => Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });
const clamp = (value) => Math.max(0, Math.min(100, value));

/** Where the premium sits between the stop and the target, with the entry marked. */
function LevelRail({ position }) {
  const span = position.target_premium - position.stop_premium;
  const at = clamp(((position.premium - position.stop_premium) / span) * 100);
  const entry = clamp(((position.entry_premium - position.stop_premium) / span) * 100);
  const winning = position.premium >= position.entry_premium;

  return (
    <div className="rail">
      <div className="rail-track">
        <div className={`rail-fill ${winning ? 'rail-up' : 'rail-down'}`} style={{ width: `${at}%` }} />
        <div className="rail-entry" style={{ left: `${entry}%` }} title={`Entry ${rupees(position.entry_premium)}`} />
        <div className={`rail-now ${winning ? 'rail-up-dot' : 'rail-down-dot'}`} style={{ left: `${at}%` }} />
      </div>
      <div className="rail-ends">
        <span className="negative">STOP {rupees(position.stop_premium)}</span>
        <span className="positive">TARGET {rupees(position.target_premium)}</span>
      </div>
    </div>
  );
}

/** A leg restored from an earlier session cannot still be open, so it is reconciled, not priced. */
function StaleRow({ position, onClose, onDiscard, busy }) {
  const [exitPremium, setExitPremium] = useState('');

  return (
    <article className="position-card tone-warning position-stale">
      <div className="position-head">
        <div>
          <h3>
            {position.underlying} {whole(position.strike)} <em>{position.option_type}</em>
            <small> · {position.lots} lot{position.lots > 1 ? 's' : ''} · entry {rupees(position.entry_premium)}</small>
          </h3>
          <p className="scalp-note">opened {position.opened_at?.replace('T', ' ')} · expiry {position.expiry}</p>
        </div>
      </div>

      <div className="position-verdict verdict-warning">
        <span className="verdict-tag">{position.action}</span>
        <span>{position.note}</span>
      </div>

      <div className="stale-actions">
        <label>
          <span className="small-label">EXIT PREMIUM</span>
          <input
            type="number"
            step="any"
            placeholder="what you got"
            value={exitPremium}
            onChange={(event) => setExitPremium(event.target.value)}
          />
        </label>
        <button
          className="position-close"
          disabled={busy || exitPremium === ''}
          onClick={() => onClose(position, Number(exitPremium))}
        >
          Close and record
        </button>
        <button className="position-close discard-button" disabled={busy} onClick={() => onDiscard(position)}>
          Discard
        </button>
      </div>
    </article>
  );
}

/**
 * The day's loss cap and what is left under it.
 *
 * Open legs are counted at their stop, so the bar shows the worst the day can
 * still turn out — not just what has already gone wrong.
 */
function RiskCap({ risk, onChange, saving }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');

  const spent = risk.used_percent;
  const tone = !risk.enabled ? 'cap-off' : risk.blocked ? 'cap-blown' : spent > 60 ? 'cap-tight' : 'cap-easy';

  return (
    <div className={`risk-cap ${tone}`}>
      <div className="cap-line">
        <span className="small-label">DAY CAP</span>
        {editing ? (
          <form
            className="cap-edit"
            onSubmit={(event) => {
              event.preventDefault();
              onChange({ cap: Number(draft) });
              setEditing(false);
            }}
          >
            <input
              type="number"
              min="1"
              step="any"
              autoFocus
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
            />
            <button type="submit" disabled={saving || !Number(draft)}>Set</button>
            <button type="button" onClick={() => setEditing(false)}>Cancel</button>
          </form>
        ) : (
          <>
            <b>{rupees(risk.cap)}</b>
            <button
              className="cap-link"
              onClick={() => { setDraft(String(risk.cap)); setEditing(true); }}
            >
              change
            </button>
            <button className="cap-link" disabled={saving} onClick={() => onChange({ enabled: !risk.enabled })}>
              {risk.enabled ? 'turn off' : 'turn on'}
            </button>
          </>
        )}
      </div>

      {risk.enabled && (
        <div className="cap-track" title={`${spent}% of the cap used`}>
          <div className="cap-fill" style={{ width: `${spent}%` }} />
        </div>
      )}

      <p className="cap-reason">{risk.reason}</p>
      <p className="cap-source">
        {risk.source === 'broker'
          ? `Measured on your Zerodha account, including anything placed in Kite itself` +
            `${risk.open_legs ? ` · ${risk.open_legs} leg${risk.open_legs === 1 ? '' : 's'} open` : ''}.`
          : 'No Kite session, so this is measured on this desk\'s own book only.'}
        {risk.unbounded_legs > 0 && ' A short option is open, whose loss has no bound the cap can size.'}
      </p>
      <div className="cap-detail">
        <span>DAY P&L <b className={risk.realised >= 0 ? 'positive' : 'negative'}>{rupees(risk.realised)}</b></span>
        <span>BOOKED <b className={risk.booked >= 0 ? 'positive' : 'negative'}>{rupees(risk.booked)}</b></span>
        <span>ON THE BOOK <b>{rupees(risk.committed)}</b></span>
        <span>WORST CASE <b className="negative">{rupees(risk.worst_case)}</b></span>
      </div>
      {risk.carried_legs > 0 && (
        <p className="cap-carried">
          {risk.carried_legs} leg{risk.carried_legs === 1 ? '' : 's'} carried in from an earlier
          day, {rupees(risk.carried_pnl)} since entry. Today&rsquo;s figure starts from
          yesterday&rsquo;s close, so that is not counted again here.
        </p>
      )}
    </div>
  );
}

/**
 * Get out of everything at once.
 *
 * Armed in two steps on purpose: it closes every live leg and cannot be undone.
 * Without a broker session it can only clear the book, and says so plainly —
 * believing you are flat when the position is still live is the expensive mistake.
 */
function KillSwitch({ count, atRisk, broker, onFlatten, running }) {
  const [armed, setArmed] = useState(false);
  const [sendOrders, setSendOrders] = useState(true);

  if (!count) return null;

  if (!armed) {
    return (
      <button className="kill-switch" onClick={() => setArmed(true)} disabled={running}>
        Flatten everything
      </button>
    );
  }

  return (
    <div className="kill-confirm">
      <p>
        <b>Close {count} leg{count > 1 ? 's' : ''} now</b> · {rupees(atRisk)} at risk
      </p>
      {broker ? (
        <label className="kill-option">
          <input
            type="checkbox"
            checked={sendOrders}
            onChange={(event) => setSendOrders(event.target.checked)}
          />
          <span>Send market exit orders to Kite</span>
        </label>
      ) : (
        <p className="kill-warning">
          No Kite session, so this clears the book only. If these legs are live at your
          broker, square them off there yourself.
        </p>
      )}
      <div className="kill-actions">
        <button
          className="kill-switch"
          disabled={running}
          onClick={async () => { await onFlatten(broker && sendOrders); setArmed(false); }}
        >
          {running ? 'Flattening…' : (broker && sendOrders ? 'Sell everything at market' : 'Clear the book')}
        </button>
        <button className="position-close discard-button" disabled={running} onClick={() => setArmed(false)}>
          Cancel
        </button>
      </div>
    </div>
  );
}

/** What the kill switch actually managed to do, kept on screen until dismissed. */
function FlattenReport({ report, onDismiss }) {
  const tone = report.failed.length ? 'error-note' : 'kill-report';
  return (
    <div className={tone} role="status">
      <div>
        <b>
          {report.closed.length
            ? `Closed ${report.closed.length} leg${report.closed.length > 1 ? 's' : ''} for ${rupees(report.realised)}`
            : 'Nothing was closed'}
        </b>
        {report.orders_sent && report.closed.length > 0 && ' · exit orders sent to Kite'}
        {!report.orders_sent && report.closed.length > 0 && ' · book only, no orders were sent'}
      </div>
      {report.closed.some((row) => !row.priced) && (
        <div>Some legs could not be priced and were booked at their entry — correct those in your records.</div>
      )}
      {report.failed.map((row) => (
        <div key={row.id}>{row.id} is still open: {row.error}</div>
      ))}
      {report.skipped.map((row) => (
        <div key={row.id}>{row.id} left for you to reconcile: {row.reason}</div>
      ))}
      <button className="position-close discard-button" onClick={onDismiss}>Dismiss</button>
    </div>
  );
}

function PositionRow({ position, onClose, closing }) {
  if (position.error) {
    return (
      <article className="position-card">
        <div className="position-head">
          <h3>{position.underlying} {whole(position.strike)} {position.option_type}</h3>
        </div>
        <div className="error-note">Could not price this leg: {position.error}</div>
      </article>
    );
  }

  const winning = position.pnl >= 0;
  return (
    <article className={`position-card tone-${position.tone}`}>
      <div className="position-head">
        <div>
          <h3>
            {position.underlying} {whole(position.strike)} <em>{position.option_type}</em>
            <small> · {position.lots} lot{position.lots > 1 ? 's' : ''} · {position.quantity} qty</small>
          </h3>
          <p className="scalp-note">
            entry {rupees(position.entry_premium)} · in trade {position.minutes_in}m · {position.premium_source}
          </p>
        </div>
        <div className="position-pnl">
          <strong className={winning ? 'positive' : 'negative'}>{rupees(position.pnl)}</strong>
          <small className={winning ? 'positive' : 'negative'}>
            {rupees(position.premium)} ({position.pnl_percent > 0 ? '+' : ''}{position.pnl_percent}%)
          </small>
        </div>
      </div>

      <LevelRail position={position} />

      <div className={`position-verdict verdict-${position.tone}`}>
        <span className="verdict-tag">{position.action}</span>
        <span>{position.note}</span>
      </div>

      <div className="position-stats">
        <span>TO STOP <b className="negative">{rupees(position.to_stop)}</b> <i>{position.spot_to_stop} pts</i></span>
        <span>TO TARGET <b className="positive">{rupees(position.to_target)}</b> <i>{position.spot_to_target} pts</i></span>
        <span>THETA PAID <b className="negative">{rupees(position.theta_paid)}</b></span>
        <span>SPOT <b>{whole(position.spot)}</b></span>
        <span>SCORE <b>{position.momentum_score > 0 ? '+' : ''}{position.momentum_score}</b></span>
      </div>

      <button className="position-close" onClick={() => onClose(position)} disabled={closing}>
        {closing ? 'Closing…' : `Close at ${rupees(position.premium)}`}
      </button>
    </article>
  );
}

export default function PositionMonitor({ refreshToken }) {
  const [data, setData] = useState(null);
  const [past, setPast] = useState(null);
  const [closing, setClosing] = useState('');
  const [error, setError] = useState('');
  const [flattening, setFlattening] = useState(false);
  const [report, setReport] = useState(null);
  const [savingCap, setSavingCap] = useState(false);

  const load = useCallback(async () => {
    try {
      const [live, done] = await Promise.all([
        axios.get(`${API}/positions`),
        axios.get(`${API}/positions/history`),
      ]);
      setData(live.data);
      setPast(done.data);
      setError('');
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not read open positions.');
    }
  }, []);

  useEffect(() => { load(); }, [load, refreshToken]);
  useEffect(() => {
    const timer = window.setInterval(load, REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  const closePosition = async (position, exitPremium) => {
    setClosing(position.id);
    try {
      await axios.post(`${API}/positions/close`, {
        id: position.id,
        exit_premium: exitPremium ?? position.premium,
      });
      await load();
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not close that leg.');
    } finally {
      setClosing('');
    }
  };

  const discardPosition = async (position) => {
    setClosing(position.id);
    try {
      await axios.post(`${API}/positions/discard`, { id: position.id });
      await load();
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not discard that leg.');
    } finally {
      setClosing('');
    }
  };

  const flattenAll = async (sendOrders) => {
    setFlattening(true);
    setReport(null);
    try {
      const response = await axios.post(`${API}/positions/flatten`, { send_orders: sendOrders });
      setReport(response.data);
      setError('');
      await load();
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not flatten the book.');
    } finally {
      setFlattening(false);
    }
  };

  const changeCap = async (change) => {
    setSavingCap(true);
    try {
      await axios.post(`${API}/risk/cap`, change);
      setError('');
      await load();
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not change the daily cap.');
    } finally {
      setSavingCap(false);
    }
  };

  const positions = data?.positions || [];
  const risk = data?.risk;
  const totals = data?.totals;
  const account = data?.account;
  const needsAction = totals?.needs_action > 0;
  const liveLegs = positions.filter((position) => !position.stale && !position.error);

  if (!positions.length && !past?.count && !report && !risk?.blocked) return null;

  return (
    <section className={`market-card monitor-card ${needsAction ? 'monitor-alert' : ''}`} id="open-positions">
      <div className="section-heading">
        <div>
          <div className="eyebrow">
            OPEN RISK {positions.length > 0 && <span className="live-dot" />}
          </div>
          <h2>
            {positions.length ? 'In the trade'
              : account?.untracked ? 'Open at the broker'
              : 'Flat'}
          </h2>
        </div>
        {!totals && account?.untracked > 0 && (
          <div className="monitor-totals">
            <span>DAY P&L <b className={account.day >= 0 ? 'positive' : 'negative'}>{rupees(account.day)}</b></span>
            <span className="monitor-flag">{account.untracked} NOT WATCHED HERE</span>
          </div>
        )}
        {totals && (
          <div className="monitor-totals">
            <span>P&L <b className={totals.pnl >= 0 ? 'positive' : 'negative'}>{rupees(totals.pnl)}</b></span>
            <span>AT RISK <b>{rupees(totals.at_risk)}</b></span>
            {totals.stale > 0 && <span className="monitor-flag">{totals.stale} TO RECONCILE</span>}
            {needsAction && totals.stale === 0 && <span className="monitor-flag">{totals.needs_action} NEED ACTION</span>}
          </div>
        )}
      </div>

      {account?.untracked > 0 && (
        <p className="monitor-untracked">
          Zerodha is carrying {account.untracked} position{account.untracked === 1 ? '' : 's'} this
          desk did not open, marked at {rupees(account.open_pnl)}. Stops and targets here do not
          apply to {account.untracked === 1 ? 'it' : 'them'} — exit {account.untracked === 1 ? 'it' : 'them'} from the Portfolio tab.
        </p>
      )}

      {risk && <RiskCap risk={risk} onChange={changeCap} saving={savingCap} />}

      <KillSwitch
        count={liveLegs.length}
        atRisk={totals?.at_risk}
        broker={Boolean(data?.broker)}
        onFlatten={flattenAll}
        running={flattening}
      />

      {error && <div role="alert" className="error-note">{error}</div>}
      {report && <FlattenReport report={report} onDismiss={() => setReport(null)} />}

      {positions.length > 0 && (
        <div className="position-list">
          {positions.map((position) => (position.stale ? (
            <StaleRow
              key={position.id}
              position={position}
              onClose={closePosition}
              onDiscard={discardPosition}
              busy={closing === position.id}
            />
          ) : (
            <PositionRow
              key={position.id}
              position={position}
              onClose={closePosition}
              closing={closing === position.id}
            />
          )))}
        </div>
      )}

      {past?.count > 0 && (
        <div className="monitor-history">
          <span className="small-label">CLOSED TODAY</span>
          <span>{past.count} trade{past.count > 1 ? 's' : ''}</span>
          <span>win rate <b>{past.win_rate}%</b></span>
          <span>realised <b className={past.realised_pnl >= 0 ? 'positive' : 'negative'}>{rupees(past.realised_pnl)}</b></span>
        </div>
      )}
    </section>
  );
}
