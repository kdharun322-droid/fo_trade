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

  const closePosition = async (position) => {
    setClosing(position.id);
    try {
      await axios.post(`${API}/positions/close`, { id: position.id, exit_premium: position.premium });
      await load();
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not close that leg.');
    } finally {
      setClosing('');
    }
  };

  const positions = data?.positions || [];
  const totals = data?.totals;
  const needsAction = totals?.needs_action > 0;

  if (!positions.length && !past?.count) return null;

  return (
    <section className={`market-card monitor-card ${needsAction ? 'monitor-alert' : ''}`} id="open-positions">
      <div className="section-heading">
        <div>
          <div className="eyebrow">
            OPEN RISK {positions.length > 0 && <span className="live-dot" />}
          </div>
          <h2>{positions.length ? 'In the trade' : 'Flat'}</h2>
        </div>
        {totals && (
          <div className="monitor-totals">
            <span>P&L <b className={totals.pnl >= 0 ? 'positive' : 'negative'}>{rupees(totals.pnl)}</b></span>
            <span>AT RISK <b>{rupees(totals.at_risk)}</b></span>
            {needsAction && <span className="monitor-flag">{totals.needs_action} NEED ACTION</span>}
          </div>
        )}
      </div>

      {error && <div role="alert" className="error-note">{error}</div>}

      {positions.length > 0 && (
        <div className="position-list">
          {positions.map((position) => (
            <PositionRow
              key={position.id}
              position={position}
              onClose={closePosition}
              closing={closing === position.id}
            />
          ))}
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
